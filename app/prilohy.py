"""Přílohy poptávky: projektová dokumentace, statika, fotky (i z tabletu), e-maily a odeslané nabídky.

Zatím se ukládají do databáze aplikace (tabulka priloha). Funkce níže jsou jediné místo, které ví, kde soubory leží,
takže při napojení Google Disku se změní jen tady.
"""
import hashlib
import mimetypes

from fastapi import HTTPException

from . import audit
from . import poptavky as pp

DRUHY = {"vykres": "Výkres / PD", "statika": "Statika", "foto": "Fotka", "zamereni": "Foto ze zaměření",
         "email": "E-mail",
         "nabidka": "Odeslaná nabídka", "jine": "Jiné"}
ZDROJE = {"nahrano": "nahráno", "email": "z e-mailu", "prilohy_ai": "analýza příloh", "nabidka": "odeslaná nabídka",
          "formular": "z webového formuláře", "statika": "ze Statiky"}
MAX_SOUBOR = 25 * 1024 * 1024
# zobrazit přímo v prohlížeči jen bezpečné typy (ne HTML/SVG – mohly by spustit skript)
NAHLED = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"}
PRO_CLAUDE = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"}
FOTO_PRO_CLAUDE = 5 * 1024 * 1024        # fotky z mobilu se před analýzou zmenší (limit API)


def mime_souboru(nazev, mime):
    mime = (mime or "").split(";")[0].strip().lower()
    if not mime or mime == "application/octet-stream":
        mime = mimetypes.guess_type(nazev or "")[0] or "application/octet-stream"
    return mime


def odhad_druhu(nazev, mime):
    n = (nazev or "").lower()
    if mime.startswith("image/"):
        return "foto"
    if n.endswith((".eml", ".msg")):
        return "email"
    if "static" in n or "statik" in n:
        return "statika"
    if mime == "application/pdf" or n.endswith((".dwg", ".dxf", ".ifc")):
        return "vykres"
    return "jine"


def uloz(conn, kdo, pid, nazev, mime, obsah, zdroj, druh=None, ai_navrh_id=None, popis=""):
    """Uloží soubor (stejný obsah u stejné poptávky se nezdvojí). Vrací id přílohy."""
    if not obsah:
        raise HTTPException(status_code=400, detail=f"Soubor {nazev} je prázdný.")
    if len(obsah) > MAX_SOUBOR:
        raise HTTPException(status_code=400, detail=f"Soubor {nazev} je větší než 25 MB.")
    nazev = (nazev or "soubor").replace("\\", "/").split("/")[-1][:200]
    mime = mime_souboru(nazev, mime)
    sha = hashlib.sha256(obsah).hexdigest()
    if pid is not None:
        stejny = conn.execute("SELECT id FROM priloha WHERE poptavka_id = %s AND sha256 = %s AND smazano IS NULL",
                              (pid, sha)).fetchone()
        if stejny:
            return stejny["id"]
    r = conn.execute(
        "INSERT INTO priloha (poptavka_id, ai_navrh_id, nazev, mime, velikost, sha256, obsah, druh, zdroj, popis, autor) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (pid, ai_navrh_id, nazev, mime, len(obsah), sha, obsah, druh if druh in DRUHY else odhad_druhu(nazev, mime),
         zdroj, popis, kdo)).fetchone()
    from . import disk, disk_zapis
    disk.na_pozadi(disk_zapis.priloha, r["id"], conn=conn)           # kopie na Google Disk, pak z DB pryč
    if pid is not None:
        pp.udalost(conn, pid, kdo, "zmena", f"Příloha {nazev} ({DRUHY[druh if druh in DRUHY else odhad_druhu(nazev, mime)]}, "
                                            f"{velikost_text(len(obsah))})")
    return r["id"]


def velikost_text(b):
    return f"{b / 1024 / 1024:.1f} MB".replace(".", ",") if b >= 1024 * 1024 else f"{max(1, round(b / 1024))} kB"


def seznam(conn, pid):
    return conn.execute(
        "SELECT p.id, p.nazev, p.mime, p.velikost, p.druh, p.zdroj, p.popis, p.autor, p.vytvoreno, "
        "coalesce(nullif(u.jmeno, ''), p.autor) AS autor_jmeno FROM priloha p "
        "LEFT JOIN uzivatel u ON u.email = p.autor WHERE p.poptavka_id = %s AND p.smazano IS NULL "
        "ORDER BY p.vytvoreno DESC", (pid,)).fetchall()


def soubor(conn, pid, prid):
    r = conn.execute("SELECT * FROM priloha WHERE id = %s AND poptavka_id = %s AND smazano IS NULL",
                     (prid, pid)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Příloha nenalezena.")
    return r                                     # obsah může být jen na Disku (disk_id) – prilohy_web ho streamuje


def smaz(conn, kdo, p, prid):
    r = soubor(conn, p["id"], prid)
    if r["druh"] == "nabidka":
        raise HTTPException(status_code=409, detail="Odeslanou nabídku nelze smazat – je to záznam o tom, co klient dostal.")
    conn.execute("UPDATE priloha SET smazano = now(), smazal = %s WHERE id = %s", (kdo, r["id"]))
    pp.udalost(conn, p["id"], kdo, "zmena", f"Smazána příloha {r['nazev']}")
    audit.zapis(conn, kdo, "priloha", str(r["id"]), "smazani", {"nazev": r["nazev"], "poptavka": p["cislo"]}, None)


def pro_analyzu(conn, pid, ids):
    """Uložené přílohy vybrané k analýze Claudem: [(id, název, mime, obsah)] – jen PDF a obrázky."""
    if not ids:
        return []
    from .disk_zapis import nacti
    rows = conn.execute("SELECT id, nazev, mime, obsah, disk_id FROM priloha WHERE poptavka_id = %s AND id = ANY(%s::uuid[]) "
                        "AND smazano IS NULL ORDER BY vytvoreno", (pid, list(ids))).fetchall()
    return [(r["id"], r["nazev"], *_pro_claude(r["mime"], nacti(r["obsah"], r["disk_id"]))) for r in rows
            if r["mime"] in PRO_CLAUDE]


def _pro_claude(mime, obsah):
    """Velké fotky zmenší (API přijme obrázek do 5 MB); PDF a malé obrázky beze změny."""
    if not mime.startswith("image/") or len(obsah) <= FOTO_PRO_CLAUDE * 0.9:
        return mime, obsah
    import io

    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(obsah))).convert("RGB")
    img.thumbnail((2000, 2000))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return "image/jpeg", buf.getvalue()


def prirad_navrhu(conn, kdo, nid, p):
    """Soubory z poptávky z e-mailu (uložené při analýze) přiřadí nově založené poptávce."""
    rows = conn.execute("UPDATE priloha SET poptavka_id = %s WHERE ai_navrh_id = %s AND poptavka_id IS NULL "
                        "RETURNING nazev", (p["id"], nid)).fetchall()
    if rows:
        pp.udalost(conn, p["id"], kdo, "zmena", "Přílohy z e-mailu: " + ", ".join(r["nazev"] for r in rows))
    return len(rows)
