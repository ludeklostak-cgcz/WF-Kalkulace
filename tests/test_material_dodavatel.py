"""Dodavatel materiálu v číselníku = odkaz na kartu firmy (nepovinný), propojení podle názvu, import z tabulky."""
import pytest

from app import cenik, db, import_cenik
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_produkty import ceny  # noqa: F401  (fixture: správce cen)

POLOZKA = {"id": "DR-901", "nazev": "KVH smrk 60×160", "cena_nj": "9500", "mnozstvi_nj": "1", "mj": "m³",
           "kontrola_ceny": "ruční"}


def _material(mid="DR-901"):
    with db.spojeni() as conn:
        return cenik.polozka(conn, cenik.MATERIAL, (mid,))


def _vztahy(fid):
    with db.spojeni() as conn:
        return {r["kod"] for r in conn.execute(
            "SELECT h.kod FROM firma_vztah v JOIN ciselnik_hodnota h ON h.id = v.vztah_id WHERE v.firma_id = %s", (fid,))}


def test_dodavatel_je_karta_firmy(ceny, technik):  # noqa: F811
    # nepovinné: položka bez dodavatele jde založit
    assert ceny.post("/cenik/material/novy", data=POLOZKA, follow_redirects=False).status_code == 303
    m = _material()
    assert m["dodavatel_firma_id"] is None and m["dodavatel"] == ""

    # nová firma z okna výběru (+): vztah Dodavatel; stejné IČO = existující firma
    r = ceny.post("/api/vyber/dodavatel_firma", json={"nazev": "JAF HOLZ Česko s.r.o.", "ico": "25317628"})
    assert r.status_code == 200
    fid = r.json()["id"]
    assert "dodavatel" in _vztahy(fid)
    assert ceny.post("/api/vyber/dodavatel_firma", json={"nazev": "jiný název", "ico": "25317628"}).json()["id"] == fid
    assert technik.post("/api/vyber/dodavatel_firma", json={"nazev": "X"}).status_code == 403
    v = ceny.get("/api/vyber/dodavatel_firma?q=jaf").json()
    assert v["polozky"][0]["id"] == fid and v["novy"]

    # výběr firmy → text dodavatele = název firmy, odkaz v seznamu, ceníku i na kartě firmy
    ceny.post("/cenik/material/polozka", data={**POLOZKA, "k": "DR-901", "dodavatel_firma_id": str(fid)})
    m = _material()
    assert m["dodavatel_firma_id"] == fid and m["dodavatel"] == "JAF HOLZ Česko s.r.o."
    assert f'href="/firmy/{fid}"' in ceny.get("/cenik/material").text
    assert f'href="/firmy/{fid}"' in ceny.get("/cenik/material/polozka?k=DR-901").text

    # zrušení výběru (× v okně) = bez dodavatele
    ceny.post("/cenik/material/polozka", data={**POLOZKA, "k": "DR-901", "dodavatel_firma_id": ""})
    m = _material()
    assert m["dodavatel_firma_id"] is None and m["dodavatel"] == ""


def test_text_bez_firmy_zustava_a_propoji_se_podle_nazvu(ceny, admin):  # noqa: F811
    ceny.post("/cenik/material/novy", data={**POLOZKA, "dodavatel": "Dřevo Novák"})
    m = _material()
    assert m["dodavatel"] == "Dřevo Novák" and m["dodavatel_firma_id"] is None
    t = ceny.get("/cenik/material/polozka?k=DR-901").text
    assert "Dosud jen text „Dřevo Novák“" in t
    # úprava jiného pole nesmaže dosavadní text (formulář ho nese skrytě)
    ceny.post("/cenik/material/polozka", data={**POLOZKA, "k": "DR-901", "cena_nj": "9900", "dodavatel": "Dřevo Novák"})
    assert _material()["dodavatel"] == "Dřevo Novák"
    # firma stejného názvu vznikne → další uložení položku propojí
    r = ceny.post("/api/vyber/dodavatel_firma", json={"nazev": "DŘEVO NOVÁK"})
    fid = r.json()["id"]
    ceny.post("/cenik/material/polozka", data={**POLOZKA, "k": "DR-901", "cena_nj": "9900", "dodavatel": "Dřevo Novák"})
    m = _material()
    assert m["dodavatel_firma_id"] == fid and m["dodavatel"] == "DŘEVO NOVÁK"


def test_import_z_tabulky_neruší_propojeni(ceny):  # noqa: F811
    fid = ceny.post("/api/vyber/dodavatel_firma", json={"nazev": "Sklad Rýmařov dřevo"}).json()["id"]
    ceny.post("/cenik/material/novy", data={**POLOZKA, "dodavatel": "Starý název"})
    ceny.post("/cenik/material/polozka", data={**POLOZKA, "k": "DR-901", "dodavatel_firma_id": str(fid)})
    zaznam = {**{p.nazev: None for p in cenik.MATERIAL.pole}, **POLOZKA, "dodavatel": "Sklad Rýmařov dřevo",
              "cena_nj": "9500", "mnozstvi_nj": "1"}
    with db.spojeni() as conn:
        data = {"material": [cenik.normalizuj(cenik.MATERIAL, zaznam)]}
        n = import_cenik.nahled(conn, data)["material"]
        assert n["beze_zmeny"] == 1 and not n["zmenene"]          # import bez ID firmy není „změna“
        verze, _ = import_cenik.proved(conn, "test", data, "test", "")
    assert verze is None and _material()["dodavatel_firma_id"] == fid
    # import nové položky s názvem existující firmy → rovnou propojená
    zaznam2 = {**zaznam, "id": "DR-902", "nazev": "BSH"}
    with db.spojeni() as conn:
        import_cenik.proved(conn, "test", {"material": [cenik.normalizuj(cenik.MATERIAL, zaznam2)]}, "test", "")
    assert _material("DR-902")["dodavatel_firma_id"] == fid


def test_karta_firmy_ukazuje_material(ceny, admin):  # noqa: F811
    fid = ceny.post("/api/vyber/dodavatel_firma", json={"nazev": "Kovo Brno"}).json()["id"]
    ceny.post("/cenik/material/novy", data={**POLOZKA, "dodavatel_firma_id": str(fid)})
    t = admin.get(f"/firmy/{fid}?tab=nakup").text
    assert "Materiál v ceníku od této firmy (1)" in t and "DR-901" in t


@pytest.mark.parametrize("hodnota,ocek", [("", None), ("abc", None), ("12", 12), (None, None)])
def test_normalizace_odkazu(hodnota, ocek):
    z = cenik.normalizuj(cenik.MATERIAL, {**POLOZKA, "dodavatel_firma_id": hodnota})
    assert z["dodavatel_firma_id"] == ocek


def test_zastupny_text_doplnit_se_neukazuje(ceny):  # noqa: F811
    ceny.post("/cenik/material/novy", data={**POLOZKA, "dodavatel": "doplnit"})
    assert "Dosud jen text" not in ceny.get("/cenik/material/polozka?k=DR-901").text
    assert "doplnit <span" not in ceny.get("/cenik/material").text
