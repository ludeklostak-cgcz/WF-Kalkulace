"""Hromadný test příjmu ze všech 8 formulářů WF (snímek skutečných formulářů → generované odpovědi → /api/prijem/tally).

Hlídá, že se žádný údaj z formuláře neztratí, každá volba formuláře je platná volba výpočtu, kalkulace dává rozumnou
cenu a pravidla úplnosti / návodu / zákazníka platí pro všechny kombinace. Počet variant: WFK_VARIANT (výchozí 4 na
režim a výrobek; před vydáním např. WFK_VARIANT=40).
"""
import json
import math
import os
from pathlib import Path

import pytest

from app import cenik, db, mapy, prijem
from app import poptavky as pp
from app.engine import produkty
from app.prijem_stitky import STITKY
from tally_generator import FORMULARE, PODLE_PRODUKTU, nastav, odpoved

DATA = Path(__file__).parent / "data"
SOUBORY = {"krov": "krov_owf_26_0058.json", "carport": "carport_owf_26_0061.json", "pergola": "pergola_sablona_v11.json",
           "schodiste": "schodiste_sablona_v1.json", "dvere": "dvere_sablona_v1.json", "stoly": "stoly_sablona_v1.json",
           "postele": "postele_sablona_v1.json", "akustika": "akustika_sablona_v1.json"}
N = int(os.environ.get("WFK_VARIANT", "4"))
POSUN = int(os.environ.get("WFK_POSUN", "0"))      # jiná semínka náhodných odpovědí (např. WFK_POSUN=5000)
URL = "/api/prijem/tally"
# otázky, které záměrně nejsou parametrem výpočtu (jen popis / informace v poptávce)
NEPARAMETRY = {"pudorys_m2", "pudorys_strechy_m2", "plocha_otvoru_m2", "plocha_desky_m2", "plocha_sten_m2",
               "plocha_stropu_m2", "plocha_celkem_m2", "produkt"}


def nacti_ciselniky():
    zmeny = {}
    for produkt, soubor in SOUBORY.items():
        pripad = json.loads((DATA / soubor).read_text(encoding="utf-8"))
        for cid, c in pripad["cenik"].items():
            z = cenik.normalizuj(cenik.MATERIAL, {"id": cid, "nazev": f"Položka {cid}", "mj": c["mj"] or "ks",
                                                  "cena_nj": c["cena_mj"], "mnozstvi_nj": 1,
                                                  "klic_volby": c["klic_volby"]})
            zmeny.setdefault(("m", cid), cenik.Zmena(cenik.MATERIAL, (cid,), z))
        for i, (klic, h) in enumerate(pripad["prace"].items()):
            z = cenik.normalizuj(cenik.PRACE, {"id": f"PR-{produkt[:3]}-{i:03d}", "klic": klic, "nazev": klic,
                                               "hodnota": h, "produkty": produkt})
            zmeny[("p", z["id"])] = cenik.Zmena(cenik.PRACE, (z["id"],), z)
        for klic, h in pripad["param"].items():
            cislo = isinstance(h, (int, float))
            z = cenik.normalizuj(cenik.PARAMETR, {"produkt": produkt, "klic": klic, "hodnota": h if cislo else None,
                                                  "hodnota_text": None if cislo else h})
            zmeny[("r", produkt, klic)] = cenik.Zmena(cenik.PARAMETR, (produkt, klic), z)
    with db.spojeni() as conn:
        cenik.uloz(conn, "test", list(zmeny.values()), zdroj="test")


puvodni_ares = pp.ares


@pytest.fixture
def prostredi(monkeypatch, admin):
    monkeypatch.setenv("PRIJEM_TOKEN", "k")
    monkeypatch.setenv("GOOGLE_MAPS_KEY", "test")
    monkeypatch.delenv("MAPYCZ_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(mapy, "_dotaz", lambda puvody, cil: {
        "status": "OK", "destination_addresses": [cil],
        "rows": [{"elements": [{"status": "OK", "distance": {"value": 50000 + 1000 * i}}]} for i, _ in enumerate(puvody)]})
    monkeypatch.setattr(pp, "ares", lambda ico: {"nazev": {"27074358": "Dřevo s.r.o.", "28575903": "Comfort group, s.r.o.",
                                                         "25596641": "Stavby Morava a.s."}.get(ico, f"Firma {ico}"),
                                                 "dic": f"CZ{ico}", "adresa": "Brno", "zanikla": False})
    monkeypatch.setattr(prijem, "_stahni", lambda url: b"%PDF-1.4 test")
    nacti_ciselniky()
    admin.puvodni_ares = puvodni_ares
    return admin


