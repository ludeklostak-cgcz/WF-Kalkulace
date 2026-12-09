import datetime as dt

import psycopg
import pytest

from app import poptavky as pp
from conftest import URL, prihlas

ROK = dt.date.today().year % 100


@pytest.fixture
def obchod(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "petra@comfort-group.cz", "jmeno": "Petra Čejková",
                                          "role": ["obchodnik"]})
    k = novy_klient()
    prihlas(k, "petra@comfort-group.cz")
    return k


def zaloz_zakaznika(k, **data):
    vychozi = {"typ": "osoba", "nazev": "Kopecký Jan", "email": "jan.kopecky@seznam.cz", "telefon": "+420 777 123 456",
               "adresa": "Lipová 12, Děčín"}
    r = k.post("/zakaznici/novy", data={**vychozi, **data}, follow_redirects=False)
    return r


def zid_z(r):
    return int(r.headers["location"].split("/zakaznici/")[1].split("?")[0])


def test_ico_kontrolni_cislice():
    assert pp.ico_platne("27082440")          # Alza.cz a.s.
    assert pp.ico_platne("44883722")          # IČ z výkresu (Ing. Vician)
    assert not pp.ico_platne("27082441")
    assert not pp.ico_platne("1234567")


def test_zalozeni_zakaznika_a_poptavky(obchod):
    r = zaloz_zakaznika(obchod)
    assert r.status_code == 303
    zid = zid_z(r)
    r = obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email",
                                            "misto": "Děčín, parc. 216/5", "termin": "jaro 2027",
                                            "popis": "Mansarda + 2 ploché střechy, viz PD",
                                            "obchodnik": "petra@comfort-group.cz"}, follow_redirects=False)
    assert r.status_code == 303
    cislo = f"P-{ROK:02d}-0001"
    assert r.headers["location"].startswith(f"/poptavky/{cislo}")
    d = obchod.get(f"/poptavky/{cislo}")
    assert d.status_code == 200
    assert "Kopecký Jan</a></h1>" in d.text and "Mansarda + 2 ploché střechy" in d.text
    assert 'data-panel="zadani"' in d.text and 'data-panel="historie"' in d.text and 'id="historie"' in d.text
    assert 'name="stav" value="vyhrano"' in d.text and "stav-krok aktivni" in d.text
    assert d.text.index('id="kalkulace"') < d.text.index('id="zadani"')        # kalkulace hned pod hlavičkou
    assert "Poptávka založena (Krov, zdroj: E-mail)" in d.text and "Petra Čejková" in d.text
    # druhá poptávka dostane další číslo
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "pergola", "zdroj": "telefon"})
    assert f"P-{ROK:02d}-0002" in obchod.get("/poptavky").text
    karta = obchod.get(f"/zakaznici/{zid}").text
    assert cislo in karta and f"P-{ROK:02d}-0002" in karta


def test_duplicita_ico_je_chyba(obchod, monkeypatch):
    r = zaloz_zakaznika(obchod, typ="firma", nazev="TEST Carport s.r.o.", ico="27082440", email="")
    assert r.status_code == 303
    r = zaloz_zakaznika(obchod, typ="firma", nazev="Jiný název", ico="27082440", email="")
    assert r.status_code == 409 and "už existuje" in r.text
    r = zaloz_zakaznika(obchod, typ="firma", nazev="Špatné IČO", ico="12345678", email="")
    assert r.status_code == 400 and "není platné" in r.text


def test_duplicita_emailu_varuje_a_jde_potvrdit(obchod):
    zaloz_zakaznika(obchod)
    r = zaloz_zakaznika(obchod, nazev="Kopecký Jan ml.")
    assert r.status_code == 200 and "Se stejným e-mailem už existuje" in r.text and "Přesto založit" in r.text
    r = zaloz_zakaznika(obchod, nazev="Kopecký Jan ml.", prestoze="1")
    assert r.status_code == 303
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM zakaznik").fetchone()[0] == 2


def test_email_kontaktni_osoby_je_take_duplicita(obchod):
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Stavby s.r.o.", ico="27082440", email=""))
    obchod.post(f"/zakaznici/{zid}/kontakt", data={"jmeno": "Jan Kontaktní", "email": "Jan@Stavby.cz",
                                                   "telefon": "777", "funkce": "jednatel"})
    r = zaloz_zakaznika(obchod, nazev="Kontaktní Jan", email="jan@stavby.cz")
    assert r.status_code == 200 and "Stavby s.r.o." in r.text


def test_hledani(obchod):
    zid = zid_z(zaloz_zakaznika(obchod))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "raynet",
                                        "kod_op": "owf-26-0054"})
    for q in ("kopeck", "jan.kopecky@", "777123456", "OWF-26-0054", "Lipová"):
        assert "Kopecký Jan" in obchod.get("/zakaznici", params={"q": q}).text, q
    assert "Kopecký Jan" not in obchod.get("/zakaznici", params={"q": "Novák"}).text
    for q in ("OWF-26-0054", f"P-{ROK:02d}-0001", "kopecký"):
        assert f"P-{ROK:02d}-0001" in obchod.get("/poptavky", params={"q": q}).text, q


