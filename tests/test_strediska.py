"""Střediska: sklady pod středisky, přiřazení uživatelů, přepínač v záhlaví, filtrování skladu, výroby, nákupu
a zakázek; fronta = společná priorita, pohled střediska."""
from app import db, strediska
from conftest import prihlas
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_sklad import _karta, kurz_cnb, skladnik  # noqa: F401  (fixtures)
from test_vyroba import _zakazka, planovac  # noqa: F401  (fixture)


def _id(kod):
    with db.spojeni() as conn:
        return conn.execute("SELECT id FROM stredisko WHERE kod = %s", (kod,)).fetchone()["id"]


def _sklad(kod):
    with db.spojeni() as conn:
        return conn.execute("SELECT id FROM sklad WHERE kod = %s", (kod,)).fetchone()["id"]


def test_sprava_stredisek_a_skladu(admin, technik):  # noqa: F811
    rym, sni = _id("RYM"), _id("SNI")
    with db.spojeni() as conn:
        sk = {s["kod"]: s for s in strediska.sklady(conn)}
    assert sk["RYM"]["stredisko_id"] == rym and sk["SNI"]["stredisko_id"] == sni and sk["SNI"]["zeme"] == "SK"
    r = admin.post("/strediska/nove", data={"kod": "olo", "nazev": "Olomouc", "zeme": "CZ", "mena": "CZK",
                                            "adresa": "Olomouc", "poradi": "3"}, follow_redirects=False)
    assert r.status_code == 303
    olo = _id("OLO")
    assert "Olomouc" in admin.get(f"/strediska/{olo}").text
    with db.spojeni() as conn:
        assert [s["kod"] for s in strediska.sklady(conn, [olo])] == ["OLO"]
    assert admin.post("/strediska/nove", data={"kod": "OLO", "nazev": "x", "zeme": "CZ", "mena": "CZK"}).status_code == 409
    assert admin.post(f"/strediska/{olo}/sklad", data={"kod": "OLO2", "nazev": "Olomouc – hala 2"}).status_code == 200
    assert technik.get("/strediska").status_code == 403
    assert "Olomouc" in admin.get("/strediska").text
    # přepínač má všechna střediska (admin)
    assert "Všechna střediska" in admin.get("/sklad").text


