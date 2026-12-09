"""Stránky zákazníků a poptávek."""
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import auth, db
from . import poptavky as pp

router = APIRouter()

PRACE = ("obchodnik", "technik")          # zakládají a upravují zákazníky a poptávky
CTENI = PRACE + ("ctenar",)


def _stranka(request, sablona, u, **kontext):
    from .main import stranka
    return stranka(request, sablona, u, muze_pracovat=auth.ma_roli(u, *PRACE), **kontext)


def _zpet(url, **param):
    param = {k: v for k, v in param.items() if v}
    return RedirectResponse(url + ("?" + urlencode(param) if param else ""), status_code=303)


# --- zákazníci

@router.get("/zakaznici")
def zakaznici(request: Request, q: str = "", u=Depends(auth.vyzaduje(*CTENI))):
    with db.spojeni() as conn:
        seznam = pp.zakaznici_hledej(conn, q)
    return _stranka(request, "zakaznici.html", u, seznam=seznam, q=q)


@router.get("/zakaznici/ares")
def zakaznici_ares(ico: str, u=Depends(auth.vyzaduje(*PRACE))):
    try:
        return pp.ares(ico)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)


@router.get("/zakaznici/novy")
def zakaznik_novy(request: Request, pak: str = "", u=Depends(auth.vyzaduje(*PRACE))):
    return _stranka(request, "zakaznik_novy.html", u, z={"typ": "osoba"}, pak=pak, duplicity=[])


@router.post("/zakaznici/novy")
async def zakaznik_novy_ulozit(request: Request, u=Depends(auth.vyzaduje(*PRACE))):
    form = await request.form()
    d = pp.zakaznik_data(form)
    pak = str(form.get("pak", ""))
    with db.spojeni() as conn:
        z, dup = pp.zakaznik_zaloz(conn, u["email"], d, prestoze_email=form.get("prestoze") == "1")
    if z is None:                                       # shoda e-mailu → ukázat a nechat rozhodnout
        return _stranka(request, "zakaznik_novy.html", u, z=d, pak=pak, duplicity=dup)
    if pak == "poptavka":
        return _zpet("/poptavky/nova", zakaznik=z["id"])
    return _zpet(f"/zakaznici/{z['id']}", zprava="Zákazník založen")


@router.get("/zakaznici/{zid}")
def zakaznik_karta(request: Request, zid: int, zprava: str = "", u=Depends(auth.vyzaduje(*CTENI))):
    with db.spojeni() as conn:
        z = pp.zakaznik(conn, zid)
        kontakty = pp.kontakty(conn, zid)
        poptavky = pp.poptavky_seznam(conn, stav="", zakaznik_id=zid)
    return _stranka(request, "zakaznik.html", u, z=z, kontakty=kontakty, poptavky=poptavky, zprava=zprava)


@router.post("/zakaznici/{zid}")
async def zakaznik_ulozit(request: Request, zid: int, u=Depends(auth.vyzaduje(*PRACE))):
    form = await request.form()
    with db.spojeni() as conn:
        pp.zakaznik_uprav(conn, u["email"], zid, pp.zakaznik_data(form))
    return _zpet(f"/zakaznici/{zid}", zprava="Uloženo")


@router.post("/zakaznici/{zid}/kontakt")
async def kontakt_ulozit(request: Request, zid: int, u=Depends(auth.vyzaduje(*PRACE))):
    form = await request.form()
    kid = form.get("kid")
    with db.spojeni() as conn:
        pp.kontakt_uloz(conn, u["email"], zid, pp.kontakt_data(form), int(kid) if kid else None)
    return _zpet(f"/zakaznici/{zid}", zprava="Kontaktní osoba uložena")


@router.post("/zakaznici/{zid}/kontakt/{kid}/smazat")
def kontakt_smazat(zid: int, kid: int, u=Depends(auth.vyzaduje(*PRACE))):
    with db.spojeni() as conn:
        pp.kontakt_smaz(conn, u["email"], zid, kid)
    return _zpet(f"/zakaznici/{zid}", zprava="Kontaktní osoba odebrána")


# --- poptávky

@router.get("/poptavky")
def poptavky(request: Request, q: str = "", stav: str = "otevrene", produkt: str = "", moje: str = "",
             raynet: str = "", u=Depends(auth.vyzaduje(*CTENI))):
    with db.spojeni() as conn:
        seznam = pp.poptavky_seznam(conn, q, stav, produkt, u["email"] if moje else "", raynet=raynet)
    from .kalkulace import STAVY as STAVY_K
    return _stranka(request, "poptavky.html", u, seznam=seznam, q=q, stav=stav, produkt=produkt, moje=moje,
                    raynet=raynet, STAVY_K=STAVY_K)


@router.get("/poptavky/nova")
def poptavka_nova(request: Request, zakaznik: int | None = None, q: str = "", novy: str = "", zprava: str = "",
                  u=Depends(auth.vyzaduje(*PRACE))):
    with db.spojeni() as conn:
        if zakaznik is None:
            nalezeni = pp.zakaznici_hledej(conn, q, limit=30) if q else []
            return _stranka(request, "poptavka_vyber.html", u, q=q, nalezeni=nalezeni)
        z = pp.zakaznik(conn, zakaznik)
        kontakty = pp.kontakty(conn, zakaznik)
        obchodnici = pp.lide_s_rolemi(conn, "obchodnik", "admin")
        technici = pp.lide_s_rolemi(conn, "technik")
    vychozi = {"obchodnik": u["email"] if "obchodnik" in u["role"] else None,
               "technik": u["email"] if "technik" in u["role"] else None, "zdroj": "email"}
    return _stranka(request, "poptavka_nova.html", u, z=z, kontakty=kontakty, p=vychozi,
                    obchodnici=obchodnici, technici=technici, novy=bool(novy), zprava=zprava,
                    doplnit=bool(novy) or pp.zakaznik_neuplny(z), z_form=_z_formular(z))


