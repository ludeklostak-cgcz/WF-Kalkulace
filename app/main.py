"""Webová aplikace (Google Cloud Run).

Stránky:
  GET  /zdravi                    kontrola běhu a spojení s databází (bez přihlášení)
  GET  /prihlaseni                přihlášení firemním Google účtem
  POST /auth/google               ověření Google ID tokenu → cookie relace
  POST /odhlaseni
  GET  /                          přehled modulů podle rolí uživatele
  GET  /uzivatele                 správa uživatelů a rolí (administrátor)
  POST /uzivatele/pozvat          založit uživatele předem s rolemi
  POST /uzivatele/upravit         změnit role / zablokovat
  GET  /audit                     auditní záznam (administrátor)
"""
import contextvars
import datetime
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import VERZE, ai_web, prijem_web, audit, auth, b2b_web, cenik, chat_web, prilohy_web, ciselniky_web, db, formaty, kalkulace_web, nastaveni, poptavky, poptavky_web, uzivatele
from . import asistent, vzhled, pozadi, kategorie_web, mapy, menu, napoveda, souvislosti, upozorneni, vlastnik, preklady, nakup_web, aktivity_web, firmy_web, komunikace_web, hromadne, hromadne_web, faktury_web, logistika_web, nabidky_web, smlouvy_web, sestavy, sestavy_web, produkty_web, prava, prava_web, pravidla_web, sklad_web, strediska, strediska_web, vyroba_web
from .engine import produkty
from .role import ROLE, moduly_pro, nazev

IKONY_PRODUKTU = ("krov", "pergola", "carport", "schodiste", "dvere", "stoly", "postele", "akustika")

KOREN = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app):
    db.otevri()
    db.migruj()
    yield
    db.zavri()


app = FastAPI(title="WOOD FORTE – Kalkulace", version=VERZE, lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=KOREN / "static"), name="static")
class _Sablony(Jinja2Templates):
    """Šablony s národním prostředím: pro jazyk uživatele ≠ čeština přeložené prostředí Jinja + doplnění textů."""
    _jazyk = contextvars.ContextVar("jazyk_sablony", default="cs")

    def get_template(self, name):
        j = self._jazyk.get()
        return preklady.prostredi(self.env, j).get_template(name) if j != "cs" else super().get_template(name)

    def TemplateResponse(self, request, name, context=None, **kw):     # noqa: N802 – název ze Starlette
        j = (context or {}).get("JAZYK_DOKUMENTU") or preklady.jazyk_uzivatele((context or {}).get("u"))
        j = j if j in preklady.JAZYKY else "cs"
        if j == "cs":
            return super().TemplateResponse(request, name, context, **kw)
        znacka = self._jazyk.set(j)
        try:
            odp = super().TemplateResponse(request, name, {**(context or {}), "JAZYK": j}, **kw)
        finally:
            self._jazyk.reset(znacka)
        odp.body = preklady.dopln_html(odp.body.decode("utf-8"), j).encode("utf-8")
        odp.headers["content-length"] = str(len(odp.body))
        return odp


sablony = _Sablony(directory=KOREN / "templates")
sablony.env.filters["json"] = lambda h: json.dumps(h, ensure_ascii=False)


def _zmeny_auditu(stare, nove, delka=90):
    """Audit: [(pole, stará, nová)] čitelně – místo surového JSON (dlouhé hodnoty zkrácené)."""
    def t(v):
        if v is None or v == "":
            return "—"
        if isinstance(v, bool):
            return "ano" if v else "ne"
        x = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        x = re.sub(r"<[^>]+>", " ", x)
        x = re.sub(r"\s+", " ", x).strip()
        return x if len(x) <= delka else x[:delka - 1] + "…"
    stare = stare if isinstance(stare, dict) else ({} if stare is None else {"hodnota": stare})
    nove = nove if isinstance(nove, dict) else ({} if nove is None else {"hodnota": nove})
    return [(k.replace("_", " "), t(stare.get(k)) if k in stare else None, t(nove.get(k)) if k in nove else None)
            for k in list(nove) + [k for k in stare if k not in nove] if stare.get(k) != nove.get(k) or k not in stare]


sablony.env.filters["zmeny_auditu"] = lambda z: _zmeny_auditu(z["stare"], z["nove"])

_JMENA = {"cas": 0.0, "jmena": {}}


