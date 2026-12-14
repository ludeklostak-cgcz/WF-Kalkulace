"""Modul Data (/data, /data/{případ}) a Nahrát (/nahrat): soubory obchodních případů na Google Disku jen přes aplikaci,
podle práv k podsložkám (moduly práv data_*)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from . import audit, auth, data, db, disk
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


def _over(u, akce="cteni"):
    if not data.ma_pristup(u, akce):
        raise HTTPException(status_code=403, detail="K datům zakázek nemáte přístup.")


@router.get("/data")
def prehled(request: Request, q: str = "", u=Depends(auth.prihlaseny)):
    _over(u)
    with db.spojeni() as conn:
        pripady = data.pripady(conn, u, q.strip())
        nazvy = data.podslozky(conn)
        posledni = data.historie(conn, limit=200)
    radky = []
    for p in pripady:
        ps = data.prava_slozek(u, p)
        citelne = [k for k in nazvy if ps[k]["cteni"]]
        if citelne:
            radky.append({"p": p, "slozky": citelne})
    viditelne = {r["p"]["id"] for r in radky}
    historie = [h for h in posledni if h["poptavka_id"] in viditelne and h["stav"] == "hotovo"][:30]
    return _stranka(request, "data.html", u, radky=radky, nazvy=nazvy, q=q, historie=historie,
                    muze_nahrat=data.ma_pristup(u, "zapis"), zapnuto=disk.zapnuto())


@router.get("/data/{cislo}")
def slozka(request: Request, cislo: str, slozka: str = "", zprava: str = "", u=Depends(auth.prihlaseny)):
    _over(u)
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
        nazvy = data.podslozky(conn)
    ps = data.prava_slozek(u, p)
    if not any(ps[k]["cteni"] for k in nazvy):
        raise HTTPException(status_code=403, detail="K datům této zakázky nemáte přístup.")
    d = p["disk"] or {}
    polozky, umisteni, klic = [], [], None
    if d.get("op") and disk.zapnuto():
        if not slozka:
            polozky = [{"id": d[k], "name": nazvy[k], "mimeType": disk.SLOZKA, "klic": k} for k in nazvy
                       if ps[k]["cteni"] and d.get(k)]
        else:
            klic = data.podslozka_souboru(d, slozka, je_slozka=True)
            if not klic or not ps[klic]["cteni"]:
                raise HTTPException(status_code=404, detail="Složka nepatří k zakázce nebo k ní nemáte přístup.")
            polozky = disk.seznam(slozka)
            x = slozka
            while x and x != d.get(klic) and len(umisteni) < 8:
                m = disk.metadata(x)
                umisteni.insert(0, (x, m.get("name")))
                x = (m.get("parents") or [None])[0]
            umisteni.insert(0, (d[klic], nazvy[klic]))
    return _stranka(request, "data_slozka.html", u, p=p, d=d, polozky=polozky, umisteni=umisteni, slozka=slozka,
                    klic=klic, ps=ps, nazvy=nazvy, SLOZKA=disk.SLOZKA, zapnuto=disk.zapnuto(), zprava=zprava,
                    muze_nahrat=any(ps[k]["zapis"] for k in nazvy), hloubka=len(umisteni) - 1,
                    MAX_HLOUBKA=data.MAX_HLOUBKA)


@router.post("/data/{cislo}/slozka")
async def nova_slozka(request: Request, cislo: str, u=Depends(auth.prihlaseny)):
    """Nová složka v podsložce případu (nebo ve složce pod ní) – podle práva zápisu k podsložce."""
    _over(u, "zapis")
    f = await _form(request)
    rodic = str(f.get("rodic") or "")
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
        fid, _, cesta = data.nova_slozka(conn, u, p, rodic, f.get("nazev"))
    return _zpet(f"/data/{cislo}?slozka={quote(fid)}", f"Složka {cesta} je připravená – nahrajte do ní soubory")


@router.get("/data/{cislo}/slozky")
def slozky(cislo: str, klic: str, u=Depends(auth.prihlaseny)):
    """Složky pod podsložkou pro výběr při nahrávání (JSON)."""
    _over(u, "zapis")
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
        return JSONResponse({"slozky": [{"id": i, "cesta": c} for i, c in data.strom(conn, u, p, klic)]})


def _zip(conn, u, p, slozka="", vybrane=()):
    nazev, polozky = data.k_zipu(conn, u, p, slozka, vybrane)
    from . import poptavky as pp
    pp.udalost(conn, p["id"], u["email"], "zmena", f"Staženo hromadně: {nazev} ({len(polozky)} souborů)")
    audit.zapis(conn, u["email"], "data", p["id"], "export", None, {"zip": nazev, "souboru": len(polozky)})
    return StreamingResponse(data.zip_proud(polozky), media_type="application/zip",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nazev)}",
                                      "X-Content-Type-Options": "nosniff"})


@router.get("/data/{cislo}/zip")
def zip_slozky(cislo: str, slozka: str = "", u=Depends(auth.prihlaseny)):
    """Celá složka (nebo celá zakázka, když není zadaná složka) jako ZIP."""
    _over(u)
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
        return _zip(conn, u, p, slozka=slozka)


@router.post("/data/{cislo}/zip")
async def zip_vybrane(request: Request, cislo: str, u=Depends(auth.prihlaseny)):
    """Vybrané soubory a složky jako ZIP."""
    _over(u)
    form = await request.form()
    vybrane = [str(x) for x in form.getlist("f") if str(x).strip()][:500]
    if not vybrane:
        return _zpet(f"/data/{cislo}" + (f"?slozka={quote(str(form.get('slozka')))}" if form.get("slozka") else ""),
                     "Zaškrtněte soubory nebo složky ke stažení")
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
        return _zip(conn, u, p, vybrane=vybrane)


@router.get("/data/{cislo}/soubor/{fid}")
def soubor(cislo: str, fid: str, u=Depends(auth.prihlaseny)):
    _over(u)
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
    try:
        m = disk.metadata(fid)
    except disk.ChybaDisku:
        raise HTTPException(status_code=404, detail="Soubor nenalezen.")
    k = data.podslozka_souboru(p["disk"] or {}, fid) if m.get("mimeType") != disk.SLOZKA else None
    if not k or not data.muze(u, p, k, "cteni"):
        raise HTTPException(status_code=404, detail="Soubor nepatří k zakázce nebo k němu nemáte přístup.")
    inline = m.get("mimeType") in ("application/pdf", "image/jpeg", "image/png", "image/webp")
    hlavicky = {"Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(m.get('name') or 'soubor')}",
                "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}
    if m.get("size"):
        hlavicky["Content-Length"] = str(m["size"])
    return StreamingResponse(disk.proud(fid), media_type=m.get("mimeType") or "application/octet-stream", headers=hlavicky)


@router.post("/data/{cislo}/soubor/{fid}/smazat")
async def smazat(request: Request, cislo: str, fid: str, u=Depends(auth.prihlaseny)):
    f = await _form(request)
    with db.spojeni() as conn:
        p = data.pripad(conn, cislo)
        data.smaz(conn, u, p, fid)
    zpet = f.get("slozka") or ""
    return _zpet(f"/data/{cislo}" + (f"?slozka={quote(zpet)}" if zpet else ""), "Přesunuto do koše Disku")


# --- Nahrát ----------------------------------------------------------------------------------------------------

@router.get("/nahrat")
def nahrat(request: Request, pripad: str = "", slozka: str = "", cil: str = "", u=Depends(auth.prihlaseny)):
    _over(u, "zapis")
    with db.spojeni() as conn:
        pripady = data.pripady(conn, u, jen_se_slozkou=False, limit=500)
        nazvy = data.podslozky(conn)
        historie = data.historie(conn, kdo=u["email"])
    # u každého případu podsložky, kam smí uživatel nahrávat (Jen moje se liší případ od případu)
    moznosti = []
    for p in pripady:
        ps = data.prava_slozek(u, p)
        zapis = [k for k in nazvy if ps[k]["zapis"]]
        if zapis:
            moznosti.append({"p": p, "slozky": zapis})
    return _stranka(request, "nahrat.html", u, moznosti=moznosti, nazvy=nazvy, historie=historie, pripad=pripad.upper(),
                    slozka=slozka, cil=cil, zapnuto=disk.zapnuto())


@router.post("/nahrat/start")
async def nahrat_start(request: Request, u=Depends(auth.prihlaseny)):
    _over(u, "zapis")
    f = await _form(request)
    try:
        with db.spojeni() as conn:
            return JSONResponse({"ok": True, **data.start(conn, u, f)})
    except HTTPException as e:
        return JSONResponse({"ok": False, "zprava": e.detail}, status_code=200)


@router.post("/nahrat/{nid}/kus")
async def nahrat_kus(request: Request, nid: int, od: int = 0, u=Depends(auth.prihlaseny)):
    _over(u, "zapis")
    obsah = await request.body()
    try:
        with db.spojeni() as conn:
            v = data.kus(conn, u, nid, od, obsah)
        return JSONResponse({"ok": not v.get("chyba"), "zprava": v.get("chyba", ""), **v})
    except HTTPException as e:
        return JSONResponse({"ok": False, "zprava": e.detail}, status_code=200)
