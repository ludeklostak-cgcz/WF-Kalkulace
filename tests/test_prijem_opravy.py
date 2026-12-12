"""Opravy po testu formulářů 12. 12. 2026: PSČ v mapě, neplatné IČO, oznámení, české datum, úplnost po Claudovi."""
import json

from app import ai, db, mapy, prijem
from test_prijem import ODPOVEDI, posli, prijem_zapnuty  # noqa: F401  (fixture)


def _schodiste(rid, **pole):
    data = json.loads(json.dumps(ODPOVEDI["schodiste"]))
    data["data"]["responseId"] = rid
    data["data"]["fields"] = [f for f in data["data"]["fields"] if f["label"] not in pole.get("bez", ())]
    for stitek, hodnota in pole.get("pridat", {}).items():
        data["data"]["fields"].append({"label": stitek, "type": "INPUT_TEXT", "value": hodnota})
    return data


def test_psc_z_adresy():
    assert mapy.psc("Nádražní 8, 77900 Olomouc") == "77900"
    assert mapy.psc("Nádražní 83/8, 783 13 Štěpánov, Česko") == "78313"
    assert mapy.psc("Argentinská 1027/20, Praha") == ""
    assert mapy.psc_text("77900") == "779 00"


def test_jine_psc_na_mape_je_varovani(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_KEY", "test")
    monkeypatch.delenv("MAPYCZ_KEY", raising=False)
    monkeypatch.setattr(mapy, "_dotaz", lambda puvody, cil: {
        "status": "OK", "destination_addresses": ["Nádražní 83/8, 783 13 Štěpánov, Česko"],
        "rows": [{"elements": [{"status": "OK", "distance": {"value": 35200}}]}]})
    v = mapy.vzdalenost("Nádražní 8, 77900 Olomouc", ["Rýmařov"])
    assert v["km"] == 35.2 and "jiným PSČ" in v["varovani"] and "779 00" in v["varovani"]
    monkeypatch.setattr(mapy, "_dotaz", lambda puvody, cil: {
        "status": "OK", "destination_addresses": ["Nádražní 8, 779 00 Olomouc, Česko"],
        "rows": [{"elements": [{"status": "OK", "distance": {"value": 60000}}]}]})
    assert mapy.vzdalenost("Nádražní 8, 77900 Olomouc", ["Rýmařov"])["varovani"] == ""


def test_mapy_cz_vybere_adresu_se_stejnym_psc(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_KEY", "test")
    monkeypatch.setenv("MAPYCZ_KEY", "test")
    monkeypatch.setattr(mapy, "_geokoduj_mapycz", lambda misto: [
        {"lat": 49.7, "lon": 17.3, "psc": "78313", "adresa": "Nádražní 83/8, 783 13 Štěpánov"},
        {"lat": 49.59, "lon": 17.27, "psc": "77900", "adresa": "Nádražní 8, 779 00 Olomouc"}])
    cile = []

    def dotaz(puvody, cil):
        cile.append(cil)
        return {"status": "OK", "destination_addresses": ["cokoli"],
                "rows": [{"elements": [{"status": "OK", "distance": {"value": 60000}}]}]}
    monkeypatch.setattr(mapy, "_dotaz", dotaz)
    v = mapy.vzdalenost("Nádražní 8, 77900 Olomouc", ["Rýmařov"])
    assert cile == ["49.59,17.27"] and v["adresa"] == "Nádražní 8, 779 00 Olomouc" and v["varovani"] == ""
    # žádný bod se zadaným PSČ → rozhodne Google podle textu
    monkeypatch.setattr(mapy, "_geokoduj_mapycz", lambda misto: [
        {"lat": 49.7, "lon": 17.3, "psc": "78313", "adresa": "Nádražní 83/8, 783 13 Štěpánov"}])
    mapy.vzdalenost("Nádražní 8, 77900 Olomouc", ["Rýmařov"])
    assert cile[-1] == "Nádražní 8, 77900 Olomouc, Česko"


def test_carport_hlida_vysku_a_datum_cesky():
    stav, chybi = prijem.stav_poptavky("carport", {"delka_mm": "6000"}, "Přibližně, vyplním, co vím", "Zavolejte mi")
    assert stav == "neuplna" and chybi == ["šířka", "podjezdná výška"]
    assert prijem.stav_poptavky("carport", {"delka_mm": "6000", "sirka_mm": "5500", "vyska_celkova_mm": "2600"},
                                "", "")[1] == []
    assert prijem.datum_cesky("2026-12-18") == "18. 12. 2026" and prijem.datum_cesky("zítra") == "zítra"


def test_oznameni_firma_neplatne_ico_a_datum(klient, admin, prijem_zapnuty):  # noqa: F811
    data = _schodiste("R-ico-spatne", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                              "Název společnosti": "Akustika s.r.o.", "IČO": "12345678",
                                              "Preferovaný termín kontaktu / zaměření": "2026-12-18",
                                              "Jak se máme spojit?": "Zavolejte mi"})
    v = posli(klient, data).json()
    assert v["kontakt_termin"] == "18. 12. 2026" and "18. 12. 2026" in v["popis"]
    assert "Akustika s.r.o., IČO 12345678" in v["oznameni_html"] and "IČO je neplatné" in v["oznameni_html"]
    assert "V aplikaci u" in v["oznameni_html"] and any("neplatné" in x for x in v["varovani"])
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (v["cislo"],)).fetchone()
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
        ukol = conn.execute("SELECT popis FROM aktivita WHERE poptavka_id = %s", (p["id"],)).fetchone()
    assert z["ico"] is None and "NEPLATNÉ IČO z formuláře: 12345678" in z["poznamka"]
    assert "POZOR" in ukol["popis"]
    # druhá poptávka téže firmy (stejný název a e-mail) s neplatným IČO: přiřadí se k ní, s upozorněním v historii
    v2 = posli(klient, _schodiste("R-ico-spatne-2", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                                            "Název společnosti": "Akustika s.r.o.",
                                                            "IČO": "12345678"})).json()
    with db.spojeni() as conn:
        p2 = conn.execute("SELECT id, zakaznik_id FROM poptavka WHERE cislo = %s", (v2["cislo"],)).fetchone()
        texty = [r["text"] for r in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s",
                                                 (p2["id"],))]
    assert p2["zakaznik_id"] == p["zakaznik_id"] and any("IČO 12345678 z formuláře je neplatné" in t for t in texty)


