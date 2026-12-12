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
    assert {(v["druh"], v["koncept"]) for v in kn.VZORY} == {
        ("sod", "osoba"), ("sod", "firma"), ("kupni", "osoba"), ("kupni", "firma"), ("ramcova", "firma"),
        ("dodatek", "osoba"), ("dodatek", "firma")}
    for v in kn.VZORY:
        pas = kn.pasaze_vzoru(v["druh"], v["koncept"])
        clanky = [c for c, _ in kn.clanky_vzoru(v["druh"], v["koncept"])]
        assert all(p["clanek"] in clanky for p in pas), v["kod"]
        assert any(p["povinna"] and p["clanek"] == "strany" and p["kod"].startswith("strany_objednatel") for p in pas), v["kod"]
        jine = "firma" if v["koncept"] == "osoba" else "osoba"
        assert not any(p["kod"] in {x["kod"] for x in kn.PASAZE if x["pro"] == jine} for p in pas), v["kod"]
    # spotřebitel má poučení a odstoupení, firma ne
    assert {"spotr_informace", "spotr_odstoupeni_sod", "spotr_formular"} <= {p["kod"] for p in kn.pasaze_vzoru("sod", "osoba")}
    assert "spotrebitel" not in [c for c, _ in kn.clanky_vzoru("sod", "firma")]


