"""Etapa 3a: skladové karty, příjem na paletách → kusy, kurz ČNB, výdej, převod, inventura, zakázky a brána zálohy."""
from decimal import Decimal

import pytest

from app import db, sklad
from conftest import prihlas
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import posli, prijem_zapnuty  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare


@pytest.fixture
def skladnik(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "sklad@comfort-group.cz", "jmeno": "Jana Skladová",
                                          "role": ["sklad"]})
    k = novy_klient()
    prihlas(k, "sklad@comfort-group.cz")
    return k


@pytest.fixture
def vyroba(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "dilna@comfort-group.cz", "role": ["vyroba"]})
    k = novy_klient()
    prihlas(k, "dilna@comfort-group.cz")
    return k


@pytest.fixture(autouse=True)
def kurz_cnb(monkeypatch):
    monkeypatch.setattr(sklad, "_stahni_kurz", lambda den, mena: Decimal("25.125"))


def _karta(klient, kod="BSH-140x200", ks_na_mj="24", **dalsi):
    data = {"kod": kod, "nazev": "BSH GL24h 140 × 200 × 13 000", "druh": "BSH hranoly", "delka_mm": "13000",
            "sirka_mm": "140", "tloustka_mm": "200", "nakupni_mj": "paleta", "ks_na_mj": ks_na_mj,
            "dodavatel": "Jafholz", "dodaci_lhuta_tydny": "4", "min_1": "10", **dalsi}
    r = klient.post("/sklad/karta/nova", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[3].split("?")[0])


def _stav(kid, sid):
    with db.spojeni() as conn:
        return sklad.stav(conn, kid, sid)


def test_prijem_paleta_na_kusy_kurz_vydej_prevod_inventura(skladnik):
    kid = _karta(skladnik)
    rym, sni = 1, 2
    # počáteční stav: 2 palety po 24 ks za 12 000 Kč / paleta → 48 ks po 500 Kč
    r = skladnik.post(f"/sklad/karta/{kid}/prijem", data={"druh": "pocatek", "sklad_id": rym, "mnozstvi": "2",
                                                          "jednotka": "mj", "cena": "12000", "cena_za": "mj"})
    assert r.status_code == 200 and "+48 ks" in r.text
    s = _stav(kid, rym)
    assert s["fyzicky"] == 48 and s["prumer"] == 500
    # příjem: paleta, na které je ve skutečnosti 20 ks, za 11 000 Kč → průměr (48×500 + 11 000) / 68
    skladnik.post(f"/sklad/karta/{kid}/prijem", data={"sklad_id": rym, "mnozstvi": "1", "ks_na_mj": "20",
                                                      "cena": "11000", "doklad": "DL-1"})
    s = _stav(kid, rym)
    assert s["fyzicky"] == 68 and round(s["prumer"], 2) == round(Decimal(35000) / 68, 2)
    # příjem do Sniny v EUR: kurz ČNB ke dni nákupu
    skladnik.post(f"/sklad/karta/{kid}/prijem", data={"sklad_id": sni, "mnozstvi": "10", "jednotka": "ks",
                                                      "cena": "20", "cena_za": "ks", "datum": "2026-12-01"})
    s = _stav(kid, sni)
    assert s["fyzicky"] == 10 and s["mena"] == "EUR" and s["prumer"] == 20 and s["prumer_czk"] == Decimal("502.5")
    with db.spojeni() as conn:
        assert conn.execute("SELECT kurz FROM kurz WHERE datum = '2026-12-01' AND mena = 'EUR'").fetchone()["kurz"] \
            == Decimal("25.125")
    # výdej bez zakázky v průměrné ceně
    r = skladnik.post(f"/sklad/karta/{kid}/vydej", data={"sklad_id": rym, "kusy": "8"})
    assert "Výdej 8 ks" in r.text and _stav(kid, rym)["fyzicky"] == 60
    # víc, než je na skladě, nejde
    r = skladnik.post(f"/sklad/karta/{kid}/vydej", data={"sklad_id": rym, "kusy": "61"})
    assert r.status_code == 409
    # převod Rýmařov → Snina: hodnota v Kč zůstane, v EUR přes kurz
    skladnik.post(f"/sklad/karta/{kid}/prevod", data={"z_sklad": rym, "do_sklad": sni, "kusy": "10",
                                                      "datum": "2026-12-01"})
    assert _stav(kid, rym)["fyzicky"] == 50 and _stav(kid, sni)["fyzicky"] == 20
    with db.spojeni() as conn:
        dovnitr = conn.execute("SELECT * FROM pohyb WHERE druh = 'prevod' AND kusy > 0").fetchone()
    assert dovnitr["mena"] == "EUR" and round(dovnitr["cena_ks"] * dovnitr["kurz"], 1) == \
        round(Decimal(35000) / 68, 1)
    # inventura: skutečně 49 → rozdíl −1
    r = skladnik.post(f"/sklad/karta/{kid}/inventura", data={"sklad_id": rym, "skutecne": "49"})
    assert "rozdíl −1" in r.text or "rozdíl -1" in r.text
    assert _stav(kid, rym)["fyzicky"] == 49
    # přehled a pod minimem (minimum Rýmařov 10)
    t = skladnik.get("/sklad").text
    assert "BSH-140x200" in t
    assert "BSH-140x200" not in skladnik.get("/sklad?minimum=1").text


