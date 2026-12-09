"""Kalkulace pergoly a carportu v aplikaci: parametry poptávky → výpočet → stejná cena jako matice → PDF."""
import json
from pathlib import Path

import pytest

from app import cenik, db
from app.engine import produkty
from test_kalkulace import technik  # noqa: F401  (fixture)

DATA = Path(__file__).parent / "data"
PRIPADY = {"carport": "carport_owf_26_0061.json", "pergola": "pergola_sablona_v11.json",
           "schodiste": "schodiste_sablona_v1.json", "dvere": "dvere_sablona_v1.json", "stoly": "stoly_sablona_v1.json",
           "postele": "postele_sablona_v1.json", "akustika": "akustika_sablona_v1.json"}


def ulozit_ciselniky(produkt, pripad):
    zmeny = []
    for cid, c in pripad["cenik"].items():
        z = cenik.normalizuj(cenik.MATERIAL, {"id": cid, "nazev": f"Položka {cid}", "mj": c["mj"] or "ks",
                                              "cena_nj": c["cena_mj"], "mnozstvi_nj": 1, "klic_volby": c["klic_volby"]})
        zmeny.append(cenik.Zmena(cenik.MATERIAL, (cid,), z))
    for i, (klic, h) in enumerate(pripad["prace"].items()):
        z = cenik.normalizuj(cenik.PRACE, {"id": f"PR-{i:03d}", "klic": klic, "nazev": klic, "hodnota": h,
                                           "produkty": "pergola, carport"})
        zmeny.append(cenik.Zmena(cenik.PRACE, (z["id"],), z))
    for klic, h in pripad["param"].items():
        cislo = isinstance(h, (int, float))
        z = cenik.normalizuj(cenik.PARAMETR, {"produkt": produkt, "klic": klic, "hodnota": h if cislo else None,
                                              "hodnota_text": None if cislo else h})
        zmeny.append(cenik.Zmena(cenik.PARAMETR, (produkt, klic), z))
    with db.spojeni() as conn:
        cenik.uloz(conn, "test", zmeny, zdroj="test")


def formular(produkt, vstupy):
    data = {}
    for klic, par in produkty.definice(produkt).PARAMETRY.items():
        h = vstupy.get(klic)
        if par.typ == "anone":
            data[f"{klic}__zobrazeno"] = "1"
            if h:
                data[klic] = "1"
        elif h not in (None, ""):
            data[klic] = str(int(h)) if isinstance(h, float) and h.is_integer() else str(h)
    return data


@pytest.mark.parametrize("produkt", ["carport", "pergola"])
def test_kalkulace_v_aplikaci_jako_matice(produkt, admin, technik):
    pripad = json.loads((DATA / PRIPADY[produkt]).read_text(encoding="utf-8"))
    ulozit_ciselniky(produkt, pripad)
    from test_kalkulace import poptavka_krovu
    cislo = poptavka_krovu(technik, produkt)
    t = technik.get(f"/poptavky/{cislo}").text
    assert ("Parametry carportu" if produkt == "carport" else "Parametry pergoly") in t
    assert "Části střechy" not in t
    r = technik.post(f"/poptavky/{cislo}/parametry", data=formular(produkt, pripad["vstupy"]), follow_redirects=False)
    assert r.status_code == 303
    r = technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False)
    assert r.status_code == 303, r.text
    with db.spojeni() as conn:
        k = conn.execute("SELECT cena, vysledek FROM kalkulace").fetchone()
    assert float(k["cena"]) == pripad["ocekavano"]["celkem"]
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Montáž" in t and ("Předběžná statika" in t if produkt == "carport" else "Zastřešení" in t)
    for url in ("nabidka.pdf?sablona=jednoducha", "nabidka.pdf?sablona=graficka", "zhodnoceni.pdf"):
        r = technik.get(f"/poptavky/{cislo}/kalkulace/1/{url}")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
    # vypnutý řádek a ruční název položky nabídky
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"z_D04": "0"}, follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        v = conn.execute("SELECT vysledek FROM kalkulace").fetchone()["vysledek"]
    radky = {x["kod"]: x for x in v["polozky"]}
    assert radky["D04"]["naklad"] == 0 and not radky["D04"]["zahrnout"]
    strecha = next(x for x in v["nabidka"] if x["nazev"] == "Střešní krytina a klempířské prvky")
    assert "okapy a svody" not in strecha["popis"]