def _jmeno(email):
    """E-mail uživatele → jméno a příjmení (cache 60 s); neznámý e-mail / systém beze změny."""
    import time
    if time.monotonic() - _JMENA["cas"] > 60:
        try:
            with db.spojeni() as conn:
                _JMENA["jmena"] = {r["email"]: r["jmeno"] for r in conn.execute(
                    "SELECT email, jmeno FROM uzivatel WHERE coalesce(jmeno, '') <> ''")}
            _JMENA["cas"] = time.monotonic()
        except Exception:                                # noqa: BLE001 – jméno je jen ozdoba
            pass
    return _JMENA["jmena"].get(email, email or "")


sablony.env.filters["jmeno"] = _jmeno
sablony.env.filters["regex_replace"] = lambda t, vzor, za="": re.sub(vzor, za, str(t))
from . import prilohy as _prilohy  # noqa: E402
from . import data as _data  # noqa: E402
from . import prohra as _prohra  # noqa: E402
sablony.env.globals["DUVODY_PROHRY"] = _prohra.DUVODY
sablony.env.globals["DATA_PRISTUP"] = lambda u, akce="cteni": bool(u and u.get("role")) and _data.ma_pristup(u, akce)
def _datum_iso(t):
    """'2025-05-26' (i s časem) → '26. 05. 2025'; jiný text beze změny."""
    t = str(t or "")
    return f"{t[8:10]}. {t[5:7]}. {t[:4]}" if len(t) >= 10 and t[4] == "-" and t[7] == "-" else t


sablony.env.filters["datum_iso"] = _datum_iso
sablony.env.filters["velikost"] = lambda v: _prilohy.velikost_text(int(v)) if v not in (None, "") else ""
sablony.env.filters.update(cislo=formaty.cislo, hodnota=formaty.hodnota, vstup=formaty.vstup, datum=formaty.datum, penize=formaty.penize)
sablony.env.globals.update(AKCE={"zalozeni": "založení", "zmena": "změna", "prihlaseni": "přihlášení", "vyrazeni": "vyřazení", "smazani": "smazání"}, KC=lambda x: formaty.cislo(round(float(x)), 0), VERZE=VERZE, ROLE=ROLE, nazev_role=nazev, PRAHA=ZoneInfo("Europe/Prague"),
                           odkaz_polozky=ciselniky_web.odkaz_polozky, popisek_pole=ciselniky_web.popisek,
                           TABULKY=cenik.TABULKY, ma_roli=auth.ma_roli, smi=prava.smi, zvlastni=prava.zvlastni, hromadne=hromadne.atributy, sestavy_pro=sestavy.pro_sablonu,
                           PRODUKTY=poptavky.PRODUKTY, ZDROJE=poptavky.ZDROJE, STAVY=poptavky.STAVY,
                           GENITIV=produkty.GENITIV, PRODUKTY_S_IKONOU=IKONY_PRODUKTU,
                           MAPY_ZAPNUTO=mapy.zapnuto, VZHLED_CSS=vzhled.css,
                           MENU=menu.menu, NAPOVEDA=napoveda.zapnuta, MA_PANEL=souvislosti.ma_panel, JAZYKY=preklady.JAZYKY, JAZYK='cs', SKRYTA_UPOZORNENI=upozorneni.skryta, STAV_PANELU=souvislosti.stav_panelu, POZADI=pozadi.pro_listu, CLAUDE_VSUDE=asistent.ma_chat, now_praha=lambda: datetime.datetime.now(ZoneInfo("Europe/Prague")),
                           klic_text=lambda tab, z: " · ".join(str(z[k]) for k in tab.klic))


