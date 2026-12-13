"""Rozdílový test: stejné vstupy → původní matice (přepočet v LibreOffice) × engine aplikace.

    python nastaveni/rozdil_matice.py PRODUKT MATICE.xlsx DATA.json POCET [semínko]

Proměnné: GEN=realny (realistická zadání) / krov_mrizka / krov_realny / krov_krytiny, NULOVAT=pole,… (pole, která
matice nezná), LO_PROF=file:///… (vlastní profil LibreOffice pro souběžné běhy), TAG (přípona souboru s rozdíly).
Porovnává cenu, náklad každého řádku Kalkulace a cenu i text každé položky Nabídky (čísla v textu se smí lišit
o jednotku posledního desetinného místa – zaokrouhlení 0,5). Potřebuje LibreOffice (soffice) a profil s
OOXMLRecalcMode = 0 (vždy přepočítat). Rozdíly uloží do rozdily_<produkt><TAG>.json v aktuální složce.

DATA.json = výstup nastaveni/test_z_matice_pc.py z téže matice (ceník, pracnost, parametry). Vstupy matice
(Vstupy!C) se přepíšou připravenými vstupy enginu, matice se přepočítá a porovná se cena a náklad každého řádku.
"""
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN))
sys.path.insert(0, str(KOREN / "tests"))
from app.engine import produkty  # noqa: E402
from test_engine_vlastnosti import nahodne_vstupy  # noqa: E402

import os as _os
PROFIL = _os.environ.get("LO_PROF", "file:///tmp/lo_prof")

# Záměrné odchylky aplikace od matice (prázdný počet montážníků = bez práce na stavbě, prázdná krytina /
# povrch / materiál = nepočítá se, s kontrolou). Pro srovnání výpočtu se tato pole doplní hodnotou ze šablony.
ZAMERNE = ("montazniku", "najezd_km", "krytina", "povrch", "material", "povrchova_uprava", "material_konstrukce",
           "drevina", "material_stupnu")
NEURCENO = (None, "", "Zatím nevím", 0, 0.0)


def jen_parametry(produkt, v):
    """Jen vstupy, které aplikace skutečně posílá (parametry poptávky) – dopočtené klíče šablony (krytina_klic,
    material_klic, drevo_klic, fve …) by jinak zamkly volbu klienta."""
    par = produkty.definice(produkt).PARAMETRY
    return {k: h for k, h in v.items() if k in par or k == "casti"}


def bez_zamernych(v, sablona):
    v = dict(v)
    import os
    for k in filter(None, os.environ.get("NULOVAT", "").split(",")):
        v[k] = 0          # pole, která starší verze matice nezná (např. blok AI u carportu 0061)
    for k in ZAMERNE:
        if k in sablona and v.get(k) in NEURCENO and sablona.get(k) not in NEURCENO:
            v[k] = sablona[k]
    if v.get("tvar_strechy") == "Plochá" and "krytina_klic" in sablona:
        v["tvar_strechy"] = sablona["tvar_strechy"]   # krov: aplikace počítá plochou jako pult (matice jako sedlovou)
    return v


def krov_realny(r, zaklad, i):
    """Krov: realistické náhodné zadání (rozměry RD až hala, sklon 5–60°, všechny volby)."""
    from app.engine import produkty as pr
    par = pr.definice("krov").PARAMETRY
    v = dict(zaklad)
    for k, p in par.items():
        if p.typ == "volba" and p.volby:
            v[k] = r.choice(p.volby)
        elif p.typ == "anone":
            v[k] = r.choice([0, 1])
    v["tvar_strechy"] = r.choice([x for x in par["tvar_strechy"].volby if x != "Plochá"])
    v["r_konstrukce"] = 1 if r.random() < 0.9 else 0
    v.update(delka_mm=float(r.randrange(5000, 25001, 50)), sirka_mm=float(r.randrange(4000, 14001, 50)),
             sklon_st=float(r.randint(5, 60)), presah_okap_mm=float(r.choice([0, 300, 500, 700, 900])),
             presah_stit_mm=float(r.choice([0, 200, 400, 600])), zed_mm=float(r.choice([300, 400, 450, 500])),
             nadezdivka_mm=float(r.choice([0, 400, 800, 1200, 1500])), vikyre_ks=float(r.choice([0, 0, 1, 2, 3])),
             stresni_okna_ks=float(r.choice([0, 0, 2, 4, 8])), komin_ks=float(r.choice([0, 1, 2])),
             roztec_mm=r.choice([None, 600.0, 800.0, 900.0, 1000.0, 1200.0]),
             reziva_m3_pd=r.choice([None, None, float(r.randint(3, 40))]), montazniku=float(r.randint(2, 5)),
             vzdalenost_km=float(r.randint(5, 300)), najezd_km=r.choice([None, float(r.randint(50, 2000))]))
    return v


