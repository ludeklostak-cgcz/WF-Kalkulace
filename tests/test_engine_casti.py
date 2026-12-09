"""Střecha po částech: součet částí, globální veličiny za celou střechu a dělení krytin."""
import json
import math
from pathlib import Path

import pytest

from app.engine import krov
from app.engine.krov_parametry import CAST_KLICE

DATA = json.loads((Path(__file__).parent / "data" / "krov_owf_26_0058.json").read_text(encoding="utf-8"))


def vstupy(**zmeny):
    v = dict(DATA["vstupy"])
    for k in ("reziva_m3_pd", "najezd_km"):                   # ať se počítají z celé střechy
        v.pop(k, None)
    v.update(zmeny)
    return v


def spocitej(v):
    return krov.spocitej(v, DATA["param"], DATA["cenik"], DATA["prace"])


def radky(vysledek):
    return {r["kod"]: r for r in vysledek["polozky"]}


@pytest.fixture
def jedna():
    return spocitej(vstupy())


def test_bez_casti_je_vysledek_stejny(jedna):
    s_prazdnymi = spocitej(vstupy(casti=[]))
    assert s_prazdnymi["vystup"]["cena_bez_dph"] == jedna["vystup"]["cena_bez_dph"]
    assert "casti" not in jedna["vypocet"]
    assert jedna["vystup"]["casti_strechy"] == 1


def test_dve_stejne_casti_se_sectou(jedna):
    v = vstupy()
    kopie = {k: v[k] for k in CAST_KLICE if k in v}
    dve = spocitej(vstupy(casti=[dict(kopie, nazev_casti="Zrcadlo")]))
    x1, x2 = jedna["vypocet"], dve["vypocet"]
    for k in ("plocha_st", "krytina_m2", "kontralate_bm", "m3_celkem", "krok_ks", "okap_bm", "h_krov", "zlab_bm"):
        assert x2[k] == pytest.approx(2 * x1[k]), k
    # prostupy pro technologie a příprava výroby jen jednou
    assert x2["prostupy_ks"] == x1["prostupy_ks"]
    r1, r2 = radky(jedna), radky(dve)
    assert r2["G02"]["mnozstvi"] == r1["G02"]["mnozstvi"]
    assert r2["P01"]["mnozstvi"] == r1["P01"]["mnozstvi"]
    # stejná krytina → jeden řádek
    assert "D04.2" not in r2
    assert r2["D04"]["mnozstvi"] == pytest.approx(2 * r1["D04"]["mnozstvi"])
    # dny montáže z hodin celé střechy (ne součet zaokrouhlených dnů částí)
    den = x2["osob"] * DATA["prace"]["hod_den"]
    assert x2["dny_krov"] == math.ceil(round((x2["h_krov"] + x2["h_podbiti"] + x2["h_vikyre"] + x2["h_vymeny"]
                                              + x2["h_demontaz"]) / den, 9))
    assert [c["nazev"] for c in x2["casti"]] == ["Hlavní střecha", "Zrcadlo"]
    assert dve["vystup"]["casti_strechy"] == 2
    assert "Střecha z 2 částí" in dve["nabidka"][3]["popis"]
    assert dve["vystup"]["cena_bez_dph"] > jedna["vystup"]["cena_bez_dph"] * 1.5


def test_plocha_cast_s_epdm(jedna):
    garaz = {"nazev_casti": "Garáž", "tvar_strechy": "Plochá", "delka_mm": 6000, "sirka_mm": 4000,
             "krytina": "EPDM / plochá fólie"}
    vys = spocitej(vstupy(casti=[garaz]))
    x, r = vys["vypocet"], radky(vys)
    g = x["casti"][1]
    assert g["tvar"] == "Plochá" and g["krytina"] == "EPDM / plochá fólie" and g["sklon"] == 3
    # plochá část bez kontralatí a pojistné fólie
    assert x["kontralate_bm"] == pytest.approx(jedna["vypocet"]["kontralate_bm"])
    assert x["folie_m2"] == pytest.approx(jedna["vypocet"]["folie_m2"])
    # krytina a podklad rozdělené podle části
    assert r["D04"]["cenik_id"] == radky(jedna)["D04"]["cenik_id"]
    assert r["D04"]["mnozstvi"] == pytest.approx(radky(jedna)["D04"]["mnozstvi"])
    assert r["D04.2"]["cenik_id"] == "KR-010" and r["D04.2"]["mnozstvi"] == pytest.approx(g["krytina_m2"])
    assert r["D02.2"]["cenik_id"] == "KR-110"
    assert "Garáž" in r["D04.2"]["nazev"]
    assert "EPDM / plochá fólie" in vys["nabidka"][7]["popis"]


