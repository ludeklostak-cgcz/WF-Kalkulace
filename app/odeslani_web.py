"""Okno Odeslat e-mailem (/email/napsat): objednávky, nabídky, smlouvy, přepravy i obecné e-maily z karet
se posílají přímo z aplikace (Microsoft 365), přílohy vytváří server."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from . import auth, brany, db, odeslani
from .sklad_web import _stranka, _zpet

router = APIRouter()

PARAMETRY = ("id", "firma", "osoba", "poptavka", "zakazka", "dodavatel", "zdroj", "komu", "zpet")


def _parametry(zdroj):
    return {k: str(zdroj.get(k) or "").strip()[:200] for k in PARAMETRY if zdroj.get(k)}


@router.get("/email/napsat")
def napsat(request: Request, ucel: str = "obecny", jazyk: str = "", u=Depends(auth.prihlaseny)):
    p = _parametry(request.query_params)
    with db.spojeni() as conn:
        n = odeslani.priprav(conn, u, ucel, p, jazyk)
        podpis = odeslani.podpis(conn, u)
        from . import podpis as podpis_html
        sig = podpis_html.nacti(conn, u["email"])
    od = odeslani.odesilatele(u)
    return _stranka(request, "email_napsat.html", u, n=n, p=p, podpis=podpis, podpis_html=sig, graph=brany.graph_zapnuto(),
                    od=od[0][0] if od else "", spolecna=brany.schranka(), NAZVY=odeslani.NAZVY)


@router.get("/email/priloha")
def priloha(request: Request, ucel: str, jazyk: str = "", u=Depends(auth.prihlaseny)):
    """Náhled přílohy, kterou aplikace k e-mailu připojí (stejné PDF, jaké dostane příjemce)."""
    p = _parametry(request.query_params)
    with db.spojeni() as conn:
        n = odeslani.priprav(conn, u, ucel, p, jazyk)
        soubory = odeslani.prilohy_ucelu(conn, u, ucel, p, n["jazyk"])
    if not soubory:
        raise HTTPException(status_code=404, detail="Tento e-mail nemá přílohu z aplikace.")
    nazev, mime, data = soubory[0]
    return Response(data, media_type=mime, headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(nazev)}"})


@router.post("/email/napsat")
async def odeslat(request: Request, u=Depends(auth.prihlaseny)):
    form = await request.form()
    ucel = str(form.get("ucel") or "obecny")
    p = _parametry(form)
    jazyk = str(form.get("jazyk") or "")
    vlastni = []
    for x in form.getlist("soubory"):
        if getattr(x, "filename", ""):
            data = await x.read()
            if data:
                vlastni.append((x.filename[:200], x.content_type or "application/octet-stream", data))
    komu = odeslani.adresy(form.get("komu"))
    kopie = odeslani.adresy(form.get("kopie"))
    predmet, text = str(form.get("predmet") or ""), str(form.get("text") or "").replace("\r\n", "\n")

    def proved():
        with db.spojeni() as conn:
            n = odeslani.priprav(conn, u, ucel, p, jazyk)      # práva a stav znovu – formulář mohl být starý
            soubory = odeslani.prilohy_ucelu(conn, u, ucel, p, n["jazyk"]) + vlastni
            odeslani.posli(conn, u, komu, predmet, text, soubory, kopie, n["vazby"])
            try:
                with conn.transaction():                  # e-mail už odešel – chyba stavu nesmí zrušit jeho záznam
                    return n["zpet"], odeslani.po_odeslani(conn, u, ucel, p, komu, soubory)
            except HTTPException as e:
                return n["zpet"], f"E-mail odeslán na {', '.join(komu)}, ale stav se nezměnil: {e.detail}"
    zpet, zprava = await run_in_threadpool(proved)
    return _zpet(zpet, zprava)
