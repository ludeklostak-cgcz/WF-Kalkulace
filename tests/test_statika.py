"""Napojení na Statiku: objednání posudku z poptávky, příjem událostí s podpisem a uložení ověřeného výpočtu."""
import hashlib
import hmac
import json

import pytest

from app import db, statika


class Odpoved:
    def __init__(self, data=None, status=200, content=b""):
        self._data, self.status_code, self.content, self.text = data, status, content, ""

    def json(self):
        return self._data


@pytest.fixture
def statika_api(monkeypatch):
    monkeypatch.setenv("STATIKA_API_KEY", "st_test")
    monkeypatch.setenv("STATIKA_PODPIS", "whs_test")
    volani = []

    def request(metoda, url, json=None, timeout=None, headers=None):
        volani.append((metoda, url, json, headers))
        if url.endswith("/zprava.docx"):
            return Odpoved(status=200, content=b"PK\x03\x04docx")
        if url.endswith(".dxf"):
            return Odpoved(status=200, content=b"0\nSECTION\n")
        projekt = {"id": "abcdef123456", "externi_id": (json or {}).get("externi_id", "P-26-0001"), "stav": "rozpracovano",
                   "stav_nazev": "Rozpracováno", "url": "https://statika.comfort-group.cz/projekty/abcdef123456",
                   "cena_bez_dph": 4500, "overeno": False, "prvky": [
                       {"pozice": "K1", "typ_nazev": "Krokev", "stav": "vyhovuje", "stav_nazev": "Vyhovuje",
                        "oznaceni": "C24 100/200 mm", "vyhovuje": True}]}
        return Odpoved({**projekt, "novy": True, "zalozene_prvky": [{"pozice": "K1"}, {"pozice": "V1"}]})
    import requests
    monkeypatch.setattr(requests, "request", request)
    return volani


def _podpis(telo):
    return "sha256=" + hmac.new(b"whs_test", telo, hashlib.sha256).hexdigest()


def test_prvky_z_kalkulace_carport():
    s = {"span_k": 2.5, "ssklon": 15, "k_b": 0.08, "k_h": 0.16, "k_mat": "KVH smrk", "span_v": 3.2, "trib_v": 1.6,
         "v_b": 0.12, "v_h": 0.24, "v_mat": "BSH lepený"}
    prvky = statika.prvky_z_kalkulace("carport", {"krytina": "Plech falcovaný", "material": "KVH smrk"}, {"statika": s})
    k, v = prvky
    assert k == {"typ": "krokev", "pozice": "K1", "pevny_prurez": "80x160",
                 "vstupy": {"rozpeti_vodorovne": 2.5, "sklon": 15.0, "krytina": "plech_falc", "material": "C24"}}
    assert v["typ"] == "vaznice" and v["vstupy"]["zatezovaci_sirka"] == 1.6 and v["vstupy"]["material"] == "GL24h"
    assert v["pevny_prurez"] == "120x240"
    # pergola: krytina jen polykarbonát, chybějící hodnoty se neposílají
    p = statika.prvky_z_kalkulace("pergola", {"krytina": "Polykarbonát opál"}, {"sklon": 8, "W": 4.0})
    assert p[0]["vstupy"] == {"rozpeti_vodorovne": 4.0, "sklon": 8.0, "krytina": "polykarbonat"}
    assert statika.prvky_z_kalkulace("pergola", {"krytina": "Trapézový plech"}, {"sklon": 8})[0]["vstupy"] == {"sklon": 8.0}


def test_sestava_z_kalkulace():
    x = {"L": 6.0, "W": 3.5, "H": 2.4, "n_L": 3, "sklon": 5, "prist": 0, "pasky_ks": 0}
    s = statika.sestava_z_kalkulace("carport", {"krytina": "Plech falcovaný", "material": "BSH lepený",
                                                "kotveni": "Betonové patky – zajistíme my"}, x)
    assert s == {"druh": "carport", "parametry": {
        "delka": 6.0, "hloubka": 3.5, "vyska": 2.4, "pocet_sloupu": 3, "sklon": 5.0, "u_domu": False,
        "ulozeni": "vetknuti", "bez_zakladu": False, "material": "GL24h", "trida_provozu": "2", "krytina": "plech_falc"}}
    # pergola u domu s pásky na zemních vrutech
    p = statika.sestava_z_kalkulace("pergola", {"kotveni": "Zemní vruty"}, {**x, "prist": 1, "pasky_ks": 4})
    assert p["parametry"]["u_domu"] and p["parametry"]["ulozeni"] == "kloub" and p["parametry"]["bez_zakladu"]
    # sedlová střecha a krov jdou jako jednotlivé prvky
    assert statika.sestava_z_kalkulace("carport", {"tvar_strechy": "Sedlová"}, x) is None
    assert statika.sestava_z_kalkulace("krov", {}, x) is None
    assert statika._prvky_nebo_sestava("carport", {}, x)["prvky"] == []


