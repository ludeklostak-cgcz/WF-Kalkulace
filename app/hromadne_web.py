"""POST /hromadne/<druh>/<akce> (označené řádky mřížky) a POST /hromadne/export (Excel / CSV)."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import auth, db, hromadne, prava

router = APIRouter()


def _zpet(url, zprava):
    url = url if url.startswith("/") and not url.startswith("//") else "/"
    url = "&".join(c for c in url.split("&") if not c.startswith("zprava=")).replace("?zprava=", "?x=")
    oddel = "&" if "?" in url else "?"
    return RedirectResponse(f"{url}{oddel}zprava={quote(zprava)}", status_code=303)


@router.post("/hromadne/export")
async def hromadne_export(request: Request, u=Depends(auth.prihlaseny)):
    if not prava.zvlastni(u, "export"):
        raise HTTPException(status_code=403, detail="Na export nemáte oprávnění.")
    f = await request.form()
    try:
        hlavicky = json.loads(f.get("hlavicky") or "[]")
        radky = json.loads(f.get("radky") or "[]")
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatná data exportu.")
    if not isinstance(hlavicky, list) or not isinstance(radky, list) or not hlavicky:
        raise HTTPException(status_code=400, detail="Není co exportovat.")
    obsah, typ, jmeno = hromadne.export(str(f.get("nazev") or "Export"), hlavicky, radky,
                                        "csv" if f.get("format") == "csv" else "xlsx")
    with db.spojeni() as conn:
        from . import audit
        audit.zapis(conn, u["email"], "export", str(f.get("nazev") or "")[:100], "export", None,
                    {"radku": len(radky), "format": f.get("format") or "xlsx"})
    return Response(obsah, media_type=typ, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(jmeno)}"})


@router.post("/kos/{druh}/vysypat")
async def kos_vysypat(request: Request, druh: str, u=Depends(auth.prihlaseny)):
    """Celý koš daného seznamu trvale smazat (jen admin)."""
    from . import kos
    f = await request.form()
    zpet = str(f.get("zpet") or "/")
    with db.spojeni() as conn:
        return _zpet(zpet, kos.zprava(*kos.vysypat(conn, u, druh)))


@router.post("/hromadne/{druh}/{akce}")
async def hromadne_akce(request: Request, druh: str, akce: str, u=Depends(auth.prihlaseny)):
    f = await request.form()
    ids = f.getlist("ids")
    zpet = str(f.get("zpet") or "/")
    if akce == "trvale":                                   # trvalé smazání z koše – zpráva s důvody přeskočení
        from . import kos
        if druh not in kos.DRUHY:
            raise HTTPException(status_code=404, detail="Tento seznam koš nemá.")
        with db.spojeni() as conn:
            return _zpet(zpet, kos.zprava(*kos.vysypat(conn, u, druh, ids)))
    with db.spojeni() as conn:
        hotovo, preskoceno = hromadne.proved(conn, u, druh, akce, ids)
    nazev = next((a["nazev"] for a in [a for sl in hromadne.DRUHY.get(druh, {}).get("akce", {})
                                                    for a in hromadne.akce_pro(u, druh, sl)] if a["kod"] == akce), akce)
    zprava = f"{nazev}: {hotovo} z {hotovo + preskoceno}" + (" (ostatní se nezměnily)" if preskoceno else "")
    return _zpet(zpet, zprava)
