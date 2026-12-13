"""Stránky výroby: fronta a plán (/vyroba), vytížení zdrojů (/vyroba/vytizeni), číselník zdrojů (/zdroje)
a operace v detailu zakázky."""
from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, db, prava
from . import poptavky as pp
from . import sklad as sk
from . import strediska as st
from . import vyroba as vy
from . import zakazky as zk
from .sklad_web import _cele, _ctx, _form, _stranka, _zpet

router = APIRouter()


@router.get("/vyroba")
def fronta(request: Request, zprava: str = "", u=Depends(auth.pravo("vyroba", "cteni"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "vyroba")
        plan = vy.planuj(conn)
        fronta = [x for x in plan["zakazky"] if vy.v_pohledu(x, ctx["ids"])]
        k_zarazeni = [z for z in zk.seznam(conn, "priprava", strediska=ctx["ids"]) if zk.brana_otevrena(z)]
        ceka = len(zk.seznam(conn, "ceka_zaloha", strediska=ctx["ids"]))
        pocet_zdroju = len([z for z in plan["zdroje"].values() if z["aktivni"] and z["druh"] != "ceta"
                            and z["stredisko_id"] in ctx["ids"]])
        return _stranka(request, "vyroba.html", u, plan=plan, fronta=fronta, k_zarazeni=k_zarazeni, ceka=ceka, STR=ctx,
                        pocet_zdroju=pocet_zdroju, STAVY=zk.STAVY, PRODUKTY=pp.PRODUKTY, OPERACE=vy.OPERACE,
                        muze_fronta=prava.zvlastni(u, "schvaleni_planu"),
                        muze_zaradit=prava.zvlastni(u, "zarazeni_vyroby"), zprava=zprava)


@router.get("/vyroba/vytizeni")
def vytizeni(request: Request, tydnu: int = 12, u=Depends(auth.pravo("vyroba", "cteni"))):
    tydnu = max(4, min(52, tydnu))
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "vyroba")
        plan = vy.planuj(conn)
        return _stranka(request, "vyroba_vytizeni.html", u, plan=plan, STR=ctx,
                        vytizeni=vy.vytizeni_tydny(plan, tydnu, ctx["ids"]),
                        tydny=vy.tydny(plan["dnes"], tydnu), tydnu=tydnu, OPERACE=vy.OPERACE)


@router.post("/vyroba/fronta/{cislo}/zaradit")
def zaradit(cislo: str, u=Depends(auth.zvlastni("zarazeni_vyroby"))):
    with db.spojeni() as conn:
        vy.zarad_do_fronty(conn, u["email"], cislo)
    return _zpet("/vyroba", f"{cislo} zařazena na konec fronty")


@router.post("/vyroba/fronta/{cislo}/posun")
async def posun(request: Request, cislo: str, u=Depends(auth.zvlastni("schvaleni_planu"))):
    f = await _form(request)
    with db.spojeni() as conn:
        pred, po = zk.posun_ve_fronte(conn, u["email"], cislo, (f.get("kam") or "").strip(),
                                      (f.get("vedle") or "").strip() or None)
    zpet = f.get("zpet") if (f.get("zpet") or "").startswith("/") else "/vyroba"
    return _zpet(zpet, f"{cislo}: pozice {pred} → {po}, termíny přepočítány" if pred != po else "")


# --- zdroje

@router.get("/zdroje")
def zdroje_seznam(request: Request, vse: str = "", zprava: str = "", u=Depends(auth.pravo("zdroje", "cteni"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "zdroje")
        return _stranka(request, "zdroje.html", u, zdroje=vy.zdroje(conn, jen_aktivni=not vse, strediska=ctx["ids"]),
                        vse=vse, STR=ctx,
                        DRUHY=vy.DRUHY, OPERACE=vy.OPERACE, DNY=vy.DNY, zprava=zprava,
                        muze_upravit=prava.smi(u, "zdroje", "zapis"))


@router.get("/zdroje/novy")
def zdroj_novy(request: Request, druh: str = "stroj", u=Depends(auth.pravo("zdroje", "zapis"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "zdroje")
        return _stranka(request, "zdroj_form.html", u, z=None, druh=druh if druh in vy.DRUHY else "stroj", STR=ctx,
                        strediska=st.pristupna(conn, u, "zdroje", "zapis"), DRUHY=vy.DRUHY, OPERACE=vy.OPERACE,
                        DNY=vy.DNY)


@router.post("/zdroje/novy")
async def zdroj_zaloz(request: Request, u=Depends(auth.pravo("zdroje", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        d = vy.zdroj_data(f)
        st.over_stredisko(conn, u, "zdroje", "zapis", [d["stredisko_id"]] if d["stredisko_id"] else [])
        z = vy.zdroj_zaloz(conn, u["email"], d)
    return _zpet(f"/zdroje/{z['id']}", "Zdroj založen")


@router.get("/zdroje/{zid}")
def zdroj_detail(request: Request, zid: int, upravit: str = "", zprava: str = "",
                 u=Depends(auth.pravo("zdroje", "cteni"))):
    with db.spojeni() as conn:
        z = vy.zdroj(conn, zid)
        ctx = _ctx(conn, request, u, "zdroje")
        st.over_stredisko(conn, u, "zdroje", "cteni", [z["stredisko_id"]] if z["stredisko_id"] else [])
        if upravit and prava.smi(u, "zdroje", "uprava"):
            firma = conn.execute("SELECT nazev FROM zakaznik WHERE id = %s", (z["firma_id"],)).fetchone() if z["firma_id"] else None
            return _stranka(request, "zdroj_form.html", u, z=z, druh=z["druh"], firma_nazev=firma["nazev"] if firma else "",
                            strediska=st.pristupna(conn, u, "zdroje", "uprava"), STR=ctx,
                            DRUHY=vy.DRUHY, OPERACE=vy.OPERACE, DNY=vy.DNY)
        plan = vy.planuj(conn)
        montaze_cety = None
        if z["druh"] == "ceta" and prava.smi(u, "montaze", "cteni"):
            from . import montaze as mo
            montaze_cety = {"seznam": mo.seznam(conn, "vse", ceta_id=zid, limit=50), "STAVY": mo.STAVY, "BARVY": mo.BARVY}
        return _stranka(request, "zdroj.html", u, z=z, volna=vy.volna(conn, zid, od=plan["dnes"]), STR=ctx,
                        montaze_cety=montaze_cety,
                        operace=sorted(plan["operace"].get(zid, []), key=lambda x: (x["od"], x["zakazka"]["fronta_poradi"])),
                        vytizeni=vy.vytizeni_tydny(plan, 12).get(zid, []), DRUHY=vy.DRUHY, OPERACE=vy.OPERACE,
                        DNY=vy.DNY, zprava=zprava, muze_upravit=prava.smi(u, "zdroje", "uprava"),
                        muze_odstavky=prava.smi(u, "zdroje", "zapis"), muze_smazat=prava.smi(u, "zdroje", "mazani"))


@router.post("/zdroje/{zid}")
async def zdroj_uloz(request: Request, zid: int, u=Depends(auth.pravo("zdroje", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        d = vy.zdroj_data(f)
        puvodni = vy.zdroj(conn, zid)
        for sid in {puvodni["stredisko_id"], d["stredisko_id"]} - {None}:
            st.over_stredisko(conn, u, "zdroje", "uprava", [sid])
        if puvodni["aktivni"] and not d["aktivni"]:
            prava.over(u, "zdroje", "mazani")                  # vyřazení zdroje = právo mazání
        vy.zdroj_uprav(conn, u["email"], zid, d)
    return _zpet(f"/zdroje/{zid}", "Uloženo")


@router.post("/zdroje/{zid}/volno")
async def zdroj_volno(request: Request, zid: int, u=Depends(auth.pravo("zdroje", "zapis"))):
    f = await _form(request)
    od = sk.datum(f.get("od"), "Od")
    do = sk.datum(f.get("do"), "Do") if f.get("do") else od
    with db.spojeni() as conn:
        st.over_stredisko(conn, u, "zdroje", "zapis", [x for x in [vy.zdroj(conn, zid)["stredisko_id"]] if x])
        vy.volno_pridej(conn, u["email"], zid, od, do, sk.cislo(f.get("hodin"), "Hodin v těch dnech") or 0,
                        f.get("duvod"))
    return _zpet(f"/zdroje/{zid}", "Odstávka zapsána, plán přepočítán")


@router.post("/zdroje/{zid}/volno/{vid}/smazat")
def zdroj_volno_smaz(zid: int, vid: int, u=Depends(auth.pravo("zdroje", "mazani"))):
    with db.spojeni() as conn:
        st.over_stredisko(conn, u, "zdroje", "mazani", [x for x in [vy.zdroj(conn, zid)["stredisko_id"]] if x])
        vy.volno_smaz(conn, u["email"], zid, vid)
    return _zpet(f"/zdroje/{zid}", "Odstávka smazána")


# --- operace zakázky

@router.post("/zakazky/{cislo}/operace")
async def zakazka_operace(request: Request, cislo: str, u=Depends(auth.pravo("vyroba", "uprava"))):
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
async def zakazka_operace_hotovo(request: Request, cislo: str, oid: int, u=Depends(auth.pravo("vyroba", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        vy.oznac_hotovo(conn, u["email"], cislo, oid, f.get("hotovo") != "0")
    return _zpet(f"/zakazky/{cislo}", "Uloženo")


def detail_zakazky(conn, z, u):
    """Kontext pro kartu Výroba v detailu zakázky."""
    plan = vy.planuj(conn)
    seznam = vy.zdroje(conn)
    return {"vyr_operace": vy.operace(conn, z["id"]), "vyr_plan": vy.plan_zakazky(plan, z["id"]),
            "vyr_zdroje": seznam, "vyr_vychozi": {d: vy.vychozi_zdroj(seznam, d, z["stredisko_id"]) for d in vy.OPERACE},
            "OPERACE": vy.OPERACE, "muze_operace": prava.smi(u, "vyroba", "uprava"),
            "muze_hotovo": prava.smi(u, "vyroba", "zapis"), "muze_fronta": prava.zvlastni(u, "schvaleni_planu"),
            "muze_zaradit": prava.zvlastni(u, "zarazeni_vyroby")}


@router.post("/zdroje/{zid}/portal-odhlasit")
def zdroj_portal_odhlasit(zid: int, u=Depends(auth.pravo("zdroje", "uprava"))):
    from . import portal
    with db.spojeni() as conn:
        z = vy.zdroj(conn, zid)
        if z["druh"] != "ceta":
            raise HTTPException(status_code=400, detail="Portál je jen pro montážní čety.")
        portal.odhlas_vsude(conn, u["email"], zid)
    return _zpet(f"/zdroje/{zid}", "Četa je odhlášená z portálu na všech zařízeních")
