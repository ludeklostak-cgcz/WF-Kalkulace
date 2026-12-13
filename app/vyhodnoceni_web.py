"""Vyhodnocení zakázek (/vyhodnoceni): plán z kalkulace proti skutečnosti napříč zakázkami.
Na kartě zakázky je totéž v sekci „Vyhodnocení“. Vyžaduje zvláštní právo „Nákupní ceny a marže“."""
from fastapi import APIRouter, Depends, Request

from . import auth, db, prava, vyhodnoceni as vh
from .sklad_web import _ctx, _stranka

router = APIRouter()


@router.get("/vyhodnoceni")
def prehled(request: Request, stav: str = "dokoncene", q: str = "", u=Depends(auth.pravo("zakazky", "cteni"))):
    prava.over_zvlastni(u, "ceny")
    stav = stav if stav in vh.STAVY_FILTRU else "dokoncene"
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "zakazky")
        radky, soucet = vh.seznam(conn, stav, q.strip(), strediska=ctx["ids"], vlastnik=prava.jen_moje(u, "zakazky"))
    return _stranka(request, "vyhodnoceni.html", u, radky=radky, soucet=soucet, stav=stav, q=q, STAVY_F=vh.STAVY_FILTRU,
                    STR=ctx)
