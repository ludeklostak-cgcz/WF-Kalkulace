"""Intranet se nesmí dostat do vyhledávačů (Luděk 12. 12. 2026)."""


def test_zakaz_indexace(klient):
    r = klient.get("/robots.txt")
    assert r.status_code == 200 and "Disallow: /" in r.text and "Allow: /prihlaseni$" in r.text
    p = klient.get("/prihlaseni")
    assert "noindex" in p.headers["x-robots-tag"] and 'name="robots" content="noindex' in p.text
    assert "noindex" in klient.get("/", follow_redirects=False).headers["x-robots-tag"]
    assert "noindex" in klient.get("/static/styl.css").headers["x-robots-tag"]
