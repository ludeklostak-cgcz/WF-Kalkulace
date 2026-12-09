"""Vytvoří testovací případ enginu krovu z vyplněné kalkulační matice (Google Sheets → .xlsx).

    python nastaveni/test_z_matice.py MATICE.xlsx SABLONA.xlsx tests/data/krov_NAZEV.json

Z matice vezme: použité vstupy (Vstupy!C), parametry, kopii Ceníku a Pracnosti, ruční korekce technika
(rozdíl proti šabloně: ručně zadané množství / cena, smazaný prořez, přejmenovaný řádek, jiná položka ceníku,
ručně přepsaný popis nabídky) a očekávané výsledky (Výpočet, Kalkulace, Nabídka, Výstup).
Osobní údaje klienta se do testu neukládají.
"""
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.worksheet.formula import ArrayFormula

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.import_cenik import nacti_parametry  # noqa: E402

OSOBNI = {"klient_jmeno", "klient_prijmeni", "klient_email", "klient_telefon", "klient_mesto", "psc", "termin"}


def _f(v):
    return v.text if isinstance(v, ArrayFormula) else v


def _je_vzorec(v):
    v = _f(v)
    return isinstance(v, str) and v.startswith("=")


def _cislo(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def main(matice, sablona, vystup):
    mf = openpyxl.load_workbook(matice)
    mv = openpyxl.load_workbook(matice, data_only=True)
    sf = openpyxl.load_workbook(sablona)

    vstupy = {}
    for r in range(5, 80):
        klic = mv["Vstupy"].cell(r, 1).value
        if klic and klic not in OSOBNI and klic != "produkt":
            vstupy[klic] = _cislo(mv["Vstupy"].cell(r, 3).value)

    param = {}
    for p in nacti_parametry(Path(matice).read_bytes(), "krov")[0]["parametr"]:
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
    km, ks, kv = mf["Kalkulace"], sf["Kalkulace"], mv["Kalkulace"]
    for r in range(5, 140):
        kod = km.cell(r, 1).value
        nazev = kv.cell(r, 3).value
        if isinstance(nazev, str) and nazev.startswith("Mezisoučet "):
            sekce[nazev.split()[1]] = {"naklad": kv.cell(r, 11).value, "koef": kv.cell(r, 12).value,
                                       "cena": kv.cell(r, 13).value}
        if not (isinstance(kod, str) and len(kod) == 3 and kod[1:].isdigit()):
            continue
        k = {}
        if km.cell(r, 6).value is not None:
            k["mnozstvi"] = float(km.cell(r, 6).value)
        if km.cell(r, 10).value is not None:
            k["cena"] = float(km.cell(r, 10).value)
        hm, hs = km.cell(r, 8).value, ks.cell(r, 8).value
        if hm is None and hs is not None:
            k["prorez"] = 0.0
        elif not _je_vzorec(hm) and hm != hs and hm is not None:
            k["prorez"] = float(hm)
        if km.cell(r, 3).value != ks.cell(r, 3).value:
            k["nazev"] = km.cell(r, 3).value
        dm, ds = km.cell(r, 4).value, ks.cell(r, 4).value
        if dm != ds and not _je_vzorec(dm):
            k["cenik_id"] = dm
        gm, gs = km.cell(r, 7).value, ks.cell(r, 7).value
        if gm != gs and gm is not None and not _je_vzorec(gm):
            k["mj"] = gm
        if k:
            korekce[kod] = k
        radky[kod] = {"E": _cislo(kv.cell(r, 5).value), "I": _cislo(kv.cell(r, 9).value) if _je_vzorec(km.cell(r, 9).value) else None,
                      "K": _cislo(kv.cell(r, 11).value)}

    nabidka, nab_korekce = {}, {}
    nm, ns, nv = mf["Nabídka"], sf["Nabídka"], mv["Nabídka"]
    for r in range(5, 20):
        cislo = nv.cell(r, 1).value
        if cislo is None:
            continue
        cislo = int(cislo)
        nabidka[cislo] = {"F": nv.cell(r, 6).value, "C": nv.cell(r, 3).value}
        k = {}
        if _f(nm.cell(r, 3).value) != _f(ns.cell(r, 3).value):
            k["popis"] = nv.cell(r, 3).value
        if nm.cell(r, 2).value != ns.cell(r, 2).value:
            k["nazev"] = nm.cell(r, 2).value
        if k:
            nab_korekce[str(cislo)] = k

    vypocet = {}
    for r in range(5, 160):
        klic = mv["Výpočet"].cell(r, 1).value
        hod = mv["Výpočet"].cell(r, 3).value
        if klic and hod is not None:
            vypocet[klic] = _cislo(hod)
    vyst = {}
    for r in range(5, 40):
        klic = mv["Výstup"].cell(r, 1).value
        if klic:
            vyst[klic] = _cislo(mv["Výstup"].cell(r, 3).value)
    souhrn = {k: kv[f"M{r}"].value for k, r in (("naklady", 122), ("cena", 123), ("min_zisk", 130),
                                                ("koef_navyseni", 136))}
    data = {"zdroj": Path(matice).name, "vstupy": vstupy, "param": param, "cenik": cenik, "prace": prace,
            "korekce": korekce, "nabidka_korekce": nab_korekce,
            "ocekavano": {"vypocet": vypocet, "radky": radky, "sekce": sekce, "souhrn": souhrn, "nabidka": nabidka,
                          "celkem": nv["F21"].value, "vystup": vyst}}
    Path(vystup).write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"{vystup}: {len(vstupy)} vstupů, {len(korekce)} ručních korekcí, {len(nab_korekce)} přepsaných popisů, "
          f"cena {nv['F21'].value}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
