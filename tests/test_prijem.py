"""Příjem poptávek z Tally (přes Make): zákazník, poptávka, parametry, přílohy, vzdálenost, kalkulace, e-mail."""
import json
from pathlib import Path

import pytest

from app import db, mapy, prijem
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_kalkulace_pc import DATA, PRIPADY, ulozit_ciselniky

ODPOVEDI = json.loads((Path(__file__).parent / "data" / "tally_odpovedi.json").read_text(encoding="utf-8"))
URL = "/api/prijem/tally"


@pytest.fixture
def prijem_zapnuty(monkeypatch):
    monkeypatch.setenv("PRIJEM_TOKEN", "tajny-klic")
    monkeypatch.setenv("GOOGLE_MAPS_KEY", "test")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def mapa(puvody, cil):
        km = {"Bohdanečská 203, 190 17 Praha 9 – Vinoř": 260500, "Rýmařov": 168200}
        return {"status": "OK", "destination_addresses": [cil],
                "rows": [{"elements": [{"status": "OK", "distance": {"value": km.get(p, 999000)}}]} for p in puvody]}
    monkeypatch.setattr(mapy, "_dotaz", mapa)


def posli(klient, data, klic="tajny-klic"):
    return klient.post(URL, content=json.dumps(data), headers={"x-wfk-token": klic, "content-type": "application/json"})


def test_klic_je_povinny(klient, monkeypatch):
    monkeypatch.delenv("PRIJEM_TOKEN", raising=False)
    assert posli(klient, ODPOVEDI["schodiste"]).status_code == 503
    monkeypatch.setenv("PRIJEM_TOKEN", "tajny-klic")
    assert posli(klient, ODPOVEDI["schodiste"], "spatny").status_code == 401


