"""Číselníky kategorií: přidání hodnoty z formuláře (tlačítko +) a správa (administrátor)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from . import auth, db
from . import kategorie as kt
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.post("/api/ciselnik/{ciselnik}")
async def pridat(request: Request, ciselnik: str, u=Depends(auth.prihlaseny)):
    if not kt.muze_pridat(u, ciselnik):
        raise HTTPException(status_code=403, detail="Do tohoto číselníku nemůžete přidávat.")
    if (request.headers.get("content-type") or "").startswith("application/json"):
        nazev = (await request.json()).get("nazev")
    else:
        nazev = (await _form(request)).get("nazev")
    with db.spojeni() as conn:
        h, nova = kt.pridej(conn, u["email"], ciselnik, nazev)
    return JSONResponse({"id": h["id"], "nazev": h["nazev"], "nova": nova})


@router.get("/kategorie")
def sprava(request: Request, zprava: str = "", u=Depends(auth.vyzaduje())):
    with db.spojeni() as conn:
        data = {c: kt.hodnoty(conn, c, jen_aktivni=False) for c in kt.CISELNIKY}
        pouziti = {r["kategorie_id"]: r["n"] for r in conn.execute(
            "SELECT kategorie_id, count(*) AS n FROM skladova_karta GROUP BY kategorie_id").fetchall()}
        return _stranka(request, "kategorie.html", u, data=data, CISELNIKY=kt.CISELNIKY, pouziti=pouziti, zprava=zprava)


@router.post("/kategorie/{hid}")
async def uloz(request: Request, hid: int, u=Depends(auth.vyzaduje())):
    f = await _form(request)
    try:
        poradi = int(f.get("poradi") or 0)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pořadí musí být celé číslo.")
    with db.spojeni() as conn:
        kt.uprav(conn, u["email"], hid, f.get("nazev"), poradi, bool(f.get("aktivni")))
    return _zpet("/kategorie", "Uloženo")


@router.post("/kategorie/nova/{ciselnik}")
async def nova(request: Request, ciselnik: str, u=Depends(auth.vyzaduje())):
    f = await _form(request)
    with db.spojeni() as conn:
        kt.pridej(conn, u["email"], ciselnik, f.get("nazev"))
    return _zpet("/kategorie", "Hodnota přidána")
