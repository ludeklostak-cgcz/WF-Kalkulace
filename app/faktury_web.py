"""Faktury z iDokladu: /faktury, synchronizace (tlačítko i Make), PDF, přiřazení k zakázce, vystavení zálohy
a doplatku u zakázky, daňový doklad k uhrazené záloze."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from . import auth, db, faktury, idoklad, prava
from .prijem_web import _over_klic
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.get("/faktury")
def faktury_seznam(request: Request, druh: str = "", stav: str = "", q: str = "", zprava: str = "",
                   u=Depends(auth.pravo("faktury", "cteni"))):
    with db.spojeni() as conn:
        seznam = faktury.seznam(conn, druh, stav, q.strip())
        souhrn = faktury.souhrn(conn)
        posl = faktury.posledni_synchronizace(conn)
    return _stranka(request, "faktury.html", u, seznam=seznam, souhrn=souhrn, posledni=posl, druh=druh, stav=stav,
                    q=q, zprava=zprava, DRUHY=faktury.DRUHY, STAVY_F=faktury.STAVY, UCELY=faktury.UCELY,
                    zapnuto=idoklad.zapnuto(), muze_zapis=prava.smi(u, "faktury", "zapis"),
                    muze_uprava=prava.smi(u, "faktury", "uprava"))


@router.post("/faktury/synchronizovat")
async def faktury_sync(request: Request, u=Depends(auth.pravo("faktury", "zapis"))):
    f = await _form(request)

    def proved():
        with db.spojeni() as conn:
            return faktury.synchronizuj(conn, u["email"], vse=bool(f.get("vse")))
    v = await run_in_threadpool(proved)
    zprava = (f"Synchronizace: načteno {v['nacteno']}, změněno {v['zmeneno']}" if v["ok"]
              else f"Synchronizace selhala: {v['chyba']}")
    return _zpet("/faktury", zprava)


@router.post("/api/faktury/synchronizace")
async def api_faktury_sync(request: Request):
    """Pro Make (každou hodinu): hlavička x-wfk-token."""
    _over_klic(request)

    def proved():
        with db.spojeni() as conn:
            return faktury.synchronizuj(conn, "make")
    return await run_in_threadpool(proved)


@router.get("/faktury/{fid}/pdf")
def faktura_pdf(fid: int, u=Depends(auth.pravo("faktury", "cteni"))):
    with db.spojeni() as conn:
        f = faktury.faktura(conn, fid)
    try:
        obsah = idoklad.pdf(f["druh"], f["idoklad_id"])
    except idoklad.ChybaIdokladu as e:
        raise HTTPException(status_code=502, detail=str(e))
    jmeno = f"{f['cislo'] or 'faktura'}.pdf".replace("/", "-")
    return Response(obsah, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(jmeno)}"})


@router.post("/faktury/{fid}/zakazka")
async def faktura_prirad(request: Request, fid: int, u=Depends(auth.pravo("faktury", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        x = faktury.prirad(conn, u["email"], fid, (f.get("zakazka") or "").strip())
    return _zpet(str(f.get("zpet") or "/faktury"), f"Faktura {x['cislo']} přiřazena" if x["zakazka_id"] else "Přiřazení zrušeno")


@router.post("/faktury/{fid}/danovy-doklad")
async def faktura_danovy(request: Request, fid: int, u=Depends(auth.pravo("faktury", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        x = faktury.danovy_doklad(conn, u["email"], fid)
    return _zpet(str(f.get("zpet") or "/faktury"), f"Vystaven daňový doklad {x['cislo']}")


@router.post("/zakazky/{cislo}/fakturovat")
async def zakazka_fakturovat(request: Request, cislo: str, u=Depends(auth.pravo("faktury", "zapis"))):
    f = await _form(request)
    ucel = f.get("ucel") if f.get("ucel") in ("zaloha", "doplatek") else None
    if not ucel:
        raise HTTPException(status_code=400, detail="Neznámý druh faktury.")
    if not f.get("potvrzeno"):
        raise HTTPException(status_code=400, detail="Potvrďte vystavení faktury.")
    try:
        castka = float(str(f.get("castka") or "").replace(" ", "").replace("\xa0", "").replace(",", "."))
    except ValueError:
        raise HTTPException(status_code=400, detail="Zadejte částku bez DPH.")
    with db.spojeni() as conn:
        x = faktury.vystav(conn, u["email"], cislo, ucel, castka)
    return _zpet(f"/zakazky/{cislo}", f"Vystavena {'zálohová faktura' if ucel == 'zaloha' else 'faktura'} {x['cislo']} v iDokladu")