def test_schodiste_z_formulare_az_po_kalkulaci(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    pripad = json.loads((DATA / PRIPADY["schodiste"]).read_text(encoding="utf-8"))
    ulozit_ciselniky("schodiste", pripad)
    r = posli(klient, ODPOVEDI["schodiste"])
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["nova"] and v["cislo"].startswith("P-") and v["produkt"] == "schodiste"
    assert v["vzdalenost"]["km"] == 168.2 and v["vzdalenost"]["provozovna"] == "Rýmařov"
    assert v["stav"] == "kompletni" and not v["poslat_navod"]
    assert v["kalkulace"]["verze"] == 1
    assert v["oznameni_predmet"].startswith(f"Nová poptávka {v['cislo']} – Schodiště")
    assert v["url"].endswith(f"/poptavky/{v['cislo']}") and "Otevřít poptávku" in v["oznameni_html"]
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
        pars = {r["klic"]: r for r in conn.execute("SELECT * FROM poptavka_parametr WHERE poptavka_id = %s",
                                                    (p["id"],))}
        k = conn.execute("SELECT cena, vstupy FROM kalkulace WHERE poptavka_id = %s", (p["id"],)).fetchone()
    assert p["zdroj"] == "formular" and p["externi_id"] == "R-schod-1" and p["produkt"] == "schodiste"
    assert z["nazev"] == "Svoboda Petr" and z["email"] == "petr@example.cz"
    assert pars["tvar"]["hodnota"] == "Do L s podestou" and pars["tvar"]["zdroj"] == "formular"
    assert pars["vyska_mm"]["hodnota"] == "2850" and pars["tl_stupne"]["hodnota"] == "40 mm"
    assert pars["vzdalenost_km"]["hodnota"] == "168.2" and pars["vzdalenost_km"]["zdroj"] == "mapy"
    assert k["vstupy"]["vzdalenost_km"] == 168.2
    # stejná odpověď podruhé = žádná nová poptávka ani e-maily
    v2 = posli(klient, ODPOVEDI["schodiste"]).json()
    assert v2["cislo"] == v["cislo"] and not v2["nova"] and not v2["poslat_navod"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM poptavka").fetchone()["n"] == 1
    t = technik.get(f"/poptavky/{v['cislo']}").text
    assert "168,2 km z Rýmařov" in t and "mapa" in t


def test_postele_checkboxy_a_soubor(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    pripad = json.loads((DATA / PRIPADY["postele"]).read_text(encoding="utf-8"))
    ulozit_ciselniky("postele", pripad)
    data = json.loads(json.dumps(ODPOVEDI["postele"]))
    data["data"]["fields"].append({"key": "f", "label": "Výkresy, fotky, inspirace", "type": "FILE_UPLOAD",
                                   "value": [{"id": "s1", "name": "loznice.pdf", "url": "https://storage.tally.so/x",
                                              "mimeType": "application/pdf", "size": 9}]})
    monkeypatch.setattr(prijem, "_stahni", lambda url: b"%PDF-1.4 test")
    v = posli(klient, data).json()
    # vzorová postel z formuláře = cena matice, jen doprava z mapy 168,2 km místo výchozích 60 km (14 Kč/km tam a zpět)
    assert v["kalkulace"]["cena"] == pripad["ocekavano"]["celkem"] + 3030
    with db.spojeni() as conn:
        p = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
        pars = {r["klic"]: r["hodnota"] for r in conn.execute(
            "SELECT klic, hodnota FROM poptavka_parametr WHERE poptavka_id = %s", (p["id"],))}
        prilohy = conn.execute("SELECT nazev, zdroj FROM priloha WHERE poptavka_id = %s", (p["id"],)).fetchall()
    assert pars["d_stolky"] == "1" and pars["d_zabrany"] == "0" and pars["sirka_volba"] == "1800"
    assert pars["potah"] == "Prémiová látka (samet, bouclé)"
    assert [(x["nazev"], x["zdroj"]) for x in prilohy] == [("loznice.pdf", "formular")]


def test_neuplna_poptavka_posle_navod(klient, admin, prijem_zapnuty):
    data = json.loads(json.dumps(ODPOVEDI["stoly"]))
    data["data"]["responseId"] = "R-stoly-2"
    data["data"]["fields"] = [f for f in data["data"]["fields"] if f["label"] not in ("Délka / průměr", "Šířka")]
    v = posli(klient, data).json()
    assert v["stav"] == "neuplna" and v["poslat_navod"] and v["chybi"] == "délka stolu, délka lavice"
    assert v["produkt_nazev"] == "Stoly a lavice" and "<li>" in v["seznam_html"] and v["email"] == "jan@example.cz"
    assert v["kalkulace"] is None                                        # bez číselníků stolů se nespočítá …
    with db.spojeni() as conn:
        p = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
        texty = [r["text"] for r in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s", (p["id"],))]
    assert any(t.startswith("Výpočet kalkulace se nepodařil") for t in texty)   # … a důvod je v historii
    data["data"]["responseId"] = "R-stoly-3"
    for f in data["data"]["fields"]:
        if f["label"] == "Znáte technické parametry své poptávky?":
            break
    else:
        data["data"]["fields"].append({"label": "Znáte technické parametry své poptávky?", "type": "MULTIPLE_CHOICE",
                                       "options": [{"id": "x", "text": "Ne, potřebuji poradit"}], "value": ["x"]})
    assert posli(klient, data).json()["stav"] == "poradit"


def test_firma_podle_ico_s_kontaktni_osobou(klient, admin, prijem_zapnuty, monkeypatch):
    from app import poptavky as pp
    monkeypatch.setattr(pp, "ares", lambda ico: {"nazev": "Dřevo s.r.o.", "dic": "CZ27074358", "adresa": "Brno",
                                                 "zanikla": False})
    data = json.loads(json.dumps(ODPOVEDI["schodiste"]))
    data["data"]["responseId"] = "R-firma"
    data["data"]["fields"] += [{"label": "IČO", "type": "INPUT_TEXT", "value": "27074358"},
                               {"label": "Typ zákazníka", "type": "MULTIPLE_CHOICE",
                                "options": [{"id": "f", "text": "Podnikatelský subjekt"}], "value": ["f"]}]
    v = posli(klient, data).json()
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
        k = conn.execute("SELECT * FROM kontakt WHERE id = %s", (p["kontakt_id"],)).fetchone()
    assert z["ico"] == "27074358" and z["nazev"] == "Dřevo s.r.o." and k["jmeno"] == "Svoboda Petr"


def test_najezd_cety_ze_vzdalenosti():
    assert mapy.najezd_ceta(100, 3, False) == 600            # denně tam a zpět
    assert mapy.najezd_ceta(300, 7, True) == 1200            # s ubytováním jednou za začatý týden
    assert mapy.najezd_ceta(0, 3, False) == 0
