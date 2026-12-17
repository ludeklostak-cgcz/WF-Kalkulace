"""Nabídky ze šablon výrobků: texty podle výrobku (jako Make), číslo NWF, úprava, Word a PDF, odeslání."""
import io
import shutil
import zipfile

import pytest

from app import db, nabidka_texty as nt
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare
from test_sklad import kurz_cnb  # noqa: F401  (fixture)

POLOZKY = [{"name": "Krov", "description": "Dodávka krovu", "count": 1, "unit": "kpl", "price": 100000, "taxRate": 12},
           {"name": "Montáž krovu", "description": "", "count": 1, "unit": "kpl", "price": 50000, "taxRate": 12}]


@pytest.mark.parametrize("produkt", sorted(nt.GENERATORY))
def test_texty_kazdeho_vyrobku(produkt):
    t = nt.GENERATORY[produkt]({}, POLOZKY, {"s_montazi": 1, "montaz_dny": 3, "montaznici": 2})
    assert t["v_cene"] == "- Krov.\n- Montáž krovu."
    assert t["neni_v_cene"].startswith("- ") and "3 pracovní dny" in t["termin"]
    assert t["platby"] == nt.PLATBY_MONTAZ and "12 %" in t["dph"]
    p = nt.zadani_claude(produkt, nt.PRAVIDLA_VYCHOZI[produkt], {}, t, "Jan Novák", None, "25. 12. 2026")
    assert "ÚDAJE ZAKÁZKY" in p and "Kontaktní osoba: neuvedena" in p and "=====" in p


def test_krov_jako_make():
    cf = {"KRO_TYP_ST_3a9a2": "Rekonstrukce", "KRO_TVAR_S_dfcaa": "Sedlová", "KRO_SKLON__003bc": 40.0,
          "KRO_KRYTIN_d8341": "Betonová taška", "KRO_DELKA__0c7d0": 12000, "KRO_SIRKA__355d6": 9000,
          "KRO_T_FOTO_311b0": True, "KRO_ZATEPL_ce3c0": "Nevím", "KRO_TERMIN_ca248": "2027-04-01"}
    v = {"s_montazi": 0, "plocha_strechy_m2": 152.34, "reziva_m3": 9.876, "konstrukce_vypocet": "vaznicová soustava",
         "krokve_vypocet": "100 × 200 mm"}
    t = nt.krov(cf, POLOZKY[:1], v)
    assert "Střecha: Sedlová, sklon 40°, krytina Betonová taška" in t["parametry"]
    assert "Rozměry objektu: 12 000 × 9 000 mm, plocha střechy 152,3 m²" in t["parametry"]
    assert "krokve 100 × 200 mm, celkem 9,88 m³ řeziva" in t["parametry"]
    assert "Technologie na střeše: fotovoltaika – zohledněno ve statice" in t["parametry"]
    assert "Montáž krovu – dodáváme připravené" in t["neni_v_cene"] and "Demontáž a likvidace" in t["neni_v_cene"]
    assert "STAVEBNÍ PŘIPRAVENOST" in t["neni_v_cene"] and t["platby"] == nt.PLATBY_STAVEBNICE
    assert t["termin"].endswith("Váš požadovaný termín: 1. 4. 2027.") and "Připravený krov expedujeme" in t["termin"]