def test_kod_op_je_unikatni_a_ma_tvar(obchod):
    zid = zid_z(zaloz_zakaznika(obchod))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "raynet",
                                        "kod_op": "OWF-26-0054"})
    r = obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "raynet",
                                            "kod_op": "OWF-26-0054"})
    assert r.status_code == 409 and "P-" in r.text
    r = obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "raynet",
                                            "kod_op": "54"})
    assert r.status_code == 400


def test_uprava_stav_poznamka_a_historie(obchod):
    zid = zid_z(zaloz_zakaznika(obchod))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email"})
    cislo = f"P-{ROK:02d}-0001"
    r = obchod.post(f"/poptavky/{cislo}", data={"produkt": "krov", "zdroj": "email", "misto": "Děčín",
                                                "kod_op": "OWF-26-0058"}, follow_redirects=False)
    assert "Ulo" in r.headers["location"]
    obchod.post(f"/poptavky/{cislo}/stav", data={"stav": "nabidka", "poznamka": "odesláno e-mailem"})
    obchod.post(f"/poptavky/{cislo}/poznamka", data={"text": "Klient volal, chce variantu bez izolace."})
    t = obchod.get(f"/poptavky/{cislo}").text
    assert "Místo realizace: — → Děčín" in t and "Kód OP: — → OWF-26-0058" in t
    assert "Stav: Nová → Nabídka odeslána – odesláno e-mailem" in t
    assert "chce variantu bez izolace" in t
    # otevřené poptávky obsahují i odeslanou nabídku, vyhrané ne
    assert cislo in obchod.get("/poptavky").text
    obchod.post(f"/poptavky/{cislo}/stav", data={"stav": "vyhrano"})
    assert cislo not in obchod.get("/poptavky").text
    assert cislo in obchod.get("/poptavky", params={"stav": "vyhrano"}).text
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM audit WHERE objekt = 'poptavka'").fetchone()[0] == 4


def test_kontaktni_osoba_cizi_zakaznik(obchod):
    a = zid_z(zaloz_zakaznika(obchod))
    b = zid_z(zaloz_zakaznika(obchod, nazev="Novák Petr", email="novak@email.cz"))
    obchod.post(f"/zakaznici/{a}/kontakt", data={"jmeno": "Paní Kopecká"})
    with psycopg.connect(URL) as c:
        kid = c.execute("SELECT id FROM kontakt").fetchone()[0]
    r = obchod.post("/poptavky/nova", data={"zakaznik_id": b, "produkt": "krov", "zdroj": "email", "kontakt_id": kid})
    assert r.status_code == 400 and "nepatří" in r.text


def test_cteni_a_prava(admin, novy_klient, obchod):
    zid = zid_z(zaloz_zakaznika(obchod))
    admin.post("/uzivatele/pozvat", data={"email": "sef@comfort-group.cz", "role": ["ctenar"]})
    admin.post("/uzivatele/pozvat", data={"email": "mistr@comfort-group.cz", "role": ["vyroba"]})
    ctenar, mistr = novy_klient(), novy_klient()
    prihlas(ctenar, "sef@comfort-group.cz")
    prihlas(mistr, "mistr@comfort-group.cz")
    assert ctenar.get(f"/zakaznici/{zid}").status_code == 200
    assert "Nový zákazník" not in ctenar.get("/zakaznici").text
    assert ctenar.post("/zakaznici/novy", data={"typ": "osoba", "nazev": "X"}).status_code == 403
    assert mistr.get("/poptavky").status_code == 403


def test_ares_endpoint(obchod, monkeypatch):
    monkeypatch.setattr(pp, "ares", lambda ico: {"ico": ico, "nazev": "Alza.cz a.s.", "dic": "CZ27082440",
                                                 "adresa": "Jankovcova 1522/53, Praha 7", "zanikla": False})
    r = obchod.get("/zakaznici/ares", params={"ico": "27082440"})
    assert r.json()["nazev"] == "Alza.cz a.s."
    def chyba(ico):
        raise ValueError("ARES neodpověděl")
    monkeypatch.setattr(pp, "ares", chyba)
    r = obchod.get("/zakaznici/ares", params={"ico": "27082440"})
    assert r.status_code == 400 and "ARES" in r.json()["detail"]


def test_novy_zakaznik_z_poptavky_se_vrati_do_poptavky(obchod):
    r = zaloz_zakaznika(obchod, pak="poptavka")
    assert r.headers["location"].startswith("/poptavky/nova?zakaznik=")
    assert "Založit poptávku" in obchod.get(r.headers["location"]).text


def test_prehled_odkazuje_na_poptavky(obchod):
    t = obchod.get("/").text
    assert 'href="/poptavky"' in t and "Zákazníci a poptávky" in t