def test_url_zpravy_sestavy():
    p = {"id": "abc", "prvky": [{"pozice": "PK1"}, {"pozice": "PT1"}], "sestavy": [{"skupina": "PK1", "pocet": 2}]}
    assert statika._url_zpravy(p) == "/projekty/abc/sestavy/PK1/vypocet.docx"
    assert statika._url_zpravy({**p, "prvky": p["prvky"] + [{"pozice": "K9"}]}) == "/projekty/abc/zprava.docx"
    assert statika._url_zpravy({"id": "abc", "prvky": []}) == "/projekty/abc/zprava.docx"


def test_objednani_udalosti_a_zprava(admin, statika_api):
    from test_poptavky import zaloz_zakaznika, zid_z
    zid = zid_z(zaloz_zakaznika(admin, nazev="Novák Jan", email="jan@example.cz"))
    r = admin.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "carport", "zdroj": "telefon", "misto": "Brno"},
                   follow_redirects=False)
    cislo = r.headers["location"].split("/")[2].split("?")[0]
    t = admin.get(f"/poptavky/{cislo}").text
    assert "Objednat statický posudek" in t
    r = admin.post(f"/poptavky/{cislo}/statika?akce=objednat", follow_redirects=False)
    assert r.status_code == 303
    metoda, url, telo, hl = statika_api[0]
    assert url.endswith("/api/v1/projekty") and hl["X-Api-Key"] == "st_test"
    assert telo["externi_id"] == cislo and telo["klient"]["email"] == "jan@example.cz" and telo["adresa_stavby"] == "Brno"
    t = admin.get(f"/poptavky/{cislo}").text
    assert "Rozpracováno" in t and "C24 100/200 mm" in t and "Otevřít ve Statice" in t
    # událost bez podpisu / se špatným podpisem
    zprava = {"udalost": "projekt.stav", "data": {"projekt": {
        "id": "abcdef123456", "externi_id": cislo, "stav": "overeno", "stav_nazev": "Ověřeno statikem", "overeno": True,
        "cena_bez_dph": 4500, "prvky": [{"pozice": "K1", "typ_nazev": "Krokev", "stav_nazev": "Ověřeno statikem",
                                          "oznaceni": "C24 100/200 mm", "vyhovuje": True}],
        "sestavy": [{"skupina": "PK1", "druh": "pergola", "pocet": 4, "vyhovuje": 4,
                     "url": "https://statika.comfort-group.cz/projekty/abcdef123456/sestavy/PK1"}]}}}
    telo = json.dumps(zprava).encode()
    assert admin.post("/api/statika/udalost", content=telo).status_code == 401
    assert admin.post("/api/statika/udalost", content=telo, headers={"X-Statika-Podpis": "sha256=00"}).status_code == 401
    r = admin.post("/api/statika/udalost", content=telo, headers={"X-Statika-Podpis": _podpis(telo)})
    assert r.status_code == 200 and r.json()["zpracovano"] == "projekt.stav"
    with db.spojeni() as conn:
        s = conn.execute("SELECT * FROM statika_posudek").fetchone()
        prilohy = conn.execute("SELECT nazev, druh, zdroj FROM priloha").fetchall()
    assert s["overeno"] and s["stav"] == "overeno"
    assert prilohy and prilohy[0]["druh"] == "statika" and prilohy[0]["zdroj"] == "statika"
    assert any(x["nazev"].endswith(".dxf") and x["nazev"].startswith("Sestava PK1") for x in prilohy), prilohy
    assert "sestava pergola: vyhovuje 4 z 4" in admin.get(f"/poptavky/{cislo}").text
    assert "Ověřeno statikem" in admin.get(f"/poptavky/{cislo}").text
    # neznámý projekt se jen zapíše
    cizi = json.dumps({"udalost": "test", "data": {"zprava": "x"}}).encode()
    assert admin.post("/api/statika/udalost", content=cizi, headers={"X-Statika-Podpis": _podpis(cizi)}).status_code == 200


def test_bez_nastaveni_a_bez_prava(klient, monkeypatch):
    monkeypatch.delenv("STATIKA_API_KEY", raising=False)
    monkeypatch.delenv("STATIKA_PODPIS", raising=False)
    assert klient.post("/api/statika/udalost", content=b"{}").status_code == 503
