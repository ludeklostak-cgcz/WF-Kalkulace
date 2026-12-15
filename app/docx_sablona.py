"""Vyplnění Word šablony (.docx) ve stylu docxtemplater, jak ho používá Raynet: {pole}, {#seznam}…{/seznam}
(opakuje řádek tabulky, je-li sekce v jednom řádku; jinak blok odstavců/tabulek), {#podminka}…{/podminka},
{~~pole} = vložené odstavce (popis z HTML). Konec řádku v hodnotě = zalomení řádku ve Wordu.

Postup: v každém odstavci se značky rozdělené do více běhů (w:t) spojí do jednoho, sekce se rozšíří na celé
prvky (řádek / odstavce) a dokument se přeloží na šablonu Jinja s vlastními oddělovači, takže vnoření a rozsahy
proměnných řeší Jinja.
"""
import copy
import html
import io
import re
import zipfile

import jinja2
from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
ZNACKA = re.compile(r"\{([#/~^]?~?)\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}")
MARK = "wfmark"


def _q(tag):
    return f"{{{W}}}{tag}"


# --- 1) značky rozdělené do více w:t -------------------------------------------------------------------------

def _spoj_znacky(odstavec):
    """Značka rozdělená do více w:t (Word ji rozseká korekturou, formátem…) se přesune celá do prvního z nich."""
    tt = odstavec.findall(".//w:t", NS)
    texty = [t.text or "" for t in tt]
    cely = "".join(texty)
    if "{" not in cely:
        return
    vlastnik, pozice = [], []
    for i, s in enumerate(texty):
        vlastnik += [i] * len(s)
        pozice += list(range(len(s)))
    nove = [list(s) for s in texty]
    for m in re.finditer(r"\{[^{}]*\}", cely):
        a, b = m.start(), m.end()
        prvni = vlastnik[a]
        if all(vlastnik[j] == prvni for j in range(a, b)):
            continue
        posledni_v_prvnim = max(j for j in range(a, b) if vlastnik[j] == prvni)
        dalsi = "".join(cely[j] for j in range(a, b) if vlastnik[j] != prvni)
        for j in range(a, b):
            if vlastnik[j] != prvni:
                nove[vlastnik[j]][pozice[j]] = ""
        nove[prvni][pozice[posledni_v_prvnim]] += dalsi
    for t, znaky in zip(tt, nove):
        t.text = "".join(znaky)
        if "{" in t.text or t.text != t.text.strip():
            t.set(XML_SPACE, "preserve")


# --- 2) sekce na celé prvky ----------------------------------------------------------------------------------

def _predkove(el):
    out = []
    while el is not None:
        out.append(el)
        el = el.getparent()
    return out


def _znacka_el(kod):
    m = etree.Element(MARK)
    m.set("kod", kod)
    return m


def _odstavec(el):
    return next((a for a in _predkove(el) if a.tag == _q("p")), None)


def _jen_znacka(p, text):
    """Odstavec obsahuje jen tuto značku (a mezery)."""
    return "".join(t.text or "" for t in p.findall(".//w:t", NS)).strip() == text


