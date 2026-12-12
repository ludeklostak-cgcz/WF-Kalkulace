"""Pošta a kalendář z Microsoft 365: schránky (/schranky, u uživatele), e-maily (/posta, /posta/{id})."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse

from . import auth, brany, db, m365, prava
from .sklad_web import _form, _stranka

router = APIRouter()


def _zpet(f, vychozi="/schranky"):
    z = f.get("zpet") or ""
    return z if z.startswith("/") and not z.startswith("//") else vychozi


def _presmeruj(url, zprava):
    return RedirectResponse(url + ("&" if "?" in url else "?") + "zprava=" + quote(zprava), status_code=303)


@router.get("/schranky")
def schranky_stranka(request: Request, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        s = m365.schranky(conn)
        lide = conn.execute("SELECT email, jmeno FROM uzivatel WHERE aktivni ORDER BY jmeno, email").fetchall()
    return _stranka(request, "schranky.html", u, schranky=s, lide=lide, zprava=zprava, graph=brany.graph_zapnuto(),
                    domeny=sorted(m365.vlastni_domeny()), muze=prava.smi(u, "sprava", "uprava"))


@router.post("/schranky/pridat")
async def schranka_pridat(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        sid = m365.pridej(conn, u["email"], f.get("adresa"), (f.get("uzivatel") or "").strip().lower() or None,
                          f.get("posta") == "1", f.get("kalendar") == "1")
    zprava = "Schránka přidána"
    if brany.graph_zapnuto():
        with db.spojeni() as conn:
            p, k, text = m365.over(conn, sid)
        zprava += " – přístup: " + text
    return _presmeruj(_zpet(f), zprava)


@router.post("/schranky/{sid}")
async def schranka_uloz(request: Request, sid: int, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    akce = f.get("akce") or "ulozit"
    if akce == "overit":
        with db.spojeni() as conn:
            _, _, text = m365.over(conn, sid)
        return _presmeruj(_zpet(f), "Ověření přístupu – " + text)
    if akce == "sync":
        v = await run_in_threadpool(m365.synchronizuj, sid)
        return _presmeruj(_zpet(f), f"Synchronizováno: nových e-mailů {v['emailu']}, do Outlooku {v['udalosti_do']}, "
                                    f"z Outlooku {v['udalosti_z']}" + (" – CHYBA, viz stav schránky" if v["chyb"] else ""))
    with db.spojeni() as conn:
        if akce == "odebrat":
            m365.odeber(conn, u["email"], sid)
            return _presmeruj(_zpet(f), "Schránka odebrána ze synchronizace (e-maily a události v aplikaci zůstávají)")
        m365.nastav(conn, u["email"], sid, f.get("posta") == "1", f.get("kalendar") == "1")
    return _presmeruj(_zpet(f), "Uloženo")


@router.post("/schranky-sync")
async def schranky_sync(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    v = await run_in_threadpool(m365.synchronizuj)
    return _presmeruj(_zpet(f), f"Synchronizováno {v['schranek']} schránek: nových e-mailů {v['emailu']}, "
                                f"do Outlooku {v['udalosti_do']}, z Outlooku {v['udalosti_z']}"
                                + (f", chyb {v['chyb']}" if v["chyb"] else ""))


@router.get("/posta")
def posta_seznam(request: Request, q: str = "", zprava: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    with db.spojeni() as conn:
        e = m365.emaily(conn, q=q.strip(), limit=300)
    return _stranka(request, "posta.html", u, emaily=e, q=q, zprava=zprava)


@router.get("/posta/{eid}")
def posta_detail(request: Request, eid: int, zprava: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    with db.spojeni() as conn:
        e = m365.email(conn, eid)
    return _stranka(request, "posta_detail.html", u, e=e, zprava=zprava, muze=prava.smi(u, "zakaznici", "uprava"))


@router.post("/posta/{eid}/priradit")
async def posta_priradit(request: Request, eid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        m365.prirad_rucne(conn, u["email"], eid, f.get("poptavka") or "", f.get("zakazka") or "")
    return _presmeruj(f"/posta/{eid}", "E-mail přiřazen")
