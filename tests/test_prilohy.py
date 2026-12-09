"""Přílohy poptávky: nahrání, náhled, bezpečné typy, duplicity, smazání, Claude a odeslaná nabídka."""
import psycopg

from app import ai
from conftest import URL, prihlas
from test_ai import ODPOVED_EMAIL
from test_kalkulace import PRIPAD, cenik_krovu, formular_parametru, obchodnik, poptavka_krovu, technik  # noqa: F401

PDF = b"%PDF-1.4 vykres krovu"
PNG = b"\x89PNG\r\n\x1a\n fotka"


def prilohy_db():
    with psycopg.connect(URL) as c:
        return c.execute("SELECT nazev, druh, zdroj, poptavka_id, smazano IS NOT NULL FROM priloha ORDER BY vytvoreno").fetchall()


def test_nahrani_nahled_smazani(technik, admin, novy_klient):  # noqa: F811
    cislo = poptavka_krovu(technik)
    r = technik.post(f"/poptavky/{cislo}/prilohy/nahrat", data={"popis": "řez A-A"}, files=[
        ("soubory", ("D.1.1_06_krov.pdf", PDF, "application/pdf")),
        ("soubory", ("statika_krovu.pdf", PDF + b" statika", "application/pdf")),
        ("soubory", ("IMG_001.jpg", PNG, "image/jpeg")),
        ("soubory", ("zly.html", b"<script>alert(1)</script>", "text/html"))], follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("#prilohy")
    assert [(n, d) for n, d, *_ in prilohy_db()] == [("D.1.1_06_krov.pdf", "vykres"), ("statika_krovu.pdf", "statika"),
                                                     ("IMG_001.jpg", "foto"), ("zly.html", "jine")]
    # stejný soubor podruhé se nezdvojí
    technik.post(f"/poptavky/{cislo}/prilohy/nahrat", files=[("soubory", ("kopie.pdf", PDF, "application/pdf"))])
    assert len(prilohy_db()) == 4
    detail = technik.get(f"/poptavky/{cislo}").text
    assert 'data-panel="prilohy"' in detail and "D.1.1_06_krov.pdf" in detail and "řez A-A" in detail
    assert 'name="ulozene"' in detail                                        # nabídka k analýze Claudem
    with psycopg.connect(URL) as c:
        ids = dict(c.execute("SELECT nazev, id::text FROM priloha").fetchall())
    r = technik.get(f"/poptavky/{cislo}/prilohy/{ids['D.1.1_06_krov.pdf']}")
    assert r.content == PDF and r.headers["content-type"] == "application/pdf" and "inline" in r.headers["content-disposition"]
    r = technik.get(f"/poptavky/{cislo}/prilohy/{ids['zly.html']}")
    assert r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
    assert "attachment" in technik.get(f"/poptavky/{cislo}/prilohy/{ids['IMG_001.jpg']}?stahnout=1").headers["content-disposition"]
    # čtenář vidí, ale nenahrává a nemaže
    admin.post("/uzivatele/pozvat", data={"email": "cte@comfort-group.cz", "role": ["ctenar"]})
    ctenar = novy_klient()
    prihlas(ctenar, "cte@comfort-group.cz")
    assert ctenar.get(f"/poptavky/{cislo}/prilohy/{ids['IMG_001.jpg']}").status_code == 200
    assert ctenar.post(f"/poptavky/{cislo}/prilohy/{ids['IMG_001.jpg']}/smazat").status_code == 403
    r = technik.post(f"/poptavky/{cislo}/prilohy/{ids['zly.html']}/smazat", follow_redirects=False)
    assert r.status_code == 303
    assert technik.get(f"/poptavky/{cislo}/prilohy/{ids['zly.html']}").status_code == 404
    assert "Smazána příloha zly.html" in technik.get(f"/poptavky/{cislo}").text
    # cizí poptávka nevidí přílohu
    assert technik.get(f"/poptavky/P-99-9999/prilohy/{ids['IMG_001.jpg']}").status_code == 404


def test_prilohy_z_emailu_a_analyza_ulozenych(obchodnik, monkeypatch):  # noqa: F811
    volani = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(ai, "zavolej", lambda obsah: (volani.append(obsah) or dict(ODPOVED_EMAIL),
                                                      {"model": "t", "vstup_tokenu": 1, "vystup_tokenu": 1}))
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "krov"}, follow_redirects=False,
                       files=[("soubory", ("PD_krov.pdf", PDF, "application/pdf"))])
    assert prilohy_db()[0][3] is None                                       # čeká na potvrzení návrhu
    r = obchodnik.post(r.headers["location"], data={"zakaznik_volba": "novy", "typ": "osoba", "nazev": "Test Přílohy",
                                                    "produkt": "krov"}, follow_redirects=False)
    cislo = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    nazev, druh, zdroj, pid, _ = prilohy_db()[0]
    assert (nazev, zdroj) == ("PD_krov.pdf", "email") and pid is not None
    assert "Přílohy z e-mailu: PD_krov.pdf" in obchodnik.get(f"/poptavky/{cislo}").text
    # analýza uložené přílohy bez nového nahrání + nový obrázek
    with psycopg.connect(URL) as c:
        prid = c.execute("SELECT id::text FROM priloha").fetchone()[0]
    r = obchodnik.post(f"/poptavky/{cislo}/prilohy", data={"ulozene": prid},
                       files=[("soubory", ("foto.png", PNG, "image/png"))], follow_redirects=False)
    assert r.status_code == 303
    obsah = volani[-1]
    assert [b["text"] for b in obsah if b["type"] == "text" and b["text"].startswith("Soubor:")] == \
        ["Soubor: PD_krov.pdf", "Soubor: foto.png"]
    assert [(n, z) for n, _, z, *_ in prilohy_db()] == [("PD_krov.pdf", "email"), ("foto.png", "prilohy_ai")]
    # bez souborů chyba
    assert obchodnik.post(f"/poptavky/{cislo}/prilohy", data={}).status_code == 400


