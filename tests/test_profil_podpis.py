"""Profil uživatele do nabídek (jméno, funkce, mobil, fotka), podpis v e-mailech (editor s obrázky) a Word nabídka
s údaji firmy, barevným logem a fotkou zpracovatele."""
import email
import hashlib
import io
import re
import zipfile

from app import db, docx_sablona, nabidky as nb, nastaveni_firmy
from conftest import prihlas
from test_kalkulace import technik  # noqa: F401
from test_obchodni_pripad import _poptavka_z_formulare
from test_odeslani import posta  # noqa: F401
from test_prijem import prijem_zapnuty  # noqa: F401


def _png(barva=(200, 30, 30), velikost=(300, 400)):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", velikost, barva).save(b, "PNG")
    return b.getvalue()


def test_muj_profil_fotka_a_prava(admin, novy_klient):
    t = admin.get("/muj-profil").text
    assert "Můj profil a podpis" in t and 'data-editor-obrazky="/podpis/obrazek?email=' in t
    assert 'href="/muj-profil"' in admin.get("/").text                 # odkaz v menu pod jménem
    admin.post("/muj-profil", data={"jmeno": "Luděk  Lošťák", "funkce": "obchodní a technický ředitel",
                                    "telefon": "+420601539267"})
    with db.spojeni() as conn:
        u = conn.execute("SELECT * FROM uzivatel WHERE email = 'admin@comfort-group.cz'").fetchone()
    assert u["jmeno"] == "Luděk Lošťák" and u["funkce"] == "obchodní a technický ředitel"
    r = admin.post("/uzivatele/foto", data={"email": "admin@comfort-group.cz", "zpet": "/muj-profil"},
                   files={"soubor": ("ja.png", _png(), "image/png")}, follow_redirects=False)
    assert r.status_code == 303 and "Fotka" in r.headers["location"]
    r = admin.get("/uzivatele/foto?email=admin@comfort-group.cz")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    # jiný uživatel (bez správy) cizí fotku ani podpis nezmění
    admin.post("/uzivatele/pozvat", data={"email": "petra@comfort-group.cz", "jmeno": "Petra Čejková", "role": ["obchodnik"]})
    k = novy_klient()
    prihlas(k, "petra@comfort-group.cz")
    assert k.post("/uzivatele/foto", data={"email": "admin@comfort-group.cz", "smazat": "1"},
                  headers={"X-WFK-Fetch": "1"}).status_code == 403
    assert k.post("/uzivatele/podpis", data={"email": "admin@comfort-group.cz", "podpis": "x"},
                  headers={"X-WFK-Fetch": "1"}).status_code == 403
    assert k.get("/muj-profil").status_code == 200
    # správce upraví jméno a funkci na kartě uživatele
    admin.post("/uzivatele/upravit", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"], "aktivni": "1",
                                           "jmeno": "Petra Čejková", "funkce": "obchodní zástupkyně"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT funkce FROM uzivatel WHERE email = 'petra@comfort-group.cz'").fetchone()["funkce"] \
            == "obchodní zástupkyně"
    t = admin.get("/uzivatele/detail?email=petra@comfort-group.cz").text
    assert "Fotka do nabídek" in t and "Podpis v e-mailech" in t and 'value="obchodní zástupkyně"' in t


def test_podpis_navrh_cisteni_obrazek_a_odeslani(admin, posta):  # noqa: F811
    admin.post("/muj-profil", data={"jmeno": "Luděk Lošťák", "funkce": "ředitel", "telefon": "+420601539267"})
    admin.post("/uzivatele/podpis", data={"email": "admin@comfort-group.cz", "akce": "vychozi"})
    with db.spojeni() as conn:
        sig = conn.execute("SELECT podpis_email FROM uzivatel WHERE email = 'admin@comfort-group.cz'").fetchone()["podpis_email"]
    assert "Luděk Lošťák" in sig and "ředitel" in sig and "+420 601 539 267" in sig and "www.wood-forte.cz" in sig
    assert re.search(r'<img src="/podpis/obrazek/\d+"', sig)                 # výchozí barevné logo
    r = admin.post("/podpis/obrazek?email=admin@comfort-group.cz", files={"soubor": ("f.png", _png(), "image/png")},
                   headers={"X-WFK-Fetch": "1"})
    url = r.json()["url"]
    assert admin.get(url).status_code == 200
    admin.post("/uzivatele/podpis", data={"email": "admin@comfort-group.cz",
                                          "podpis": f'<p><strong>Luděk</strong><script>alert(1)</script></p>'
                                                    f'<p><img src="{url}" width="120"><img src="http://zle.cz/x.png"></p>'})
    with db.spojeni() as conn:
        sig = conn.execute("SELECT podpis_email FROM uzivatel WHERE email = 'admin@comfort-group.cz'").fetchone()["podpis_email"]
    assert "<script" not in sig and "zle.cz" not in sig and url in sig
    assert url in admin.get("/email/napsat?ucel=obecny").text                  # náhled podpisu při psaní
    r = admin.post("/email/napsat", data={"ucel": "obecny", "komu": "klient@example.cz", "predmet": "Dotaz",
                                          "text": "Dobrý den,\n\nposílám info.\n\nS pozdravem"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    _, z = posta["odeslane"][-1]
    typy = [c.get_content_type() for c in z.walk()]
    assert "multipart/related" in typy and any(x.startswith("image/") for x in typy)
    html = next(c for c in z.walk() if c.get_content_type() == "text/html").get_payload(decode=True).decode()
    cid = re.search(r'src="cid:([^"]+)"', html).group(1)
    assert any(c.get("Content-ID") == f"<{cid}>" for c in z.walk()) and "Luděk" in html and "/podpis/obrazek" not in html
    text = next(c for c in z.walk() if c.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert "posílám info." in text and "Luděk" in text


def test_word_nabidka_firma_logo_a_fotka(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    c = r.headers["location"].split("/")[2].split("?")[0]
    admin.post("/muj-profil", data={"jmeno": "Petr Zpracovatel", "funkce": "obchodní zástupce", "telefon": "+420777123456"})
    with db.spojeni() as conn:
        nastaveni_firmy.uloz(conn, "test", "firma", {**nastaveni_firmy.nacti(conn, "firma"), "telefon": "+420 111 222 333",
                                                     "email_reklamace": "", "ico": "12345678"})

    def text_docx():
        d = admin.get(f"/nabidky/{c}/soubor.docx").content
        zz = zipfile.ZipFile(io.BytesIO(d))
        xml = "".join(zz.read(n).decode() for n in zz.namelist() if re.match(r"word/(document|footer\d*)\.xml", n))
        return zz, re.sub(r"<[^>]+>", "", xml), xml
    zz, t, xml = text_docx()
    assert "Petr Zpracovatel" in t and "obchodní zástupce" in t and "+420 777 123 456" in t
    assert "Luděk Lošťák" not in t and "obchodní a technický ředitel" not in t
    assert "Telefon: +420 111 222 333" in t and "IČ 12345678" in t
    assert "Reklamace: reklamace@wood-forte.eu" in t                         # prázdné pole → výchozí
    assert not re.findall(r"\{[^{}]{1,40}\}", t)
    # bez fotky zpracovatele se cizí fotka z šablony vynechá, logo šablony zůstane
    hashe = {hashlib.sha1(zz.read(n)).hexdigest() for n in zz.namelist() if n.startswith("word/media/")}
    assert "175b9b8e9cc70d67d8459b1621b65c15f6319939" in hashe
    assert 'descr="foto"' not in xml and 'descr="logo"' in xml
    # nahraná fotka zpracovatele a barevné logo firmy
    admin.post("/uzivatele/foto", data={"email": "admin@comfort-group.cz"}, files={"soubor": ("ja.png", _png(), "image/png")})
    admin.post("/nastaveni/obrazek/logo_dokument", data={"zalozka": "obecne"},
               files={"soubor": ("logo.png", _png((0, 100, 200), (600, 200)), "image/png")})
    zz, t, xml = text_docx()
    assert 'descr="foto"' in xml
    hashe = {hashlib.sha1(zz.read(n)).hexdigest() for n in zz.namelist() if n.startswith("word/media/")}
    assert "175b9b8e9cc70d67d8459b1621b65c15f6319939" not in hashe and "88af4d2604f2b148dbd1a1a369ef1e3dd55fb544" not in hashe
    # logo se vejde do rámečku původního loga se svým poměrem stran (3 : 1)
    m = re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"/>(?:(?!</w:drawing>).)*descr="logo"', xml, re.S)
    assert m and abs(int(m.group(1)) / int(m.group(2)) - 3) < 0.05


def test_nahrad_obrazky_bez_zmen():
    s = nb.vychozi_sablona("krov")
    assert docx_sablona.nahrad_obrazky(s, {"logo": None, "foto": None}) == s
    out = docx_sablona.nahrad_obrazky(s, {"foto": False})
    assert b'descr="foto"' not in zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml")
    email.message_from_bytes(b"")                                          # (import pro posta fixture)
