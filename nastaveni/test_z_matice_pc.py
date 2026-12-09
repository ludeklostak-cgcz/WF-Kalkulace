"""Vytvoří testovací případ enginu pergoly / carportu z vyplněné kalkulační matice (Google Sheets → .xlsx).

    python nastaveni/test_z_matice_pc.py pergola|carport MATICE.xlsx tests/data/carport_NAZEV.json

Z matice vezme použité vstupy (Vstupy!C), parametry, kopii Ceníku a Pracnosti, ruční hodnoty technika
v Kalkulaci (sloupce F a J) a očekávané výsledky (Statika, Výpočet, Kalkulace, Nabídka, Výstup).
Osobní údaje klienta se do testu neukládají.
"""
import json
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.import_cenik import nacti_parametry  # noqa: E402

OSOBNI = {"klient_jmeno", "klient_prijmeni", "klient_email", "klient_telefon", "klient_mesto", "psc", "termin"}


def _cislo(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def _list_klicu(ws, sloupec=3, od=5, do=200):
    out = {}
    for r in range(od, do):
        klic = ws.cell(r, 1).value
        hod = ws.cell(r, sloupec).value
        if isinstance(klic, str) and klic and hod is not None and " " not in klic.strip():
            out[klic] = _cislo(hod)
    return out


def main(produkt, matice, vystup):
    mv = openpyxl.load_workbook(matice, data_only=True)
    vstupy = {}
    for r in range(5, 80):
        klic = mv["Vstupy"].cell(r, 1).value
        if klic and klic not in OSOBNI and klic != "produkt":
            hod = mv["Vstupy"].cell(r, 3).value
            if hod is not None:
                vstupy[klic] = _cislo(hod)
    param = {}
    for p in nacti_parametry(Path(matice).read_bytes(), produkt)[0]["parametr"]:
        param[p["klic"]] = float(p["hodnota"]) if p["hodnota"] is not None else p["hodnota_text"]
    cenik = {}
    for r in mv["Ceník"].iter_rows(min_row=5, values_only=True):
        if r[0]:
            cenik[str(r[0])] = {"klic_volby": r[2], "mj": r[7], "cena_mj": _cislo(r[8]) or 0.0}
    prace = {}
    for r in mv["Pracnost"].iter_rows(min_row=5, values_only=True):
        if r[0] and r[1] and str(r[0]).startswith("PR-") and r[1] not in prace and isinstance(r[3], (int, float)):
            prace[r[1]] = float(r[3])
    korekce, radky, sekce = {}, {}, {}
    kv = mv["Kalkulace"]
    souhrn = {}
    for r in range(5, 140):
        kod = kv.cell(r, 1).value
        nazev = kv.cell(r, 3).value
        if isinstance(nazev, str) and nazev.startswith("Mezisoučet "):
            sekce[nazev.split()[1]] = {"naklad": kv.cell(r, 11).value, "koef": kv.cell(r, 12).value,
                                       "cena": kv.cell(r, 13).value}
        if isinstance(nazev, str) and nazev.startswith("Pořizovací náklady celkem"):
            souhrn["naklady"] = kv.cell(r, 13).value
        if isinstance(nazev, str) and nazev.startswith("Koeficient navýšení"):
            souhrn["koef_navyseni"] = kv.cell(r, 13).value
        if isinstance(nazev, str) and nazev.startswith("Požadovaný min. zisk"):
            souhrn["min_zisk"] = kv.cell(r, 13).value
        if not (isinstance(kod, str) and len(kod) == 3 and kod[1:].isdigit()):
            continue
        k = {}
        if kv.cell(r, 6).value is not None:
            k["mnozstvi"] = float(kv.cell(r, 6).value)
        if kv.cell(r, 10).value is not None:
            k["cena"] = float(kv.cell(r, 10).value)
        if k:
            korekce[kod] = k
        radky[kod] = {"D": kv.cell(r, 4).value, "E": _cislo(kv.cell(r, 5).value), "I": _cislo(kv.cell(r, 9).value),
                      "K": _cislo(kv.cell(r, 11).value)}
    nabidka, celkem = [], None
    nv = mv["Nabídka"]
    for r in range(5, 25):
        if nv.cell(r, 2).value == "CELKEM BEZ DPH":
            celkem = nv.cell(r, 6).value
        if isinstance(nv.cell(r, 1).value, (int, float)):
            nabidka.append({"nazev": nv.cell(r, 2).value, "popis": nv.cell(r, 3).value, "F": nv.cell(r, 6).value})
    data = {"zdroj": Path(matice).name, "produkt": produkt, "vstupy": vstupy, "param": param, "cenik": cenik,
            "prace": prace, "korekce": korekce,
            "ocekavano": {"vypocet": _list_klicu(mv["Výpočet"]),
                          "statika": _list_klicu(mv["Statika"], do=81) if "Statika" in mv.sheetnames else {},
                          "radky": radky, "sekce": sekce, "souhrn": souhrn, "nabidka": nabidka, "celkem": celkem,
                          "vystup": _list_klicu(mv["Výstup"], do=40)}}
    Path(vystup).write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"{vystup}: {len(vstupy)} vstupů, {len(korekce)} ručních hodnot, cena {celkem}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