def krov_mrizka(r, zaklad, i):
    """Krov: systematická mřížka tvar × materiál × sklon, ostatní volby cyklicky."""
    from app.engine import produkty as pr
    par = pr.definice("krov").PARAMETRY
    tvary = [x for x in par["tvar_strechy"].volby if x != "Plochá"]
    mat, sklony = par["material"].volby, [8, 15, 25, 35, 45, 55]
    j = i - 1
    v = dict(zaklad)
    v["tvar_strechy"] = tvary[j % len(tvary)]
    v["material"] = mat[(j // len(tvary)) % len(mat)]
    v["sklon_st"] = float(sklony[(j // (len(tvary) * len(mat))) % len(sklony)])
    for n, k in enumerate(("krytina", "typ_konstrukce", "zatepleni", "provedeni", "vyuziti", "typ_stavby",
                           "projektova_dok")):
        v[k] = par[k].volby[(j * (n + 3) + n) % len(par[k].volby)]
    rozmery = [(12000, 9000), (8000, 6000), (18000, 11000), (10500, 7500), (22000, 13000)]
    v["delka_mm"], v["sirka_mm"] = map(float, rozmery[j % len(rozmery)])
    for n, k in enumerate(("r_impregnace", "r_bedneni", "r_latovani", "r_folie", "r_izolace", "r_krytina", "r_klempir",
                           "t_fve", "t_solar", "t_tc", "t_klima", "ubytovani", "ai_leseni", "ai_demontaz")):
        v[k] = (j >> (n % 7)) & 1 if n < 7 else (j + n) % 3 == 0
    v["r_konstrukce"], v["r_montaz"] = 1, 1
    return v


def krov_krytiny(r, zaklad, i):
    """Krov: každá krytina × každý tvar × rozsah (krytina v dodávce / jen podklad / jen konstrukce)."""
    from app.engine import produkty as pr
    par = pr.definice("krov").PARAMETRY
    tvary = [x for x in par["tvar_strechy"].volby if x != "Plochá"]
    kryt = list(par["krytina"].volby)
    j = i - 1
    v = dict(zaklad)
    v["krytina"] = kryt[j % len(kryt)]
    v["tvar_strechy"] = tvary[(j // len(kryt)) % len(tvary)]
    rozsah = (j // (len(kryt) * len(tvary))) % 3
    v.update(r_krytina=1 if rozsah == 0 else 0, r_latovani=1 if rozsah < 2 else 0, r_folie=1 if rozsah < 2 else 0,
             r_bedneni=1 if rozsah < 2 else 0, r_klempir=1 if rozsah == 0 else 0,
             sklon_st=float([12, 22, 30, 38, 45, 52][j % 6]), material=par["material"].volby[j % 4])
    return v


ROZSAHY = {   # realistické rozsahy čísel: (min, max, krok, pravděpodobnost nuly/prázdna)
    "carport": {"delka_mm": (4000, 12000, 50, 0), "sirka_mm": (2800, 9000, 50, 0), "vyska_mm": (2100, 2800, 50, 0),
                "pocet_sloupu": (4, 8, 1, .7), "sklad_m2": (4, 12, 1, .7), "sklon_st": (3, 35, 1, 0),
                "fve_kwp": (3, 10, 1, .7), "montazniku": (2, 4, 1, 0), "vzdalenost_km": (10, 300, 5, 0),
                "najezd_km": (50, 1500, 10, .2), "ai_svah_cm": (10, 60, 5, .7)},
    "pergola": {"delka_mm": (3000, 9000, 50, 0), "sirka_mm": (2500, 5000, 50, 0), "vyska_mm": (2200, 3000, 50, 0),
                "pocet_sloupu": (4, 8, 1, .7), "sklon_st": (3, 25, 1, 0), "montazniku": (2, 3, 1, 0),
                "vzdalenost_km": (10, 300, 5, 0), "najezd_km": (50, 1500, 10, .2), "ai_svah_cm": (10, 60, 5, .7)},
    "schodiste": {"vyska_mm": (2400, 3300, 10, 0), "sirka_mm": (700, 1200, 10, 0), "delka_mm": (2500, 4500, 10, 0),
                  "delka2_mm": (1000, 3000, 10, .3), "otvor_sirka": (800, 1300, 10, .2),
                  "otvor_delka": (2000, 4000, 10, .2), "pocet_ks": (1, 2, 1, 0), "tl_bocnice_mm": (40, 60, 5, .7),
                  "tl_podstupnice_mm": (18, 25, 1, .7), "zabradli_patro": (1000, 4000, 100, .3),
                  "vzdalenost_km": (10, 300, 5, 0)},
    "dvere": {"sirka_mm": (700, 1200, 10, 0), "vyska_mm": (1970, 2400, 10, 0), "zed_mm": (100, 450, 10, 0),
              "svetlik_mm": (300, 500, 10, .7), "nadsvetlik_mm": (300, 600, 10, .7), "pocet_ks": (1, 8, 1, 0),
              "tl_kridla_mm": (40, 80, 5, .7), "vzdalenost_km": (10, 300, 5, 0)},
    "stoly": {"delka_mm": (800, 3500, 50, 0), "sirka_mm": (600, 1200, 50, 0), "pocet_stolu": (1, 10, 1, 0),
              "delka_lav_mm": (1000, 3000, 50, .4), "hloubka_mm": (300, 450, 10, .4), "pocet_lavic": (1, 6, 1, .3),
              "vzdalenost_km": (10, 300, 5, 0)},
    "postele": {"pocet_ks": (1, 4, 1, 0), "sirka_jina": (800, 2200, 50, .5), "delka_jina": (1800, 2300, 50, .5),
                "vyska_vlastni": (250, 700, 10, .5), "strop_mm": (2200, 3200, 50, .4), "vzdalenost_km": (10, 300, 5, 0)},
    "akustika": {"sirka_steny_mm": (1000, 15000, 50, 0), "vyska_steny_mm": (2200, 5000, 50, 0),
                 "pocet_sten": (1, 4, 1, 0), "svetla_vyska_mm": (2400, 6000, 50, 0),
                 "delka_stropu_mm": (2000, 15000, 50, .5), "sirka_stropu_mm": (2000, 10000, 50, .5),
                 "prostupy": (0, 10, 1, 0), "vzdalenost_km": (10, 300, 5, 0)},
}


def realny(produkt):
    """Realistické zadání: každá volba náhodně ze všech možností (5 % prázdná), čísla v reálných rozsazích."""
    def gen(r, zaklad, i):
        from app.engine import produkty as pr
        par = pr.definice(produkt).PARAMETRY
        v = dict(zaklad)
        for k, p in par.items():
            if p.typ == "volba" and p.volby:
                v[k] = "" if r.random() < 0.05 else r.choice(p.volby)
            elif p.typ == "anone":
                v[k] = r.choice([0, 1])
        for k, (a, b, krok, nula) in ROZSAHY[produkt].items():
            v[k] = None if r.random() < nula else float(r.randrange(a, b + 1, krok))
        if produkt == "carport" and v.get("vyska_mm"):
            v["vyska_celkova_mm"] = v["vyska_mm"] + float(r.randrange(100, 900, 50))
        return v
    return gen


GENERATORY = {"krov_realny": krov_realny, "krov_mrizka": krov_mrizka, "krov_krytiny": krov_krytiny}


def radky_vstupu(ws):
    return {ws.cell(r, 1).value: r for r in range(5, 120) if isinstance(ws.cell(r, 1).value, str)}


def prepocitej(soubory, cil):
    subprocess.run(["soffice", f"-env:UserInstallation={PROFIL}", "--headless", "--calc", "--convert-to", "xlsx",
                    "--outdir", str(cil)] + [str(s) for s in soubory], check=True, capture_output=True, timeout=1800)


def _text(t):
    """Text položky nabídky bez rozdílu v desetinné čárce (LibreOffice FIXED() v anglickém prostředí dává tečku)."""
    import re
    return re.sub(r"(\d),(\d)", r"\1.\2", " ".join(str(t or "").split()))


def _texty_shodne(a, b):
    """Shoda textů; čísla se smí lišit o jednotku posledního místa (zaokrouhlení 0,5 – LibreOffice × aplikace)."""
    import re
    a, b = str(a or ""), str(b or "")
    if a == b:
        return True
    ca, cb = re.split(r"\d+(?:\.\d+)?", a), re.split(r"\d+(?:\.\d+)?", b)
    na, nb = re.findall(r"\d+(?:\.\d+)?", a), re.findall(r"\d+(?:\.\d+)?", b)
    if ca != cb or len(na) != len(nb):
        return False
    for x, y in zip(na, nb):
        des = len(x.split(".")[1]) if "." in x else 0
        if des == 0 and x != y:                 # celá čísla (počty kusů…) se musí shodovat přesně
            return False
        if abs(float(x) - float(y)) > 10 ** -des + 1e-9:
            return False
    return True


def vysledek_matice(cesta):
    wb = openpyxl.load_workbook(cesta, data_only=True)
    celkem = None
    for r in range(5, 30):
        if wb["Nabídka"].cell(r, 2).value == "CELKEM BEZ DPH":
            celkem = wb["Nabídka"].cell(r, 6).value
    radky = {}
    nb = wb["Nabídka"]
    for r in range(5, 40):
        c = nb.cell(r, 1).value
        if isinstance(c, (int, float)) and nb.cell(r, 2).value:
            jm = _text(nb.cell(r, 2).value)
            radky[f"N:{jm}"] = nb.cell(r, 6).value if isinstance(nb.cell(r, 6).value, (int, float)) else 0
            radky[f"T:{jm}"] = _text(nb.cell(r, 3).value)
    kv = wb["Kalkulace"]
    for r in range(5, 160):
        kod = kv.cell(r, 1).value
        if isinstance(kod, str) and len(kod) in (3, 4) and kod[1:].isdigit():
            radky[kod] = kv.cell(r, 11).value
    return celkem, radky


def main(produkt, matice, data, pocet, seminko="1"):
    c = json.loads(Path(data).read_text(encoding="utf-8"))
    eng = produkty.engine(produkt)
    r = random.Random(f"rozdil-{produkt}-{seminko}")
    tmp = Path(tempfile.mkdtemp())
    pripady = []
    for i in range(int(pocet) + 1):
        import os
        gen = GENERATORY.get(os.environ.get("GEN", "")) or (realny(produkt) if os.environ.get("GEN") == "realny" else None)
        zaklad = jen_parametry(produkt, c["vstupy"])
        v = (dict(c["vstupy"]) if i == 0 else
             bez_zamernych(gen(r, zaklad, i) if gen else nahodne_vstupy(produkt, r, zaklad), zaklad))
        v = {k: (int(x) if isinstance(x, bool) else x) for k, x in v.items()}
        e = eng.spocitej(v, c["param"], c["cenik"], c["prace"])
        wb = openpyxl.load_workbook(matice)
        ws = wb["Vstupy"]
        rv = radky_vstupu(ws)
        for klic, h in e["vstupy"].items():
            if klic in rv and not klic.startswith("_"):
                ws.cell(rv[klic], 3).value = h if h not in (None, "") else None
        p = tmp / f"p{i:04d}.xlsx"
        wb.save(p)
        pripady.append((i, v, e))
    vyst = tmp / "out"
    vyst.mkdir()
    prepocitej([tmp / f"p{i:04d}.xlsx" for i, _, _ in pripady], vyst)
    shody, rozdily = 0, []
    for i, v, e in pripady:
        celkem, radky = vysledek_matice(vyst / f"p{i:04d}.xlsx")
        cena = e["vystup"]["cena_bez_dph"]
        rr = {p["kod"]: p["naklad"] for p in e["polozky"]}
        if produkt == "krov":      # engine dělí původní A03 na A03 + A08 sloupky + A09 kleštiny + A10 pásky
            rr["A03"] = sum(rr.get(k, 0) for k in ("A03", "A08", "A09", "A10"))
        for x in e["nabidka"]:
            rr[f"N:{_text(x['nazev'])}"] = x["cena"] if x["zahrnout"] else 0
            rr[f"T:{_text(x['nazev'])}"] = _text(x.get("popis_auto") or x.get("popis"))
        odch = {k: (round(rr.get(k, 0), 2), round(m or 0, 2)) for k, m in radky.items()
                if not k.startswith("T:") and isinstance(m, (int, float)) and abs((m or 0) - rr.get(k, 0)) > 0.5}
        odch.update({k: (str(rr.get(k, ""))[:160], str(m)[:160]) for k, m in radky.items()
                     if k.startswith("T:") and m and not _texty_shodne(rr.get(k, ""), m)})
        if celkem is not None and abs(celkem - cena) <= 1 and not odch:
            shody += 1
        else:
            rozdily.append({"i": i, "matice": celkem, "engine": cena, "radky": odch,
                            "vstupy": {k: x for k, x in v.items() if x not in (None, "")}})
    print(f"{produkt}: shoda {shody}/{len(pripady)}")
    Path(f"rozdily_{produkt}{_os.environ.get('TAG', '')}.json").write_text(
        json.dumps(rozdily, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for x in rozdily[:6]:
        print(" ", x["i"], "matice", x["matice"], "engine", x["engine"], list(x["radky"].items())[:6])
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
