"""Etapa 3d: dodavatelé, potřeba materiálu v čase, objednávky z návrhu, příjem proti objednávce."""
import datetime as dt

from app import db, nakup, sklad
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_sklad import _karta, kurz_cnb, skladnik, vyroba  # noqa: F401  (fixtures)
from test_vyroba import _zakazka

DNES = dt.date.today()


def _potreba():
    with db.spojeni() as conn:
        return {(r["karta"]["kod"], r["sklad"]["kod"]): r for r in nakup.potreba(conn, DNES)}


def test_potreba_objednavky_a_prijem(klient, admin, technik, skladnik, vyroba, prijem_zapnuty):  # noqa: F811
    # karty: dodavatel z textu se založí sám; lhůta karty 4 týdny, druhá karta bere lhůtu dodavatele
    a = _karta(skladnik)                                                       # BSH, 24 ks/paleta, Jafholz, min 10 v RYM
    b = _karta(skladnik, kod="DESKA-40", ks_na_mj="10", nazev="Lamelová deska 40 mm", dodavatel="Dřevo Snina s.r.o.",
               dodaci_lhuta_tydny="", min_1="", min_2="10")
    with db.spojeni() as conn:
        dods = {d["nazev"]: d for d in nakup.dodavatele(conn)}
        assert set(dods) == {"Jafholz", "Dřevo Snina s.r.o."}
        assert sklad.karta(conn, a)["dodavatel_id"] == dods["Jafholz"]["id"]
    snina = dods["Dřevo Snina s.r.o."]["id"]
    r = skladnik.post(f"/nakup/dodavatele/{snina}", data={"nazev": "Dřevo Snina s.r.o.", "email": "obj@drevo.sk",
                                                         "dodaci_lhuta_tydny": "2", "aktivni_pole": "1", "aktivni": "1"})
    assert r.status_code == 200
    skladnik.post(f"/sklad/karta/{a}/prijem", data={"druh": "pocatek", "sklad_id": 1, "mnozstvi": "1", "cena": "24000"})

    # zakázka potřebuje 60 ks BSH za 40 dní
    z = _zakazka(klient, technik, "schodiste", "OWF-26-0910")
    potreba_do = DNES + dt.timedelta(days=40)
    assert technik.post(f"/zakazky/{z}/rezervace", data={"karta_id": a, "sklad_id": 1, "kusy": "60",
                                                         "potreba_do": potreba_do.isoformat()}).status_code == 200
    p = _potreba()
    bsh = p[("BSH-140x200", "RYM")]
    # stav 24, rezervace 60 → −36; minimum 10 → chybí 46 → 2 palety po 24
    assert bsh["chybi"] == 46 and bsh["navrh_mj"] == 2 and bsh["navrh_kusy"] == 48
    assert bsh["potreba_od"] == potreba_do and bsh["objednat_do"] == potreba_do - dt.timedelta(days=28)
    assert bsh["zakazky"] == [z] and not bsh["pozde"]
    deska = p[("DESKA-40", "SNI")]
    assert deska["chybi"] == 10 and deska["jen_minimum"] and deska["navrh_mj"] == 1
    assert deska["objednat_do"] == DNES - dt.timedelta(days=14) and deska["pozde"]
    assert "Co objednat" in skladnik.get("/nakup").text and "pozdě" in skladnik.get("/nakup").text

    # práva: výroba nákup nevidí, technik neobjednává
    assert vyroba.get("/nakup").status_code == 403
    assert technik.post("/nakup/objednavky/z-navrhu", data={"vyber": f"{a}_1"}).status_code == 403

    # návrhy objednávek: jedna na dodavatele a sklad
    r = skladnik.post("/nakup/objednavky/z-navrhu", data={"vyber": [f"{a}_1", f"{b}_2"], f"mj_{a}_1": "2",
                                                          f"mj_{b}_2": "1"})
    assert r.status_code == 200 and "2 návrhů" in r.text
    with db.spojeni() as conn:
        obj = {o["dodavatel_nazev"]: o for o in nakup.seznam(conn, "navrh")}
    oa, ob = obj["Jafholz"]["cislo"], obj["Dřevo Snina s.r.o."]["cislo"]
    assert oa.startswith("OBJ-") and obj["Jafholz"]["pozadovany_termin"] == potreba_do
    assert _potreba() == {}                                     # návrh už kryje potřebu

    # úprava ceny, odeslání, potvrzený termín
    with db.spojeni() as conn:
        pa = nakup.polozky(conn, obj["Jafholz"]["id"])[0]
    skladnik.post(f"/nakup/objednavky/{oa}/polozky", data={f"mj_{pa['id']}": "2", f"cena_{pa['id']}": "26400"})
    assert skladnik.post(f"/nakup/objednavky/{oa}/prijem/{pa['id']}", data={"mnozstvi": "1"}).status_code == 409
    skladnik.post(f"/nakup/objednavky/{oa}/stav", data={"akce": "odeslat"})
    assert skladnik.post(f"/nakup/objednavky/{oa}/polozka", data={"karta_id": b, "mnozstvi_mj": "1"}).status_code == 409
    skladnik.post(f"/nakup/objednavky/{oa}/nastaveni", data={"pozadovany_termin": potreba_do.isoformat(),
                                                            "potvrzeny_termin": (potreba_do - dt.timedelta(days=3)).isoformat()})
    with db.spojeni() as conn:
        assert nakup.objednavka(conn, oa)["stav"] == "potvrzena"

    # částečný příjem: 1 paleta, na které je jen 20 ks → zbývá 28 ks
    r = skladnik.post(f"/nakup/objednavky/{oa}/prijem/{pa['id']}", data={"mnozstvi": "1", "ks_na_mj": "20",
                                                                          "doklad": "DL-77"})
    assert r.status_code == 200 and "Přijato 20 ks" in r.text
    with db.spojeni() as conn:
        assert nakup.objednavka(conn, oa)["stav"] == "castecne"
        st = sklad.stav(conn, a, 1)
        assert st["fyzicky"] == 44 and st["objednano"] == 28
        pohyb = conn.execute("SELECT * FROM pohyb WHERE objednavka_polozka_id = %s", (pa["id"],)).fetchone()
        assert pohyb["doklad"] == f"{oa} / DL-77" and pohyb["cena_ks"] == 1320 and pohyb["dodavatel"] == "Jafholz"
    # zbytek v kusech → přijatá celá
    skladnik.post(f"/nakup/objednavky/{oa}/prijem/{pa['id']}", data={"mnozstvi": "28", "jednotka": "ks"})
    with db.spojeni() as conn:
        assert nakup.objednavka(conn, oa)["stav"] == "prijata"
        assert sklad.stav(conn, a, 1)["objednano"] == 0

    # zrušení návrhu vrátí potřebu
    skladnik.post(f"/nakup/objednavky/{ob}/stav", data={"akce": "zrusit"})
    assert ("DESKA-40", "SNI") in _potreba()

    for url in ("/nakup", "/nakup?tyden=1", "/nakup/objednavky", "/nakup/objednavky?stav=vse", f"/nakup/objednavky/{oa}",
                f"/nakup/objednavky/{oa}/tisk", "/nakup/dodavatele", f"/nakup/dodavatele/{snina}",
                f"/nakup/dodavatele/{snina}?upravit=1", "/nakup/objednavky/nova", f"/sklad/karta/{a}",
                f"/sklad/karta/{a}?upravit=1"):
        assert skladnik.get(url).status_code == 200, url
    assert "Objednávka " + oa in skladnik.get(f"/nakup/objednavky/{oa}/tisk").text
    assert technik.get("/nakup").status_code == 200


