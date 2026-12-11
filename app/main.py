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
import datetime
import json
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import VERZE, ai_web, prijem_web, audit, auth, b2b_web, cenik, chat_web, prilohy_web, ciselniky_web, db, formaty, kalkulace_web, nastaveni, poptavky, poptavky_web, uzivatele
from . import kategorie_web, mapy, menu, nakup_web, aktivity_web, firmy_web, komunikace_web, hromadne, hromadne_web, faktury_web, logistika_web, nabidky_web, sestavy, sestavy_web, produkty_web, prava, prava_web, pravidla_web, raynet, sklad_web, strediska, strediska_web, vyroba_web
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
sablony = Jinja2Templates(directory=KOREN / "templates")
sablony.env.filters["json"] = lambda h: json.dumps(h, ensure_ascii=False)
sablony.env.filters.update(cislo=formaty.cislo, hodnota=formaty.hodnota, vstup=formaty.vstup, datum=formaty.datum, penize=formaty.penize)
sablony.env.globals.update(AKCE={"zalozeni": "založení", "zmena": "změna", "prihlaseni": "přihlášení", "vyrazeni": "vyřazení", "smazani": "smazání"}, KC=lambda x: formaty.cislo(round(float(x)), 0), VERZE=VERZE, ROLE=ROLE, nazev_role=nazev, PRAHA=ZoneInfo("Europe/Prague"),
                           odkaz_polozky=ciselniky_web.odkaz_polozky, popisek_pole=ciselniky_web.popisek,
                           TABULKY=cenik.TABULKY, ma_roli=auth.ma_roli, smi=prava.smi, zvlastni=prava.zvlastni, hromadne=hromadne.atributy, sestavy_pro=sestavy.pro_sablonu,
                           PRODUKTY=poptavky.PRODUKTY, ZDROJE=poptavky.ZDROJE, STAVY=poptavky.STAVY,
                           GENITIV=produkty.GENITIV, PRODUKTY_S_IKONOU=IKONY_PRODUKTU,
                           MAPY_ZAPNUTO=mapy.zapnuto, RAYNET_ZAPNUTO=raynet.zapnuto, RAYNET_ODKAZ=raynet.odkaz_op,
                           MENU=menu.menu, now_praha=lambda: datetime.datetime.now(ZoneInfo("Europe/Prague")),
                           klic_text=lambda tab, z: " · ".join(str(z[k]) for k in tab.klic))


app.include_router(b2b_web.router)           # před číselníky kvůli /cenik/{jmeno}
app.include_router(ciselniky_web.router)
app.include_router(ai_web.router)           # před poptávkami kvůli /poptavky/z-emailu
app.include_router(prilohy_web.router)
app.include_router(poptavky_web.router)
app.include_router(kalkulace_web.router)
app.include_router(chat_web.router)
app.include_router(prijem_web.router)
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
app.include_router(nabidky_web.router)
app.include_router(sestavy_web.router)


@app.middleware("http")
async def bezpecnostni_hlavicky(request: Request, call_next):
    odpoved = await call_next(request)
    odpoved.headers.setdefault("X-Frame-Options", "DENY")
    odpoved.headers.setdefault("X-Content-Type-Options", "nosniff")
    odpoved.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return odpoved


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
def uzivatel_detail(request: Request, email: str, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        x = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email.strip().lower(),)).fetchone()
        if not x:
            raise HTTPException(status_code=404, detail="Uživatel neexistuje.")
        kontext = _uzivatele_kontext(conn)
    return stranka(request, "uzivatel.html", u, x=x, zprava=zprava,
                   muze_upravit=prava.smi(u, "sprava", "uprava"), **kontext)


@app.get("/uzivatele/novy")
def uzivatel_novy(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        kontext = _uzivatele_kontext(conn)
    return stranka(request, "uzivatel_novy.html", u, **kontext)


@app.post("/uzivatele/pozvat")
def uzivatele_pozvat(email: str = Form(...), jmeno: str = Form(""), role: list[str] = Form(default=[]),
                     stredisko: list[int] = Form(default=[]), u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        uzivatele.pozvi(conn, u["email"], email, jmeno, role)
        strediska.nastav_prirazeni(conn, u["email"], email.strip().lower(), stredisko)
    return RedirectResponse("/uzivatele/detail?email=" + quote(email.strip().lower()) + "&zprava=Uživatel+založen",
                            status_code=303)


@app.post("/uzivatele/upravit")
def uzivatele_upravit(email: str = Form(...), role: list[str] = Form(default=[]), aktivni: str = Form(""),
                      raynet_id: str = Form(""), telefon: str = Form(""), stredisko: list[int] = Form(default=[]),
                      strediska_pole: str = Form(""), u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        uzivatele.uprav(conn, u["email"], email, role, aktivni == "1")
        if strediska_pole:
            strediska.nastav_prirazeni(conn, u["email"], email, stredisko)
        uzivatele.raynet_id(conn, u["email"], email, raynet_id)
        uzivatele.telefon(conn, u["email"], email, telefon)
    return RedirectResponse("/uzivatele/detail?email=" + quote(email.strip().lower()) + "&zprava=Uloženo",
                            status_code=303)


@app.get("/audit")
def audit_seznam(request: Request, objekt: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        zaznamy = audit.posledni(conn, objekt or None)
        objekty = [r["objekt"] for r in conn.execute("SELECT DISTINCT objekt FROM audit ORDER BY objekt")]
    return stranka(request, "audit.html", u, zaznamy=zaznamy, objekty=objekty, objekt=objekt)
