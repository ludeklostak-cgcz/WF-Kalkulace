"""Přihlášení e-mailem a heslem: pozvánka od admina, nastavení hesla, přihlášení, zámek, obnova, zrušení."""
import re
from urllib.parse import parse_qs, urlparse

from app import brany, db, hesla
from conftest import prihlas


def _odkaz(location):
    return parse_qs(urlparse(location).query)["odkaz"][0]


def test_hash_hesla():
    h = hesla.zahashuj("dlouhé heslo 123")
    assert h.startswith("scrypt$") and hesla.over("dlouhé heslo 123", h) and not hesla.over("jiné heslo", h)
    assert hesla.chyba_hesla("kratke", "kratke") and hesla.chyba_hesla("dlouheheslo1", "dlouheheslo2")
    assert hesla.chyba_hesla("aaaaaaaaaaaa", "aaaaaaaaaaaa") and hesla.chyba_hesla("pepa@firma.cz", "pepa@firma.cz", "pepa@firma.cz")
    assert hesla.chyba_hesla("Krov-pergola-2026", "Krov-pergola-2026", "pepa@firma.cz") is None


def test_pozvanka_nastaveni_a_prihlaseni(admin, novy_klient, monkeypatch):
    odeslane = []
    monkeypatch.setattr(brany, "email_odesli", lambda z: odeslane.append(z))
    # externista mimo firemní domény, pozvánka rovnou při založení
    r = admin.post("/uzivatele/pozvat", data={"email": "Montaz@Externi.cz", "jmeno": "Pepa Montážník",
                                              "role": ["ctenar"], "pozvanka": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "odkaz=" not in r.headers["location"]
    assert len(odeslane) == 1 and odeslane[0]["To"] == "montaz@externi.cz"
    url = re.search(r"https?://\S+/heslo/nastavit\?t=[\w-]+", odeslane[0].get_body(("plain",)).get_content()).group(0)
    token = url.split("t=")[1]
    k = novy_klient()
    assert "Nastavení hesla" in k.get(f"/heslo/nastavit?t={token}").text
    t = k.post("/heslo/nastavit", data={"t": token, "heslo": "kratke", "heslo2": "kratke"}).text
    assert "aspoň 10 znaků" in t
    r = k.post("/heslo/nastavit", data={"t": token, "heslo": "Krov-pergola-2026", "heslo2": "Krov-pergola-2026"},
               follow_redirects=False)
    assert r.status_code == 303 and "wfk_relace" in k.cookies
    assert "Odkaz už neplatí" in k.get(f"/heslo/nastavit?t={token}").text          # jednorázový
    # přihlášení e-mailem a heslem
    k2 = novy_klient()
    assert "Nesprávný e-mail nebo heslo" in k2.post("/auth/heslo", data={"email": "montaz@externi.cz", "heslo": "spatne"}).text
    r = k2.post("/auth/heslo", data={"email": " MONTAZ@externi.cz", "heslo": "Krov-pergola-2026"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/" and "wfk_relace" in k2.cookies
    assert k2.get("/", follow_redirects=False).status_code == 200
    # Google přihlášení externího účtu, který založil admin, projde; cizí ne
    assert prihlas(novy_klient(), "montaz@externi.cz").status_code == 200
    assert prihlas(novy_klient(), "nekdo@externi.cz").status_code == 403
    # neexistující účet – stejná chyba
    assert "Nesprávný e-mail nebo heslo" in novy_klient().post("/auth/heslo", data={"email": "x@y.cz", "heslo": "abc"}).text


def test_zamek_obnova_a_zruseni(admin, novy_klient, monkeypatch):
    odeslane = []
    monkeypatch.setattr(brany, "email_odesli", lambda z: odeslane.append(z))
    admin.post("/uzivatele/pozvat", data={"email": "tech@wood-forte.eu", "jmeno": "Technik", "role": ["technik"]})
    with db.spojeni() as conn:
        hesla.nastav(conn, "test", "tech@wood-forte.eu", "Puvodni-heslo-1")
    k = novy_klient()
    for _ in range(hesla.POKUSU):
        k.post("/auth/heslo", data={"email": "tech@wood-forte.eu", "heslo": "spatne"})
    t = k.post("/auth/heslo", data={"email": "tech@wood-forte.eu", "heslo": "Puvodni-heslo-1"}).text
    assert "Příliš mnoho chybných pokusů" in t and "wfk_relace" not in k.cookies
    # obnova zapomenutého hesla odemkne
    t = k.post("/heslo/zapomenute", data={"email": "tech@wood-forte.eu"}).text
    assert "Zkontrolujte e-mail" in t and len(odeslane) == 1
    assert "Zkontrolujte e-mail" in k.post("/heslo/zapomenute", data={"email": "nikdo@nikde.cz"}).text
    assert len(odeslane) == 1
    token = re.search(r"t=([\w-]+)", odeslane[0].get_body(("plain",)).get_content()).group(1)
    k.post("/heslo/nastavit", data={"t": token, "heslo": "Nove-heslo-2026", "heslo2": "Nove-heslo-2026"})
    k3 = novy_klient()
    assert k3.post("/auth/heslo", data={"email": "tech@wood-forte.eu", "heslo": "Nove-heslo-2026"},
                   follow_redirects=False).status_code == 303
    # admin: pozvánka bez e-mailu (Graph vypnutý) vrátí odkaz, zrušení hesla
    monkeypatch.setattr(brany, "email_odesli", lambda z: (_ for _ in ()).throw(brany.ChybaBrany("vypnuto")))
    r = admin.post("/uzivatele/heslo", data={"email": "tech@wood-forte.eu", "akce": "pozvat"}, follow_redirects=False)
    assert "/heslo/nastavit?t=" in _odkaz(r.headers["location"])
    assert "Odkaz pro uživatele" in admin.get(r.headers["location"]).text
    admin.post("/uzivatele/heslo", data={"email": "tech@wood-forte.eu", "akce": "zrusit"})
    assert "Nesprávný" in novy_klient().post("/auth/heslo", data={"email": "tech@wood-forte.eu", "heslo": "Nove-heslo-2026"}).text
    # vypnutý uživatel se heslem nepřihlásí
    with db.spojeni() as conn:
        hesla.nastav(conn, "test", "tech@wood-forte.eu", "Dalsi-heslo-2026")
        conn.execute("UPDATE uzivatel SET aktivni = false WHERE email = 'tech@wood-forte.eu'")
    assert "zablokovaný" in novy_klient().post("/auth/heslo", data={"email": "tech@wood-forte.eu", "heslo": "Dalsi-heslo-2026"}).text


def test_stranka_prihlaseni_ma_formular(klient):
    t = klient.get("/prihlaseni").text
    assert 'action="/auth/heslo"' in t and "Zapomenuté heslo" in t