def test_rezivo_z_pd_plati_pro_celou_strechu():
    garaz = {"tvar_strechy": "Plochá", "delka_mm": 6000, "sirka_mm": 4000}
    vys = spocitej(vstupy(casti=[garaz], reziva_m3_pd=20.0))
    assert vys["vypocet"]["m3_celkem"] == pytest.approx(20.0)
    a = sum(r["mnozstvi"] for r in vys["polozky"] if r["sekce"] == "A" and r["kod"] != "A07")
    assert a == pytest.approx(20.0)


def test_korekce_rozdeleneho_radku():
    garaz = {"tvar_strechy": "Plochá", "delka_mm": 6000, "sirka_mm": 4000, "krytina": "EPDM / plochá fólie"}
    vys = krov.spocitej(vstupy(casti=[garaz]), DATA["param"], DATA["cenik"], DATA["prace"],
                        korekce={"D04.2": {"cena": 900}})
    r = radky(vys)["D04.2"]
    assert r["cena"] == 900 and r["rucne"]


def test_cast_bez_krytiny_ma_krytinu_hlavni_strechy(jedna):
    pristavek = {"nazev_casti": "Přístavek", "tvar_strechy": "Pultová", "delka_mm": 5000, "sirka_mm": 3000}
    vys = spocitej(vstupy(casti=[pristavek]))
    assert vys["vypocet"]["casti"][1]["krytina"] == "Pálená taška"
    assert "D04.2" not in radky(vys)


def test_chybejici_rozmery_casti_jdou_do_kontroly():
    vys = spocitej(vstupy(casti=[{"nazev_casti": "Přístavek", "tvar_strechy": "Pultová"}]))
    assert "chybí rozměry části Přístavek" in vys["vystup"]["kontrola_duvod"]


def test_vypnute_hambalky(jedna):
    vys = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"], korekce={"A04": {"vypnuto": True}})
    r1, r2 = radky(jedna), radky(vys)
    assert r1["A04"]["naklad"] > 0 and r2["A04"]["naklad"] == 0 and r2["A04"]["zahrnout"] is False
    assert r2["A04"]["mnozstvi"] == r1["A04"]["mnozstvi"]                      # množství zůstává vidět
    m3_hamb = r1["A04"]["mnozstvi"]
    assert vys["vypocet"]["m3_celkem"] == pytest.approx(jedna["vypocet"]["m3_celkem"] - m3_hamb)
    # navazující řádky z objemu řeziva klesnou, svorníky hambalků zmizí
    for kod in ("G01", "J01"):
        assert r2[kod]["mnozstvi"] < r1[kod]["mnozstvi"], kod
    assert r2["B04"]["mnozstvi"] < r1["B04"]["mnozstvi"]
    assert "hambalky" in jedna["nabidka"][3]["popis"] and "hambalky" not in vys["nabidka"][3]["popis"]
    assert vys["vystup"]["cena_bez_dph"] < jedna["vystup"]["cena_bez_dph"]
    # ostatní řádky beze změny
    assert r2["A01"]["naklad"] == r1["A01"]["naklad"] and r2["D04"]["naklad"] == r1["D04"]["naklad"]


def test_vypnuta_krytina_zmizi_z_textu(jedna):
    vys = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"],
                        korekce={"D04": {"vypnuto": True}, "R03": {"vypnuto": True}})
    assert "krytina Pálená" in jedna["nabidka"][7]["popis"] and "krytina Pálená" not in vys["nabidka"][7]["popis"]
    assert "pokládka krytiny" not in vys["nabidka"][11]["popis"]
    assert radky(vys)["D04"]["naklad"] == 0 and radky(vys)["R03"]["naklad"] == 0


def test_plocha_cast_bez_krytiny_nema_krytinu(jedna):
    garaz = {"nazev_casti": "Garáž", "tvar_strechy": "Plochá", "delka_mm": 6000, "sirka_mm": 4000}
    vys = spocitej(vstupy(casti=[garaz]))
    assert vys["vypocet"]["casti"][1]["krytina"] == "" and "D04.2" not in radky(vys)
    assert radky(vys)["D04"]["mnozstvi"] == pytest.approx(radky(jedna)["D04"]["mnozstvi"])


