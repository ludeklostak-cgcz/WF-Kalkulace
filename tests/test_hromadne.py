import io
import json

from openpyxl import load_workbook

from app import db
from test_poptavky import obchod, zaloz_zakaznika, zid_z  # noqa


def _firmy(obchod):  # noqa: F811
    a = zid_z(zaloz_zakaznika(obchod, nazev="Novák Jan", email="jan.novak@example.cz", telefon="+420777111222"))
    b = zid_z(zaloz_zakaznika(obchod, nazev="Dvořák Petr", email="petr.dvorak@example.cz", telefon="+420777333444"))
    return a, b


def test_archiv_kos_obnoveni_a_prava(admin, obchod):  # noqa: F811
    a, b = _firmy(obchod)
    s = admin.get("/firmy").text
    assert 'data-hromadne="firma"' in s and f'data-id="{a}"' in s and "GDPR" in s
    # obchodník: archiv ano, koš podle práva mazání, GDPR a obnovení ne
    assert "GDPR" not in obchod.get("/firmy").text
    assert obchod.post("/hromadne/firma/gdpr", data={"ids": [a]}).status_code == 403
    r = admin.post("/hromadne/firma/archivovat", data={"ids": [a, b], "zpet": "/firmy?q=x"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/firmy?q=x&zprava=")
    assert "Novák Jan" not in admin.get("/firmy").text and "Novák Jan" in admin.get("/firmy?neaktivni=1").text
    admin.post("/hromadne/firma/aktivovat", data={"ids": [a]})
    admin.post("/hromadne/firma/kos", data={"ids": [b]})
    s = admin.get("/firmy?neaktivni=1").text
    assert "Novák Jan" in s and "Dvořák Petr" not in s and "Koš (1)" in s
    assert "Dvořák Petr" in admin.get("/firmy?kos=1").text
    assert "Dvořák Petr" not in obchod.get("/firmy?kos=1").text          # koš vidí jen administrátor
    assert obchod.post("/hromadne/firma/obnovit", data={"ids": [b]}).status_code == 403
    admin.post("/hromadne/firma/obnovit", data={"ids": [b]})
    assert "Dvořák Petr" in admin.get("/firmy").text
    assert admin.post("/hromadne/firma/neco", data={"ids": [a]}).status_code == 404
    assert admin.post("/hromadne/firma/kos", data={}).status_code == 400
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM audit WHERE objekt = 'zakaznik' AND akce = 'smazani'").fetchone()["n"] == 1


def test_gdpr_anonymizace_soukrome_osoby(admin, obchod):  # noqa: F811
    a, b = _firmy(obchod)
    obchod.post("/poptavky/nova", data={"zakaznik_id": a, "produkt": "krov", "zdroj": "email", "misto": "Lipová 12, Brno",
                                        "popis": "Krov na rodinný dům pana Nováka"})
    with db.spojeni() as conn:
        conn.execute("INSERT INTO marketing_souhlas (kanal, adresa, zdroj) VALUES ('email', 'jan.novak@example.cz', 'test')")
        conn.execute("INSERT INTO sms_zprava (smer, telefon, text, stav, firma_id, vytvoril) VALUES "
                     "('out', '+420777111222', 'Dobrý den pane Nováku', 'doruceno', %s, 'x')", (a,))
    r = admin.post("/hromadne/firma/gdpr", data={"ids": [a], "zpet": "/firmy"}, follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (a,)).fetchone()
        assert z["nazev"] == f"Anonymizováno {a}" and z["email"] is None and z["telefon"] == "" and z["anonymizovano"]
        p = conn.execute("SELECT * FROM poptavka WHERE zakaznik_id = %s", (a,)).fetchone()
        assert p["popis"] == "" and p["misto"] == "" and p["cislo"]          # poptávka zůstala
        assert not conn.execute("SELECT 1 FROM marketing_souhlas WHERE adresa = 'jan.novak@example.cz'").fetchone()
        assert conn.execute("SELECT text FROM sms_zprava WHERE firma_id = %s", (a,)).fetchone()["text"] == "[anonymizováno]"
        k = conn.execute("SELECT * FROM kontakt WHERE zakaznik_id = %s", (a,)).fetchall()
        assert all(x["email"] is None and x["jmeno"].startswith("Anonymizováno") for x in k)
        assert not conn.execute("SELECT 1 FROM audit WHERE objekt = 'zakaznik' AND objekt_id = %s AND "
                                "(stare::text ILIKE '%%novak%%' OR nove::text ILIKE '%%novak%%')", (str(a),)).fetchone()
        druha = conn.execute("SELECT nazev FROM zakaznik WHERE id = %s", (b,)).fetchone()["nazev"]
    assert druha == "Dvořák Petr"
    # opakovaná anonymizace nic nezmění
    r = admin.post("/hromadne/firma/gdpr", data={"ids": [a], "zpet": "/firmy"}, follow_redirects=False)
    assert "0%20z%201" in r.headers["location"]


def test_export_xlsx_a_csv(admin, obchod):  # noqa: F811
    data = {"nazev": "Firmy", "hlavicky": json.dumps(["Firma", "Poptávek", "Založeno"]),
            "radky": json.dumps([["Novák Jan", "3", "2026-12-11"], ["Dvořák Petr", "1,5", "11. 12. 2026"]])}
    r = admin.post("/hromadne/export", data={**data, "format": "xlsx"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    assert "Firmy_" in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [c.value for c in ws[1]] == ["Firma", "Poptávek", "Založeno"]
    assert ws["B2"].value == 3 and ws["B3"].value == 1.5 and ws["C2"].value.year == 2026
    r = admin.post("/hromadne/export", data={**data, "format": "csv"})
    assert r.content.decode("utf-8-sig").splitlines()[0] == "Firma;Poptávek;Založeno"
    assert obchod.post("/hromadne/export", data={**data, "format": "csv"}).status_code in (200, 403)


def test_uzivatele_aktivity_sms_marketing(admin, obchod):  # noqa: F811
    r = admin.post("/hromadne/uzivatel/archivovat", data={"ids": ["admin@comfort-group.cz", "petra@comfort-group.cz"]},
                   follow_redirects=False)
    assert r.status_code == 303                                    # sám sebe nevypne, Petru ano
    with db.spojeni() as conn:
        assert conn.execute("SELECT aktivni FROM uzivatel WHERE email = 'admin@comfort-group.cz'").fetchone()["aktivni"]
        assert not conn.execute("SELECT aktivni FROM uzivatel WHERE email = 'petra@comfort-group.cz'").fetchone()["aktivni"]
        aid = conn.execute("INSERT INTO aktivita (druh, nazev, resitel, vytvoril) VALUES ('ukol', 'Zavolat', "
                           "'admin@comfort-group.cz', 'admin@comfort-group.cz') RETURNING id").fetchone()["id"]
        sid = conn.execute("INSERT INTO sms_zprava (smer, telefon, text, stav, vytvoril) VALUES ('out', '+420777000111', "
                           "'Ahoj', 'fronta', 'x') RETURNING id").fetchone()["id"]
    assert 'data-hromadne="aktivita"' in admin.get("/ukoly?kdo=vse").text
    admin.post("/hromadne/aktivita/splnit", data={"ids": [aid]})
    admin.post("/hromadne/sms/zrusit", data={"ids": [sid]})
    admin.post("/hromadne/marketing_adresa/odhlasit", data={"ids": ["email:jana@example.cz", "neplatne"]})
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM aktivita WHERE id = %s", (aid,)).fetchone()["stav"] == "hotovo"
        assert conn.execute("SELECT stav FROM sms_zprava WHERE id = %s", (sid,)).fetchone()["stav"] == "zruseno"
        assert conn.execute("SELECT 1 FROM marketing_odhlaseni WHERE adresa = 'jana@example.cz'").fetchone()
    assert 'data-hromadne="marketing_adresa"' in admin.get("/marketing/odhlaseni").text


def test_kos_produktu_a_osob(admin):
    with db.spojeni() as conn:
        kid = conn.execute("INSERT INTO skladova_karta (kod, nazev) VALUES ('TST-1', 'Testovací hranol') RETURNING id"
                           ).fetchone()["id"]
        oid = conn.execute("INSERT INTO osoba (jmeno, email) VALUES ('Malá Eva', 'eva@example.cz') RETURNING id").fetchone()["id"]
    assert "Testovací hranol" in admin.get("/produkty").text
    admin.post("/hromadne/produkt/kos", data={"ids": [kid]})
    assert "Testovací hranol" not in admin.get("/produkty?neaktivni=1").text
    assert "Testovací hranol" in admin.get("/produkty?kos=1").text
    admin.post("/hromadne/osoba/gdpr", data={"ids": [oid]})
    s = admin.get("/osoby?neaktivni=1").text
    assert "Malá Eva" not in s and f"Anonymizováno {oid}" in s