def test_claude_cte_popis_a_uplnost_se_pocita_po_nem(klient, admin, prijem_zapnuty, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    volani = []

    def falesne(obsah):
        volani.append(obsah)
        return ({"produkt": "schodiste", "parametry": [{"klic": "vyska_mm", "hodnota": "2900", "jistota": 0.9}],
                 "chybi": [], "poznamka": "výška z popisu"}, {"model": "test", "vstup_tokenu": 1, "vystup_tokenu": 1})
    monkeypatch.setattr(ai, "zavolej", falesne)
    data = _schodiste("R-popis", bez=("Konstrukční výška (mm)",),
                      pridat={"Stručně popište, co potřebujete": "Schodiště do podkroví, konstrukční výška 2 900 mm."})
    v = posli(klient, data).json()
    assert len(volani) == 1 and "Příloha není" in volani[0][-1]["text"]
    assert v["claude"] == {"doplneno": 1, "rozpory": 0, "zdroj": "popis"} and "z popisu doplnil 1 parametr," in v["oznameni_html"]
    assert v["stav"] == "kompletni" and v["chybi"] == "" and not v["poslat_navod"]
    # krátký nebo žádný popis bez příloh → Claude se nevolá; úplná poptávka bez příloh taky ne
    posli(klient, _schodiste("R-bez-popisu", bez=("Konstrukční výška (mm)",)))
    posli(klient, _schodiste("R-uplna", pridat={"Stručně popište, co potřebujete": "Schodiště do podkroví, dub."}))
    assert len(volani) == 1


def test_soukroma_osoba_se_neprirazuje_k_firme_podle_emailu(klient, admin, prijem_zapnuty, monkeypatch):  # noqa: F811
    from app import poptavky as pp
    monkeypatch.setattr(pp, "ares", lambda ico: {"nazev": "Dřevo s.r.o.", "dic": "CZ27074358", "adresa": "Brno",
                                                 "zanikla": False})
    firma = posli(klient, _schodiste("R-f1", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                                     "Název společnosti": "Dřevo s.r.o.", "IČO": "27074358"})).json()
    assert firma["zakaznik_aplikace"]["nazev"] == "Dřevo s.r.o."
    # stejný e-mail jako kontaktní osoba firmy, ale soukromá osoba → nový zákazník (osoba), ne firma
    osoba = posli(klient, _schodiste("R-o1", pridat={"Typ zákazníka": "Soukromá osoba"})).json()
    assert osoba["zakaznik_aplikace"]["nazev"] == "Svoboda Petr" and not osoba["zakaznik_aplikace"]["ico"]
    with db.spojeni() as conn:
        z = conn.execute("SELECT typ FROM zakaznik WHERE nazev = 'Svoboda Petr'").fetchone()
        p = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (osoba["cislo"],)).fetchone()
        texty = [r["text"] for r in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s",
                                                 (p["id"],))]
    assert z["typ"] == "osoba" and any("stejný e-mail má i Dřevo s.r.o." in t for t in texty)
    # další poptávka té osoby se přiřadí k ní, ne k firmě
    znovu = posli(klient, _schodiste("R-o2", pridat={"Typ zákazníka": "Soukromá osoba"})).json()
    assert znovu["zakaznik_aplikace"]["nazev"] == "Svoboda Petr"


