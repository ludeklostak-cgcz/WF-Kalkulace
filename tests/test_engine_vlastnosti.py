"""Vlastnosti výpočtů všech 8 výrobků na náhodných kombinacích parametrů (ceník a pracnost z testovacích matic).

Pro každou kombinaci: výpočet nespadne, čísla jsou konečná a nezáporná (nesmyslné vstupy → kontrola), řádky →
sekce → souhrn → nabídka sedí na korunu, DPH podle montáže, cena nepod náklady, stejný vstup = stejný výsledek.
Navíc: hlavní rozměr ↑ → náklady neklesnou (cena může klesnout jen vlivem křivky minimálního zisku malých zakázek,
viz test_min_zisk_*). Výjimky: výpočet s kontrolou statiky / geometrie a skok počtu sloupů u carportu a pergoly
(víc sloupů = kratší, levnější nosníky) a šířka zalomeného schodiště (širší rameno ubere délku chodu v otvoru) či šířka carportu se skladem dané plochy. Počet kombinací: WFK_KOMBINACE (výchozí 60 na výrobek).
"""
import json
import math
import os
import random
from pathlib import Path

import pytest

from app.engine import produkty

DATA = Path(__file__).parent / "data"
SOUBORY = {"krov": "krov_owf_26_0058.json", "carport": "carport_owf_26_0061.json", "pergola": "pergola_sablona_v11.json",
           "schodiste": "schodiste_sablona_v1.json", "dvere": "dvere_sablona_v1.json", "stoly": "stoly_sablona_v1.json",
           "postele": "postele_sablona_v1.json", "akustika": "akustika_sablona_v1.json"}
N = int(os.environ.get("WFK_KOMBINACE", "60"))
# hlavní rozměry: zvětšení nesmí cenu snížit
ROZMER = {"krov": ["delka_mm", "sirka_mm"], "carport": ["delka_mm", "sirka_mm"], "pergola": ["delka_mm", "sirka_mm"],
          "schodiste": ["vyska_mm", "sirka_mm"], "dvere": ["sirka_mm", "vyska_mm", "pocet_ks"],
          "stoly": ["delka_mm", "pocet_stolu"], "postele": ["pocet_ks"],
          "akustika": ["sirka_steny_mm", "vyska_steny_mm", "pocet_sten"]}


def pripad(produkt):
    return json.loads((DATA / SOUBORY[produkt]).read_text(encoding="utf-8"))


def nahodne_vstupy(produkt, r, zaklad):
    """Náhodná kombinace: volby z definice (i prázdné), čísla 0,3–3× vzoru, ano/ne, části prázdné."""
    definice = produkty.definice(produkt).PARAMETRY
    v = {k: h for k, h in zaklad.items() if k in definice}     # dopočtené klíče šablony by zamkly volbu klienta
    for klic, par in definice.items():
        if r.random() < 0.15:
            v[klic] = "" if par.typ != "cislo" else None
            continue
        if par.typ == "volba" and par.volby:
            v[klic] = r.choice(par.volby)
        elif par.typ == "anone":
            v[klic] = r.choice([0, 1])
        elif par.typ == "cislo":
            z = zaklad.get(klic)
            z = z if isinstance(z, (int, float)) and z > 0 else (1000 if klic.endswith("_mm") else 2)
            h = z * r.choice([0.3, 0.5, 0.8, 1, 1.2, 1.5, 2, 3])
            v[klic] = float(round(h)) if h >= 5 else float(round(h, 1))
    return v


def spocitej(produkt, vstupy, c):
    return produkty.engine(produkt).spocitej(vstupy, c["param"], c["cenik"], c["prace"])