def posli(klient, data):
    return klient.post(URL, content=json.dumps(data), headers={"x-wfk-token": "k", "content-type": "application/json"})


def _ocekavane_parametry(produkt, ocek):
    """Vyplněné otázky → {klíč parametru: hodnota, jak ji má aplikace uložit}."""
    definice = produkty.definice(produkt)
    vysledek = {}
    for klic, (stitky, typ) in STITKY[produkt].items():
        par = definice.PARAMETRY.get(klic)
        if par is None:
            continue
        for s in stitky:
            if s in ocek["vyplneno"]:
                h = ocek["vyplneno"][s]
                if typ == "cislo" or par.typ == "cislo":
                    h = prijem._cislo(str(h))
                elif par.typ == "volba":
                    h = prijem.volba_parametru(produkt, par, str(h))[0]
                if h not in ("", None) and typ != "bool" and par.typ != "anone":
                    vysledek[klic] = str(h)
                break
    return vysledek


def zkontroluj(klient, produkt, data, ocek, rezim):
    """Pošle odpověď a vrátí seznam problémů (prázdný = vše v pořádku) a výsledek příjmu."""
    chyby = []
    r = posli(klient, data)
    if r.status_code != 200:
        return [f"HTTP {r.status_code}: {r.text[:300]}"], None
    v = r.json()
    if not v.get("ok") or not str(v.get("cislo", "")).startswith("P-"):
        chyby.append(f"neplatná odpověď {v}")
    poradit = ocek["znalost"].startswith("Ne")
    if poradit != (v["stav"] == "poradit"):
        chyby.append(f"stav {v['stav']} × znalost {ocek['znalost']}")
    if v["stav"] not in ("kompletni", "neuplna", "zamereni", "poradit"):
        chyby.append(f"neznámý stav {v['stav']}")
    if v["poslat_navod"] != (v["stav"] != "kompletni"):
        chyby.append(f"návod {v['poslat_navod']} × stav {v['stav']}")
    if v["stav"] == "kompletni" and v["chybi"]:
        chyby.append(f"úplná, ale chybí {v['chybi']}")
    k = v.get("kalkulace")
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
        par = {x["klic"]: x["hodnota"] for x in conn.execute(
            "SELECT klic, hodnota FROM poptavka_parametr WHERE poptavka_id = %s", (p["id"],))}
        historie = [x["text"] for x in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s",
                                                    (p["id"],))]
    if k:
        if not isinstance(k["cena"], (int, float)) or not math.isfinite(k["cena"]) or k["cena"] <= 0:
            chyby.append(f"kalkulace cena {k['cena']}")
        if "chybí ceny" in (k.get("kontrola") or ""):
            chyby.append(f"chybí ceny v ceníku: {k['kontrola']}")
    elif produkt in produkty.ENGINY and rezim != "okraje":
        duvod = [t for t in historie if t.startswith("Výpočet kalkulace se nepodařil")]
        bez_rozmeru = not all(s in ocek["vyplneno"] for s in ROZMERY.get(produkt, ("-",)))
        if not (bez_rozmeru and duvod and "vyplňte" in duvod[0]):
            chyby.append(f"bez kalkulace: {duvod}")
    # žádný vyplněný technický údaj se nesmí ztratit
    if rezim != "okraje":
        for klic, h in _ocekavane_parametry(produkt, ocek).items():
            if par.get(klic) != h:
                chyby.append(f"parametr {klic}: formulář {h!r} × uloženo {par.get(klic)!r}")
    if any(t.startswith("POZOR – formulář poslal volbu") for t in historie):
        chyby.append("neznámá volba: " + next(t for t in historie if t.startswith("POZOR – formulář poslal volbu")))
    # PSČ z formuláře (je ve formuláři dvakrát) musí být v místě realizace
    if ocek["psc"] not in (p["misto"] or "").replace(" ", ""):
        chyby.append(f"PSČ {ocek['psc']} chybí v místě {p['misto']!r}")
    if ocek.get("termin"):
        d = ocek["termin"].split("-")
        if v["kontakt_termin"] != f"{int(d[2])}. {int(d[1])}. {d[0]}":
            chyby.append(f"termín {v['kontakt_termin']!r}")
    # zákazník
    if ocek["typ"] == "firma" and ocek["ico"] and pp.ico_platne(ocek["ico"]):
        if z["ico"] != ocek["ico"]:
            chyby.append(f"firma s IČO {ocek['ico']} → zákazník {z['nazev']} ({z['ico']})")
    elif ocek["typ"] == "osoba" and z["typ"] != "osoba":
        chyby.append(f"soukromá osoba přiřazena k {z['typ']} {z['nazev']}")
    if ocek["typ"] == "firma" and ocek["ico"] and not pp.ico_platne(ocek["ico"]):
        if "IČO je neplatné" not in v["oznameni_html"]:
            chyby.append("neplatné IČO bez upozornění")
    # oznámení
    html = v["oznameni_html"]
    vstup = json.dumps(data, ensure_ascii=False)
    if v["cislo"] not in html or ocek["email"] not in html or "<script" in html or (
            "None" in html and "None" not in vstup):
        chyby.append("oznámení: chybí číslo / e-mail nebo obsahuje <script / None")
    return chyby, v


