import io
import json
from pathlib import Path

import openpyxl
import psycopg
import pytest

from app import cenik, db
from app.engine import krov
from conftest import URL, prihlas

PRIPAD = json.loads((Path(__file__).parent / "data" / "krov_owf_26_0058.json").read_text(encoding="utf-8"))
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def cenik_krovu(admin):
    """Ceník, pracnost a parametry z testovacího případu uložené do databáze jako verze ceníku."""
    zmeny = []
    for cid, c in PRIPAD["cenik"].items():
        z = cenik.normalizuj(cenik.MATERIAL, {"id": cid, "nazev": f"Položka {cid}", "mj": c["mj"] or "ks",
                                              "cena_nj": c["cena_mj"], "mnozstvi_nj": 1, "klic_volby": c["klic_volby"]})
        zmeny.append(cenik.Zmena(cenik.MATERIAL, (cid,), z))
    for i, (klic, h) in enumerate(PRIPAD["prace"].items()):
        z = cenik.normalizuj(cenik.PRACE, {"id": f"PR-{i:03d}", "klic": klic, "nazev": klic, "hodnota": h,
                                           "produkty": "krov"})
        zmeny.append(cenik.Zmena(cenik.PRACE, (z["id"],), z))
    for klic, h in PRIPAD["param"].items():
        cislo = isinstance(h, (int, float))
        z = cenik.normalizuj(cenik.PARAMETR, {"produkt": "krov", "klic": klic, "hodnota": h if cislo else None,
                                              "hodnota_text": None if cislo else h})
        zmeny.append(cenik.Zmena(cenik.PARAMETR, ("krov", klic), z))
    with db.spojeni() as conn:
        cenik.uloz(conn, "test", zmeny, zdroj="test")
    return admin


@pytest.fixture
def technik(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "technik@comfort-group.cz", "jmeno": "Pavel Technik",
                                          "role": ["technik"]})
    k = novy_klient()
    prihlas(k, "technik@comfort-group.cz")
    return k


@pytest.fixture
def obchodnik(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"]})
    k = novy_klient()
    prihlas(k, "petra@comfort-group.cz")
    return k


def poptavka_krovu(k, produkt="krov"):
    r = k.post("/zakaznici/novy", data={"typ": "osoba", "nazev": "Testovací Petr", "email": "petr@example.cz"},
               follow_redirects=False)
    zid = int(r.headers["location"].split("/zakaznici/")[1].split("?")[0])
    r = k.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": produkt, "zdroj": "email"}, follow_redirects=False)
    return r.headers["location"].split("/poptavky/")[1].split("?")[0]


def formular_parametru(vstupy):
    from app.engine.krov_parametry import PARAMETRY
    data = {}
    for klic, par in PARAMETRY.items():
        h = vstupy.get(klic)
        if par.typ == "anone":
            data[f"{klic}__zobrazeno"] = "1"
            if h:
                data[klic] = "1"
        elif h not in (None, ""):
            data[klic] = str(int(h)) if isinstance(h, float) and h.is_integer() else str(h)
    return data


def test_parametry_kalkulace_a_shoda_s_enginem(cenik_krovu, technik):
    cislo = poptavka_krovu(technik)
    r = technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]), follow_redirects=False)
    assert r.status_code == 303 and "zm%C4%9Bn" in r.headers["location"]
    detail = technik.get(f"/poptavky/{cislo}").text
    assert "Parametry krovu" in detail and "ručně" in detail and "Valbová" in detail
    assert "Parametry: Tvar střechy: — → Valbová" in detail             # historie poptávky
    r = technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False)
    assert r.headers["location"].startswith(f"/poptavky/{cislo}/kalkulace/1")
    ocek = krov.spocitej(PRIPAD["vstupy"], PRIPAD["param"], PRIPAD["cenik"], PRIPAD["prace"])
    with psycopg.connect(URL) as c:
        cena, stav, cv = c.execute("SELECT cena, stav, cenik_verze FROM kalkulace").fetchone()
        stav_poptavky = c.execute("SELECT stav FROM poptavka").fetchone()[0]
    assert float(cena) == ocek["vystup"]["cena_bez_dph"]
    assert stav == "ke_kontrole"                    # výpočet řeziva se liší od PD > 25 %
    assert cv == 1 and stav_poptavky == "v_reseni"
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Nabídka pro klienta" in t and "Kontrola technikem" in t and "Montáž krovu na stavbě" in t
    assert "Uložit korekce a přepočítat" in t


