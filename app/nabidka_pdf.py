"""PDF cenové nabídky pro klienta (reportlab, písmo DejaVu Sans kvůli češtině)."""
import datetime as dt
import io
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .formaty import cislo

PISMA = Path(__file__).resolve().parent / "fonts"
DREVO = colors.HexColor("#7a4a1e")
SEDA = colors.HexColor("#6d675f")
LINKA = colors.HexColor("#ddd7cd")
_registrovano = False


def _pisma():
    global _registrovano
    if not _registrovano:
        pdfmetrics.registerFont(TTFont("DejaVu", PISMA / "DejaVuSans.ttf"))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", PISMA / "DejaVuSans-Bold.ttf"))
        pdfmetrics.registerFont(TTFont("DejaVu-Italic", PISMA / "DejaVuSans-Oblique.ttf"))
        pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold", italic="DejaVu-Italic",
                                      boldItalic="DejaVu-Bold")
        _registrovano = True


def _styly():
    z = dict(fontName="DejaVu", fontSize=9.5, leading=13.5, textColor=colors.HexColor("#1f1d1a"))
    return {
        "text": ParagraphStyle("text", **z),
        "maly": ParagraphStyle("maly", **{**z, "fontSize": 8, "leading": 11, "textColor": SEDA}),
        "tucny": ParagraphStyle("tucny", **{**z, "fontName": "DejaVu-Bold"}),
        "nadpis": ParagraphStyle("nadpis", **{**z, "fontName": "DejaVu-Bold", "fontSize": 17, "leading": 21,
                                             "textColor": DREVO}),
        "firma": ParagraphStyle("firma", **{**z, "fontName": "DejaVu-Bold", "fontSize": 15, "leading": 18}),
        "vpravo": ParagraphStyle("vpravo", **{**z, "alignment": TA_RIGHT}),
        "vpravo_tucny": ParagraphStyle("vpravo_tucny", **{**z, "alignment": TA_RIGHT, "fontName": "DejaVu-Bold"}),
    }


def _p(text, styl):
    """Text do odstavce: escapování a zachování řádků."""
    return Paragraph(escape(text or "").replace("\n", "<br/>"), styl)


def kc(x):
    return f"{cislo(round(float(x)), 0)} Kč"


def cislo_nabidky(p, k):
    return f"{p['kod_op'] or p['cislo']}-V{k['verze']}"


