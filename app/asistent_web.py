"""Claude na každé stránce (app/asistent.py): zprávy, odeslání dotazu, provedení / zamítnutí návrhu, smazání."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from . import ai, asistent, auth, db, prava

router = APIRouter()


def _cesta(c):
    c = (c or "/").strip()
    return c if c.startswith("/") and not c.startswith("//") else "/"


def _fragment(request, u, cesta):
    from .main import sablony
    with db.spojeni() as conn:
        kontext, r = asistent.kontext_klic(conn, u, cesta)
        zpr = asistent.zpravy(conn, kontext)
    return sablony.TemplateResponse(request, "_claude_zpravy.html", {
        "u": u, "zpravy": zpr, "zaznam": r, "zapnuto": ai.zapnuto(),
        "muze_mazat": not r or prava.smi(u, asistent.sv.MODUL[r[0]], "uprava")})


@router.get("/claude/chat")
def zpravy(request: Request, cesta: str = "/", u=Depends(auth.prihlaseny)):
    return _fragment(request, u, _cesta(cesta))


@router.post("/claude/chat")
async def odeslat(request: Request, text: str = Form(""), cesta: str = Form("/"), u=Depends(auth.prihlaseny)):
    cesta = _cesta(cesta)

    def proved():
        with db.spojeni() as conn:
            asistent.odeslat(conn, u, cesta, text)
    await run_in_threadpool(proved)
    return _fragment(request, u, cesta)


@router.post("/claude/chat/{zid}/navrh/{index}")
def navrh(zid: int, index: int, akce: str = Form(...), cesta: str = Form("/"), u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        zprava = asistent.proved(conn, u, zid, index, akce, _cesta(cesta))
    return JSONResponse({"zprava": zprava, "obnovit": akce == "provest"})


@router.post("/claude/chat/smazat")
def smazat(request: Request, cesta: str = Form("/"), u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        asistent.smaz(conn, u, _cesta(cesta))
    return _fragment(request, u, _cesta(cesta))