app.include_router(b2b_web.router)           # před číselníky kvůli /cenik/{jmeno}
app.include_router(ciselniky_web.router)
app.include_router(ai_web.router)           # před poptávkami kvůli /poptavky/z-emailu
app.include_router(prilohy_web.router)
app.include_router(poptavky_web.router)
app.include_router(kalkulace_web.router)
app.include_router(chat_web.router)
app.include_router(prijem_web.router)
from . import statika_web  # noqa: E402
app.include_router(statika_web.router)
app.include_router(sklad_web.router)
app.include_router(vyroba_web.router)
app.include_router(nakup_web.router)
app.include_router(strediska_web.router)
app.include_router(kategorie_web.router)
app.include_router(prava_web.router)
app.include_router(pravidla_web.router)
app.include_router(firmy_web.router)
app.include_router(aktivity_web.router)
app.include_router(produkty_web.router)
app.include_router(komunikace_web.router)
app.include_router(hromadne_web.router)
app.include_router(faktury_web.router)
app.include_router(logistika_web.router)
app.include_router(smlouvy_web.router)
app.include_router(nabidky_web.router)
app.include_router(sestavy_web.router)
from . import m365_web  # noqa: E402
app.include_router(m365_web.router)
from . import navod_web  # noqa: E402
app.include_router(navod_web.router)
from . import vzhled_web  # noqa: E402
app.include_router(vzhled_web.router)
from . import preklady_web  # noqa: E402
app.include_router(preklady_web.router)
from . import montaze_web, portal_web, vyhodnoceni_web  # noqa: E402
app.include_router(vyhodnoceni_web.router)
from . import servis_web  # noqa: E402
app.include_router(servis_web.router)
from . import disk_web, data_web, pozadi_web, asistent_web, profil_web  # noqa: E402
app.include_router(profil_web.router)
app.include_router(pozadi_web.router)
app.include_router(asistent_web.router)
app.include_router(disk_web.router)
app.include_router(data_web.router)
from . import odeslani_web  # noqa: E402
app.include_router(odeslani_web.router)
app.include_router(montaze_web.router)
app.include_router(portal_web.router)


@app.middleware("http")
async def bezpecnostni_hlavicky(request: Request, call_next):
    odpoved = await call_next(request)
    odpoved.headers.setdefault("X-Frame-Options", "DENY")
    odpoved.headers.setdefault("X-Content-Type-Options", "nosniff")
    odpoved.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    odpoved.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive, nosnippet, noimageindex, notranslate"   # intranet nikdy do vyhledávačů
    return odpoved


# Roboti AI a archivy nesmí nikam; vyhledávač jen na úvod a přihlášení, aby tam viděl „noindex“ (bez přístupu by
# adresu mohl zaindexovat z odkazu jinde). Každá odpověď navíc nese X-Robots-Tag noindex.
_ROBOTI_AI = ("GPTBot", "ChatGPT-User", "OAI-SearchBot", "CCBot", "ClaudeBot", "anthropic-ai", "Claude-Web",
              "Google-Extended", "PerplexityBot", "Bytespider", "Amazonbot", "Applebot-Extended", "meta-externalagent",
              "FacebookBot", "Diffbot", "ImagesiftBot", "Omgilibot", "cohere-ai", "ia_archiver", "archive.org_bot")
ROBOTS = ("".join(f"User-agent: {r}\n" for r in _ROBOTI_AI) + "Disallow: /\n\n"
          "User-agent: *\n"
          "Allow: /$\n"
          "Allow: /prihlaseni$\n"
          "Disallow: /\n")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    from fastapi.responses import FileResponse
    return FileResponse(Path(__file__).parent / "static" / "favicon.ico", media_type="image/x-icon",
                        headers={"Cache-Control": "public, max-age=604800"})


@app.get("/robots.txt", include_in_schema=False)
def robots():
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(ROBOTS)


def stranka(request, sablona, u=None, status_code=200, **kontext):
    if u and u.get("role") and "STR" not in kontext:
        with db.spojeni() as conn:                      # zvolené středisko pro přepínač v záhlaví
            kontext["STR"] = strediska.z_requestu(conn, request, u)
    return sablony.TemplateResponse(request, sablona, {"u": u, **kontext}, status_code=status_code)


@app.exception_handler(auth.Neprihlasen)
async def _neprihlasen(request: Request, exc):
    return RedirectResponse("/prihlaseni", status_code=303)


@app.exception_handler(auth.BezRole)
async def _bez_role(request: Request, exc):
    return stranka(request, "ceka.html", auth.aktualni_uzivatel(request), status_code=403)


@app.exception_handler(HTTPException)
async def _chyba(request: Request, exc: HTTPException):
    if request.url.path.startswith(("/auth/", "/api/")):
        return await http_exception_handler(request, exc)
    if request.headers.get("x-wfk-fetch"):                   # volání z JavaScriptu (chat) → JSON s chybou
        return JSONResponse({"chyba": exc.detail}, status_code=exc.status_code)
    if request.url.path.startswith("/portal"):                 # portál čet: bez menu aplikace, v jazyce čety
        from . import portal
        c = portal.aktualni_ceta(request)
        return sablony.TemplateResponse(request, "portal_chyba.html", {"u": None, "ceta": c, "zprava": exc.detail,
                                        "JAZYK_DOKUMENTU": (c or {}).get("jazyk") or "cs"}, status_code=exc.status_code)
    return stranka(request, "chyba.html", auth.aktualni_uzivatel(request), status_code=exc.status_code,
                   zprava=exc.detail)


