"""Boční panel (historie + souvislosti), zamítnutí varianty kalkulace a vysypání koše."""
import re

from app import souvislosti
from conftest import prihlas
from test_kalkulace import PRIPAD, cenik_krovu, formular_parametru, poptavka_krovu, technik  # noqa: F401


def _kalkulace(k):
    cislo = poptavka_krovu(k)
    k.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    k.post(f"/poptavky/{cislo}/kalkulace")
    return cislo


def test_rozpoznani_stranek():
    assert souvislosti.rozpoznej("/poptavky/P-26-0001?tab=x") == ("poptavka", ("P-26-0001",))
    assert souvislosti.rozpoznej("/poptavky/P-26-0001/kalkulace/2") == ("kalkulace", ("P-26-0001", "2"))
    assert souvislosti.rozpoznej("/nakup/objednavky/OBJ-26-0003")[0] == "objednavka"
    assert souvislosti.rozpoznej("/smlouvy/SWF-26-0001-D1")[0] == "smlouva"
    assert souvislosti.rozpoznej("/smlouvy/vzory") is None
    assert souvislosti.rozpoznej("/poptavky") is None and souvislosti.rozpoznej("/poptavky/nova") is None


def test_panel_poptavky_a_kalkulace(cenik_krovu, technik, admin):  # noqa: F811
    cislo = _kalkulace(technik)
    t = technik.get(f"/poptavky/{cislo}").text
    assert 'id="bocni-panel"' in t and "s-panelem" in t
    h = technik.get(f"/api/panel?cesta=/poptavky/{cislo}").text
    assert "Historie" in h and "Souvislosti" in h
    assert "Testovací Petr" in h and f"/poptavky/{cislo}/kalkulace/1" in h       # firma + kalkulace jako odkazy
    assert "Založeno" in h or "založ" in h.lower()
    h = technik.get(f"/api/panel?cesta=/poptavky/{cislo}/kalkulace/1").text
    assert f'href="/poptavky/{cislo}"' in h and "Spočítána verze V1" in h
    # firma: poptávka v souvislostech
    fid = re.search(r'href="/firmy/(\d+)"', h).group(1)
    assert f"/poptavky/{cislo}" in technik.get(f"/api/panel?cesta=/firmy/{fid}").text
    # seznam ani neznámá stránka panel nemá
    assert 'id="bocni-panel"' not in technik.get("/poptavky").text
    assert technik.get("/api/panel?cesta=/poptavky").status_code == 204
    assert technik.get("/api/panel?cesta=/poptavky/P-99-9999").status_code == 204


def test_stav_panelu_za_uzivatele(cenik_krovu, technik, admin):  # noqa: F811
    cislo = _kalkulace(technik)
    assert technik.post("/api/panel/stav", json={"skryt": True, "historie": False}).json()["panel"]["skryt"] is True
    t = technik.get(f"/poptavky/{cislo}").text
    assert "s-panelem panel-zavreny" in t
    h = technik.get(f"/api/panel?cesta=/poptavky/{cislo}").text
    assert re.search(r'data-sekce="historie"\s*>', h) and re.search(r'data-sekce="souvislosti"\s+open', h)
    assert "s-panelem panel-zavreny" not in admin.get(f"/poptavky/{cislo}").text    # jiný uživatel má vlastní stav


def test_panel_bez_prava_ctenare(cenik_krovu, technik, admin, novy_klient):  # noqa: F811
    cislo = _kalkulace(technik)
    admin.post("/uzivatele/pozvat", data={"email": "sklad@comfort-group.cz", "role": ["sklad"]})
    k = novy_klient()
    prihlas(k, "sklad@comfort-group.cz")
    assert k.get(f"/api/panel?cesta=/poptavky/{cislo}").status_code in (204, 403)