def test_odeslana_nabidka_se_ulozi(cenik_krovu, technik, obchodnik):  # noqa: F811
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    technik.post(f"/poptavky/{cislo}", data={"produkt": "krov", "zdroj": "email", "kod_op": "OWF-26-0201"})
    obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano")
    nazev, druh, zdroj, _, _ = prilohy_db()[0]
    assert druh == "nabidka" and zdroj == "nabidka" and nazev.startswith("Nabidka_") and nazev == "Nabidka_OWF-26-0201-V1.pdf"
    with psycopg.connect(URL) as c:
        prid, obsah = c.execute("SELECT id::text, obsah FROM priloha").fetchone()
    assert bytes(obsah).startswith(b"%PDF")
    r = obchodnik.post(f"/poptavky/{cislo}/prilohy/{prid}/smazat")
    assert r.status_code == 409 and "Odeslanou nabídku nelze smazat" in r.text


def test_foto_ze_zamereni_a_zmenseni_pro_claude(technik):  # noqa: F811
    import io
    import os

    from PIL import Image

    from app import prilohy
    cislo = poptavka_krovu(technik)
    t = technik.get(f"/poptavky/{cislo}").text
    assert 'capture="environment"' in t and 'value="zamereni"' in t and "data-zmensit-fotky" in t
    velka = io.BytesIO()
    Image.frombytes("RGB", (2600, 2000), os.urandom(2600 * 2000 * 3)).save(velka, "PNG")   # šum = velký soubor
    assert len(velka.getvalue()) > prilohy.FOTO_PRO_CLAUDE
    technik.post(f"/poptavky/{cislo}/prilohy/nahrat", data={"druh": "zamereni", "popis": "Zaměření"},
                 files=[("soubory", ("IMG_1001.png", velka.getvalue(), "image/png"))])
    with psycopg.connect(URL) as c:
        pid, prid, druh, popis = c.execute("SELECT poptavka_id, id::text, druh, popis FROM priloha").fetchone()
    assert (druh, popis) == ("zamereni", "Zaměření")
    assert "Foto ze zaměření" in technik.get(f"/poptavky/{cislo}").text
    from app import db
    with db.spojeni() as conn:
        [(_, nazev, mime, obsah)] = prilohy.pro_analyzu(conn, pid, [prid])
    assert mime == "image/jpeg" and len(obsah) < prilohy.FOTO_PRO_CLAUDE
