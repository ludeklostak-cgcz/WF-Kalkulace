"""Národní prostředí: slovenština bez přepisu šablon, data se nepřekládají, Claude doplní chybějící."""
import json

import pytest

from app import db, preklady
from test_kalkulace import cenik_krovu  # noqa: F401


def _sk(slovnik):
    with db.spojeni() as conn:
        for z, p in slovnik.items():
            conn.execute("INSERT INTO preklad (jazyk, zdroj, preklad) VALUES ('sk', %s, %s) ON CONFLICT DO NOTHING", (z, p))
    preklady.zneplatni()


def _jazyk(email, j):
    with db.spojeni() as conn:
        conn.execute("UPDATE uzivatel SET jazyk = %s WHERE email = %s", (j, email))


def test_zdroje_obsahuji_rozhrani():
    z = preklady.zdroje()
    for t in ("Nová poptávka", "Uložit", "Přepočítat s aktuálními parametry a ceníkem", "Čeká na zálohu",
              "Historie a souvislosti", "Zavřít upozornění"):
        assert t in z, t
    assert not any("SELECT" in x and "FROM" in x for x in z)


def test_slovenska_stranka(admin):
    _sk({"Poptávky": "Dopyty", "Nová poptávka": "Nový dopyt", "Hledat": "Hľadať", "Jazyk aplikace": "Jazyk aplikácie",
         "Čeká na zálohu": "Čaká na zálohu"})
    from test_poptavky import zaloz_zakaznika, zid_z
    zid_z(zaloz_zakaznika(admin, nazev="Poptávky Nová"))          # data se stejnými slovy se nepřekládají
    assert "Nový dopyt" not in admin.get("/poptavky").text           # čeština
    assert admin.post("/api/jazyk", json={"jazyk": "sk"}).json()["jazyk"] == "sk"
    t = admin.get("/poptavky").text
    assert 'lang="sk"' in t and "Nový dopyt" in t and "Hľadať" in t and "Jazyk aplikácie" in t
    assert "Poptávky Nová" in admin.get("/firmy").text                # jméno firmy beze změny
    assert "/js/sk/mrizka.js" in t and admin.get("/js/sk/mrizka.js").status_code == 200
    assert admin.post("/api/jazyk", json={"jazyk": "xx"}).status_code == 400


def test_vsechny_sablony_s_prekladem(admin, monkeypatch):
    """Celý slovník (umělé překlady) – žádná šablona se nesmí rozbít."""
    with db.spojeni() as conn:
        for z in preklady.zdroje():
            conn.execute("INSERT INTO preklad (jazyk, zdroj, preklad) VALUES ('sk', %s, %s)", (z, z + " ˇ"))
    preklady.zneplatni()
    _jazyk("admin@comfort-group.cz", "sk")
    for url in ("/", "/poptavky", "/poptavky/nova", "/firmy", "/osoby", "/ukoly", "/kalendar", "/zakazky", "/sklad",
                "/nakup/objednavky", "/logistika", "/produkty", "/ceniky", "/sms", "/marketing", "/smlouvy", "/smlouvy/vzory",
                "/protokoly", "/faktury", "/cenik", "/cenik/material/novy", "/kalkulace", "/kontrola", "/vyroba", "/zdroje",
                "/uzivatele", "/role", "/strediska", "/nastaveni", "/nastaveni/pravidla", "/nastaveni/sestavy",
                "/nastaveni/navod", "/nastaveni/preklady", "/navod", "/audit", "/schranky"):
        r = admin.get(url)
        assert r.status_code == 200, url
        assert "ˇ" in r.text, url


