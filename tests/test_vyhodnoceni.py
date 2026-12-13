"""Vyhodnocení zakázky: plán z kalkulace po skupinách, skutečnost z výdejů, montáží a přeprav (EUR kurzem ČNB),
přehled /vyhodnoceni, sekce u zakázky, práva (Nákupní ceny a marže)."""
import datetime as dt
from decimal import Decimal

from app import db, vyhodnoceni
from conftest import prihlas
from test_faktury import _zakazka
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def test_vyhodnoceni_planu_a_skutecnosti(klient, admin, technik, prijem_zapnuty, novy_klient):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:
        z = conn.execute("SELECT z.*, k.naklady, k.cena FROM zakazka z JOIN kalkulace k ON k.id = z.kalkulace_id "
                         "WHERE z.cislo = %s", (cislo_z,)).fetchone()
        v = vyhodnoceni.zakazka(conn, cislo_z)
    # plán = náklady kalkulace rozdělené do skupin; bez evidence je skutečnost = plán
    assert abs(v["naklady_plan"] - z["naklady"]) < 1 and v["naklady_skut"] == v["naklady_plan"]
    assert v["evidovano"] == 0 and v["vynos"] is None and v["vynos_skut"] == z["cena"]
    assert any("nevyfakturováno" in p for p in v["poznamky"])

    plan = {r["klic"]: r["plan"] for r in v["radky"]}
    with db.spojeni() as conn:
        sklad = conn.execute("SELECT id FROM sklad ORDER BY id LIMIT 1").fetchone()["id"]
        karta = conn.execute("INSERT INTO skladova_karta (kod, nazev, druh) VALUES ('T-1', 'Hranol', 'material') "
                             "RETURNING id").fetchone()["id"]
        conn.execute("INSERT INTO pohyb (karta_id, sklad_id, druh, kusy, cena_ks, mena, cena_ks_czk, zakazka_id, kdo) "
                     "VALUES (%s, %s, 'vydej', -10, 100, 'CZK', 100, %s, 'test')", (karta, sklad, z["id"]))
        conn.execute("INSERT INTO kurz (datum, mena, kurz) VALUES (%s, 'EUR', 25)", (dt.date.today(),))
        conn.execute("INSERT INTO montaz_rada (rok, posledni) VALUES (2026, 0) ON CONFLICT DO NOTHING")
        conn.execute("INSERT INTO montaz (cislo, zakazka_id, stav, misto, mena, cena_sjednana, cena_skutecna, dokonceno, vytvoril) "
                     "VALUES ('MO-26-0099', %s, 'dokonceno', 'Brno', 'EUR', 1000, 1200, now(), 'test')", (z["id"],))
        conn.execute("INSERT INTO preprava (cislo, typ, stav, zakazka_id, mena, cena_sjednana, vytvoril) "
                     "VALUES ('PR-26-0099', 'expedice', 'objednano', %s, 'CZK', 5000, 'test')", (z["id"],))
        conn.execute("UPDATE zakazka SET stav = 'dokonceno' WHERE id = %s", (z["id"],))
        v = vyhodnoceni.zakazka(conn, cislo_z)
    r = {x["klic"]: x for x in v["radky"]}
    assert r["material"]["skutecnost"] == Decimal("1000") and r["material"]["evidovano"]
    assert r["montaz"]["skutecnost"] == Decimal("30000.00")                  # 1 200 EUR × 25 Kč
    assert r["doprava"]["skutecnost"] == Decimal("5000") and any("sjednané ceny" in p for p in v["poznamky"])
    assert v["evidovano"] == 3 and v["hotova"]
    ostatni = sum(x["plan"] for k, x in r.items() if k not in ("material", "montaz", "doprava"))
    assert abs(v["naklady_skut"] - (Decimal("36000") + ostatni)) < 1
    assert v["zisk_skut"] == v["vynos_skut"] - v["naklady_skut"]
    assert plan["material"] == r["material"]["plan"]

    # přehled a karta zakázky
    t = admin.get("/vyhodnoceni").text
    assert cislo_z in t and "3/3" in t
    t = admin.get(f"/zakazky/{cislo_z}").text
    assert "Vyhodnocení – kalkulace a skutečnost" in t and "výdeje ze skladu" in t
    # bez práva na nákupní ceny ani přehled, ani sekce
    admin.post("/uzivatele/pozvat", data={"email": "dilna@comfort-group.cz", "jmeno": "Dílna", "role": ["vyroba"]})
    k = novy_klient()
    prihlas(k, "dilna@comfort-group.cz")
    assert k.get("/vyhodnoceni").status_code == 403
    assert "Vyhodnocení – kalkulace" not in k.get(f"/zakazky/{cislo_z}").text
