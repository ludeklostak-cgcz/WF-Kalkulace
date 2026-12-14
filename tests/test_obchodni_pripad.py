"""Obchodní případ bez Raynetu: kód OWF z aplikace, úkoly z poptávek, chat z webu, API pro Make."""
import json
from zoneinfo import ZoneInfo

from app import db, pole_op
from app.pole_vyrobku import POLE, SPOLECNE
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_kalkulace_pc import DATA, PRIPADY, ulozit_ciselniky
from test_prijem import ODPOVEDI, posli, prijem_zapnuty  # noqa: F401  (fixture)


def _poptavka_z_formulare(klient, produkt="schodiste"):
    pripad = json.loads((DATA / PRIPADY[produkt]).read_text(encoding="utf-8"))
    ulozit_ciselniky(produkt, pripad)
    v = posli(klient, ODPOVEDI[produkt]).json()
    assert v["kalkulace"]["verze"] == 1
    return v["cislo"]


def test_hodnoty_poli():
    assert pole_op.hodnota_pole("ENUMERATION", ("Ano", "Ne"), "1") == "Ano"
    assert pole_op.hodnota_pole("ENUMERATION", ("Stavebnice (přířez + spojovací mat.)", "Dodávka s montáží"),
                                "Stavebnice (přířez + spojovací materiál)") == "Stavebnice (přířez + spojovací mat.)"
    assert pole_op.hodnota_pole("ENUMERATION", ("Pultová", "Sedlová"), "Mansardová") is None
    assert pole_op.hodnota_pole("BIG_DECIMAL", (), "2 850") == 2850
    assert pole_op.hodnota_pole("BOOLEAN", (), "0") is False
    for produkt in ("krov", "pergola", "carport", "schodiste", "stoly", "postele", "dvere", "akustika"):
        assert POLE[produkt] and {"CENA_BEZ_DPH", "VERZE_KALKULACE", "POPTAVKA_ID"} <= set(SPOLECNE[produkt])


def test_schvaleni_prideli_kod_op_a_ukol(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    with db.spojeni() as conn:
        u = conn.execute("SELECT nazev, resitel FROM aktivita WHERE poptavka_id = (SELECT id FROM poptavka WHERE cislo = %s)",
                         (cislo,)).fetchone()
        assert cislo in u["nazev"] and u["resitel"] == "petra.cejkova@wood-forte.eu"     # úkol z formuláře
        conn.execute("UPDATE poptavka SET kod_op = 'OWF-26-0062' WHERE cislo <> %s", (cislo,))   # navázat na Raynet
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit", follow_redirects=False)
    assert "OWF-26-0001" in r.headers["location"] or "OWF-26" in r.headers["location"]
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        assert p["kod_op"].startswith("OWF-") and p["kod_op"].endswith("0001")
        ukol = conn.execute("SELECT * FROM aktivita WHERE poptavka_id = %s AND nazev LIKE %s", (p["id"], "%odeslat nabídku V1%")).fetchone()
        assert ukol and ukol["resitel"] == "admin@comfort-group.cz"    # vlastník poptávky (výchozí obchodník není uživatel → admin)
        # další poptávka navazuje
        conn.execute("UPDATE poptavka SET kod_op = 'OWF-26-0062' WHERE id = %s", (p["id"],))
    t = admin.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Raynet" not in t and "Připravit nabídku" in t and "Poslat klientovi e-mailem" not in t
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")                       # už schválená – nic
    from app import obchodni_pripad, poptavky as pp
    with db.spojeni() as conn:
        dalsi = pp.poptavka_zaloz(conn, "test", p["zakaznik_id"], {
            "produkt": "krov", "zdroj": "email", "kontakt_id": None, "misto": "", "termin": "", "popis": "",
            "kod_op": None, "slozka_url": None, "obchodnik": None, "technik": None})
        assert obchodni_pripad.prirad_kod(conn, "test", dalsi).endswith("-0063")


def test_chat_z_webu(klient, admin, monkeypatch):
    monkeypatch.setenv("PRIJEM_TOKEN", "k")
    data = {"jmeno": "Jan Novák", "email": "Jan@Novak.cz", "telefon": "777 111 222", "obec": "Brno", "obor": "Pergoly",
            "popis": "pergola 4×3", "prubeh": "Klient: chci pergolu\nAsistent: rád pomohu", "ticket": "WF-123",
            "stranka": "/pergoly", "idKonverzace": "abc"}
    assert klient.post("/api/chat/web", json=data).status_code == 401
    r = klient.post("/api/chat/web", json=data, headers={"x-wfk-token": "k"}).json()
    assert r["ok"] and r["nova"] and r["novy_klient"] and r["produkt_nazev"] == "Pergola"
    assert klient.post("/api/chat/web", json=data, headers={"x-wfk-token": "k"}).json()["nova"] is False
    t = admin.get(f"/firmy/{r['firma']}?tab=komunikace").text
    assert "Chaty z webu" in t and "chci pergolu" in t and "WF-123" in t
    with db.spojeni() as conn:
        a = conn.execute("SELECT * FROM aktivita WHERE id = %s", (r["ukol"],)).fetchone()
        assert a["resitel"] == "petra.cejkova@wood-forte.eu" and a["priorita"] == "vysoka" and "WF-123" in a["nazev"]
        assert conn.execute("SELECT nazev FROM zakaznik WHERE id = %s", (r["firma"],)).fetchone()["nazev"] == "Novák Jan"
    assert "Novák Jan" in admin.get("/chaty").text
    # stejný e-mail → stejný klient
    r2 = klient.post("/api/chat/web", data={**data, "idKonverzace": "xyz"}, headers={"x-wfk-token": "k"}).json()
    assert r2["firma"] == r["firma"] and not r2["novy_klient"]


def test_crm_api_pro_make(klient, monkeypatch):
    monkeypatch.setenv("PRIJEM_TOKEN", "k")
    h = {"x-wfk-token": "k"}
    r = klient.post("/api/crm/klient", data={"nazev": "Stavby XY s.r.o.", "ico": "27835511", "email": "info@xy.cz",
                                             "vztah": "b2b,stavebni_firma", "osoba_jmeno": "Novák Petr", "osoba_email": "p@xy.cz",
                                             "kredit_poznamka": "bonita OK"}, headers=h).json()
    assert r["nova"] and klient.post("/api/crm/klient", json={"ico": "27835511"}, headers=h).json()["firma_id"] == r["firma_id"]
    u = klient.post("/api/crm/ukol", data={"nazev": "Zavolat", "popis": "řádek 1\nřádek 2", "ico": "27835511",
                                           "resitel": "obchodnik", "termin": "2027-01-11", "priorita": "vysoka"},
                    headers=h).json()
    with db.spojeni() as conn:
        a = conn.execute("SELECT * FROM aktivita WHERE id = %s", (u["ukol_id"],)).fetchone()
        assert a["firma_id"] == r["firma_id"] and a["resitel"] == "lostak@wood-forte.eu" and "<br>" in a["popis"]
        assert a["zacatek"].astimezone(ZoneInfo("Europe/Prague")).hour == 9 and conn.execute("SELECT count(*) AS n FROM kontakt").fetchone()["n"] == 1
        assert {x["kod"] for x in conn.execute(
            "SELECT h.kod FROM firma_vztah v JOIN ciselnik_hodnota h ON h.id = v.vztah_id WHERE v.firma_id = %s",
            (r["firma_id"],))} >= {"b2b", "stavebni_firma"}
    assert klient.post("/api/crm/ukol", json={}, headers=h).status_code == 400
