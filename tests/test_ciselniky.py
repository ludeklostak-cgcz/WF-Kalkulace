import datetime as dt
import io
import re
from decimal import Decimal

import openpyxl
import psycopg
import pytest

from app import cenik, db
from app.formaty import cislo
from conftest import URL, prihlas

HLAVICKA_CENIKU = ["ID", "Kategorie", "Klíč volby (výběr z formuláře)", "Název materiálu", "Nákupní jednotka",
                   "Cena za nákupní jednotku (Kč bez DPH)", "Množství v nákupní jednotce", "Měrná jednotka (MJ)",
                   "Cena za MJ (Kč bez DPH)", "Dodavatel", "URL dodavatele / produktu", "Aktualizováno", "Stav ceny",
                   "Použití (produkty)", "Kontrola ceny", "Poslední kontrola", "Cena z webu", "Pozn. ke kontrole",
                   "B2B nákupní cena za MJ (Kč bez DPH) – NEPOUŽÍVÁ SE V MATICÍCH",
                   "B2B dodavatel / platnost nabídky", "Marže nákupu (veřejná ÷ B2B − 1)"]


def sesit_db(kvh=12500, kr005_mj=450):
    wb = openpyxl.Workbook()
    wb.active.title = "Návod"
    c = wb.create_sheet("Ceník")
    c.append(["CENÍK MATERIÁLU – WOOD FORTE (ceny bez DPH)"])
    c.append(["Měňte žluté buňky."])
    c.append([])
    c.append(HLAVICKA_CENIKU)
    c.append(["DR-001", "Dřevo", "Řezivo|KVH smrk", "KVH hranoly smrk C24", "m³", kvh, 1, "m³", kvh,
              "JAF HOLZ", "https://www.jafholz.cz/x", dt.datetime(2026, 12, 8), "web", "pergola, carport, krov",
              "automatická", dt.datetime(2026, 12, 8), 18396, "pozn", 12141.38, "JAF −34 %", 0.03])
    c.append(["KR-005", "Krytina", "Krytina|Plech falcovaný", "Falcovaný plech lakovaný 0,6 mm", "m²", 690, 1,
              "m²", kr005_mj, "doplnit", None, "2026-11-30", "Orientační", "pergola, carport", "ruční"])
    c.append(["SP-001", "Spojovací", None, "Vruty 8×200 (bal. 50 ks)", "bal", 1000, 50, "ks", 20, "Hornbach",
              None, 46356.0, "", "všechny", "ruční"])
    p = wb.create_sheet("Pracnost")
    p.append(["PRACNOST A SAZBY – WOOD FORTE"])
    p.append(["Měňte jen sloupec Hodnota."])
    p.append([])
    p.append(["ID", "Klíč", "Činnost / sazba", "Hodnota", "Jednotka", "Použití (produkty)", "Poznámka", "Aktualizováno"])
    p.append(["SAZBY"])
    p.append(["PR-001", "sazba_vyroba", "Hodinová sazba – dílna", 350, "Kč/h", "všechny", "vč. odvodů", "2026-11-30"])
    p.append(["PR-002", "sazba_montaz", "Hodinová sazba – montáž", 650, "Kč/h", "všechny", None, "2026-11-30"])
    p.append(["KROV"])
    p.append(["PR-064", "h_prostup", "Prostup střechou", 1.5, "h/ks", "krov"])
    p.append(["AKUSTICKÉ STĚNY"])
    p.append(["PR-161", "h_prostup", "Prostup v obkladu", 0.75, "h/ks", "akustické stěny"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def sesit_parametry(k_a=1.5):
    wb = openpyxl.Workbook()
    p = wb.active
    p.title = "Parametry"
    p.append(["PARAMETRY KALKULACE – Krov"])
    p.append(["Modré hodnoty…"])
    p.append(["Klíč", "Parametr", "Hodnota", "Jednotka", "Poznámka"])
    p.append(["GEOMETRIE STŘECHY"])
    p.append(["presah_okap", "Výchozí přesah u okapu", 0.5, "m", "Vodorovně"])
    p.append(["material_default", "Materiál, když klient nezvolí", "KVH smrk", None, "Klíč ceníku"])
    p.append(["KOEFICIENTY ZISKU (pořizovací cena × koeficient = cena pro klienta)"])
    p.append(["k_A", "A  Dřevěná konstrukce krovu", k_a, "×", None])
    p.append(["TABULKA – TVAR STŘECHY"])
    p.append(["Tvar (text z formuláře)", "Koef. plochy", "Má štít (1/0)", None, "Poznámka"])
    p.append(["Sedlová", 1, 1, None, None])
    p.append(["Mansardová", 1.12, 1, None, None])
    p.append(["TABULKA – MATERIÁL (volba ve formuláři → klíč Ceníku Řezivo|…)"])
    p.append(["Volba ve formuláři", "Klíč v Ceníku"])
    p.append(["KVH hranoly", "KVH smrk"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def nahraj(k, obsah, druh="db", produkt="krov"):
    r = k.post("/cenik/import", data={"druh": druh, "produkt": produkt},
               files={"soubor": ("WF_Cenik_a_pracnost.xlsx", obsah, XLSX)}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def importuj(k, obsah, druh="db", produkt="krov", poznamka="test"):
    nahled = nahraj(k, obsah, druh, produkt)
    r = k.post(nahled + "/potvrdit", data={"poznamka": poznamka}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def s_roli(admin, novy_klient, email, role):
    admin.post("/uzivatele/pozvat", data={"email": email, "role": role})
    k = novy_klient()
    prihlas(k, email)
    return k


def test_cesky_format_cisel():
    assert cislo(Decimal("12500")) == "12 500"
    assert cislo(Decimal("12141.3800"), 2) == "12 141,38"
    assert cislo(0.15) == "0,15"
    assert cenik.precti_cislo("12 500,5") == Decimal("12500.5")


def test_import_db_nahled_a_ulozeni(admin):
    nahled = nahraj(admin, sesit_db())
    r = admin.get(nahled)
    assert r.status_code == 200
    assert "nových 3" in r.text and "nových 4" in r.text           # materiál 3, práce 4
    assert "KR-005" in r.text and "neodpovídá" in r.text           # ručně přepsaná cena za MJ
    assert "h_prostup" in r.text                                   # stejný klíč u dvou položek
    r = admin.post(nahled + "/potvrdit", data={"poznamka": "úvodní import"}, follow_redirects=False)
    assert r.headers["location"] == "/cenik/verze/1"
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM material WHERE do_verze IS NULL").fetchone()[0] == 3
        assert c.execute("SELECT count(*) FROM prace WHERE do_verze IS NULL").fetchone()[0] == 4
        kr005 = c.execute("SELECT cena_mj FROM material WHERE id = 'KR-005'").fetchone()[0]
        vrut = c.execute("SELECT cena_mj, aktualizovano FROM material WHERE id = 'SP-001'").fetchone()
        skupina = c.execute("SELECT skupina FROM prace WHERE id = 'PR-064'").fetchone()[0]
    assert kr005 == Decimal("690")                  # cena ÷ množství, ne ručně přepsaná hodnota
    assert vrut == (Decimal("20"), dt.date(2026, 11, 30))   # sériové datum z tabulky
    assert skupina == "KROV"
    assert "Verze ceníku 1" in admin.get("/cenik/verze/1").text
    # znovu potvrdit stejný import nejde
    assert admin.post(nahled + "/potvrdit", data={}).status_code == 409


def test_opakovany_import_bez_zmen_nevytvori_verzi(admin):
    importuj(admin, sesit_db())
    r = admin.get(nahraj(admin, sesit_db()))
    assert "beze změny 3" in r.text and "neobsahuje žádné změny" in r.text


def test_zmena_ceny_je_nova_verze_a_historie(admin):
    importuj(admin, sesit_db(kvh=12500))
    importuj(admin, sesit_db(kvh=13000), poznamka="JAF HOLZ 12/2026")
    with db.spojeni() as conn:
        assert cenik.aktualni_verze(conn) == 2
        v1 = {r["id"]: r["cena_mj"] for r in cenik.seznam(conn, cenik.MATERIAL, verze=1)}
        v2 = {r["id"]: r["cena_mj"] for r in cenik.seznam(conn, cenik.MATERIAL)}
    assert v1["DR-001"] == Decimal("12500") and v2["DR-001"] == Decimal("13000")
    r = admin.get("/cenik/material/polozka?k=DR-001")
    assert "verze 2" in r.text and "JAF HOLZ 12/2026" in r.text
    assert re.search(r"<del>12\xa0500</del> → <ins>13\xa0000</ins>", r.text)
    v = admin.get("/cenik/verze/2").text
    assert "DR-001" in v and "KR-005" not in v      # verze obsahuje jen změněnou položku


def test_rucni_uprava_spravcem_cen(admin, novy_klient):
    importuj(admin, sesit_db())
    sc = s_roli(admin, novy_klient, "nakup@comfort-group.cz", ["spravce_cen"])
    stranka = sc.get("/cenik/material/polozka?k=KR-005")
    assert stranka.status_code == 200 and "Uložit jako novou verzi" in stranka.text
    data = {"k": "KR-005", "kategorie": "Krytina", "klic_volby": "Krytina|Plech falcovaný",
            "nazev": "Falcovaný plech lakovaný 0,6 mm", "nakupni_jednotka": "m²", "cena_nj": "450,50",
            "mnozstvi_nj": "1", "mj": "m²", "dodavatel": "Lindab", "kontrola_ceny": "ruční",
            "produkty": "pergola, carport", "aktualizovano": "2026-11-30", "duvod": "cena dle Lindab"}
    r = sc.post("/cenik/material/polozka", data=data, follow_redirects=False)
    assert r.status_code == 303 and "verze+2" in r.headers["location"]
    with psycopg.connect(URL) as c:
        cena, aktual, dod = c.execute("SELECT cena_mj, aktualizovano, dodavatel FROM material "
                                      "WHERE id = 'KR-005' AND do_verze IS NULL").fetchone()
        assert cena == Decimal("450.5") and dod == "Lindab"
        assert aktual == dt.date.today()             # změna ceny posune datum aktualizace
        audit = c.execute("SELECT kdo, stare, nove FROM audit WHERE objekt = 'material' "
                          "AND akce = 'zmena'").fetchone()
    assert audit[0] == "nakup@comfort-group.cz" and audit[1]["cena_nj"] == 690 and audit[2]["cena_nj"] == 450.5
    # ID se úpravou nezmění, i kdyby ho někdo poslal
    sc.post("/cenik/material/polozka", data={**data, "id": "XX-999", "cena_nj": "451"})
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM material WHERE id = 'XX-999'").fetchone()[0] == 0
    # nečíselná cena
    r = sc.post("/cenik/material/polozka", data={**data, "cena_nj": "hodně"})
    assert r.status_code == 400 and "není číslo" in r.text


def test_technik_cte_ale_neupravuje_a_nevidi_b2b(admin, novy_klient):
    importuj(admin, sesit_db())
    t = s_roli(admin, novy_klient, "technik@comfort-group.cz", ["technik"])
    seznam = t.get("/cenik/material")
    assert seznam.status_code == 200 and "KVH hranoly smrk C24" in seznam.text
    assert "B2B" not in seznam.text and "12\xa0141,38" not in seznam.text
    detail = t.get("/cenik/material/polozka?k=DR-001")
    assert "Uložit jako novou verzi" not in detail.text and "12\xa0141,38" not in detail.text
    assert t.post("/cenik/material/polozka", data={"k": "DR-001"}).status_code == 403
    assert t.get("/cenik/import").status_code == 403
    # admin B2B vidí
    assert "12\xa0141,38" in admin.get("/cenik/material").text


def test_vyroba_ciselniky_nevidi(admin, novy_klient):
    v = s_roli(admin, novy_klient, "mistr@comfort-group.cz", ["vyroba"])
    assert v.get("/cenik").status_code == 403


def test_nova_polozka_a_vyrazeni(admin):
    importuj(admin, sesit_db())
    r = admin.post("/cenik/prace/novy", data={"id": "PR-200", "klic": "h_test", "skupina": "KROV",
                                              "nazev": "Testovací činnost", "hodnota": "2,5", "jednotka": "h"},
                   follow_redirects=False)
    assert r.status_code == 303
    assert admin.post("/cenik/prace/novy", data={"id": "PR-200", "klic": "x", "nazev": "x",
                                                 "hodnota": "1"}).status_code == 409
    r = admin.post("/cenik/prace/vyradit", data={"k": "PR-200", "duvod": "omyl"}, follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        assert cenik.polozka(conn, cenik.PRACE, ("PR-200",)) is None
        assert len(cenik.historie(conn, cenik.PRACE, ("PR-200",))) == 1
        v_zalozeni = cenik.aktualni_verze(conn) - 1
        assert any(r["id"] == "PR-200" for r in cenik.seznam(conn, cenik.PRACE, verze=v_zalozeni))
    assert "vyřazeno" in admin.get("/cenik/prace/polozka?k=PR-200").text


def test_import_parametru_krovu(admin):
    importuj(admin, sesit_parametry(), druh="parametry", produkt="krov")
    with db.spojeni() as conn:
        p = {r["klic"]: r for r in cenik.seznam(conn, cenik.PARAMETR, filtr={"produkt": "krov"})}
    assert p["k_A"]["hodnota"] == Decimal("1.5") and p["k_A"]["skupina"].startswith("KOEFICIENTY ZISKU")
    assert p["material_default"]["hodnota_text"] == "KVH smrk"
    assert p["tvar_strechy.koef_plochy|Mansardová"]["hodnota"] == Decimal("1.12")
    assert p["tvar_strechy.ma_stit|Sedlová"]["hodnota"] == 1
    assert p["material.klic_v_ceniku|KVH hranoly"]["hodnota_text"] == "KVH smrk"
    # detail parametru s klíčem obsahujícím | a diakritiku
    r = admin.get("/cenik/parametr/polozka", params={"k": ["krov", "tvar_strechy.koef_plochy|Mansardová"]})
    assert r.status_code == 200 and "1,12" in r.text
    importuj(admin, sesit_parametry(k_a=1.45), druh="parametry", produkt="krov")
    with db.spojeni() as conn:
        assert cenik.polozka(conn, cenik.PARAMETR, ("krov", "k_A"))["hodnota"] == Decimal("1.45")


def test_parametry_upravuje_jen_admin(admin, novy_klient):
    importuj(admin, sesit_parametry(), druh="parametry")
    sc = s_roli(admin, novy_klient, "nakup@comfort-group.cz", ["spravce_cen"])
    assert sc.get("/cenik/parametr").status_code == 200
    assert sc.post("/cenik/parametr/polozka", data={"k": ["krov", "k_A"], "hodnota": "9"}).status_code == 403
    r = sc.post("/cenik/import", data={"druh": "parametry", "produkt": "krov"},
                files={"soubor": ("p.xlsx", sesit_parametry(), XLSX)})
    assert r.status_code == 403
    r = admin.post("/cenik/parametr/polozka", data={"k": ["krov", "k_A"], "produkt": "krov", "klic": "k_A",
                                                   "hodnota": "", "hodnota_text": ""})
    assert r.status_code == 400 and "číselnou, nebo textovou" in r.text


def test_spatny_soubor(admin):
    r = admin.post("/cenik/import", data={"druh": "db"}, files={"soubor": ("x.xlsx", b"nesmysl", XLSX)})
    assert r.status_code == 400 and "Stáhnout" in r.text
    r = admin.post("/cenik/import", data={"druh": "db"}, files={"soubor": ("p.xlsx", sesit_parametry(), XLSX)})
    assert r.status_code == 400 and "list „Ceník“" in r.text


def test_hledani_a_filtr(admin):
    importuj(admin, sesit_db())
    r = admin.get("/cenik/material", params={"q": "falcovaný"})
    assert "KR-005" in r.text and "DR-001" not in r.text
    r = admin.get("/cenik/material", params={"f": "Dřevo"})
    assert "DR-001" in r.text and "KR-005" not in r.text
    assert admin.get("/cenik/neexistuje").status_code == 404


def test_prehled_a_odkazy(admin):
    importuj(admin, sesit_db())
    r = admin.get("/cenik")
    assert r.status_code == 200 and "Číselníky" in r.text and "úvodní" not in r.text
    assert 'href="/cenik/verze/1"' in r.text
    assert 'href="/cenik/material"' in admin.get("/").text


@pytest.mark.parametrize("radek", [0])
def test_verze_se_neprekryvaji(admin, radek):
    importuj(admin, sesit_db(kvh=1))
    importuj(admin, sesit_db(kvh=2))
    importuj(admin, sesit_db(kvh=3))
    with psycopg.connect(URL) as c:
        radky = c.execute("SELECT od_verze, do_verze FROM material WHERE id = 'DR-001' ORDER BY od_verze").fetchall()
    assert radky == [(1, 2), (2, 3), (3, None)]


def test_b2b_export_a_import(admin, novy_klient):
    import io

    import openpyxl
    import psycopg

    from conftest import URL
    from app import cenik as c, db
    zmeny = [c.Zmena(c.MATERIAL, (cid,), c.normalizuj(c.MATERIAL, {"id": cid, "nazev": n, "kategorie": k, "mj": mj,
                                                                    "cena_nj": cena, "mnozstvi_nj": 1}))
             for cid, n, k, mj, cena in (("DR-001", "KVH smrk", "Řezivo", "m³", 18396),
                                         ("DR-002", "BSH smrk", "Řezivo", "m³", 31673),
                                         ("IZ-004", "OSB 22 mm", "Desky", "m²", 360))]
    with db.spojeni() as conn:
        c.uloz(conn, "test", zmeny, zdroj="test")
    admin.post("/uzivatele/pozvat", data={"email": "nakup@comfort-group.cz", "role": ["spravce_cen"]})
    nakup = novy_klient()
    prihlas(nakup, "nakup@comfort-group.cz")
    assert "Nabídky dodavatelů (B2B)" in nakup.get("/cenik").text
    t = nakup.get("/cenik/b2b").text
    assert "Řezivo" in t and "Desky" in t
    # export podle kategorie + ID
    r = nakup.post("/cenik/b2b/export", data={"kategorie": "Řezivo", "ids": "iz-004", "dodavatel": "JAF HOLZ"})
    assert r.status_code == 200 and "JAF" in r.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb.active
    assert [ws.cell(rr, 1).value for rr in range(6, 9)] == ["DR-001", "DR-002", "IZ-004"]
    # dodavatel vyplní ceny (jedna chybí, jedna s jinou MJ, jedno neznámé ID, jedna nečíselná)
    ws.cell(6, 5, 12141)
    ws.cell(8, 5, "201,60 Kč")
    ws.cell(8, 4, "ks")
    ws.cell(9, 1, "XX-999"); ws.cell(9, 5, 10)
    ws.cell(10, 1, "DR-002"); ws.cell(10, 5, "dohodou")
    buf = io.BytesIO(); wb.save(buf)
    assert nakup.post("/cenik/b2b/import", data={"dodavatel": " "},
                      files={"soubor": ("n.xlsx", buf.getvalue(), "application/octet-stream")}).status_code == 400
    r = nakup.post("/cenik/b2b/import", data={"dodavatel": "JAF HOLZ", "platnost": "31. 3. 2027"},
                   files={"soubor": ("nabidka.xlsx", buf.getvalue(), "application/octet-stream")}, follow_redirects=False)
    nahled = nakup.get(r.headers["location"]).text
    assert "12\u00a0141" in nahled and "34" in nahled                         # marže (18396 − 12141) / 18396
    assert "v ceníku není" in nahled and "jiná MJ" in nahled and "dohodou" in nahled and "nevyplnil" in nahled
    assert 'name="id" value="DR-001" checked' in nahled and 'name="id" value="IZ-004" checked' not in nahled
    adresa = r.headers["location"]
    r = nakup.post(adresa + "/potvrdit", data={"id": ["DR-001", "IZ-004", "XX-999"]}, follow_redirects=False)
    assert r.headers["location"].startswith("/cenik/verze/")
    with psycopg.connect(URL) as conn:
        b2b = dict(conn.execute("SELECT id, b2b_cena_mj FROM material WHERE do_verze IS NULL").fetchall())
        dod = conn.execute("SELECT b2b_dodavatel FROM material WHERE id = 'DR-001' AND do_verze IS NULL").fetchone()[0]
        verejna = conn.execute("SELECT cena_mj FROM material WHERE id = 'DR-001' AND do_verze IS NULL").fetchone()[0]
        zdroj = conn.execute("SELECT zdroj FROM cenik_verze ORDER BY cislo DESC LIMIT 1").fetchone()[0]
    assert float(b2b["DR-001"]) == 12141 and float(b2b["IZ-004"]) == 201.6 and b2b["DR-002"] is None
    assert dod.startswith("JAF HOLZ · platí do 31. 3. 2027") and float(verejna) == 18396
    assert zdroj == "B2B nabídka JAF HOLZ"
    # znovu uložit nejde, technik k B2B nesmí
    assert nakup.post(adresa + "/potvrdit", data={"id": "DR-001"}).status_code == 409
    assert nakup.get("/cenik/b2b/2").status_code == 404
    admin.post("/uzivatele/pozvat", data={"email": "tech@comfort-group.cz", "role": ["technik"]})
    tech = novy_klient()
    prihlas(tech, "tech@comfort-group.cz")
    assert tech.get("/cenik/b2b").status_code == 403


def test_hromadne_vyrazeni_polozek(admin):
    importuj(admin, sesit_db())
    for i in ("PR-301", "PR-302"):
        admin.post("/cenik/prace/novy", data={"id": i, "klic": "h_" + i, "skupina": "KROV", "nazev": "Test " + i,
                                              "hodnota": "1", "jednotka": "h"})
    s = admin.get("/cenik/prace").text
    assert 'data-hromadne="cenik"' in s and 'data-id="prace|[&#34;PR-301&#34;]"' in s and "<th>Skupina</th>" in s
    v = None
    with db.spojeni() as conn:
        v = cenik.aktualni_verze(conn)
    admin.post("/hromadne/cenik/vyradit", data={"ids": ['prace|["PR-301"]', 'prace|["PR-302"]', "spatne"]})
    with db.spojeni() as conn:
        assert cenik.polozka(conn, cenik.PRACE, ("PR-301",)) is None and cenik.polozka(conn, cenik.PRACE, ("PR-302",)) is None
        assert cenik.aktualni_verze(conn) == v + 1                     # jedna nová verze pro obě položky
