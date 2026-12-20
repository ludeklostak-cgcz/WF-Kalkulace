"""Správa → Vzhled aplikace (1.20): uložení proměnných vzhledu, kontrola hodnot, vložení do stránek, právo jen správa."""
from app import vzhled
from test_kalkulace import technik  # noqa: F401  (fixture)


def test_kontrola_hodnot():
    h, chyby = vzhled.zkontroluj({"h1_velikost": "28", "zebra": "#ABCDEF", "label_tloustka": "700",
                                  "mrizka_pismo": "13", "pozadi_stranky": ""})
    assert h == {"h1_velikost": "28", "zebra": "#abcdef", "label_tloustka": "700"}   # 13 = výchozí, neukládá se
    assert not chyby
    _, chyby = vzhled.zkontroluj({"h1_velikost": "200", "zebra": "red", "label_tloustka": "900"})
    assert len(chyby) == 3


def test_ulozeni_a_vlozeni_do_stranek(admin):
    assert 'id="vzhled-nastaveni"' not in admin.get("/").text          # bez změn se nic nevkládá
    t = admin.get("/nastaveni/vzhled")
    assert t.status_code == 200 and "Náhled" in t.text
    r = admin.post("/nastaveni/vzhled", data={"h1_velikost": "30", "pozadi_formulare": "#fff3d6"})
    assert r.status_code == 200 and "Uloženo" in r.text
    t = admin.get("/poptavky").text
    assert 'id="vzhled-nastaveni"' in t and "--v-h1-velikost:30px" in t and "--v-pozadi-formulare:#fff3d6" in t
    r = admin.post("/nastaveni/vzhled", data={"h1_velikost": "abc"})
    assert "Neuloženo" in r.text
    assert "--v-h1-velikost:30px" in admin.get("/poptavky").text      # chybné hodnoty nic nepřepsaly
    admin.post("/nastaveni/vzhled", data={"vychozi": "1"})
    assert 'id="vzhled-nastaveni"' not in admin.get("/poptavky").text


def test_vzhled_meni_jen_sprava(admin, technik):  # noqa: F811
    r = technik.post("/nastaveni/vzhled", data={"h1_velikost": "30"}, follow_redirects=False)
    assert r.status_code in (302, 303, 403)
    assert "--v-h1-velikost:30px" not in admin.get("/poptavky").text
    assert "Vzhled aplikace" in admin.get("/nastaveni/vzhled").text
