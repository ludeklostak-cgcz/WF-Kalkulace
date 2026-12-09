"""Shoda enginu krovu s kalkulační maticí na reálných poptávkách.

Každý soubor tests/data/krov_*.json vznikl z vyplněné matice skriptem nastaveni/test_z_matice.py.
Engine musí dát stejné automatické veličiny (list Výpočet), stejná automatická množství a ceny řádků,
stejné náklady po ručních korekcích, stejné ceny položek nabídky a stejnou celkovou cenu na korunu.
"""
import json
from pathlib import Path

import pytest

from app.engine import krov

PRIPADY = sorted((Path(__file__).parent / "data").glob("krov_*.json"))


def nacti(soubor):
    d = json.loads(soubor.read_text(encoding="utf-8"))
    return d, krov.spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"], korekce=d["korekce"],
                            nabidka_korekce={int(k): v for k, v in d["nabidka_korekce"].items()})


@pytest.fixture(params=PRIPADY, ids=[p.stem for p in PRIPADY])
def pripad(request):
    return nacti(request.param)


def test_existuje_aspon_jeden_pripad():
    assert PRIPADY, "chybí testovací případy z matic"


def test_vypocet_shoda(pripad):
    d, v = pripad
    rozdily = []
    for klic, ocek in d["ocekavano"]["vypocet"].items():
        if klic not in v["vypocet"]:
            rozdily.append(f"{klic}: v enginu chybí")
            continue
        sk = v["vypocet"][klic]
        if isinstance(ocek, float):
            if abs(sk - ocek) > 1e-6 * max(1, abs(ocek)):
                rozdily.append(f"{klic}: matice {ocek} × engine {sk}")
        elif str(ocek) != str(sk):
            rozdily.append(f"{klic}: matice {ocek!r} × engine {sk!r}")
    assert not rozdily, "\n".join(rozdily)


def test_radky_kalkulace_shoda(pripad):
    d, v = pripad
    radky = {r["kod"]: r for r in v["polozky"]}
    rozdily = []
    # A03 je v aplikaci rozdělený na A03 + A08 + A09 + A10 (vaznice, sloupky, kleštiny, pásky)
    a03 = dict(radky["A03"])
    for k in ("mnozstvi_auto", "naklad"):
        a03[k] = sum(radky[c][k] for c in ("A03", "A08", "A09", "A10"))
    radky["A03"] = a03
    for kod, ocek in d["ocekavano"]["radky"].items():
        r = radky.get(kod)
        if r is None:
            rozdily.append(f"{kod}: v enginu chybí")
            continue
        if isinstance(ocek["E"], float) and abs(r["mnozstvi_auto"] - ocek["E"]) > 1e-6 * max(1, abs(ocek["E"])):
            rozdily.append(f"{kod} množství auto: matice {ocek['E']} × engine {r['mnozstvi_auto']}")
        if ocek["I"] is not None and abs(r["cena_auto"] - ocek["I"]) > 1e-6:
            rozdily.append(f"{kod} cena auto: matice {ocek['I']} × engine {r['cena_auto']}")
        if abs(r["naklad"] - ocek["K"]) > 1e-4:
            rozdily.append(f"{kod} náklad: matice {ocek['K']} × engine {r['naklad']}")
    assert not rozdily, "\n".join(rozdily)


def test_sekce_a_souhrn(pripad):
    d, v = pripad
    for pismeno, ocek in d["ocekavano"]["sekce"].items():
        s = v["sekce"][pismeno]
        assert abs(s["naklad"] - ocek["naklad"]) < 1e-4, pismeno
        assert abs(s["koef"] - ocek["koef"]) < 1e-9, pismeno
        if ocek["cena"] is not None:
            assert abs(s["cena"] - ocek["cena"]) < 1e-4, pismeno
    o = d["ocekavano"]["souhrn"]
    assert abs(v["souhrn"]["naklady"] - o["naklady"]) < 1e-3
    assert abs(v["souhrn"]["cena"] - o["cena"]) < 1e-3
    assert abs(v["souhrn"]["min_zisk"] - o["min_zisk"]) < 1e-9
    assert abs(v["souhrn"]["koef_navyseni"] - o["koef_navyseni"]) < 1e-9


def test_nabidka_a_cena_na_korunu(pripad):
    d, v = pripad
    for r in v["nabidka"]:
        ocek = d["ocekavano"]["nabidka"][str(r["cislo"])]
        assert r["cena"] == ocek["F"], f"položka {r['cislo']}: matice {ocek['F']} × engine {r['cena']}"
        assert r["popis"] == ocek["C"], f"popis {r['cislo']}:\n  matice {ocek['C']}\n  engine {r['popis']}"
    assert v["vystup"]["cena_bez_dph"] == d["ocekavano"]["celkem"]


def test_vystup(pripad):
    d, v = pripad
    o = d["ocekavano"]["vystup"]
    for klic in ("cena_bez_dph", "s_montazi", "dph_sazba", "porizovaci_naklady", "hruby_zisk", "pudorys_strechy_m2",
                 "plocha_strechy_m2", "reziva_m3", "konstrukce_vypocet", "montaznici", "montaz_dny",
                 "provedeni_vypocet", "zatepleni_vypocet", "krokve_vypocet"):
        ocek, sk = o[klic], v["vystup"][klic]
        if isinstance(ocek, float):
            assert abs(sk - ocek) < 1e-3, f"{klic}: matice {ocek} × engine {sk}"
        else:
            assert str(sk) == str(ocek), f"{klic}: matice {ocek!r} × engine {sk!r}"
    assert v["vystup"]["kontrola_duvod"].startswith(o["kontrola_duvod"].split(";")[0])