def _sekce(koren):
    """Najde páry {#x}/{/x} (v pořadí dokumentu, vnořené) a nahradí je značkami Jinja na úrovni prvků."""
    while True:
        tt = [t for t in koren.iter(_q("t")) if t.text and ("{#" in t.text or "{^" in t.text)]
        if not tt:
            return
        t_open = tt[0]
        m = re.search(r"\{([#^])\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}", t_open.text)
        druh, jmeno = m.group(1), m.group(2)
        open_txt, close_txt = m.group(0), "{/" + jmeno + "}"
        # odpovídající uzavírací značka za otevírací (vnoření stejného jména se v šablonách nevyskytuje)
        vsechny = list(koren.iter(_q("t")))
        start = vsechny.index(t_open)
        t_close = None
        for t in vsechny[start:]:
            if t.text and close_txt in t.text and (t is not t_open or t.text.index(close_txt) > t.text.index(open_txt)):
                t_close = t
                break
        if t_close is None:
            raise ValueError(f"Šablona: chybí {close_txt}")
        p_o, p_c = _odstavec(t_open), _odstavec(t_close)
        kod_o = (f"for _x in seznam(_s, '{jmeno}')" if druh == "#" else f"if not ano(_s, '{jmeno}')")
        if druh == "#":
            kod_o += " %][%wf set _s = vnor(_s, _x)"
        kod_c = "endfor" if druh == "#" else "endif"
        if p_o is p_c:
            # uvnitř jednoho odstavce: značky přímo do textu
            t_open.text = t_open.text.replace(open_txt, f"\ue001{kod_o}\ue002", 1)
            t_close.text = t_close.text.replace(close_txt, f"\ue001{_konec(druh)}\ue002", 1)
            continue
        po, pc = _predkove(t_open), _predkove(t_close)
        spolecny = next(a for a in po if a in pc)
        tr_o = next((a for a in po if a.tag == _q("tr")), None)
        tr_c = next((a for a in pc if a.tag == _q("tr")), None)
        if tr_o is not None and tr_o is tr_c:
            # celý řádek tabulky
            t_open.text = t_open.text.replace(open_txt, "", 1)
            t_close.text = t_close.text.replace(close_txt, "", 1)
            tr_o.addprevious(_znacka_el(kod_o))
            tr_o.addnext(_znacka_el(_konec(druh)))
            continue
        # blok sourozenců pod společným předkem
        a = po[po.index(spolecny) - 1]
        b = pc[pc.index(spolecny) - 1]
        for t, txt in ((t_open, open_txt), (t_close, close_txt)):
            p = _odstavec(t)
            if _jen_znacka(p, txt):
                t.text = t.text.replace(txt, "", 1)
                p.set("wfsmazat", "1")
            else:
                t.text = t.text.replace(txt, "", 1)
        a.addprevious(_znacka_el(kod_o))
        b.addnext(_znacka_el(_konec(druh)))


def _konec(druh):
    return "endfor" if druh == "#" else "endif"


# --- 3) jednoduché značky a {~~html} -------------------------------------------------------------------------

def _znacky(koren):
    for t in koren.iter(_q("t")):
        if not t.text or "{" not in t.text:
            continue
        p = _odstavec(t)
        m_raw = re.fullmatch(r"\s*\{~~\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}\s*", t.text)
        if m_raw and p is not None and _jen_znacka(p, t.text.strip()):
            p.addprevious(_znacka_el(f"=raw(_s, '{m_raw.group(1)}')"))
            p.set("wfsmazat", "1")
            continue
        t.text = re.sub(r"\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\}", lambda m: f"\ue001={m.group(1)}\ue002", t.text)
        t.set(XML_SPACE, "preserve")


# --- 4) překlad na Jinja a vyplnění --------------------------------------------------------------------------

def _escape(v):
    return html.escape(v, quote=False)


def _hodnota(s, jmeno):
    for vrstva in s:
        if isinstance(vrstva, dict) and jmeno in vrstva:
            return vrstva[jmeno]
    return ""


def _text(s, jmeno):
    v = _hodnota(s, jmeno)
    if v is None:
        v = ""
    if isinstance(v, bool):
        v = "ano" if v else "ne"
    t = _escape(str(v))
    return t.replace("\r\n", "\n").replace("\n", '</w:t><w:br/><w:t xml:space="preserve">')


def _seznam(s, jmeno):
    v = _hodnota(s, jmeno)
    if isinstance(v, list):
        return v
    return [{}] if v else []


def _raw(s, jmeno):
    """HTML / prostý text → odstavce Wordu (tučné, kurzíva, odrážky jako text)."""
    v = _hodnota(s, jmeno) or ""
    v = re.sub(r"(?i)<br\s*/?>", "\n", str(v))
    v = re.sub(r"(?i)</(p|div|li|h\d)>", "\n", v)
    v = re.sub(r"(?i)<li[^>]*>", "• ", v)
    v = html.unescape(re.sub(r"<[^>]+>", "", v))
    odst = [x.strip() for x in v.split("\n") if x.strip()]
    return "".join(f'<w:p><w:pPr><w:spacing w:after="80"/></w:pPr><w:r><w:rPr><w:sz w:val="18"/></w:rPr>'
                   f'<w:t xml:space="preserve">{_escape(x)}</w:t></w:r></w:p>' for x in odst)


