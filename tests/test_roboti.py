"""Intranet se nesmí dostat do vyhledávačů (Luděk 12. 12. 2026)."""


def test_zakaz_indexace(klient):
    r = klient.get("/robots.txt")
    assert r.status_code == 200 and "Disallow: /" in r.text and "Allow: /prihlaseni$" in r.text
    p = klient.get("/prihlaseni")
    assert "noindex" in p.headers["x-robots-tag"] and 'name="robots" content="noindex' in p.text
    assert "noindex" in klient.get("/", follow_redirects=False).headers["x-robots-tag"]
    assert "noindex" in klient.get("/static/styl.css").headers["x-robots-tag"]


def test_roboti_ai_nikam(klient):
    t = klient.get("/robots.txt").text
    blok = t.split("\n\n")[0]
    assert "User-agent: GPTBot" in blok and "User-agent: ClaudeBot" in blok and blok.rstrip().endswith("Disallow: /")
    assert "noindex" in klient.get("/favicon.ico").headers["x-robots-tag"]


def test_titulek_prihlaseni(klient):
    p = klient.get("/prihlaseni").text
    assert "<title>Přihlášení | CRM WOOD FORTE | Comfort group</title>" in p
    assert 'href="/static/logo_wf.svg" type="image/svg+xml"' in p and "<h1>CRM WOOD FORTE</h1>" in p


def test_titulek_logo_favicon(klient, admin):
    t = admin.get("/").text
    assert "| CRM WOOD FORTE | Comfort group</title>" in t and 'src="/static/logo_wf.svg"' in t
    assert "logo_cg.png" not in t
    f = klient.get("/favicon.ico")
    assert f.status_code == 200 and f.headers["content-type"] == "image/x-icon" and f.content[:4] == b"\x00\x00\x01\x00"
    assert klient.get("/static/apple-touch-icon.png").status_code == 200