# --- provoz

@app.get("/zdravi")
def zdravi():
    try:
        with db.spojeni() as conn:
            conn.execute("SELECT 1")
        databaze = "ok"
    except Exception:  # noqa: BLE001 – kontrola běhu nesmí spadnout
        databaze = "chyba"
    stav = 200 if databaze == "ok" else 503
    return JSONResponse({"stav": "ok" if stav == 200 else "chyba", "verze": VERZE, "databaze": databaze},
                        status_code=stav)


# --- přihlášení

@app.get("/prihlaseni")
def prihlaseni(request: Request):
    if auth.aktualni_uzivatel(request):
        return RedirectResponse("/", status_code=303)
    return stranka(request, "prihlaseni.html", client_id=nastaveni.google_client_id(),
                   domeny=nastaveni.povolene_domeny())


class GoogleToken(BaseModel):
    credential: str


@app.post("/auth/google")
def auth_google(data: GoogleToken):
    email, jmeno = auth.over_google_token(data.credential)
    u = auth.prihlas(email, jmeno)
    odpoved = JSONResponse({"ok": True, "email": u["email"]})
    auth.vydej_cookie(odpoved, u["email"])
    return odpoved


@app.post("/auth/heslo")
def auth_heslo(request: Request, email: str = Form(""), heslo: str = Form("")):
    """Přihlášení e-mailem a heslem (účet zakládá administrátor, heslo z pozvánky nebo obnovy)."""
    from . import hesla
    with db.spojeni() as conn:
        u, chyba = hesla.prihlas(conn, email, heslo)
    if not u:
        return stranka(request, "prihlaseni.html", client_id=nastaveni.google_client_id(),
                       domeny=nastaveni.povolene_domeny(), chyba=chyba, email=email.strip().lower())
    odpoved = RedirectResponse("/", status_code=303)
    auth.vydej_cookie(odpoved, u["email"])
    return odpoved


@app.get("/heslo/zapomenute")
def heslo_zapomenute(request: Request, email: str = ""):
    return stranka(request, "heslo.html", rezim="zapomenute", email=email)


@app.post("/heslo/zapomenute")
def heslo_zapomenute_odeslat(request: Request, email: str = Form("")):
    from . import hesla
    from .prijem_web import zaklad_url
    email = email.strip().lower()
    with db.spojeni() as conn:
        x = conn.execute("SELECT aktivni FROM uzivatel WHERE email = %s", (email,)).fetchone()
        nedavno = conn.execute("SELECT count(*) AS n FROM heslo_token WHERE email = %s AND ucel = 'obnova' "
                               "AND vytvoreno > now() - interval '15 minutes'", (email,)).fetchone()["n"]
        if x and x["aktivni"] and nedavno < 3:
            hesla.posli_odkaz(conn, email, email, "obnova", zaklad_url(request))
    # vždy stejná odpověď – neprozradí, zda účet existuje
    return stranka(request, "heslo.html", rezim="odeslano", email=email)


@app.get("/heslo/nastavit")
def heslo_nastavit(request: Request, t: str = ""):
    from . import hesla
    with db.spojeni() as conn:
        x = hesla.token(conn, t)
    return stranka(request, "heslo.html", rezim="nastavit" if x and x["aktivni"] else "neplatny", t=t,
                   x=x, min_delka=hesla.MIN_DELKA)


@app.post("/heslo/nastavit")
def heslo_nastavit_ulozit(request: Request, t: str = Form(""), heslo: str = Form(""), heslo2: str = Form("")):
    from . import hesla
    with db.spojeni() as conn:
        x = hesla.token(conn, t)
        if not x or not x["aktivni"]:
            return stranka(request, "heslo.html", rezim="neplatny")
        chyba = hesla.chyba_hesla(heslo, heslo2, x["email"])
        if chyba:
            return stranka(request, "heslo.html", rezim="nastavit", t=t, x=x, chyba=chyba, min_delka=hesla.MIN_DELKA)
        hesla.nastav(conn, x["email"], x["email"], heslo)
        conn.execute("UPDATE uzivatel SET posledni_prihlaseni = now() WHERE email = %s", (x["email"],))
        audit.zapis(conn, x["email"], "uzivatel", x["email"], "prihlaseni", None, {"zpusob": "nastavení hesla"})
    odpoved = RedirectResponse("/?zprava=Heslo+nastaveno", status_code=303)
    auth.vydej_cookie(odpoved, x["email"])
    return odpoved