def test_zamitnuti_varianty(cenik_krovu, technik, admin):  # noqa: F811
    cislo = _kalkulace(technik)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nova", data={"varianta": "bez izolace"})
    assert technik.post(f"/poptavky/{cislo}/kalkulace/2/zamitnout", data={"duvod": ""}).status_code == 400
    r = technik.post(f"/poptavky/{cislo}/kalkulace/2/zamitnout", data={"duvod": "klient nechce"}, follow_redirects=False)
    assert r.status_code == 303
    t = technik.get(f"/poptavky/{cislo}/kalkulace/2").text
    assert "Varianta zamítnuta" in t and "klient nechce" in t and "Schválit kalkulaci" not in t
    assert admin.post(f"/poptavky/{cislo}/kalkulace/2/schvalit").status_code == 409
    assert technik.post(f"/poptavky/{cislo}/kalkulace/2/prepocitat").status_code == 409
    assert 'class="zamitnuta"' in technik.get(f"/poptavky/{cislo}").text
    assert "Zamítnuto" in technik.get(f"/api/panel?cesta=/poptavky/{cislo}/kalkulace/2").text
    technik.post(f"/poptavky/{cislo}/kalkulace/2/vratit-zamitnuti")
    assert "Schválit kalkulaci" in admin.get(f"/poptavky/{cislo}/kalkulace/2").text


def test_vysypat_kos_poptavek(cenik_krovu, technik, admin):  # noqa: F811
    from app import db
    a = _kalkulace(technik)
    zid = int(re.search(r'href="/firmy/(\d+)"', technik.get(f"/api/panel?cesta=/poptavky/{a}").text).group(1))
    r = technik.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email"}, follow_redirects=False)
    b = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    for c in (a, b):
        admin.post("/poptavky/hromadne", data={"akce": "smazat", "cisla": [c]})
    # jen administrátor
    assert technik.post("/kos/poptavka/vysypat", data={"zpet": "/poptavky?slozka=kos"}).status_code == 403
    # poptávka se zakázkou se nesmaže
    with db.spojeni() as conn:
        conn.execute("UPDATE kalkulace SET stav = 'schvaleno' WHERE poptavka_id = (SELECT id FROM poptavka WHERE cislo = %s)",
                     (a,))
    admin.post(f"/poptavky/hromadne", data={"akce": "obnovit_kos", "cisla": [a]})
    admin.post(f"/poptavky/{a}/kalkulace/1/prijato")
    admin.post("/poptavky/hromadne", data={"akce": "smazat", "cisla": [a]})
    r = admin.post("/kos/poptavka/vysypat", data={"zpet": "/poptavky?slozka=kos"}, follow_redirects=False)
    assert "Trvale%20smaz%C3%A1no%3A%201" in r.headers["location"]
    with db.spojeni() as conn:
        zbyle = {x["cislo"] for x in conn.execute("SELECT cislo FROM poptavka").fetchall()}
        assert a in zbyle and b not in zbyle
        assert conn.execute("SELECT count(*) AS n FROM audit WHERE objekt = 'poptavka' AND objekt_id = %s "
                            "AND akce = 'trvale_smazano'", (b,)).fetchone()["n"] == 1


def test_trvale_smazani_firmy_a_osoby(admin):
    from app import db
    from test_poptavky import zaloz_zakaznika, zid_z
    fid = zid_z(zaloz_zakaznika(admin, typ="firma", nazev="Koš s.r.o.", email="kos@example.cz"))
    with db.spojeni() as conn:
        oid = conn.execute("INSERT INTO osoba (jmeno, email) VALUES ('Jan Koš', 'jan@kos.cz') RETURNING id").fetchone()["id"]
        conn.execute("INSERT INTO kontakt (zakaznik_id, jmeno, osoba_id) VALUES (%s, 'Jan Koš', %s)", (fid, oid))
    # firma s poptávkou nejde, osoba jde
    admin.post("/poptavky/nova", data={"zakaznik_id": fid, "produkt": "krov", "zdroj": "email"})
    admin.post("/hromadne/firma/kos", data={"ids": [fid], "zpet": "/firmy"})
    admin.post("/hromadne/osoba/kos", data={"ids": [oid], "zpet": "/osoby"})
    assert "Vysypat koš" in admin.get("/firmy?kos=1").text
    r = admin.post("/hromadne/firma/trvale", data={"ids": [fid], "zpet": "/firmy?kos=1"}, follow_redirects=False)
    assert "pon" in r.headers["location"]                     # ponecháno – má poptávky
    admin.post("/kos/osoba/vysypat", data={"zpet": "/osoby?kos=1"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM zakaznik WHERE id = %s", (fid,)).fetchone()["n"] == 1
        assert conn.execute("SELECT count(*) AS n FROM osoba WHERE id = %s", (oid,)).fetchone()["n"] == 0
