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
DREVO = colors.HexColor("#0f70b7")             # modrá Comfort Group (název z dřívější hnědé)
SEDA = colors.HexColor("#5d6b7b")
LINKA = colors.HexColor("#dbe2ea")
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


TEXT = colors.HexColor("#1d2733")
PODKLAD = colors.HexColor("#f3f6f9")
DREVO_SVETLE = colors.HexColor("#e6f0f8")
PRUH = 34 * mm                     # výška barevného pruhu grafické hlavičky


def _styly():
    z = dict(fontName="DejaVu", fontSize=9.2, leading=13.2, textColor=TEXT)
    return {
        "text": ParagraphStyle("text", **z),
        "maly": ParagraphStyle("maly", **{**z, "fontSize": 7.8, "leading": 10.8, "textColor": SEDA}),
        "popisek": ParagraphStyle("popisek", **{**z, "fontSize": 7.2, "leading": 9.5, "textColor": SEDA}),
        "tucny": ParagraphStyle("tucny", **{**z, "fontName": "DejaVu-Bold"}),
        "polozka": ParagraphStyle("polozka", **{**z, "fontName": "DejaVu-Bold", "fontSize": 9.2}),
        "nadpis": ParagraphStyle("nadpis", **{**z, "fontName": "DejaVu-Bold", "fontSize": 10.5, "leading": 14,
                                             "spaceBefore": 4, "spaceAfter": 3, "textColor": DREVO}),
        "firma": ParagraphStyle("firma", **{**z, "fontName": "DejaVu-Bold", "fontSize": 15, "leading": 19}),
        "titul": ParagraphStyle("titul", **{**z, "fontName": "DejaVu-Bold", "fontSize": 13, "leading": 17,
                                           "alignment": TA_RIGHT, "textColor": DREVO}),
        "vpravo": ParagraphStyle("vpravo", **{**z, "alignment": TA_RIGHT}),
        "vpravo_maly": ParagraphStyle("vpravo_maly", **{**z, "alignment": TA_RIGHT, "fontSize": 7.8, "leading": 10.8,
                                                       "textColor": SEDA}),
        "vpravo_tucny": ParagraphStyle("vpravo_tucny", **{**z, "alignment": TA_RIGHT, "fontName": "DejaVu-Bold"}),
        "bily_popisek": ParagraphStyle("bily_popisek", **{**z, "fontSize": 7.2, "leading": 9.5,
                                                         "textColor": colors.HexColor("#d6e7f5")}),
        "bily_maly": ParagraphStyle("bily_maly", **{**z, "fontSize": 7.8, "leading": 10.8, "textColor": colors.white}),
        "cena_bila": ParagraphStyle("cena_bila", **{**z, "fontName": "DejaVu-Bold", "fontSize": 15, "leading": 19,
                                                   "alignment": TA_RIGHT, "textColor": colors.white}),
        "blok": ParagraphStyle("blok", **{**z, "fontName": "DejaVu-Bold", "fontSize": 7.6, "leading": 10,
                                         "textColor": DREVO}),
        "cena_velka": ParagraphStyle("cena_velka", **{**z, "fontName": "DejaVu-Bold", "fontSize": 15, "leading": 19,
                                                     "alignment": TA_RIGHT, "textColor": DREVO}),
    }


def _p(text, styl):
    """Text do odstavce: escapování a zachování řádků."""
    return Paragraph(escape(text or "").replace("\n", "<br/>"), styl)


def kc(x):
    return f"{cislo(round(float(x)), 0)} Kč"


def cislo_nabidky(p, k):
    return f"{p['kod_op'] or p['cislo']}-V{k['verze']}"


def _datum(d):
    return f"{d.day}. {d.month}. {d.year}"


