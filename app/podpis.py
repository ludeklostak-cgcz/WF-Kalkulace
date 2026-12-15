"""Podpis v e-mailech: HTML z editoru na kartě uživatele (Správa → Uživatelé) nebo v Můj profil a podpis.

Převzato ze Stavby-legal (0.48). Podpis se připojí k e-mailům, které aplikace odešle za uživatele (odeslani.posli).
Obrázky v podpisu jsou v tabulce podpis_obrazek a do e-mailu se vkládají jako vložené přílohy (cid:), takže je
klient vidí i bez přístupu do aplikace. Bez HTML podpisu zůstává textový podpis z údajů uživatele a firmy.
"""
import html as _html
import io
import re

from fastapi import HTTPException

from . import audit

_OBR = re.compile(r"^/podpis/obrazek/(\d+)$")
ZNACKY = {"p", "br", "b", "strong", "i", "em", "u", "s", "span", "div", "a", "ul", "ol", "li", "h3", "h4", "img",
          "table", "tbody", "tr", "td", "hr"}
_STYL = {"style"}
ATRIBUTY = {**{z: _STYL for z in ZNACKY}, "a": {"href", "target", "style"},
            "img": {"src", "alt", "width", "height", "style"}, "table": {"style", "cellpadding", "cellspacing"},
            "td": {"style", "width", "valign"}}


def _filtr(tag, atr, hodnota):
    if tag == "img" and atr == "src":
        return hodnota if _OBR.match(hodnota) or hodnota.startswith("https://") else None
    if tag == "img" and atr in ("width", "height"):
        return hodnota if hodnota.isdigit() and 0 < int(hodnota) <= 600 else None
    return hodnota


def cisty(v):
    import nh3
    v = (v or "").strip()[:30000]
    if not v or re.fullmatch(r"(<br>|<p><br></p>|<div><br></div>|\s)*", v):
        return ""
    v = nh3.clean(v, tags=ZNACKY, attributes=ATRIBUTY, attribute_filter=_filtr,
                  filter_style_properties={"color", "background-color", "text-align", "font-weight", "font-size",
                                           "width", "height", "max-width", "border-left", "padding", "padding-left",
                                           "margin", "vertical-align"},
                  url_schemes={"http", "https", "mailto", "tel"}, link_rel="noopener noreferrer")
    return re.sub(r"<img(?![^>]*\bsrc=)[^>]*>", "", v)


def nacti(conn, email):
    r = conn.execute("SELECT podpis_email FROM uzivatel WHERE email = %s", ((email or "").lower(),)).fetchone()
    return (r["podpis_email"] if r else "") or ""


def _over(conn, email):
    if not conn.execute("SELECT 1 FROM uzivatel WHERE email = %s", (email,)).fetchone():
        raise HTTPException(status_code=404, detail="Uživatel neexistuje.")


def uloz(conn, kdo, email, html):
    _over(conn, email)
    novy = cisty(html)
    stary = nacti(conn, email)
    conn.execute("UPDATE uzivatel SET podpis_email = %s WHERE email = %s", (novy, email))
    if novy != stary:
        audit.zapis(conn, kdo, "uzivatel", email, "zmena", None, {"podpis_email": "upraven" if novy else "smazán"})
    return novy


