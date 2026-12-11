"""Produkty (skladová karta s prodejními údaji, služby) a prodejní ceníky: hladiny, pravidla, pevné ceny, EUR, výstupy."""
import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from PIL import Image

from app import ceniky, db
from conftest import prihlas
from test_poptavky import obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)
from test_sklad import _karta, kurz_cnb, skladnik  # noqa: F401  (fixtures)


@pytest.fixture
def ceny(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "ceny@comfort-group.cz", "role": ["spravce_cen"]})
    k = novy_klient()
    prihlas(k, "ceny@comfort-group.cz")
    return k


def _kat(nazev):
    with db.spojeni() as conn:
        return conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = 'kategorie_sortimentu' AND nazev = %s",
                            (nazev,)).fetchone()["id"]


def _png():
    b = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 120, 40)).save(b, "PNG")
    return b.getvalue()


def _produkty(ceny):
    r = ceny.post("/produkty/novy", data={"kod": "BSH-1", "nazev": "BSH hranol 140×200", "kategorie_id": _kat("Dřevo"),
                                         "skladova_pole": "1", "skladova": "1", "prodejni_pole": "1", "prodejni": "1",
                                         "prodejni_mj": "m", "nakupni_cena": "400", "prodejni_cena": "600",
                                         "dph_cz": "21", "dph_sk": "23", "popis_kratky": "lepený hranol GL24h"},
                  follow_redirects=False)
    a = int(r.headers["location"].split("/produkty/")[1].split("?")[0])
    r = ceny.post("/produkty/novy", data={"kod": "MONT-H", "nazev": "Montáž – hodinová sazba", "kategorie_id": _kat("Montáž"),
                                         "skladova_pole": "1", "prodejni_pole": "1", "prodejni": "1", "prodejni_mj": "h",
                                         "nakupni_cena": "500", "prodejni_cena": "850", "prodejni_cena_eur": "36",
                                         "dph_cz": "12", "dph_sk": "23"}, follow_redirects=False)
    b = int(r.headers["location"].split("/produkty/")[1].split("?")[0])
    return a, b


def test_produkt_a_sluzba(admin, ceny, skladnik, obchod):  # noqa: F811
    a, b = _produkty(ceny)
    with db.spojeni() as conn:
        ka, kb = (conn.execute("SELECT * FROM skladova_karta WHERE id = %s", (i,)).fetchone() for i in (a, b))
    assert ka["skladova"] and float(ka["prodejni_cena"]) == 600 and ka["prodejni_mj"] == "m"
    assert not kb["skladova"] and float(kb["dph_cz"]) == 12
    # služba není ve skladu, nejde rezervovat ani přijmout
    assert "MONT-H" not in skladnik.get("/sklad").text and "BSH-1" in skladnik.get("/sklad").text
    assert skladnik.post(f"/sklad/karta/{b}/prijem", data={"druh": "pocatek", "sklad_id": 1, "mnozstvi": "1"}).status_code == 409
    assert "MONT-H" not in skladnik.get("/api/vyber/karta?q=mont").text
    assert "MONT-H" in ceny.get("/api/vyber/produkt?q=mont").text
    # seznam, filtry, nákupní ceny jen s právem
    t = ceny.get("/produkty").text
    assert "BSH-1" in t and "MONT-H" in t and "služba" in t
    assert "MONT-H" not in ceny.get("/produkty?typ=skladove").text
    assert obchod.get(f"/produkty/{a}").status_code == 200
    assert obchod.post(f"/produkty/{a}", data={"kod": "x", "nazev": "x"}).status_code == 403
    assert obchod.get("/produkty/novy").status_code == 403
    # neplatná sazba DPH, přepnutí skladové s pohyby
    assert ceny.post(f"/produkty/{a}", data={"kod": "BSH-1", "nazev": "BSH", "dph_cz": "15"}).status_code == 400
    skladnik.post(f"/sklad/karta/{a}/prijem", data={"druh": "pocatek", "sklad_id": 1, "mnozstvi": "10", "jednotka": "ks",
                                                   "cena": "380", "cena_za": "ks"})
    assert ceny.post(f"/produkty/{a}", data={"kod": "BSH-1", "nazev": "BSH", "skladova_pole": "1"}).status_code == 409
    # obrázky: první = hlavní, další do galerie, přehození hlavního
    r = ceny.post(f"/produkty/{a}/foto", files=[("soubor", ("a.png", _png(), "image/png")),
                                                ("soubor", ("b.png", _png(), "image/png"))])
    assert r.status_code == 200
    with db.spojeni() as conn:
        assert conn.execute("SELECT 1 FROM karta_obrazek WHERE karta_id = %s", (a,)).fetchone()
        fid = conn.execute("SELECT id FROM karta_foto WHERE karta_id = %s", (a,)).fetchone()["id"]
    assert ceny.get(f"/produkty/{a}/foto/{fid}").status_code == 200
    assert ceny.post(f"/produkty/{a}/foto/{fid}/hlavni").status_code == 200
    assert ceny.get(f"/produkty/{a}/obrazek").status_code == 200