def vady(produkt, v, vys):
    """Seznam porušených vlastností jednoho výsledku."""
    chyby = []
    if vys["souhrn"].get("zaporne") and "záporné množství" not in vys["vystup"].get("kontrola_duvod", ""):
        chyby.append("záporné množství bez kontroly")
    for p in vys["polozky"]:
        for k in ("mnozstvi", "cena", "naklad"):
            x = p[k]
            if x is None or not math.isfinite(x) or x < -1e-6:
                chyby.append(f"řádek {p['kod']} {k}={x}")
    for s, d in vys["sekce"].items():
        souc = sum(p["naklad"] for p in vys["polozky"] if p["sekce"] == s)
        if abs(souc - d["naklad"]) > 0.01:
            chyby.append(f"sekce {s}: řádky {souc} × sekce {d['naklad']}")
        if abs(d["naklad"] * d["koef"] - d["cena"]) > 0.01:
            chyby.append(f"sekce {s}: náklad × koef ≠ cena")
    s = vys["souhrn"]
    if abs(sum(d["naklad"] for d in vys["sekce"].values()) - s["naklady"]) > 0.01:
        chyby.append("souhrn nákladů nesedí")
    out = vys["vystup"]
    cena = out["cena_bez_dph"]
    nab = sum(x["cena"] for x in vys["nabidka"] if x["zahrnout"])
    if abs(nab - cena) > 0.5:
        chyby.append(f"nabídka {nab} × cena {cena}")
    if not math.isfinite(cena) or cena < 0:
        chyby.append(f"cena {cena}")
    if cena > 0 and cena + 1 < s["naklady"]:
        chyby.append(f"cena {cena:.0f} pod náklady {s['naklady']:.0f}")
    if out.get("dph_sazba") not in (12.0, 21.0, 12, 21):
        chyby.append(f"DPH {out.get('dph_sazba')}")
    if any(x["cena"] < -0.5 for x in vys["nabidka"]):
        chyby.append("záporná položka nabídky")
    if s.get("chybi_ceny"):
        chyby.append("chybí ceny: " + ", ".join(p["kod"] for p in vys["polozky"] if p["cenik_id"] == "chybí"))
    return chyby


KONTROLY_VYJIMKY = ("statik", "nevyhov", "hloubka stupně", "záporné množství", "chybí rozměr", "výška stupně",
                    "geometri")


def _vyjimka(a, b):
    """Pokles nákladů je vysvětlitelný: kontrola statiky/geometrie, nebo jiný počet sloupů, vaznic či BSH nosníků (kratší rozpětí = levnější průřezy)."""
    for x in (a, b):
        if any(t in x["vystup"].get("kontrola_duvod", "").lower() for t in KONTROLY_VYJIMKY):
            return True
    return any(a["vypocet"].get(k) is not None and a["vypocet"].get(k) != b["vypocet"].get(k)
               for k in ("sloupy", "n_L", "n_W", "str_ks", "nvaz", "bsh_ks"))


@pytest.mark.parametrize("produkt", list(SOUBORY))
def test_vlastnosti_vypoctu(produkt):
    c = pripad(produkt)
    r = random.Random(f"vl-{produkt}{os.environ.get('WFK_SEMINKO', '')}")
    problemy = []
    for i in range(N):
        v = nahodne_vstupy(produkt, r, c["vstupy"])
        try:
            vys = spocitej(produkt, v, c)
        except Exception as e:  # noqa: BLE001
            problemy.append(f"#{i} výjimka {type(e).__name__}: {e} | {v}")
            continue
        problemy += [f"#{i} {x}" for x in vady(produkt, v, vys)]
        if spocitej(produkt, v, c)["vystup"]["cena_bez_dph"] != vys["vystup"]["cena_bez_dph"]:
            problemy.append(f"#{i} stejný vstup, jiná cena")
        for klic in ROZMER[produkt]:
            h = v.get(klic)
            if isinstance(h, (int, float)) and h > 0:
                vys2 = spocitej(produkt, {**v, klic: h * 1.25}, c)
                zalomene = (produkt == "schodiste" and klic == "sirka_mm" and not str(v.get("tvar") or "Přímé").startswith("Přím")
                            # sklad o dané ploše: užší carport = hlubší sklad = víc stěn
                            or produkt == "carport" and klic == "sirka_mm" and vys["vypocet"].get("sklad") == 1)
                if vys2["souhrn"]["naklady"] + 1 < vys["souhrn"]["naklady"] and not (_vyjimka(vys, vys2) or zalomene):
                    problemy.append(f"#{i} {klic} {h}→{h * 1.25}: náklady {vys['souhrn']['naklady']:.0f} → "
                                    f"{vys2['souhrn']['naklady']:.0f}")
    assert not problemy, f"{produkt}: {len(problemy)} problémů\n" + "\n".join(problemy[:30])
