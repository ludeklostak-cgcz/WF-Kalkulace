"""Rozhraní pro Make (ověřuje se tajným klíčem x-wfk-token):
POST /api/prijem/tally – příjem poptávek z webových formulářů,
POST /api/raynet/synchronizace – stav obchodních případů z Raynetu zpět do aplikace."""
import json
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


@router.post("/api/zakazky/zaloha")
async def zakazka_zaloha(request: Request):
    """Uhrazená zálohová faktura z iDokladu (přes Make): otevře bránu zakázky (plánování a rezervace).
    Tělo: {"zakazka" | "kod_op" | "poptavka" | "raynet_op_id": …, "datum": "YYYY-MM-DD", "doklad": …, "castka": …}"""
    from . import db, sklad, zakazky
    _over_klic(request)
    try:
        d = json.loads(await request.body() or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Tělo požadavku není JSON.")
    if isinstance(d, dict) and isinstance(d.get("data"), dict):
        d = d["data"]
    if not isinstance(d, dict):
        raise HTTPException(status_code=400, detail="Očekávám JSON objekt.")

    def zapis():
        with db.spojeni() as conn:
            cislo = zakazky.najdi_pro_zalohu(conn, d)
            if not cislo:
                return {"ok": False, "duvod": "Zakázka nenalezena (zakazka / kod_op / poptavka / raynet_op_id)."}
            z, nova = zakazky.zapis_zalohu(conn, "idoklad", cislo, sklad.datum(d.get("datum")),
                                           str(d.get("doklad") or "").strip(),
                                           sklad.cislo(d.get("castka"), "Částka"), "iDoklad")
            return {"ok": True, "zakazka": cislo, "nova": nova, "stav": z["stav"]}
    return await run_in_threadpool(zapis)