def test_cenik_hladiny_pravidla_a_vystupy(admin, ceny, obchod):  # noqa: F811
    a, b = _produkty(ceny)
    r = ceny.post("/ceniky/novy", data={"nazev": "B2B 2027", "mena": "CZK", "zeme_dph": "CZ", "platnost_od": "2026-01-01",
                                       "platnost_do": "2027-12-31", "poznamka_pdf": "Ceny při odběru celých palet."},
                  follow_redirects=False)
    cid = int(r.headers["location"].split("/ceniky/")[1].split("?")[0])
    with db.spojeni() as conn:
        zakl = ceniky.hladiny(conn, cid)[0]["id"]
    ceny.post(f"/ceniky/{cid}/hladina", data={"nazev": "Partner A", "zaklad": "prodej", "procento": "10", "zaokrouhleni": "1"})
    ceny.post(f"/ceniky/{cid}/hladina", data={"nazev": "Velkoodběr", "zaklad": "nakup", "procento": "25"})
    assert ceny.post(f"/ceniky/{cid}/hladina", data={"nazev": "Partner A"}).status_code == 409
    with db.spojeni() as conn:
        h = {x["nazev"]: x["id"] for x in ceniky.hladiny(conn, cid)}
    # pravidlo kategorie Montáž v hladině Partner A: sleva jen 5 %; pevná cena BSH ve Velkoodběru
    ceny.post(f"/ceniky/{cid}/pravidlo", data={"hladina_id": h["Partner A"], "kategorie_id": _kat("Montáž"),
                                              "zaklad": "prodej", "procento": "5"})
    ceny.post(f"/ceniky/{cid}/pevna", data={"hladina_id": h["Velkoodběr"], "karta_id": a, "cena": "470"})
    with db.spojeni() as conn:
        t = ceniky.vypocet(conn, cid)
    r = {x["k"]["kod"]: x for x in t["radky"]}
    assert r["BSH-1"]["ceny"][zakl]["bez"] == Decimal("600.00")
    assert r["BSH-1"]["ceny"][zakl]["s"] == Decimal("726.00")                         # 21 %
    assert r["BSH-1"]["ceny"][h["Partner A"]]["bez"] == Decimal("540.00")
    assert r["MONT-H"]["ceny"][h["Partner A"]]["bez"] == Decimal("808.00")            # 850 − 5 %, na koruny
    assert r["MONT-H"]["ceny"][h["Partner A"]]["zdroj"] == "kategorie"
    assert r["MONT-H"]["ceny"][h["Partner A"]]["s"] == Decimal("904.96")              # 12 %
    assert r["BSH-1"]["ceny"][h["Velkoodběr"]]["bez"] == Decimal("470.00")            # pevná
    assert r["MONT-H"]["ceny"][h["Velkoodběr"]]["bez"] == Decimal("625.00")           # 500 + 25 %
    stranka = ceny.get(f"/ceniky/{cid}").text
    assert "Partner A" in stranka and "808" in stranka and "pevná" in stranka
    # kategorie ceníku omezí položky
    ceny.post(f"/ceniky/{cid}", data={"nazev": "B2B 2027", "mena": "CZK", "zeme_dph": "CZ", "platnost_od": "2026-01-01",
                                     "platnost_do": "2027-12-31", "kategorie": [_kat("Montáž")], "aktivni": "1"})
    with db.spojeni() as conn:
        kody = {x["k"]["kod"] for x in ceniky.vypocet(conn, cid)["radky"]}
    assert kody == {"MONT-H", "BSH-1"}                                                # BSH zůstává kvůli pevné ceně
    ceny.post(f"/ceniky/{cid}/pevna", data={"hladina_id": h["Velkoodběr"], "karta_id": a, "cena": ""})
    with db.spojeni() as conn:
        assert {x["k"]["kod"] for x in ceniky.vypocet(conn, cid)["radky"]} == {"MONT-H"}
    # výstupy: PDF (tisk) a Excel (export)
    p = ceny.get(f"/ceniky/{cid}/pdf?hladina={h['Partner A']}&obrazky=1&popis=1")
    assert p.status_code == 200 and p.content[:4] == b"%PDF"
    x = ceny.get(f"/ceniky/{cid}/xlsx?hladina={h['Partner A']}")
    ws = load_workbook(io.BytesIO(x.content)).active
    assert ws["A1"].value == "Ceník B2B 2027 – Partner A"
    assert [c.value for c in ws[5]][1] == "MONT-H" and [c.value for c in ws[5]][-2] == 808
    vse = load_workbook(io.BytesIO(ceny.get(f"/ceniky/{cid}/xlsx?vse=1&nakup=1").content)).active
    assert "Velkoodběr bez DPH" in [c.value for c in vse[4]] and "Nákup (CZK)" in [c.value for c in vse[4]]
    assert obchod.get(f"/ceniky/{cid}/xlsx?vse=1&nakup=1").status_code == 200        # obchodník má export i ceny
    assert obchod.post(f"/ceniky/{cid}/hladina", data={"nazev": "X"}).status_code == 403
    # firma s hladinou a dodatečnou slevou
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Odběratel s.r.o."))
    admin.post(f"/firmy/{zid}/cenik", data={"cenik_hladina_id": h["Partner A"], "sleva_procent": "2"})
    with db.spojeni() as conn:
        c = ceniky.cena_pro_firmu(conn, zid, b)
    assert c["bez"] == Decimal("792.00")                                              # 808 − 2 %, na koruny
    assert "PDF pro firmu" in admin.get(f"/firmy/{zid}?tab=cenik").text
    assert "Odběratel s.r.o." in ceny.get(f"/ceniky/{cid}").text
    assert ceny.get(f"/ceniky/{cid}/pdf?hladina={h['Partner A']}&firma={zid}").status_code == 200