def test_neplatne_ico_jina_firma_se_stejnym_emailem(klient, admin, prijem_zapnuty, monkeypatch):  # noqa: F811
    from app import poptavky as pp
    monkeypatch.setattr(pp, "ares", lambda ico: {"nazev": "Dřevo s.r.o.", "dic": "", "adresa": "Brno", "zanikla": False})
    posli(klient, _schodiste("R-f2", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                             "Název společnosti": "Dřevo s.r.o.", "IČO": "27074358"}))
    v = posli(klient, _schodiste("R-f3", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                                 "Název společnosti": "Akustika s.r.o.", "IČO": "12345678"})).json()
    assert v["zakaznik_aplikace"]["nazev"] == "Akustika s.r.o." and not v["zakaznik_aplikace"]["ico"]
    v2 = posli(klient, _schodiste("R-f4", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                                  "Název společnosti": "Akustika  S.R.O.", "IČO": "12345678"})).json()
    assert v2["zakaznik_aplikace"]["nazev"] == "Akustika s.r.o."          # stejná firma podle názvu a e-mailu


def test_carport_a_pergola_bez_materialu_a_povrchu():
    """Nevyplněný materiál = KVH smrk s kontrolou (dřív řezivo bez ceny), nevyplněný povrch = nátěr se nepočítá
    (dřív „chybí ceny v Ceníku“ – klíč „Povrch|“ v ceníku nemůže být)."""
    from pathlib import Path
    from app.engine import carport, pergola
    data = Path(__file__).parent / "data"
    for mod, soubor in ((carport, "carport_owf_26_0061.json"), (pergola, "pergola_sablona_v11.json")):
        d = json.loads((data / soubor).read_text(encoding="utf-8"))
        zaklad = mod.spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"])["vystup"]["cena_bez_dph"]
        r = mod.spocitej({**d["vstupy"], "material": ""}, d["param"], d["cenik"], d["prace"])
        assert r["vystup"]["cena_bez_dph"] == zaklad and "materiál neurčen" in r["vystup"]["kontrola_duvod"]
        r = mod.spocitej({**d["vstupy"], "povrch": ""}, d["param"], d["cenik"], d["prace"])
        assert not [p for p in r["polozky"] if p["cenik_id"] == "chybí"]
        assert "povrchová úprava neurčena" in r["vystup"]["kontrola_duvod"]
        assert "chybí ceny" not in r["vystup"]["kontrola_duvod"] and r["vystup"]["cena_bez_dph"] < zaklad
