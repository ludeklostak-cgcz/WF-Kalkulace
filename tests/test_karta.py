"""Skladová karta v záložkách: kategorie z číselníku (+), váhy, lhůta od dodavatele, URL, obrázek, výrobky."""
import io

from PIL import Image

from app import db, sklad
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_sklad import kurz_cnb, skladnik  # noqa: F401  (fixtures)


def _kategorie(nazev):
    with db.spojeni() as conn:
        return conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = 'kategorie_sortimentu' AND nazev = %s",
                            (nazev,)).fetchone()["id"]


def _png():
    b = io.BytesIO()
    Image.new("RGB", (2400, 1200), (180, 120, 60)).save(b, "PNG")
    return b.getvalue()


def test_karta_zalozky_ciselnik_vahy_obrazek(admin, skladnik, technik):  # noqa: F811
    # číselník kategorií: výchozí hodnoty + přidání tlačítkem + (JSON)
    t = skladnik.get("/sklad/karta/nova").text
    assert "Spojovací materiál" in t and "ciselnik-plus" in t and "Web a obrázek" in t and "Výrobky" in t
    r = skladnik.post("/api/ciselnik/kategorie_sortimentu", json={"nazev": "  Lepidla  "})
    assert r.status_code == 200 and r.json()["nazev"] == "Lepidla" and r.json()["nova"]
    assert skladnik.post("/api/ciselnik/kategorie_sortimentu", json={"nazev": "lepidla"}).json() == \
        {"id": r.json()["id"], "nazev": "Lepidla", "nova": False}
    assert technik.post("/api/ciselnik/kategorie_sortimentu", json={"nazev": "X"}).status_code == 403
    assert skladnik.post("/api/ciselnik/neznamy", json={"nazev": "X"}).status_code == 403
    assert "ciselnik-plus" not in technik.get("/sklad").text

    # dodavatel s výchozí lhůtou a zástupcem
    skladnik.post("/nakup/dodavatele/novy", data={"nazev": "Jafholz", "dodaci_lhuta_tydny": "3", "web": "jafholz.cz",
                                                  "zastupce": "Petr Obchodník", "zastupce_telefon": "+420 600 100 200"})
    r = skladnik.post("/sklad/karta/nova", data={
        "kod": "BSH-1", "nazev": "BSH 140 × 200", "kategorie_id": _kategorie("Dřevo"), "nakupni_mj": "paleta",
        "ks_na_mj": "24", "vaha_ks_kg": "12,5", "dodavatel": "jafholz", "url_produktu": "jafholz.cz/bsh",
        "vyr_krov": "1", "vyr_pergola": "1", "min_1": "5"},
        files={"obrazek": ("bsh.png", _png(), "image/png")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    kid = int(r.headers["location"].split("/")[3].split("?")[0])
    with db.spojeni() as conn:
        k = sklad.karta(conn, kid)
        assert k["druh"] == "Dřevo" and k["kategorie_id"] == _kategorie("Dřevo")
        assert k["vaha_ks_kg"] == sklad.Decimal("12.5") and k["vaha_mj_kg"] == 300          # 24 × 12,5
        assert k["dodaci_lhuta_tydny"] == 3 and k["dodavatel"] == "Jafholz"                # lhůta od dodavatele
        assert k["url_produktu"] == "https://jafholz.cz/bsh" and k["typy_vyrobku"] == ["krov", "pergola"]
    o = skladnik.get(f"/sklad/karta/{kid}/obrazek")
    assert o.status_code == 200 and o.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(o.content)).size == (1600, 800)
    t = skladnik.get(f"/sklad/karta/{kid}").text
    assert "Petr Obchodník" in t and "+420 600 100 200" in t and "https://jafholz.cz/bsh" in t and "Pergola" in t
    assert "kg/paleta" in t and "/obrazek?v=" in t
    assert "BSH-1" in skladnik.get(f"/sklad/karta/{kid}?upravit=1").text

    # úprava: vlastní lhůta, brutto váha palety, smazání obrázku, odebrání výrobku
    r = skladnik.post(f"/sklad/karta/{kid}", data={
        "kod": "BSH-1", "nazev": "BSH 140 × 200", "kategorie_id": _kategorie("Dřevo"), "nakupni_mj": "paleta",
        "ks_na_mj": "24", "vaha_ks_kg": "12,5", "vaha_mj_kg": "325", "dodavatel": "Jafholz",
        "dodaci_lhuta_tydny": "5", "vyr_krov": "1", "smazat_obrazek": "1", "aktivni_pole": "1", "aktivni": "1"})
    assert r.status_code == 200
    with db.spojeni() as conn:
        k = sklad.karta(conn, kid)
        assert (k["dodaci_lhuta_tydny"], k["vaha_mj_kg"], k["typy_vyrobku"]) == (5, 325, ["krov"])
    assert skladnik.get(f"/sklad/karta/{kid}/obrazek").status_code == 404
    assert skladnik.post(f"/sklad/karta/{kid}", data={"kod": "BSH-1", "nazev": "x", "ks_na_mj": "1"},
                         files={"obrazek": ("x.png", b"neni obrazek", "image/png")}).status_code == 400

    # starší zápis: druh textem a výrobky textem → číselník a klíče
    skladnik.post("/sklad/karta/nova", data={"kod": "VRUT-6", "nazev": "Vrut 6 × 120", "druh": "Kování",
                                             "typy_vyrobku": "Schodiště, stoly a lavice, neznámé"})
    with db.spojeni() as conn:
        k = conn.execute("SELECT * FROM skladova_karta WHERE kod = 'VRUT-6'").fetchone()
    assert k["druh"] == "Kování" and k["kategorie_id"] == _kategorie("Kování") and k["typy_vyrobku"] == ["schodiste", "stoly"]

    # správa číselníků: přejmenování se propíše do karet
    assert technik.get("/kategorie").status_code == 403
    admin.post(f"/kategorie/{_kategorie('Dřevo')}", data={"nazev": "Dřevo a deskový materiál", "poradi": "1",
                                                          "aktivni": "1"})
    with db.spojeni() as conn:
        assert sklad.karta(conn, kid)["druh"] == "Dřevo a deskový materiál"
    assert "Lepidla" in admin.get("/kategorie").text
