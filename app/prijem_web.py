"""Příjem poptávek z webových formulářů: POST /api/prijem/tally (volá Make, ověřuje se tajným klíčem)."""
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


@router.post("/api/prijem/tally")
async def prijem_tally(request: Request):
    _over_klic(request)
    data = prijem.nacti_telo(await request.body())
    zaklad = os.environ.get("VEREJNA_ADRESA") or str(request.base_url)
    if zaklad.startswith("http://") and "localhost" not in zaklad and "testserver" not in zaklad:
        zaklad = "https://" + zaklad[len("http://"):]                # Cloud Run předává požadavek jako http
    return await run_in_threadpool(prijem.zpracuj, data, zaklad)