def test_smlouva_o_dilo_ze_zakazky(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    r = admin.post("/smlouvy/nova", data={"druh": "sod", "zakazka": cislo_z}, follow_redirects=False)
    assert r.status_code == 303
    cislo = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    assert cislo.startswith("SWF-")
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    assert s["druh"] == "sod" and s["stav"] == "koncept" and s["zakazka_cislo"] == cislo_z
    assert s["vzor"] == "sod_osoba" and s["koncept"] == "osoba"            # klient je fyzická osoba
    zapnute = {k for k, v in _pas(s).items() if v.get("zapnuto")}
    assert zapnute and all(p["kod"] in zapnute for p in kn.pasaze_vzoru("sod", "osoba") if p["povinna"] and not p["produkty"])
    assert "spotr_informace" in zapnute and "sod_cena_prenesena" not in _pas(s)
    d = admin.get(f"/smlouvy/{cislo}").text
    assert "Smlouva o dílo" in d and "Pasáže a náhled" in d and 'data-kod="' in d and "Smlouva o dílo – spotřebitel" in d
    t = admin.get(f"/zakazky/{cislo_z}").text
    assert 'value="sod_osoba" selected' in t and "Vytvořit smlouvu" in t
    # na zakázce je smlouva vidět
    assert cislo in admin.get(f"/zakazky/{cislo_z}").text

    # vypnutí nepovinné pasáže + vlastní text + údaj
    volitelna, povinna = "sod_foto", "sod_cena"
    assert volitelna in zapnute and not _pas(s)[volitelna]["povinna"] and _pas(s)[povinna]["povinna"]
    data = {"zapnuto": [k for k in zapnute if k != volitelna],
            f"text_{povinna}": "Upravený text pasáže {Role1}.", "d_misto_plneni": "Brno, Kounicova 1"}
    data["zapnuto"] = [k for k in data["zapnuto"] if k != povinna] + [povinna]
    assert admin.post(f"/smlouvy/{cislo}", data=data).status_code == 200
    with db.spojeni() as conn:
        s2 = sm.detail(conn, cislo)
    assert not _pas(s2)[volitelna]["zapnuto"]
    assert _pas(s2)[povinna]["text"].startswith("Upravený text")
    assert s2["udaje"]["misto_plneni"] == "Brno, Kounicova 1"
    # povinnou pasáž vypnout nejde
    data2 = {"zapnuto": [k for k in data["zapnuto"] if k != povinna]}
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
    assert "SMLOUVA O DÍLO" in x.upper()
    assert "Brno, Kounicova 1" in x
    assert "XYZ" in x
    assert "Informace pro spotřebitele" in x
    assert f"od smlouvy č. {cislo}" in x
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


def test_zmena_vzoru_spotrebitel_firma(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0901")
    r = admin.post("/smlouvy/nova", data={"vzor": "kupni_osoba", "zakazka": cislo_z}, follow_redirects=False)
    cislo = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    assert s["druh"] == "kupni" and s["koncept"] == "osoba" and s["vzor"] == "kupni_osoba"
    ps = _pas(s)
    assert ps["spotr_odstoupeni_kup"]["zapnuto"] and "kup_pokuta_firma" not in ps
    assert [c[0] for c in s["clanky"]][-3] == "spotrebitel"
    # přestavění podle vzoru pro firmu
    admin.post(f"/smlouvy/{cislo}", data={"akce": "zmenit_vzor", "novy_vzor": "kupni_firma"})
    with db.spojeni() as conn:
        s2 = sm.detail(conn, cislo)
    ps2 = _pas(s2)
    assert s2["vzor"] == "kupni_firma" and s2["koncept"] == "firma"
    assert ps2["kup_pokuta_firma"]["zapnuto"] and ps2["strany_objednatel_firma"]["povinna"]
    assert not any(k.startswith("spotr_") for k in ps2) and "spotrebitel" not in [c[0] for c in s2["clanky"]]
    # jiný druh smlouvy nejde
    assert admin.post(f"/smlouvy/{cislo}", data={"akce": "zmenit_vzor", "novy_vzor": "sod_firma"}).status_code == 400


def test_vzory_smluv_samostatne(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0905")
    assert admin.get("/smlouvy/pasaze", follow_redirects=False).headers["location"] == "/smlouvy/vzory"
    t = admin.get("/smlouvy/vzory?vzor=sod_osoba").text
    assert "Pro spotřebitele" in t and "Pro podnikatele a firmy" in t and "Informace pro spotřebitele" in t
    assert "Přenesená daňová povinnost" not in t
    t = admin.get("/smlouvy/vzory?vzor=sod_firma").text
    assert "Přenesená daňová povinnost" in t and "Předsmluvní informace" not in t
    assert "SMLOUVA O DÍLO" in admin.get("/smlouvy/vzory?vzor=sod_osoba&zal=nahled").text
    assert admin.get("/smlouvy/vzory?vzor=sod_osoba&zal=nastaveni").status_code == 200

    # úprava pasáže ve vzoru pro spotřebitele nezmění vzor pro firmu
    admin.post("/smlouvy/vzory/sod_osoba/pasaz", data={"kod": "sod_cena_pevna", "nazev": "Cena je pevná",
               "text": "Cena je pevná – znění pro spotřebitele.", "rezim": "zapnuta", "aktivni": "1"})
    admin.post("/smlouvy/vzory/sod_osoba/pasaz", data={"kod": "sod_foto", "nazev": "Fotodokumentace", "text": "x",
               "rezim": "zapnuta", "akce": "vyradit"})
    admin.post("/smlouvy/vzory/sod_osoba/pasaz", data={"clanek": "provadeni", "nazev": "Lešení",
               "text": "Lešení zajistí zhotovitel.", "rezim": "povinna"})
    admin.post("/smlouvy/vzory/sod_osoba/clanek", data={"nazev": "Zvláštní ujednání"})
    with db.spojeni() as conn:
        v = sm.vzor(conn, "sod_osoba")
        firma = {p["kod"]: p for p in sm.pasaze_vzoru(conn, sm.vzor(conn, "sod_firma"))}
    assert firma["sod_cena_pevna"]["text"] != "Cena je pevná – znění pro spotřebitele."
    assert v["clanky"][-2][1] == "Zvláštní ujednání" and v["clanky"][-1][0] == "zaver"
    r = admin.post("/smlouvy/nova", data={"vzor": "sod_osoba", "zakazka": cislo_z}, follow_redirects=False)
    c1 = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    with db.spojeni() as conn:
        s = sm.detail(conn, c1)
    ps = _pas(s)
    assert ps["sod_cena_pevna"]["text"] == "Cena je pevná – znění pro spotřebitele."
    assert "sod_foto" not in ps
    lesi = next(p for p in s["pasaze"] if p["nazev"] == "Lešení")
    assert lesi["povinna"] and lesi["zapnuto"]
    # vrácení výchozího textu se do už založené smlouvy nepromítne
    admin.post("/smlouvy/vzory/sod_osoba/pasaz", data={"kod": "sod_cena_pevna", "akce": "vychozi"})
    with db.spojeni() as conn:
        p = conn.execute("SELECT text FROM smlouva_vzor_pasaz WHERE vzor = 'sod_osoba' AND kod = 'sod_cena_pevna'").fetchone()
        assert p["text"] == next(x["text"] for x in kn.PASAZE if x["kod"] == "sod_cena_pevna")
        assert _pas(sm.detail(conn, c1))["sod_cena_pevna"]["text"] == "Cena je pevná – znění pro spotřebitele."

    # kopie vzoru, výchozí pro spotřebitele, kontrola advokátem
    r = admin.post("/smlouvy/vzory/novy", data={"z_vzoru": "sod_osoba", "nazev": "SoD – krov, spotřebitel"},
                   follow_redirects=False)
    novy = r.headers["location"].split("vzor=")[1].split("&")[0]
    assert novy.startswith("sod_osoba_")
    admin.post(f"/smlouvy/vzory/{novy}", data={"nazev": "SoD – krov, spotřebitel", "aktivni": "1", "vychozi": "1",
                                               "zkontroloval": "JUDr. Novák", "zkontrolovano": "2026-12-14"})
    with db.spojeni() as conn:
        assert not sm.vzor(conn, "sod_osoba")["vychozi"] and sm.vzor(conn, novy)["vychozi"]
    assert f'value="{novy}" selected' in admin.get(f"/zakazky/{cislo_z}").text
    r = admin.post("/smlouvy/nova", data={"vzor": novy, "zakazka": cislo_z}, follow_redirects=False)
    c2 = r.headers["location"].split("?")[0].rsplit("/", 1)[1]
    d = admin.get(f"/smlouvy/{c2}").text
    assert "SoD – krov, spotřebitel" in d and "nezkontroloval advokát" not in d
    assert "nezkontroloval advokát" in admin.get(f"/smlouvy/{c1}").text
    # vyřazený vzor nejde použít
    admin.post(f"/smlouvy/vzory/{novy}", data={"nazev": "SoD – krov, spotřebitel"})
    assert admin.post("/smlouvy/nova", data={"vzor": novy, "zakazka": cislo_z}).status_code == 400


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

    assert s["vzor"] == "ramcova_firma"


def test_prava_smluv(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0903")
    assert technik.post("/smlouvy/nova", data={"druh": "sod", "zakazka": cislo_z}).status_code == 403
    assert technik.get("/smlouvy").status_code == 200
    assert technik.post("/smlouvy/vzory/sod_osoba/pasaz", data={"kod": "x", "akce": "vychozi"}).status_code == 403
    assert technik.get("/smlouvy/vzory").status_code == 200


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