def _obrazek_png_jpg(obsah, max_sirka):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(obsah)) as im:
        im = ImageOps.exif_transpose(im)
        pruhledny = im.mode in ("RGBA", "LA", "P") and ("transparency" in im.info or im.mode != "P")
        im = im.convert("RGBA" if pruhledny else "RGB")
        if im.width > max_sirka:
            im.thumbnail((max_sirka, max_sirka * im.height // im.width or 1))
        b = io.BytesIO()
        if pruhledny:
            im.save(b, "PNG")
            return b.getvalue(), "image/png"
        im.save(b, "JPEG", quality=90)
        return b.getvalue(), "image/jpeg"


def uloz_obrazek(conn, email, obsah, mime):
    """Obrázek do podpisu (PNG/JPG/GIF do 3 MB) → zmenší se na max. 600 px šířky; vrací id."""
    _over(conn, email)
    if mime not in ("image/png", "image/jpeg", "image/gif") or not obsah or len(obsah) > 3 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Obrázek musí být PNG, JPG nebo GIF do 3 MB.")
    try:
        data, mime = _obrazek_png_jpg(obsah, 600)
    except Exception:                                       # noqa: BLE001
        raise HTTPException(status_code=400, detail="Soubor nejde přečíst jako obrázek.")
    return conn.execute("INSERT INTO podpis_obrazek (email, data, mime) VALUES (%s, %s, %s) RETURNING id",
                        (email, data, mime)).fetchone()["id"]


def obrazek(conn, oid):
    return conn.execute("SELECT * FROM podpis_obrazek WHERE id = %s", (oid,)).fetchone()


def orizni_okraje(data):
    """Logo bez prázdných (průhledných / bílých) okrajů – v podpisu sedí k textu."""
    from PIL import Image, ImageChops
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGBA")
        bbox = im.getchannel("A").getbbox()
        if bbox == (0, 0, im.width, im.height) or bbox is None:
            pozadi = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bbox = ImageChops.difference(im, pozadi).convert("L").point(lambda x: 255 if x > 12 else 0).getbbox()
        if bbox:
            im = im.crop(bbox)
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()


def vychozi(conn, email):
    """Návrh podpisu z údajů uživatele (jméno, funkce, mobil) a firmy (Nastavení → Firma), s barevným logem."""
    from . import nastaveni_firmy, odeslani
    u = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email,)).fetchone()
    if not u:
        raise HTTPException(status_code=404, detail="Uživatel neexistuje.")
    f = nastaveni_firmy.firma_dokumentu(conn)
    e = _html.escape
    radky = [f'<strong style="font-size: 15px; color: #1d2733">{e(u["jmeno"] or email)}</strong>']
    if u.get("funkce"):
        radky.append(f'<span style="color: #5d6b7b">{e(u["funkce"])}</span>')
    kontakt = []
    if u.get("telefon"):
        tel = odeslani.hezky_telefon(u["telefon"])
        kontakt.append(f'tel. <a href="tel:{e(u["telefon"].replace(" ", ""))}">{e(tel)}</a>')
    kontakt.append(f'<a href="mailto:{e(email)}">{e(email)}</a>')
    radky.append(" · ".join(kontakt))
    spolecnost = (f.get("pravni_nazev") or "").split(" – ")[0].strip()
    firma = " · ".join(x for x in (f.get("nazev"), spolecnost) if x)
    if firma:
        radky.append(f'<strong style="color: #0f70b7">{e(firma)}</strong>')
    if f.get("sidlo") or f.get("adresa"):
        radky.append(f'<span style="color: #5d6b7b">{e(f.get("adresa") or f.get("sidlo"))}</span>')
    if f.get("web"):
        web = f["web"] if f["web"].startswith("http") else "https://" + f["web"]
        radky.append(f'<a href="{e(web)}">{e(f["web"])}</a>')
    html = "<p>" + "<br>".join(radky) + "</p>"
    logo = nastaveni_firmy.logo_dokumentu(conn)
    if logo:
        try:
            oid = uloz_obrazek(conn, email, orizni_okraje(logo), "image/png")
            html += f'<p><img src="/podpis/obrazek/{oid}" alt="{e(f.get("nazev") or "logo")}" width="180"></p>'
        except HTTPException:
            pass
    return cisty(html)


# ------------------------------------------------------------------------------------------- použití v e-mailu
def prosty(html):
    """HTML podpisu → prostý text (textová část e-mailu)."""
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h[34]>|</li>", "\n", html or "")
    t = re.sub(r"(?i)</td>", "  ", t)
    t = _html.unescape(re.sub(r"<[^>]+>", "", t))
    return "\n".join(r.strip() for r in t.splitlines() if r.strip())


def do_emailu(conn, email):
    """(html podpisu s cid: obrázky, prostý text, vložené obrázky [(cid, data, mime)]) – nebo None bez podpisu."""
    sig = nacti(conn, email)
    if not sig:
        return None
    vlozene = []

    def nahrad(m):
        r = obrazek(conn, int(m.group(2)))
        if not r:
            return ""
        cid = f"podpis{r['id']}@wood-forte"
        if cid not in [c for c, _, _ in vlozene]:
            vlozene.append((cid, bytes(r["data"]), r["mime"]))
        return f'{m.group(1)}cid:{cid}{m.group(3)}'

    return re.sub(r'(src=")/podpis/obrazek/(\d+)(")', nahrad, sig), prosty(sig), vlozene
