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
