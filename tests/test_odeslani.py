"""Odesílání e-mailů z aplikace: objednávka dodavateli s PDF, nabídka klientovi, smlouva k podpisu, obecný e-mail
z karty, odesílatel (vlastní / společná schránka), velké přílohy, záznam do e-mailů, práva."""
import email

import pytest

from app import brany, db, nakup
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_sklad import _karta, skladnik  # noqa: F401  (fixtures)


@pytest.fixture
def posta(monkeypatch):
    """Falešný Microsoft 365: zachytí odeslané zprávy; schránky v `odmitne` vrátí chybu (uživatel bez schránky)."""
    stav = {"odeslane": [], "velke": [], "odmitne": set()}
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "schranka", lambda: "obchod@wood-forte.eu")

    def odesli(zprava, od=None):
        if od in stav["odmitne"]:
            raise brany.ChybaBrany("HTTP 404: ErrorInvalidUser")
        stav["odeslane"].append((od, email.message_from_bytes(zprava.as_bytes())))

    def velky(od, komu, kopie, predmet, html, prilohy, odpovedet=None, vlozene=None):
        if od in stav["odmitne"]:
            raise brany.ChybaBrany("HTTP 404: ErrorInvalidUser")
        stav["velke"].append({"od": od, "komu": komu, "predmet": predmet, "prilohy": [p[0] for p in prilohy],
                              "odpovedet": odpovedet})
        return "<velky-1@wood-forte.eu>"
    monkeypatch.setattr(brany, "email_odesli", odesli)
    monkeypatch.setattr(brany, "email_velky", velky)
    return stav


def _prilohy(zprava):
    return {c.get_filename(): c.get_payload(decode=True) for c in zprava.walk() if c.get_filename()}


def _objednavka(skladnik):  # noqa: F811
    kid = _karta(skladnik)
    with db.spojeni() as conn:
        d = nakup.dodavatele(conn)[0]
        conn.execute("UPDATE dodavatel SET email = 'obj@jafholz.cz' WHERE id = %s", (d["id"],))
        o = nakup.zaloz(conn, "sklad@comfort-group.cz", d["id"], 1, [(kid, 2)])
    return o["cislo"]