@app.post("/uzivatele/heslo")
def uzivatele_heslo(request: Request, email: str = Form(...), akce: str = Form(...),
                    u=Depends(auth.pravo("sprava", "uprava"))):
    """Admin: poslat pozvánku k nastavení hesla / zrušit heslo uživatele."""
    from . import hesla
    from .prijem_web import zaklad_url
    email = email.strip().lower()
    with db.spojeni() as conn:
        if not conn.execute("SELECT 1 FROM uzivatel WHERE email = %s", (email,)).fetchone():
            raise HTTPException(status_code=404, detail="Uživatel neexistuje.")
        if akce == "zrusit":
            hesla.zrus(conn, u["email"], email)
            dotaz = {"zprava": "Heslo zrušeno – uživatel se přihlásí jen Googlem nebo po nové pozvánce"}
        else:
            odeslano, url = hesla.posli_odkaz(conn, u["email"], email, "pozvanka", zaklad_url(request))
            audit.zapis(conn, u["email"], "uzivatel", email, "zmena", None, {"heslo": "pozvánka odeslána" if odeslano
                                                                            else "pozvánka vytvořena (e-mail neodešel)"})
            dotaz = {"zprava": "Pozvánka k nastavení hesla odeslána e-mailem" if odeslano else
                     "E-mail se nepodařilo odeslat – pošlete uživateli odkaz níže sami"}
            if not odeslano:
                dotaz["odkaz"] = url
    from urllib.parse import urlencode
    return RedirectResponse("/uzivatele/detail?" + urlencode({"email": email, **dotaz}), status_code=303)


@app.post("/odhlaseni")
def odhlaseni():
    odpoved = RedirectResponse("/prihlaseni", status_code=303)
    auth.zrus_cookie(odpoved)
    return odpoved


# --- aplikace

@app.get("/")
def prehled(request: Request, u=Depends(auth.prihlaseny)):
    from . import kalkulace as kk
    from . import prehled as ph
    widgety = ph.rozlozeni(u)
    zap = {w["klic"] for w in widgety if not w["skryty"]}
    kontext = {}
    ted = datetime.datetime.now(ph.PRAHA)
    with db.spojeni() as conn:
        kontext["pocty"] = kk.pocty(conn)
        kontext["cenik_verze"] = cenik.aktualni_verze(conn)
        kontext["nazvy_roli"] = {r["kod"]: r["nazev"] for r in prava.role_seznam(conn)}
        if "poptavky" in zap:
            kontext["moje"] = poptavky.poptavky_seznam(conn, osoba=u["email"], limit=10)
        if zap & {"ukoly_po", "ukoly_pred", "schuzky", "delegovane"}:
            from . import aktivity
            e = u["email"]
            kontext["ukoly_pocty"] = aktivity.pocty(conn, e)
            kontext["ukoly_po"] = aktivity.seznam(conn, kdo=e, druh="ukol", po_terminu=True, limit=10, divak=e)
            kontext["ukoly_pred"] = aktivity.seznam(conn, kdo=e, druh="ukol", od=ted, do=ted + datetime.timedelta(days=14),
                                                    limit=10, divak=e)
            kontext["schuzky"] = aktivity.seznam(conn, kdo=e, druh="udalost", od=ted, do=ted + datetime.timedelta(days=7),
                                                 limit=10, divak=e)
            kontext["delegovane"] = aktivity.seznam(conn, delegovane=e, druh="ukol", limit=10)
        if "ceka" in zap:
            kontext["fronta"] = kk.fronta(conn)
        if "obchod" in zap:
            kontext["obchod"] = ph.obchod(conn)
        if "graf" in zap:
            kontext["graf"] = ph.graf_svg(ph.graf_obratu(conn))
    return stranka(request, "prehled.html", u, moduly=moduly_pro(u), STAVY_K=kk.STAVY, widgety=widgety,
                   BARVY=ph.BARVY, VELIKOSTI=ph.VELIKOSTI, vidi_ceny=prava.zvlastni(u, "ceny"),
                   muze_schvalit=prava.zvlastni(u, "schvaleni_kalkulace"),
                   muze_odeslat=prava.zvlastni(u, "odeslani_nabidky"), muze_spravu=prava.smi(u, "sprava"), **kontext)


