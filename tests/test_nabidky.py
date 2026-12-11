"""Nabídky ze šablon výrobků: texty podle výrobku (jako Make), číslo NWF, úprava, Word a PDF, odeslání."""
import io
import shutil
import zipfile

import pytest

from app import db, nabidka_texty as nt
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare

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
