"""CRM: firmy místo zákazníků a dodavatelů, vztahy, adresy, osoby u více firem, kredit, dokumenty, sloučení v migraci."""
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app import db, firmy, pravidla
from conftest import URL, prihlas
from test_poptavky import obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)
from test_sklad import kurz_cnb, skladnik  # noqa: F401  (fixtures)

MIGRACE = sorted((Path(__file__).parent.parent / "migrace").glob("*.sql"))


def test_migrace_slouci_zakazniky_a_dodavatele_podle_ico():
    with psycopg.connect(URL, autocommit=True, row_factory=dict_row) as c:
        for f in MIGRACE:
            if f.stem >= "022":
                break
            c.execute(f.read_text(encoding="utf-8"))
        c.execute("INSERT INTO zakaznik (typ, nazev, ico, adresa, vytvoril) VALUES "
                  "('firma', 'Jafholz s.r.o.', '25834754', 'Průmyslová 5, 190 17 Praha', 'x'), "
                  "('osoba', 'Novák Jan', NULL, '', 'x')")
        c.execute("INSERT INTO kontakt (zakaznik_id, jmeno, email) VALUES (1, 'Petr Dřevař', 'petr@jafholz.cz'), "
                  "(2, 'Novák Jan', 'jan@novak.cz'), (1, 'Jan Novák', 'jan@novak.cz')")
        c.execute("INSERT INTO dodavatel (nazev, ico, email, dodaci_lhuta_tydny) VALUES "
                  "('Jafholz', '25834754', 'obj@jafholz.cz', 4), ('Würth', '', 'Obj@Wurth.cz', 2)")
        c.execute(MIGRACE[[f.stem[:3] for f in MIGRACE].index("022")].read_text(encoding="utf-8"))
        firmy_db = {r["nazev"]: r for r in c.execute(
            "SELECT z.*, array(SELECT h.kod FROM firma_vztah fv JOIN ciselnik_hodnota h ON h.id = fv.vztah_id "
            "WHERE fv.firma_id = z.id ORDER BY h.poradi) AS vztahy FROM zakaznik z").fetchall()}
        assert set(firmy_db) == {"Jafholz s.r.o.", "Novák Jan", "Würth"}                  # Jafholz sloučen
        assert firmy_db["Jafholz s.r.o."]["vztahy"] == ["zakaznik", "dodavatel"]
        assert firmy_db["Würth"]["vztahy"] == ["dodavatel"] and firmy_db["Würth"]["email"] == "obj@wurth.cz"
        d = {r["nazev"]: r for r in c.execute("SELECT * FROM dodavatel").fetchall()}
        assert d["Jafholz"]["firma_id"] == firmy_db["Jafholz s.r.o."]["id"]
        a = c.execute("SELECT * FROM firma_adresa").fetchall()
        assert len(a) == 1 and a[0]["ulice"] == "Průmyslová 5, 190 17 Praha"
        # stejný e-mail = jedna osoba u dvou firem; první kontakt firmy je hlavní
        assert c.execute("SELECT count(*) AS n FROM osoba").fetchone()["n"] == 2
        assert c.execute("SELECT count(DISTINCT osoba_id) AS n FROM kontakt WHERE email = 'jan@novak.cz'").fetchone()["n"] == 1
        assert c.execute("SELECT count(*) AS n FROM kontakt WHERE hlavni").fetchone()["n"] == 2
        # název firmy se propisuje do nákupu i karet
        c.execute("UPDATE zakaznik SET nazev = 'Jafholz CZ s.r.o.' WHERE id = %s", (firmy_db["Jafholz s.r.o."]["id"],))
        assert c.execute("SELECT nazev FROM dodavatel WHERE ico = '25834754'").fetchone()["nazev"] == "Jafholz CZ s.r.o."