def test_korekce_prepocet_nova_verze_schvaleni(cenik_krovu, technik, obchodnik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce",
                     data={"m_A01": "8,29", "c_A01": "18396", "d_A01": "dle výpisu PD", "koef_H": "1,4",
                           "n_A04": "Stropnice plochého středu"}, follow_redirects=False)
    assert r.status_code == 303
    with psycopg.connect(URL) as c:
        korekce, koef = c.execute("SELECT korekce, koeficienty FROM kalkulace WHERE verze = 1").fetchone()
    assert korekce["A01"] == {"mnozstvi": 8.29, "cena": 18396.0, "duvod": "dle výpisu PD"}
    assert korekce["A04"] == {"nazev": "Stropnice plochého středu"}
    assert koef == {"H": 1.4}
    ocek = krov.spocitej(PRIPAD["vstupy"], PRIPAD["param"], PRIPAD["cenik"], PRIPAD["prace"],
                         korekce=korekce, koeficienty=koef)
    with psycopg.connect(URL) as c:
        assert float(c.execute("SELECT cena FROM kalkulace WHERE verze = 1").fetchone()[0]) == ocek["vystup"]["cena_bez_dph"]
    # obchodník korekce nedělá a neschvaluje, ale texty nabídky ano
    assert obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={}).status_code == 403
    assert obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit").status_code == 403
    obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/nabidka", data={"np_13": "Autojeřáb na 1 den.", "nz_3": "ne"})
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Autojeřáb na 1 den." in t and "upravený text" in t
    # schválení uzavře verzi
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit", follow_redirects=False)
    assert r.status_code == 303
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"m_A01": "1"}).status_code == 409
    assert "Kalkulace V1 schválena" in technik.get(f"/poptavky/{cislo}").text
    # nová verze převezme korekce
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/nova", follow_redirects=False)
    assert r.headers["location"].startswith(f"/poptavky/{cislo}/kalkulace/2")
    with psycopg.connect(URL) as c:
        k2 = c.execute("SELECT korekce, koeficienty, nabidka_korekce, stav FROM kalkulace WHERE verze = 2").fetchone()
    assert k2[0]["A01"]["mnozstvi"] == 8.29 and k2[1] == {"H": 1.4} and k2[2]["13"]["popis"] == "Autojeřáb na 1 den."
    assert k2[3] in ("koncept", "ke_kontrole")
    # zrušení korekce
    technik.post(f"/poptavky/{cislo}/kalkulace/2/korekce", data={"x_A01": "1", "m_A01": "8,29", "koef_H": "1,4"})
    with psycopg.connect(URL) as c:
        assert "A01" not in c.execute("SELECT korekce FROM kalkulace WHERE verze = 2").fetchone()[0]


def test_bez_rozmeru_nelze_pocitat(cenik_krovu, technik):
    cislo = poptavka_krovu(technik)
    r = technik.post(f"/poptavky/{cislo}/kalkulace")
    assert r.status_code == 400 and "délku a šířku" in r.text


def test_produkt_bez_enginu(cenik_krovu, technik):
    cislo = poptavka_krovu(technik, "schodiste")
    assert "zatím kalkulace v aplikaci není" in technik.get(f"/poptavky/{cislo}").text
    assert technik.post(f"/poptavky/{cislo}/kalkulace").status_code == 400


def test_chybejici_parametry_produktu(technik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data={"delka_mm": "10000", "sirka_mm": "8000"})
    r = technik.post(f"/poptavky/{cislo}/kalkulace")
    assert r.status_code == 400 and "Chybí parametry produktu" in r.text


