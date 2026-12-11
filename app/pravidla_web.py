"""Správa → Nastavení → Pravidla a rozhraní pro Make: GET /api/pravidla/sms-okno."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, db, pravidla, prava
from .prijem_web import _over_klic
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.get("/nastaveni/pravidla")
def pravidla_stranka(request: Request, zprava: str = "", oblast: str = "", stav: str = "",
                     u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        hodnoty = pravidla.nacti(conn)
    radky = [p for p in pravidla.PRAVIDLA if (not oblast or p["oblast"] == oblast) and (not stav or p["stav"] == stav)]
    pocty = {o: sum(1 for p in pravidla.PRAVIDLA if p["oblast"] == o) for o in pravidla.OBLASTI}
    souhrny = {p["kod"]: pravidla.souhrn(p, hodnoty[p["kod"]]) for p in radky}
    return _stranka(request, "pravidla.html", u, radky=radky, hodnoty=hodnoty, souhrny=souhrny, pocty=pocty,
                    OBLASTI=pravidla.OBLASTI, STAVY=pravidla.STAVY, oblast=oblast, stav=stav, zprava=zprava)


@router.get("/nastaveni/pravidla/{kod}")
def pravidlo_detail(request: Request, kod: str, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    p = pravidla.PODLE_KODU.get(kod)
    if not p:
        raise HTTPException(status_code=404, detail="Pravidlo neexistuje.")
    with db.spojeni() as conn:
        hodnoty = pravidla.nacti(conn)
    smi, kdy = pravidla.sms_okno(nastaveni=hodnoty["sms_okno"])
    return _stranka(request, "pravidlo.html", u, p=p, h=hodnoty[kod], OBLASTI=pravidla.OBLASTI,
                    STAVY=pravidla.STAVY, ZEME=pravidla.ZEME, sms_smi=smi, sms_kdy=kdy, zprava=zprava,
                    muze_upravit=prava.smi(u, "sprava", "uprava"))


@router.post("/nastaveni/pravidla/{kod}")
async def pravidlo_uloz(request: Request, kod: str, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        pravidla.uloz(conn, u["email"], kod, f)
    return _zpet(f"/nastaveni/pravidla/{kod}", f"Pravidlo „{pravidla.PODLE_KODU[kod]['nazev']}“ uloženo")


@router.post("/nastaveni/pravidla/{kod}/vychozi")
def pravidlo_vychozi(kod: str, u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        pravidla.vratit_vychozi(conn, u["email"], kod)
    return _zpet(f"/nastaveni/pravidla/{kod}", "Vráceny výchozí hodnoty")


@router.get("/api/pravidla/sms-okno")
def api_sms_okno(request: Request, telefon: str = "", zeme: str = "", cas: str = ""):
    """Smí SMS odejít teď (nebo v čase `cas` ISO)? Pro Make: když smi=false, naplánovat na `nejdrive`."""
    _over_klic(request)
    ted = dt.datetime.fromisoformat(cas) if cas else None
    if ted is not None and ted.tzinfo is None:
        ted = ted.replace(tzinfo=pravidla.PRAHA)
    z = (zeme or "").upper() if (zeme or "").upper() in pravidla.ZEME else pravidla.zeme_z_telefonu(telefon)
    smi, kdy = pravidla.sms_okno(ted=ted, zeme=z)
    return {"smi": smi, "nejdrive": kdy.isoformat(timespec="minutes"), "zeme": z or pravidla.hodnota("sms_okno", "zeme"),
            "pravidlo_zapnuto": pravidla.plati("sms_okno")}