REZIMY = ("plna", "cast", "prazdna", "okraje")
# hlavní rozměry: bez nich se kalkulace nepočítá (správně) – jinak musí vzniknout
ROZMERY = {"krov": ("Délka objektu (mm)", "Šířka objektu (mm)"), "pergola": ("Délka (mm)", "Šířka / hloubka (mm)"),
           "carport": ("Délka (mm)", "Šířka (mm)")}


@pytest.mark.parametrize("produkt", list(SOUBORY))
def test_hromadny_prijem(klient, prostredi, produkt):
    problemy, ceny = [], []
    for rezim in REZIMY:
        for i in range(N):
            typ = "firma" if i % 3 == 1 else "osoba"
            ico = None if i % 3 != 2 or typ == "osoba" else "12345678"
            data, ocek = odpoved(produkt, i + POSUN, rezim, typ=typ, ico=ico, soubory=1 if i % 4 == 3 else 0)
            chyby, v = zkontroluj(klient, produkt, data, ocek, rezim)
            problemy += [f"{rezim}#{i}: {c}" for c in chyby]
            if v and v.get("kalkulace"):
                ceny.append(v["kalkulace"]["cena"])
            if os.environ.get("WFK_VYSTUP") and v:
                with open(os.environ["WFK_VYSTUP"], "a", encoding="utf-8") as f:
                    f.write(json.dumps({"produkt": produkt, "rezim": rezim, "i": i, "stav": v["stav"],
                                        "chybi": v["chybi"], "kalkulace": v.get("kalkulace"),
                                        "plocha": next((x["value"] for x in data["data"]["fields"]
                                                        if x["type"] == "CALCULATED_FIELDS" and x["label"] != "produkt"),
                                                       None)}, ensure_ascii=False) + "\n")
            if i == 0 and v:                               # stejná odpověď podruhé = stejná poptávka
                v2 = posli(klient, data).json()
                if v2["nova"] or v2["cislo"] != v["cislo"]:
                    problemy.append(f"{rezim}#{i}: opakované doručení založilo novou poptávku")
    assert not problemy, f"{produkt}: {len(problemy)} problémů\n" + "\n".join(problemy[:40])


