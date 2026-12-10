"""Stránky skladu (/sklad) a zakázek (/zakazky)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import auth, db
from . import poptavky as pp
from . import sklad as sk
from . import zakazky as zk

router = APIRouter()

SKLAD_CTENI = ("sklad", "planovac", "technik", "obchodnik", "vyroba", "ctenar")
SKLAD_UPRAVY = ("sklad",)                       # karty, příjem, převod, inventura (+ administrátor)
VYDEJ = ("sklad", "vyroba")
ZAKAZKY_CTENI = ("obchodnik", "technik", "planovac", "sklad", "vyroba", "ctenar")
ZAKAZKY_PRACE = ("planovac", "technik", "obchodnik")   # stav, termíny, rezervace
CENY = ("sklad", "planovac", "technik", "obchodnik", "ctenar", "spravce_cen")   # výroba ceny nevidí


def _stranka(request, sablona, u, **kontext):
    from .main import stranka
    return stranka(request, sablona, u, **kontext)


def vidi_ceny(u):
    return auth.ma_roli(u, *CENY)


async def _form(request):
    return dict(await request.form())


def _zpet(url, zprava=""):
    oddel = "&" if "?" in url else "?"
    return RedirectResponse(url + (f"{oddel}zprava={quote(zprava)}" if zprava else ""), status_code=303)


def _cele(v, nazev):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"Vyberte {nazev}.")


def _minima(form, sklady):
    return {s["id"]: sk.cislo(form.get(f"min_{s['id']}"), f"Minimální zásoba {s['nazev']}") or 0 for s in sklady}


def _dodavatele(conn):
    return conn.execute("SELECT nazev FROM dodavatel WHERE aktivni ORDER BY nazev").fetchall()


# --- sklad

@router.get("/sklad")
def sklad_prehled(request: Request, q: str = "", druh: str = "", minimum: str = "", zprava: str = "",
                  u=Depends(auth.vyzaduje(*SKLAD_CTENI))):
    with db.spojeni() as conn:
        karty = sk.seznam(conn, q.strip(), druh, pod_minimem=bool(minimum))
        return _stranka(request, "sklad.html", u, karty=karty, sklady=sk.sklady(conn), druhy=sk.druhy(conn),
                        q=q, druh=druh, minimum=minimum, zprava=zprava, muze_upravit=auth.ma_roli(u, *SKLAD_UPRAVY),
                        ceny=vidi_ceny(u))


@router.get("/sklad/karta/nova")
def karta_nova(request: Request, u=Depends(auth.vyzaduje(*SKLAD_UPRAVY))):
    with db.spojeni() as conn:
        return _stranka(request, "sklad_karta_form.html", u, k=None, sklady=sk.sklady(conn), minima={},
                        druhy=sk.druhy(conn), dodavatele=_dodavatele(conn))


@router.post("/sklad/karta/nova")
async def karta_zaloz(request: Request, u=Depends(auth.vyzaduje(*SKLAD_UPRAVY))):
    form = await _form(request)
    with db.spojeni() as conn:
        k = sk.karta_zaloz(conn, u["email"], sk.karta_data(form), _minima(form, sk.sklady(conn)))
    return _zpet(f"/sklad/karta/{k['id']}", "Karta založena – zadejte počáteční stav")


@router.get("/sklad/karta/{kid}")
def karta_detail(request: Request, kid: int, zprava: str = "", upravit: str = "",
                 u=Depends(auth.vyzaduje(*SKLAD_CTENI))):
    with db.spojeni() as conn:
        k = sk.karta(conn, kid)
        stavy = sk.stav(conn, kid)
        rez = conn.execute(
            "SELECT r.*, z.cislo, s.nazev AS sklad_nazev FROM rezervace r JOIN zakazka z ON z.id = r.zakazka_id "
            "JOIN sklad s ON s.id = r.sklad_id WHERE r.karta_id = %s AND r.stav = 'aktivni' ORDER BY r.potreba_do "
            "NULLS LAST, r.id", (kid,)).fetchall()
        if upravit and auth.ma_roli(u, *SKLAD_UPRAVY):
            return _stranka(request, "sklad_karta_form.html", u, k=k, sklady=sk.sklady(conn),
                            minima={s["sklad_id"]: s["min_zasoba"] for s in stavy}, druhy=sk.druhy(conn),
                            dodavatele=_dodavatele(conn))
        zakazky = zk.seznam(conn) if auth.ma_roli(u, *VYDEJ) else []
        return _stranka(request, "sklad_karta.html", u, k=k, stavy=stavy, rezervace=rez,
                        pohyby=sk.pohyby(conn, kid=kid, limit=200), sklady=sk.sklady(conn), zprava=zprava,
                        zakazky=zakazky, muze_upravit=auth.ma_roli(u, *SKLAD_UPRAVY),
                        muze_vydat=auth.ma_roli(u, *VYDEJ), ceny=vidi_ceny(u), DRUHY=sk.DRUHY_POHYBU)


@router.post("/sklad/karta/{kid}")
async def karta_uloz(request: Request, kid: int, u=Depends(auth.vyzaduje(*SKLAD_UPRAVY))):
    form = await _form(request)
    with db.spojeni() as conn:
        sk.karta_uprav(conn, u["email"], kid, sk.karta_data(form), _minima(form, sk.sklady(conn)))
    return _zpet(f"/sklad/karta/{kid}", "Karta uložena")


@router.post("/sklad/karta/{kid}/prijem")
async def karta_prijem(request: Request, kid: int, u=Depends(auth.vyzaduje(*SKLAD_UPRAVY))):
    f = await _form(request)
    with db.spojeni() as conn:
        p = sk.prijem(conn, u["email"], kid, _cele(f.get("sklad_id"), "sklad"),
                      sk.cislo(f.get("mnozstvi"), "Množství", povinne=True, kladne=True),
                      jednotka=f.get("jednotka") or "mj", ks_na_mj=sk.cislo(f.get("ks_na_mj"), "Kusů na jednotku"),
                      cena=sk.cislo(f.get("cena"), "Cena"), cena_za=f.get("cena_za") or "mj",
                      den=sk.datum(f.get("datum")), dodavatel=(f.get("dodavatel") or "").strip(),
                      doklad=(f.get("doklad") or "").strip(), kurz_rucne=sk.cislo(f.get("kurz"), "Kurz"),
                      druh=f.get("druh") or "prijem", poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", f"{sk.DRUHY_POHYBU[p['druh']]}: +{sk._fmt(p['kusy'])} ks")


@router.post("/sklad/karta/{kid}/vydej")
async def karta_vydej(request: Request, kid: int, u=Depends(auth.vyzaduje(*VYDEJ))):
    f = await _form(request)
    with db.spojeni() as conn:
        zid = None
        if f.get("zakazka"):
            z = zk.zakazka(conn, f["zakazka"])
            zk._over_branu(z)
            zid = z["id"]
        p = sk.vydej(conn, u["email"], kid, _cele(f.get("sklad_id"), "sklad"),
                     sk.cislo(f.get("kusy"), "Kusy", povinne=True, kladne=True), zakazka_id=zid,
                     den=sk.datum(f.get("datum")), poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", f"Výdej {sk._fmt(-p['kusy'])} ks" + (f" do {f['zakazka']}" if zid else ""))


@router.post("/sklad/karta/{kid}/prevod")
async def karta_prevod(request: Request, kid: int, u=Depends(auth.vyzaduje(*SKLAD_UPRAVY))):
    f = await _form(request)
    with db.spojeni() as conn:
        sk.prevod(conn, u["email"], kid, _cele(f.get("z_sklad"), "zdrojový sklad"),
                  _cele(f.get("do_sklad"), "cílový sklad"), sk.cislo(f.get("kusy"), "Kusy", povinne=True, kladne=True),
                  den=sk.datum(f.get("datum")), kurz_rucne=sk.cislo(f.get("kurz"), "Kurz"),
                  poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", "Převod zapsán")


@router.post("/sklad/karta/{kid}/inventura")
async def karta_inventura(request: Request, kid: int, u=Depends(auth.vyzaduje(*SKLAD_UPRAVY))):
    f = await _form(request)
    with db.spojeni() as conn:
        p = sk.inventura(conn, u["email"], kid, _cele(f.get("sklad_id"), "sklad"),
                         sk.cislo(f.get("skutecne"), "Skutečný stav", povinne=True),
                         cena_ks=sk.cislo(f.get("cena_ks"), "Cena za kus"), den=sk.datum(f.get("datum")),
                         poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", "Stav souhlasí, nic se nezměnilo" if p is None else
                 f"Inventura: rozdíl {sk._fmt(p['kusy'])} ks")


@router.get("/sklad/pohyby")
def sklad_pohyby(request: Request, sklad: int = 0, u=Depends(auth.vyzaduje(*SKLAD_CTENI))):
    with db.spojeni() as conn:
        return _stranka(request, "sklad_pohyby.html", u, pohyby=sk.pohyby(conn, sid=sklad or None, limit=500),
                        sklady=sk.sklady(conn), vybrany=sklad, ceny=vidi_ceny(u), DRUHY=sk.DRUHY_POHYBU)


# --- zakázky

@router.get("/zakazky")
def zakazky_seznam(request: Request, stav: str = "otevrene", q: str = "", u=Depends(auth.vyzaduje(*ZAKAZKY_CTENI))):
    with db.spojeni() as conn:
        return _stranka(request, "zakazky.html", u, zakazky=zk.seznam(conn, stav, q.strip()), stav=stav, q=q,
                        STAVY=zk.STAVY, ceny=vidi_ceny(u))


@router.get("/zakazky/{cislo}")
def zakazka_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.vyzaduje(*ZAKAZKY_CTENI))):
    with db.spojeni() as conn:
        z = zk.detail(conn, cislo)
        if z is None:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
        rez = zk.rezervace(conn, z["id"])
        stavy_rez = {(r["karta_id"], r["sklad_id"]): sk.stav(conn, r["karta_id"], r["sklad_id"])
                     for r in rez if r["stav"] == "aktivni"}
        karty = sk.seznam(conn) if auth.ma_roli(u, *ZAKAZKY_PRACE) else []
        from .vyroba_web import detail_zakazky
        vyr = detail_zakazky(conn, z, u)
        return _stranka(request, "zakazka.html", u, **vyr, z=z, rezervace=rez, stavy_rez=stavy_rez,
                        vydano=zk.vydany_material(conn, z["id"]), udalosti=zk.udalosti(conn, z["id"]),
                        sklady=sk.sklady(conn), karty=karty, STAVY=zk.STAVY, PORADI=zk.PORADI,
                        brana=zk.brana_otevrena(z), zprava=zprava, ceny=vidi_ceny(u),
                        muze_pracovat=auth.ma_roli(u, *ZAKAZKY_PRACE), muze_vydat=auth.ma_roli(u, *VYDEJ),
                        admin="admin" in u["role"], PRODUKTY=pp.PRODUKTY)


@router.post("/zakazky/{cislo}/stav")
async def zakazka_stav(request: Request, cislo: str, u=Depends(auth.vyzaduje(*ZAKAZKY_PRACE))):
    f = await _form(request)
    with db.spojeni() as conn:
        zk.zmen_stav(conn, u["email"], cislo, f.get("stav"), (f.get("poznamka") or "").strip())
    return _zpet(f"/zakazky/{cislo}", f"Stav: {zk.STAVY.get(f.get('stav'), '')}")


@router.post("/zakazky/{cislo}/nastaveni")
async def zakazka_nastaveni(request: Request, cislo: str, u=Depends(auth.vyzaduje(*ZAKAZKY_PRACE))):
    f = await _form(request)
    with db.spojeni() as conn:
        zk.nastav(conn, u["email"], cislo, {
            "sklad_id": int(f["sklad_id"]) if f.get("sklad_id") else None,
            "termin_vyroby": sk.datum(f.get("termin_vyroby")) if f.get("termin_vyroby") else None,
            "termin_expedice": sk.datum(f.get("termin_expedice")) if f.get("termin_expedice") else None,
            "material_od": sk.datum(f.get("material_od")) if f.get("material_od") else None,
            "poznamka": f.get("poznamka")})
    return _zpet(f"/zakazky/{cislo}", "Uloženo")


@router.post("/zakazky/{cislo}/zaloha")
async def zakazka_zaloha(request: Request, cislo: str, u=Depends(auth.vyzaduje())):
    """Ruční zápis uhrazené zálohy – jen administrátor (běžně ji hlásí iDoklad přes Make)."""
    f = await _form(request)
    with db.spojeni() as conn:
        zk.zapis_zalohu(conn, u["email"], cislo, sk.datum(f.get("datum")), (f.get("doklad") or "").strip(),
                        sk.cislo(f.get("castka"), "Částka"), "ručně")
    return _zpet(f"/zakazky/{cislo}", "Záloha zapsána, zakázka je v přípravě výroby")


@router.post("/zakazky/{cislo}/vyjimka")
async def zakazka_vyjimka(request: Request, cislo: str, u=Depends(auth.vyzaduje())):
    f = await _form(request)
    with db.spojeni() as conn:
        zk.vyjimka(conn, u["email"], cislo, f.get("duvod"))
    return _zpet(f"/zakazky/{cislo}", "Výjimka zapsána")


@router.post("/zakazky/{cislo}/rezervace")
async def zakazka_rezervace(request: Request, cislo: str, u=Depends(auth.vyzaduje(*ZAKAZKY_PRACE))):
    f = await _form(request)
    with db.spojeni() as conn:
        _, chybi = zk.rezervuj(conn, u["email"], cislo, _cele(f.get("karta_id"), "skladovou kartu"),
                               _cele(f.get("sklad_id"), "sklad"),
                               sk.cislo(f.get("kusy"), "Kusy", povinne=True, kladne=True),
                               sk.datum(f.get("potreba_do")) if f.get("potreba_do") else None)
    return _zpet(f"/zakazky/{cislo}", "Rezervováno" + (f" – chybí {sk._fmt(chybi)} ks, je potřeba objednat"
                                                        if chybi else ""))


@router.post("/zakazky/{cislo}/rezervace/{rid}/zrusit")
def zakazka_rezervace_zrus(cislo: str, rid: int, u=Depends(auth.vyzaduje(*ZAKAZKY_PRACE))):
    with db.spojeni() as conn:
        zk.zrus_rezervaci(conn, u["email"], cislo, rid)
    return _zpet(f"/zakazky/{cislo}", "Rezervace zrušena")


@router.post("/zakazky/{cislo}/rezervace/{rid}/vydej")
async def zakazka_rezervace_vydej(request: Request, cislo: str, rid: int, u=Depends(auth.vyzaduje(*VYDEJ))):
    f = await _form(request)
    with db.spojeni() as conn:
        z = zk.zakazka(conn, cislo)
        zk._over_branu(z)
        r = conn.execute("SELECT * FROM rezervace WHERE id = %s AND zakazka_id = %s AND stav = 'aktivni'",
                         (rid, z["id"])).fetchone()
        if r is None:
            raise HTTPException(status_code=404, detail="Aktivní rezervace nenalezena.")
        kusy = sk.cislo(f.get("kusy"), "Kusy", kladne=True) or (r["kusy"] - r["vydano"])
        sk.vydej(conn, u["email"], r["karta_id"], r["sklad_id"], kusy, zakazka_id=z["id"], rezervace_id=rid)
        zk.udalost(conn, z["id"], u["email"], "material", f"Vydáno {sk._fmt(kusy)} ks z rezervace")
    return _zpet(f"/zakazky/{cislo}", f"Vydáno {sk._fmt(kusy)} ks")