def vytvor(p, z, kontakt, k, firma, texty_vychozi, obchodnik_jmeno, obchodnik_email, produkt_nazev):
    """Vrátí bajty PDF."""
    _pisma()
    s = _styly()
    v = k["vysledek"]
    texty = {**texty_vychozi, **(k.get("nabidka_texty") or {})}
    schvaleno = k["stav"] in ("schvaleno", "odeslano", "prijato")
    datum = (k["schvaleno"] or dt.datetime.now()).date() if schvaleno else dt.date.today()
    try:
        platnost_dni = int(texty_vychozi.get("platnost_dni") or 30)
    except ValueError:
        platnost_dni = 30
    platnost = datum + dt.timedelta(days=platnost_dni)
    cislo_n = cislo_nabidky(p, k)

    buf = io.BytesIO()

    def stranka(canvas, doc):
        canvas.saveState()
        canvas.setFont("DejaVu", 7.5)
        canvas.setFillColor(SEDA)
        canvas.drawString(18 * mm, 10 * mm, f"{firma.get('nazev', '')} · cenová nabídka {cislo_n}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"strana {doc.page}")
        if not schvaleno:
            canvas.setFont("DejaVu-Bold", 38)
            canvas.setFillColor(colors.Color(0.8, 0.2, 0.2, alpha=0.12))
            canvas.translate(A4[0] / 2, A4[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "NÁVRH – NESCHVÁLENO")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title=f"Cenová nabídka {cislo_n}", author=firma.get("nazev", ""))
    obsah = []

    # hlavička: firma vlevo, údaje nabídky vpravo
    firma_radky = [firma.get("adresa", "")]
    if firma.get("ico"):
        firma_radky.append(f"IČO {firma['ico']}" + (f" · DIČ {firma['dic']}" if firma.get("dic") else ""))
    firma_radky.append(" · ".join(x for x in (firma.get("telefon"), firma.get("email"), firma.get("web")) if x))
    levy = [_p(firma.get("nazev", ""), s["firma"])] + [_p(r, s["maly"]) for r in firma_radky if r]
    pravy = [_p("CENOVÁ NABÍDKA", s["vpravo_tucny"]), _p(f"č. {cislo_n}", s["vpravo"]),
             _p(f"ze dne {datum.day}. {datum.month}. {datum.year}", s["vpravo"]),
             _p(f"platnost do {platnost.day}. {platnost.month}. {platnost.year}", s["vpravo"])]
    t = Table([[levy, pravy]], colWidths=[110 * mm, 64 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.2, DREVO),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    obsah += [t, Spacer(1, 6 * mm)]

    # odběratel a místo
    odb = [_p("Odběratel", s["maly"]), _p(z["nazev"], s["tucny"])]
    if z.get("ico"):
        odb.append(_p(f"IČO {z['ico']}" + (f", DIČ {z['dic']}" if z.get("dic") else ""), s["text"]))
    if z.get("adresa"):
        odb.append(_p(z["adresa"], s["text"]))
    if kontakt:
        odb.append(_p(f"Kontaktní osoba: {kontakt['jmeno']}", s["text"]))
    spojeni = " · ".join(x for x in ((kontakt or {}).get("email") or z.get("email"), (kontakt or {}).get("telefon") or z.get("telefon")) if x)
    if spojeni:
        odb.append(_p(spojeni, s["text"]))
    misto = [_p("Předmět nabídky", s["maly"]), _p(produkt_nazev, s["tucny"])]
    if p.get("misto"):
        misto += [_p("Místo realizace", s["maly"]), _p(p["misto"], s["text"])]
    if p.get("termin"):
        misto += [_p("Požadovaný termín", s["maly"]), _p(p["termin"], s["text"])]
    t = Table([[odb, misto]], colWidths=[87 * mm, 87 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    obsah += [t, Spacer(1, 6 * mm)]

    # dopis
    obsah.append(_p(texty.get("osloveni", ""), s["text"]))
    obsah.append(Spacer(1, 2 * mm))
    obsah.append(_p(texty.get("uvod", ""), s["text"]))
    obsah.append(Spacer(1, 5 * mm))

    # položky
    radky = [[_p("Č.", s["maly"]), _p("Položka", s["maly"]), _p("Cena bez DPH", ParagraphStyle("h", parent=s["maly"], alignment=TA_RIGHT))]]
    poradi = 0
    for r in v["nabidka"]:
        if not r["zahrnout"]:
            continue
        poradi += 1
        radky.append([_p(str(poradi), s["text"]), [_p(r["nazev"], s["tucny"]), _p(r["popis"], s["maly"])],
                      _p(kc(r["cena"]), s["vpravo"])])
    celkem = sum(r["cena"] for r in v["nabidka"] if r["zahrnout"])
    sazba = float(v["vystup"].get("dph_sazba") or 21)
    dph = round(celkem * sazba / 100, 2)
    radky.append(["", _p("Celkem bez DPH", s["tucny"]), _p(kc(celkem), s["vpravo_tucny"])])
    radky.append(["", _p(f"DPH {cislo(sazba)} %", s["text"]), _p(kc(dph), s["vpravo"])])
    radky.append(["", _p("Celkem s DPH", s["tucny"]), _p(kc(celkem + dph), s["vpravo_tucny"])])
    n = len(radky)
    t = Table(radky, colWidths=[10 * mm, 129 * mm, 35 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.8, DREVO),
        ("LINEBELOW", (0, 1), (-1, n - 4), 0.4, LINKA), ("LINEABOVE", (0, n - 3), (-1, n - 3), 1, colors.black),
        ("BACKGROUND", (0, n - 1), (-1, n - 1), colors.HexColor("#f3e9df")),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    obsah += [t, Spacer(1, 2 * mm),
              _p(f"Sazba DPH {cislo(sazba)} % je orientační podle typu stavby a rozsahu prací; konečnou sazbu "
                 "potvrdíme ve smlouvě.", s["maly"]),
              Spacer(1, 5 * mm)]
    if texty.get("zaver"):
        obsah += [_p(texty["zaver"], s["maly"]), Spacer(1, 6 * mm)]
    podpis = [_p(texty_vychozi.get("podekovani") or "S pozdravem", s["text"]), Spacer(1, 3 * mm)]
    if obchodnik_jmeno:
        podpis.append(_p(obchodnik_jmeno, s["tucny"]))
    podpis.append(_p(" · ".join(x for x in (obchodnik_email, firma.get("nazev")) if x), s["maly"]))
    obsah.append(KeepTogether(podpis))
    doc.build(obsah, onFirstPage=stranka, onLaterPages=stranka)
    return buf.getvalue()