def test_karta_upravy_duplicita_a_prava(skladnik, vyroba):
    kid = _karta(skladnik)
    assert skladnik.post("/sklad/karta/nova", data={"kod": "bsh-140X200", "nazev": "x", "ks_na_mj": "1"}).status_code == 409
    r = skladnik.post(f"/sklad/karta/{kid}", data={"kod": "BSH-140x200", "nazev": "BSH 140×200", "ks_na_mj": "30",
                                                    "nakupni_mj": "paleta", "aktivni_pole": "1", "aktivni": "1"})
    assert r.status_code == 200
    with db.spojeni() as conn:
        assert conn.execute("SELECT ks_na_mj FROM skladova_karta WHERE id = %s", (kid,)).fetchone()["ks_na_mj"] == 30
    # výroba vidí sklad bez cen a nesmí přijímat
    assert vyroba.get(f"/sklad/karta/{kid}").status_code == 200
    assert "Průměrná nákupní cena" not in vyroba.get(f"/sklad/karta/{kid}").text
    assert vyroba.post(f"/sklad/karta/{kid}/prijem", data={"sklad_id": 1, "mnozstvi": "1"}).status_code == 403


def test_zakazka_brana_zalohy_rezervace_a_vydej(klient, admin, technik, skladnik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET kod_op = 'OWF-26-0900' WHERE cislo = %s", (cislo,))
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/prijato").status_code == 200
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM zakazka").fetchone()
    assert z["cislo"].startswith("Z-") and z["cislo"].endswith("-0001") and z["stav"] == "ceka_zaloha"
    assert z["cislo"] in technik.get(f"/poptavky/{cislo}").text
    kid = _karta(skladnik)
    skladnik.post(f"/sklad/karta/{kid}/prijem", data={"druh": "pocatek", "sklad_id": 1, "mnozstvi": "1",
                                                      "cena": "2400"})          # 24 ks po 100 Kč
    zc = z["cislo"]
    # bez zálohy nejde rezervovat, termín ani posun stavu
    assert technik.post(f"/zakazky/{zc}/rezervace", data={"karta_id": kid, "sklad_id": 1, "kusy": "5"}).status_code == 409
    assert technik.post(f"/zakazky/{zc}/stav", data={"stav": "ve_fronte"}).status_code == 409
    assert technik.post(f"/zakazky/{zc}/zaloha", data={"datum": "2026-12-10"}).status_code == 403
    # záloha z iDokladu přes Make (podle kódu OP) → příprava výroby
    r = klient.post("/api/zakazky/zaloha", json={"kod_op": "OWF-26-0900", "datum": "2026-12-10", "doklad": "ZF-26-15",
                                                  "castka": "50000"}, headers={"x-wfk-token": "tajny-klic"})
    assert r.status_code == 200 and r.json() == {"ok": True, "zakazka": zc, "nova": True, "stav": "priprava"}
    assert klient.post("/api/zakazky/zaloha", json={"kod_op": "OWF-26-9999"},
                       headers={"x-wfk-token": "tajny-klic"}).json()["ok"] is False
    # rezervace: 30 ks při 24 na skladě → chybí 6
    r = technik.post(f"/zakazky/{zc}/rezervace", data={"karta_id": kid, "sklad_id": 1, "kusy": "30",
                                                        "potreba_do": "2027-01-15"})
    assert "chybí 6 ks" in r.text
    # výdej bez zakázky nesmí sáhnout na rezervovaný materiál
    assert skladnik.post(f"/sklad/karta/{kid}/vydej", data={"sklad_id": 1, "kusy": "1"}).status_code == 409
    # výdej z rezervace do zakázky
    with db.spojeni() as conn:
        rid = conn.execute("SELECT id FROM rezervace").fetchone()["id"]
    r = skladnik.post(f"/zakazky/{zc}/rezervace/{rid}/vydej", data={"kusy": "20"})
    assert r.status_code == 200 and "Vydáno 20 ks" in r.text
    with db.spojeni() as conn:
        rez = conn.execute("SELECT * FROM rezervace WHERE id = %s", (rid,)).fetchone()
    assert rez["vydano"] == 20 and rez["stav"] == "aktivni"
    t = technik.get(f"/zakazky/{zc}").text
    assert "Vydaný materiál" in t and "2\u00a0000 Kč" in t.replace(" 000 Kč", "\u00a0000 Kč")
    # storno uvolní zbytek rezervace
    technik.post(f"/zakazky/{zc}/stav", data={"stav": "storno"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM rezervace WHERE id = %s", (rid,)).fetchone()["stav"] == "zruseno"
    assert _stav(kid, 1)["rezervovano"] == 0


def test_vyjimka_administratora(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET kod_op = 'OWF-26-0901' WHERE cislo = %s", (cislo,))
    technik.post(f"/poptavky/{cislo}/kalkulace/1/prijato")
    with db.spojeni() as conn:
        zc = conn.execute("SELECT cislo FROM zakazka").fetchone()["cislo"]
    assert technik.post(f"/zakazky/{zc}/vyjimka", data={"duvod": "stálý zákazník, platí vždy"}).status_code == 403
    assert admin.post(f"/zakazky/{zc}/vyjimka", data={"duvod": "stálý zákazník, platí vždy"}).status_code == 200
    assert technik.post(f"/zakazky/{zc}/stav", data={"stav": "priprava"}).status_code == 200
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM zakazka").fetchone()["stav"] == "priprava"
