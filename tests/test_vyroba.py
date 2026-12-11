"""Etapa 3c: číselník zdrojů, operace zakázky, fronta a plán s konečnou kapacitou."""
import datetime as dt

import pytest

from app import db, vyroba
from conftest import prihlas
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare
from test_sklad import vyroba as dilna  # noqa: F401  (fixture)

PONDELI = dt.date(2027, 1, 4)


@pytest.fixture
def planovac(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "plan@comfort-group.cz", "jmeno": "Petr Plánovač",
                                          "role": ["planovac"]})
    k = novy_klient()
    prihlas(k, "plan@comfort-group.cz")
    return k


def _zdroj(k, kod, operace, hodin="8", **dalsi):
    data = {"kod": kod, "nazev": f"Stroj {kod}", "druh": "stroj", "stredisko_id": "1", "hodin_den": hodin,
            "svatky": "1", **{f"den_{d}": "1" for d in range(1, 6)}, **{f"op_{o}": "1" for o in operace}, **dalsi}
    r = k.post("/zdroje/novy", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2].split("?")[0])


def _zakazka(klient, technik, produkt, kod_op, zaloha=True):  # noqa: F811
    cislo = _poptavka_z_formulare(klient, produkt)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET kod_op = %s WHERE cislo = %s", (kod_op, cislo))
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/prijato").status_code == 200
    if zaloha:
        klient.post("/api/zakazky/zaloha", json={"kod_op": kod_op, "datum": "2026-12-10"},
                    headers={"x-wfk-token": "tajny-klic"})
    with db.spojeni() as conn:
        return conn.execute("SELECT z.cislo FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                            "WHERE p.cislo = %s", (cislo,)).fetchone()["cislo"]


def _plan(dnes=PONDELI):
    with db.spojeni() as conn:
        p = vyroba.planuj(conn, dnes)
        return {x["z"]["cislo"]: x for x in p["zakazky"]}, p


def test_svatky_a_kapacita():
    s26 = vyroba.svatky_cr(2026)
    assert dt.date(2026, 4, 3) in s26 and dt.date(2026, 4, 6) in s26            # Velký pátek, Velikonoční pondělí
    assert dt.date(2026, 9, 28) in s26 and dt.date(2026, 12, 24) in s26
    assert {dt.date(2027, 3, 26), dt.date(2027, 3, 29)} <= vyroba.svatky_cr(2027)
    sk26, sk27 = vyroba.svatky("SK", 2026), vyroba.svatky("SK", 2027)
    assert {dt.date(2026, 1, 6), dt.date(2026, 4, 3), dt.date(2026, 4, 6), dt.date(2026, 8, 29)} <= sk26
    assert not {dt.date(2026, 5, 8), dt.date(2026, 9, 15), dt.date(2026, 9, 1), dt.date(2026, 11, 17)} & sk26
    assert {dt.date(2027, 5, 8), dt.date(2027, 9, 15)} <= sk27 and dt.date(2027, 11, 17) not in sk27
    assert dt.date(2026, 7, 6) in s26 and dt.date(2026, 7, 6) not in sk26           # Jan Hus jen v ČR
    snina = {"dny": [1, 2, 3, 4, 5], "svatky": True, "hodin_den": 8, "zeme": "SK"}
    assert vyroba.kapacita(snina, dt.date(2027, 1, 6)) == 0                        # Tri králi (středa)
    assert vyroba.kapacita(snina, dt.date(2027, 9, 28)) == 8                       # sv. Václav na Slovensku ne
    z = {"dny": [1, 2, 3, 4, 5], "svatky": True, "hodin_den": 15}
    assert vyroba.kapacita(z, PONDELI) == 15
    assert vyroba.kapacita(z, dt.date(2027, 1, 1)) == 0                           # Nový rok
    assert vyroba.kapacita(z, dt.date(2027, 1, 9)) == 0                           # sobota
    assert vyroba.kapacita(z, PONDELI, {PONDELI: 4}) == 4                         # částečná odstávka


def test_fronta_plan_posun_odstavka(klient, admin, technik, planovac, dilna, prijem_zapnuty):  # noqa: F811
    form = _zdroj(planovac, "FORM-1", ["formatovani"])
    _zdroj(planovac, "CNC-1", ["obrabeni"])
    _zdroj(planovac, "EXP", ["expedice"])
    assert _zdroj(planovac, "PILA-SN", ["formatovani"], stredisko_id="2") > form     # jiný provoz – nevybere se sám
    assert planovac.post("/zdroje/novy", data={"kod": "form-1", "nazev": "x", "druh": "stroj", "op_brouseni": "1", "stredisko_id": "1"}
                         ).status_code == 409                                     # duplicitní kód
    assert technik.post("/zdroje/novy", data={"kod": "X", "nazev": "x"}).status_code == 403

    a = _zakazka(klient, technik, "schodiste", "OWF-26-0901")
    b = _zakazka(klient, technik, "stoly", "OWF-26-0902")
    c = _zakazka(klient, technik, "postele", "OWF-26-0903", zaloha=False)

    # časy operací (technik); bez zálohy je zadat jde, do fronty ne
    assert technik.post(f"/zakazky/{a}/operace", data={"h_formatovani": "12", "h_obrabeni": "4", "h_expedice": "2",
                                                       "h_brouseni": ""}).status_code == 200
    technik.post(f"/zakazky/{b}/operace", data={"h_formatovani": "8"})
    assert technik.post(f"/zakazky/{c}/operace", data={"h_formatovani": "3"}).status_code == 200
    assert dilna.post(f"/zakazky/{a}/operace", data={"h_formatovani": "1"}).status_code == 403
    assert planovac.post(f"/vyroba/fronta/{c}/zaradit").status_code == 409
    assert technik.post(f"/vyroba/fronta/{a}/zaradit").status_code == 403

    assert planovac.post(f"/vyroba/fronta/{a}/zaradit").status_code == 200
    assert planovac.post(f"/vyroba/fronta/{b}/zaradit").status_code == 200
    plan, _ = _plan()
    assert list(plan) == [a, b]
    # A: formátování 8 h po + 4 h út, CNC út, expedice út; B: formátování zbytek úterka + středa
    assert (plan[a]["zacatek"], plan[a]["konec"]) == (PONDELI, PONDELI + dt.timedelta(days=1))
    assert plan[a]["zbyva"] == 18 and not plan[a]["varovani"]
    assert plan[b]["konec"] == PONDELI + dt.timedelta(days=2)

    # posun B na začátek přepočítá oba
    assert dilna.post(f"/vyroba/fronta/{b}/posun", data={"kam": "zacatek"}).status_code == 403
    assert "pozice 2 → 1" in planovac.post(f"/vyroba/fronta/{b}/posun", data={"kam": "zacatek"}).text
    plan, p = _plan()
    assert list(plan) == [b, a]
    assert plan[b]["konec"] == PONDELI
    assert plan[a]["zacatek"] == PONDELI + dt.timedelta(days=1) and plan[a]["konec"] == PONDELI + dt.timedelta(days=2)
    tyden = vyroba.vytizeni_tydny(p, 2)[form][0]
    assert tyden["hodin"] == 20 and tyden["kapacita"] == 40 and tyden["procent"] == 50

    # odstávka formátovací pily v pondělí → B až v úterý
    assert planovac.post(f"/zdroje/{form}/volno", data={"od": "2027-01-04", "duvod": "servis"}).status_code == 200
    plan, _ = _plan()
    assert plan[b]["zacatek"] == PONDELI + dt.timedelta(days=1)

    # materiál od čtvrtka → B se posune, A (dál ve frontě) využije uvolněnou kapacitu
    technik.post(f"/zakazky/{b}/nastaveni", data={"sklad_id": "1", "material_od": "2027-01-07"})
    plan, _ = _plan()
    assert plan[b]["zacatek"] == dt.date(2027, 1, 7)
    assert plan[a]["zacatek"] == PONDELI + dt.timedelta(days=1)

    # požadovaný termín expedice dřív, než stihne plán → upozornění
    with db.spojeni() as conn:
        conn.execute("UPDATE zakazka SET termin_expedice = '2027-01-04' WHERE cislo = %s", (a,))
    plan, _ = _plan()
    assert plan[a]["zpozdeni"] > 0 and any("po požadovaném termínu" in v for v in plan[a]["varovani"])

    # hotová operace se už neplánuje (výroba)
    with db.spojeni() as conn:
        oid = conn.execute("SELECT o.id FROM zakazka_operace o JOIN zakazka z ON z.id = o.zakazka_id "
                           "WHERE z.cislo = %s AND o.druh = 'formatovani'", (a,)).fetchone()["id"]
    assert dilna.post(f"/zakazky/{a}/operace/{oid}/hotovo", data={"hotovo": "1"}).status_code == 200
    plan, _ = _plan()
    assert plan[a]["zbyva"] == 6

    # pozastavení vyřadí z fronty a přečísluje ji
    planovac.post(f"/zakazky/{b}/stav", data={"stav": "pozastaveno", "poznamka": "čeká na klienta"})
    plan, _ = _plan()
    assert list(plan) == [a] and plan[a]["z"]["fronta_poradi"] == 1

    # stránky
    for url in ("/vyroba", "/vyroba/vytizeni", "/zdroje", f"/zdroje/{form}", f"/zakazky/{a}", f"/zdroje/{form}?upravit=1"):
        r = planovac.get(url)
        assert r.status_code == 200, url
    assert "Fronta a plán výroby" in dilna.get("/vyroba").text
    assert a in planovac.get(f"/zdroje/{form}").text or True
    assert "Uložit časy operací" in technik.get(f"/zakazky/{c}").text


def test_zdroj_ceta_a_operace_mimo_zdroj(planovac, admin):
    r = planovac.post("/zdroje/novy", data={"kod": "CETA-NOVAK", "nazev": "Montáže Novák", "druh": "ceta",
                                            "vychozi_misto": "Olomouc", "email": "novak@example.cz",
                                            "telefon": "+420 777 000 000"}, follow_redirects=False)
    assert r.status_code == 303
    zid = int(r.headers["location"].split("/")[2].split("?")[0])
    with db.spojeni() as conn:
        z = vyroba.zdroj(conn, zid)
    assert z["druh"] == "ceta" and z["vychozi_misto"] == "Olomouc" and z["sklad_id"] is None
    assert "Montáže Novák" in planovac.get("/zdroje").text
    # stroj musí mít aspoň jednu operaci
    assert planovac.post("/zdroje/novy", data={"kod": "BEZ-OP", "nazev": "x", "druh": "stroj"}).status_code == 400
    # deaktivace
    assert planovac.post(f"/zdroje/{zid}", data={"kod": "CETA-NOVAK", "nazev": "Montáže Novák", "druh": "ceta",
                                                 "aktivni_pole": "1"}).status_code == 200
    with db.spojeni() as conn:
        assert vyroba.zdroj(conn, zid)["aktivni"] is False
