"""Národní prostředí: volba jazyka uživatele, přeložené JS, Správa → Překlady (slovník, překlad Claudem)."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from . import ai, audit, auth, db
from . import preklady as pr
from .sklad_web import _stranka, _zpet

router = APIRouter()


@router.post("/api/jazyk")
async def jazyk_nastav(request: Request, u=Depends(auth.prihlaseny)):
    f = await request.json()
    j = str(f.get("jazyk") or "")
    if j not in pr.JAZYKY:
        raise HTTPException(status_code=400, detail="Neznámý jazyk.")
    with db.spojeni() as conn:
        conn.execute("UPDATE uzivatel SET jazyk = %s WHERE email = %s", (j, u["email"]))
        audit.zapis(conn, u["email"], "uzivatel", u["email"], "zmena", {"jazyk": u.get("jazyk")}, {"jazyk": j})
    return {"ok": True, "jazyk": j}


@router.get("/js/{jazyk}/{soubor}")
def js(jazyk: str, soubor: str):
    if jazyk not in pr.JAZYKY or not re.fullmatch(r"[a-z_]+\.js", soubor) or not (pr.KOREN / "static" / soubor).exists():
        raise HTTPException(status_code=404, detail="Nenalezeno.")
    return Response(pr.js(soubor, jazyk), media_type="application/javascript",
                    headers={"Cache-Control": "no-cache"})


@router.get("/nastaveni/preklady")
def preklady(request: Request, jazyk: str = "sk", q: str = "", filtr: str = "", zprava: str = "",
             u=Depends(auth.pravo("sprava", "cteni"))):
    if jazyk not in pr.JAZYKY or jazyk == pr.VYCHOZI:
        jazyk = "sk"
    with db.spojeni() as conn:
        stav = pr.prehled(conn, jazyk)
        radky = pr.seznam(conn, jazyk, q, filtr)
    from .navod_web import muze_upravit
    return _stranka(request, "preklady.html", u, jazyk=jazyk, stav=stav, radky=radky, q=q, filtr=filtr, zprava=zprava,
                    JAZYKY_CIZI={k: v for k, v in pr.JAZYKY.items() if k != pr.VYCHOZI}, POJMY=pr.POJMY.get(jazyk, []),
                    muze_upravit=muze_upravit(u), claude=ai.zapnuto())


@router.post("/nastaveni/preklady/ulozit")
async def preklady_ulozit(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await request.form()
    jazyk = str(f.get("jazyk") or "sk")
    with db.spojeni() as conn:
        n = 0
        for k, v in f.multi_items():
            if k.startswith("p__"):
                zdroj = f.get("z__" + k[3:])
                if zdroj is not None and str(v) != str(f.get("o__" + k[3:]) or ""):
                    pr.uloz(conn, u["email"], jazyk, str(zdroj), str(v))
                    n += 1
    zpet = str(f.get("zpet") or f"/nastaveni/preklady?jazyk={jazyk}")
    return _zpet(zpet if zpet.startswith("/") and not zpet.startswith("//") else "/nastaveni/preklady", f"Uloženo překladů: {n}")


@router.post("/api/preklady/prelozit")
async def preklady_prelozit(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    """Jedna dávka chybějících překladů Claudem (stránka volá opakovaně, dokud něco zbývá)."""
    if not ai.zapnuto():
        raise HTTPException(status_code=503, detail="Claude není zapnutý (chybí klíč).")
    f = await request.json()
    with db.spojeni() as conn:
        try:
            n, zbyva = pr.prelozit_davku(conn, u["email"], str(f.get("jazyk") or "sk"))
        except ValueError as e:
            raise HTTPException(status_code=502, detail=str(e))
    return {"prelozeno": n, "zbyva": zbyva}


@router.post("/api/navod/prelozit")
async def navod_prelozit(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    """Přeloží další chybějící nebo zastaralou kapitolu návodu Claudem."""
    from . import navod
    if not ai.zapnuto():
        raise HTTPException(status_code=503, detail="Claude není zapnutý (chybí klíč).")
    f = await request.json()
    jazyk = str(f.get("jazyk") or "sk")
    with db.spojeni() as conn:
        klic, zbyva = navod.prelozit_dalsi(conn, u["email"], jazyk)
    return {"klic": klic, "zbyva": zbyva}
