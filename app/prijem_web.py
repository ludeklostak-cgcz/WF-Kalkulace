"""Rozhraní pro Make (ověřuje se tajným klíčem x-wfk-token):
POST /api/prijem/tally – příjem poptávek z webových formulářů,
"""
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


@router.post("/api/chat/web")
async def api_chat_web(request: Request):
    """Chat na webu (Make): klient, přepis chatu ke kartě klienta a úkol kontaktovat klienta."""
    from . import chat_z_webu, db
    _over_klic(request)
    if "form" in (request.headers.get("content-type") or ""):          # Make: application/x-www-form-urlencoded
        d = dict(await request.form())
    else:
        try:
            d = json.loads(await request.body() or b"{}")
        except ValueError:
            raise HTTPException(status_code=400, detail="Tělo požadavku není JSON.")
        if isinstance(d, dict) and isinstance(d.get("data"), dict):
            d = d["data"]

    def proved():
        with db.spojeni() as conn:
            return chat_z_webu.prijmi(conn, d, str(request.query_params.get("web") or "wf")[:20])
    return await run_in_threadpool(proved)


async def _data(request):
    if "form" in (request.headers.get("content-type") or ""):
        return dict(await request.form())
    try:
        d = json.loads(await request.body() or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Tělo požadavku není JSON.")
    return d["data"] if isinstance(d, dict) and isinstance(d.get("data"), dict) else d


@router.post("/api/crm/klient")
async def api_klient(request: Request):
    from . import crm_api, db
    _over_klic(request)
    d = await _data(request)

    def proved():
        with db.spojeni() as conn:
            return crm_api.klient(conn, d)
    return await run_in_threadpool(proved)


@router.post("/api/crm/ukol")
async def api_ukol(request: Request):
    from . import crm_api, db
    _over_klic(request)
    d = await _data(request)

    def proved():
        with db.spojeni() as conn:
            return crm_api.ukol(conn, d)
    return await run_in_threadpool(proved)


@router.post("/api/zakazky/zaloha")
async def zakazka_zaloha(request: Request):
    """Uhrazená zálohová faktura z iDokladu (přes Make): otevře bránu zakázky (plánování a rezervace).
    Tělo: {"zakazka" | "kod_op" | "poptavka": …, "datum": "YYYY-MM-DD", "doklad": …, "castka": …}"""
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
                return {"ok": False, "duvod": "Zakázka nenalezena (zakazka / kod_op / poptavka)."}
            z, nova = zakazky.zapis_zalohu(conn, "idoklad", cislo, sklad.datum(d.get("datum")),
                                           str(d.get("doklad") or "").strip(),
                                           sklad.cislo(d.get("castka"), "Částka"), "iDoklad")
            return {"ok": True, "zakazka": cislo, "nova": nova, "stav": z["stav"]}
    return await run_in_threadpool(zapis)
