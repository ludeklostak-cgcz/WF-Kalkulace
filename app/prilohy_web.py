"""Přílohy poptávky – nahrání (i fotoaparátem tabletu), náhled, stažení, smazání."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from fastapi import HTTPException

from . import auth, db, prava, prilohy
from . import poptavky as pp

router = APIRouter()


@router.post("/poptavky/{cislo}/prilohy/nahrat")
async def prilohy_nahrat(request: Request, cislo: str, u=Depends(auth.pravo("poptavky", "zapis"))):
    form = await request.form()
    druh, popis = str(form.get("druh", "")), str(form.get("popis", "")).strip()[:300]
    soubory = []
    for f in form.getlist("soubory"):
        if getattr(f, "filename", None):
            obsah = await f.read(prilohy.MAX_SOUBOR + 1)
            if obsah:
                soubory.append((f.filename, f.content_type, obsah))
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        for nazev, mime, obsah in soubory:
            prilohy.uloz(conn, u["email"], p["id"], nazev, mime, obsah, "nahrano", druh or None, popis=popis)
    zprava = f"Nahráno {len(soubory)} souborů" if soubory else "Nevybrali jste žádný soubor"
    return RedirectResponse(f"/poptavky/{cislo}?zprava={quote(zprava)}#prilohy", status_code=303)


@router.get("/poptavky/{cislo}/prilohy/{prid}")
def priloha_zobrazit(cislo: str, prid: str, stahnout: str = "", u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        # přílohu vidí, kdo smí číst poptávku (u „jen moje“ svoji), nebo zakázky (výroba pracuje podle výkresů)
        smi = prava.smi(u, "poptavky") and (prava.rozsah(u, "poptavky", "cteni") != "moje" or prava.je_moje(u, p))
        if not (smi or prava.smi(u, "zakazky")):
            raise HTTPException(status_code=403, detail="K přílohám této poptávky nemáte přístup.")
        r = prilohy.soubor(conn, p["id"], prid)
    inline = r["mime"] in prilohy.NAHLED and not stahnout
    jmeno = quote(r["nazev"])
    hlavicky = {"Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{jmeno}",
                "Cache-Control": "private, max-age=3600"}
    typ = r["mime"] if inline else "application/octet-stream"
    if (r["obsah"] is None or not len(r["obsah"])) and r["disk_id"]:     # soubor je jen na Google Disku → stream
        from fastapi.responses import StreamingResponse
        from . import disk
        return StreamingResponse(disk.proud(r["disk_id"]), media_type=typ, headers=hlavicky)
    return Response(bytes(r["obsah"]), media_type=typ, headers=hlavicky)


@router.post("/poptavky/{cislo}/prilohy/{prid}/smazat")
def priloha_smazat(cislo: str, prid: str, u=Depends(auth.pravo("poptavky", "uprava"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        prilohy.smaz(conn, u["email"], p, prid)
    return RedirectResponse(f"/poptavky/{cislo}?zprava={quote('Příloha smazána')}#prilohy", status_code=303)