def _platne_canvas(zapati, navrh, barva=None, pruh=True, navrh_text="NÁVRH – NESCHVÁLENO"):
    """Canvas s patičkou „strana X z Y“ (počet stran zná až po vykreslení všech)."""
    from reportlab.pdfgen import canvas as rl_canvas

    class Platno(rl_canvas.Canvas):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._stranky = []

        def showPage(self):
            self._stranky.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            pocet = len(self._stranky)
            for stav in self._stranky:
                self.__dict__.update(stav)
                self.saveState()
                self.setStrokeColor(barva or LINKA)
                self.setLineWidth(0.8 if barva else 0.5)
                if barva and pruh and self._pageNumber > 1:            # grafická: tenký pruh nahoře na dalších stranách
                    self.setFillColor(barva)
                    self.rect(0, A4[1] - 6 * mm, A4[0], 6 * mm, stroke=0, fill=1)
                self.line(20 * mm, 13 * mm, A4[0] - 20 * mm, 13 * mm)
                self.setFont("DejaVu", 7)
                self.setFillColor(SEDA)
                self.drawString(20 * mm, 9 * mm, zapati)
                self.drawRightString(A4[0] - 20 * mm, 9 * mm, f"strana {self._pageNumber} z {pocet}")
                if navrh:
                    self.setFont("DejaVu-Bold", 38)
                    self.setFillColor(colors.Color(0.8, 0.2, 0.2, alpha=0.12))
                    self.translate(A4[0] / 2, A4[1] / 2)
                    self.rotate(35)
                    self.drawCentredString(0, 0, navrh_text)
                self.restoreState()
                super().showPage()
            super().save()
    return Platno


def _skupiny(polozky, produkt):
    """Položky nabídky do bloků podle produktu (krov: SKUPINY_NABIDKY); bez definice jeden blok."""
    skupiny = []
    if produkt == "krov":
        from .engine.krov import SKUPINY_NABIDKY
        skupiny = SKUPINY_NABIDKY
    vysledek, pouzite = [], set()
    for nazev, cisla in skupiny:
        radky = [r for r in polozky if r["cislo"] in cisla]
        pouzite.update(cisla)
        if radky:
            vysledek.append((nazev, radky))
    zbytek = [r for r in polozky if r["cislo"] not in pouzite]
    if zbytek:
        vysledek.append(("Ostatní" if vysledek else "", zbytek))
    return vysledek