def matice_xlsx():
    """Malá syntetická matice ve formátu šablony (bez osobních údajů)."""
    wb = openpyxl.Workbook()
    vs = wb.active
    vs.title = "Vstupy"
    for _ in range(4):
        vs.append([])
    for klic, h in PRIPAD["vstupy"].items():
        rucne = h if klic in ("montazniku", "najezd_km", "reziva_m3_pd") else None
        vs.append([klic, klic, h, rucne, None if rucne is not None else h, None, None, None])
    vs.append(["komin_ks", "(interní)", 2, None, None, None, None, 2])           # z příloh (AI)
    ks = wb.create_sheet("Kalkulace")
    for _ in range(4):
        ks.append([])
    ks.append(["A01", "A", "Krokve a nárožní krokve", "DR-001", 9.1, 8.29, "m³", 0.12, 18396, 18396])
    ks.append(["N03", "N", "EPDM hydroizolace plochých částí", "KR-010", 0, 100, "m²", 0.1, None, 823.7])
    ks.append(["D01", "D", "Kontralatě", "LT-001", 402, 218, None, None, None, 28.34])
    ks.append([None, None, "Mezisoučet D – Střešní plášť", None, None, None, None, None, None, None, 1, 1.4, 1.4])
    ks["M122"] = 1857091.397
    ns = wb.create_sheet("Nabídka")
    for _ in range(4):
        ns.append([])
    ns.append([4, "Dřevěná konstrukce krovu", "Krov dle PD klienta.", 1, "kpl", 473170])
    ns.append([13, "Vedlejší práce a zařízení staveniště", "Zajištění: autojeřáb pro montáž.", 1, "kpl", 16800])
    ns["B21"], ns["F21"] = "CELKEM BEZ DPH", 2478780
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_matice(cenik_krovu, technik):
    cislo = poptavka_krovu(technik)
    r = technik.post(f"/poptavky/{cislo}/matice", files={"soubor": ("OWF-26-0058 – Kalkulace V2.xlsx", matice_xlsx(), XLSX)},
                     follow_redirects=False)
    assert r.status_code == 303, r.text
    with psycopg.connect(URL) as c:
        pars = dict(c.execute("SELECT klic, zdroj FROM poptavka_parametr").fetchall())
        korekce, koef, nab, por = c.execute("SELECT korekce, koeficienty, nabidka_korekce, porovnani FROM kalkulace").fetchone()
    assert pars["tvar_strechy"] == "formular" and pars["najezd_km"] == "technik" and pars["komin_ks"] == "ai"
    assert korekce["A01"] == {"mnozstvi": 8.29, "cena": 18396.0}
    assert korekce["N03"]["cenik_id"] == "KR-010" and korekce["N03"]["nazev"].startswith("EPDM")
    assert korekce["D01"]["prorez"] == 0.0                      # prořez v matici smazaný
    assert koef == {"D": 1.4}
    assert nab["4"] == {"popis": "Krov dle PD klienta."} and "13" not in nab   # automatický text se nepřebírá
    assert por["cena"] == 2478780
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Porovnání s maticí" in t and "2\xa0478\xa0780" in t
    r = technik.post(f"/poptavky/{cislo}/matice", files={"soubor": ("x.xlsx", b"nesmysl", XLSX)})
    assert r.status_code == 400


def test_nastaveni_dopis_a_pdf(cenik_krovu, technik, obchodnik):
    admin = cenik_krovu
    r = admin.post("/nastaveni", data={"firma_nazev": "WOOD FORTE s.r.o.", "firma_ico": "27082440",
                                       "nab_platnost_dni": "21", "nab_osloveni": "Dobrý den,", "nab_uvod": "Úvod.",
                                       "nab_zaver_krov": "Závěr krovu.", "nab_podekovani": "S pozdravem"},
                   follow_redirects=False)
    assert r.status_code == 303
    assert technik.get("/nastaveni").status_code == 403
    assert admin.post("/nastaveni", data={"nab_platnost_dni": "měsíc"}).status_code == 400
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Závěr krovu." in t and "PDF nabídky (návrh)" in t
    obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/dopis", data={"osloveni": "Vážený pane Testovací,", "uvod": "Úvod.",
                                                                  "zaver": "Závěr krovu."})
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT nabidka_texty FROM kalkulace").fetchone()[0] == {"osloveni": "Vážený pane Testovací,"}
    r = technik.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 5000
    assert f"Nabidka_{cislo}-V1.pdf" in r.headers["content-disposition"]
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/dopis", data={"osloveni": "x"}).status_code == 409
    assert technik.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf").status_code == 200


