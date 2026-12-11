"""Role a práva: matice moduly × akce s rozsahem, zvláštní práva, výjimky u uživatele, rozsah „jen moje“."""
from app import db, prava
from conftest import prihlas
from test_poptavky import ROK, obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)


def _pozvi(admin, novy_klient, email, role):
    admin.post("/uzivatele/pozvat", data={"email": email, "role": role})
    k = novy_klient()
    prihlas(k, email)
    return k


def test_vychozi_matice_odpovida_migraci(klient):
    with db.spojeni() as conn:
        v_db = {(r["role"], r["modul"], r["akce"], r["rozsah"])
                for r in conn.execute("SELECT role, modul, akce, rozsah FROM role_pravo").fetchall()}
        role = {r["kod"] for r in conn.execute("SELECT kod FROM role").fetchall()}
    assert v_db == set(prava.vychozi_radky())
    assert {"admin", "obchodnik", "technik", "sklad", "ctenar"} <= role
    # bez DB (testy/skripty) platí stejná výchozí matice
    assert prava.smi({"role": ["sklad"]}, "sklad", "zapis")
    assert not prava.smi({"role": ["ctenar"]}, "poptavky", "zapis")
    assert prava.zvlastni({"role": ["admin"]}, "vyjimka_zalohy")


def test_stranky_role_jen_pro_spravu(admin, obchod):
    r = admin.get("/role")
    assert r.status_code == 200 and "Obchodník" in r.text and "Nová role" in r.text
    assert admin.get("/role/obchodnik").status_code == 200
    d = admin.get("/role/admin").text
    assert "nejde měnit" in d and "Uložit práva role" not in d
    assert admin.get("/role/uzivatel?email=petra@comfort-group.cz").status_code == 200
    assert "Práva a výjimky" in admin.get("/uzivatele/detail?email=admin@comfort-group.cz").text
    assert obchod.get("/role").status_code == 403
    assert obchod.post("/role/nova", data={"nazev": "X", "kod": "x"}).status_code == 403


def test_nova_role_matice_a_vyjimky(admin, novy_klient):
    r = admin.post("/role/nova", data={"nazev": "Vedoucí Snina", "kod": "vedouci", "podle": "ctenar"},
                   follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/role/vedouci")
    with db.spojeni() as conn:
        assert prava.matice_role(conn, "vedouci") == prava.matice_role(conn, "ctenar")      # převzato
    # jen čtení poptávek (vše) a zápis do skladu; zvláštní právo tisk
    r = admin.post("/role/vedouci", data={"nazev": "Vedoucí Snina", "popis": "test", "p__poptavky__cteni": "vse",
                                          "p__sklad__cteni": "stredisko", "p__sklad__zapis": "stredisko",
                                          "z__tisk": "1"}, follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        m = prava.matice_role(conn, "vedouci")
    assert m == {("poptavky", "cteni"): "vse", ("sklad", "cteni"): "stredisko", ("sklad", "zapis"): "stredisko",
                 ("*", "tisk"): "vse"}
    # neplatný rozsah (kategorie umí jen „vše“)
    assert admin.post("/role/vedouci", data={"nazev": "V", "p__poptavky__cteni": "stredisko"}).status_code == 400
    k = _pozvi(admin, novy_klient, "vedouci@comfort-group.cz", ["vedouci"])
    assert k.get("/poptavky").status_code == 200
    assert k.get("/kalkulace").status_code == 403
    assert k.get("/sklad").status_code == 200
    # výjimky: odebrat poptávky, přidat čtení kalkulací a výjimku brány zálohy
    admin.post("/role/uzivatel", data={"email": "vedouci@comfort-group.cz", "p__poptavky__cteni": "zadne",
                                       "p__kalkulace__cteni": "vse", "z__vyjimka_zalohy": "pridat",
                                       "z__tisk": "odebrat"})
    assert k.get("/poptavky").status_code == 403
    assert k.get("/kalkulace").status_code == 200
    with db.spojeni() as conn:
        u = dict(conn.execute("SELECT * FROM uzivatel WHERE email = 'vedouci@comfort-group.cz'").fetchone())
        ef = prava.efektivni(conn, u)
    assert ef.get(("*", "vyjimka_zalohy")) == "vse" and ("*", "tisk") not in ef
    s = admin.get("/role/uzivatel?email=vedouci@comfort-group.cz").text
    assert "role: " in s and "výjimek" in admin.get("/uzivatele").text
    # role v užívání ani systémová role nejde smazat; admin nejde upravit
    assert admin.post("/role/vedouci/smazat").status_code == 409
    assert admin.post("/role/ctenar/smazat").status_code == 409
    assert admin.post("/role/admin", data={"nazev": "Admin"}).status_code == 409
    admin.post("/role/nova", data={"nazev": "Pokus", "kod": "pokus"})
    assert admin.post("/role/pokus/smazat", follow_redirects=False).status_code == 303
    with db.spojeni() as conn:
        assert conn.execute("SELECT 1 FROM role WHERE kod = 'pokus'").fetchone() is None


def test_rozsah_jen_moje(admin, obchod, novy_klient):
    zid = zid_z(zaloz_zakaznika(obchod))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email",
                                        "obchodnik": "petra@comfort-group.cz"})
    admin.post("/role/nova", data={"nazev": "Externista", "kod": "externista"})
    admin.post("/role/externista", data={"nazev": "Externista", "p__poptavky__cteni": "moje",
                                         "p__poptavky__zapis": "moje", "p__zakaznici__cteni": "vse"})
    k = _pozvi(admin, novy_klient, "ext@comfort-group.cz", ["externista"])
    cizi = f"P-{ROK:02d}-0001"
    assert k.get("/poptavky").status_code == 200
    assert cizi not in k.get("/poptavky").text                    # cizí poptávku v seznamu nevidí
    assert k.get(f"/poptavky/{cizi}").status_code == 403         # ani v detailu
    assert obchod.get(f"/poptavky/{cizi}").status_code == 200
    # svoji (založil ji) vidí
    k.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "pergola", "zdroj": "telefon"})
    moje = f"P-{ROK:02d}-0002"
    assert moje in k.get("/poptavky").text
    assert k.get(f"/poptavky/{moje}").status_code == 200