def test_krytina_mimo_rozsah_se_v_souhrnu_neukazuje():
    vys = spocitej(vstupy(r_krytina=0, casti=[{"nazev_casti": "Západ", "tvar_strechy": "Pultová",
                                                "delka_mm": 5000, "sirka_mm": 3000,
                                                "krytina": "Plechová falcovaná"}]))
    assert [c["krytina"] for c in vys["vypocet"]["casti"]] == ["", ""]
    assert not any(c["krytina_v_dodavce"] for c in vys["vypocet"]["casti"])
    assert all(r["naklad"] == 0 for r in vys["polozky"] if r["kod"].startswith(("D04", "D05", "R03")))


def test_bez_montazniku_cela_strecha():
    vys = spocitej(vstupy(montazniku=None, casti=[{"tvar_strechy": "Plochá", "delka_mm": 6000, "sirka_mm": 4000}]))
    assert vys["vypocet"]["mont_h"] == 0 and vys["vypocet"]["osob"] == 0
    assert vys["vystup"]["kontrola_duvod"].count("počet montážníků nevyplněn") == 1


def test_text_nabidky_jen_ze_zahrnutych_radku(jedna):
    assert "kleštinami" in jedna["nabidka"][3]["popis"] and "pozednice" in jedna["nabidka"][3]["popis"]
    vys = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"],
                        korekce={"A03": {"vypnuto": True}, "A02": {"vypnuto": True}})
    t = vys["nabidka"][3]["popis"]
    assert "kleštinami" not in t and "vaznice" not in t and "pozednice" not in t and "krokve" in t


def test_rucni_text_se_po_zmene_obsahu_prepise(jedna):
    auto = jedna["nabidka"][3]["popis_auto"]
    nab = {4: {"popis": "Krov dle PD vč. hambalků.", "popis_zaklad": auto}}
    beze_zmeny = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"], nabidka_korekce=nab)
    assert beze_zmeny["nabidka"][3]["popis"] == "Krov dle PD vč. hambalků."
    assert beze_zmeny["nabidka"][3]["popis_zastaraly"] is None
    vypnute = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"], nabidka_korekce=nab,
                            korekce={"A04": {"vypnuto": True}})
    r = vypnute["nabidka"][3]
    assert r["popis"] == r["popis_auto"] and "hambalky" not in r["popis"]
    assert r["popis_zastaraly"] == "Krov dle PD vč. hambalků."
    # starší ruční text bez základu (import z matice) zůstává
    stary = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"],
                          nabidka_korekce={4: {"popis": "Text z matice."}}, korekce={"A04": {"vypnuto": True}})
    assert stary["nabidka"][3]["popis"] == "Text z matice."


def test_a03_rozdeleny_na_ctyri_radky(jedna):
    r = radky(jedna)
    assert [r[k]["nazev"] for k in ("A03", "A08", "A09", "A10")] == ["Střední vaznice", "Sloupky", "Kleštiny", "Pásky"]
    x = jedna["vypocet"]
    assert r["A09"]["mnozstvi"] == pytest.approx(x["m3_klest"] * x["k_zatizeni"] * x["sk"])
    poradi = [p["kod"] for p in jedna["polozky"]]
    assert poradi.index("A08") == poradi.index("A03") + 1
    # jen kleštiny vypnuté
    vys = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"], korekce={"A09": {"vypnuto": True}})
    t = vys["nabidka"][3]["popis"]
    assert "střední vaznice se sloupky a pásky" in t and "kleštin" not in t
    assert vys["vypocet"]["m3_celkem"] == pytest.approx(x["m3_celkem"] - r["A09"]["mnozstvi"])
    # vaznice vypnuté, zbytek ano
    vys = krov.spocitej(vstupy(), DATA["param"], DATA["cenik"], DATA["prace"], korekce={"A03": {"vypnuto": True},
                                                                                        "A08": {}})
    assert "sloupky, kleštiny, pásky" in vys["nabidka"][3]["popis"] and "vaznice" not in vys["nabidka"][3]["popis"]


def test_prevod_starych_korekci_a03():
    k = krov.prevod_korekci({"A03": {"vypnuto": True, "duvod": "bez vaznic"}})
    assert all(k[c] == {"vypnuto": True, "duvod": "bez vaznic"} for c in ("A08", "A09", "A10"))
    k = krov.prevod_korekci({"A03": {"mnozstvi": 2.18, "cena": 18396.0}})
    assert k["A03"]["nazev"] == krov.A03_PUVODNI and all(k[c]["mnozstvi"] == 0 for c in ("A08", "A09", "A10"))
    k = krov.prevod_korekci({"A03": {"cena": 17000}})
    assert all(k[c]["cena"] == 17000 for c in ("A08", "A09", "A10"))
    nove = {"A03": {"vypnuto": True}, "A09": {"mnozstvi": 1}}
    assert krov.prevod_korekci(nove) == nove                         # už rozdělené se nemění
