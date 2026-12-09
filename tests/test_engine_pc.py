"""Shoda enginů pergoly a carportu s kalkulačními maticemi.

Soubory tests/data/carport_*.json a pergola_*.json vznikly z vyplněných matic skriptem
nastaveni/test_z_matice_pc.py. Engine musí dát stejnou předběžnou statiku, stejné veličiny listu Výpočet,
stejné náklady řádků, stejné ceny a texty položek nabídky a stejnou celkovou cenu na korunu.
"""
import json
from pathlib import Path

import pytest

from app.engine import akustika, carport, dvere, pergola, postele, schodiste, stoly

ENGINY = {"carport": carport, "pergola": pergola, "schodiste": schodiste, "dvere": dvere, "stoly": stoly, "postele": postele, "akustika": akustika}
PRIPADY = [p for produkt in ENGINY for p in sorted((Path(__file__).parent / "data").glob(f"{produkt}_*.json"))]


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


def test_jsou_pripady_vsech_produktu():
    for produkt in ENGINY:
        assert any(p.stem.startswith(produkt + "_") for p in PRIPADY), produkt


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
        if (r["popis"] or "") != (o["popis"] or ""):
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


def test_vystup_shoda(pripad):
    """Hodnoty listu Výstup (pro CRM) – čísla na 1e-6, texty přesně; klíče, které engine nevrací, se přeskočí."""
    d, v = pripad
    rozdily = []
    for klic, ocek in d["ocekavano"]["vystup"].items():
        if klic not in v["vystup"] or klic.startswith("ai_") or klic == "kontrola_duvod":
            continue
        hod = v["vystup"][klic]
        if isinstance(ocek, float):
            if _cislo(hod) is None or abs(_cislo(hod) - ocek) > 1e-6 * max(1, abs(ocek)):
                rozdily.append(f"{klic}: matice {ocek} × engine {hod}")
        elif str(ocek) != str(hod):
            rozdily.append(f"{klic}: matice {ocek!r} × engine {hod!r}")
    assert not rozdily, "\n".join(rozdily)


@pytest.mark.parametrize("produkt", ["schodiste", "dvere", "stoly", "postele", "akustika"])
def test_vzor_nastaveni_odpovida_sablone(produkt):
    """Vzorová poptávka zkušebního výpočtu v Nastavení = vzorový příklad šablony matice (stejná cena)."""
    from app.engine import produkty
    d = json.loads((Path(__file__).parent / "data" / f"{produkt}_sablona_v1.json").read_text(encoding="utf-8"))
    definice = produkty.definice(produkt)
    vstupy = definice.na_vstupy({k: v for k, v in definice.VZOR.items()})
    v = ENGINY[produkt].spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    assert v["vystup"]["cena_bez_dph"] == d["ocekavano"]["celkem"]


@pytest.mark.parametrize("produkt", ["schodiste", "dvere", "stoly", "postele", "akustika"])
def test_vsechny_volby_spocitaji(produkt):
    """Každá volba každého parametru (a prázdné vstupy) projde výpočtem bez chyby a s nezápornou cenou."""
    from app.engine import produkty
    d = json.loads((Path(__file__).parent / "data" / f"{produkt}_sablona_v1.json").read_text(encoding="utf-8"))
    eng, definice = ENGINY[produkt], produkty.definice(produkt)
    assert eng.spocitej({}, d["param"], d["cenik"], d["prace"])["vystup"]["kontrola_nutna"] == 1
    for klic, par in definice.PARAMETRY.items():
        hodnoty = list(par.volby) if par.typ == "volba" else [1, 0] if par.typ == "anone" else [0.0, 1.0, 5000.0]
        for h in hodnoty:
            v = eng.spocitej(dict(d["vstupy"], **{klic: h}), d["param"], d["cenik"], d["prace"])
            assert v["vystup"]["cena_bez_dph"] >= 0, (klic, h)
            assert all(r["popis"] is not None for r in v["nabidka"])
