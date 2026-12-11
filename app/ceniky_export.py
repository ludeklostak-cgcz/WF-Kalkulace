"""Výstupy prodejního ceníku: PDF (barvy Comfort Group, logo, kategorie, volitelně obrázky a dlouhé popisy)
a Excel (jedna hladina pro odběratele, nebo všechny hladiny pro interní použití)."""
import datetime as dt
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .formaty import cislo, penize
from .nabidka_pdf import DREVO, DREVO_SVETLE, LINKA, PODKLAD, SEDA, _pisma, _styly


def _cena(x, mena):
    if x is None:
        return "na dotaz"
    return f"{penize(x)} {'Kč' if mena == 'CZK' else '€'}"


def _platnost(c):
    od = c["platnost_od"].strftime("%-d. %-m. %Y")
    return f"platí od {od}" + (f" do {c['platnost_do'].strftime('%-d. %-m. %Y')}" if c["platnost_do"] else "")


def nazev_souboru(c, h, pripona):
    import re
    zaklad = re.sub(r"[^A-Za-z0-9 _.-]", "", (c["nazev"] + " " + h["nazev"]).encode("ascii", "ignore").decode())
    return f"Cenik {zaklad.strip() or c['id']}.{pripona}".replace("  ", " ")


def pdf(t, hid, firma, logo=None, obrazky=None, s_popisem=False, odberatel=""):
    """t = ceniky.vypocet(); obrazky = {karta_id: bajty} (jen když se mají tisknout)."""
    _pisma()
    s = _styly()
    c = t["cenik"]
    h = next(x for x in t["hladiny"] if x["id"] == hid)
    mena = c["mena"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f"Ceník {c['nazev']}", author=firma.get("nazev") or "WOOD FORTE")
    sirka = A4[0] - 30 * mm
    obsah = []
    hlava_vlevo = [Paragraph(escape(firma.get("nazev") or "WOOD FORTE"), s["firma"])]
    radky_firmy = " · ".join(x for x in (firma.get("adresa"), firma.get("telefon"), firma.get("email"), firma.get("web")) if x)
    if radky_firmy:
        hlava_vlevo.append(Paragraph(escape(radky_firmy), s["maly"]))
    if logo:
        try:
            img = Image(io.BytesIO(logo))
            pomer = img.imageHeight / float(img.imageWidth or 1)
            img.drawWidth, img.drawHeight = 38 * mm, 38 * mm * pomer
            if img.drawHeight > 16 * mm:
                img.drawHeight, img.drawWidth = 16 * mm, 16 * mm / pomer
            hlava_vlevo = [img, Spacer(1, 2 * mm)] + hlava_vlevo
        except Exception:  # noqa: BLE001  – poškozené logo nesmí zastavit ceník
            pass
    hlava_vpravo = [Paragraph("CENÍK", s["titul"]), Paragraph(escape(c["nazev"]), s["vpravo_tucny"]),
                    Paragraph(escape(f"{h['nazev']} · {_platnost(c)}"), s["vpravo_maly"]),
                    Paragraph(escape(f"Ceny v {'Kč' if mena == 'CZK' else 'EUR'} bez DPH a s DPH ({'ČR' if c['zeme_dph'] == 'CZ' else 'SR'})"),
                              s["vpravo_maly"])]
    if odberatel:
        hlava_vpravo.append(Paragraph(escape(f"Pro: {odberatel}"), s["vpravo_maly"]))
    hlava = Table([[hlava_vlevo, hlava_vpravo]], colWidths=[sirka * 0.55, sirka * 0.45])
    hlava.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.2, DREVO),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    obsah += [hlava, Spacer(1, 5 * mm)]
    if c["popis"]:
        obsah += [Paragraph(escape(c["popis"]).replace("\n", "<br/>"), s["text"]), Spacer(1, 4 * mm)]

    s_obr = bool(obrazky)
    sl = ([18 * mm] if s_obr else []) + [24 * mm, None, 14 * mm, 24 * mm, 12 * mm, 26 * mm]
    zbytek = sirka - sum(x for x in sl if x)
    sl = [x if x else zbytek for x in sl]
    zahlavi = (["", ] if s_obr else []) + ["Kód", "Položka", "MJ", "Bez DPH", "DPH", "S DPH"]
    kategorie = None
    tab = [[Paragraph(x, s["blok"]) for x in zahlavi]]
    styly = [("LINEBELOW", (0, 0), (-1, 0), 0.8, DREVO), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("ALIGN", (-4, 0), (-1, -1), "RIGHT"), ("FONTNAME", (0, 0), (-1, -1), "DejaVu"),
             ("FONTSIZE", (0, 0), (-1, -1), 8.6), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for r in t["radky"]:
        k = r["k"]
        if k["kategorie"] != kategorie:
            kategorie = k["kategorie"]
            tab.append([Paragraph(escape(kategorie or "Ostatní"), s["nadpis"])] + [""] * (len(zahlavi) - 1))
            styly += [("SPAN", (0, len(tab) - 1), (-1, len(tab) - 1)), ("BACKGROUND", (0, len(tab) - 1), (-1, len(tab) - 1), DREVO_SVETLE)]
        cena = r["ceny"][hid]
        text = f"<b>{escape(k['nazev'])}</b>"
        if k["popis_kratky"]:
            text += f"<br/><font size='7.6' color='#5d6b7b'>{escape(k['popis_kratky'])}</font>"
        if s_popisem and k["popis_dlouhy"]:
            text += f"<br/><font size='7.4'>{escape(k['popis_dlouhy']).replace(chr(10), '<br/>')}</font>"
        radek = []
        if s_obr:
            data = (obrazky or {}).get(k["id"])
            if data:
                try:
                    im = Image(io.BytesIO(data))
                    pomer = im.imageHeight / float(im.imageWidth or 1)
                    im.drawWidth, im.drawHeight = 16 * mm, min(16 * mm * pomer, 16 * mm)
                    if 16 * mm * pomer > 16 * mm:
                        im.drawWidth = 16 * mm / pomer
                    radek.append(im)
                except Exception:  # noqa: BLE001
                    radek.append("")
            else:
                radek.append("")
        radek += [Paragraph(escape(k["kod"]), s["maly"]), Paragraph(text, s["text"]), escape(k["prodejni_mj"]),
                  Paragraph(_cena(cena["bez"], mena), s["vpravo"]), f"{cislo(r['dph'], 0)} %",
                  Paragraph(f"<b>{_cena(cena['s'], mena)}</b>", s["vpravo"])]
        tab.append(radek)
        styly.append(("LINEBELOW", (0, len(tab) - 1), (-1, len(tab) - 1), 0.4, LINKA))
    if len(tab) == 1:
        tab.append([""] * (len(zahlavi) - 1) + ["Ceník je zatím prázdný."])
    tabulka = Table(tab, colWidths=sl, repeatRows=1)
    tabulka.setStyle(TableStyle(styly))
    obsah.append(tabulka)
    if c["poznamka_pdf"]:
        obsah += [Spacer(1, 6 * mm), KeepTogether([Paragraph("Podmínky", s["nadpis"]),
                                                   Paragraph(escape(c["poznamka_pdf"]).replace("\n", "<br/>"), s["text"])])]

    def paticka(canvas, d):
        canvas.saveState()
        canvas.setFont("DejaVu", 7.4)
        canvas.setFillColor(SEDA)
        canvas.drawString(15 * mm, 9 * mm, f"{c['nazev']} · {h['nazev']} · vytištěno {dt.date.today().strftime('%-d. %-m. %Y')}")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"strana {d.page}")
        canvas.setFillColor(PODKLAD)
        canvas.restoreState()

    doc.build(obsah, onFirstPage=paticka, onLaterPages=paticka)
    return buf.getvalue()


