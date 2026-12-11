"""Chat s Claudem u poptávky – panel na detailu poptávky a kalkulace (fetch, vrací HTML fragment / JSON)."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse

from . import ai, auth, chat, db, prava
from . import poptavky as pp

router = APIRouter()


def kontext_chatu(conn, u, p, verze=None):
    """Proměnné pro panel chatu (_chat.html)."""
    return {"chat_zpravy": chat.zpravy(conn, p["id"]), "chat_verze": verze, "chat_zapnuto": ai.zapnuto(),
            "muze_chat": prava.smi(u, "poptavky", "uprava"),
            "muze_korekce_chat": prava.zvlastni(u, "korekce_kalkulace")}


def _fragment(request, u, p, verze):
    from .main import sablony
    with db.spojeni() as conn:
        k = kontext_chatu(conn, u, p, verze)
    return sablony.TemplateResponse(request, "_chat_zpravy.html", {"u": u, "p": p, **k})


@router.get("/poptavky/{cislo}/chat")
def chat_zpravy(request: Request, cislo: str, verze: int | None = None, u=Depends(auth.pravo("poptavky", "cteni"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
    return _fragment(request, u, p, verze)


@router.post("/poptavky/{cislo}/chat")
def chat_odeslat(request: Request, cislo: str, text: str = Form(""), verze: str = Form(""),
                 u=Depends(auth.pravo("poptavky", "uprava"))):
    v = int(verze) if verze.isdigit() else None
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        chat.odeslat(conn, u, p, text, v)
    return _fragment(request, u, p, v)


@router.post("/poptavky/{cislo}/chat/{zprava_id}/navrh/{index}")
def chat_navrh(cislo: str, zprava_id: int, index: int, akce: str = Form(...), u=Depends(auth.pravo("poptavky", "uprava"))):
    if akce not in ("provest", "zamitnout"):
        return JSONResponse({"chyba": "Neznámá akce."}, status_code=400)
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        zprava = chat.proved(conn, u, p, zprava_id, index, akce)
    return JSONResponse({"zprava": zprava, "obnovit": akce == "provest"})
