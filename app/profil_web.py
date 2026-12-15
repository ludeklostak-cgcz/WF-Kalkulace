"""Můj profil a podpis, fotka uživatele a podpis v e-mailech (editor s obrázky) – převzato ze Stavby-legal."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from . import auth, db, odeslani, podpis, prava, profil, uzivatele

router = APIRouter()


def _smi(u, email):
    """Svůj profil a podpis upravuje uživatel sám, cizí jen správce (Správa – úprava)."""
    if email != u["email"] and not prava.smi(u, "sprava", "uprava"):
        raise HTTPException(status_code=403, detail="Upravit může jen sám uživatel nebo správce.")


def _zpet(url, zprava):
    url = url if url.startswith("/") and not url.startswith("//") else "/muj-profil"
    cesta, _, kotva = url.partition("#")
    return RedirectResponse(f"{cesta}{'&' if '?' in cesta else '?'}zprava={quote(zprava)}" + (f"#{kotva}" if kotva else ""),
                            status_code=303)


@router.get("/muj-profil")
def muj_profil(request: Request, zprava: str = "", u=Depends(auth.prihlaseny)):
    from .main import stranka
    with db.spojeni() as conn:
        x = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (u["email"],)).fetchone()
    od = odeslani.odesilatele(u)
    return stranka(request, "muj_profil.html", u, x=x, zprava=zprava, odesilaci=od[0][0] if od else "",
                   vlastni_schranka=bool(od and od[0][1]))


@router.post("/muj-profil")
async def muj_profil_ulozit(request: Request, u=Depends(auth.prihlaseny)):
    f = await request.form()
    with db.spojeni() as conn:
        profil.jmeno(conn, u["email"], u["email"], str(f.get("jmeno") or ""))
        profil.funkce(conn, u["email"], u["email"], str(f.get("funkce") or ""))
        uzivatele.telefon(conn, u["email"], u["email"], str(f.get("telefon") or ""))
    return _zpet("/muj-profil", "Profil uložen")


@router.post("/uzivatele/foto")
async def foto_nahrat(request: Request, u=Depends(auth.prihlaseny)):
    """Fotka do nabídek; smazat=1 fotku odebere."""
    f = await request.form()
    email = str(f.get("email") or "").strip().lower()
    _smi(u, email)
    soubor, smazat = f.get("soubor"), bool(f.get("smazat"))
    obsah = b"" if smazat else (await soubor.read() if hasattr(soubor, "read") else b"")
    if not obsah and not smazat:
        raise HTTPException(status_code=400, detail="Vyberte fotku (JPG nebo PNG).")
    with db.spojeni() as conn:
        profil.foto(conn, u["email"], email, obsah, "" if smazat else (getattr(soubor, "content_type", "") or ""))
    return _zpet(str(f.get("zpet") or "/muj-profil"), "Fotka odebrána" if smazat else "Fotka nahrána")


@router.get("/uzivatele/foto")
def foto_zobraz(email: str, u=Depends(auth.prihlaseny)):
    email = email.strip().lower()
    if email != u["email"] and not prava.smi(u, "sprava", "cteni"):
        raise HTTPException(status_code=403, detail="Fotku vidí jen uživatel a správa.")
    with db.spojeni() as conn:
        x = conn.execute("SELECT foto, foto_mime FROM uzivatel WHERE email = %s", (email,)).fetchone()
    if not x or not x["foto"]:
        raise HTTPException(status_code=404, detail="Uživatel nemá fotku.")
    return Response(bytes(x["foto"]), media_type=x["foto_mime"] or "image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/uzivatele/podpis")
async def podpis_ulozit(request: Request, u=Depends(auth.prihlaseny)):
    """Podpis v e-mailech: akce ulozit / vychozi (návrh z údajů uživatele a firmy) / smazat."""
    f = await request.form()
    email = str(f.get("email") or "").strip().lower()
    _smi(u, email)
    akce = str(f.get("akce") or "ulozit")
    with db.spojeni() as conn:
        if akce == "vychozi":
            podpis.uloz(conn, u["email"], email, podpis.vychozi(conn, email))
            zprava = "Podpis navržený z údajů – upravte ho a uložte"
        elif akce == "smazat":
            podpis.uloz(conn, u["email"], email, "")
            zprava = "Podpis smazán"
        else:
            podpis.uloz(conn, u["email"], email, str(f.get("podpis") or ""))
            zprava = "Podpis uložen"
    return _zpet(str(f.get("zpet") or "/muj-profil#podpis"), zprava)


@router.post("/podpis/obrazek")
async def podpis_obrazek_nahrat(request: Request, email: str, u=Depends(auth.prihlaseny)):
    """Obrázek do podpisu z editoru → {"url": "/podpis/obrazek/ID"}."""
    email = email.strip().lower()
    _smi(u, email)
    f = await request.form()
    soubor = f.get("soubor")
    obsah = await soubor.read() if hasattr(soubor, "read") else b""
    with db.spojeni() as conn:
        oid = podpis.uloz_obrazek(conn, email, obsah, getattr(soubor, "content_type", "") or "")
    return JSONResponse({"url": f"/podpis/obrazek/{oid}"})


@router.get("/podpis/obrazek/{oid}")
def podpis_obrazek(oid: int, u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        r = podpis.obrazek(conn, oid)
    if not r:
        raise HTTPException(status_code=404, detail="Obrázek nenalezen.")
    return Response(bytes(r["data"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=86400"})