_PROSTREDI = jinja2.Environment(block_start_string="[%wf", block_end_string="%]", variable_start_string="[[wf",
                                variable_end_string="]]", comment_start_string="[#wf", comment_end_string="#]",
                                autoescape=False, undefined=jinja2.ChainableUndefined, keep_trailing_newline=True)
_PROSTREDI.globals.update(seznam=_seznam, vnor=lambda s, x: [x] + s, ano=lambda s, j: bool(_hodnota(s, j)),
                          text=_text, raw=_raw)


def _prekladej(xml):
    """Serializovaný XML se značkami → zdroj Jinja."""
    def znacka(m):
        kod = html.unescape(m.group(1))
        return f"[[wf {kod[1:]} ]]" if kod.startswith("=") else f"[%wf {kod} %]"
    xml = re.sub(rf'<{MARK} kod="([^"]*)"\s*/>', znacka, xml)

    def vlozena(m):
        kod = m.group(1)
        if kod.startswith("="):
            return f"[[wf text(_s, '{kod[1:]}') ]]"
        return f"[%wf {html.unescape(kod)} %]"
    xml = re.sub("\ue001([^\ue002]*)\ue002", vlozena, xml)
    return xml


def _uprav_cast(xml_bytes):
    koren = etree.fromstring(xml_bytes)
    for p in koren.iter(_q("p")):
        _spoj_znacky(p)
    _sekce(koren)
    _znacky(koren)
    for p in list(koren.iter(_q("p"))):
        if p.get("wfsmazat"):
            # prázdný odstavec se značkou sekce se vynechá; v buňce tabulky musí nějaký odstavec zůstat
            rodic = p.getparent()
            if rodic.tag == _q("tc") and len(rodic.findall("w:p", NS)) == 1:
                del p.attrib["wfsmazat"]
                for t in p.findall(".//w:t", NS):
                    t.text = ""
                continue
            rodic.remove(p)
    return _prekladej(etree.tostring(koren, encoding="unicode"))


