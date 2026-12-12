"""Úkoly a koš: poptávka v koši zruší své otevřené úkoly (obnovení je vrátí), hromadné smazání úkolů s právem."""
import datetime as dt

from app import aktivity as ak
from app import db
from test_poptavky import ROK, obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)

P = ak.PRAHA


def _za(dni=0):
    return (dt.datetime.now(P) + dt.timedelta(days=dni)).strftime("%Y-%m-%dT%H:%M")


def _ukol(klient, nazev, **d):
    klient.post("/aktivity/nova", data={"druh": "ukol", "nazev": nazev, "zacatek": _za(1), **d})
    with db.spojeni() as conn:
        return conn.execute("SELECT id FROM aktivita WHERE nazev = %s", (nazev,)).fetchone()["id"]


def _stav(aid):
    with db.spojeni() as conn:
        return conn.execute("SELECT stav, smazano, vysledek FROM aktivita WHERE id = %s", (aid,)).fetchone()


def test_poptavka_v_kosi_zrusi_ukoly_a_obnoveni_je_vrati(admin, obchod):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Stavby Novák"))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email"})
    cislo = f"P-{ROK:02d}-0001"
    otevreny = _ukol(obchod, "Zavolat klientovi", poptavka=cislo)
    splneny = _ukol(obchod, "Poslat nabídku", poptavka=cislo)
    obchod.post(f"/aktivity/{splneny}/stav", data={"stav": "hotovo", "vysledek": "Posláno"})
    jiny = _ukol(obchod, "Úkol bez poptávky")
    admin.post("/poptavky/hromadne", data={"akce": "smazat", "cisla": [cislo]})
    with db.spojeni() as conn:
        assert conn.execute("SELECT smazano FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()["smazano"]
        historie = [r["text"] for r in conn.execute(
            "SELECT text FROM poptavka_udalost u JOIN poptavka p ON p.id = u.poptavka_id WHERE p.cislo = %s", (cislo,))]
    a = _stav(otevreny)
    assert a["stav"] == "zruseno" and "přesunuta do koše" in a["vysledek"]
    assert _stav(splneny)["stav"] == "hotovo" and _stav(jiny)["stav"] == "otevreno"
    assert any("zrušeno otevřených úkolů a událostí: 1" in t for t in historie)
    assert "Zavolat klientovi" not in obchod.get("/ukoly").text
    admin.post("/poptavky/hromadne", data={"akce": "obnovit_kos", "cisla": [cislo], "slozka": "kos"})
    a = _stav(otevreny)
    assert a["stav"] == "otevreno" and a["vysledek"] == "" and _stav(splneny)["stav"] == "hotovo"


def test_hromadne_smazani_ukolu_jen_s_pravem(admin, obchod):  # noqa: F811
    a1 = _ukol(obchod, "Úkol A")
    a2 = _ukol(obchod, "Úkol B")
    obchod.post(f"/aktivity/{a2}/stav", data={"stav": "hotovo"})
    # obchodník (bez zvláštního práva) akci nevidí a nesmí ji provést, koš nevidí
    assert '"kod": "kos"' not in obchod.get("/ukoly").text.replace("&#34;", '"')
    assert obchod.post("/hromadne/aktivita/kos", data={"ids": [a1]}).status_code == 403
    assert obchod.get("/ukoly?stav=kos").status_code == 403
    assert obchod.post(f"/aktivity/{a1}/kos", data={"akce": "smazat"}).status_code == 403
    # administrátor smaže oba
    assert '"kod": "kos"' in admin.get("/ukoly?kdo=vse").text.replace("&#34;", '"')
    assert admin.post("/hromadne/aktivita/kos", data={"ids": [a1, a2]}).status_code in (200, 303)
    assert _stav(a1)["smazano"] and _stav(a1)["stav"] == "zruseno"
    t = admin.get("/ukoly?kdo=vse&stav=vse&druh=").text
    assert "Úkol A" not in t and "Úkol B" not in t
    kos = admin.get("/ukoly?kdo=vse&stav=kos&druh=").text
    assert "Úkol A" in kos and "Úkol B" in kos and '"kod": "obnovit"' in kos.replace("&#34;", '"')
    assert "v koši" in admin.get(f"/aktivity/{a1}").text
    # obnovení vrátí původní stav
    admin.post("/hromadne/aktivita/obnovit", data={"ids": [a1, a2]})
    assert _stav(a1)["stav"] == "otevreno" and not _stav(a1)["smazano"] and _stav(a2)["stav"] == "hotovo"
    # smazání z detailu
    admin.post(f"/aktivity/{a1}/kos", data={"akce": "smazat"})
    assert _stav(a1)["smazano"]
    admin.post(f"/aktivity/{a1}/kos", data={"akce": "obnovit"})
    assert not _stav(a1)["smazano"]


def test_pravo_mazani_ukolu_jde_dat_roli(admin, obchod):  # noqa: F811
    from app import prava
    assert "mazani_aktivit" in prava.ZVLASTNI
    assert not prava.zvlastni({"email": "x", "role": ["obchodnik", "technik"]}, "mazani_aktivit")
    assert "Mazání úkolů a událostí" in admin.get("/role/obchodnik").text
