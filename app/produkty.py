"""Produkty a služby pro prodej (Luděk 11. 12. 2026).

Produkt = skladová karta (jedna karta). Přepínač `skladova`: skladová položka má stav, pohyby a nákup; neskladová
(služba, montáž, doprava) se jen prodává. Prodejní údaje: krátký a dlouhý popis, prodejní jednotka, nákupní cena
(prázdná = vážený průměr skladu), základní prodejní cena bez DPH v Kč (a volitelně v EUR), sazby DPH ČR a SR,
další obrázky (galerie) pro nabídky a rozpisy.
"""
import io
from decimal import Decimal

from fastapi import HTTPException

from . import audit
from . import sklad as sk

DPH = {"CZ": (21, 12, 0), "SK": (23, 19, 5, 0)}
PRODEJNI_MJ = ("ks", "m", "m²", "m³", "bm", "kg", "h", "km", "den", "paušál", "sada")
FOTO_MAX = 10 * 1024 * 1024
POLE = ("skladova", "prodejni", "popis_kratky", "popis_dlouhy", "prodejni_mj", "nakupni_cena", "prodejni_cena",
        "prodejni_cena_eur", "dph_cz", "dph_sk")


def _t(v, n):
    return (str(v) if v is not None else "").strip()[:n]


def _sazba(v, zeme):
    try:
        t = str(v if v is not None else "").strip().replace(",", ".")
        s = int(float(t)) if t else DPH[zeme][0]
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Sazba DPH {zeme}: zadejte číslo.")
    if s not in DPH[zeme]:
        raise HTTPException(status_code=400, detail=f"Sazba DPH {zeme} {s} % neexistuje (povoleno {', '.join(map(str, DPH[zeme]))} %).")
    return s


def prodej_data(f, smi_nakup=True, stara=None):
    """Prodejní část karty z formuláře; nákupní cenu mění jen kdo vidí nákupní ceny (jinak zůstane)."""
    d = {"skladova": bool(f.get("skladova")) if f.get("skladova_pole") else (stara["skladova"] if stara else True),
         "prodejni": bool(f.get("prodejni")) if f.get("prodejni_pole") else (stara["prodejni"] if stara else True),
         "popis_kratky": _t(f.get("popis_kratky"), 300), "popis_dlouhy": _t(f.get("popis_dlouhy"), 8000),
         "prodejni_mj": _t(f.get("prodejni_mj"), 20) or "ks",
         "nakupni_cena": sk.cislo(f.get("nakupni_cena"), "Nákupní cena") if smi_nakup
         else (stara["nakupni_cena"] if stara else None),
         "prodejni_cena": sk.cislo(f.get("prodejni_cena"), "Prodejní cena"),
         "prodejni_cena_eur": sk.cislo(f.get("prodejni_cena_eur"), "Prodejní cena EUR"),
         "dph_cz": _sazba(f.get("dph_cz"), "CZ"), "dph_sk": _sazba(f.get("dph_sk"), "SK")}
    for k in ("nakupni_cena", "prodejni_cena", "prodejni_cena_eur"):
        if d[k] is not None and d[k] < 0:
            raise HTTPException(status_code=400, detail="Cena nemůže být záporná.")
    return d


def produkt(conn, kid):
    k = conn.execute("SELECT k.*, h.nazev AS kategorie FROM skladova_karta k LEFT JOIN ciselnik_hodnota h "
                     "ON h.id = k.kategorie_id WHERE k.id = %s", (kid,)).fetchone()
    if k is None:
        raise HTTPException(status_code=404, detail="Produkt nenalezen.")
    return k


def prumerna_cena(conn, kid):
    """Vážená průměrná nákupní cena za kus (Kč) ze všech skladů, nebo None."""
    r = conn.execute("SELECT sum(kusy) AS kusy, sum(kusy * cena_ks_czk) AS hodnota FROM pohyb WHERE karta_id = %s",
                     (kid,)).fetchone()
    if r and r["kusy"] and r["kusy"] > 0 and r["hodnota"] is not None:
        return (r["hodnota"] / r["kusy"]).quantize(Decimal("0.0001"))
    return None