def test_varianty_a_porovnani(cenik_krovu, technik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    technik.post(f"/poptavky/{cislo}/kalkulace/1/dopis", data={"osloveni": "Vážený pane,", "uvod": "", "zaver": ""})
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/nova", data={"varianta": "bez izolace"}, follow_redirects=False)
    assert r.headers["location"].startswith(f"/poptavky/{cislo}/kalkulace/2")
    # varianta: bez tepelné izolace, ruční korekce množství krytiny
    data = formular_parametru(PRIPAD["vstupy"])
    data.pop("r_izolace", None)
    technik.post(f"/poptavky/{cislo}/parametry", data=data)
    technik.post(f"/poptavky/{cislo}/kalkulace/2/prepocitat")
    technik.post(f"/poptavky/{cislo}/kalkulace/2/korekce", data={"m_D04": "196", "d_D04": "jen strmé části"})
    with psycopg.connect(URL) as c:
        rows = c.execute("SELECT verze, varianta, cena, nabidka_texty FROM kalkulace ORDER BY verze").fetchall()
    assert rows[1][1] == "bez izolace" and rows[1][3] == {"osloveni": "Vážený pane,"}
    assert rows[1][2] < rows[0][2]
    t = technik.get(f"/poptavky/{cislo}/porovnani", params={"a": 1, "b": 2}).text
    assert "Porovnání verzí kalkulace" in t and "bez izolace" in t
    assert "Tepelná izolace" in t                           # změněný parametr
    assert "jen strmé části" in t and "D04" in t            # řádek s důvodem korekce
    assert "N06" in t                                        # nadkrokevní izolace zmizela
    assert "Tepelná izolace a podhled" in t
    assert "varianta bez izolace" in technik.get(f"/poptavky/{cislo}/kalkulace/2").text
    assert "bez izolace" in technik.get(f"/poptavky/{cislo}").text


def test_korekce_meni_jen_odeslane_radky(cenik_krovu, technik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"m_A01": "8,29", "koef_H": "1,4"})
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"m_D04": "196", "d_D04": "strmé části"})
    with psycopg.connect(URL) as c:
        korekce, koef = c.execute("SELECT korekce, koeficienty FROM kalkulace").fetchone()
    assert korekce["A01"]["mnozstvi"] == 8.29 and korekce["D04"]["mnozstvi"] == 196 and koef == {"H": 1.4}
    # prázdné pole odeslaného řádku korekci ruší
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"m_A01": "", "koef_H": ""})
    with psycopg.connect(URL) as c:
        korekce, koef = c.execute("SELECT korekce, koeficienty FROM kalkulace").fetchone()
    assert "A01" not in korekce and "D04" in korekce and koef == {}