@pytest.mark.parametrize("produkt", ["schodiste", "dvere", "stoly", "postele", "akustika"])
def test_dalsi_vyrobky_v_aplikaci_jako_matice(produkt, admin, technik):
    """Schodiště, dveře, stoly, postele, akustika: parametry → kalkulace → cena matice na korunu → PDF."""
    pripad = json.loads((DATA / PRIPADY[produkt]).read_text(encoding="utf-8"))
    ulozit_ciselniky(produkt, pripad)
    from test_kalkulace import poptavka_krovu
    cislo = poptavka_krovu(technik, produkt)
    t = technik.get(f"/poptavky/{cislo}").text
    assert f"Parametry {produkty.GENITIV[produkt]}" in t and "Části střechy" not in t
    r = technik.post(f"/poptavky/{cislo}/parametry", data=formular(produkt, pripad["vstupy"]), follow_redirects=False)
    assert r.status_code == 303
    r = technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False)
    assert r.status_code == 303, r.text
    with db.spojeni() as conn:
        k = conn.execute("SELECT cena FROM kalkulace").fetchone()
    assert float(k["cena"]) == pripad["ocekavano"]["celkem"]
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Výroba a montáž" in t or "Montáž" in t
    for url in ("nabidka.pdf?sablona=jednoducha", "nabidka.pdf?sablona=graficka", "zhodnoceni.pdf"):
        r = technik.get(f"/poptavky/{cislo}/kalkulace/1/{url}")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
    # prázdná vzdálenost = doprava se nepočítá a nabídka jde ke kontrole
    vstupy = {k: v for k, v in pripad["vstupy"].items() if k != "vzdalenost_km"}
    technik.post(f"/poptavky/{cislo}/parametry", data=formular(produkt, vstupy))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    with db.spojeni() as conn:
        v = conn.execute("SELECT vysledek FROM kalkulace ORDER BY verze DESC LIMIT 1").fetchone()["vysledek"]
    assert {x["kod"]: x for x in v["polozky"]}["I01"]["naklad"] == 0
    assert "vzdálenost nevyplněna" in v["vystup"]["kontrola_duvod"]


def test_casti_strechy_jen_u_krovu(admin, technik):
    pripad = json.loads((DATA / PRIPADY["pergola"]).read_text(encoding="utf-8"))
    ulozit_ciselniky("pergola", pripad)
    from test_kalkulace import poptavka_krovu
    cislo = poptavka_krovu(technik, "pergola")
    assert technik.post(f"/poptavky/{cislo}/casti", data={"nazev": "Garáž"}).status_code == 400


def test_nastaveni_po_zalozkach_texty_a_fotky_vyrobku(admin, technik):
    import io

    from PIL import Image
    pripad = json.loads((DATA / PRIPADY["carport"]).read_text(encoding="utf-8"))
    ulozit_ciselniky("carport", pripad)
    t = admin.get("/nastaveni").text
    assert 'data-panel="carport"' in t and 'data-panel="pergola"' in t
    assert "zkušební výpočet (carport 6 × 6 m" in t                # carport má číselníky
    assert "Chybí parametry produktu pergola" in t                 # pergola zatím ne → výzva k importu
    # záložka firmy neuloží nic z textů a záložka carportu nesmaže firmu
    admin.post("/nastaveni", data={"zalozka": "firma", "firma_nazev": "WOOD FORTE s.r.o."})
    r = admin.post("/nastaveni", data={"zalozka": "carport", "nab_uvod_carport": "Úvod pro carport.",
                                       "nab_zaver_carport": "Závěr carportu.\nDruhý odstavec."}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("#carport")
    t = admin.get("/nastaveni").text
    assert 'value="WOOD FORTE s.r.o."' in t and "Závěr carportu." in t
    buf = io.BytesIO()
    Image.new("RGB", (800, 400), (30, 120, 60)).save(buf, "JPEG")
    r = admin.post("/nastaveni/obrazek/foto_carport", data={"zalozka": "carport"},
                   files={"soubor": ("carport.jpg", buf.getvalue(), "image/jpeg")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("#carport")
    assert admin.get("/nastaveni/obrazek/foto_carport").status_code == 200
    from test_kalkulace import poptavka_krovu
    cislo = poptavka_krovu(technik, "carport")
    technik.post(f"/poptavky/{cislo}/parametry", data=formular("carport", pripad["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Úvod pro carport." in t and "Závěr carportu." in t
    assert technik.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf?sablona=graficka").status_code == 200


def test_najezd_cety_ze_vzdalenosti(admin, technik):
    """Prázdný nájezd čety se dopočítá ze vzdálenosti (z mapy nebo ručně): denně tam a zpět."""
    from app.mapy import najezd_ceta
    pripad = json.loads((DATA / PRIPADY["carport"]).read_text(encoding="utf-8"))
    ulozit_ciselniky("carport", pripad)
    from test_kalkulace import poptavka_krovu
    cislo = poptavka_krovu(technik, "carport")
    vstupy = {k: v for k, v in pripad["vstupy"].items() if k != "najezd_km"}
    vstupy["vzdalenost_km"] = 85.0
    technik.post(f"/poptavky/{cislo}/parametry", data=formular("carport", vstupy))
    assert technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False).status_code == 303
    with db.spojeni() as conn:
        v = conn.execute("SELECT vysledek FROM kalkulace").fetchone()["vysledek"]
    dny = v["vypocet"]["mont_dny"]
    l01 = {x["kod"]: x for x in v["polozky"]}["L01"]
    assert dny > 0 and l01["mnozstvi"] == najezd_ceta(85.0, dny, bool(vstupy.get("ubytovani")))
    assert "nájezd čety nevyplněn" not in v["vystup"]["kontrola_duvod"]