def vypln(docx_bytes, data):
    """→ bytes vyplněného .docx"""
    vstup = zipfile.ZipFile(io.BytesIO(docx_bytes))
    vystup = io.BytesIO()
    with zipfile.ZipFile(vystup, "w", zipfile.ZIP_DEFLATED) as z:
        for info in vstup.infolist():
            obsah = vstup.read(info.filename)
            if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml", info.filename) \
                    and b"{" in obsah:
                sablona = _PROSTREDI.from_string(_uprav_cast(obsah))
                obsah = sablona.render(_s=[data]).encode("utf-8")
                if not obsah.startswith(b"<?xml"):
                    obsah = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + obsah
            z.writestr(info, obsah)
    return vystup.getvalue()


def znacky_sablony(docx_bytes):
    """Seznam značek v šabloně (kontrola po nahrání)."""
    z = zipfile.ZipFile(io.BytesIO(docx_bytes))
    nalez = set()
    for n in z.namelist():
        if n.startswith("word/") and n.endswith(".xml"):
            text = re.sub(r"<[^>]+>", "", z.read(n).decode("utf-8", "ignore"))
            nalez |= {m.group(0) for m in re.finditer(r"\{[^{}]{1,60}\}", text)}
    return sorted(nalez)


def kopie(x):
    return copy.deepcopy(x)


# --- obrázky: logo firmy a fotka zpracovatele -------------------------------------------------------------------
# Obrázek se pozná podle alternativního textu (descr / title) „logo“ nebo „foto“ – ve Wordu Upravit alternativní text –
# nebo podle obsahu (původní logo WOOD FORTE a fotka ve výchozích šablonách nabídek).
ZNAME_OBRAZKY = {"175b9b8e9cc70d67d8459b1621b65c15f6319939": "logo",
                 "88af4d2604f2b148dbd1a1a369ef1e3dd55fb544": "foto"}
_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
       "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
       "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _pripravit_obrazek(data, pripona, pomer=None):
    """Bajty v formátu souboru šablony (PNG / JPG); pomer = oříznout na střed na poměr stran (fotka)."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)
        if pomer:
            w, h = im.size
            if w / h > pomer:
                nw = int(h * pomer)
                im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
            else:
                nh = int(w / pomer)
                im = im.crop((0, (h - nh) // 4, w, (h - nh) // 4 + nh))      # u portrétu víc nahoře (obličej)
        b = io.BytesIO()
        if pripona == "png":
            im.convert("RGBA").save(b, "PNG")
        else:
            im.convert("RGB").save(b, "JPEG", quality=90)
        return b.getvalue(), im.size


def nahrad_obrazky(docx_bytes, obrazky):
    """obrazky = {"logo": bajty | None, "foto": bajty | False | None}: bajty = nahradit (logo se vejde do původního
    rámečku se zachováním poměru stran, fotka se ořízne na poměr rámečku), False = obrázek odebrat, None = nechat."""
    import hashlib

    from lxml import etree
    if not any(v is not None for v in obrazky.values()):
        return docx_bytes
    vstup = zipfile.ZipFile(io.BytesIO(docx_bytes))
    soubory = {i.filename: vstup.read(i.filename) for i in vstup.infolist()}
    nove_media = {}
    for cast in [n for n in soubory if re.fullmatch(r"word/(document|header\d*|footer\d*)\.xml", n)]:
        rels = soubory.get(cast.replace("word/", "word/_rels/") + ".rels", b"").decode("utf-8", "replace")
        cile = {m.group(1): "word/" + m.group(2) for m in re.finditer(r'Id="([^"]+)"[^>]*Target="(media/[^"]+)"', rels)}
        koren = etree.fromstring(soubory[cast])
        zmena = False
        for kresba in list(koren.iter(f"{{{_NS['w']}}}drawing")):
            blip = next(kresba.iter(f"{{{_NS['a']}}}blip"), None)
            dp = next(kresba.iter(f"{{{_NS['wp']}}}docPr"), None)
            if blip is None or dp is None:
                continue
            media = cile.get(blip.get(f"{{{_NS['r']}}}embed"))
            popis = ((dp.get("descr") or "") + " " + (dp.get("title") or "")).strip().lower()
            role = popis if popis in ("logo", "foto") else (
                ZNAME_OBRAZKY.get(hashlib.sha1(soubory[media]).hexdigest()) if media in soubory else None)
            nahrada = obrazky.get(role) if role else None
            if nahrada is None:
                continue
            if nahrada is False:                              # odebrat celý běh s obrázkem
                beh = kresba.getparent()
                if beh is not None and beh.getparent() is not None:
                    beh.getparent().remove(beh)
                    zmena = True
                continue
            ext = next(kresba.iter(f"{{{_NS['wp']}}}extent"), None)
            cx, cy = int(ext.get("cx")), int(ext.get("cy"))
            pripona = media.rsplit(".", 1)[-1].lower()
            pripona = "png" if pripona == "png" else "jpg"
            if media not in nove_media:
                data, (w, h) = _pripravit_obrazek(nahrada, pripona, pomer=cx / cy if role == "foto" else None)
                nove_media[media] = (data, w, h)
            _, w, h = nove_media[media]
            if role == "logo":                                # vejít se do rámečku, poměr stran loga
                k = min(cx / w, cy / h)
                ncx, ncy = int(w * k), int(h * k)
                for el in list(kresba.iter(f"{{{_NS['wp']}}}extent")) + list(kresba.iter(f"{{{_NS['a']}}}ext")):
                    if el.get("cx") and int(el.get("cx")) == cx:
                        el.set("cx", str(ncx))
                        el.set("cy", str(ncy))
                zmena = True
        if zmena:
            soubory[cast] = etree.tostring(koren, xml_declaration=True, encoding="UTF-8", standalone=True)
    for media, (data, _, _) in nove_media.items():
        soubory[media] = data
    vystup = io.BytesIO()
    with zipfile.ZipFile(vystup, "w", zipfile.ZIP_DEFLATED) as z:
        for info in vstup.infolist():
            z.writestr(info, soubory[info.filename])
    return vystup.getvalue()
