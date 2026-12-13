"""Vlastník karty: nikdy prázdný, mění ho jen oprávněný, vlastník dostane správu svého záznamu."""
from app import db, vlastnik
from conftest import prihlas
from test_kalkulace import poptavka_krovu


def _uzivatel(admin, novy_klient, email, role):
    admin.post("/uzivatele/pozvat", data={"email": email, "jmeno": email.split("@")[0].title(), "role": [role]})
    k = novy_klient()
    prihlas(k, email)
    return k


def _poptavka(cislo):
    with db.spojeni() as conn:
        return conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()


def test_poptavka_ma_vzdy_vlastnika(admin):
    cislo = poptavka_krovu(admin)
    assert _poptavka(cislo)["obchodnik"] == "admin@comfort-group.cz"          # výchozí (není-li výchozí obchodník uživatel)
    admin.post(f"/poptavky/{cislo}", data={"produkt": "krov", "zdroj": "email", "obchodnik": ""})
    assert _poptavka(cislo)["obchodnik"] == "admin@comfort-group.cz"          # vymazat nejde
    with db.spojeni() as conn:                                               # ani přímo v databázi (převody, importy)
        conn.execute("UPDATE poptavka SET obchodnik = NULL WHERE cislo = %s", (cislo,))
    assert _poptavka(cislo)["obchodnik"] == "admin@comfort-group.cz"


def test_vychozi_obchodnik_z_nastaveni(admin, novy_klient):
    _uzivatel(admin, novy_klient, "petra@comfort-group.cz", "obchodnik")
    admin.post("/nastaveni", data={"zalozka": "firma", "firma_vychozi_obchodnik": "petra@comfort-group.cz"})
    cislo = poptavka_krovu(admin)
    assert _poptavka(cislo)["obchodnik"] == "petra@comfort-group.cz"


def test_vlastnik_ziska_spravu_ne_prideleni(admin, novy_klient):
    ctenar = _uzivatel(admin, novy_klient, "ctenar@comfort-group.cz", "ctenar")
    moje, cizi = poptavka_krovu(admin), None
    r = admin.post("/poptavky/nova", data={"zakaznik_id": _poptavka(moje)["zakaznik_id"], "produkt": "pergola",
                                           "zdroj": "email"}, follow_redirects=False)
    cizi = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    # technik = čtenář (výběr nabízí každého, kdo smí modul číst)
    with db.spojeni() as conn:
        assert "ctenar@comfort-group.cz" in {x["email"] for x in vlastnik.lide_s_pravem(conn, "kalkulace")}
    admin.post(f"/poptavky/{moje}", data={"produkt": "krov", "zdroj": "email", "obchodnik": "admin@comfort-group.cz",
                                          "technik": "ctenar@comfort-group.cz"})
    assert _poptavka(moje)["technik"] == "ctenar@comfort-group.cz"
    # svoji poptávku smí upravit, cizí ne
    assert ctenar.post(f"/poptavky/{moje}", data={"produkt": "krov", "zdroj": "email", "misto": "Brno"},
                       follow_redirects=False).status_code == 303
    assert _poptavka(moje)["misto"] == "Brno"
    assert ctenar.post(f"/poptavky/{cizi}", data={"produkt": "pergola", "zdroj": "email", "misto": "X"},
                       follow_redirects=False).status_code == 403
    # přidělení ani mazání tím nezíská
    ctenar.post(f"/poptavky/{moje}", data={"produkt": "krov", "zdroj": "email", "misto": "Brno",
                                           "obchodnik": "ctenar@comfort-group.cz"})
    assert _poptavka(moje)["obchodnik"] == "admin@comfort-group.cz"
    assert ctenar.post("/vlastnik", data={"cesta": f"/poptavky/{moje}", "email": "ctenar@comfort-group.cz"}).status_code == 403
    assert ctenar.post("/poptavky/hromadne", data={"akce": "smazat", "cisla": [moje]}).status_code == 403
    assert "Vlastník (obchodník)" in ctenar.get(f"/api/panel?cesta=/poptavky/{moje}").text


def test_zmena_vlastnika_v_panelu(admin, novy_klient):
    _uzivatel(admin, novy_klient, "petra@comfort-group.cz", "obchodnik")
    cislo = poptavka_krovu(admin)
    h = admin.get(f"/api/panel?cesta=/poptavky/{cislo}").text
    assert 'action="/vlastnik"' in h and "Petra" in h
    r = admin.post("/vlastnik", data={"cesta": f"/poptavky/{cislo}", "email": "petra@comfort-group.cz"}, follow_redirects=False)
    assert r.status_code == 303 and _poptavka(cislo)["obchodnik"] == "petra@comfort-group.cz"
    assert "Obchodník: Petra" in admin.get(f"/api/panel?cesta=/poptavky/{cislo}").text      # v historii
    assert admin.post("/vlastnik", data={"cesta": f"/poptavky/{cislo}", "email": "nikdo@x.cz"}).status_code == 400


def test_firma_a_osoba_maji_vlastnika(admin):
    from test_poptavky import zaloz_zakaznika, zid_z
    fid = zid_z(zaloz_zakaznika(admin, typ="firma", nazev="Vlastník s.r.o.", email="v@example.cz"))
    with db.spojeni() as conn:
        assert conn.execute("SELECT vlastnik FROM zakaznik WHERE id = %s", (fid,)).fetchone()["vlastnik"] == "admin@comfort-group.cz"
        oid = conn.execute("INSERT INTO osoba (jmeno, vytvoril) VALUES ('Jan', 'raynet-import') RETURNING vlastnik").fetchone()
        assert oid["vlastnik"] == "admin@comfort-group.cz"
    assert "Vlastník firmy" in admin.get(f"/api/panel?cesta=/firmy/{fid}").text
