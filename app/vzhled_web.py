"""Správa → Vzhled aplikace (/nastaveni/vzhled, 1.20): barvy ploch, nadpisy, popisky polí a písmo mřížek
pro všechny uživatele. Logika a výchozí hodnoty v app/vzhled.py (stejné proměnné --v-… jako CRM DEV Stavby)."""
from fastapi import APIRouter, Depends, Request

from . import auth, db, prava, vzhled
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.get("/nastaveni/vzhled")
def stranka(request: Request, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        hodnoty = vzhled.nacti(conn)
        ulozene = vzhled.ulozene(conn)
    return _stranka(request, "vzhled.html", u, vzhled=vzhled, hodnoty=hodnoty, ulozene=ulozene, chyby=[],
                    zprava=zprava, muze_upravit=prava.smi(u, "sprava", "uprava"))


@router.post("/nastaveni/vzhled")
async def uloz(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    hodnoty, chyby = ({}, []) if f.get("vychozi") else vzhled.zkontroluj(f)
    if chyby:
        return _stranka(request, "vzhled.html", u, vzhled=vzhled, hodnoty={**vzhled.vychozi(), **hodnoty},
                        ulozene=hodnoty, chyby=chyby, zprava="", muze_upravit=True)
    with db.spojeni() as conn:
        vzhled.uloz(conn, u["email"], hodnoty)
    return _zpet("/nastaveni/vzhled", "Vráceno na výchozí vzhled" if f.get("vychozi") else "Uloženo")
