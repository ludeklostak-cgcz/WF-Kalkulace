"""Obecný výběr záznamu: okno se seznamem, hledání, rychlé založení (+); dodavatel na kartě a objednávce, karta."""
from app import db, sklad
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_sklad import _karta, kurz_cnb, skladnik, vyroba  # noqa: F401  (fixtures)


def test_vyber_dodavatele_a_karty(admin, skladnik, technik, vyroba):  # noqa: F811
    # rychlé založení dodavatele z okna výběru
    r = skladnik.post("/api/vyber/dodavatel", json={"nazev": "Jafholz s.r.o.", "ico": "12345678",
                                                    "dodaci_lhuta_tydny": "3", "zastupce": "Petr Obchodník"})
    assert r.status_code == 200
    d = r.json()
    assert d["nazev"] == "Jafholz s.r.o." and "IČO 12345678" in d["popis"] and d["data"]["dodaci_lhuta_tydny"] == 3
    assert skladnik.post("/api/vyber/dodavatel", json={"nazev": "jafholz s.r.o."}).status_code == 409
    assert technik.post("/api/vyber/dodavatel", json={"nazev": "X"}).status_code == 403
    skladnik.post("/api/vyber/dodavatel", json={"nazev": "Dřevo Snina"})

    # hledání: část názvu, IČO, zástupce; technik smí hledat, ale nezakládá
    v = skladnik.get("/api/vyber/dodavatel?q=jaf").json()
    assert [p["nazev"] for p in v["polozky"]] == ["Jafholz s.r.o."] and v["novy"] == "Nový dodavatel" and v["pole"]
    assert [p["nazev"] for p in skladnik.get("/api/vyber/dodavatel?q=1234").json()["polozky"]] == ["Jafholz s.r.o."]
    assert [p["nazev"] for p in skladnik.get("/api/vyber/dodavatel?q=obchodn").json()["polozky"]] == ["Jafholz s.r.o."]
    assert len(skladnik.get("/api/vyber/dodavatel").json()["polozky"]) == 2
    assert technik.get("/api/vyber/dodavatel").json()["novy"] is None
    assert vyroba.get("/api/vyber/dodavatel").status_code == 403
    assert skladnik.get("/api/vyber/neznamy").status_code == 404

    # karta: dodavatel vybraný v okně (id) → název a lhůta se doplní; zrušení výběru dodavatele odebere
    r = skladnik.post("/sklad/karta/nova", data={"kod": "BSH-1", "nazev": "BSH 140 × 200", "ks_na_mj": "24",
                                                 "dodavatel_id": str(d["id"])}, follow_redirects=False)
    kid = int(r.headers["location"].split("/")[3].split("?")[0])
    with db.spojeni() as conn:
        k = sklad.karta(conn, kid)
    assert (k["dodavatel_id"], k["dodavatel"], k["dodaci_lhuta_tydny"]) == (d["id"], "Jafholz s.r.o.", 3)
    t = skladnik.get(f"/sklad/karta/{kid}?upravit=1").text
    assert 'class="vyber-zaznam" data-druh="dodavatel"' in t and "Petr Obchodník" in t
    skladnik.post(f"/sklad/karta/{kid}", data={"kod": "BSH-1", "nazev": "BSH 140 × 200", "ks_na_mj": "24",
                                               "dodavatel_id": "", "dodaci_lhuta_tydny": "3"})
    with db.spojeni() as conn:
        k = sklad.karta(conn, kid)
    assert k["dodavatel_id"] is None and k["dodavatel"] == ""
    assert skladnik.post(f"/sklad/karta/{kid}", data={"kod": "BSH-1", "nazev": "x", "ks_na_mj": "1",
                                                      "dodavatel_id": "99999"}).status_code == 400

    # výběr karty: hledání podle kódu / názvu, stav skladu v popisu
    skladnik.post(f"/sklad/karta/{kid}/prijem", data={"druh": "pocatek", "sklad_id": 1, "mnozstvi": "1"})
    _karta(skladnik, kod="KVH-60", nazev="KVH smrk 60 × 120")
    v = technik.get("/api/vyber/karta?q=bsh-1").json()
    assert [p["nazev"] for p in v["polozky"]] == ["BSH-1"] and "RYM volné 24" in v["polozky"][0]["popis"]
    assert v["novy"] is None and v["polozky"][0]["data"]["ks_na_mj"] == 24
    assert [p["nazev"] for p in technik.get("/api/vyber/karta?q=smrk").json()["polozky"]] == ["KVH-60"]

    # stránky s výběrem
    assert 'data-druh="dodavatel"' in skladnik.get("/nakup/objednavky/nova").text
    assert "Jafholz s.r.o." in skladnik.get(f"/nakup/objednavky/nova?dodavatel={d['id']}").text