def xlsx(t, hid=None, s_nakupem=False):
    """Excel: jedna hladina (pro odběratele) nebo hid=None = všechny hladiny (interně, volitelně s nákupní cenou)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    c = t["cenik"]
    hl = [h for h in t["hladiny"] if hid is None or h["id"] == hid]
    wb = Workbook()
    ws = wb.active
    ws.title = "Ceník"
    modra = PatternFill("solid", fgColor="0F70B7")
    svetla = PatternFill("solid", fgColor="E6F0F8")
    ws["A1"] = f"Ceník {c['nazev']}" + (f" – {hl[0]['nazev']}" if hid else "")
    ws["A1"].font = Font(bold=True, size=14, color="0F70B7")
    ws["A2"] = f"{_platnost(c)} · ceny v {c['mena']} · DPH {'ČR' if c['zeme_dph'] == 'CZ' else 'SR'}"
    ws["A2"].font = Font(color="5D6B7B")
    hlavicka = ["Kategorie", "Kód", "Název", "Krátký popis", "MJ", "DPH %"]
    if s_nakupem:
        hlavicka.append(f"Nákup ({c['mena']})")
    if hid:
        hlavicka += [f"Cena bez DPH ({c['mena']})", f"Cena s DPH ({c['mena']})"]
    else:
        for h in hl:
            hlavicka += [f"{h['nazev']} bez DPH", f"{h['nazev']} s DPH"]
    ws.append([])
    ws.append(hlavicka)
    for i in range(1, len(hlavicka) + 1):
        b = ws.cell(row=4, column=i)
        b.font, b.fill, b.alignment = Font(bold=True, color="FFFFFF"), modra, Alignment(wrap_text=True, vertical="center")
    for r in t["radky"]:
        k = r["k"]
        radek = [k["kategorie"] or "", k["kod"], k["nazev"], k["popis_kratky"], k["prodejni_mj"], float(r["dph"])]
        if s_nakupem:
            radek.append(float(r["nakup"]) if r["nakup"] is not None else None)
        for h in hl:
            cena = r["ceny"][h["id"]]
            radek += [float(cena["bez"]) if cena["bez"] is not None else None,
                      float(cena["s"]) if cena["s"] is not None else None]
        ws.append(radek)
        if ws.max_row % 2 == 0:
            for i in range(1, len(radek) + 1):
                ws.cell(row=ws.max_row, column=i).fill = svetla
    for i, w in enumerate([18, 16, 40, 40, 8, 7] + [14] * (len(hlavicka) - 6), start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for col in range(7, len(hlavicka) + 1):
        for row in range(5, ws.max_row + 1):
            ws.cell(row=row, column=col).number_format = "#,##0.00"
    ws.freeze_panes = "C5"
    ws.auto_filter.ref = f"A4:{get_column_letter(len(hlavicka))}{max(ws.max_row, 4)}"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
