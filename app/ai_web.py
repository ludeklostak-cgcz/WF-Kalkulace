"""Stránky Claude: nová poptávka z e-mailu a analýza příloh u poptávky. Vždy návrh → kontrola → potvrzení."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from psycopg.types.json import Jsonb

from . import pozadi, ai, auth, db, prilohy
from . import kalkulace as kk
from . import poptavky as pp
from .engine import produkty

from . import vlastnik  # noqa: E402

router = APIRouter()
ZDROJ_PARAMETRU = {"email": "email", "pd": "pd", "foto": "ai"}


def _stranka(request, sablona, u, produkt=None, **kontext):
    from .main import stranka
    return stranka(request, sablona, u, PARAMETRY=produkty.definice(produkt or "krov").PARAMETRY,
                   POLE_CASTI=kk.POLE_CASTI, ai_zapnuto=ai.zapnuto(), **kontext)


def _casti_navrhu(v, stavajici_casti=None):
    """Navržené části s označením, zda doplní existující část (stejný název), a s předvýběrem."""
    nazvy = {kk.nazev_casti(n, radky).strip().lower(): n for n, radky in (stavajici_casti or {}).items()}
    return [{**c, "index": i, "existujici": nazvy.get(c["hodnoty"]["nazev_casti"].strip().lower()),
             "vybrat": c["uplna"] and c["jistota"] >= 0.6}
            for i, c in enumerate(v.get("casti_strechy") or [])]


def _bez_krytiny_mimo_rozsah(conn, p, pars):
    """Typ krytiny z podkladů se převezme jen tehdy, když klient krytinu poptává (r_krytina = 1 v návrhu nebo
    u poptávky). Projekt může krytinu popisovat, i když ji od nás klient nechce. Jen krov – u pergoly a carportu
    je krytina součástí výrobku."""
    if p["produkt"] != "krov":
        return pars, False
    r = next((x["hodnota"] for x in pars if x["klic"] == "r_krytina"), None)
    if r is None:
        ulozeny = kk.parametry(conn, p["id"]).get("r_krytina")
        r = ulozeny["hodnota"] if ulozeny else "0"
    if r in ("1", "1.0"):
        return pars, False
    return [x for x in pars if x["klic"] != "krytina"], any(x["klic"] == "krytina" for x in pars)


def _uloz_casti(conn, kdo, p, v, form, popis_zdroje):
    """Uloží zaškrtnuté navržené části (jen u produktu s výpočtem po částech). Vrací počet."""
    if p["produkt"] not in kk.ENGINY or not produkty.definice(p["produkt"]).CASTI:
        return 0
    navrh = v.get("casti_strechy") or []
    vybrane = sorted({int(i) for i in form.getlist("cast") if str(i).isdigit() and int(i) < len(navrh)})
    r_krytina = (kk.parametry(conn, p["id"]).get("r_krytina") or {}).get("hodnota")
    for i in vybrane:
        c = navrh[i]
        hodnoty = dict(c["hodnoty"])
        if r_krytina not in ("1", "1.0"):
            hodnoty.pop("krytina", None)                      # krytinu klient nepoptává
        kk.uloz_cast_z_navrhu(conn, kdo, p, hodnoty, ZDROJ_PARAMETRU[c["zdroj"]], c["jistota"], popis_zdroje)
    return len(vybrane)


async def _soubory(form):
    soubory = []
    for f in form.getlist("soubory"):
        if getattr(f, "filename", None):
            obsah = await f.read(ai.MAX_SOUBOR + 1)
            if obsah:
                soubory.append((f.filename, f.content_type or "", obsah))
    return soubory


def _navrh(conn, nid, druh):
    n = conn.execute("SELECT * FROM ai_navrh WHERE id = %s AND druh = %s", (nid, druh)).fetchone()
    if n is None:
        raise HTTPException(status_code=404, detail="Návrh nenalezen.")
    if n["pouzito"]:
        raise HTTPException(status_code=409, detail="Návrh už byl použit.")
    return n


# --- poptávka z e-mailu

@router.get("/poptavky/z-emailu")
def z_emailu_formular(request: Request, u=Depends(auth.pravo("poptavky", "zapis"))):
    return _stranka(request, "ai_email.html", u)


@router.post("/poptavky/z-emailu")
async def z_emailu_analyza(request: Request, u=Depends(auth.pravo("poptavky", "zapis"))):
    form = await request.form()
    text = str(form.get("text", ""))
    soubory = await _soubory(form)
    ai.over_vstup(soubory)
    if not text.strip() and not soubory:
        raise HTTPException(status_code=400, detail="Vložte text e-mailu nebo přílohy.")
    kdo = u["email"]

    def uloha(_uid):                                  # Claude čte e-mail na pozadí, uživatel pracuje dál
        vysledek = ai.z_emailu(text, soubory)
        with db.spojeni() as conn:
            nid = conn.execute("INSERT INTO ai_navrh (druh, vstup, vysledek, autor) VALUES ('email', %s, %s, %s) "
                               "RETURNING id", (Jsonb({"text": text[:50000], "soubory": [s[0] for s in soubory]}),
                                                Jsonb(vysledek), kdo)).fetchone()["id"]
            for nazev, mime, obsah in soubory:        # přílohy e-mailu se po založení přiřadí poptávce
                prilohy.uloz(conn, kdo, None, nazev, mime, obsah, "email", ai_navrh_id=nid)
        return f"/poptavky/z-emailu/{nid}", "návrh poptávky je připravený ke kontrole"
    predmet = next((r.strip() for r in text.splitlines() if r.strip()), "") or (soubory[0][0] if soubory else "")
    uid = pozadi.spust(kdo, "ai_email", f"Poptávka z e-mailu – {predmet[:60]}", uloha)
    return pozadi.presmeruj(uid, kdo, "/poptavky", "Claude čte e-mail na pozadí – až bude hotovo, "
                            "hodiny nahoře zezelenají a tlačítkem Zobrazit otevřete návrh poptávky.")


def _zakaznik_z_ai(z):
    """Údaje zákazníka z návrhu ve tvaru formuláře (neplatné IČO / e-mail vynechá, aby šlo uložit)."""
    z = z or {}
    ico = "".join(ch for ch in (z.get("ico") or "") if ch.isdigit())
    email = (z.get("email") or "").strip().lower()
    return {"typ": z.get("typ") if z.get("typ") in ("osoba", "firma") else ("firma" if ico else "osoba"),
            "nazev": (z.get("nazev") or "").strip(), "ico": ico if pp.ico_platne(ico) else "",
            "dic": (z.get("dic") or "").strip(), "adresa": (z.get("adresa") or "").strip(),
            "email": email if "@" in email else "", "telefon": (z.get("telefon") or "").strip(),
            "kontaktni_osoba": (z.get("kontaktni_osoba") or "").strip()}


@router.get("/poptavky/z-emailu/{nid}")
def z_emailu_navrh(request: Request, nid: str, u=Depends(auth.pravo("poptavky", "zapis"))):
    with db.spojeni() as conn:
        n = _navrh(conn, nid, "email")
        z = _zakaznik_z_ai(n["vysledek"].get("zakaznik"))
        dup = pp.duplicity(conn, {"ico": z["ico"] or None, "email": z["email"] or None, "raynet_id": None})
        obchodnici = vlastnik.lide_s_pravem(conn, "poptavky")
        technici = vlastnik.lide_s_pravem(conn, "kalkulace")
    v = n["vysledek"]
    return _stranka(request, "ai_email_navrh.html", u, produkt=v.get("produkt"), n=n, v=v, z=z, duplicity=dup,
                    obchodnici=obchodnici,
                    technici=technici, casti_navrh=_casti_navrhu(v))


@router.post("/poptavky/z-emailu/{nid}")
async def z_emailu_potvrdit(request: Request, nid: str, u=Depends(auth.pravo("poptavky", "zapis"))):
    form = await request.form()
    with db.spojeni() as conn:
        n = _navrh(conn, nid, "email")
        v = n["vysledek"]
        volba = str(form.get("zakaznik_volba", "novy"))
        if volba == "novy":
            d = pp.zakaznik_data(form)
            zak, dup = pp.zakaznik_zaloz(conn, u["email"], d, prestoze_email=form.get("prestoze") == "1")
            if zak is None:
                raise HTTPException(status_code=409, detail="Zákazník se stejným e-mailem už existuje – vyberte ho "
                                                            "v návrhu, nebo potvrďte založení nového.")
            zid = zak["id"]
        else:
            zid = int(volba)
            pp.zakaznik(conn, zid)
        kontakt_id = None
        if form.get("kontakt_jmeno"):
            kontakt_id = pp.kontakt_uloz(conn, u["email"], zid, pp.kontakt_data(
                {"jmeno": form.get("kontakt_jmeno"), "email": form.get("kontakt_email") or None,
                 "telefon": form.get("kontakt_telefon") or ""}))
        data = {**{k: form.get(k) for k in ("produkt", "misto", "termin", "popis", "obchodnik", "technik")},
                "zdroj": "email", "kontakt_id": kontakt_id}
        p = pp.poptavka_zaloz(conn, u["email"], zid, pp.poptavka_data(conn, data, zid))
        vybrane = set(form.getlist("par"))
        pars, _ = _bez_krytiny_mimo_rozsah(conn, p, [x for x in v["parametry"] if x["klic"] in vybrane])
        if pars:
            kk.uloz_parametry(conn, u["email"], p, {x["klic"]: x["hodnota"] for x in pars},
                              {x["klic"]: ZDROJ_PARAMETRU[x["zdroj"]] for x in pars}, popis_zdroje="Claude z e-mailu",
                              jistota={x["klic"]: x["jistota"] for x in pars})
        _uloz_casti(conn, u["email"], p, v, form, "Claude z e-mailu")
        shrnuti = "Claude: " + (v.get("poznamka") or "")
        if v.get("chybi"):
            shrnuti += "\nChybí: " + "; ".join(v["chybi"])
        pp.udalost(conn, p["id"], u["email"], "poznamka", shrnuti.strip())
        if n["vstup"].get("text"):
            pp.udalost(conn, p["id"], u["email"], "poznamka", "Původní e-mail:\n" + n["vstup"]["text"][:8000])
        prilohy.prirad_navrhu(conn, u["email"], nid, p)
        conn.execute("UPDATE ai_navrh SET pouzito = now(), poptavka_id = %s WHERE id = %s", (p["id"], nid))
    return RedirectResponse(f"/poptavky/{p['cislo']}?zprava=Popt%C3%A1vka+zalo%C5%BEena+z+e-mailu", status_code=303)


# --- analýza příloh u poptávky

@router.post("/poptavky/{cislo}/prilohy")
async def prilohy_analyza(request: Request, cislo: str, u=Depends(auth.pravo("poptavky", "uprava"))):
    form = await request.form()
    nove = await _soubory(form)
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        stavajici = kk.parametry(conn, p["id"])
        casti = kk.casti(conn, p["id"])
        ids = [str(i) for i in form.getlist("ulozene") if i]
        for nazev, mime, obsah in nove:               # nové soubory se rovnou uloží k poptávce
            ids.append(str(prilohy.uloz(conn, u["email"], p["id"], nazev, mime, obsah, "prilohy_ai")))
        soubory = [(n, m, o) for _, n, m, o in prilohy.pro_analyzu(conn, p["id"], ids)]
    if not soubory:
        raise HTTPException(status_code=400, detail="Vyberte uložené přílohy nebo nahrajte soubory (PDF nebo obrázky).")
    ai.over_vstup(soubory)
    kdo, poznamka = u["email"], str(form.get("poznamka", ""))

    def uloha(_uid):                                  # Claude čte přílohy na pozadí
        vysledek = ai.z_priloh(p, stavajici, soubory, poznamka, casti)
        with db.spojeni() as conn:
            nid = conn.execute("INSERT INTO ai_navrh (druh, poptavka_id, vstup, vysledek, autor) "
                               "VALUES ('prilohy', %s, %s, %s, %s) RETURNING id",
                               (p["id"], Jsonb({"soubory": [s[0] for s in soubory], "poznamka": poznamka}),
                                Jsonb(vysledek), kdo)).fetchone()["id"]
        return f"/poptavky/{cislo}/ai/{nid}", "návrh parametrů je připravený ke kontrole"
    uid = pozadi.spust(kdo, "ai_prilohy", f"Claude čte přílohy – {cislo}", uloha)
    return pozadi.presmeruj(uid, kdo, f"/poptavky/{cislo}", "Claude čte přílohy na pozadí – až bude hotovo, "
                            "hodiny nahoře zezelenají a tlačítkem Zobrazit otevřete návrh parametrů.")


def predvybrat(navrh, stary):
    """Co převzít automaticky: prázdné, nebo neruční hodnota s jistotou ≥ 0,6. Ruční hodnotu nikdy."""
    if stary is None:
        return True
    if stary["zdroj"] == "technik":
        return False
    return navrh["jistota"] >= 0.6 and navrh["hodnota"] != stary["hodnota"]


@router.get("/poptavky/{cislo}/ai/{nid}")
def prilohy_navrh(request: Request, cislo: str, nid: str, u=Depends(auth.pravo("poptavky", "uprava"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        n = _navrh(conn, nid, "prilohy")
        if n["poptavka_id"] != p["id"]:
            raise HTTPException(status_code=404, detail="Návrh nepatří k této poptávce.")
        stavajici = kk.parametry(conn, p["id"])
        casti = kk.casti(conn, p["id"])
    radky = [{**x, "stary": stavajici.get(x["klic"]), "vybrat": predvybrat(x, stavajici.get(x["klic"]))}
             for x in n["vysledek"]["parametry"]]
    return _stranka(request, "ai_prilohy_navrh.html", u, produkt=p["produkt"], p=p, n=n, v=n["vysledek"], radky=radky,
                    zdroj_popis=kk.zdroj_popis, casti_navrh=_casti_navrhu(n["vysledek"], casti), casti=casti)


@router.post("/poptavky/{cislo}/ai/{nid}")
async def prilohy_potvrdit(request: Request, cislo: str, nid: str, u=Depends(auth.pravo("poptavky", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        n = _navrh(conn, nid, "prilohy")
        if n["poptavka_id"] != p["id"]:
            raise HTTPException(status_code=404, detail="Návrh nepatří k této poptávce.")
        vybrane = set(form.getlist("par"))
        pars, _ = _bez_krytiny_mimo_rozsah(conn, p, [x for x in n["vysledek"]["parametry"] if x["klic"] in vybrane])
        zmeny = kk.uloz_parametry(conn, u["email"], p, {x["klic"]: x["hodnota"] for x in pars},
                                  {x["klic"]: ZDROJ_PARAMETRU[x["zdroj"]] for x in pars},
                                  popis_zdroje="Claude z příloh " + ", ".join(n["vstup"].get("soubory", [])),
                                  jistota={x["klic"]: x["jistota"] for x in pars})
        v = n["vysledek"]
        pocet_casti = _uloz_casti(conn, u["email"], p, v, form,
                                  "Claude z příloh " + ", ".join(n["vstup"].get("soubory", [])))
        shrnuti = "Claude – přílohy (" + ", ".join(n["vstup"].get("soubory", [])) + "): " + (v.get("poznamka") or "")
        if v.get("chybi"):
            shrnuti += "\nChybí: " + "; ".join(v["chybi"])
        if v.get("kusovnik"):
            shrnuti += f"\nKusovník z PD: {len(v['kusovnik'])} prvků, " \
                       f"{sum(x.get('m3') or 0 for x in v['kusovnik']):.2f} m³".replace(".", ",")
        pp.udalost(conn, p["id"], u["email"], "poznamka", shrnuti)
        conn.execute("UPDATE ai_navrh SET pouzito = now() WHERE id = %s", (nid,))
    from urllib.parse import quote_plus
    zprava = f"Převzato {len(zmeny)} parametrů z příloh" + (f" a {pocet_casti} částí střechy" if pocet_casti else "")
    return RedirectResponse(f"/poptavky/{cislo}?zprava={quote_plus(zprava)}#parametry", status_code=303)