def test_nabidka_od_kalkulace_po_odeslani(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    assert "Připravit nabídku" in admin.get(f"/poptavky/{cislo}/kalkulace/1").text
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    assert r.status_code == 303, r.text
    c = r.headers["location"].split("/")[2].split("?")[0]
    assert c.startswith("NWF-") and c.endswith("-0001")
    t = admin.get(f"/nabidky/{c}").text
    assert "Technické parametry" in t and "V ceně nabídky" in t and "Dobrý den," in t
    admin.post(f"/nabidky/{c}", data={"osloveni": "Vážený pane Nováku,", "uvod": "děkujeme za poptávku.",
                                      "platnost_do": "2027-01-31", "informace": "Cena platí při objednávce do ledna."})
    r = admin.get(f"/nabidky/{c}/soubor.docx")
    assert r.status_code == 200
    xml = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
    import re
    assert "Vážený pane Nováku," in xml and c in xml and "31. 1. 2027" in xml
    assert not re.findall(r"\{[^{}]{1,40}\}", re.sub(r"<[^>]+>", "", xml))
    assert "Cena platí při objednávce do ledna." in xml
    if shutil.which("soffice"):
        r = admin.get(f"/nabidky/{c}/soubor.pdf")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"
    # znovu připravit → stejné číslo (koncept se přepíše)
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    assert c in r.headers["location"]
    assert c in admin.get("/nabidky").text
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET kod_op = 'OWF-26-0999' WHERE cislo = %s", (cislo,))
    if shutil.which("soffice"):
        admin.post(f"/poptavky/{cislo}/kalkulace/1/odeslano")
        with db.spojeni() as conn:
            assert conn.execute("SELECT stav FROM nabidka WHERE cislo = %s", (c,)).fetchone()["stav"] == "odeslana"
            assert conn.execute("SELECT nazev FROM priloha WHERE druh = 'nabidka'").fetchone()["nazev"] == f"Nabidka {c}.pdf"
        assert admin.post(f"/nabidky/{c}", data={"uvod": "x"}).status_code == 409


def test_nastaveni_sablon_a_pravidel(admin):
    t = admin.get("/nastaveni/nabidky?produkt=pergola").text
    assert "Pravidla pro Clauda" in t and "{NAB_PARAME_9e353}" in t and "výchozí WOOD FORTE" in t
    admin.post("/nastaveni/nabidky/pergola/pravidla", data={"pravidla": "Piš stručně."})
    assert "Piš stručně." in admin.get("/nastaveni/nabidky?produkt=pergola").text
    r = admin.post("/nastaveni/nabidky/pergola/sablona", files={"soubor": ("x.docx", b"neni docx", DOCX)})
    assert r.status_code == 400
    assert admin.get("/nastaveni/nabidky/krov/sablona.docx").content[:2] == b"PK"


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.mark.parametrize("produkt", sorted(nt.GENERATORY))
def test_kazda_sablona_se_vyplni(produkt):
    import re

    from app import docx_sablona, nabidky as nb
    data = {"code": "NWF-26-0007", "items": [{"OfferItemName": "Položka A"}, {"OfferItemName": "Položka B"}],
            "hasVatBreakdown": True, "vatBreakdown": [{"VatBreakdownTaxRate": "21"}], "hasDescription": False,
            "NAB_PARAME_9e353": "řádek 1\nřádek 2"}
    out = docx_sablona.vypln(nb.vychozi_sablona(produkt), data)
    xml = zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode()
    text = re.sub(r"<[^>]+>", "", xml)
    assert "NWF-26-0007" in text and "Položka A" in text and "Položka B" in text and "řádek 2" in text
    assert not re.findall(r"\{[^{}]{1,40}\}", text)


def test_zeme_adresy():
    from app import nabidky as nb
    assert nb._zeme_adresy("Hlavná 12, 069 01 Snina") == "SK"
    assert nb._zeme_adresy("Obchodná 5, 811 06 Bratislava") == "SK"
    assert nb._zeme_adresy("Košice, Slovensko") == "SK"
    assert nb._zeme_adresy("Nádražní 1234, 779 00 Olomouc") == "CZ"
    assert nb._zeme_adresy("Hlavní 12, 79501 Rýmařov") == "CZ"
    assert nb._zeme_adresy("") is None and nb._zeme_adresy("u lesa") is None
    assert nb.zeme_poptavky({"misto": ""}, {"adresa": "", "dic": "SK2020123456"}) == "SK"
    assert nb.zeme_poptavky({"misto": "Praha 9, 190 17"}, {"adresa": "Bratislava 811 06", "dic": "SK1"}) == "CZ"
    from decimal import Decimal
    p = nb.na_eur([{"price": 157990, "taxRate": 21}, {"price": 1500, "taxRate": 21}], Decimal("25.6275"), 23)
    assert p[0]["price"] == 6165 and p[0]["taxRate"] == 23 and p[1]["price"] == 58.53


def test_nabidka_pro_slovensko_v_eurech(klient, admin, technik, prijem_zapnuty, kurz_cnb):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET misto = 'Hlavná 12, 069 01 Snina' WHERE cislo = %s", (cislo,))
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    c = r.headers["location"].split("/")[2].split("?")[0]
    with db.spojeni() as conn:
        n = conn.execute("SELECT * FROM nabidka WHERE cislo = %s", (c,)).fetchone()
        k = conn.execute("SELECT cena FROM kalkulace k JOIN poptavka p ON p.id = k.poptavka_id WHERE p.cislo = %s",
                         (cislo,)).fetchone()
    from decimal import Decimal
    assert n["mena"] == "EUR" and n["zeme_dph"] == "SK" and n["jazyk"] == "sk"
    assert n["kurz_cnb"] == Decimal("25.125") and n["kurz"] == Decimal("25.6275") and n["kurz_prirazka"] == 2
    assert all(x["taxRate"] == 23 for x in n["polozky"])
    assert abs(float(n["bez_dph"]) - float(k["cena"]) / 25.6275) < len(n["polozky"])      # zaokrouhlení na eura
    assert "slovensk" in n["texty"]["dph"].lower() or "Slovensku" in n["texty"]["dph"]
    t = admin.get(f"/nabidky/{c}").text
    assert "€ bez DPH" in t and "DPH Slovensko" in t and "25,6275 Kč/€" in t
    xml = zipfile.ZipFile(io.BytesIO(nabidka_docx(c))).read("word/document.xml").decode()
    assert "€" in xml and " Kč" not in xml.replace("Kč/", "")
    # ruční kurz → přepočet; ruční volba vydrží nové připravení nabídky
    admin.post(f"/nabidky/{c}/mena", data={"mena": "EUR", "kurz": "25,00"})
    with db.spojeni() as conn:
        n2 = conn.execute("SELECT * FROM nabidka WHERE cislo = %s", (c,)).fetchone()
    assert n2["kurz"] == Decimal("25") and n2["kurz_rucne"] and float(n2["bez_dph"]) > float(n["bez_dph"])
    admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word")
    with db.spojeni() as conn:
        assert conn.execute("SELECT kurz FROM nabidka WHERE cislo = %s", (c,)).fetchone()["kurz"] == Decimal("25")
    # zpět do korun – česká DPH z kalkulace
    admin.post(f"/nabidky/{c}/mena", data={"mena": "CZK"})
    with db.spojeni() as conn:
        n3 = conn.execute("SELECT * FROM nabidka WHERE cislo = %s", (c,)).fetchone()
    assert n3["mena"] == "CZK" and abs(float(n3["bez_dph"]) - float(k["cena"])) < 1 and n3["polozky"][0]["taxRate"] in (12, 21)
    assert admin.post(f"/nabidky/{c}/mena", data={"mena": "EUR", "kurz": "abc"}).status_code == 400


def nabidka_docx(c):
    from app import nabidky as nb
    with db.spojeni() as conn:
        n = nb.nabidka(conn, c)
        from app import docx_sablona
        return docx_sablona.vypln(nb.sablona(conn, n["produkt"]), nb.data_sablony(conn, n))


def test_smlouva_v_eurech():
    from app import smlouvy as sm
    u = {"mena": "EUR", "cena_bez_dph": "6 165,00", "cena_s_dph": "7 582,95", "dph": "1 417,95", "sazba_dph": "23"}
    t = sm.vypln("Cena díla {cena_bez_dph} Kč bez DPH, DPH {sazba_dph} % ({dph} Kč), celkem {cena_s_dph} Kč.", u)
    assert t == "Cena díla 6 165,00 € bez DPH, DPH 23 % (1 417,95 €), celkem 7 582,95 €."
    assert "Kč" in sm.vypln("Cena {cena_bez_dph} Kč", {"cena_bez_dph": "1 000"})


def test_pdf_nabidky_z_mezipameti(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    from app import nabidky as nb
    volani = []
    monkeypatch.setattr(nb, "na_pdf", lambda dx: volani.append(1) or b"%PDF-test " + str(len(volani)).encode())
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    c = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False).headers["location"].split("/")[2].split("?")[0]
    assert admin.get(f"/nabidky/{c}/soubor.pdf").content == b"%PDF-test 1"
    assert admin.get(f"/nabidky/{c}/soubor.pdf").content == b"%PDF-test 1" and len(volani) == 1   # podruhé hned
    admin.post(f"/nabidky/{c}", data={"uvod": "Jiný úvod."})
    assert admin.get(f"/nabidky/{c}/soubor.pdf").content == b"%PDF-test 2"                      # po změně znovu
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM nabidka_soubor").fetchone()["n"] == 2    # pdf + docx


def test_preklad_davky_soubezne(admin):
    from app import preklady_dok as pd
    import threading
    vlakna = set()

    def claude(zadani):
        import time
        vlakna.add(threading.get_ident())
        time.sleep(0.1)                                   # dávky se musí překrývat
        import json, re
        texty = json.loads(re.search(r"\[.*\]", zadani, re.S).group(0))
        return json.dumps([f"SK {t}" for t in texty], ensure_ascii=False)
    texty = {f"Věta číslo {i} " + "slovo " * 80 for i in range(12)}
    with db.spojeni() as conn:
        sl = pd.dopln(conn, "sk", texty, claude)
    assert all(sl[t] == f"SK {t}".strip() for t in texty) and len(vlakna) > 1


def test_vyhra_prohra_tlacitka_a_prohra(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    c = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False).headers["location"].split("/")[2].split("?")[0]
    t = admin.get(f"/nabidky/{c}").text
    assert "Zapsat prohru" in t and "/prijato" not in t              # koncept: Výhra až po odeslání
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        conn.execute("UPDATE nabidka SET stav = 'odeslana' WHERE cislo = %s", (c,))
        a = conn.execute("INSERT INTO aktivita (druh, nazev, resitel, vytvoril) VALUES ('ukol', 'Ozvat se klientovi', "
                         "'admin@comfort-group.cz', 'test') RETURNING id").fetchone()["id"]
        conn.execute("INSERT INTO aktivita_vazba (aktivita_id, typ, zaznam_id, nazev) VALUES (%s, 'nabidka', %s, %s)",
                     (a, c, c))
        conn.execute("UPDATE zakaznik SET cribis_lustrovat = true WHERE id = %s", (p["zakaznik_id"],))
    t = admin.get(f"/nabidky/{c}").text
    assert f"/nabidky/{c}/prijato" in t and "Zapsat prohru" in t and 'name="nezajimavy" value="1" checked' in t
    r = admin.post(f"/poptavky/{cislo}/prohra", data={"duvod": "cena", "poznamka": "levnější konkurence",
                                                       "nezajimavy": "1", "zpet": f"/nabidky/{c}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/nabidky/{c}?zprava=Prohra")
    assert "lustrace%20CRIBIS%20vypnuta" in r.headers["location"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM poptavka WHERE id = %s", (p["id"],)).fetchone()["stav"] == "prohrano"
        assert conn.execute("SELECT stav FROM nabidka WHERE cislo = %s", (c,)).fetchone()["stav"] == "odmitnuta"
        assert conn.execute("SELECT stav FROM aktivita WHERE id = %s", (a,)).fetchone()["stav"] == "zruseno"
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
    assert z["nezajimavy"] and not z["aktivni"] and "Cena – levnější konkurence" in z["nezajimavy_duvod"]
    assert not z["cribis_lustrovat"]
    t = admin.get(f"/poptavky/{cislo}").text
    assert "Klient je označený jako nezajímavý" in t and "Prohra" in t and "levnější konkurence" in t
    assert "nezajímavý" in admin.get(f"/firmy/{z['id']}").text
    assert z["nazev"] in admin.get("/firmy?nezajimavi=1").text and z["nazev"] not in admin.get("/firmy").text
    assert admin.post(f"/poptavky/{cislo}/prohra", data={"duvod": "cena"}).status_code == 409   # podruhé ne
    admin.post(f"/firmy/{z['id']}/nezajimavy", data={"zrusit": "1"})
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
    assert not z["nezajimavy"] and z["aktivni"]


def test_prohra_necha_lustraci_kdyz_ma_jine_obchody(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        conn.execute("UPDATE zakaznik SET cribis_lustrovat = true WHERE id = %s", (p["zakaznik_id"],))
        conn.execute("INSERT INTO poptavka (cislo, zakaznik_id, produkt, zdroj, stav, vytvoril) VALUES ('P-26-0999', %s, 'krov', 'rucne', "
                     "'v_reseni', 'test')", (p["zakaznik_id"],))
    r = admin.post(f"/poptavky/{cislo}/prohra", data={"duvod": "termin"}, follow_redirects=False)
    assert "CRIBIS" not in r.headers["location"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT cribis_lustrovat FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()[
            "cribis_lustrovat"]
