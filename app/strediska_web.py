"""Střediska: přepínač v záhlaví (každý přihlášený) a správa středisek a skladů (administrátor)."""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from . import auth, db
from . import strediska as st
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.post("/stredisko/prepnout")
async def prepnout(request: Request, u=Depends(auth.prihlaseny)):
    f = await _form(request)
    volba = str(f.get("stredisko") or "vse")
    with db.spojeni() as conn:
        prist = {str(s["id"]) for s in st.pristupna(conn, u)}
    if volba != "vse" and volba not in prist:
        volba = "vse"
    zpet = f.get("zpet") or "/"
    c = urlsplit(zpet)
    zpet = (c.path or "/") + (f"?{c.query}" if c.query else "") if not c.netloc and zpet.startswith("/") else "/"
    r = RedirectResponse(zpet, status_code=303)
    r.set_cookie(st.COOKIE, volba, max_age=365 * 24 * 3600, httponly=True, samesite="lax")
    return r


@router.get("/strediska")
def seznam(request: Request, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        vse = st.strediska(conn, jen_aktivni=False)
        sklady = st.sklady(conn, jen_aktivni=False)
        zdroje = {r["stredisko_id"]: r["n"] for r in conn.execute(
            "SELECT stredisko_id, count(*) AS n FROM zdroj WHERE aktivni GROUP BY stredisko_id").fetchall()}
        lide = {r["stredisko_id"]: r["n"] for r in conn.execute(
            "SELECT stredisko_id, count(*) AS n FROM uzivatel_stredisko GROUP BY stredisko_id").fetchall()}
        return _stranka(request, "strediska.html", u, strediska=vse, sklady=sklady, zdroje=zdroje, lide=lide,
                        ZEME=st.ZEME, MENY=st.MENY, zprava=zprava)


@router.post("/strediska/nove")
async def nove(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        s = st.zaloz(conn, u["email"], st.data(f), (f.get("sklad_nazev") or "").strip() or None)
    return _zpet(f"/strediska/{s['id']}", "Středisko založeno i se skladem – přidejte zdroje výroby a přiřaďte uživatele")


@router.get("/strediska/{sid}")
def detail(request: Request, sid: int, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        s = st.stredisko(conn, sid)
        return _stranka(request, "stredisko.html", u, s=s, sklady=st.sklady(conn, [sid], jen_aktivni=False),
                        ZEME=st.ZEME, MENY=st.MENY, zprava=zprava)


@router.post("/strediska/{sid}")
async def uloz(request: Request, sid: int, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        st.uprav(conn, u["email"], sid, st.data(f))
    return _zpet(f"/strediska/{sid}", "Uloženo")


@router.post("/strediska/{sid}/sklad")
async def sklad_novy(request: Request, sid: int, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        st.sklad_zaloz(conn, u["email"], sid, f.get("kod"), f.get("nazev"), f.get("mena") or None)
    return _zpet(f"/strediska/{sid}", "Sklad založen")


@router.post("/strediska/{sid}/sklad/{skid}")
async def sklad_uloz(request: Request, sid: int, skid: int, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        st.sklad_uprav(conn, u["email"], skid, f.get("nazev"), bool(f.get("aktivni")))
    return _zpet(f"/strediska/{sid}", "Sklad uložen")
