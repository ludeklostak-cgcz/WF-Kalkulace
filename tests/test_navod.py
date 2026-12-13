"""Návod k aplikaci: balík, F1 podle stránky, úpravy, načtení aktualizace."""
from app import db, navod


def test_balik_je_platny():
    kap = navod.nacti_balik("cs")
    klice = [k["klic"] for k in kap]
    assert len(kap) >= 20 and len(set(klice)) == len(klice) and "uvod" in klice
    for k in kap:                                           # nadřazené existují, obrázky existují
        assert not k["nadrazena"] or k["nadrazena"] in klice
        for obr in __import__("re").findall(r"\]\((/static/navod/[^)]+)\)", k["obsah"]):
            assert (navod.BALIK.parent / obr.lstrip("/")).exists(), obr
        for odkaz in __import__("re").findall(r"\]\(/navod/k/([a-z0-9-]+)\)", k["obsah"]):
            assert odkaz in klice, (k["klic"], odkaz)


def test_f1_podle_stranky(admin):
    r = admin.get("/api/navod?cesta=/poptavky/P-26-0001/kalkulace/2").json()
    assert r["klic"] == "kalkulace" and "<table>" in r["html"]
    assert admin.get("/api/navod?cesta=/poptavky/P-26-0001").json()["klic"] == "poptavky"
    assert admin.get("/api/navod?cesta=/sklad/karta/5").json()["klic"] == "sklad"
    assert admin.get("/api/navod?cesta=/nakup/objednavky/OBJ-26-0001").json()["klic"] == "sklad"
    assert admin.get("/api/navod?cesta=/neco/jineho").json()["klic"] == "uvod"
    t = admin.get("/navod/k/automaticky").text
    assert "Co aplikace dělá sama" in t and 'class="admonition' in t
    assert "Zakázky" in admin.get("/navod?q=záloha").text
    assert 'id="navod-f1"' in admin.get("/poptavky").text            # F1 okno v každé stránce


def test_uprava_a_aktualizace(admin, monkeypatch):
    admin.get("/navod")
    r = admin.post("/nastaveni/navod/uvod", data={"jazyk": "cs", "nazev": "Úvod (můj)", "obsah": "Můj text <script>x</script>",
                                                   "poradi": "10", "stranky": "/"}, follow_redirects=False)
    assert r.status_code == 303
    assert "Můj text" in admin.get("/navod/k/uvod").text and "<script>x" not in admin.get("/navod/k/uvod").text
    # nová verze balíku: úvod se změnil (konflikt), ovladani se změnilo (převezme se samo), nová kapitola
    puvodni = navod.nacti_balik

    def novy_balik(jazyk="cs"):
        kap = puvodni(jazyk)
        for k in kap:
            if k["klic"] in ("uvod", "ovladani"):
                k["obsah"] += "\nNOVINKA\n"
                k["otisk"] = navod.otisk(k)
        kap.append({"klic": "nova-kap", "nazev": "Nová kapitola", "nadrazena": None, "poradi": 999, "stranky": [],
                    "obsah": "x\n", "otisk": "abc"})
        return kap
    monkeypatch.setattr(navod, "nacti_balik", novy_balik)
    t = admin.get("/nastaveni/navod").text
    assert "Aktualizovaný návod k načtení (3)" in t and 'name="volba__uvod"' in t
    admin.post("/nastaveni/navod/nacist", data={"jazyk": "cs", "volba__uvod": "ponechat"})
    with db.spojeni() as conn:
        uvod = navod.kapitola(conn, "uvod")
        assert uvod["nazev"] == "Úvod (můj)" and "NOVINKA" not in uvod["obsah"]
        assert "NOVINKA" in navod.kapitola(conn, "ovladani")["obsah"] and navod.kapitola(conn, "nova-kap")
    assert "Návod odpovídá aktuální verzi" in admin.get("/nastaveni/navod").text


def test_prava_na_upravy(admin, novy_klient):
    from conftest import prihlas
    admin.post("/uzivatele/pozvat", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"]})
    k = novy_klient()
    prihlas(k, "petra@comfort-group.cz")
    assert k.get("/navod").status_code == 200 and "Upravit kapitolu" not in k.get("/navod").text
    assert k.post("/nastaveni/navod/uvod", data={"jazyk": "cs", "nazev": "x"}).status_code == 403