def test_kazda_otazka_formulare_je_napojena():
    """Technická otázka formuláře, kterou aplikace neuloží = ztracený údaj (výjimky jen záměrně, s důvodem)."""
    zamerne = {("carport", "Doplňky"),             # dveře do skladu počítá výpočet ze skladu
               ("krov", "Technologie na střeše")}  # informace pro technika (popis, příjem JSON)
    obecne = {"Jméno", "Příjmení", "Email", "Telefonní číslo", "Ulice a číslo popisné", "Město", "Typ zákazníka",
              "Název společnosti", "IČO", "DIČ", "Znáte technické parametry své poptávky?", "Jak se máme spojit?",
              "Preferovaný termín kontaktu / zaměření", "Termín kontaktu / zaměření", "Preferovaná doba",
              "PSČ místa realizace", "Stručně popište, co potřebujete", "Další popis k poptávce",
              "Předběžný termín dodání", "Souhlas se zpracováním údajů"}
    chybi = []
    for fid, f in FORMULARE.items():
        produkt = f["produkt"]
        stitky = {s for ss, _ in STITKY[produkt].values() for s in ss}
        for q in f["otazky"]:
            if q["typ"] in ("FILE_UPLOAD", "CALCULATED_FIELDS") or q["label"] in obecne or (produkt, q["label"]) in zamerne:
                continue
            if q["typ"] == "CHECKBOXES" and all(f"{q['label']} ({v['text']})" in stitky for v in q["volby"]):
                continue
            if q["label"] not in stitky:
                chybi.append(f"{produkt}: „{q['label']}“ ({q['typ']}, strana {q['strana']})")
    assert not chybi, "Neuložené otázky:\n" + "\n".join(chybi)


def test_kazda_volba_formulare_je_volbou_vypoctu():
    nezname = []
    for fid, f in FORMULARE.items():
        produkt = f["produkt"]
        definice = produkty.definice(produkt)
        for klic, (stitky, typ) in STITKY[produkt].items():
            par = definice.PARAMETRY.get(klic)
            if par is None or par.typ != "volba":
                continue
            for q in f["otazky"]:
                if q["label"] in stitky:
                    for v in q["volby"]:
                        if not prijem.volba_parametru(produkt, par, v["text"])[1]:
                            nezname.append(f"{produkt}.{klic}: „{v['text']}“")
    assert not nezname, "Volby formuláře, které výpočet nezná:\n" + "\n".join(nezname)


def test_psc_z_posledni_stranky(klient, prostredi):
    """Cesta „Ano, znám rozměry“: PSČ je až na poslední stránce (první výskyt štítku je prázdný)."""
    data, ocek = odpoved("dvere", 1, "plna", znalost="Ano, znám rozměry a požadavky")
    v = posli(klient, data).json()
    with db.spojeni() as conn:
        p = conn.execute("SELECT misto FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
    assert ocek["psc"] in p["misto"].replace(" ", ""), p["misto"]


def test_ceny_rostou_s_rozmerem(klient, prostredi):
    """Větší rozměr = vyšší (nebo stejná) cena; stejný vstup = stejná cena."""
    rozmery = {"krov": "Délka objektu (mm)", "pergola": "Délka (mm)", "carport": "Délka (mm)",
               "schodiste": "Konstrukční výška", "dvere": "Šířka otvoru", "stoly": "Délka / průměr (mm)",
               "akustika": "Šířka stěny (mm)"}
    problemy = []
    for produkt, stitek in rozmery.items():
        ceny = []
        for i, mm in enumerate((3000 if produkt != "dvere" else 700, 4500 if produkt != "dvere" else 900,
                                6000 if produkt != "dvere" else 1200)):
            if produkt == "schodiste":
                mm = (2400, 2800, 3200)[i]
            data, _ = odpoved(produkt, 7, "plna", znalost=next(v["text"] for v in PODLE_PRODUKTU[produkt][1]["otazky"][
                [q["label"] for q in PODLE_PRODUKTU[produkt][1]["otazky"]].index("Znáte technické parametry své poptávky?")
            ]["volby"] if v["text"].startswith("Ano")), typ="osoba")
            data["data"]["responseId"] += f"-{mm}"
            nastav(data, stitek, float(mm))
            v = posli(klient, data).json()
            ceny.append((mm, (v.get("kalkulace") or {}).get("cena")))
            if i == 2:                                     # stejný vstup, jiná odpověď → stejná cena
                data["data"]["responseId"] += "-znovu"
                v2 = posli(klient, data).json()
                if (v2.get("kalkulace") or {}).get("cena") != ceny[-1][1]:
                    problemy.append(f"{produkt}: stejný vstup, jiná cena {ceny[-1][1]} × {v2['kalkulace']}")
        if any(c is None for _, c in ceny) or not (ceny[0][1] <= ceny[1][1] <= ceny[2][1]):
            problemy.append(f"{produkt} ({stitek}): {ceny}")
    assert not problemy, "\n".join(problemy)