def nakupni_zaklad(conn, k):
    return k["nakupni_cena"] if k["nakupni_cena"] is not None else (prumerna_cena(conn, k["id"]) if k["skladova"] else None)


def seznam(conn, q="", kategorie_id=None, typ="", jen_aktivni=True, limit=500, kos=False):
    podm, arg = ["k.smazano IS NOT NULL" if kos else "k.smazano IS NULL"], {"l": limit}
    if jen_aktivni and not kos:
        podm.append("k.aktivni")
    if typ == "skladove":
        podm.append("k.skladova")
    elif typ == "sluzby":
        podm.append("NOT k.skladova")
    elif typ == "neprodejni":
        podm.append("NOT k.prodejni")
    if kategorie_id:
        podm.append("k.kategorie_id = %(kat)s")
        arg["kat"] = kategorie_id
    if q:
        podm.append("(k.kod ILIKE %(v)s OR k.nazev ILIKE %(v)s OR k.popis_kratky ILIKE %(v)s OR k.druh ILIKE %(v)s)")
        arg["v"] = f"%{q}%"
    return conn.execute(
        "SELECT k.*, h.nazev AS kategorie, (SELECT extract(epoch FROM o.zmeneno)::bigint FROM karta_obrazek o "
        "WHERE o.karta_id = k.id) AS obrazek_verze, (SELECT count(*) FROM karta_foto f WHERE f.karta_id = k.id) AS fotek "
        "FROM skladova_karta k LEFT JOIN ciselnik_hodnota h ON h.id = k.kategorie_id" +
        (" WHERE " + " AND ".join(podm) if podm else "") + " ORDER BY h.poradi NULLS LAST, k.kod LIMIT %(l)s",
        arg).fetchall()


def zaloz(conn, kdo, f, smi_nakup=True):
    """Nový produkt / služba: skladová karta s prodejními údaji (skladové údaje doplní sklad na skladové kartě)."""
    d = sk.karta_data({"kod": f.get("kod"), "nazev": f.get("nazev"), "kategorie_id": f.get("kategorie_id"),
                       "nakupni_mj": f.get("prodejni_mj") or "ks", "ks_na_mj": "1", "poznamka": f.get("poznamka")})
    k = sk.karta_zaloz(conn, kdo, d)
    p = prodej_data(f, smi_nakup)
    _zapis(conn, kdo, k["id"], p, None)
    return k["id"]


def _zapis(conn, kdo, kid, p, stara):
    conn.execute(f"UPDATE skladova_karta SET {', '.join(k + ' = %s' for k in p)}, zmeneno = now() WHERE id = %s",
                 list(p.values()) + [kid])
    zmeny = {k: v for k, v in p.items() if stara is None or stara[k] != v}
    if zmeny:
        kod = conn.execute("SELECT kod FROM skladova_karta WHERE id = %s", (kid,)).fetchone()["kod"]
        audit.zapis(conn, kdo, "skladova_karta", kod, "prodej", sk._json({k: stara[k] for k in zmeny}) if stara else None,
                    sk._json(zmeny))