def test_pristup_a_prepinac(klient, admin, technik, planovac, skladnik, novy_klient, prijem_zapnuty):  # noqa: F811
    rym, sni = _id("RYM"), _id("SNI")
    kid = _karta(skladnik)
    skladnik.post(f"/sklad/karta/{kid}/prijem", data={"druh": "pocatek", "sklad_id": _sklad("RYM"), "mnozstvi": "1"})
    skladnik.post(f"/sklad/karta/{kid}/prijem", data={"druh": "pocatek", "sklad_id": _sklad("SNI"), "mnozstvi": "2"})
    z = _zakazka(klient, technik, "schodiste", "OWF-26-0920")
    with db.spojeni() as conn:
        assert conn.execute("SELECT stredisko_id FROM zakazka WHERE cislo = %s", (z,)).fetchone()["stredisko_id"] == rym

    # skladník ze Sniny: přiřazené jen Snina
    admin.post("/uzivatele/pozvat", data={"email": "sklad.sk@comfort-group.cz", "jmeno": "Ján Sklad", "role": ["sklad"],
                                          "stredisko": [str(sni)]})
    sk_sk = novy_klient()
    prihlas(sk_sk, "sklad.sk@comfort-group.cz")
    t = sk_sk.get("/sklad").text
    assert "Snina (SK)" in t and "stav · rez. · volné" in t and t.count("stav · rez. · volné") == 1
    assert "Všechna střediska" not in t and "stredisko-jedno" in t
    assert sk_sk.post(f"/sklad/karta/{kid}/prijem", data={"sklad_id": _sklad("RYM"), "mnozstvi": "1"}).status_code == 403
    assert sk_sk.post(f"/sklad/karta/{kid}/prijem", data={"sklad_id": _sklad("SNI"), "mnozstvi": "1"}).status_code == 200
    assert z not in sk_sk.get("/zakazky").text
    assert sk_sk.get(f"/zakazky/{z}").status_code == 403
    assert sk_sk.post("/nakup/objednavky/nova", data={"dodavatel_id": "1", "sklad_id": _sklad("RYM")}).status_code == 403
    # přepnout na nepřístupné středisko nejde – zůstane Snina
    sk_sk.post("/stredisko/prepnout", data={"stredisko": str(rym), "zpet": "/sklad"})
    assert sk_sk.get("/sklad").text.count("stav · rez. · volné") == 1

    # admin přepne na Sninu → jen sklad a zdroje Sniny; zpět na všechna
    r = admin.post("/stredisko/prepnout", data={"stredisko": str(sni), "zpet": "/zdroje?vse=1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/zdroje?vse=1"
    t = admin.get("/zdroje").text
    assert "PR-07" in t and "PR-01" not in t
    assert admin.get("/sklad").text.count("stav · rez. · volné") == 1
    assert z not in admin.get("/zakazky").text
    # operace zakázky na pracovišti ve Snině → zakázka je vidět i ve Snině (hlavní středisko zůstává Rýmařov)
    with db.spojeni() as conn:
        pr07 = conn.execute("SELECT id FROM zdroj WHERE kod = 'PR-07'").fetchone()["id"]
    technik.post(f"/zakazky/{z}/operace", data={"h_formatovani": "6", "z_formatovani": str(pr07), "h_baleni": "2"})
    assert z in admin.get("/zakazky").text
    assert sk_sk.get(f"/zakazky/{z}").status_code == 200
    admin.post("/stredisko/prepnout", data={"stredisko": "vse", "zpet": "/"})
    assert admin.get("/sklad").text.count("stav · rez. · volné") == 2

    # změna hlavního střediska zakázky přehodí výrobní sklad do střediska
    technik.post(f"/zakazky/{z}/nastaveni", data={"stredisko_id": str(sni), "sklad_id": str(_sklad("RYM"))})
    with db.spojeni() as conn:
        r = conn.execute("SELECT stredisko_id, sklad_id FROM zakazka WHERE cislo = %s", (z,)).fetchone()
    assert r["stredisko_id"] == sni and r["sklad_id"] == _sklad("SNI")

    # uživatel bez přiřazení vidí všechna (v Uživatelích označeno)
    assert "bez omezení" in admin.get("/uzivatele").text


def test_fronta_posun_v_pohledu_strediska(klient, admin, technik, planovac, prijem_zapnuty):  # noqa: F811
    sni = _id("SNI")
    a = _zakazka(klient, technik, "schodiste", "OWF-26-0931")
    b = _zakazka(klient, technik, "stoly", "OWF-26-0932")
    c = _zakazka(klient, technik, "postele", "OWF-26-0933")
    with db.spojeni() as conn:
        pr07 = conn.execute("SELECT id FROM zdroj WHERE kod = 'PR-07'").fetchone()["id"]
    technik.post(f"/zakazky/{a}/operace", data={"h_formatovani": "4", "z_formatovani": str(pr07)})
    technik.post(f"/zakazky/{b}/operace", data={"h_formatovani": "4"})                        # Rýmařov
    technik.post(f"/zakazky/{c}/operace", data={"h_formatovani": "4", "z_formatovani": str(pr07)})
    for x in (a, b, c):
        planovac.post(f"/vyroba/fronta/{x}/zaradit")
    planovac.post("/stredisko/prepnout", data={"stredisko": str(sni), "zpet": "/vyroba"})
    t = planovac.get("/vyroba").text
    assert a in t and c in t and b not in t
    # v pohledu Sniny: C o jedno výš = těsně před A (B z Rýmařova zůstane za nimi)
    planovac.post(f"/vyroba/fronta/{c}/posun", data={"kam": "nahoru", "vedle": a})
    with db.spojeni() as conn:
        poradi = [r["cislo"] for r in conn.execute("SELECT cislo FROM zakazka WHERE fronta_poradi IS NOT NULL "
                                                   "ORDER BY fronta_poradi").fetchall()]
    assert poradi == [c, a, b]
    assert planovac.get("/vyroba/vytizeni").status_code == 200