def test_seznam_karta_a_presmerovani(admin, obchod):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Stavby Kopecký s.r.o.", ico="27082440",
                                adresa="Lipová 12, 405 02 Děčín"))
    r = obchod.get(f"/zakaznici/{zid}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/firmy/{zid}"
    assert obchod.get("/zakaznici", follow_redirects=False).headers["location"] == "/firmy?vztah=zakaznik"
    t = obchod.get(f"/firmy/{zid}").text
    for zalozka in ("Základ", "Osoby", "Adresy", "Obchod", "Nákup", "Kredit a platby", "Ceník", "Komunikace a úkoly",
                    "Reklamace", "Servis", "Historie", "Dokumenty"):
        assert f"{zalozka}" in t
    assert "Lipová 12" in t and "405 02" in t                                     # sídlo z textu
    assert "Stavby Kopecký" in obchod.get("/firmy?vztah=zakaznik&q=děčín").text
    assert "Stavby Kopecký" not in obchod.get("/firmy?vztah=dodavatel").text
    assert obchod.get("/firmy/999999").status_code == 404


def test_zaklad_vztahy_dodavatel_a_adresy(admin, obchod, skladnik):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Pila Hrubý", ico="", email="pila@hruby.cz", adresa=""))
    with db.spojeni() as conn:
        zak, dod, b2b = (firmy.kod_hodnoty(conn, "vztah_firmy", k) for k in ("zakaznik", "dodavatel", "b2b"))
        sidlo = firmy.kod_hodnoty(conn, "druh_adresy", "sidlo")
        dorucovaci = firmy.kod_hodnoty(conn, "druh_adresy", "dorucovaci")
    zaklad = {"typ": "firma", "nazev": "Pila Hrubý s.r.o.", "ico": "", "email": "pila@hruby.cz", "aktivni": "1",
              "datova_schranka": "ABC1D2E", "iban": "cz65 0800 0000 1920 0014 5399", "datum_zalozeni": "2004-03-01"}
    r = obchod.post(f"/firmy/{zid}/zaklad", data={**zaklad, "vztah": [str(zak), str(dod), str(b2b)]},
                    follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        z = firmy.firma(conn, zid)
        d = conn.execute("SELECT * FROM dodavatel WHERE firma_id = %s", (zid,)).fetchone()
    assert z["vztahy_kody"] == {"zakaznik", "dodavatel", "b2b"} and z["datova_schranka"] == "abc1d2e"
    assert z["iban"] == "CZ6508000000192000145399" and d["nazev"] == "Pila Hrubý s.r.o."
    assert "Pila Hrubý s.r.o." in skladnik.get("/api/vyber/dodavatel?q=hrub").text      # ve výběru dodavatelů
    assert obchod.post(f"/firmy/{zid}/zaklad", data={**zaklad, "vztah": []}).status_code == 400
    assert obchod.post(f"/firmy/{zid}/zaklad", data={**zaklad, "datova_schranka": "x", "vztah": [str(zak)]}).status_code == 400
    obchod.post(f"/firmy/{zid}/zaklad", data={**zaklad, "vztah": [str(zak)]})          # dodavatel odebrán → nákup vypnut
    with db.spojeni() as conn:
        assert conn.execute("SELECT aktivni FROM dodavatel WHERE firma_id = %s", (zid,)).fetchone()["aktivni"] is False
    # adresy: sídlo a doručovací, zakaznik.adresa = sídlo
    obchod.post(f"/firmy/{zid}/adresa", data={"druh_id": dorucovaci, "ulice": "Skladová 1", "mesto": "Brno", "psc": "60200"})
    obchod.post(f"/firmy/{zid}/adresa", data={"druh_id": sidlo, "ulice": "Lesní 7", "mesto": "Rýmařov", "psc": "795 01"})
    assert obchod.post(f"/firmy/{zid}/adresa", data={"druh_id": sidlo, "ulice": "x", "psc": "12"}).status_code == 400
    with db.spojeni() as conn:
        assert firmy.firma(conn, zid)["adresa"] == "Lesní 7, 795 01 Rýmařov"
        adr = firmy.adresy(conn, zid)
    assert [a["druh_kod"] for a in adr] == ["sidlo", "dorucovaci"] and adr[1]["psc"] == "602 00"
    obchod.post(f"/firmy/{zid}/adresa/{adr[0]['id']}/smazat")
    with db.spojeni() as conn:
        assert firmy.firma(conn, zid)["adresa"] == "Skladová 1, 602 00 Brno"
    assert "nová adresa" in obchod.get(f"/firmy/{zid}?tab=historie").text


def test_osoba_u_vice_firem(admin, obchod):  # noqa: F811
    a = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Investor A", email="a@investor.cz"))
    b = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Investor B", email="b@investor.cz"))
    obchod.post(f"/firmy/{a}/osoba", data={"jmeno": "Projektant Pavel", "email": "pavel@atelier.cz", "telefon": "777 111 222",
                                         "funkce": "projektant"})
    with db.spojeni() as conn:
        oid = conn.execute("SELECT id FROM osoba WHERE email = 'pavel@atelier.cz'").fetchone()["id"]
    # stejný e-mail podruhé jako nová osoba = chyba, existující jde přidat výběrem
    assert obchod.post(f"/firmy/{b}/osoba", data={"jmeno": "Pavel", "email": "pavel@atelier.cz"}).status_code == 409
    obchod.post(f"/firmy/{b}/osoba", data={"osoba_id": oid, "funkce": "autorský dozor", "pracovni_email": "pavel@b.cz",
                                         "hlavni": "1"})
    assert obchod.post(f"/firmy/{b}/osoba", data={"osoba_id": oid}).status_code == 409
    t = obchod.get(f"/osoby/{oid}").text
    assert "Investor A" in t and "Investor B" in t and "autorský dozor" in t
    assert "Investor A" in obchod.get(f"/firmy/{b}?tab=osoby").text                     # „další firmy“
    obchod.post(f"/osoby/{oid}", data={"jmeno": "Ing. Pavel Projektant", "email": "pavel@atelier.cz"})
    with db.spojeni() as conn:
        assert {r["jmeno"] for r in conn.execute("SELECT jmeno FROM kontakt WHERE osoba_id = %s", (oid,))} == \
            {"Ing. Pavel Projektant"}
        kid = conn.execute("SELECT id, hlavni FROM kontakt WHERE zakaznik_id = %s", (a,)).fetchone()
    assert kid["hlavni"]                                                              # první osoba firmy
    assert "Ing. Pavel Projektant" in obchod.get("/osoby?q=atelier").text
    assert "Investor B" in obchod.get("/api/vyber/firma?q=investor").text
    assert "Ing. Pavel" in obchod.get("/api/vyber/osoba?q=pavel").text
    obchod.post(f"/firmy/{a}/osoba/{kid['id']}/odebrat")
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM kontakt WHERE osoba_id = %s", (oid,)).fetchone()["n"] == 1
        assert conn.execute("SELECT 1 FROM osoba WHERE id = %s", (oid,)).fetchone()         # osoba zůstává
    # starý formulář kontaktu u zákazníka zakládá osobu také
    obchod.post(f"/zakaznici/{a}/kontakt", data={"jmeno": "Nová Jana", "email": "jana@investor.cz"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT 1 FROM osoba WHERE email = 'jana@investor.cz'").fetchone()


def test_kredit_pravo_a_kontrola_cribis(admin, obchod):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Velkoodběr s.r.o.", ico="27082440"))
    data = {"uverovy_limit": "250 000", "limit_mena": "CZK", "splatnost_dni": "14", "zaloha_procent": "30",
            "kredit_blokace": "1", "cribis_riziko": "stredni", "cribis_index": "4", "cribis_overeno": "2026-01-10",
            "cribis_lustrovat": "1"}
    assert obchod.post(f"/firmy/{zid}/kredit", data=data).status_code == 403            # obchodník bez práva
    t = obchod.get(f"/firmy/{zid}?tab=kredit").text
    assert "zvláštním právem" in t and 'name="cribis_lustrovat"' in t
    assert "nebyla prověřena" not in t                                  # bez zaškrtnuté Lustrace se termín nehlídá
    assert "Nápověda CRIBIS" in t and "minimální riziko" in t and "velmi stabilní" in t
    with db.spojeni() as conn:
        assert firmy.firma(conn, zid)["cribis_lustrovat"] is False      # výchozí: nezaškrtnuto
    assert admin.post(f"/firmy/{zid}/kredit", data=data).status_code == 200
    with db.spojeni() as conn:
        z = firmy.firma(conn, zid)
    assert float(z["uverovy_limit"]) == 250000 and z["splatnost_dni"] == 14 and z["kredit_blokace"]
    assert z["cribis_lustrovat"] is True
    t = admin.get(f"/firmy/{zid}?tab=kredit").text
    assert "kontrola po termínu" in t and "blokace" in t                                   # 10. 1. + 90 dní
    assert admin.post(f"/firmy/{zid}/kredit", data={**data, "splatnost_dni": "999"}).status_code == 400
    admin.post("/nastaveni/pravidla/cribis_kontrola", data={"aktivni": "1", "interval_dni": "730", "max_denne": "20"})
    assert "kontrola po termínu" not in admin.get(f"/firmy/{zid}").text
    admin.post(f"/firmy/{zid}/kredit", data={k: v for k, v in data.items() if k != "cribis_lustrovat"})
    with db.spojeni() as conn:
        assert firmy.firma(conn, zid)["cribis_lustrovat"] is False      # odškrtnutí se uloží
    assert "Pravidelná kontrola firem" in admin.get("/nastaveni/pravidla").text
    admin.post(f"/firmy/{zid}/cenik", data={"cenova_hladina": "B2B A", "sleva_procent": "12,5"})
    with db.spojeni() as conn:
        assert float(firmy.firma(conn, zid)["sleva_procent"]) == 12.5
    assert "kredit" in admin.get(f"/firmy/{zid}?tab=historie").text
    pravidla.vymaz_cache()


def test_dokumenty_a_prava(admin, obchod, novy_klient):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Smluvní partner"))
    r = obchod.post(f"/firmy/{zid}/dokument", files={"soubor": ("smlouva.pdf", b"%PDF-1.4 test", "application/pdf")},
                    data={"druh": "smlouva", "popis": "Rámcová smlouva"})
    assert r.status_code == 200 and "smlouva.pdf" in r.text
    with db.spojeni() as conn:
        did = str(conn.execute("SELECT id FROM priloha WHERE firma_id = %s", (zid,)).fetchone()["id"])
    s = obchod.get(f"/firmy/{zid}/dokument/{did}")
    assert s.status_code == 200 and s.content == b"%PDF-1.4 test"
    admin.post("/uzivatele/pozvat", data={"email": "cte@comfort-group.cz", "role": ["ctenar"]})
    ctenar = novy_klient()
    prihlas(ctenar, "cte@comfort-group.cz")
    assert ctenar.get(f"/firmy/{zid}").status_code == 200
    assert ctenar.post(f"/firmy/{zid}/dokument/{did}/smazat").status_code == 403
    assert ctenar.post(f"/firmy/{zid}/zaklad", data={"nazev": "x"}).status_code == 403
    assert "Nahrát dokument" not in ctenar.get(f"/firmy/{zid}?tab=dokumenty").text
    obchod.post(f"/firmy/{zid}/dokument/{did}/smazat")
    assert obchod.get(f"/firmy/{zid}/dokument/{did}").status_code == 404


def test_nova_firma_se_vztahem_a_dodavatel_z_nakupu(admin, obchod, skladnik):  # noqa: F811
    with db.spojeni() as conn:
        dod = firmy.kod_hodnoty(conn, "vztah_firmy", "dodavatel")
    assert "Vztah k firmě" in obchod.get("/zakaznici/novy?vztah=dodavatel").text
    r = obchod.post("/zakaznici/novy", data={"typ": "firma", "nazev": "Kování Plus", "vztah": [str(dod)]},
                    follow_redirects=False)
    fid = zid_z(r)
    with db.spojeni() as conn:
        assert firmy.firma(conn, fid)["vztahy_kody"] == {"dodavatel"}
        assert conn.execute("SELECT 1 FROM dodavatel WHERE firma_id = %s", (fid,)).fetchone()
    # dodavatel založený v nákupu (+ ve výběru) dostane firmu; stejné IČO jako zákazník = sloučí se
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Jafholz s.r.o.", ico="25834754"))
    skladnik.post("/api/vyber/dodavatel", json={"nazev": "Jafholz", "ico": "25834754", "dodaci_lhuta_tydny": "3"})
    with db.spojeni() as conn:
        d = conn.execute("SELECT * FROM dodavatel WHERE ico = '25834754'").fetchone()
        assert d["firma_id"] == zid and firmy.firma(conn, zid)["vztahy_kody"] == {"zakaznik", "dodavatel"}
    assert "Karta firmy" in admin.get(f"/nakup/dodavatele/{d['id']}").text
    assert "Karta firmy" not in skladnik.get(f"/nakup/dodavatele/{d['id']}").text      # sklad firmy nevidí