def _foto_pruh(foto, sirka, vyska):
    """Fotka oříznutá na střed do poměru pruhu (Image flowable)."""
    from PIL import Image as PILImage
    from reportlab.platypus import Image
    img = PILImage.open(io.BytesIO(foto)).convert("RGB")
    pomer = sirka / vyska
    w, h = img.size
    if w / h > pomer:
        nova = int(h * pomer)
        img = img.crop(((w - nova) // 2, 0, (w - nova) // 2 + nova, h))
    else:
        nova = int(w / pomer)
        img = img.crop((0, (h - nova) // 2, w, (h - nova) // 2 + nova))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    buf.seek(0)
    return Image(buf, width=sirka, height=vyska)


def vytvor(p, z, kontakt, k, firma, texty_vychozi, obchodnik_jmeno, obchodnik_email, produkt_nazev, obchodnik_tel="",
           graficka=False, logo=None, foto=None):
    """Vrátí bajty PDF. Čistá šablona (obchodní dopis), nebo grafická (barevná hlavička s logem, fotka, akcenty)."""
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
    sirka = A4[0] - 40 * mm

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                            bottomMargin=20 * mm, title=f"Cenová nabídka {cislo_n}", author=firma.get("nazev", ""))
    obsah = []

    # hlavička: dodavatel vlevo, údaje nabídky vpravo
    firma_radky = [firma.get("adresa", "")]
    if firma.get("ico"):
        firma_radky.append(f"IČO {firma['ico']}" + (f" · DIČ {firma['dic']}" if firma.get("dic") else ""))
    firma_radky.append(" · ".join(x for x in (firma.get("telefon"), firma.get("email"), firma.get("web")) if x))
    levy = [_p(firma.get("nazev", ""), s["firma"])] + [_p(r, s["maly"]) for r in firma_radky if r]
    pravy = [_p("Cenová nabídka", s["titul"]), _p(f"č. {cislo_n}", s["vpravo_tucny"]),
             _p(f"Datum: {_datum(datum)}", s["vpravo_maly"]), _p(f"Platnost do: {_datum(platnost)}", s["vpravo_maly"])]
    if graficka:
        obsah.append(Spacer(1, PRUH - 18 * mm + 3 * mm))         # pod barevným pruhem (kreslí se na plátno)
        kontakty = " · ".join(r for r in firma_radky if r)
        if kontakty:
            obsah += [_p(kontakty, s["maly"]), Spacer(1, 4 * mm)]
        if foto:
            obsah += [_foto_pruh(foto, sirka, 52 * mm), Spacer(1, 6 * mm)]
        else:
            obsah.append(Spacer(1, 3 * mm))
    else:
        t = Table([[levy, pravy]], colWidths=[sirka * 0.6, sirka * 0.4])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.4, DREVO),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 10), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        obsah += [t, Spacer(1, 7 * mm)]

    # odběratel a předmět nabídky ve dvou rámečcích
    odb = [_p("ODBĚRATEL", s["popisek"]), Spacer(1, 1.2 * mm), _p(z["nazev"], s["tucny"])]
    if z.get("ico"):
        odb.append(_p(f"IČO {z['ico']}" + (f", DIČ {z['dic']}" if z.get("dic") else ""), s["text"]))
    if z.get("adresa"):
        odb.append(_p(z["adresa"], s["text"]))
    if kontakt:
        odb.append(_p(f"Kontaktní osoba: {kontakt['jmeno']}", s["text"]))
    spojeni = " · ".join(x for x in ((kontakt or {}).get("email") or z.get("email"),
                                     (kontakt or {}).get("telefon") or z.get("telefon")) if x)
    if spojeni:
        odb.append(_p(spojeni, s["maly"]))
    predmet = [_p("PŘEDMĚT NABÍDKY", s["popisek"]), Spacer(1, 1.2 * mm), _p(produkt_nazev, s["tucny"])]
    if p.get("misto"):
        predmet.append(_p(f"Místo realizace: {p['misto']}", s["text"]))
    if p.get("termin"):
        predmet.append(_p(f"Požadovaný termín: {p['termin']}", s["text"]))
    t = Table([[odb, "", predmet]], colWidths=[sirka * 0.485, sirka * 0.03, sirka * 0.485])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (0, 0), PODKLAD),
                           ("BACKGROUND", (2, 0), (2, 0), PODKLAD), ("LINEABOVE", (0, 0), (0, 0), 1.2, DREVO),
                           ("LINEABOVE", (2, 0), (2, 0), 1.2, DREVO), ("TOPPADDING", (0, 0), (-1, -1), 7),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    obsah += [t, Spacer(1, 7 * mm)]

    # dopis
    obsah.append(_p(texty.get("osloveni", ""), s["text"]))
    obsah.append(Spacer(1, 2.5 * mm))
    obsah.append(_p(texty.get("uvod", ""), s["text"]))
    obsah.append(Spacer(1, 6 * mm))

    # celková cena hned na začátku
    polozky = [r for r in v["nabidka"] if r["zahrnout"]]
    celkem = sum(r["cena"] for r in polozky)
    sazba = float(v["vystup"].get("dph_sazba") or 21)
    dph = round(celkem * sazba / 100, 2)
    t = Table([[[_p("CELKOVÁ CENA DODÁVKY", s["bily_popisek" if graficka else "popisek"]),
                 _p(f"{kc(celkem + dph)} včetně DPH {cislo(sazba)} %", s["bily_maly" if graficka else "maly"])],
                _p(f"{kc(celkem)} bez DPH", s["cena_bila" if graficka else "cena_velka"])]],
              colWidths=[sirka * 0.45, sirka * 0.55])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOX", (0, 0), (-1, -1), 0.8, DREVO),
                           ("BACKGROUND", (0, 0), (-1, -1), DREVO if graficka else colors.white),
                           ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9)]))
    obsah += [t, Spacer(1, 8 * mm)]

    # rozpis po blocích
    obsah.append(_p("Rozpis nabídky", s["nadpis"]))
    radky, styl = [], [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                       ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4),
                       ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
    poradi = 0
    for nazev_bloku, radky_bloku in _skupiny(polozky, p.get("produkt")):
        if nazev_bloku:
            i = len(radky)
            radky.append([_p(nazev_bloku.upper(), s["blok"]), "",
                          _p(kc(sum(r["cena"] for r in radky_bloku)), s["vpravo_maly"])])
            styl += [("BACKGROUND", (0, i), (-1, i), DREVO_SVETLE), ("SPAN", (0, i), (1, i)),
                     ("NOSPLIT", (0, i), (-1, i + 1)),                   # nadpis bloku nezůstane sám na konci strany
                     ("TOPPADDING", (0, i), (-1, i), 3), ("BOTTOMPADDING", (0, i), (-1, i), 3)]
        for r in radky_bloku:
            poradi += 1
            i = len(radky)
            radky.append([_p(str(poradi), s["maly"]), [_p(r["nazev"], s["polozka"]), Spacer(1, 0.6 * mm),
                                                       _p(r["popis"], s["maly"])],
                          _p(kc(r["cena"]), s["vpravo"])])
            styl.append(("LINEBELOW", (0, i), (-1, i), 0.4, LINKA))
    t = Table(radky, colWidths=[8 * mm, sirka - 8 * mm - 32 * mm, 32 * mm], repeatRows=0)
    t.setStyle(TableStyle(styl))
    obsah += [t, Spacer(1, 4 * mm)]

    # rekapitulace
    rek = Table([[_p("Celkem bez DPH", s["text"]), _p(kc(celkem), s["vpravo"])],
                 [_p(f"DPH {cislo(sazba)} %", s["text"]), _p(kc(dph), s["vpravo"])],
                 [_p("Celkem včetně DPH", s["tucny"]), _p(kc(celkem + dph), s["vpravo_tucny"])]],
                colWidths=[45 * mm, 35 * mm], hAlign="RIGHT")
    rek.setStyle(TableStyle([("LINEABOVE", (0, 2), (-1, 2), 0.8, DREVO),
                             ("BACKGROUND", (0, 2), (-1, 2), DREVO_SVETLE), ("TOPPADDING", (0, 0), (-1, -1), 3),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
    obsah += [KeepTogether([rek, Spacer(1, 1.5 * mm),
                            _p(f"Sazba DPH {cislo(sazba)} % je stanovena podle typu stavby a rozsahu prací; konečnou "
                               "sazbu potvrdíme ve smlouvě.", ParagraphStyle("dph", parent=s["popisek"],
                                                                             alignment=TA_RIGHT))]),
              Spacer(1, 8 * mm)]

    # podmínky
    if texty.get("zaver"):
        blok = [_p("Podmínky a stavební připravenost", s["nadpis"])]
        for odst in [x.strip() for x in texty["zaver"].split("\n") if x.strip()]:
            hlava, _, zbytek = odst.partition(":")
            nazev, zavorka, pozn = hlava.partition(" (")
            if zbytek and nazev.isupper() and len(nazev) < 60:
                blok.append(Paragraph(f"<b>{escape(nazev.capitalize())}</b>{escape(zavorka + pozn)}:{escape(zbytek)}",
                                      s["maly"]))
            else:
                blok.append(_p(odst, s["maly"]))
            blok.append(Spacer(1, 1.8 * mm))
        obsah += blok + [Spacer(1, 5 * mm)]

    # podpis
    podpis = [_p(texty_vychozi.get("podekovani") or "S pozdravem", s["text"]), Spacer(1, 4 * mm)]
    if obchodnik_jmeno:
        podpis.append(_p(obchodnik_jmeno, s["tucny"]))
    podpis.append(_p(" · ".join(x for x in (obchodnik_tel, obchodnik_email) if x), s["maly"]))
    podpis.append(_p(firma.get("nazev", ""), s["maly"]))
    obsah.append(KeepTogether(podpis))

    zapati = f"{firma.get('nazev', '')} · Cenová nabídka č. {cislo_n} · platnost do {_datum(platnost)}"

    def hlavicka(canvas, _doc):
        """Grafická varianta: barevný pruh s logem a údaji nabídky na první straně."""
        if not graficka:
            return
        from reportlab.lib.utils import ImageReader
        canvas.saveState()
        canvas.setFillColor(DREVO)
        canvas.rect(0, A4[1] - PRUH, A4[0], PRUH, stroke=0, fill=1)
        stred = A4[1] - PRUH / 2
        if logo:
            obr = ImageReader(io.BytesIO(logo))
            w, h = obr.getSize()
            meritko = min(60 * mm / w, 20 * mm / h)
            canvas.drawImage(obr, 20 * mm, stred - h * meritko / 2, w * meritko, h * meritko, mask="auto")
        else:
            canvas.setFillColor(colors.white)
            canvas.setFont("DejaVu-Bold", 18)
            canvas.drawString(20 * mm, stred - 6, firma.get("nazev", ""))
        canvas.setFillColor(colors.white)
        canvas.setFont("DejaVu-Bold", 14)
        canvas.drawRightString(A4[0] - 20 * mm, stred + 6, "CENOVÁ NABÍDKA")
        canvas.setFont("DejaVu", 8.5)
        canvas.drawRightString(A4[0] - 20 * mm, stred - 6, f"č. {cislo_n}")
        canvas.setFillColor(colors.HexColor("#d6e7f5"))
        canvas.setFont("DejaVu", 7.5)
        canvas.drawRightString(A4[0] - 20 * mm, stred - 16, f"{_datum(datum)} · platnost do {_datum(platnost)}")
        canvas.restoreState()

    doc.build(obsah, onFirstPage=hlavicka, canvasmaker=_platne_canvas(zapati, not schvaleno, DREVO, pruh=graficka))
    return buf.getvalue()
