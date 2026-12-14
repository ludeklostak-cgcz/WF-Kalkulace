"""Úkoly a události: /ukoly, /kalendar, /aktivity/nova, /aktivity/{id}."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request

from . import aktivity as ak
from . import auth, db, kategorie, prava, vybery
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
    from . import mapy
    return {"lide": _lide(conn), "typy": kategorie.hodnoty(conn, "typ_udalosti"), "DRUHY": ak.DRUHY,
            "PRIORITY": ak.PRIORITY, "STAVY_A": ak.STAVY, "PRIPOMENUTI": ak.PRIPOMENUTI, "KANALY": ak.KANALY,
            "VAZBY": {k: {"nazev": v[0], "vyber": v[1]} for k, v in ak.VAZBY.items()
                      if prava.smi(u, vybery.VYBERY[v[1]]["cteni"], "cteni")},
            "odkaz_vazby": ak.odkaz_vazby, "mapy_poskytovatel": mapy.poskytovatel(),
            "muze_ciselnik": kategorie.muze_pridat(u, "typ_udalosti")}


@router.get("/ukoly")
def ukoly(request: Request, kdo: str = "moje", stav: str = "otevreno", druh: str = "ukol", po_terminu: str = "",
          vazba: str = "", u=Depends(auth.pravo("aktivity", "cteni"))):
    vlastnik = prava.jen_moje(u, "aktivity")
    if stav == "kos" and not prava.zvlastni(u, "mazani_aktivit"):
        raise HTTPException(status_code=403, detail="Koš úkolů vidí jen uživatel s právem mazání úkolů a událostí.")
    vz = tuple(vazba.split(":", 1)) if ":" in vazba and vazba.split(":", 1)[0] in ak.VAZBY else None
    with db.spojeni() as conn:
        seznam = ak.seznam(conn, kdo=u["email"] if kdo == "moje" else (kdo if "@" in kdo else None), stav=stav,
                           druh=druh, vlastnik=vlastnik, po_terminu=bool(po_terminu), divak=u["email"], vazba=vz,
                           delegovane=u["email"] if kdo == "delegovane" else None)
        lide = _lide(conn) if not vlastnik else []
        pocty = ak.pocty(conn, u["email"])
    return _stranka(request, "ukoly.html", u, seznam=seznam, kdo=kdo, stav=stav, druh=druh, po_terminu=po_terminu,
                    vazba=vz, VAZBY=ak.VAZBY,
                    lide=lide, pocty=pocty, STAVY_A=ak.STAVY, PRIORITY=ak.PRIORITY, ted=dt.datetime.now(ak.PRAHA),
                    muze_zapis=prava.smi(u, "aktivity", "zapis"), muze_uprava=prava.smi(u, "aktivity", "uprava"))


POHLEDY = {"den": "Den", "pracovni": "Týden (5 dní)", "tyden": "Týden (7 dní)", "mesic": "Měsíc"}


def rozsah_pohledu(pohled, den):
    """→ (první den, počet dní, posun pro ‹ ›, dny k zobrazení)."""
    if pohled == "den":
        return den, 1, dt.timedelta(days=1), [den]
    if pohled == "mesic":
        prvni = den.replace(day=1)
        start = prvni - dt.timedelta(days=prvni.weekday())
        dalsi_m = (prvni + dt.timedelta(days=32)).replace(day=1)
        konec = dalsi_m + dt.timedelta(days=(6 - (dalsi_m - dt.timedelta(days=1)).weekday()))
        n = (konec - start).days
        return start, n, None, [start + dt.timedelta(days=i) for i in range(n)]
    po = den - dt.timedelta(days=den.weekday())
    n = 5 if pohled == "pracovni" else 7
    return po, 7, dt.timedelta(days=7), [po + dt.timedelta(days=i) for i in range(n)]


@router.get("/kalendar")
def kalendar(request: Request, tyden: str = "", datum: str = "", pohled: str = "", kdo: str = "moje",
             u=Depends(auth.pravo("aktivity", "cteni"))):
    if pohled not in POHLEDY:
        pohled = request.cookies.get("wf_kal_pohled", "tyden")
        pohled = pohled if pohled in POHLEDY else "tyden"
    dnes = dt.datetime.now(ak.PRAHA).date()
    try:
        den = dt.date.fromisoformat(datum or tyden) if (datum or tyden) else dnes
    except ValueError:
        den = dnes
    start, n, krok, dny = rozsah_pohledu(pohled, den)
    if pohled == "mesic":
        prvni = den.replace(day=1)
        predchozi = (prvni - dt.timedelta(days=1)).replace(day=1)
        dalsi = (prvni + dt.timedelta(days=32)).replace(day=1)
    else:
        predchozi, dalsi = den - krok, den + krok
    vlastnik = prava.jen_moje(u, "aktivity")
    with db.spojeni() as conn:
        kal = ak.kalendar(conn, start, kdo=u["email"] if kdo == "moje" else (kdo if "@" in kdo else None),
                          vlastnik=vlastnik, dni=n, divak=u["email"])
        lide = _lide(conn) if not vlastnik else []
    odpoved = _stranka(request, "kalendar.html", u, kal=kal, dny=dny, po=start, den=den, kdo=kdo, lide=lide,
                       pohled=pohled, POHLEDY=POHLEDY, dnes=dnes, predchozi=predchozi, dalsi=dalsi,
                       muze_zapis=prava.smi(u, "aktivity", "zapis"))
    odpoved.set_cookie("wf_kal_pohled", pohled, max_age=365 * 86400, samesite="lax")
    return odpoved


@router.get("/aktivity/nova")
def aktivita_nova(request: Request, druh: str = "ukol", firma: str = "", poptavka: str = "", zakazka: str = "",
                  osoba: str = "", datum: str = "", zpet: str = "", vazba: str = "",
                  u=Depends(auth.pravo("aktivity", "zapis"))):
    with db.spojeni() as conn:
        predvyplneno = {"druh": druh if druh in ak.DRUHY else "ukol", "resitel": u["email"], "priorita": "normalni",
                        "ucastnici": [], "pripomenout_kanaly": [], "vazby": []}
        typ, _, zid = vazba.partition(":")
        if typ in ak.VAZBY and zid:
            r = conn.execute(ak.VAZBY[typ][3], (zid,)).fetchone()
            if r:
                predvyplneno["vazby"].append({"typ": typ, "id": r["id"], "nazev": r["nazev"]})
                pr = ak.pripad_vazby(conn, typ, r["id"])
                if pr.get("firma_id") and not firma:
                    firma = str(pr["firma_id"])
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
                predvyplneno["vazby"].append({"typ": "poptavka", "id": r["cislo"], "nazev": f"{r['cislo']} · {r['nazev']}"})
        if zakazka:
            r = conn.execute("SELECT z.cislo, p.cislo AS pc, p.zakaznik_id, f.nazev FROM zakazka z JOIN poptavka p ON "
                             "p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id WHERE z.cislo = %s",
                             (zakazka,)).fetchone()
            if r:
                predvyplneno.update(zakazka_cislo=r["cislo"], poptavka_cislo=r["pc"], firma_id=r["zakaznik_id"],
                                    firma=r["nazev"])
                predvyplneno["vazby"].append({"typ": "zakazka", "id": r["cislo"], "nazev": f"{r['cislo']} · {r['nazev']}"})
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
        if f.get("hotovo"):                                     # zakládá se už splněné
            ak.zmen_stav(conn, u["email"], aid, "hotovo", (f.get("vysledek") or "").strip()[:4000])
    hotovo = "Úkol založen" if f.get("druh") != "udalost" else "Událost založena"
    if f.get("hotovo"):
        hotovo += " jako splněný" if f.get("druh") != "udalost" else " jako proběhlá"
    return _zpet(_zpet_url(f.get("zpet"), f"/aktivity/{aid}"), hotovo)


@router.get("/aktivity/{aid}")
def aktivita_detail(request: Request, aid: int, zprava: str = "", zpet: str = "",
                    u=Depends(auth.pravo("aktivity", "cteni"))):
    with db.spojeni() as conn:
        a = dict(ak.aktivita(conn, aid))
        _over(u, a, "cteni")
        if not ak.vidi(u, a):
            raise HTTPException(status_code=403, detail="Soukromá aktivita jiného uživatele.")
        from . import mapy
        a["misto_odkaz"] = mapy.odkaz(a["misto_lat"], a["misto_lon"], a["misto_zdroj"] or None, a["misto"])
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
        a = ak.aktivita(conn, aid)
        _over(u, a, "uprava")
        if not ak.vidi(u, a):
            raise HTTPException(status_code=403, detail="Soukromá aktivita jiného uživatele.")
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


@router.post("/aktivity/{aid}/kos")
async def aktivita_kos(request: Request, aid: int, u=Depends(auth.prihlaseny)):
    """Smazání do koše a obnovení – zvláštní právo „Mazání úkolů a událostí“ (výchozí jen administrátor)."""
    prava.over_zvlastni(u, "mazani_aktivit")
    f = await request.form()
    obnovit = f.get("akce") == "obnovit"
    with db.spojeni() as conn:
        ak.aktivita(conn, aid)
        (ak.z_kose if obnovit else ak.do_kose)(conn, u["email"], aid)
    if obnovit:
        return _zpet(f"/aktivity/{aid}", "Obnoveno z koše")
    return _zpet(_zpet_url(f.get("zpet"), "/ukoly"), "Smazáno do koše")


@router.get("/api/misto")
def api_misto(q: str = "", u=Depends(auth.pravo("aktivity", "cteni"))):
    """Návrhy míst z map (Google / Mapy.cz podle pravidla „Mapy pro místa“): [{nazev, adresa, typ, lat, lon}]."""
    from fastapi.responses import JSONResponse
    from . import mapy
    q = " ".join((q or "").split())[:200]
    if len(q) < 3:
        return {"poskytovatel": mapy.poskytovatel(), "mista": []}
    try:
        return {"poskytovatel": mapy.poskytovatel(), "mista": mapy.hledej_misto(q)}
    except mapy.ChybaMap as e:
        return JSONResponse({"poskytovatel": mapy.poskytovatel(), "mista": [], "chyba": str(e)}, status_code=200)
