"""Rozhraní pro Make (ověřuje se tajným klíčem x-wfk-token):
POST /api/prijem/tally – příjem poptávek z webových formulářů,
POST /api/raynet/synchronizace – stav obchodních případů z Raynetu zpět do aplikace."""
import hmac
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from . import prijem

router = APIRouter()


def _over_klic(request):
    klic = os.environ.get("PRIJEM_TOKEN", "")
    if not klic:
        raise HTTPException(status_code=503, detail="Příjem poptávek není nastavený (chybí PRIJEM_TOKEN).")
    poslany = request.headers.get("x-wfk-token", "")
    if not hmac.compare_digest(poslany.encode(), klic.encode()):
        raise HTTPException(status_code=401, detail="Neplatný klíč.")


def zaklad_url(request):
    """Veřejná adresa aplikace pro odkazy (Cloud Run předává požadavek jako http)."""
    zaklad = os.environ.get("VEREJNA_ADRESA") or str(request.base_url)
    if zaklad.startswith("http://") and "localhost" not in zaklad and "testserver" not in zaklad:
        zaklad = "https://" + zaklad[len("http://"):]
    return zaklad.rstrip("/")


@router.post("/api/prijem/tally")
async def prijem_tally(request: Request):
    _over_klic(request)
    data = prijem.nacti_telo(await request.body())
    return await run_in_threadpool(prijem.zpracuj, data, zaklad_url(request))


@router.post("/api/raynet/synchronizace")
async def raynet_synchronizace(request: Request):
    """Stav obchodních případů z Raynetu (výhra / prohra / storno) – volá Make každou hodinu."""
    from . import raynet
    _over_klic(request)
    return await run_in_threadpool(raynet.synchronizuj)


@router.get("/api/raynet/vystup")
async def raynet_vystup(request: Request, op: int):
    """Hodnoty listu Výstup kalkulace v obchodním případu – pro scénáře Nabídka v Make (místo listu matice)."""
    from . import raynet
    _over_klic(request)
    return await run_in_threadpool(raynet.vystup_op, op)