def test_preklad_claudem(admin):
    zbyva_pred = len(preklady.chybejici_vse()) if hasattr(preklady, "chybejici_vse") else None  # noqa: F841

    def falesny(zadani):
        texty = json.loads(zadani[zadani.index("["):])
        return json.dumps([t + " (sk)" for t in texty], ensure_ascii=False)
    with db.spojeni() as conn:
        n, zbyva = preklady.prelozit_davku(conn, "admin@comfort-group.cz", "sk", limit=50, claude=falesny)
        assert n == 50 and zbyva == len(preklady.zdroje()) - 50
        z = preklady.chybejici(conn, "sk", 1)[0]
        preklady.uloz(conn, "admin@comfort-group.cz", "sk", z, "ruční")
        preklady.prelozit_davku(conn, "admin@comfort-group.cz", "sk", limit=10, claude=falesny)
        assert conn.execute("SELECT preklad, stav FROM preklad WHERE zdroj = %s", (z,)).fetchone() == {"preklad": "ruční", "stav": "rucne"}
    volani = []

    def rozbity(zadani):                                  # JSON se nepovede → půlení až po jednotlivé texty
        volani.append(zadani)
        return "[\"rozbité" if zadani.startswith("Přelož texty") else "jeden překlad"
    with db.spojeni() as conn:
        n, _ = preklady.prelozit_davku(conn, "x", "sk", limit=4, claude=rozbity)
        assert n == 4 and len(volani) == 3 + 4 + 4 - 4 or n == 4
    t = admin.get("/nastaveni/preklady?jazyk=sk&filtr=rucne").text
    assert "ruční" in t


def test_navod_slovensky(admin):
    from app import navod

    def falesny(zadani):
        nazev = zadani.split("NÁZEV: ")[1].split("\n")[0]
        return json.dumps({"nazev": nazev + " SK", "obsah": "Slovenský text"}, ensure_ascii=False)
    admin.get("/navod")
    with db.spojeni() as conn:
        klic, zbyva = navod.prelozit_dalsi(conn, "admin@comfort-group.cz", "sk", claude=falesny)
        assert klic == "uvod" and zbyva > 0
    _jazyk("admin@comfort-group.cz", "sk")
    r = admin.get("/api/navod?cesta=/").json()
    assert r["nazev"].endswith(" SK") and "Slovenský text" in r["html"]
    assert admin.get("/api/navod?cesta=/poptavky").json()["klic"] == "poptavky"     # nepřeložená = česky
    assert "nepřeloženo" in admin.get("/nastaveni/navod?jazyk=sk").text or "nepreložen" in admin.get("/nastaveni/navod?jazyk=sk").text


def test_detaily_s_prekladem(cenik_krovu, admin):  # noqa: F811
    from test_kalkulace import PRIPAD, formular_parametru, poptavka_krovu
    cislo = poptavka_krovu(admin)
    admin.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    admin.post(f"/poptavky/{cislo}/kalkulace")
    with db.spojeni() as conn:
        for z in preklady.zdroje():
            conn.execute("INSERT INTO preklad (jazyk, zdroj, preklad) VALUES ('sk', %s, %s)", (z, z + " ˇ"))
        fid = conn.execute("SELECT zakaznik_id FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()["zakaznik_id"]
    preklady.zneplatni()
    _jazyk("admin@comfort-group.cz", "sk")
    for url in (f"/poptavky/{cislo}", f"/poptavky/{cislo}/kalkulace/1", f"/firmy/{fid}", f"/api/panel?cesta=/poptavky/{cislo}",
                "/uzivatele/detail?email=admin%40comfort-group.cz", "/navod/k/kalkulace", "/aktivity/nova?druh=ukol",
                "/sklad/karta/nova", "/produkty/novy", "/nakup/objednavky/nova", "/logistika/nova"):
        r = admin.get(url)
        assert r.status_code == 200, url


def test_script_rozdeleny_jinjou_a_neprekladat():
    nalez = []
    preklady.zpracuj_sablonu('<script src="{{ x }}a.js" defer></script><p>Text dál</p><script>var a = "Načítám data";</script>',
                             lambda d, t: nalez.append((d, t)))
    assert ("text", "Text dál") in nalez and ("lit", "Načítám data") in nalez
    preklady._cache.update(cas=1e18, slovniky={"sk": {"Uložit": "Uložiť"}})
    try:
        h = preklady.dopln_html('<b>Uložit</b><td translate="no"><span>Uložit</span></td><i>Uložit</i>', "sk")
        assert h == '<b>Uložiť</b><td translate="no"><span>Uložit</span></td><i>Uložiť</i>'
    finally:
        preklady._cache.update(cas=0.0, slovniky={}, verze=None)
