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
def sprava(request: Request, zprava: str = "", u=Depends(auth.pravo("kategorie", "uprava"))):
    with db.spojeni() as conn:
        data = {c: kt.hodnoty(conn, c, jen_aktivni=False) for c in kt.CISELNIKY}
        pouziti = {r["kategorie_id"]: r["n"] for r in conn.execute(
            "SELECT kategorie_id, count(*) AS n FROM skladova_karta GROUP BY kategorie_id").fetchall()}
        return _stranka(request, "kategorie.html", u, data=data, CISELNIKY=kt.CISELNIKY, pouziti=pouziti, zprava=zprava)


@router.post("/kategorie/{hid}")
async def uloz(request: Request, hid: int, u=Depends(auth.pravo("kategorie", "uprava"))):
    f = await _form(request)
    try:
        poradi = int(f.get("poradi") or 0)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pořadí musí být celé číslo.")
    with db.spojeni() as conn:
        if kt.hodnota(conn, hid)["aktivni"] and not f.get("aktivni"):
            from . import prava
            prava.over(u, "kategorie", "mazani")             # vyřazení hodnoty = právo mazání
        kt.uprav(conn, u["email"], hid, f.get("nazev"), poradi, bool(f.get("aktivni")))
    return _zpet("/kategorie", "Uloženo")


@router.post("/kategorie/nova/{ciselnik}")
async def nova(request: Request, ciselnik: str, u=Depends(auth.pravo("kategorie", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        kt.pridej(conn, u["email"], ciselnik, f.get("nazev"))
    return _zpet("/kategorie", "Hodnota přidána")


# --- obecný výběr záznamu („…“ + okno s vyhledáváním + nový záznam)

@router.get("/api/vyber/{druh}")
def vyber_hledej(druh: str, q: str = "", limit: int = 50, u=Depends(auth.prihlaseny)):
    from . import vybery
    with db.spojeni() as conn:
        return JSONResponse(vybery.hledej(conn, u, druh, q, limit))


@router.post("/api/vyber/{druh}")
async def vyber_pridej(request: Request, druh: str, u=Depends(auth.prihlaseny)):
    from . import vybery
    f = await request.json() if (request.headers.get("content-type") or "").startswith("application/json") \
        else await _form(request)
    with db.spojeni() as conn:
        return JSONResponse(vybery.pridej(conn, u, druh, {k: v for k, v in dict(f).items() if isinstance(v, (str, int, float))}))