def test_automaticke_popisy_bez_korekci():
    """Bez ručních korekcí engine skládá popisy sám (jako šablona)."""
    d = json.loads(PRIPADY[0].read_text(encoding="utf-8"))
    v = krov.spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"])
    popis = {r["cislo"]: r["popis"] for r in v["nabidka"]}
    assert popis[4].startswith("Valbová střecha, sklon 50°, klasický krov z materiálu KVH smrk: krokve, nárožní krokve")
    assert "celkem 14,08 m³ řeziva" in popis[4]
    assert popis[13] == "Zajištění: autojeřáb pro montáž."
    # bez ruční korekce se impregnace počítá (Parametry: impregnace_vzdy = 1)
    assert next(r for r in v["nabidka"] if r["cislo"] == 6)["cena"] > 0


def test_mala_zakazka_navysi_cenu():
    d = json.loads(PRIPADY[0].read_text(encoding="utf-8"))
    vstupy = {**d["vstupy"], "delka_mm": 6000, "sirka_mm": 5000, "tvar_strechy": "Sedlová", "reziva_m3_pd": 0,
              "montazniku": None, "najezd_km": None}
    v = krov.spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    assert v["vypocet"]["plocha_st"] < 80
    assert v["souhrn"]["min_zisk"] > 0.3
    assert v["souhrn"]["koef_navyseni"] >= 1
    # bez montážníků a km: montáž na stavbě ani doprava čety se nepočítá, kontrola nabídne návrh
    assert v["vystup"]["montaznici"] == 0 and v["vypocet"]["mont_dny"] == 0
    assert v["vypocet"]["osob_navrh"] == 3                   # malá střecha → návrh 3členné čety
    assert "počet montážníků nevyplněn" in v["vystup"]["kontrola_duvod"] and "(návrh 3 os.)" in v["vystup"]["kontrola_duvod"]


def test_bez_montazniku_a_km():
    d = json.loads(PRIPADY[0].read_text(encoding="utf-8"))
    plna = krov.spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"])
    bez = krov.spocitej({**d["vstupy"], "montazniku": None}, d["param"], d["cenik"], d["prace"])
    r1 = {r["kod"]: r for r in plna["polozky"]}
    r2 = {r["kod"]: r for r in bez["polozky"]}
    for kod in ("H01", "R01", "R03", "M01", "L01", "L02"):
        assert r1[kod]["naklad"] > 0 and r2[kod]["naklad"] == 0, kod
    for kod in ("A01", "D01", "D04", "N06", "O01", "G01", "I01"):          # dodávka materiálu a výroba zůstává
        assert r2[kod]["naklad"] == r1[kod]["naklad"], kod
    assert bez["vystup"]["dph_sazba"] == d["param"]["dph_zakladni"]       # dodávka bez montáže = základní DPH
    assert bez["vystup"]["s_montazi"] == 0
    assert "(návrh 5 os.)" in bez["vystup"]["kontrola_duvod"]
    # četa ano, km ne → jen doprava čety se nepočítá
    bez_km = krov.spocitej({**d["vstupy"], "najezd_km": None}, d["param"], d["cenik"], d["prace"])
    r3 = {r["kod"]: r for r in bez_km["polozky"]}
    assert r3["L01"]["naklad"] == 0 and r3["L02"]["naklad"] == r1["L02"]["naklad"]
    assert "nájezd čety nevyplněn" in bez_km["vystup"]["kontrola_duvod"]


def test_krytina_jen_konkretni():
    d = json.loads(PRIPADY[0].read_text(encoding="utf-8"))
    plna = {r["kod"]: r for r in krov.spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"])["polozky"]}
    for krytina in ("", "Zatím nevím", None):
        v = krov.spocitej({**d["vstupy"], "krytina": krytina, "krytina_klic": None}, d["param"], d["cenik"],
                          d["prace"])
        r = {x["kod"]: x for x in v["polozky"]}
        for kod in ("D02", "D04", "D05", "R03", "I03"):
            assert r[kod]["naklad"] == 0, (krytina, kod)
        for kod in ("D01", "D03", "R01", "R02"):                          # kontralatě a fólie zůstávají
            assert r[kod]["naklad"] == plna[kod]["naklad"], (krytina, kod)
        assert "krytina neurčena" in v["vystup"]["kontrola_duvod"]
        assert "krytina" not in v["nabidka"][7]["popis"].split("Dodávka:")[1].split(",")[-1] or \
            "krytina Pálená" not in v["nabidka"][7]["popis"]


def test_vazniky():
    d = json.loads(PRIPADY[0].read_text(encoding="utf-8"))
    vstupy = {**d["vstupy"], "typ_konstrukce": "Příhradové vazníky", "tvar_strechy": "Sedlová", "reziva_m3_pd": 0,
              "provedeni": "Nepohledový"}
    v = krov.spocitej(vstupy, d["param"], d["cenik"], d["prace"])
    assert v["vypocet"]["vazniky"] == 1 and v["vypocet"]["krok_bm"] == 0
    assert next(r for r in v["polozky"] if r["kod"] == "V01")["mnozstvi"] > 0
    assert v["vystup"]["konstrukce_vypocet"] == "Příhradové vazníky"
