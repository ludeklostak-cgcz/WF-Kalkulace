"""Nabídky dodavatelů (B2B nákupní ceny): export poptávkové tabulky podle ID a import vyplněné tabulky.

Mění se jen B2B nákupní cena a dodavatel / platnost (sloupce b2b_*). Veřejné ceny pro kalkulace zůstávají –
o jejich změně rozhoduje správce cen zvlášť. Každý import je nová verze ceníku (historie, audit).
"""
import datetime as dt
import io
from decimal import Decimal

from fastapi import HTTPException

from . import cenik


def kategorie(conn):
    return [r["kategorie"] for r in conn.execute(
        "SELECT DISTINCT kategorie FROM material WHERE do_verze IS NULL AND kategorie <> '' ORDER BY kategorie")]


def vyber(conn, kategorie_=None, ids=None):
    """Položky materiálu k poptání: podle kategorií a/nebo seznamu ID."""
    polozky = cenik.seznam(conn, cenik.MATERIAL)
    ids = {i.strip().upper() for i in (ids or []) if i.strip()}
    kategorie_ = set(kategorie_ or [])
    return [p for p in polozky if (p["kategorie"] in kategorie_) or (p["id"].upper() in ids)]


def export_xlsx(polozky, dodavatel=""):
    """Poptávková tabulka pro dodavatele (.xlsx): ID, název, MJ, a prázdný sloupec pro cenu."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Poptávka cen"
    hneda, svetla = "7A4A1E", "F3E9DF"
    ws["A1"] = "WOOD FORTE – poptávka cen materiálu"
    ws["A1"].font = Font(bold=True, size=14, color=hneda)
    ws["A2"] = f"Dodavatel: {dodavatel or '…'}     Datum: {dt.date.today():%d. %m. %Y}"
    ws["A3"] = ("Doplňte prosím do žlutého sloupce svou cenu za uvedenou MJ bez DPH (po slevě). Sloupec ID neměňte. "
                "Pokud nabízíte jinou jednotku nebo variantu, napište ji do poznámky.")
    ws["A3"].alignment = Alignment(wrap_text=True)
    ws.merge_cells("A3:F3")
    ws.row_dimensions[3].height = 32
    hlavicka = ["ID", "Název položky", "Kategorie", "MJ", "Vaše cena za MJ bez DPH (Kč)", "Poznámka / dostupnost"]
    tenka = Side(style="thin", color="DDD7CD")
    for i, h in enumerate(hlavicka, 1):
        c = ws.cell(5, i, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=hneda)
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r, p in enumerate(polozky, 6):
        for i, h in enumerate([p["id"], p["nazev"], p["kategorie"], p["mj"], None, None], 1):
            c = ws.cell(r, i, h)
            c.border = Border(bottom=tenka)
        ws.cell(r, 5).fill = PatternFill("solid", fgColor="FFF4C2")
        ws.cell(r, 5).number_format = "#,##0.00"
        ws.cell(r, 1).fill = PatternFill("solid", fgColor=svetla)
    for sloupec, sirka in zip("ABCDEF", (11, 62, 16, 8, 20, 36)):
        ws.column_dimensions[sloupec].width = sirka
    ws.freeze_panes = "A6"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cislo(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    t = str(v).replace("Kč", "").replace(" ", "").replace(" ", "").replace(",", ".").strip()
    try:
        return Decimal(t)
    except Exception:  # noqa: BLE001
        return "chyba"


def nacti(obsah):
    """Vyplněná tabulka dodavatele → [{id, cena, mj, poznamka, radek}], varování. Hlavičku najde podle „ID“ a „cena“."""
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(obsah), data_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Soubor se nepodařilo otevřít – nahrajte tabulku .xlsx.")
    ws = wb.worksheets[0]
    hlava = None
    for r in range(1, 21):
        hodnoty = [str(ws.cell(r, c).value or "").strip().lower() for c in range(1, 30)]
        if "id" in hodnoty and any("cena" in h for h in hodnoty):
            hlava = r
            sl_id = hodnoty.index("id") + 1
            sl_cena = next(i for i, h in enumerate(hodnoty, 1) if "cena" in h)
            sl_mj = next((i for i, h in enumerate(hodnoty, 1) if h in ("mj", "jednotka")), None)
            sl_pozn = next((i for i, h in enumerate(hodnoty, 1) if "pozn" in h), None)
            break
    if hlava is None:
        raise HTTPException(status_code=400, detail="V tabulce chybí hlavička se sloupci „ID“ a „cena“ "
                                                    "(použijte exportovanou poptávkovou tabulku).")
    radky, varovani = [], []
    for r in range(hlava + 1, ws.max_row + 1):
        id_ = str(ws.cell(r, sl_id).value or "").strip().upper()
        if not id_:
            continue
        cena = _cislo(ws.cell(r, sl_cena).value)
        if cena == "chyba":
            varovani.append(f"Řádek {r} ({id_}): cena „{ws.cell(r, sl_cena).value}“ není číslo – přeskočeno.")
            continue
        radky.append({"id": id_, "cena": str(cena) if cena is not None else None, "radek": r,
                      "mj": str(ws.cell(r, sl_mj).value or "").strip() if sl_mj else "",
                      "poznamka": str(ws.cell(r, sl_pozn).value or "").strip()[:300] if sl_pozn else ""})
    return radky, varovani


def nahled(conn, radky):
    """Porovná ceny dodavatele s ceníkem. Každý řádek dostane stav a příznaky."""
    aktualni = {p["id"].upper(): p for p in cenik.seznam(conn, cenik.MATERIAL)}
    vysledek = []
    for r in radky:
        p = aktualni.get(r["id"])
        x = {**r, "polozka": p, "stav": "ok", "upozorneni": []}
        cena = Decimal(r["cena"]) if r["cena"] is not None else None
        if p is None:
            x["stav"] = "neznamy"
        elif cena is None:
            x["stav"] = "bez_ceny"
        else:
            if cena <= 0:
                x["stav"] = "chyba"
                x["upozorneni"].append("cena musí být kladná")
            if r["mj"] and r["mj"].strip().lower() != (p["mj"] or "").strip().lower():
                x["upozorneni"].append(f"jiná MJ ({r['mj']} × naše {p['mj']}) – zkontrolujte přepočet")
            if p["cena_mj"] and cena > Decimal(str(p["cena_mj"])):
                x["upozorneni"].append("nákupní cena je vyšší než naše veřejná cena")
            x["marze"] = (float(p["cena_mj"]) - float(cena)) / float(p["cena_mj"]) if p["cena_mj"] else None
            x["beze_zmeny"] = p["b2b_cena_mj"] is not None and Decimal(str(p["b2b_cena_mj"])) == cena
        vysledek.append(x)
    return vysledek


def proved(conn, kdo, radky, vybrane, dodavatel, platnost=""):
    """Uloží vybrané B2B ceny jako novou verzi ceníku. Vrací (verze | None, počet)."""
    aktualni = {p["id"].upper(): p for p in cenik.seznam(conn, cenik.MATERIAL)}
    popis = dodavatel.strip() + (f" · platí do {platnost.strip()}" if platnost.strip() else "") + \
        f" · {dt.date.today():%d. %m. %Y}"
    zmeny = []
    for r in radky:
        p = aktualni.get(r["id"])
        if r["id"] not in vybrane or p is None or r["cena"] is None or Decimal(r["cena"]) <= 0:
            continue
        novy = cenik.normalizuj(cenik.MATERIAL, {**{f.nazev: p[f.nazev] for f in cenik.MATERIAL.pole},
                                                 "b2b_cena_mj": r["cena"], "b2b_dodavatel": popis})
        zmeny.append(cenik.Zmena(cenik.MATERIAL, (p["id"],), novy))
    if not zmeny:
        return None, 0
    verze, souhrn = cenik.uloz(conn, kdo, zmeny, zdroj=f"B2B nabídka {dodavatel.strip()}",
                               poznamka=f"B2B ceny dodavatele {popis}")
    return verze, souhrn["zmena"]