def test_strecha_po_castech(cenik_krovu, technik, novy_klient, admin):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")                                  # V1 jen hlavní střecha
    r = technik.post(f"/poptavky/{cislo}/casti", data={"nazev": "Garáž"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("#cast-2")
    # bez rozměrů části nelze počítat
    r = technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False)
    assert r.status_code == 400 and "Garáž" in r.text
    r = technik.post(f"/poptavky/{cislo}/casti/2", data={"nazev_casti": "Garáž", "tvar_strechy": "Plochá",
                                                         "delka_mm": "6 000", "sirka_mm": "4000,5", "krytina": ""},
                     follow_redirects=False)
    assert r.status_code == 303
    with psycopg.connect(URL) as c:
        ulozene = dict(c.execute("SELECT klic, hodnota FROM poptavka_parametr WHERE cast_strechy = 2").fetchall())
    assert ulozene == {"nazev_casti": "Garáž", "tvar_strechy": "Plochá", "delka_mm": "6000", "sirka_mm": "4000.5"}
    technik.post(f"/poptavky/{cislo}/casti/2", data={"nazev_casti": "Garáž", "tvar_strechy": "Plochá",
                                                     "delka_mm": "6000", "sirka_mm": "4000", "sklon_st": "",
                                                     "krytina": "EPDM / plochá fólie"})
    detail = technik.get(f"/poptavky/{cislo}").text
    assert "Části střechy" in detail and "Parametry části Garáž" in detail
    r = technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False)
    assert r.headers["location"].startswith(f"/poptavky/{cislo}/kalkulace/2")
    garaz = {"nazev_casti": "Garáž", "tvar_strechy": "Plochá", "delka_mm": 6000.0, "sirka_mm": 4000.0,
             "krytina": "EPDM / plochá fólie"}
    ocek = krov.spocitej(dict(PRIPAD["vstupy"], casti=[garaz]), PRIPAD["param"], PRIPAD["cenik"], PRIPAD["prace"])
    with psycopg.connect(URL) as c:
        cena, vstupy = c.execute("SELECT cena, vstupy FROM kalkulace WHERE verze = 2").fetchone()
    assert float(cena) == ocek["vystup"]["cena_bez_dph"]
    assert vstupy["casti"] == [garaz]
    t = technik.get(f"/poptavky/{cislo}/kalkulace/2").text
    assert "Části střechy" in t and "D04.2" in t and "Střecha z 2 částí" in t
    # porovnání V1 × V2 ukáže změnu částí i nové řádky
    t = technik.get(f"/poptavky/{cislo}/porovnani?a=1&b=2").text
    assert "Další části střechy" in t and "nový řádek" in t
    t = technik.get(f"/poptavky/{cislo}/porovnani?a=2&b=1").text
    assert "řádek v nové verzi není" in t
    # PDF s částmi
    assert technik.get(f"/poptavky/{cislo}/kalkulace/2/nabidka.pdf").status_code == 200
    # interní Ekonomické zhodnocení (verze s ruční korekcí a částmi střechy)
    r = technik.get(f"/poptavky/{cislo}/kalkulace/2/zhodnoceni.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) > 8000
    assert f"Ekonomicke_zhodnoceni_{cislo}-V2.pdf" in r.headers["content-disposition"]
    assert "zhodnoceni.pdf" in technik.get(f"/poptavky/{cislo}/kalkulace/2").text
    # čtenář nemůže části měnit, smazání části
    admin.post("/uzivatele/pozvat", data={"email": "cte@comfort-group.cz", "role": ["ctenar"]})
    ctenar = novy_klient()
    prihlas(ctenar, "cte@comfort-group.cz")
    assert ctenar.post(f"/poptavky/{cislo}/casti", data={}).status_code == 403
    assert ctenar.post(f"/poptavky/{cislo}/casti/2/smazat").status_code == 403
    assert technik.post(f"/poptavky/{cislo}/casti/1/smazat").status_code == 400
    r = technik.post(f"/poptavky/{cislo}/casti/2/smazat", follow_redirects=False)
    assert r.status_code == 303
    assert "Smazána část střechy Garáž" in technik.get(f"/poptavky/{cislo}").text
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM poptavka_parametr WHERE cast_strechy = 2").fetchone()[0] == 0


def test_vypnuti_radku(cenik_krovu, technik, obchodnik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert 'name="z_A04"' in t and "Zahrnout" in t
    assert 'name="z_A04"' not in obchodnik.get(f"/poptavky/{cislo}/kalkulace/1").text   # obchodník jen čte
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"z_A04": "0", "d_A04": "klient bez hambalků",
                                                                  "z_A01": "1"})
    with psycopg.connect(URL) as c:
        korekce, vysledek = c.execute("SELECT korekce, vysledek FROM kalkulace WHERE verze = 1").fetchone()
    assert korekce == {"A04": {"vypnuto": True, "duvod": "klient bez hambalků"}}
    a04 = next(r for r in vysledek["polozky"] if r["kod"] == "A04")
    assert a04["naklad"] == 0 and a04["zahrnout"] is False
    # úprava jiného řádku vypnutí nezruší (pole z_A04 ve formuláři chybí)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"m_A02": "1,5"})
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT korekce FROM kalkulace WHERE verze = 1").fetchone()[0]["A04"]["vypnuto"] is True
    # nová verze vypnutí převezme, porovnání ho ukáže
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nova")
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT korekce FROM kalkulace WHERE verze = 2").fetchone()[0]["A04"]["vypnuto"] is True
    technik.post(f"/poptavky/{cislo}/kalkulace/2/korekce", data={"z_A04": "1"})
    t = technik.get(f"/poptavky/{cislo}/porovnani?a=1&b=2").text
    assert "znovu zahrnuto" in t


def test_upraveny_text_hlida_obsah(cenik_krovu, technik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nabidka", data={"np_4": "Krov včetně hambalků a kleštin."})
    with psycopg.connect(URL) as c:
        nab = c.execute("SELECT nabidka_korekce FROM kalkulace WHERE verze = 1").fetchone()[0]
    assert nab["4"]["popis"] == "Krov včetně hambalků a kleštin." and "hambalky" in nab["4"]["popis_zaklad"]
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"z_A04": "0"})
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Text přepsán podle" in t and "Krov včetně hambalků a kleštin." in t
    pdf = technik.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf")
    assert pdf.status_code == 200


