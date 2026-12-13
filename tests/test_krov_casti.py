"""Krov z více částí střechy: každý řádek kalkulace = součet stejných řádků částí počítaných samostatně
(samostatná střecha = ověřená shoda s maticí), kromě položek za celý objekt (zaměření, PD, statika, příprava výroby,
prostupy technologií, doprava paušálem, nájezd a diety čety, obal paušál, jeřáb). Stejná část dvakrát = dvojnásobek.
Počet náhodných střech: WFK_KOMBINACE (výchozí 150), semínko WFK_SEMINKO.
"""
import collections
import json
import os
import random
from pathlib import Path

import pytest

from app.engine import produkty
from app.engine.krov_parametry import CAST_KLICE, PARAMETRY

PRIPAD = json.loads((Path(__file__).parent / "data" / "krov_owf_26_0058.json").read_text(encoding="utf-8"))
OBJEKT = {"P01", "P02", "P03", "G02", "O10", "R08", "I01", "I02", "I03", "L01", "L02", "L03", "J02", "K01", "M01"}
TVARY = [x for x in PARAMETRY["tvar_strechy"].volby if x != "Plochá"]
KRYTINY = list(PARAMETRY["krytina"].volby)
N = int(os.environ.get("WFK_KOMBINACE", "150"))


def spocitej(v):
    return produkty.engine("krov").spocitej(v, PRIPAD["param"], PRIPAD["cenik"], PRIPAD["prace"])


def zaklad():
    v = {k: h for k, h in PRIPAD["vstupy"].items() if k in PARAMETRY}     # bez dopočtených klíčů šablony
    v.update(montazniku=3.0, najezd_km=500.0, reziva_m3_pd=None)
    return v


def samostatne(v, cast):
    vc = dict(v)
    vc.update({k: cast[k] for k in CAST_KLICE if k in cast})
    if not cast.get("krytina") and cast.get("tvar_strechy") != "Plochá":
        vc["krytina"] = v["krytina"]
    vc["najezd_km"] = 0.0
    return spocitej(vc)


def soucty(vysledky, zaklad_kodu=True):
    s = collections.defaultdict(float)
    for vys in vysledky:
        for p in vys["polozky"]:
            s[p["kod"].split(".")[0] if zaklad_kodu else p["kod"]] += p["naklad"]
    return s


def test_stejna_cast_dvakrat_je_dvojnasobek():
    for tvar in ("Sedlová", "Valbová", "Pultová", "Mansardová"):
        v = {**zaklad(), "tvar_strechy": tvar}
        jedna = {p["kod"]: p["mnozstvi"] for p in spocitej(v)["polozky"]}
        dve = soucty([spocitej({**v, "casti": [{k: v.get(k) for k in CAST_KLICE}]})])
        dve_m = collections.defaultdict(float)
        for p in spocitej({**v, "casti": [{k: v.get(k) for k in CAST_KLICE}]})["polozky"]:
            dve_m[p["kod"].split(".")[0]] += p["mnozstvi"]
        for kod, m in jedna.items():
            if kod in OBJEKT or not m:
                continue
            assert abs(dve_m[kod] - 2 * m) < 0.02 * m + 1e-6, f"{tvar} {kod}: {m} → {dve_m[kod]}"
        assert dve


def test_rozklad_na_samostatne_casti():
    r = random.Random(f"casti{os.environ.get('WFK_SEMINKO', '')}")
    problemy = []
    for i in range(N):
        v = zaklad()
        v.update(tvar_strechy=r.choice(TVARY), sklon_st=float(r.randint(5, 60)), krytina=r.choice(KRYTINY),
                 delka_mm=float(r.randrange(6000, 20000, 100)), sirka_mm=float(r.randrange(5000, 13000, 100)),
                 material=r.choice(PARAMETRY["material"].volby), t_fve=r.choice([0, 1]),
                 zatepleni=r.choice(PARAMETRY["zatepleni"].volby), provedeni=r.choice(PARAMETRY["provedeni"].volby),
                 typ_konstrukce=r.choice(PARAMETRY["typ_konstrukce"].volby))
        for k in ("r_impregnace", "r_bedneni", "r_latovani", "r_folie", "r_izolace", "r_krytina", "r_klempir"):
            v[k] = r.choice([0, 1, 1])
        casti = [{"nazev_casti": f"C{j + 2}", "tvar_strechy": r.choice(TVARY + ["Plochá"]),
                  "delka_mm": float(r.randrange(2000, 12000, 100)), "sirka_mm": float(r.randrange(2000, 9000, 100)),
                  "sklon_st": float(r.randint(3, 55)), "presah_okap_mm": float(r.choice([0, 300, 600])),
                  "presah_stit_mm": float(r.choice([0, 200, 400])), "vikyre_ks": float(r.choice([0, 0, 1])),
                  "stresni_okna_ks": float(r.choice([0, 0, 2])), "komin_ks": float(r.choice([0, 0, 1])),
                  "krytina": r.choice(KRYTINY + [""])} for j in range(r.randint(1, 3))]
        celek = soucty([spocitej({**v, "casti": casti})])
        dily = soucty([samostatne(v, {})] + [samostatne(v, c) for c in casti])
        for kod in set(celek) | set(dily):
            if kod not in OBJEKT and abs(celek[kod] - dily[kod]) > max(1, 0.005 * abs(dily[kod])):
                problemy.append(f"#{i} {kod}: celek {celek[kod]:.0f} × části {dily[kod]:.0f} "
                                f"(hlavní {v['tvar_strechy']} / {v['krytina']}, části "
                                f"{[(c['tvar_strechy'], c['krytina']) for c in casti]}, r_krytina {v['r_krytina']})")
    assert not problemy, f"{len(problemy)} rozdílů\n" + "\n".join(problemy[:30])


@pytest.mark.parametrize("r_krytina", [0, 1])
def test_podklad_podle_krytiny_casti(r_krytina):
    """Podklad (laťování / bednění) se řídí krytinou každé části, i když krytina sama není v dodávce."""
    v = {**zaklad(), "krytina": "Pálená taška", "r_krytina": r_krytina, "r_latovani": 1, "r_bedneni": 1}
    casti = [{"nazev_casti": "Garáž", "tvar_strechy": "Pultová", "delka_mm": 6000.0, "sirka_mm": 4000.0,
              "sklon_st": 8.0, "krytina": "Plechová falcovaná"}]
    d02 = {p["kod"]: p["cenik_id"] for p in spocitej({**v, "casti": casti})["polozky"] if p["kod"].startswith("D02")}
    assert len(d02) == 2 and "chybí" not in d02.values() and len(set(d02.values())) == 2
