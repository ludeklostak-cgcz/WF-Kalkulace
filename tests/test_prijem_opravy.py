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
    # druhá poptávka se stejným e-mailem a neplatným IČO: přiřadí se podle e-mailu, ale s upozorněním v historii
    v2 = posli(klient, _schodiste("R-ico-spatne-2", pridat={"Typ zákazníka": "Podnikatelský subjekt",
                                                            "Název společnosti": "Jiná s.r.o.",
                                                            "IČO": "12345678"})).json()
    with db.spojeni() as conn:
        p2 = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (v2["cislo"],)).fetchone()
        texty = [r["text"] for r in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s",
                                                 (p2["id"],))]
    assert any("IČO 12345678 z formuláře je neplatné" in t for t in texty)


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
    assert v["claude"] == {"doplneno": 1, "rozpory": 0, "zdroj": "popis"} and "z popisu doplnil 1" in v["oznameni_html"]
    assert v["stav"] == "kompletni" and v["chybi"] == "" and not v["poslat_navod"]
    # krátký nebo žádný popis bez příloh → Claude se nevolá
    posli(klient, _schodiste("R-bez-popisu", bez=("Konstrukční výška (mm)",)))
    assert len(volani) == 1
