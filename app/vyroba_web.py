"""Stránky výroby: fronta a plán (/vyroba), vytížení zdrojů (/vyroba/vytizeni), číselník zdrojů (/zdroje)
a operace v detailu zakázky."""
from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, db
from . import poptavky as pp
from . import sklad as sk
from . import vyroba as vy
from . import zakazky as zk
from .sklad_web import _cele, _form, _stranka, _zpet

router = APIRouter()

VYROBA_CTENI = ("planovac", "technik", "vyroba", "sklad", "obchodnik", "ctenar")
FRONTA = ("planovac",)                         # zařazení a posun ve frontě (+ administrátor)
OPERACE_UPRAVY = ("planovac", "technik")       # odhad časů operací
HOTOVO = ("planovac", "vyroba")                # operace hotová
ZDROJE_UPRAVY = ("planovac",)                  # číselník zdrojů a odstávky (+ administrátor)


@router.get("/vyroba")
def fronta(request: Request, zprava: str = "", u=Depends(auth.vyzaduje(*VYROBA_CTENI))):
    with db.spojeni() as conn:
        plan = vy.planuj(conn)
        k_zarazeni = [z for z in zk.seznam(conn, "priprava") if zk.brana_otevrena(z)]
        ceka = len(zk.seznam(conn, "ceka_zaloha"))
        pocet_zdroju = len([z for z in plan["zdroje"].values() if z["aktivni"] and z["druh"] != "ceta"])
        return _stranka(request, "vyroba.html", u, plan=plan, k_zarazeni=k_zarazeni, ceka=ceka,
                        pocet_zdroju=pocet_zdroju, STAVY=zk.STAVY, PRODUKTY=pp.PRODUKTY, OPERACE=vy.OPERACE,
                        muze_fronta=auth.ma_roli(u, *FRONTA), zprava=zprava)


@router.get("/vyroba/vytizeni")
def vytizeni(request: Request, tydnu: int = 12, u=Depends(auth.vyzaduje(*VYROBA_CTENI))):
    tydnu = max(4, min(52, tydnu))
    with db.spojeni() as conn:
        plan = vy.planuj(conn)
        return _stranka(request, "vyroba_vytizeni.html", u, plan=plan, vytizeni=vy.vytizeni_tydny(plan, tydnu),
                        tydny=vy.tydny(plan["dnes"], tydnu), tydnu=tydnu, OPERACE=vy.OPERACE)


@router.post("/vyroba/fronta/{cislo}/zaradit")
def zaradit(cislo: str, u=Depends(auth.vyzaduje(*FRONTA))):
    with db.spojeni() as conn:
        vy.zarad_do_fronty(conn, u["email"], cislo)
    return _zpet("/vyroba", f"{cislo} zařazena na konec fronty")


@router.post("/vyroba/fronta/{cislo}/posun")
async def posun(request: Request, cislo: str, u=Depends(auth.vyzaduje(*FRONTA))):
    f = await _form(request)
    with db.spojeni() as conn:
        pred, po = zk.posun_ve_fronte(conn, u["email"], cislo, (f.get("kam") or "").strip())
    zpet = f.get("zpet") if (f.get("zpet") or "").startswith("/") else "/vyroba"
    return _zpet(zpet, f"{cislo}: pozice {pred} → {po}, termíny přepočítány" if pred != po else "")


# --- zdroje

@router.get("/zdroje")
def zdroje_seznam(request: Request, vse: str = "", zprava: str = "", u=Depends(auth.vyzaduje(*VYROBA_CTENI))):
    with db.spojeni() as conn:
        return _stranka(request, "zdroje.html", u, zdroje=vy.zdroje(conn, jen_aktivni=not vse), vse=vse,
                        DRUHY=vy.DRUHY, OPERACE=vy.OPERACE, DNY=vy.DNY, zprava=zprava,
                        muze_upravit=auth.ma_roli(u, *ZDROJE_UPRAVY))


@router.get("/zdroje/novy")
def zdroj_novy(request: Request, druh: str = "stroj", u=Depends(auth.vyzaduje(*ZDROJE_UPRAVY))):
    with db.spojeni() as conn:
        return _stranka(request, "zdroj_form.html", u, z=None, druh=druh if druh in vy.DRUHY else "stroj",
                        sklady=sk.sklady(conn), DRUHY=vy.DRUHY, OPERACE=vy.OPERACE, DNY=vy.DNY)


@router.post("/zdroje/novy")
async def zdroj_zaloz(request: Request, u=Depends(auth.vyzaduje(*ZDROJE_UPRAVY))):
    f = await _form(request)
    with db.spojeni() as conn:
        z = vy.zdroj_zaloz(conn, u["email"], vy.zdroj_data(f))
    return _zpet(f"/zdroje/{z['id']}", "Zdroj založen")