def test_eur_kopie_a_expirace(admin, ceny):
    a, b = _produkty(ceny)
    r = ceny.post("/ceniky/novy", data={"nazev": "Snina 2027", "mena": "EUR", "zeme_dph": "SK", "platnost_od": "2026-01-01"},
                  follow_redirects=False)
    cid = int(r.headers["location"].split("/ceniky/")[1].split("?")[0])
    with db.spojeni() as conn:
        t = ceniky.vypocet(conn, cid)
    r = {x["k"]["kod"]: x for x in t["radky"]}
    hid = t["hladiny"][0]["id"]
    assert r["MONT-H"]["ceny"][hid]["bez"] == Decimal("36.00")                        # cena v EUR z karty
    assert r["BSH-1"]["ceny"][hid]["bez"] == Decimal("23.88")                         # 600 / 25,125
    assert r["BSH-1"]["ceny"][hid]["s"] == Decimal("29.37") and r["BSH-1"]["dph"] == 23
    novy = ceny.post(f"/ceniky/{cid}/kopie", data={"platnost_od": "2027-01-01"}, follow_redirects=False)
    nid = int(novy.headers["location"].split("/ceniky/")[1].split("?")[0])
    with db.spojeni() as conn:
        stary, n = ceniky.cenik(conn, cid), ceniky.cenik(conn, nid)
    assert str(stary["platnost_do"]) == "2026-12-31" and str(n["platnost_od"]) == "2027-01-01"
    import datetime as dt
    assert ceniky.stav(stary, dnes=dt.date(2026, 12, 25))[0] == "konci"
    assert ceniky.stav(stary, dnes=dt.date(2027, 1, 2))[0] == "expirovany"
    assert ceniky.stav(n, dnes=dt.date(2026, 12, 25))[0] == "budouci"
    assert ceny.post("/ceniky/novy", data={"nazev": "X", "platnost_od": "2027-01-01", "platnost_do": "2026-01-01"}).status_code == 400


def test_formular_noveho_produktu_a_sluzby(admin, ceny):
    for k in (admin, ceny):
        for url in ("/produkty/novy", "/produkty/novy?sluzba=1"):
            r = k.get(url)
            assert r.status_code == 200 and "Nákupní cena" in r.text or "Prodejní cena" in r.text
