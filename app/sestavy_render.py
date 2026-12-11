"""Vykreslení dokumentu sestavy (app/sestavy.py) do PDF (reportlab, písmo DejaVu, barva a logo z nastavení sestavy)
a do Excelu (jeden list na tabulku, údaje na prvním listu)."""
import datetime as dt
import io
from decimal import Decimal
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

PRAHA = ZoneInfo("Europe/Prague")


def _text(v):
    from .formaty import cislo
    if v is None:
        return ""
    if isinstance(v, bool):
        return "ano" if v else "ne"
    if isinstance(v, (int, float, Decimal)):
        return cislo(v, 2)
    return str(v)


def pdf(dok, nast, firma, logo=None, kdo=""):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from .nabidka_pdf import _pisma
    _pisma()
    barva = colors.HexColor(nast.get("barva") or "#0f70b7")
    svetla = colors.Color(barva.red, barva.green, barva.blue, alpha=0.10)
    linka = colors.HexColor("#dbe2ea")
    seda = colors.HexColor("#5d6b7b")
    sirka_tab = any(b["typ"] == "tabulka" and len(b["hlavicky"]) > 6 for b in dok["bloky"])
    na_sirku = nast.get("orientace") == "na_sirku" or (nast.get("orientace") == "auto" and (dok.get("na_sirku") or sirka_tab))
    strana = landscape(A4) if na_sirku else A4
    z = dict(fontName="DejaVu", fontSize=8.8, leading=12, textColor=colors.HexColor("#1d2733"))
    S = {"text": ParagraphStyle("t", **z), "maly": ParagraphStyle("m", **{**z, "fontSize": 7.6, "leading": 10, "textColor": seda}),
         "titul": ParagraphStyle("ti", **{**z, "fontName": "DejaVu-Bold", "fontSize": 15, "leading": 19, "textColor": barva,
                                          "alignment": TA_RIGHT}),
         "pod": ParagraphStyle("po", **{**z, "fontSize": 9.5, "alignment": TA_RIGHT, "textColor": seda}),
         "firma": ParagraphStyle("f", **{**z, "fontName": "DejaVu-Bold", "fontSize": 11, "leading": 14}),
         "nadpis": ParagraphStyle("n", **{**z, "fontName": "DejaVu-Bold", "fontSize": 10.5, "leading": 14, "textColor": barva,
                                          "spaceBefore": 4, "spaceAfter": 3}),
         "hl": ParagraphStyle("h", **{**z, "fontName": "DejaVu-Bold", "fontSize": 7.8, "leading": 10, "textColor": colors.white}),
         "bunka": ParagraphStyle("b", **{**z, "fontSize": 8, "leading": 10.5}),
         "bunka_c": ParagraphStyle("bc", **{**z, "fontSize": 8, "leading": 10.5, "alignment": TA_RIGHT}),
         "popis": ParagraphStyle("p", **{**z, "textColor": seda})}
    buf = io.BytesIO()
    sirka = strana[0] - 28 * mm
    zapati = nast.get("zapati") or ""
    vytvoreno = f"Vytvořeno {dt.datetime.now(PRAHA):%-d. %-m. %Y %H:%M}" + (f" · {kdo}" if kdo else "")

    def okraje(c, doc):
        c.saveState()
        c.setFont("DejaVu", 7)
        c.setFillColor(seda)
        c.drawString(14 * mm, 9 * mm, (zapati + "  ·  " if zapati else "") + vytvoreno)
        c.drawRightString(strana[0] - 14 * mm, 9 * mm, f"strana {doc.page}")
        c.setStrokeColor(linka)
        c.line(14 * mm, 12 * mm, strana[0] - 14 * mm, 12 * mm)
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=strana, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=17 * mm, title=dok["titul"], author=firma.get("nazev") or "WOOD FORTE")
    vlevo = [Paragraph(escape(firma.get("nazev") or "WOOD FORTE"), S["firma"])]
    kontakty = " · ".join(x for x in (firma.get("adresa"), firma.get("ico") and f"IČO {firma['ico']}", firma.get("telefon"),
                                      firma.get("email"), firma.get("web")) if x)
    if kontakty:
        vlevo.append(Paragraph(escape(kontakty), S["maly"]))
    if logo:
        try:
            img = Image(io.BytesIO(logo))
            pomer = img.imageHeight / float(img.imageWidth or 1)
            img.drawWidth, img.drawHeight = 34 * mm, 34 * mm * pomer
            if img.drawHeight > 14 * mm:
                img.drawHeight, img.drawWidth = 14 * mm, 14 * mm / pomer
            img.hAlign = "LEFT"
            vlevo = [img, Spacer(1, 1.5 * mm)] + vlevo
        except Exception:  # noqa: BLE001 – poškozené logo nesmí zastavit tisk
            pass
    vpravo = [Paragraph(escape(dok["titul"]), S["titul"])]
    if dok.get("podtitul"):
        vpravo.append(Paragraph(escape(dok["podtitul"]), S["pod"]))
    hlava = Table([[vlevo, vpravo]], colWidths=[sirka * 0.5, sirka * 0.5])
    hlava.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.4, barva),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    obsah = [hlava, Spacer(1, 4 * mm)]
    if nast.get("zahlavi"):
        obsah += [Paragraph(escape(nast["zahlavi"]).replace("\n", "<br/>"), S["text"]), Spacer(1, 3 * mm)]

    for b in dok["bloky"]:
        if b.get("nadpis") and b["typ"] != "udaje":
            obsah.append(Paragraph(escape(b["nadpis"]), S["nadpis"]))
        if b["typ"] == "text":
            obsah += [Paragraph(escape(b["text"]).replace("\n", "<br/>"), S["text"]), Spacer(1, 3 * mm)]
        elif b["typ"] == "obrazek":
            try:
                img = Image(io.BytesIO(b["data"]))
                pomer = img.imageHeight / float(img.imageWidth or 1)
                img.drawWidth = min(sirka * 0.6, 120 * mm)
                img.drawHeight = img.drawWidth * pomer
                if img.drawHeight > 90 * mm:
                    img.drawHeight, img.drawWidth = 90 * mm, 90 * mm / pomer
                img.hAlign = "LEFT"
                obsah += [img, Spacer(1, 3 * mm)]
            except Exception:  # noqa: BLE001
                pass
        elif b["typ"] == "udaje":
            radky = [[Paragraph(escape(p), S["popis"]), Paragraph(escape(_text(v)), S["text"])] for p, v in b["radky"] if v != ""]
            if not radky:
                continue
            pul = (len(radky) + 1) // 2
            levy, pravy = radky[:pul], radky[pul:] + [["", ""]] * (pul - len(radky[pul:]))
            t = Table([l + r for l, r in zip(levy, pravy)], colWidths=[sirka * 0.16, sirka * 0.34, sirka * 0.16, sirka * 0.34])
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                                   ("TOPPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                                   ("BACKGROUND", (0, 0), (-1, -1), svetla), ("BOX", (0, 0), (-1, -1), 0.5, linka)]))
            obsah += ([Paragraph(escape(b["nadpis"]), S["nadpis"])] if b.get("nadpis") else []) + [t, Spacer(1, 4 * mm)]
        elif b["typ"] == "tabulka":
            n = len(b["hlavicky"])
            cisel = [all(isinstance(r[i], (int, float, Decimal)) or r[i] in (None, "") for r in b["radky"]) and
                     any(isinstance(r[i], (int, float, Decimal)) for r in b["radky"]) for i in range(n)]
            data = [[Paragraph(escape(h), S["hl"]) for h in b["hlavicky"]]]
            for r in b["radky"]:
                data.append([Paragraph(escape(_text(v)), S["bunka_c" if cisel[i] else "bunka"]) for i, v in enumerate(r)])
            soucty = b.get("soucty") or {}
            if soucty and b["radky"]:
                rs = []
                for i in range(n):
                    if i in soucty:
                        s = sum((Decimal(str(r[i])) for r in b["radky"] if isinstance(r[i], (int, float, Decimal))), Decimal(0))
                        rs.append(Paragraph(f"<b>{escape(_text(s))}</b>", S["bunka_c"]))
                    else:
                        rs.append(Paragraph("<b>Celkem</b>" if i == 0 else "", S["bunka"]))
                data.append(rs)
            sirky = b.get("sirky")
            if not sirky:
                delky = [max([len(_text(h)) for h in [b["hlavicky"][i]]] + [len(_text(r[i])) for r in b["radky"][:200]]) for i in range(n)]
                delky = [min(max(d, 4), 40) for d in delky]
                celk = sum(delky) or 1
                sirky = [sirka * d / celk for d in delky]
            t = Table(data, colWidths=sirky, repeatRows=1)
            st = [("BACKGROUND", (0, 0), (-1, 0), barva), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                  ("LINEBELOW", (0, 1), (-1, -1), 0.4, linka), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                  ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
            for i in range(2, len(data), 2):
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f7f9fb")))
            if soucty and b["radky"]:
                st += [("LINEABOVE", (0, -1), (-1, -1), 1, barva), ("BACKGROUND", (0, -1), (-1, -1), svetla)]
            t.setStyle(TableStyle(st))
            obsah += [t if len(data) > 12 else KeepTogether(t), Spacer(1, 4 * mm)]
            if not b["radky"]:
                obsah.append(Paragraph("Žádné záznamy.", S["popis"]))
    doc.build(obsah, onFirstPage=okraje, onLaterPages=okraje)
    return buf.getvalue()


def xlsx(dok):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Přehled"
    ws.append([dok["titul"]])
    ws["A1"].font = Font(bold=True, size=14)
    if dok.get("podtitul"):
        ws.append([dok["podtitul"]])
    ws.append([f"Vytvořeno {dt.datetime.now(PRAHA):%d.%m.%Y %H:%M}"])
    listu = 0
    for b in dok["bloky"]:
        if b["typ"] == "udaje":
            ws.append([])
            if b.get("nadpis"):
                ws.append([b["nadpis"]])
                ws.cell(ws.max_row, 1).font = Font(bold=True)
            for p, v in b["radky"]:
                ws.append([p, v if isinstance(v, (int, float, Decimal)) else _text(v)])
        elif b["typ"] == "text":
            ws.append([])
            ws.append([b.get("nadpis") or "", b["text"]])
        elif b["typ"] == "tabulka":
            listu += 1
            nazev = (b.get("nadpis") or f"Tabulka {listu}")
            for z in "[]:*?/\\":
                nazev = nazev.replace(z, "")
            t = wb.create_sheet(nazev[:31] or f"Tabulka {listu}")
            t.append(b["hlavicky"])
            for c in t[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="0F70B7")
            for r in b["radky"]:
                t.append([float(v) if isinstance(v, Decimal) else v for v in r])
            if b.get("soucty") and b["radky"]:
                rs = ["Celkem"] + [""] * (len(b["hlavicky"]) - 1)
                for i in b["soucty"]:
                    sl = get_column_letter(i + 1)
                    rs[i] = f"=SUM({sl}2:{sl}{len(b['radky']) + 1})"
                t.append(rs)
                for c in t[t.max_row]:
                    c.font = Font(bold=True)
            for i, h in enumerate(b["hlavicky"], 1):
                delka = max([len(str(h))] + [len(_text(r[i - 1])) for r in b["radky"][:300]])
                t.column_dimensions[get_column_letter(i)].width = min(max(9, delka + 2), 50)
            t.freeze_panes = "A2"
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 50
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
