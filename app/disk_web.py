"""Správa → Google Disk (/nastaveni/disk): účet aplikace, sdílené disky, složka aplikace, složky výrobků,
podsložky obchodního případu, zapnutí, test připojení a přesun souborů z databáze na Disk."""

from fastapi import APIRouter, Depends, Request

from . import auth, db, disk, disk_zapis, pozadi, prava
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.get("/nastaveni/disk")
def stranka(request: Request, test: str = "", zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        n = disk.nastaveni(conn)
        zbyva = disk_zapis.zbyva_presunout(conn)
        slozek = conn.execute("SELECT count(*) AS n FROM disk_slozka").fetchone()["n"]
        pripadu = conn.execute("SELECT count(*) AS n FROM poptavka WHERE disk ? 'op'").fetchone()["n"]
    vysledek = disk.test() if test and disk.prostredi() else None
    return _stranka(request, "nastaveni_disk.html", u, n=n, prostredi=disk.prostredi(), zapnuto=disk.zapnuto(),
                    ucet=disk.ucet() if disk.prostredi() else None, vysledek=vysledek, zbyva=zbyva, slozek=slozek,
                    pripadu=pripadu, SLOZKY=disk.PRODUKTY, OSTATNI=disk.OSTATNI, POPIS=disk.POPIS_PODSLOZEK,
                    zprava=zprava, muze=prava.smi(u, "sprava", "uprava"))


@router.post("/nastaveni/disk")
async def uloz(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    from . import nastaveni_firmy
    f = await _form(request)
    h = {k: str(f.get(k) or "").strip() or v for k, v in disk.VYCHOZI.items()}
    h["zapnuto"] = bool(f.get("zapnuto"))
    h["podslozky"] = {k: (str(f.get(f"pod_{k}") or "").strip() or v)[:80] for k, v in disk.PODSLOZKY_OP.items()}
    with db.spojeni() as conn:
        nastaveni_firmy.uloz(conn, u["email"], "disk", h)
    disk.vymaz_cache()
    return _zpet("/nastaveni/disk", "Nastavení Google Disku uloženo" + (" – ukládání je zapnuté" if h["zapnuto"] else ""))


@router.post("/nastaveni/disk/presun")
def presun(u=Depends(auth.pravo("sprava", "uprava"))):
    if not disk.zapnuto():
        return _zpet("/nastaveni/disk", "Nejdřív ukládání na Disk zapněte (a ověřte testem).")
    uid = pozadi.spust(u["email"], "disk_presun", "Přesun souborů z databáze na Google Disk",
                       lambda _uid: ("/nastaveni/disk", disk_zapis.presun_vse()))
    return pozadi.presmeruj(uid, u["email"], "/nastaveni/disk",
                            "Přesun souborů na Disk běží na pozadí – průběh ukazují hodiny nahoře")
