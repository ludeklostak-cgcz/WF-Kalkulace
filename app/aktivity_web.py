"""Úkoly a události: /ukoly, /kalendar, /aktivity/nova, /aktivity/{id}."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request

from . import aktivity as ak
from . import auth, db, kategorie, prava
from .sklad_web import _stranka, _zpet

router = APIRouter()


def _lide(conn):
    return conn.execute("SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel "
                        "WHERE aktivni AND cardinality(role) > 0 ORDER BY jmeno").fetchall()


def _zpet_url(v, vychozi):
    v = (v or "").strip()
    return v if v.startswith("/") and not v.startswith("//") else vychozi


def _over(u, a, akce):
    if not prava.smi(u, "aktivity", akce):
        raise HTTPException(status_code=403, detail="K tomu nemáte oprávnění.")
    if prava.rozsah(u, "aktivity", akce) == "moje" and not ak.je_moje(u, a):
        raise HTTPException(status_code=403, detail="Úkol / událost patří jinému uživateli.")


def _kontext(conn, u):
    return {"lide": _lide(conn), "typy": kategorie.hodnoty(conn, "typ_udalosti"), "DRUHY": ak.DRUHY,
            "PRIORITY": ak.PRIORITY, "STAVY_A": ak.STAVY, "PRIPOMENUTI": ak.PRIPOMENUTI, "KANALY": ak.KANALY,
            "muze_ciselnik": kategorie.muze_pridat(u, "typ_udalosti")}


@router.get("/ukoly")
def ukoly(request: Request, kdo: str = "moje", stav: str = "otevreno", druh: str = "ukol", po_terminu: str = "",
          u=Depends(auth.pravo("aktivity", "cteni"))):
    vlastnik = prava.jen_moje(u, "aktivity")
    with db.spojeni() as conn:
        seznam = ak.seznam(conn, kdo=u["email"] if kdo == "moje" else (kdo if "@" in kdo else None), stav=stav,
                           druh=druh, vlastnik=vlastnik, po_terminu=bool(po_terminu))
        lide = _lide(conn) if not vlastnik else []
        pocty = ak.pocty(conn, u["email"])
    return _stranka(request, "ukoly.html", u, seznam=seznam, kdo=kdo, stav=stav, druh=druh, po_terminu=po_terminu,
                    lide=lide, pocty=pocty, STAVY_A=ak.STAVY, PRIORITY=ak.PRIORITY, ted=dt.datetime.now(ak.PRAHA),
                    muze_zapis=prava.smi(u, "aktivity", "zapis"), muze_uprava=prava.smi(u, "aktivity", "uprava"))


@router.get("/kalendar")
def kalendar(request: Request, tyden: str = "", kdo: str = "moje", u=Depends(auth.pravo("aktivity", "cteni"))):
    try:
        den = dt.date.fromisoformat(tyden) if tyden else None
    except ValueError:
        den = None
    po, dny = ak.tyden(den)
    vlastnik = prava.jen_moje(u, "aktivity")
    with db.spojeni() as conn:
        kal = ak.kalendar(conn, po, kdo=u["email"] if kdo == "moje" else (kdo if "@" in kdo else None),
                          vlastnik=vlastnik)
        lide = _lide(conn) if not vlastnik else []
    return _stranka(request, "kalendar.html", u, kal=kal, dny=dny, po=po, kdo=kdo, lide=lide,
                    dnes=dt.datetime.now(ak.PRAHA).date(), predchozi=po - dt.timedelta(days=7),
                    dalsi=po + dt.timedelta(days=7), muze_zapis=prava.smi(u, "aktivity", "zapis"))


@router.get("/aktivity/nova")
def aktivita_nova(request: Request, druh: str = "ukol", firma: str = "", poptavka: str = "", zakazka: str = "",
                  osoba: str = "", datum: str = "", zpet: str = "", u=Depends(auth.pravo("aktivity", "zapis"))):
    with db.spojeni() as conn:
        predvyplneno = {"druh": druh if druh in ak.DRUHY else "ukol", "resitel": u["email"], "priorita": "normalni",
                        "ucastnici": [], "pripomenout_kanaly": []}
        if firma.isdigit():
            r = conn.execute("SELECT id, nazev FROM zakaznik WHERE id = %s", (int(firma),)).fetchone()
            if r:
                predvyplneno.update(firma_id=r["id"], firma=r["nazev"])
        if osoba.isdigit():
            r = conn.execute("SELECT id, jmeno FROM osoba WHERE id = %s", (int(osoba),)).fetchone()
            if r:
                predvyplneno.update(osoba_id=r["id"], osoba=r["jmeno"])
        if poptavka:
            r = conn.execute("SELECT p.cislo, p.zakaznik_id, z.nazev FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id "
                             "WHERE p.cislo = %s", (poptavka,)).fetchone()
            if r:
                predvyplneno.update(poptavka_cislo=r["cislo"], firma_id=r["zakaznik_id"], firma=r["nazev"])
        if zakazka:
            r = conn.execute("SELECT z.cislo, p.cislo AS pc, p.zakaznik_id, f.nazev FROM zakazka z JOIN poptavka p ON "
                             "p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id WHERE z.cislo = %s",
                             (zakazka,)).fetchone()
            if r:
                predvyplneno.update(zakazka_cislo=r["cislo"], poptavka_cislo=r["pc"], firma_id=r["zakaznik_id"],
                                    firma=r["nazev"])
        try:
            d = dt.date.fromisoformat(datum) if datum else None
        except ValueError:
            d = None
        if d:
            predvyplneno["zacatek"] = dt.datetime.combine(d, dt.time(9, 0), ak.PRAHA)
        ctx = _kontext(conn, u)
    return _stranka(request, "aktivita.html", u, a=predvyplneno, nova=True, zpet=_zpet_url(zpet, ""), **ctx,
                    muze_upravit=True)


@router.post("/aktivity/nova")
async def aktivita_zaloz(request: Request, u=Depends(auth.pravo("aktivity", "zapis"))):
    f = await request.form()
    with db.spojeni() as conn:
        aid = ak.zaloz(conn, u["email"], ak.data(conn, f, u["email"]))
    hotovo = "Úkol založen" if f.get("druh") != "udalost" else "Událost založena"
    return _zpet(_zpet_url(f.get("zpet"), f"/aktivity/{aid}"), hotovo)


@router.get("/aktivity/{aid}")
def aktivita_detail(request: Request, aid: int, zprava: str = "", zpet: str = "",
                    u=Depends(auth.pravo("aktivity", "cteni"))):
    with db.spojeni() as conn:
        a = dict(ak.aktivita(conn, aid))
        _over(u, a, "cteni")
        historie = conn.execute("SELECT * FROM audit WHERE objekt = 'aktivita' AND objekt_id = %s ORDER BY kdy DESC",
                                (str(aid),)).fetchall()
        ctx = _kontext(conn, u)
    muze = prava.smi(u, "aktivity", "uprava") and (prava.rozsah(u, "aktivity", "uprava") == "vse" or ak.je_moje(u, a))
    muze_zrusit = prava.smi(u, "aktivity", "mazani") and (prava.rozsah(u, "aktivity", "mazani") == "vse"
                                                         or ak.je_moje(u, a))
    return _stranka(request, "aktivita.html", u, a=a, nova=False, historie=historie, zprava=zprava,
                    zpet=_zpet_url(zpet, ""), muze_upravit=muze, muze_zrusit=muze_zrusit, **ctx)


@router.post("/aktivity/{aid}")
async def aktivita_uloz(request: Request, aid: int, u=Depends(auth.pravo("aktivity", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        _over(u, ak.aktivita(conn, aid), "uprava")
        ak.uprav(conn, u["email"], aid, ak.data(conn, f, u["email"]))
    return _zpet(f"/aktivity/{aid}", "Uloženo")


@router.post("/aktivity/{aid}/stav")
async def aktivita_stav(request: Request, aid: int, u=Depends(auth.prihlaseny)):
    f = await request.form()
    stav = (f.get("stav") or "").strip()
    with db.spojeni() as conn:
        _over(u, ak.aktivita(conn, aid), "mazani" if stav == "zruseno" else "uprava")
        ak.zmen_stav(conn, u["email"], aid, stav, (f.get("vysledek") or "").strip()[:4000])
    zprava = {"hotovo": "Splněno", "zruseno": "Zrušeno", "otevreno": "Znovu otevřeno"}.get(stav, "Uloženo")
    return _zpet(_zpet_url(f.get("zpet"), f"/aktivity/{aid}"), zprava)