@app.post("/api/napoveda")
async def napoveda_nastav(request: Request, u=Depends(auth.prihlaseny)):
    """Popisky stránek: rozsah 'stranka' (jen tato stránka) nebo 'vse' (všude), zapnuto true/false."""
    f = await request.json()
    rozsah = "vse" if f.get("rozsah") == "vse" else "stranka"
    with db.spojeni() as conn:
        n = napoveda.nastav(conn, u, rozsah, bool(f.get("zapnuto")), str(f.get("cesta") or "/"))
    return {"ok": True, "napoveda": n}


@app.post("/api/upozorneni")
async def upozorneni_nastav(request: Request, u=Depends(auth.prihlaseny)):
    """Křížek u upozornění: {cesta, otisk} skryje, {cesta, obnovit: true} vrátí všechna skrytá na stránce."""
    f = await request.json()
    cesta = str(f.get("cesta") or "/")
    with db.spojeni() as conn:
        if f.get("obnovit"):
            upozorneni.obnov(conn, u, cesta)
            return {"ok": True, "skryta": []}
        try:
            return {"ok": True, "skryta": upozorneni.skryj(conn, u, cesta, f.get("otisk"))}
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/panel")
def panel_obsah(request: Request, cesta: str = "", u=Depends(auth.prihlaseny)):
    """Obsah bočního panelu detailu (historie + souvislosti) jako HTML."""
    with db.spojeni() as conn:
        data = souvislosti.panel(conn, u, cesta)
        vl = vlastnik.pro_panel(conn, u, cesta) if data is not None else None
    if data is None:
        return Response(status_code=204)
    return sablony.TemplateResponse(request, "_panel.html", {"u": u, "stav": souvislosti.stav_panelu(u), "vl": vl,
                                                              "cesta": cesta.split("?")[0], **data})


@app.post("/vlastnik")
async def vlastnik_zmenit(request: Request, u=Depends(auth.prihlaseny)):
    """Změna vlastníka karty z bočního panelu (cesta = adresa detailu)."""
    from urllib.parse import quote
    f = await request.form()
    cesta = str(f.get("cesta") or "/").split("?")[0]
    r = vlastnik.rozpoznej(cesta)
    if not r or not cesta.startswith("/") or cesta.startswith("//"):
        raise HTTPException(status_code=404, detail="Tento záznam vlastníka nemá.")
    with db.spojeni() as conn:
        zmena = vlastnik.nastav(conn, u, r[0], r[1], str(f.get("email") or ""))
    return RedirectResponse(f"{cesta}?zprava={quote('Vlastník změněn' if zmena else 'Vlastník beze změny')}", status_code=303)


@app.post("/api/panel/stav")
async def panel_stav(request: Request, u=Depends(auth.prihlaseny)):
    """Zapamatuje rozbalení panelu (skryt / historie / souvislosti) pro přihlášeného uživatele."""
    f = await request.json()
    with db.spojeni() as conn:
        return {"ok": True, "panel": souvislosti.uloz_stav(conn, u, f if isinstance(f, dict) else {})}


@app.post("/prehled/rozlozeni")
async def prehled_rozlozeni(request: Request, u=Depends(auth.prihlaseny)):
    from . import prehled as ph
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatná data.")
    with db.spojeni() as conn:
        if data.get("vychozi"):
            conn.execute("UPDATE uzivatel SET prehled = NULL WHERE email = %s", (u["email"],))
        else:
            ph.uloz_rozlozeni(conn, u["email"], data)
    return {"ok": True}


def _uzivatele_kontext(conn):
    return {"vsechna_strediska": strediska.strediska(conn), "prirazeni": strediska.prirazeni_vsech(conn),
            "role_vse": prava.role_seznam(conn),
            "vyjimky": {r["email"]: r["n"] for r in conn.execute(
                "SELECT email, count(*) AS n FROM uzivatel_pravo GROUP BY email").fetchall()}}


