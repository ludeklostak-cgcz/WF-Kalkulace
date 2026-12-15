"""Profil uživatele do nabídek a e-mailů: jméno, funkce, mobil a fotka (zpracovatel nabídky).

Převzato ze Stavby-legal (0.47). Údaje mění správce na kartě uživatele (Správa → Uživatelé) nebo uživatel sám
v Můj profil a podpis. Word nabídka je bere od toho, kdo nabídku zpracoval (nabidka.zpracoval).
"""
import io

from fastapi import HTTPException

from . import audit


def _uzivatel(conn, email):
    u = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email,)).fetchone()
    if u is None:
        raise HTTPException(status_code=404, detail="Uživatel neexistuje.")
    return u


def jmeno(conn, kdo, email, hodnota):
    """Jméno a příjmení (s diakritikou) – v aplikaci místo e-mailu, v nabídkách a v podpisu."""
    hodnota = " ".join((hodnota or "").split())[:120]
    u = _uzivatel(conn, email)
    if not hodnota or u["jmeno"] == hodnota:
        return
    conn.execute("UPDATE uzivatel SET jmeno = %s WHERE email = %s", (hodnota, email))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", {"jmeno": u["jmeno"]}, {"jmeno": hodnota})
    from . import main
    main._JMENA["cas"] = 0.0                                  # jména v aplikaci hned nově


def funkce(conn, kdo, email, hodnota):
    """Funkce / pozice (podpis v nabídce a v e-mailu, např. „obchodní a technický ředitel“)."""
    hodnota = " ".join((hodnota or "").split())[:120]
    u = _uzivatel(conn, email)
    if (u["funkce"] or "") == hodnota:
        return
    conn.execute("UPDATE uzivatel SET funkce = %s WHERE email = %s", (hodnota, email))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", {"funkce": u["funkce"]}, {"funkce": hodnota})


def foto(conn, kdo, email, obsah, mime):
    """Fotka do nabídek (zpracovatel) – JPG/PNG do 5 MB, zmenší se na 800 px. Prázdný obsah = odebrat."""
    _uzivatel(conn, email)
    if not obsah:
        conn.execute("UPDATE uzivatel SET foto = NULL, foto_mime = NULL WHERE email = %s", (email,))
        audit.zapis(conn, kdo, "uzivatel", email, "zmena", None, {"foto": "odebrána"})
        return
    if mime not in ("image/png", "image/jpeg") or len(obsah) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Fotka musí být JPG nebo PNG do 5 MB.")
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(obsah)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((800, 800))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=88)
    except Exception:                                         # noqa: BLE001
        raise HTTPException(status_code=400, detail="Soubor nejde přečíst jako obrázek.")
    conn.execute("UPDATE uzivatel SET foto = %s, foto_mime = 'image/jpeg' WHERE email = %s", (b.getvalue(), email))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", None, {"foto": "nahrána"})
