"""Hodiny úloh na pozadí v liště: stav pro průběžné obnovení a potvrzení přečtení."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import auth, db, pozadi

router = APIRouter()


def _bezpecna(url):
    return url if url and url.startswith("/") and not url.startswith("//") else "/"


@router.get("/pozadi/stav", response_class=HTMLResponse)
def stav(request: Request, u=Depends(auth.prihlaseny)):
    """HTML hodin (stránka je vloží místo stávajících) – obnovuje se, dokud něco běží."""
    from .main import sablony
    with db.spojeni() as conn:
        ulohy = pozadi.moje(conn, u["email"])
    return sablony.TemplateResponse(request, "_pozadi.html", {"u": u, "_ulohy": ulohy})


@router.post("/pozadi/{uid}/videno")
async def videno(request: Request, uid: int, u=Depends(auth.prihlaseny)):
    f = await request.form()
    with db.spojeni() as conn:
        pozadi.videno(conn, u["email"], uid)
    return RedirectResponse(_bezpecna(str(f.get("zpet") or "/")), status_code=303)


@router.get("/pozadi/{uid}/otevrit")
def otevrit(uid: int, u=Depends(auth.prihlaseny)):
    """Odkaz na výsledek: označí úlohu jako přečtenou a přejde na výsledek."""
    with db.spojeni() as conn:
        r = conn.execute("SELECT url FROM uloha_pozadi WHERE id = %s AND kdo = %s", (uid, u["email"])).fetchone()
        pozadi.videno(conn, u["email"], uid)
    return RedirectResponse(_bezpecna((r or {}).get("url")), status_code=303)
