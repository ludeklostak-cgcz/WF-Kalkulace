"""Trasy napojení na Statiku: objednání / aktualizace posudku u poptávky a příjem událostí ze Statiky."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from . import auth, db, statika
from . import poptavky as pp

router = APIRouter()


@router.post("/poptavky/{cislo}/statika")
def statika_objednat(cislo: str, akce: str = "objednat", u=Depends(auth.pravo("poptavky", "uprava"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if akce == "aktualizovat":
            statika.aktualizuj(conn, p)
            zprava = "Stav statického posudku načten ze Statiky."
        else:
            d = statika.objednej(conn, u["email"], p)
            zprava = ("Statický posudek objednán ve Statice." if d.get("novy") else "Zakázka ve Statice aktualizována.")
    return RedirectResponse(f"/poptavky/{cislo}?zprava={zprava}#statika", status_code=303)


@router.post("/api/statika/udalost")
async def statika_udalost(request: Request):
    telo = await request.body()
    statika.over_podpis(telo, request.headers.get("x-statika-podpis", ""))
    with db.spojeni() as conn:
        vysledek = statika.prijmi(conn, telo)
    return {"ok": True, "zpracovano": vysledek}