@app.get("/uzivatele")
def uzivatele_seznam(request: Request, zprava: str = "", stav: str = "aktivni", q: str = "",
                     u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        vsichni = uzivatele.seznam(conn)
        kontext = _uzivatele_kontext(conn)
    pocty = {"aktivni": sum(1 for x in vsichni if x["aktivni"]), "vypnuti": sum(1 for x in vsichni if not x["aktivni"]),
             "vse": len(vsichni)}
    hledat = q.strip().lower()
    lide = [x for x in vsichni
            if (stav == "vse" or (stav == "vypnuti") != bool(x["aktivni"]))
            and (not hledat or hledat in (x["email"] or "").lower() or hledat in (x["jmeno"] or "").lower())]
    return stranka(request, "uzivatele.html", u, lide=lide, zprava=zprava, stav=stav, q=q, pocty=pocty,
                   muze_upravit=prava.smi(u, "sprava", "uprava"), **kontext)


@app.get("/uzivatele/detail")
def uzivatel_detail(request: Request, email: str, zprava: str = "", odkaz: str = "",
                    u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        x = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email.strip().lower(),)).fetchone()
        if not x:
            raise HTTPException(status_code=404, detail="Uživatel neexistuje.")
        kontext = _uzivatele_kontext(conn)
        from . import m365
        kontext["schranky_u"] = m365.schranky(conn, x["email"])
    return stranka(request, "uzivatel.html", u, x=x, zprava=zprava, odkaz=odkaz,
                   muze_upravit=prava.smi(u, "sprava", "uprava"), **kontext)


@app.get("/uzivatele/novy")
def uzivatel_novy(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        kontext = _uzivatele_kontext(conn)
    return stranka(request, "uzivatel_novy.html", u, **kontext)


@app.post("/uzivatele/pozvat")
def uzivatele_pozvat(request: Request, email: str = Form(...), jmeno: str = Form(""), role: list[str] = Form(default=[]),
                     stredisko: list[int] = Form(default=[]), pozvanka: str = Form(""),
                     u=Depends(auth.pravo("sprava", "uprava"))):
    from urllib.parse import urlencode
    email = email.strip().lower()
    dotaz = {"email": email, "zprava": "Uživatel založen"}
    with db.spojeni() as conn:
        uzivatele.pozvi(conn, u["email"], email, jmeno, role)
        strediska.nastav_prirazeni(conn, u["email"], email, stredisko)
        if pozvanka == "1":
            from . import hesla
            from .prijem_web import zaklad_url
            odeslano, url = hesla.posli_odkaz(conn, u["email"], email, "pozvanka", zaklad_url(request))
            dotaz["zprava"] = ("Uživatel založen, pozvánka k nastavení hesla odeslána" if odeslano else
                               "Uživatel založen – e-mail s pozvánkou neodešel, pošlete mu odkaz níže sami")
            if not odeslano:
                dotaz["odkaz"] = url
    return RedirectResponse("/uzivatele/detail?" + urlencode(dotaz), status_code=303)


@app.post("/uzivatele/upravit")
def uzivatele_upravit(email: str = Form(...), role: list[str] = Form(default=[]), aktivni: str = Form(""),
                      telefon: str = Form(""), stredisko: list[int] = Form(default=[]), jazyk: str = Form(""),
                      strediska_pole: str = Form(""), jmeno: str = Form(""), funkce: str = Form(""),
                      u=Depends(auth.pravo("sprava", "uprava"))):
    from . import profil
    with db.spojeni() as conn:
        uzivatele.uprav(conn, u["email"], email, role, aktivni == "1")
        profil.jmeno(conn, u["email"], email.strip().lower(), jmeno)
        profil.funkce(conn, u["email"], email.strip().lower(), funkce)
        if jazyk in preklady.JAZYKY:
            conn.execute("UPDATE uzivatel SET jazyk = %s WHERE email = %s", (jazyk, email.strip().lower()))
        if strediska_pole:
            strediska.nastav_prirazeni(conn, u["email"], email, stredisko)
        uzivatele.telefon(conn, u["email"], email, telefon)
    return RedirectResponse("/uzivatele/detail?email=" + quote(email.strip().lower()) + "&zprava=Uloženo",
                            status_code=303)


@app.get("/audit")
def audit_seznam(request: Request, objekt: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        zaznamy = audit.posledni(conn, objekt or None)
        objekty = [r["objekt"] for r in conn.execute("SELECT DISTINCT objekt FROM audit ORDER BY objekt")]
    return stranka(request, "audit.html", u, zaznamy=zaznamy, objekty=objekty, objekt=objekt)
