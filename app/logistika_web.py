"""Logistika: /logistika (přepravy v mřížce), nová přeprava (i ze zakázky a objednávky), detail s poptávkou
dopravcům, nabídkami, výběrem a objednávkou, stavy a náklady."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse

from . import auth, brany, db, logistika as lg, prava
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


def _kontext(u):
    return {"TYPY": lg.TYPY, "STAVY": lg.STAVY, "STAVY_N": lg.STAVY_NABIDKY, "POZADAVKY": lg.POZADAVKY, "MENY": lg.MENY,
            "ceny": prava.zvlastni(u, "ceny") or prava.smi(u, "logistika", "uprava"),
            "muze_zapis": prava.smi(u, "logistika", "zapis"), "muze_uprava": prava.smi(u, "logistika", "uprava"),
            "muze_mazani": prava.smi(u, "logistika", "mazani")}


def _strediska(conn):
    return conn.execute("SELECT id, nazev FROM stredisko WHERE aktivni ORDER BY poradi, nazev").fetchall()


@router.get("/logistika")
def prepravy(request: Request, stav: str = "", typ: str = "", q: str = "", zprava: str = "",
             u=Depends(auth.pravo("logistika", "cteni"))):
    with db.spojeni() as conn:
        seznam = lg.seznam(conn, stav, typ, q.strip())
        souhrn = lg.souhrn(conn)
    return _stranka(request, "logistika.html", u, seznam=seznam, souhrn=souhrn, stav=stav, typ=typ, q=q, zprava=zprava,
                    **_kontext(u))


@router.get("/logistika/dopravci")
def dopravci(request: Request, u=Depends(auth.pravo("logistika", "cteni"))):
    with db.spojeni() as conn:
        d = lg.dopravci(conn)
    return _stranka(request, "logistika_dopravci.html", u, dopravci=d, **_kontext(u))


@router.get("/logistika/nova")
def nova(request: Request, zakazka: str = "", objednavka: str = "", typ: str = "",
         u=Depends(auth.pravo("logistika", "zapis"))):
    with db.spojeni() as conn:
        v = lg.predvyplnit(conn, zakazka.strip().upper(), objednavka.strip().upper())
        if typ in lg.TYPY and not (zakazka or objednavka):
            v["typ"] = typ
        st = _strediska(conn)
    return _stranka(request, "preprava.html", u, p=None, v=v, strediska=st, nabidky=[], dopravci=[], udalosti=[],
                    **_kontext(u))


@router.post("/logistika/nova")
async def nova_uloz(request: Request, u=Depends(auth.pravo("logistika", "zapis"))):
    form = await request.form()
    f = dict(form)
    with db.spojeni() as conn:
        _, cislo = lg.zaloz(conn, u["email"], f, form.getlist("pozadavky"))
    return _zpet(f"/logistika/{cislo}", "Přeprava založena – vyberte dopravce a pošlete poptávku")


@router.get("/logistika/{cislo}")
def detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("logistika", "cteni"))):
    with db.spojeni() as conn:
        p = lg.podle_cisla(conn, cislo)
        n = lg.nabidky(conn, p["id"])
        return _stranka(request, "preprava.html", u, p=p, v=p, strediska=_strediska(conn), nabidky=n,
                        dopravci=lg.dopravci(conn), poptani={x["dopravce_id"] for x in n},
                        udalosti=lg.udalosti(conn, p["id"]), graph=brany.graph_zapnuto(), zprava=zprava,
                        **_kontext(u))


@router.post("/logistika/{cislo}")
async def uloz(request: Request, cislo: str, u=Depends(auth.pravo("logistika", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        p = lg.podle_cisla(conn, cislo)
        lg.uloz(conn, u["email"], p["id"], dict(form), form.getlist("pozadavky"))
    return _zpet(f"/logistika/{cislo}", "Uloženo")


@router.post("/logistika/{cislo}/poptat")
async def poptat(request: Request, cislo: str, u=Depends(auth.pravo("logistika", "zapis"))):
    form = await request.form()
    try:
        ids = [int(i) for i in form.getlist("dopravce")]
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatný výběr dopravců.")

    def proved():
        with db.spojeni() as conn:
            p = lg.podle_cisla(conn, cislo)
            return lg.poptej(conn, u["email"], p["id"], ids, form.get("text") or "")
    v = await run_in_threadpool(proved)
    casti = []
    if v["odeslano"]:
        casti.append("Poptávka odeslána e-mailem: " + ", ".join(v["odeslano"]))
    if v["rucne"]:
        casti.append("Neodesláno: " + ", ".join(n for n, _ in v["rucne"]) + " – odešlete v sekci Nabídky odkazem „odeslat ✉“"
                     " (doplníte e-mail dopravce)")
    if v["chyby"]:
        casti.append("Chyby: " + "; ".join(v["chyby"]))
    return _zpet(f"/logistika/{cislo}", " · ".join(casti))


@router.post("/logistika/nabidka/{nid}")
async def nabidka(request: Request, nid: int, u=Depends(auth.pravo("logistika", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        p = lg.uloz_nabidku(conn, u["email"], nid, f)
    return _zpet(f"/logistika/{p['cislo']}#nabidky", "Nabídka zapsána")


@router.post("/logistika/nabidka/{nid}/vybrat")
async def vybrat(request: Request, nid: int, u=Depends(auth.pravo("logistika", "uprava"))):
    f = await _form(request)

    def proved():
        with db.spojeni() as conn:
            v = lg.vyber(conn, u, nid, odeslat=bool(f.get("odeslat")))
            cislo = conn.execute("SELECT p.cislo FROM preprava p JOIN preprava_nabidka n ON n.preprava_id = p.id "
                                 "WHERE n.id = %s", (nid,)).fetchone()["cislo"]
            return cislo, v
    cislo, v = await run_in_threadpool(proved)
    if v["odeslano"]:
        return _zpet(f"/logistika/{cislo}", "Objednáno – objednávka odeslána dopravci e-mailem s PDF")
    if f.get("odeslat"):                                 # bez e-mailu dopravce / chyba → okno Odeslat e-mailem
        return RedirectResponse(f"/email/napsat?ucel=preprava&id={quote(cislo)}", status_code=303)
    return _zpet(f"/logistika/{cislo}", "Objednáno")


@router.post("/logistika/{cislo}/stav")
async def stav(request: Request, cislo: str, u=Depends(auth.pravo("logistika", "uprava"))):
    f = await _form(request)
    novy = f.get("stav") or ""
    if novy in ("zruseno", "koncept") and not prava.smi(u, "logistika", "mazani"):
        raise HTTPException(status_code=403, detail="Zrušit přepravu může jen uživatel s právem mazání v Logistice.")
    with db.spojeni() as conn:
        p = lg.podle_cisla(conn, cislo)
        lg.zmen_stav(conn, u["email"], p["id"], novy, f)
    return _zpet(str(f.get("zpet") or f"/logistika/{cislo}"), f"Stav: {lg.STAVY.get(novy, novy)}")