def test_objednavka_dodavateli_s_pdf(admin, skladnik, posta, technik):  # noqa: F811
    cislo = _objednavka(skladnik)
    t = skladnik.get(f"/nakup/objednavky/{cislo}").text
    assert "Odeslat dodavateli e-mailem" in t and "mailto:" not in t
    t = skladnik.get(f"/email/napsat?ucel=objednavka&id={cislo}").text
    assert "obj@jafholz.cz" in t and f"Objednávka {cislo}" in t and f"Objednavka {cislo}.pdf" in t
    assert "Jana Skladová" in t                                        # podpis
    r = skladnik.get(f"/email/priloha?ucel=objednavka&id={cislo}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    # technik nákup neupravuje
    assert technik.get(f"/email/napsat?ucel=objednavka&id={cislo}").status_code == 403
    r = skladnik.post("/email/napsat", data={"ucel": "objednavka", "id": cislo, "komu": "obj@jafholz.cz",
                                             "kopie": "sklad@comfort-group.cz", "predmet": f"Objednávka {cislo}",
                                             "text": "Dobrý den,\n\nposíláme objednávku."}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/nakup/objednavky/{cislo}?zprava=")
    od, z = posta["odeslane"][0]
    assert od == "sklad@comfort-group.cz" and z["To"] == "obj@jafholz.cz" and z["Cc"] == "sklad@comfort-group.cz"
    assert "Reply-To" not in z                                         # z vlastní schránky
    pr = _prilohy(z)
    assert list(pr) == [f"Objednavka {cislo}.pdf"] and pr[f"Objednavka {cislo}.pdf"][:4] == b"%PDF"
    text = next(c.get_payload(decode=True).decode() for c in z.walk() if c.get_content_type() == "text/plain")
    assert "posíláme objednávku" in text and "Jana Skladová" in text
    with db.spojeni() as conn:
        o = nakup.objednavka(conn, cislo)
        assert o["stav"] == "odeslana" and o["odeslano"] is not None
        assert any("odeslána e-mailem na obj@jafholz.cz" in x["text"] for x in nakup.udalosti(conn, o["id"]))
        e = conn.execute("SELECT * FROM email_zprava").fetchone()
        assert e["smer"] == "out" and e["komu"] == ["obj@jafholz.cz"] and e["prilohy"] and e["prirazeno"] == "aplikace"
    # znovu poslat jde, stav zůstane
    assert "Poslat znovu e-mailem" in skladnik.get(f"/nakup/objednavky/{cislo}").text


def test_spolecna_schranka_a_velke_prilohy(admin, skladnik, posta):  # noqa: F811
    cislo = _objednavka(skladnik)
    posta["odmitne"].add("sklad@comfort-group.cz")                    # uživatel nemá schránku v Microsoft 365
    skladnik.post("/email/napsat", data={"ucel": "objednavka", "id": cislo, "komu": "obj@jafholz.cz",
                                         "predmet": "Objednávka", "text": "x"})
    od, z = posta["odeslane"][0]
    assert od == "obchod@wood-forte.eu" and z["Reply-To"] == "sklad@comfort-group.cz"
    from email.header import decode_header, make_header
    assert "Jana Skladová – WOOD FORTE" in str(make_header(decode_header(z["From"])))
    # velký soubor z počítače → koncept a nahrání přílohy po částech
    velky = b"x" * (3 * 1024 * 1024 + 10)
    skladnik.post("/email/napsat", data={"ucel": "objednavka", "id": cislo, "komu": "obj@jafholz.cz",
                                         "predmet": "Výkresy", "text": "x"},
                  files={"soubory": ("vykres.dwg", velky, "application/octet-stream")})
    v = posta["velke"][0]
    assert v["prilohy"] == [f"Objednavka {cislo}.pdf", "vykres.dwg"] and v["odpovedet"] == "sklad@comfort-group.cz"
    # neplatná adresa, chybějící předmět
    assert skladnik.post("/email/napsat", data={"ucel": "objednavka", "id": cislo, "komu": "nejde",
                                                "predmet": "x"}).status_code == 400
    assert skladnik.post("/email/napsat", data={"ucel": "objednavka", "id": cislo, "komu": "a@b.cz",
                                                "predmet": " "}).status_code == 400


def test_bez_microsoft_365_nejde_odeslat(admin, skladnik):  # noqa: F811
    cislo = _objednavka(skladnik)
    t = skladnik.get(f"/email/napsat?ucel=objednavka&id={cislo}").text
    assert "není v aplikaci nastavené" in t
    assert skladnik.post("/email/napsat", data={"ucel": "objednavka", "id": cislo, "komu": "obj@jafholz.cz",
                                                "predmet": "x", "text": "x"}).status_code == 409
    with db.spojeni() as conn:
        assert nakup.objednavka(conn, cislo)["stav"] == "navrh"


def test_nabidka_klientovi_a_smlouva_k_podpisu(klient, admin, technik, prijem_zapnuty, posta, monkeypatch):  # noqa: F811
    import shutil

    from app import nabidky
    if not shutil.which("soffice"):                                    # CI bez LibreOffice: Word → PDF napodobit
        monkeypatch.setattr(nabidky, "na_pdf", lambda data: b"%PDF-1.4 test")
    from test_obchodni_pripad import _poptavka_z_formulare
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    t = admin.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Poslat klientovi e-mailem" not in t and "Klient přijal" not in t      # posílá se z nabídky
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    nab = r.headers["location"].split("/")[2].split("?")[0]
    t = admin.get(f"/nabidky/{nab}").text
    assert "Poslat klientovi" in t and "Odesláno jinak" in t and ">Klient přijal</button>" not in t
    t = admin.get(f"/email/napsat?ucel=nabidka&id={cislo}/1").text
    assert "Cenová nabídka" in t and ".pdf" in t
    with db.spojeni() as conn:
        p = conn.execute("SELECT p.*, z.email AS zemail FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id "
                         "WHERE p.cislo = %s", (cislo,)).fetchone()
    komu = p["zemail"] or "klient@example.cz"
    r = admin.post("/email/napsat", data={"ucel": "nabidka", "id": f"{cislo}/1", "komu": komu,
                                          "predmet": "Cenová nabídka", "text": "Dobrý den"}, follow_redirects=False)
    assert r.headers["location"].startswith(f"/nabidky/{nab}?zprava=")
    od, z = posta["odeslane"][-1]
    assert od == "admin@comfort-group.cz" and any(n.endswith(".pdf") for n in _prilohy(z))
    with db.spojeni() as conn:
        k = conn.execute("SELECT stav FROM kalkulace WHERE poptavka_id = %s AND verze = 1", (p["id"],)).fetchone()
        assert k["stav"] == "odeslano"
        assert conn.execute("SELECT count(*) AS n FROM priloha WHERE poptavka_id = %s AND druh = 'nabidka'",
                            (p["id"],)).fetchone()["n"] == 1
        e = conn.execute("SELECT * FROM email_zprava ORDER BY id DESC").fetchone()
        assert e["poptavka_id"] == p["id"] and e["firma_id"] == p["zakaznik_id"]

    # smlouva o dílo k podpisu
    t = admin.get(f"/nabidky/{nab}").text
    assert ">Klient přijal</button>" in t and "Odesláno jinak</button>" not in t and "Poslat znovu" in t
    r = admin.post(f"/nabidky/{nab}/prijato", follow_redirects=False)
    assert r.headers["location"].startswith(f"/nabidky/{nab}?zprava=")
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM nabidka WHERE cislo = %s", (nab,)).fetchone()["stav"] == "prijata"
        cislo_z = conn.execute("SELECT cislo FROM zakazka").fetchone()["cislo"]
    r = admin.post("/smlouvy/nova", data={"druh": "sod", "zakazka": cislo_z}, follow_redirects=False)
    sml = r.headers["location"].split("/")[2].split("?")[0]
    assert "Poslat klientovi k podpisu" in admin.get(f"/smlouvy/{sml}").text
    t = admin.get(f"/email/napsat?ucel=smlouva&id={sml}").text
    assert "k podpisu" in t
    r = admin.post("/email/napsat", data={"ucel": "smlouva", "id": sml, "komu": "klient@example.cz",
                                          "predmet": f"Smlouva {sml}", "text": "Dobrý den"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/smlouvy/{sml}?zprava=")
    od, z = posta["odeslane"][-1]
    assert z["Subject"] == f"Smlouva {sml}" and any(n.endswith(".pdf") for n in _prilohy(z))
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM smlouva WHERE cislo = %s", (sml,)).fetchone()["stav"] == "odeslana"


def test_obecny_email_z_karty_firmy(admin, posta, novy_klient):
    from conftest import prihlas
    with db.spojeni() as conn:
        fid = conn.execute("INSERT INTO zakaznik (typ, nazev, email, vytvoril) VALUES ('firma', 'Stavby Brno s.r.o.', "
                           "'info@stavby.cz', 'test') RETURNING id").fetchone()["id"]
    t = admin.get(f"/firmy/{fid}").text
    assert f"/email/napsat?firma={fid}&komu=info%40stavby.cz" in t and "mailto:info@stavby.cz" not in t
    t = admin.get(f"/email/napsat?firma={fid}&komu=info@stavby.cz").text
    assert "info@stavby.cz" in t and "Stavby Brno" in t
    r = admin.post("/email/napsat", data={"ucel": "obecny", "firma": str(fid), "komu": "info@stavby.cz",
                                          "predmet": "Dotaz", "text": "Dobrý den, posíláme podklady."},
                   files={"soubory": ("podklad.txt", b"ahoj", "text/plain")}, follow_redirects=False)
    assert r.headers["location"].startswith(f"/firmy/{fid}?zprava=")
    od, z = posta["odeslane"][-1]
    assert _prilohy(z) == {"podklad.txt": b"ahoj"}
    with db.spojeni() as conn:
        e = conn.execute("SELECT * FROM email_zprava").fetchone()
        assert e["firma_id"] == fid and e["predmet"] == "Dotaz"
    # bez práva ke kartám firem nejde psát jejich jménem
    admin.post("/uzivatele/pozvat", data={"email": "vyroba@comfort-group.cz", "jmeno": "Výroba", "role": ["vyroba"]})
    k = novy_klient()
    prihlas(k, "vyroba@comfort-group.cz")
    assert k.get(f"/email/napsat?firma={fid}").status_code == 403
    assert k.post("/email/napsat", data={"ucel": "obecny", "firma": str(fid), "komu": "info@stavby.cz",
                                         "predmet": "x", "text": "x"}).status_code == 403
    assert len(posta["odeslane"]) == 1


def test_velka_zprava_koncept_prilohy_po_castech(monkeypatch):
    volani, kusy = [], []
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)

    def graph(metoda, cesta, telo=None, prefer=None, timeout=40):
        volani.append((metoda, cesta, telo))
        if cesta.endswith("/messages"):
            return {"id": "M1", "internetMessageId": "<m1@wood-forte.eu>"}
        if cesta.endswith("createUploadSession"):
            return {"uploadUrl": "https://upload.example/relace"}
        return {}

    def http(metoda, url, data=None, hlavicky=None, timeout=20):
        kusy.append((hlavicky["Content-Range"], len(data)))
        return 200, {}
    monkeypatch.setattr(brany, "graph", graph)
    monkeypatch.setattr(brany, "_http", http)
    velka = b"y" * (brany.KUS_PRILOHY * 2 + 5)
    mid = brany.email_velky("ja@comfort-group.cz", ["a@b.cz"], ["c@d.cz"], "Předmět", "<p>x</p>",
                            [("mala.pdf", "application/pdf", b"%PDF-1"), ("velka.dwg", "application/octet-stream", velka)],
                            odpovedet="ja@comfort-group.cz")
    assert mid == "<m1@wood-forte.eu>"
    koncept = volani[0][2]
    assert koncept["toRecipients"][0]["emailAddress"]["address"] == "a@b.cz" and koncept["replyTo"]
    assert volani[1][1].endswith("/M1/attachments") and volani[1][2]["name"] == "mala.pdf"
    assert volani[2][1].endswith("createUploadSession") and volani[-1][1].endswith("/M1/send")
    n = len(velka)
    assert kusy == [(f"bytes 0-{brany.KUS_PRILOHY - 1}/{n}", brany.KUS_PRILOHY),
                    (f"bytes {brany.KUS_PRILOHY}-{2 * brany.KUS_PRILOHY - 1}/{n}", brany.KUS_PRILOHY),
                    (f"bytes {2 * brany.KUS_PRILOHY}-{n - 1}/{n}", 5)]


def test_nabidka_odeslano_jinak(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    import shutil

    from app import nabidky
    if not shutil.which("soffice"):
        monkeypatch.setattr(nabidky, "na_pdf", lambda data: b"%PDF-1.4 test")
    from test_obchodni_pripad import _poptavka_z_formulare
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    nab = r.headers["location"].split("/")[2].split("?")[0]
    r = admin.post(f"/nabidky/{nab}/odeslano", follow_redirects=False)
    assert r.headers["location"].startswith(f"/nabidky/{nab}?zprava=")
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM nabidka WHERE cislo = %s", (nab,)).fetchone()["stav"] == "odeslana"
        assert conn.execute("SELECT k.stav FROM kalkulace k JOIN poptavka p ON p.id = k.poptavka_id "
                            "WHERE p.cislo = %s AND k.verze = 1", (cislo,)).fetchone()["stav"] == "odeslano"


def test_mime_bez_quoted_printable_a_s_crlf():
    """Exchange (Graph sendMail) dekódoval quoted-printable s LF špatně („=ájem“, „NWF-2=-0002“)."""
    import email
    from email import policy
    from app import brany, odeslani
    text = ("Dobrý den,\n\nděkujeme za Váš zájem. V příloze posíláme cenovou nabídku NWF-26-0002 – Krov. Pokud budete "
            "mít jakékoli dotazy nebo budete chtít nabídku upravit, rádi Vám pomůžeme.\n\nS pozdravem\nLudek Lostak\n"
            "+420601539267, ludek.lostak@comfort-group.cz\nComfort group, s.r.o.\nwww.wood-forte.cz")
    z = brany.sestav_email("klient@example.cz", "Nabídka", odeslani._html(text), text, od="a@comfort-group.cz",
                           prilohy=[("n.pdf", "application/pdf", b"%PDF-1.4")])
    b = brany.mime_bajty(z)
    assert b.count(b"\n") == b.count(b"\r\n")
    assert b"quoted-printable" not in b
    m = email.message_from_bytes(b, policy=policy.default)
    assert m.get_body(("plain",)).get_content().replace("\r\n", "\n").strip() == text
    h = m.get_body(("html",)).get_content()
    assert "zájem" in h and "NWF-26-0002" in h and '<a href="https://www.wood-forte.cz">' in h
    assert odeslani.hezky_telefon("+420601539267") == "+420 601 539 267"
