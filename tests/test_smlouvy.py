"""Smlouvy skládané z pasáží, dodatky, předávací protokoly a dodací listy."""
import base64
import io
import zipfile

import pytest
from PIL import Image

from app import brany, db, smlouvy as sm, smlouvy_knihovna as kn
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_faktury import _zakazka
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def _podpis():
    img = Image.new("RGB", (300, 120), "white")
    for x in range(20, 280):
        img.putpixel((x, 60 + (x % 20) - 10), (0, 0, 0))
    b = io.BytesIO()
    img.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def _jpeg():
    b = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 90, 40)).save(b, "JPEG")
    return b.getvalue()


def _pas(s):
    return {p["kod"]: p for p in s["pasaze"]}


def _docx_text(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read("word/document.xml").decode()


def test_knihovna_pasazi_je_konzistentni():
    kody = [p["kod"] for p in kn.PASAZE]
    assert len(kody) == len(set(kody))
    for p in kn.PASAZE:
        for d in p["druhy"]:
            assert d in kn.DRUHY
            assert p["clanek"] in dict(kn.CLANKY[d]), (p["kod"], d)
        assert p["pro"] in ("vse", "firma", "osoba")
    for d in kn.DRUHY:
        assert any(p["povinna"] for p in kn.PASAZE if d in p["druhy"]), d


def test_smlouva_o_dilo_ze_zakazky(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    r = admin.post("/smlouvy/nova", data={"druh": "sod", "zakazka": cislo_z}, follow_redirects=False)
    assert r.status_code == 303
    cislo = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    assert cislo.startswith("SWF-")
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    assert s["druh"] == "sod" and s["stav"] == "koncept" and s["zakazka_cislo"] == cislo_z
    zapnute = {k for k, v in _pas(s).items() if v.get("zapnuto")}
    assert zapnute and all(p["kod"] in zapnute for p in kn.PASAZE if "sod" in p["druhy"] and p["povinna"]
                           and not p["produkty"])
    d = admin.get(f"/smlouvy/{cislo}").text
    assert "Smlouva o dílo" in d and "Pasáže a náhled" in d and 'data-kod="' in d
    # na zakázce je smlouva vidět
    assert cislo in admin.get(f"/zakazky/{cislo_z}").text

    # vypnutí nepovinné pasáže + vlastní text + údaj
    volitelna = next(k for k in zapnute if not _pas(s)[k].get("povinna"))
    povinna = next(k for k in zapnute if _pas(s)[k].get("povinna"))
    data = {"zapnuto": [k for k in zapnute if k != volitelna], "koncept": s["koncept"],
            f"text_{povinna}": "Upravený text pasáže {Role1}.", "d_misto_plneni": "Brno, Kounicova 1"}
    data["zapnuto"] = [k for k in data["zapnuto"] if k != povinna] + [povinna]
    assert admin.post(f"/smlouvy/{cislo}", data=data).status_code == 200
    with db.spojeni() as conn:
        s2 = sm.detail(conn, cislo)
    assert not _pas(s2)[volitelna]["zapnuto"]
    assert _pas(s2)[povinna]["text"].startswith("Upravený text")
    assert s2["udaje"]["misto_plneni"] == "Brno, Kounicova 1"
    # povinnou pasáž vypnout nejde
    data2 = {"zapnuto": [k for k in data["zapnuto"] if k != povinna], "koncept": s["koncept"]}
    admin.post(f"/smlouvy/{cislo}", data=data2)
    with db.spojeni() as conn:
        assert _pas(sm.detail(conn, cislo))[povinna]["zapnuto"]
    # obnovení výchozího textu
    admin.post(f"/smlouvy/{cislo}", data={**data, "akce": "obnovit", "kod": povinna})
    with db.spojeni() as conn:
        assert not _pas(sm.detail(conn, cislo))[povinna]["text"].startswith("Upravený text")
    # vlastní pasáž
    admin.post(f"/smlouvy/{cislo}", data={**data, "akce": "pridat", "nova_clanek": "zaver", "nova_nazev": "Zvláštní ujednání",
                                          "nova_text": "Strany se dohodly na zvláštním ujednání XYZ."})
    with db.spojeni() as conn:
        s3 = sm.detail(conn, cislo)
    assert any("XYZ" in v["text"] for v in s3["pasaze"])

    # Word
    r = admin.get(f"/smlouvy/{cislo}/soubor.docx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    x = _docx_text(r.content)
    assert "SMLOUVA O DÍLO" in x.upper() and "Brno, Kounicova 1" in x and "XYZ" in x
    assert "{" not in x  # žádné nevyplněné zástupné znaky

    # podepsáno jen se souborem
    assert admin.post(f"/smlouvy/{cislo}/stav", data={"stav": "podepsana"}).status_code == 400
    r = admin.post(f"/smlouvy/{cislo}/stav", data={"stav": "podepsana", "podepsano": "2026-12-10"},
                   files={"soubor": ("podepsana.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert r.status_code == 200
    with db.spojeni() as conn:
        s4 = sm.detail(conn, cislo)
    assert s4["stav"] == "podepsana" and str(s4["podepsano"]) == "2026-12-10"
    assert admin.get(f"/smlouvy/{cislo}/soubor.podepsana").content == b"%PDF-1.4 test"
    # podepsanou už upravit nejde
    assert admin.post(f"/smlouvy/{cislo}", data=data).status_code in (400, 409)

    # dodatek
    r = admin.post("/smlouvy/nova", data={"druh": "dodatek", "nadrazena": cislo}, follow_redirects=False)
    assert r.status_code == 303
    dod = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    assert dod == f"{cislo}-D1"
    with db.spojeni() as conn:
        d1 = sm.detail(conn, dod)
    assert d1["druh"] == "dodatek" and d1["zakazka_id"] == s["zakazka_id"]
    assert cislo in _docx_text(admin.get(f"/smlouvy/{dod}/soubor.docx").content)


def test_prepnuti_konceptu_firma_osoba(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0901")
    r = admin.post("/smlouvy/nova", data={"druh": "kupni", "zakazka": cislo_z, "koncept": "osoba"}, follow_redirects=False)
    cislo = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    assert s["koncept"] == "osoba"
    jen_osoba = {p["kod"] for p in kn.PASAZE if "kupni" in p["druhy"] and p["pro"] == "osoba" and p["vychozi"]}
    jen_firma = {p["kod"] for p in kn.PASAZE if "kupni" in p["druhy"] and p["pro"] == "firma" and p["vychozi"]}
    assert jen_osoba and jen_firma
    ps = _pas(s)
    jen_osoba, jen_firma = jen_osoba & ps.keys(), jen_firma & ps.keys()
    assert jen_osoba and jen_firma
    assert all(ps[k]["zapnuto"] for k in jen_osoba)
    assert not any(ps[k]["zapnuto"] for k in jen_firma)
    zapnute = [k for k, v in ps.items() if v.get("zapnuto")]
    admin.post(f"/smlouvy/{cislo}", data={"zapnuto": zapnute, "koncept": "firma"})
    with db.spojeni() as conn:
        s2 = sm.detail(conn, cislo)
    assert s2["koncept"] == "firma"
    ps2 = _pas(s2)
    assert all(ps2[k]["zapnuto"] for k in jen_firma)
    assert not any(ps2[k]["zapnuto"] for k in jen_osoba)


def test_ramcova_smlouva_z_karty_firmy_a_knihovna(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    _zakazka(klient, technik, kod="OWF-26-0902")
    with db.spojeni() as conn:
        fid = conn.execute("SELECT zakaznik_id FROM poptavka LIMIT 1").fetchone()["zakaznik_id"]
    t = admin.get(f"/firmy/{fid}?tab=obchod").text
    assert "Nová rámcová smlouva" in t
    r = admin.post("/smlouvy/nova", data={"druh": "ramcova", "zakaznik_id": str(fid)}, follow_redirects=False)
    cislo = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    assert s["druh"] == "ramcova" and s["koncept"] == "firma" and s["zakazka_id"] is None
    assert cislo in admin.get(f"/firmy/{fid}?tab=obchod").text
    assert admin.get("/smlouvy").status_code == 200 and cislo in admin.get("/smlouvy").text

    # úprava knihovny pasáží se promítne do nových smluv, ne do starých
    kod = next(p["kod"] for p in kn.PASAZE if "ramcova" in p["druhy"] and p["vychozi"] and not p["povinna"] and not p["produkty"])
    assert admin.get("/smlouvy/pasaze?druh=ramcova").status_code == 200
    p = next(x for x in kn.PASAZE if x["kod"] == kod)
    admin.post("/smlouvy/pasaze/uloz", data={"kod": kod, "druhy": p["druhy"], "clanek": p["clanek"], "poradi": str(p["poradi"]),
                                             "nazev": p["nazev"], "text": "Nové znění z knihovny.", "pro": p["pro"],
                                             "vychozi": "1", "aktivni": "1", "druh_zpet": "ramcova"})
    r = admin.post("/smlouvy/nova", data={"druh": "ramcova", "zakaznik_id": str(fid)}, follow_redirects=False)
    nova = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    with db.spojeni() as conn:
        assert _pas(sm.detail(conn, nova))[kod]["text"] == "Nové znění z knihovny."
        assert _pas(sm.detail(conn, cislo))[kod]["text"] != "Nové znění z knihovny."
    admin.post("/smlouvy/pasaze/uloz", data={"kod": kod, "akce": "vychozi"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT text FROM smlouva_pasaz WHERE kod = %s", (kod,)).fetchone()["text"] == p["text"]


def test_prava_smluv(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0903")
    assert technik.post("/smlouvy/nova", data={"druh": "sod", "zakazka": cislo_z}).status_code == 403
    assert technik.get("/smlouvy").status_code == 200
    assert technik.post("/smlouvy/pasaze/uloz", data={"kod": "x", "akce": "vychozi"}).status_code == 403


@pytest.fixture
def maily(monkeypatch):
    odeslane = []
    monkeypatch.setattr(brany, "email_odesli", lambda m: odeslane.append(m))
    return odeslane


def test_dodaci_list_a_predavaci_protokol(klient, admin, technik, prijem_zapnuty, maily):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0904")
    r = technik.post("/protokoly/novy", data={"druh": "dodaci", "zakazka": cislo_z}, follow_redirects=False)
    assert r.status_code == 303
    cislo = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    assert cislo.startswith("DL-")
    t = technik.get(f"/protokoly/{cislo}").text
    assert "Dodací list" in t and "canvas" in t
    assert cislo in technik.get(f"/zakazky/{cislo_z}").text
    zaklad = {"datum": "2026-12-12T10:30", "misto": "Brno", "vysledek": "bez_vad", "predal_jmeno": "Jan Technik",
              "prevzal_jmeno": "", "email_klient": "klient@example.com",
              "pol_nazev": ["Krov – řezivo", "Spojovací materiál"], "pol_mnozstvi": ["1", "2"], "pol_mj": ["kpl", "bal"],
              "pol_poznamka": ["", ""], "pol_prevzato": ["1"]}
    # uložení s fotkou
    r = technik.post(f"/protokoly/{cislo}", data=zaklad, files={"fotky": ("a.jpg", _jpeg(), "image/jpeg")})
    assert r.status_code == 200
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM protokol WHERE cislo = %s", (cislo,)).fetchone()
        nf = conn.execute("SELECT count(*) AS n FROM protokol_foto WHERE protokol_id = %s", (p["id"],)).fetchone()["n"]
    assert nf == 1 and len(p["polozky"]) == 2 and p["polozky"][1]["prevzato"] and not p["polozky"][0]["prevzato"]
    # jiný soubor než fotka odmítnut
    assert technik.post(f"/protokoly/{cislo}", data=zaklad,
                        files={"fotky": ("x.pdf", b"%PDF", "application/pdf")}).status_code == 400
    # uzavřít bez podpisu nejde
    assert technik.post(f"/protokoly/{cislo}", data={**zaklad, "akce": "uzavrit"}).status_code == 400
    # podpis + jméno → podepsáno, PDF, e-mail, zakázka posunuta
    with db.spojeni() as conn:
        stav_pred = conn.execute("SELECT stav FROM zakazka WHERE cislo = %s", (cislo_z,)).fetchone()["stav"]
    r = technik.post(f"/protokoly/{cislo}", data={**zaklad, "prevzal_jmeno": "Petr Klient", "podpis_prevzal": _podpis(),
                                                   "podpis_predal": _podpis(), "akce": "uzavrit", "poslat": "1"})
    assert r.status_code == 200
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM protokol WHERE cislo = %s", (cislo,)).fetchone()
        z = conn.execute("SELECT stav FROM zakazka WHERE cislo = %s", (cislo_z,)).fetchone()
    assert p["stav"] == "podepsano" and bytes(p["pdf"])[:4] == b"%PDF" and p["odeslano"]
    assert len(maily) == 1 and maily[0]["To"] == "klient@example.com"
    assert any(part.get_filename() and part.get_filename().endswith(".pdf") for part in maily[0].iter_attachments())
    from app import zakazky as zk
    if stav_pred in zk.PORADI and zk.PORADI.index(stav_pred) < zk.PORADI.index("prevzato"):
        assert z["stav"] in ("prevzato", stav_pred)
    r = technik.get(f"/protokoly/{cislo}/pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    # podepsaný už nejde měnit
    assert technik.post(f"/protokoly/{cislo}", data=zaklad).status_code in (400, 409)

    # předávací protokol s vadami
    r = technik.post("/protokoly/novy", data={"druh": "predavaci", "zakazka": cislo_z}, follow_redirects=False)
    pp = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    assert pp.startswith("PP-")
    technik.post(f"/protokoly/{pp}", data={**zaklad, "vysledek": "drobne_vady", "vady": "Chybí krycí lišta.",
                                            "prevzal_jmeno": "Petr Klient", "podpis_prevzal": _podpis(),
                                            "akce": "uzavrit"})
    with db.spojeni() as conn:
        p2 = conn.execute("SELECT * FROM protokol WHERE cislo = %s", (pp,)).fetchone()
    assert p2["stav"] == "podepsano" and p2["vady"] == "Chybí krycí lišta."
    assert len(maily) == 1  # bez zaškrtnutí "poslat" se neposílá
    seznam = technik.get("/protokoly").text
    assert cislo in seznam and pp in seznam
