"""Zavíratelná upozornění – pamatují se za uživatele a stránku."""
import re


def _skryta(html):
    return re.search(r'skryta = (\[[^\]]*\])', html).group(1)


def test_zavrit_a_obnovit(admin, novy_klient):
    from conftest import prihlas
    t = admin.get("/uzivatele").text
    assert "wfUpozorneni" in t and _skryta(t) == "[]"
    assert 'id="upozorneni-obnovit" onclick="wfUpozorneni.obnov()" hidden' in t
    assert admin.post("/api/upozorneni", json={"cesta": "/uzivatele", "otisk": "abc123"}).json()["skryta"] == ["abc123"]
    t = admin.get("/uzivatele?x=1").text
    assert _skryta(t) == '["abc123"]' and 'onclick="wfUpozorneni.obnov()" hidden' not in t
    assert _skryta(admin.get("/cenik").text) == "[]"                       # jiná stránka
    assert admin.post("/api/upozorneni", json={"cesta": "/uzivatele", "otisk": "<script>"}).status_code == 400
    admin.post("/uzivatele/pozvat", data={"email": "technik@comfort-group.cz", "role": ["technik"]})
    k = novy_klient()
    prihlas(k, "technik@comfort-group.cz")
    assert _skryta(k.get("/poptavky").text) == "[]"
    admin.post("/api/upozorneni", json={"cesta": "/uzivatele", "obnovit": True})
    assert _skryta(admin.get("/uzivatele").text) == "[]"


def test_neprihlaseny(klient):
    assert klient.post("/api/upozorneni", json={"cesta": "/", "otisk": "a"}, follow_redirects=False).status_code in (303, 401, 307)
    assert "wfUpozorneni" not in klient.get("/prihlaseni").text