def test_odeslani_prijeti_a_prehledy(cenik_krovu, technik, obchodnik):
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")                      # V1 ke kontrole (řezivo vs. PD)
    # fronta a přehledy
    t = technik.get("/kontrola").text
    assert "Ke kontrole" in t and f"{cislo}" in t and "výpočet řeziva se liší od PD" in t
    assert cislo in technik.get("/kalkulace?stav=ke_kontrole").text
    assert cislo not in technik.get("/kalkulace?stav=schvaleno").text
    prehled = technik.get("/").text
    assert "Čeká na vás" in prehled and "zkontrolovat a schválit" in prehled and 'href="/kalkulace"' in prehled
    # koncept nejde odeslat ani přijmout
    assert obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano").status_code == 409
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    assert "odeslat klientovi" in obchodnik.get("/").text
    # bez přenosu do Raynetu (kód OP) se nabídka neodesílá
    t = obchodnik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "až po přenosu do Raynetu" in t and "Odesláno klientovi</button>" not in t
    r = obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano")
    assert r.status_code == 409 and "přenosu do Raynetu" in r.text
    assert obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/prijato").status_code == 409
    obchodnik.post(f"/poptavky/{cislo}", data={"produkt": "krov", "zdroj": "email", "kod_op": "OWF-26-0200",
                                               "technik": "technik@comfort-group.cz"})
    t = obchodnik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Odesláno klientovi" in t and "Klient přijal" in t
    r = obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano", follow_redirects=False)
    assert r.status_code == 303
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT stav, odeslal FROM kalkulace").fetchone() == ("odeslano", "petra@comfort-group.cz")
        assert c.execute("SELECT stav FROM poptavka").fetchone()[0] == "nabidka"
    # nová verze, klient přijme starší V1
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nova")
    obchodnik.post(f"/poptavky/{cislo}/kalkulace/1/prijato")
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT stav FROM kalkulace WHERE verze = 1").fetchone()[0] == "prijato"
        assert c.execute("SELECT stav FROM poptavka").fetchone()[0] == "vyhrano"
    technik.post(f"/poptavky/{cislo}/kalkulace/2/schvalit")
    r = obchodnik.post(f"/poptavky/{cislo}/kalkulace/2/prijato")
    assert r.status_code == 409 and "už přijal verzi V1" in r.text
    detail = technik.get(f"/poptavky/{cislo}").text
    assert "Nabídka V1 odeslána klientovi" in detail and "Klient přijal nabídku V1" in detail
    # přehled všech verzí, vyhraná poptávka už není ve frontě
    t = technik.get("/kalkulace?vse=1").text
    assert t.count(f">{cislo}</strong>") == 2 and "Přijato" in t
    assert cislo not in technik.get("/kontrola").text


def test_graficka_nabidka_logo_a_fotka(cenik_krovu, technik, admin):
    import io as _io

    from PIL import Image
    b = _io.BytesIO()
    Image.new("RGBA", (300, 80), (255, 255, 255, 255)).save(b, "PNG")
    assert admin.post("/nastaveni/obrazek/logo", files={"soubor": ("logo.png", b"neni obrazek", "image/png")}).status_code == 400
    assert technik.post("/nastaveni/obrazek/logo", files={"soubor": ("logo.png", b.getvalue(), "image/png")}).status_code == 403
    r = admin.post("/nastaveni/obrazek/logo", files={"soubor": ("logo.png", b.getvalue(), "image/png")},
                   follow_redirects=False)
    assert r.status_code == 303
    assert admin.get("/nastaveni/obrazek/logo").headers["content-type"] == "image/png"
    assert 'src="/nastaveni/obrazek/logo"' in admin.get("/nastaveni").text
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    cista = technik.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf?sablona=jednoducha").content
    graficka = technik.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf?sablona=graficka").content
    assert cista.startswith(b"%PDF") and graficka.startswith(b"%PDF")
    assert b"/Subtype /Image" in graficka and b"/Subtype /Image" not in cista
    assert technik.get(f"/poptavky/{cislo}/kalkulace/1").text.count("nabidka.pdf?sablona=") == 2
    admin.post("/nastaveni/obrazek/logo/smazat")
    assert admin.get("/nastaveni/obrazek/logo").status_code == 404