@router.get("/zdroje/{zid}")
def zdroj_detail(request: Request, zid: int, upravit: str = "", zprava: str = "",
                 u=Depends(auth.vyzaduje(*VYROBA_CTENI))):
    with db.spojeni() as conn:
        z = vy.zdroj(conn, zid)
        if upravit and auth.ma_roli(u, *ZDROJE_UPRAVY):
            return _stranka(request, "zdroj_form.html", u, z=z, druh=z["druh"], sklady=sk.sklady(conn),
                            DRUHY=vy.DRUHY, OPERACE=vy.OPERACE, DNY=vy.DNY)
        plan = vy.planuj(conn)
        return _stranka(request, "zdroj.html", u, z=z, volna=vy.volna(conn, zid, od=plan["dnes"]),
                        operace=sorted(plan["operace"].get(zid, []), key=lambda x: (x["od"], x["zakazka"]["fronta_poradi"])),
                        vytizeni=vy.vytizeni_tydny(plan, 12).get(zid, []), DRUHY=vy.DRUHY, OPERACE=vy.OPERACE,
                        DNY=vy.DNY, zprava=zprava, muze_upravit=auth.ma_roli(u, *ZDROJE_UPRAVY))


@router.post("/zdroje/{zid}")
async def zdroj_uloz(request: Request, zid: int, u=Depends(auth.vyzaduje(*ZDROJE_UPRAVY))):
    f = await _form(request)
    with db.spojeni() as conn:
        vy.zdroj_uprav(conn, u["email"], zid, vy.zdroj_data(f))
    return _zpet(f"/zdroje/{zid}", "Uloženo")


@router.post("/zdroje/{zid}/volno")
async def zdroj_volno(request: Request, zid: int, u=Depends(auth.vyzaduje(*ZDROJE_UPRAVY))):
    f = await _form(request)
    od = sk.datum(f.get("od"), "Od")
    do = sk.datum(f.get("do"), "Do") if f.get("do") else od
    with db.spojeni() as conn:
        vy.volno_pridej(conn, u["email"], zid, od, do, sk.cislo(f.get("hodin"), "Hodin v těch dnech") or 0,
                        f.get("duvod"))
    return _zpet(f"/zdroje/{zid}", "Odstávka zapsána, plán přepočítán")


@router.post("/zdroje/{zid}/volno/{vid}/smazat")
def zdroj_volno_smaz(zid: int, vid: int, u=Depends(auth.vyzaduje(*ZDROJE_UPRAVY))):
    with db.spojeni() as conn:
        vy.volno_smaz(conn, u["email"], zid, vid)
    return _zpet(f"/zdroje/{zid}", "Odstávka smazána")


# --- operace zakázky

@router.post("/zakazky/{cislo}/operace")
async def zakazka_operace(request: Request, cislo: str, u=Depends(auth.vyzaduje(*OPERACE_UPRAVY))):
    f = await _form(request)
    radky = {}
    for druh, nazev in vy.OPERACE.items():
        if f"h_{druh}" in f:
            radky[druh] = (sk.cislo(f.get(f"h_{druh}"), nazev),
                           _cele(f.get(f"z_{druh}"), "zdroj") if f.get(f"z_{druh}") else None)
    with db.spojeni() as conn:
        zmeny = vy.uloz_operace(conn, u["email"], cislo, radky)
    return _zpet(f"/zakazky/{cislo}", "Časy operací uloženy" if zmeny else "Beze změny")


@router.post("/zakazky/{cislo}/operace/{oid}/hotovo")
async def zakazka_operace_hotovo(request: Request, cislo: str, oid: int, u=Depends(auth.vyzaduje(*HOTOVO))):
    f = await _form(request)
    with db.spojeni() as conn:
        vy.oznac_hotovo(conn, u["email"], cislo, oid, f.get("hotovo") != "0")
    return _zpet(f"/zakazky/{cislo}", "Uloženo")


def detail_zakazky(conn, z, u):
    """Kontext pro kartu Výroba v detailu zakázky."""
    plan = vy.planuj(conn)
    seznam = vy.zdroje(conn)
    return {"vyr_operace": vy.operace(conn, z["id"]), "vyr_plan": vy.plan_zakazky(plan, z["id"]),
            "vyr_zdroje": seznam, "vyr_vychozi": {d: vy.vychozi_zdroj(seznam, d, z["sklad_id"]) for d in vy.OPERACE},
            "OPERACE": vy.OPERACE, "muze_operace": auth.ma_roli(u, *OPERACE_UPRAVY),
            "muze_hotovo": auth.ma_roli(u, *HOTOVO), "muze_fronta": auth.ma_roli(u, *FRONTA)}