def uprav(conn, kdo, kid, f, smi_nakup=True):
    """Úprava produktu: kód, název, kategorie, aktivní + prodejní údaje."""
    from . import kategorie
    stara = produkt(conn, kid)
    kod, nazev = _t(f.get("kod"), 60), _t(f.get("nazev"), 250)
    if not kod or not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte kód a název.")
    sk._bez_duplicity(conn, kod, kid)
    kat = f.get("kategorie_id") or None
    druh = kategorie.hodnota(conn, int(kat), "kategorie_sortimentu")["nazev"] if kat else ""
    aktivni = bool(f.get("aktivni")) if f.get("aktivni_pole") else stara["aktivni"]
    zaklad = {"kod": kod, "nazev": nazev, "kategorie_id": int(kat) if kat else None, "druh": druh, "aktivni": aktivni}
    zmeny = {k: v for k, v in zaklad.items() if stara[k] != v}
    if zmeny:
        conn.execute(f"UPDATE skladova_karta SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                     list(zmeny.values()) + [kid])
        audit.zapis(conn, kdo, "skladova_karta", kod, "zmena", sk._json({k: stara[k] for k in zmeny}), sk._json(zmeny))
    p = prodej_data(f, smi_nakup, stara)
    if stara["skladova"] and not p["skladova"]:
        if conn.execute("SELECT 1 FROM pohyb WHERE karta_id = %s LIMIT 1", (kid,)).fetchone():
            raise HTTPException(status_code=409, detail="Karta má skladové pohyby – nejde přepnout na neskladovou.")
    _zapis(conn, kdo, kid, p, stara)


# --- galerie

def fotky(conn, kid):
    return conn.execute("SELECT id, poradi, popis, mime, vytvoreno FROM karta_foto WHERE karta_id = %s "
                        "ORDER BY poradi, id", (kid,)).fetchall()


def _zmensi(obsah):
    from PIL import Image, ImageOps, UnidentifiedImageError
    if len(obsah) > FOTO_MAX:
        raise HTTPException(status_code=400, detail="Obrázek je větší než 10 MB.")
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(obsah)))
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="Soubor není obrázek (JPEG, PNG, WebP).")
    img.thumbnail((1600, 1600))
    v = io.BytesIO()
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img.save(v, "PNG")
        return v.getvalue(), "image/png"
    img.convert("RGB").save(v, "JPEG", quality=85)
    return v.getvalue(), "image/jpeg"


def pridej_foto(conn, kdo, kid, obsah, popis=""):
    k = produkt(conn, kid)
    data, mime = _zmensi(obsah)
    poradi = conn.execute("SELECT coalesce(max(poradi), 0) + 1 AS n FROM karta_foto WHERE karta_id = %s",
                          (kid,)).fetchone()["n"]
    fid = conn.execute("INSERT INTO karta_foto (karta_id, poradi, mime, data, popis, kdo) VALUES (%s, %s, %s, %s, %s, %s) "
                       "RETURNING id", (kid, poradi, mime, data, _t(popis, 300), kdo)).fetchone()["id"]
    audit.zapis(conn, kdo, "skladova_karta", k["kod"], "foto_pridano", None, {"foto": fid})
    return fid


def foto(conn, kid, fid):
    r = conn.execute("SELECT * FROM karta_foto WHERE id = %s AND karta_id = %s", (fid, kid)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Obrázek nenalezen.")
    return r


def smaz_foto(conn, kdo, kid, fid):
    foto(conn, kid, fid)
    conn.execute("DELETE FROM karta_foto WHERE id = %s", (fid,))
    audit.zapis(conn, kdo, "skladova_karta", produkt(conn, kid)["kod"], "foto_smazano", {"foto": fid}, None)


def nastav_hlavni(conn, kdo, kid, fid):
    """Obrázek z galerie se stane hlavním (dosavadní hlavní se přesune do galerie)."""
    f = foto(conn, kid, fid)
    stary = sk.obrazek(conn, kid)
    conn.execute("INSERT INTO karta_obrazek (karta_id, mime, data, kdo) VALUES (%s, %s, %s, %s) ON CONFLICT (karta_id) "
                 "DO UPDATE SET mime = EXCLUDED.mime, data = EXCLUDED.data, kdo = EXCLUDED.kdo, zmeneno = now()",
                 (kid, f["mime"], f["data"], kdo))
    if stary:
        conn.execute("UPDATE karta_foto SET mime = %s, data = %s WHERE id = %s", (stary["mime"], stary["data"], fid))
    else:
        conn.execute("DELETE FROM karta_foto WHERE id = %s", (fid,))
    audit.zapis(conn, kdo, "skladova_karta", produkt(conn, kid)["kod"], "foto_hlavni", None, {"foto": fid})
