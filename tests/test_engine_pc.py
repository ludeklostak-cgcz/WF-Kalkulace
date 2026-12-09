"""Shoda enginů pergoly a carportu s kalkulačními maticemi.

Soubory tests/data/carport_*.json a pergola_*.json vznikly z vyplněných matic skriptem
nastaveni/test_z_matice_pc.py. Engine musí dát stejnou předběžnou statiku, stejné veličiny listu Výpočet,
stejné náklady řádků, stejné ceny a texty položek nabídky a stejnou celkovou cenu na korunu.
"""
import json
from pathlib import Path

import pytest

from app.engine import carport, pergola

ENGINY = {"carport": carport, "pergola": pergola}
PRIPADY = sorted((Path(__file__).parent / "data").glob("carport_*.json")) + \
    sorted((Path(__file__).parent / "data").glob("pergola_*.json"))


def nacti(soubor):
    d = json.loads(soubor.read_text(encoding="utf-8"))
    return d, ENGINY[d["produkt"]].spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"], korekce=d["korekce"])


@pytest.fixture(params=PRIPADY, ids=[p.stem for p in PRIPADY])
def pripad(request):
    return nacti(request.param)


def _cislo(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def test_jsou_pripady_obou_produktu():
    assert any(p.stem.startswith("carport") for p in PRIPADY)
    assert any(p.stem.startswith("pergola") for p in PRIPADY)


def test_statika_a_vypocet_shoda(pripad):
    d, v = pripad
    rozdily = []
    for zdroj, mapa in (("statika", v["vypocet"].get("statika", {})), ("vypocet", v["vypocet"])):
        for klic, ocek in d["ocekavano"][zdroj].items():
            if klic not in mapa:
                rozdily.append(f"{zdroj}.{klic}: v enginu chybí")
                continue
            if isinstance(ocek, float):
                if abs(_cislo(mapa[klic]) - ocek) > 1e-6 * max(1, abs(ocek)):
                    rozdily.append(f"{zdroj}.{klic}: matice {ocek} × engine {mapa[klic]}")
            elif str(ocek) != str(mapa[klic]):
                rozdily.append(f"{zdroj}.{klic}: matice {ocek!r} × engine {mapa[klic]!r}")
    assert not rozdily, "\n".join(rozdily)


def test_radky_a_sekce_shoda(pripad):
    d, v = pripad
    radky = {r["kod"]: r for r in v["polozky"]}
    rozdily = [f"{kod}: matice {o['K']} × engine {radky[kod]['naklad']}" for kod, o in d["ocekavano"]["radky"].items()
               if abs(radky[kod]["naklad"] - (o["K"] or 0)) > 0.01]
    for pismeno, o in d["ocekavano"]["sekce"].items():
        if abs(v["sekce"][pismeno]["naklad"] - (o["naklad"] or 0)) > 0.01:
            rozdily.append(f"sekce {pismeno}: {o['naklad']} × {v['sekce'][pismeno]['naklad']}")
    assert abs(v["souhrn"]["naklady"] - d["ocekavano"]["souhrn"]["naklady"]) < 0.01
    assert abs(v["souhrn"]["koef_navyseni"] - d["ocekavano"]["souhrn"]["koef_navyseni"]) < 1e-8
    assert not rozdily, "\n".join(rozdily)


def test_nabidka_a_cena_shoda(pripad):
    d, v = pripad
    nab = {r["nazev"]: r for r in v["nabidka"]}
    rozdily = []
    for o in d["ocekavano"]["nabidka"]:
        r = nab[o["nazev"]]
        if abs(r["cena"] - o["F"]) > 0.5:
            rozdily.append(f"{o['nazev']}: {o['F']} × {r['cena']}")
        if r["popis"] != o["popis"]:
            rozdily.append(f"{o['nazev']}: text\n  {o['popis']}\n  {r['popis']}")
    assert not rozdily, "\n".join(rozdily)
    assert v["vystup"]["cena_bez_dph"] == d["ocekavano"]["celkem"]


@pytest.mark.parametrize("rozmery,krytina,vaznice", [
    ((6000, 3500), "Trapézový plech", "140 × 240 mm KVH smrk"),
    ((6000, 6000), "Trapézový plech", "200 × 240 mm KVH smrk"),
    ((7000, 6000), "Trapézový plech", "140 × 320 mm BSH lepený"),
    ((6000, 6000), "Vegetační střecha", "200 × 360 mm BSH lepený"),
])
def test_carport_statika_dle_testu_matice(rozmery, krytina, vaznice):
    """Průřezy podélných vaznic jako v testovacích výpočtech matice (sníh II, pultová 5°)."""
    d = json.loads((Path(__file__).parent / "data" / "carport_owf_26_0061.json").read_text(encoding="utf-8"))
    vstupy = dict(d["vstupy"], tvar_strechy="Pultová", sklon_st=5, snehova_oblast="II", delka_mm=rozmery[0],
                  sirka_mm=rozmery[1], krytina=krytina)
    v = carport.spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    assert v["vystup"]["vaznice_profil"] == vaznice


def test_carport_stredni_vaznice_bsh():
    d = json.loads((Path(__file__).parent / "data" / "carport_owf_26_0061.json").read_text(encoding="utf-8"))
    vstupy = dict(d["vstupy"], tvar_strechy="Pultová", sklon_st=5, snehova_oblast="II", delka_mm=6000,
                  sirka_mm=9000)
    s = carport.spocitej(vstupy, d["param"], d["cenik"], d["prace"])["vypocet"]["statika"]
    assert (s["s_b"], s["s_h"], s["s_mat"]) == (0.14, 0.32, "BSH lepený")


@pytest.mark.parametrize("produkt", ["carport", "pergola"])
def test_prazdna_ceta_km_a_krytina(produkt):
    """Prázdní montážníci = bez prací na stavbě, prázdné km = bez dopravy čety, neurčená krytina = není v ceně."""
    soubor = "carport_owf_26_0061.json" if produkt == "carport" else "pergola_sablona_v11.json"
    d = json.loads((Path(__file__).parent / "data" / soubor).read_text(encoding="utf-8"))
    eng = ENGINY[produkt]
    vstupy = dict(d["vstupy"])
    vstupy.pop("montazniku")
    v = eng.spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    radky = {r["kod"]: r for r in v["polozky"]}
    assert all(radky[k]["naklad"] == 0 for k in ("H01", "H05", "C02", "L01"))
    assert "počet montážníků nevyplněn" in v["vystup"]["kontrola_duvod"]
    vstupy = dict(d["vstupy"])
    vstupy.pop("najezd_km")
    v = eng.spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    assert {r["kod"]: r for r in v["polozky"]}["L01"]["naklad"] == 0
    assert "nájezd čety nevyplněn" in v["vystup"]["kontrola_duvod"]
    vstupy = dict(d["vstupy"], krytina="Zatím nevím")
    v = eng.spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    radky = {r["kod"]: r for r in v["polozky"]}
    assert radky["D01"]["naklad"] == radky["D02"]["naklad"] == radky["I02"]["naklad"] == 0
    assert "krytina neurčena" in v["vystup"]["kontrola_duvod"]