def _z_formular(z):
    """Údaje zákazníka do formuláře; zástupný název (e-mail, „doplňte“) se vyprázdní, ať ho uživatel vyplní."""
    z = dict(z)
    if pp.NAZEV_DOPLNIT in (z["nazev"] or "") or (z["email"] and z["nazev"] == z["email"]):
        z["nazev"] = ""
    return z


@router.post("/poptavky/nova/zakaznik")
def poptavka_nova_zakaznik(request: Request, klic: str = Form(""), u=Depends(auth.vyzaduje(*PRACE))):
    """Krok 1 nové poptávky: zákazník podle IČO nebo e-mailu (nenalezený se založí automaticky)."""
    from urllib.parse import urlencode
    with db.spojeni() as conn:
        z, novy, kandidati, zprava = pp.zakaznik_podle_klice(conn, u["email"], klic)
    if z is None:
        return _stranka(request, "poptavka_vyber.html", u, q="", nalezeni=kandidati, klic=klic, zprava=zprava)
    return RedirectResponse("/poptavky/nova?" + urlencode({"zakaznik": z["id"], "novy": "1" if novy else "",
                                                           "zprava": zprava}), status_code=303)


@router.post("/poptavky/nova")
async def poptavka_nova_ulozit(request: Request, u=Depends(auth.vyzaduje(*PRACE))):
    form = await request.form()
    try:
        zid = int(form.get("zakaznik_id", ""))
    except ValueError:
        raise HTTPException(status_code=400, detail="Chybí zákazník.")
    with db.spojeni() as conn:
        data = dict(form)
        if form.get("doplnit_zakaznika"):                   # doplnění údajů (automaticky) založeného zákazníka
            d = pp.zakaznik_data(form)
            if pp.NAZEV_DOPLNIT in d["nazev"] or (d["email"] and d["nazev"] == d["email"]):
                raise HTTPException(status_code=400, detail="Doplňte jméno zákazníka (Příjmení Jméno) nebo název firmy.")
            pp.zakaznik_uprav(conn, u["email"], zid, d)
            if pp._text(form.get("kontakt_jmeno")):
                data["kontakt_id"] = str(pp.kontakt_uloz(conn, u["email"], zid, pp.kontakt_data(
                    {"jmeno": form.get("kontakt_jmeno"), "email": form.get("kontakt_email") or None,
                     "telefon": form.get("kontakt_telefon") or ""})))
        p = pp.poptavka_zaloz(conn, u["email"], zid, pp.poptavka_data(conn, data, zid))
    return _zpet(f"/poptavky/{p['cislo']}", zprava=f"Poptávka {p['cislo']} založena")


@router.get("/poptavky/{cislo}")
def poptavka_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.vyzaduje(*CTENI))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        z = pp.zakaznik(conn, p["zakaznik_id"])
        kontakty = pp.kontakty(conn, z["id"])
        historie = pp.historie(conn, p["id"])
        obchodnici = pp.lide_s_rolemi(conn, "obchodnik", "admin")
        technici = pp.lide_s_rolemi(conn, "technik")
        jmena = {r["email"]: r["jmeno"] for r in conn.execute(
            "SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel")}
        from . import kalkulace_web
        kalk = kalkulace_web.kontext_poptavky(conn, p)
        from .chat_web import kontext_chatu
        kalk.update(kontext_chatu(conn, u, p))
        from . import prilohy
        kalk.update(prilohy_seznam=prilohy.seznam(conn, p["id"]), DRUHY_PRILOH=prilohy.DRUHY,
                    ZDROJE_PRILOH=prilohy.ZDROJE, PRO_CLAUDE=prilohy.PRO_CLAUDE, velikost_text=prilohy.velikost_text)
    return _stranka(request, "poptavka.html", u, p=p, z=z, kontakty=kontakty, historie=historie, zprava=zprava,
                    obchodnici=obchodnici, technici=technici, jmena=jmena, **kalk)


@router.post("/poptavky/{cislo}")
async def poptavka_ulozit(request: Request, cislo: str, u=Depends(auth.vyzaduje(*PRACE))):
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        zmena = pp.poptavka_uprav(conn, u["email"], cislo, pp.poptavka_data(conn, form, p["zakaznik_id"]))
    return _zpet(f"/poptavky/{cislo}", zprava="Uloženo" if zmena else "Beze změny")


@router.post("/poptavky/{cislo}/stav")
def poptavka_stav(cislo: str, stav: str = Form(...), poznamka: str = Form(""), u=Depends(auth.vyzaduje(*PRACE))):
    with db.spojeni() as conn:
        pp.poptavka_stav(conn, u["email"], cislo, stav, poznamka)
    return _zpet(f"/poptavky/{cislo}", zprava=f"Stav: {pp.STAVY[stav]}")


@router.post("/poptavky/{cislo}/poznamka")
def poptavka_poznamka(cislo: str, text: str = Form(...), u=Depends(auth.vyzaduje(*PRACE))):
    with db.spojeni() as conn:
        pp.poptavka_poznamka(conn, u["email"], cislo, text)
    return _zpet(f"/poptavky/{cislo}")
