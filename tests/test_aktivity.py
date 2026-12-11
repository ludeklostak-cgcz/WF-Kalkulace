"""Úkoly a události: založení, vazby, splnění, kalendář, práva „jen moje“, přehled, připomenutí."""
import datetime as dt

from app import aktivity as ak
from app import db
from conftest import prihlas
from test_poptavky import ROK, obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)
from test_sklad import kurz_cnb, skladnik  # noqa: F401  (fixtures)

P = ak.PRAHA


def _za(dni=0, hodin=0):
    return (dt.datetime.now(P) + dt.timedelta(days=dni, hours=hodin)).strftime("%Y-%m-%dT%H:%M")


def test_ukol_s_vazbou_na_poptavku_a_splneni(admin, obchod):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Stavby Novák"))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email"})
    cislo = f"P-{ROK:02d}-0001"
    r = obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Zavolat kvůli zaměření", "zacatek": _za(-1),
                                           "poptavka": cislo, "priorita": "vysoka", "zpet": f"/poptavky/{cislo}"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/poptavky/{cislo}")
    with db.spojeni() as conn:
        a = conn.execute("SELECT * FROM aktivita").fetchone()
    assert a["firma_id"] == zid and a["resitel"] == "petra@comfort-group.cz"          # firma z poptávky
    t = obchod.get(f"/poptavky/{cislo}").text
    assert "Zavolat kvůli zaměření" in t and 'data-panel="ukoly"' in t
    assert "Zavolat kvůli zaměření" in obchod.get(f"/firmy/{zid}?tab=komunikace").text
    u = obchod.get("/ukoly").text
    assert "po termínu" in u and "vysoká priorita" in u
    assert "Zavolat kvůli zaměření" in obchod.get("/").text                           # přehled
    obchod.post(f"/aktivity/{a['id']}/stav", data={"stav": "hotovo", "vysledek": "Domluveno na úterý"})
    with db.spojeni() as conn:
        a = ak.aktivita(conn, a["id"])
    assert a["stav"] == "hotovo" and a["hotovo_kdo"] == "petra@comfort-group.cz" and a["vysledek"] == "Domluveno na úterý"
    assert "Zavolat kvůli zaměření" not in obchod.get("/ukoly").text                   # jen otevřené
    assert "Zavolat kvůli zaměření" in obchod.get("/ukoly?stav=hotovo").text
    assert obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": ""}).status_code == 400
    assert obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "x", "poptavka": "P-99-9999"}).status_code == 400


def test_udalost_v_kalendari(admin, obchod):  # noqa: F811
    po, dny = ak.tyden()
    st = dny[2].isoformat()
    obchod.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Zaměření Děčín", "zacatek": f"{st}T10:00",
                                       "konec": f"{st}T12:00", "misto": "Lipová 12, Děčín", "pripomenout_min": "60",
                                       "kanal": ["email", "sms"], "ucastnik": ["admin@comfort-group.cz"]})
    obchod.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Veletrh", "cely_den": "1",
                                       "zacatek": dny[3].isoformat(), "konec": dny[4].isoformat()})
    assert obchod.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Bez času"}).status_code == 400
    assert obchod.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Obráceně", "zacatek": f"{st}T10:00",
                                              "konec": f"{st}T09:00"}).status_code == 400
    with db.spojeni() as conn:
        kal = ak.kalendar(conn, po, kdo="petra@comfort-group.cz")
        veletrh = conn.execute("SELECT * FROM aktivita WHERE nazev = 'Veletrh'").fetchone()
        zam = conn.execute("SELECT * FROM aktivita WHERE nazev = 'Zaměření Děčín'").fetchone()
    assert [a["nazev"] for a in kal[dny[2]]] == ["Zaměření Děčín"]
    assert [a["nazev"] for a in kal[dny[3]]] == ["Veletrh"] and [a["nazev"] for a in kal[dny[4]]] == ["Veletrh"]
    assert veletrh["cely_den"] and veletrh["konec"].astimezone(P).hour == 23
    assert zam["pripomenout_kanaly"] == ["email", "sms"] and zam["ucastnici"] == ["admin@comfort-group.cz"]
    t = obchod.get("/kalendar").text
    assert "Zaměření Děčín" in t and "10:00" in t and "celý den" in t
    assert "Zaměření Děčín" in admin.get("/kalendar").text                             # účastník
    assert "Zaměření Děčín" not in obchod.get(f"/kalendar?tyden={(po + dt.timedelta(days=7)).isoformat()}").text
    # připomenutí: 60 min před začátkem
    with db.spojeni() as conn:
        zac = zam["zacatek"]
        assert zam["id"] in [a["id"] for a in ak.k_pripomenuti(conn, zac - dt.timedelta(minutes=30))]
        assert zam["id"] not in [a["id"] for a in ak.k_pripomenuti(conn, zac - dt.timedelta(minutes=90))]
        ak.oznac_pripomenuto(conn, zam["id"])
        assert zam["id"] not in [a["id"] for a in ak.k_pripomenuti(conn, zac)]
    # přesun termínu = připomenout znovu
    obchod.post(f"/aktivity/{zam['id']}", data={"druh": "udalost", "nazev": "Zaměření Děčín", "zacatek": f"{st}T13:00",
                                               "pripomenout_min": "60", "kanal": "email"})
    with db.spojeni() as conn:
        z2 = conn.execute("SELECT * FROM aktivita WHERE id = %s", (zam["id"],)).fetchone()
    assert z2["pripomenuto"] is None and z2["zacatek"].astimezone(P).hour == 13