def test_rucni_objednavka_a_uzavreni_zbytku(skladnik):  # noqa: F811
    a = _karta(skladnik, min_1="")
    with db.spojeni() as conn:
        did = sklad.karta(conn, a)["dodavatel_id"]
    r = skladnik.post("/nakup/objednavky/nova", data={"dodavatel_id": did, "sklad_id": 2}, follow_redirects=False)
    cislo = r.headers["location"].split("/")[3].split("?")[0]
    assert skladnik.post(f"/nakup/objednavky/{cislo}/stav", data={"akce": "odeslat"}).status_code == 400   # prázdná
    skladnik.post(f"/nakup/objednavky/{cislo}/polozka", data={"karta_id": a, "mnozstvi_mj": "3", "cena_mj": "1000"})
    assert skladnik.post(f"/nakup/objednavky/{cislo}/polozka", data={"karta_id": a, "mnozstvi_mj": "1"}).status_code == 409
    skladnik.post(f"/nakup/objednavky/{cislo}/stav", data={"akce": "odeslat"})
    with db.spojeni() as conn:
        pid = nakup.polozky(conn, nakup.objednavka(conn, cislo)["id"])[0]["id"]
    # Snina = EUR, kurz ČNB (v testu 25,125)
    skladnik.post(f"/nakup/objednavky/{cislo}/prijem/{pid}", data={"mnozstvi": "1"})
    assert skladnik.post(f"/nakup/objednavky/{cislo}/stav", data={"akce": "zrusit"}).status_code == 409
    skladnik.post(f"/nakup/objednavky/{cislo}/stav", data={"akce": "uzavrit"})
    with db.spojeni() as conn:
        assert nakup.objednavka(conn, cislo)["stav"] == "prijata"
        st = sklad.stav(conn, a, 2)
        assert st["fyzicky"] == 24 and st["objednano"] == 0 and st["mena"] == "EUR"
        p = conn.execute("SELECT * FROM pohyb WHERE objednavka_polozka_id = %s", (pid,)).fetchone()
        assert p["kurz"] == sklad.Decimal("25.125") and round(p["cena_ks_czk"], 2) == round(sklad.Decimal(1000) / 24 * sklad.Decimal("25.125"), 2)
