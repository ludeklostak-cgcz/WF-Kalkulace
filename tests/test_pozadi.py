"""Úlohy na pozadí a hodiny v liště (převzato ze Stavby-legal)."""
from fastapi import HTTPException

from app import db, pozadi


def test_uloha_hodiny_a_otevreni(admin):
    uid = pozadi.spust("admin@comfort-group.cz", "test", "Zkušební úloha", lambda _u: ("/poptavky", "hotovo za chvilku"))
    r = admin.get("/pozadi/stav")
    assert r.status_code == 200 and 'id="pozadi"' in r.text and "Zkušební úloha" in r.text and "hotovo za chvilku" in r.text
    assert 'class="pozadi hotovo"' in r.text
    assert 'id="pozadi"' in admin.get("/").text                 # hodiny jsou v liště každé stránky
    r = admin.get(f"/pozadi/{uid}/otevrit", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/poptavky"
    assert "Zkušební úloha" not in admin.get("/pozadi/stav").text  # přečtená zmizí


def test_chyba_a_presmerovani(admin):
    def spatne(_u):
        raise HTTPException(status_code=409, detail="Nejde to.")
    uid = pozadi.spust("admin@comfort-group.cz", "test", "Chybná úloha", spatne)
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav, zprava FROM uloha_pozadi WHERE id = %s", (uid,)).fetchone() == \
            {"stav": "chyba", "zprava": "Nejde to."}
    r = pozadi.presmeruj(uid, "admin@comfort-group.cz", "/poptavky", "běží")
    assert "Nepovedlo" in r.headers["location"]
    assert "chyba: Nejde to." in admin.get("/pozadi/stav").text
    r = admin.post(f"/pozadi/{uid}/videno", data={"zpet": "//zle.cz"}, follow_redirects=False)
    assert r.headers["location"] == "/"
    assert "Chybná úloha" not in admin.get("/pozadi/stav").text


def test_bezici_se_nespousti_dvakrat(admin, monkeypatch):
    monkeypatch.setattr(pozadi, "SYNCHRONNE", False)
    monkeypatch.setattr(pozadi.threading, "Thread", lambda **k: type("T", (), {"start": lambda self: None})())
    a = pozadi.spust("admin@comfort-group.cz", "test", "Dlouhá", lambda _u: ("/", ""))
    b = pozadi.spust("admin@comfort-group.cz", "test", "Dlouhá", lambda _u: ("/", ""))
    assert a == b
    r = admin.get("/pozadi/stav")
    assert 'data-bezi="1"' in r.text and "1 běží" in r.text
    r = pozadi.presmeruj(a, "admin@comfort-group.cz", "/poptavky", "Běží na pozadí")
    assert r.headers["location"].startswith("/poptavky?zprava=B")