def test_prava_jen_moje(admin, obchod, skladnik):  # noqa: F811
    obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Úkol obchodu"})
    obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Pro sklad", "resitel": "sklad@comfort-group.cz"})
    with db.spojeni() as conn:
        cizi = conn.execute("SELECT id FROM aktivita WHERE nazev = 'Úkol obchodu'").fetchone()["id"]
        pro_sklad = conn.execute("SELECT id FROM aktivita WHERE nazev = 'Pro sklad'").fetchone()["id"]
    # sklad: čtení jen moje
    t = skladnik.get("/ukoly?kdo=vse").text
    assert "Pro sklad" in t and "Úkol obchodu" not in t
    assert skladnik.get(f"/aktivity/{cizi}").status_code == 403
    assert skladnik.post(f"/aktivity/{cizi}/stav", data={"stav": "hotovo"}).status_code == 403
    assert skladnik.post(f"/aktivity/{pro_sklad}/stav", data={"stav": "hotovo"}).status_code == 200
    # obchodník vidí vše, ale upravuje jen svoje (zakladatel)
    assert "Pro sklad" in obchod.get("/ukoly?kdo=vse&stav=vse").text
    obchod.post("/uzivatele/pozvat", data={"email": "x@comfort-group.cz"})              # bez práva, nic
    assert admin.post(f"/aktivity/{cizi}/stav", data={"stav": "zruseno"}).status_code == 200
    assert "Úkol obchodu" in obchod.get("/ukoly?stav=zruseno").text
    assert obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "x", "resitel": "neznamy@x.cz"}).status_code == 400


def test_ctenar_jen_cte(admin, novy_klient, obchod):  # noqa: F811
    obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Viditelný úkol"})
    admin.post("/uzivatele/pozvat", data={"email": "cte@comfort-group.cz", "role": ["ctenar"]})
    k = novy_klient()
    prihlas(k, "cte@comfort-group.cz")
    assert "Viditelný úkol" in k.get("/ukoly?kdo=vse").text
    assert k.get("/aktivity/nova").status_code == 403
    assert "Nový úkol" not in k.get("/ukoly").text


