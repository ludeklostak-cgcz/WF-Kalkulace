"""Návod: prohlížení (/navod, F1 → /api/navod) a správa v Nastavení → Návod."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from . import auth, db, prava
from . import navod as nv
from .sklad_web import _stranka, _zpet

router = APIRouter()


def _jazyk(u):
    j = (u or {}).get("jazyk") or "cs"
    return j if j in nv.JAZYKY else "cs"


def muze_upravit(u):
    return prava.smi(u, "sprava", "uprava")


@router.get("/navod")
@router.get("/navod/k/{klic}")
def navod(request: Request, klic: str = "", q: str = "", zprava: str = "", u=Depends(auth.prihlaseny)):
    j = _jazyk(u)
    with db.spojeni() as conn:
        kap = nv.kapitoly(conn, j)
        k = nv.kapitola(conn, klic or nv.VYCHOZI_KAPITOLA, j) if not q else None
        if klic and (k is None or k["skryta"]):
            raise HTTPException(status_code=404, detail="Kapitola návodu nenalezena.")
        nalezeno = [{"klic": r["klic"], "nazev": r["nazev"], "ukazka": nv.ukazka(r["obsah"], q)}
                    for r in nv.hledej(conn, q, j)] if q else []
    poradi = [x["klic"] for x in kap]
    i = poradi.index(k["klic"]) if k and k["klic"] in poradi else -1
    sousedni = {"pred": kap[i - 1] if i > 0 else None, "po": kap[i + 1] if 0 <= i < len(kap) - 1 else None}
    return _stranka(request, "navod.html", u, strom=nv.strom(kap), k=k, obsah=nv.html(k["obsah"]) if k else "",
                    q=q, nalezeno=nalezeno, sousedni=sousedni, muze_upravit=muze_upravit(u), zprava=zprava)


@router.get("/api/navod")
def navod_f1(cesta: str = "/", u=Depends(auth.prihlaseny)):
    """Kapitola pro F1 podle adresy stránky."""
    with db.spojeni() as conn:
        k = nv.pro_stranku(conn, cesta, _jazyk(u))
    if k is None:
        return JSONResponse({"klic": "", "nazev": "Návod", "html": "<p>Návod zatím není k dispozici.</p>"})
    return {"klic": k["klic"], "nazev": k["nazev"], "html": nv.html(k["obsah"]), "upravit": muze_upravit(u)}


@router.get("/navod/obrazek/{oid}")
def navod_obrazek(oid: int, u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        r = conn.execute("SELECT mime, obsah FROM navod_obrazek WHERE id = %s", (oid,)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Obrázek nenalezen.")
    return Response(bytes(r["obsah"]), media_type=r["mime"], headers={
        "Cache-Control": "private, max-age=86400", "Content-Security-Policy": "script-src 'none'",
        "X-Content-Type-Options": "nosniff"})


# --- správa ------------------------------------------------------------------------------------------------------
@router.get("/nastaveni/navod")
def sprava(request: Request, jazyk: str = "cs", zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    jazyk = jazyk if jazyk in nv.JAZYKY else "cs"
    with db.spojeni() as conn:
        kap = nv.kapitoly(conn, jazyk, vcetne_skrytych=True)
        rozdil = nv.rozdil(conn, jazyk) if jazyk == "cs" else []
        preklad = nv.stav_prekladu(conn, jazyk) if jazyk != "cs" else {}
    from . import ai
    zmeny = [r for r in rozdil if r["stav"] in ("nova", "zmenena", "konflikt")]
    return _stranka(request, "navod_sprava.html", u, strom=nv.strom(kap), jazyk=jazyk, JAZYKY=nv.JAZYKY,
                    zmeny=zmeny, muze_upravit=muze_upravit(u), zprava=zprava,
                    stav_kapitol={r["klic"]: r["stav"] for r in rozdil}, preklad=preklad, claude=ai.zapnuto(),
                    k_prekladu=sum(1 for v in preklad.values() if v in ("chybi", "zastaraly")))


@router.post("/nastaveni/navod/nacist")
async def sprava_nacist(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await request.form()
    jazyk = str(f.get("jazyk") or "cs")
    prevzit = {k[7:] for k, v in f.items() if k.startswith("volba__") and v == "prevzit"}
    ponechat = {k[7:] for k, v in f.items() if k.startswith("volba__") and v == "ponechat"}
    with db.spojeni() as conn:
        n = nv.nacti_aktualizaci(conn, u["email"], jazyk, prevzit, ponechat)
    return _zpet(f"/nastaveni/navod?jazyk={jazyk}", f"Načteno z aktualizovaného návodu: {n} kapitol")


@router.post("/nastaveni/navod/nova")
def sprava_nova(jazyk: str = Form("cs"), nazev: str = Form(""), nadrazena: str = Form(""),
                u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        klic = nv.zaloz(conn, u["email"], jazyk, nazev, nadrazena)
    return _zpet(f"/nastaveni/navod/{klic}?jazyk={jazyk}", "Kapitola založena")


@router.get("/nastaveni/navod/{klic}")
def sprava_kapitola(request: Request, klic: str, jazyk: str = "cs", zprava: str = "",
                    u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        k = conn.execute("SELECT * FROM navod_kapitola WHERE klic = %s AND jazyk = %s", (klic, jazyk)).fetchone()
        if k is None:
            raise HTTPException(status_code=404, detail="Kapitola nenalezena.")
        kap = nv.kapitoly(conn, jazyk, vcetne_skrytych=True)
    return _stranka(request, "navod_kapitola.html", u, k=k, kapitoly=kap, jazyk=jazyk, nahled=nv.html(k["obsah"]),
                    muze_upravit=muze_upravit(u), zprava=zprava)


@router.post("/nastaveni/navod/{klic}")
async def sprava_ulozit(request: Request, klic: str, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await request.form()
    jazyk = str(f.get("jazyk") or "cs")
    with db.spojeni() as conn:
        if f.get("smazat"):
            nv.smaz(conn, u["email"], klic, jazyk)
            return _zpet(f"/nastaveni/navod?jazyk={jazyk}", "Kapitola odstraněna")
        nv.uloz(conn, u["email"], klic, jazyk, f)
    return _zpet(f"/nastaveni/navod/{klic}?jazyk={jazyk}", "Kapitola uložena")


@router.post("/nastaveni/navod-obrazek")
async def sprava_obrazek(soubor: UploadFile = File(...), u=Depends(auth.pravo("sprava", "uprava"))):
    obsah = await soubor.read()
    with db.spojeni() as conn:
        oid = nv.uloz_obrazek(conn, u["email"], soubor.filename, soubor.content_type, obsah)
    return {"ok": True, "markdown": f"![{(soubor.filename or 'obrázek').rsplit('.', 1)[0]}](/navod/obrazek/{oid})"}


@router.post("/api/navod/nahled")
async def sprava_nahled(request: Request, u=Depends(auth.pravo("sprava", "cteni"))):
    f = await request.json()
    return {"html": nv.html(str(f.get("obsah") or ""))}