def test_vazby_na_moduly_hotovo_soukrome_a_popis(admin, obchod):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Stavby Novák"))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email"})
    cislo = f"P-{ROK:02d}-0001"
    with db.spojeni() as conn:
        kid = conn.execute("INSERT INTO skladova_karta (kod, nazev) VALUES ('BSH-1', 'Hranol BSH') RETURNING id").fetchone()["id"]
    r = admin.post("/aktivity/nova", data={
        "druh": "ukol", "nazev": "Objednat hranoly", "vazba_typ": ["poptavka", "karta"], "vazba_id": [cislo, str(kid)],
        "popis": '<p style="text-align:center"><b>Důležité</b> <span style="color:#c62828">rychle</span> '
                 '<a href="https://wood-forte.eu">web</a><script>alert(1)</script><img src=x onerror=alert(1)></p>',
        "hotovo": "1", "vysledek": "Objednáno", "soukroma": "1"}, follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        a = ak.aktivita(conn, conn.execute("SELECT max(id) AS i FROM aktivita").fetchone()["i"])
    assert a["stav"] == "hotovo" and a["vysledek"] == "Objednáno" and a["soukroma"]
    assert a["poptavka_id"] and a["firma_id"] == zid                                   # první poptávka do sloupce
    assert {(v["typ"], v["id"]) for v in a["vazby"]} == {("poptavka", cislo), ("karta", str(kid))}
    assert "<script" not in a["popis"] and "onerror" not in a["popis"] and "<b>Důležité</b>" in a["popis"]
    assert "color:#c62828" in a["popis"].replace(" ", "") and 'rel="noopener noreferrer"' in a["popis"]
    # soukromé: obchodník ji nevidí v seznamu ani v detailu, v kalendáři jen „Soukromé“
    assert "Objednat hranoly" in admin.get("/ukoly?stav=hotovo").text
    assert "Objednat hranoly" not in obchod.get("/ukoly?kdo=vse&stav=hotovo").text
    assert obchod.get(f"/aktivity/{a['id']}").status_code == 403
    assert "Objednat hranoly" in admin.get(f"/ukoly?kdo=vse&stav=vse&vazba=karta:{kid}").text
    assert admin.post("/aktivity/nova", data={"druh": "ukol", "nazev": "x", "vazba_typ": "karta",
                                              "vazba_id": "999999"}).status_code == 400
    # úprava vazeb
    admin.post(f"/aktivity/{a['id']}", data={"druh": "ukol", "nazev": "Objednat hranoly", "vazba_typ": "karta",
                                             "vazba_id": str(kid), "soukroma": "1"})
    with db.spojeni() as conn:
        assert [v["typ"] for v in ak.aktivita(conn, a["id"])["vazby"]] == ["karta"]
    d = admin.get(f"/aktivity/nova?vazba=karta:{kid}").text
    assert "BSH-1 Hranol BSH" in d and "Přidat vazbu" in d


def test_kalendar_pohledy_a_misto(admin, monkeypatch):
    from app import mapy
    for p in ("den", "pracovni", "tyden", "mesic"):
        r = admin.get(f"/kalendar?pohled={p}&datum=2026-12-10")
        assert r.status_code == 200 and 'type="date"' in r.text
    assert "Prosinec 2026" in admin.get("/kalendar?pohled=mesic&datum=2026-12-10").text
    assert "Pátek" not in admin.get("/kalendar?pohled=den&datum=2026-12-10").text      # 10. 12. 2026 je čtvrtek
    monkeypatch.setattr(mapy, "hledej_misto", lambda q, kdo=None: [
        {"nazev": "Rýmařov", "adresa": "Rýmařov, Česko", "typ": "obec", "lat": 49.93, "lon": 17.27}])
    d = admin.get("/api/misto?q=Rýmař").json()
    assert d["mista"][0]["typ"] == "obec" and d["poskytovatel"] == "google"
    r = admin.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Zaměření", "zacatek": _za(1),
                                           "misto": "Rýmařov, Česko", "misto_lat": "49.93", "misto_lon": "17.27",
                                           "misto_typ": "obec", "misto_zdroj": "google"}, follow_redirects=False)
    aid = int(r.headers["location"].split("/aktivity/")[1].split("?")[0])
    t = admin.get(f"/aktivity/{aid}").text
    assert "ověřeno" in t and "google.com/maps/search/?api=1&amp;query=49.93%2C17.27" in t
    admin.post("/nastaveni/pravidla/mapy", data={"poskytovatel": "mapycz"})
    assert "Mapy.cz" in admin.get("/nastaveni/pravidla").text
    assert mapy.odkaz(49.93, 17.27, "mapycz").startswith("https://mapy.cz/")


def test_prehled_widgety_a_rozlozeni(admin, obchod):  # noqa: F811
    admin.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Úkol po termínu", "zacatek": _za(-2)})
    admin.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Úkol pro Petru", "zacatek": _za(3),
                                       "resitel": "petra@comfort-group.cz"})
    admin.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Schůzka u klienta", "zacatek": _za(1)})
    t = admin.get("/").text
    for w in ("Úkoly po termínu", "Nadcházející úkoly", "Schůzky a události", "Delegované úkoly", "Obchodní souhrn",
              "Obrat po měsících", "Upravit plochu"):
        assert w in t
    assert "Úkol po termínu" in t and "Schůzka u klienta" in t and "Úkol pro Petru" in t     # delegovaný
    assert "Zatím žádné vyhrané zakázky" in t
    from app import prehled as ph
    svg = str(ph.graf_svg([{"mesic": dt.date(2026, m, 1), "obrat": m * 100000.0, "zakazek": 1} for m in range(1, 13)]))
    assert svg.count('class="graf-sloupec"') == 12 and "pro 2026: 1\xa0200\xa0000 Kč" in svg and "1\xa0200 tis." in svg
    assert "Obrat po měsících" in obchod.get("/").text                                         # obchodník má právo na ceny
    r = admin.post("/prehled/rozlozeni", json={"poradi": ["obchod", "ukoly_po"],
                                               "widgety": {"graf": {"skryty": True}, "obchod": {"velikost": "s", "barva": "ruzova"},
                                                           "neznamy": {"skryty": True}}})
    assert r.status_code == 200
    t = admin.get("/").text
    assert t.index('data-klic="obchod"') < t.index('data-klic="ukoly_po"') < t.index('data-klic="ukoly_pred"')
    assert 'data-klic="obchod" data-velikost="s" data-barva="ruzova"' in t
    assert 'data-klic="graf"' in t and 'hidden aria-label="Obrat po měsících"' in t
    admin.post("/prehled/rozlozeni", json={"vychozi": True})
    assert 'data-klic="ukoly_po" data-velikost="m"' in admin.get("/").text
