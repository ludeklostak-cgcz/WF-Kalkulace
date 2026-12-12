"""Přílohy smluv (vzor i smlouva, s Claudem), VOP a Zásady ochrany osobních údajů."""
import io
import zipfile

import pytest

from app import db, pravni, smlouvy as sm
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_faktury import _zakazka
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def _text(data):
    import re
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return re.sub(r"<[^>]+>", "", z.read("word/document.xml").decode())


def _cislo(r):
    return r.headers["location"].split("?")[0].rsplit("/", 1)[1]


@pytest.fixture
def claude(monkeypatch):
    zadani = []

    def falesny(z):
        zadani.append(z)
        return "# Mezititulek od Clauda\nOdstavec napsaný Claudem.\n- první bod\n- druhý bod"
    monkeypatch.setattr(pravni, "claude_text", falesny)
    return zadani


def test_prilohy_vzoru_a_smlouvy(klient, admin, technik, prijem_zapnuty, claude):  # noqa: F811
    with db.spojeni() as conn:
        osoba = {p["kod"]: p for p in sm.prilohy_vzoru(conn, (sm.vzor(conn, "sod_osoba"))["kod"])}
        firma = {p["kod"] for p in sm.prilohy_vzoru(conn, "sod_firma")}
    assert {"nabidka", "formular_odstoupeni", "pripravenost"} <= osoba.keys() and "formular_odstoupeni" not in firma
    assert osoba["nabidka"]["typ"] == "nabidka" and not osoba["pripravenost"]["vychozi"]

    # nová příloha ve vzoru – text napíše Claude podle zadání
    t = admin.get("/smlouvy/vzory?vzor=sod_osoba&zal=prilohy").text
    assert "Vzorový formulář pro odstoupení" in t and "Nová příloha" in t
    r = admin.post("/smlouvy/vzory/sod_osoba/priloha", data={"nazev": "Technická specifikace krovu",
                   "zadani": "druh dřeva, impregnace, spojovací prvky", "ai": "1", "vychozi": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "zal=prilohy" in r.headers["location"]
    assert "druh dřeva, impregnace" in claude[-1] and "Smlouva o dílo – spotřebitel" in claude[-1]
    with db.spojeni() as conn:
        spec = next(p for p in sm.prilohy_vzoru(conn, "sod_osoba") if p["nazev"] == "Technická specifikace krovu")
    assert spec["text"].startswith("# Mezititulek od Clauda") and spec["vlastni"]
    # ruční úprava a úprava s Claudem
    admin.post("/smlouvy/vzory/sod_osoba/priloha", data={"kod": spec["kod"], "nazev": spec["nazev"], "zadani": spec["zadani"],
               "text": "Ruční text {predmet}.", "vychozi": "1", "aktivni": "1"})
    admin.post("/smlouvy/vzory/sod_osoba/priloha", data={"kod": spec["kod"], "nazev": spec["nazev"], "zadani": spec["zadani"],
               "text": "Ruční text {predmet}.", "vychozi": "1", "aktivni": "1", "akce": "ai", "pokyn": "doplň tolerance"})
    assert "doplň tolerance" in claude[-1] and "Ruční text {predmet}." in claude[-1]
    # firemní vzor nezměněn
    with db.spojeni() as conn:
        assert not any(p["nazev"] == "Technická specifikace krovu" for p in sm.prilohy_vzoru(conn, "sod_firma"))

    # smlouva ze zakázky převezme přílohy
    cz, _ = _zakazka(klient, technik)
    c = _cislo(admin.post("/smlouvy/nova", data={"vzor": "sod_osoba", "zakazka": cz}, follow_redirects=False))
    with db.spojeni() as conn:
        s = sm.detail(conn, c)
    pr = {p["kod"]: p for p in s["prilohy"]}
    assert not pr["nabidka"]["zapnuto"]            # zakázka v testu nemá nabídku → příloha s nabídkou je vypnutá
    assert pr["formular_odstoupeni"]["zapnuto"] and not pr["pripravenost"]["zapnuto"]
    assert pr[spec["kod"]]["zapnuto"] and pr[spec["kod"]]["text"].startswith("# Mezititulek")
    d = admin.get(f"/smlouvy/{c}").text
    assert "Přílohy" in d and "Příloha č. 1" in d and "Oznámení o odstoupení" in d and "nemá navázanou nabídku" in d
    zap0 = [k for k, p in pr.items() if p["zapnuto"]] + ["nabidka"]
    admin.post(f"/smlouvy/{c}", data={"prilohy_formular": "1", "priloha_zap": zap0,
                                      "zapnuto": [p["kod"] for p in s["pasaze"] if p["zapnuto"]]})
    with db.spojeni() as conn:
        s = sm.detail(conn, c)
    pr = {p["kod"]: p for p in s["prilohy"]}
    x = _text(admin.get(f"/smlouvy/{c}/soubor.docx").content)
    assert "Příloha č. 1 – Cenová nabídka č." in x and "Příloha č. 2 – Vzorový formulář pro odstoupení od smlouvy" in x
    assert "Příloha č. 3 – Technická specifikace krovu" in x and f"od smlouvy č. {c}" in x and sm.ZNACKA_NABIDKY in x

    # úprava příloh ve smlouvě: vypnout formulář, zapnout připravenost, Claude upraví specifikaci, nová příloha
    zap = [k for k, p in pr.items() if p["zapnuto"] and k != "formular_odstoupeni"] + ["pripravenost"]
    zaklad = {"prilohy_formular": "1", "priloha_zap": zap, "zapnuto": [p["kod"] for p in s["pasaze"] if p["zapnuto"]]}
    admin.post(f"/smlouvy/{c}", data={**zaklad, f"ptext_{spec['kod']}": "Upraveno ručně."})
    with db.spojeni() as conn:
        pr2 = {p["kod"]: p for p in sm.detail(conn, c)["prilohy"]}
    assert not pr2["formular_odstoupeni"]["zapnuto"] and pr2["pripravenost"]["zapnuto"]
    assert pr2[spec["kod"]]["text"] == "Upraveno ručně." and pr2[spec["kod"]]["upraveno"]
    admin.post(f"/smlouvy/{c}", data={**zaklad, "akce": "priloha_ai", "pkod": spec["kod"],
                                      f"pokyn_{spec['kod']}": "podle položek zakázky"})
    assert "podle položek zakázky" in claude[-1] and "predmet:" in claude[-1] and c in claude[-1]
    admin.post(f"/smlouvy/{c}", data={**zaklad, "akce": "priloha_nova", "nova_p_nazev": "Harmonogram",
                                      "nova_p_zadani": "termíny prací", "nova_p_ai": "1"})
    with db.spojeni() as conn:
        s3 = sm.detail(conn, c)
    h = next(p for p in s3["prilohy"] if p["nazev"] == "Harmonogram")
    assert h["zapnuto"] and h["text"].startswith("# Mezititulek") and "termíny prací" in claude[-1]
    x = _text(admin.get(f"/smlouvy/{c}/soubor.docx").content)
    assert "Vzorový formulář pro odstoupení" not in x and "Harmonogram" in x and "Stavební připravenost" in x


def test_vlozeni_nabidky_do_pdf():
    from reportlab.pdfgen import canvas

    def pdf(stranky):
        b = io.BytesIO()
        c = canvas.Canvas(b)
        for t in stranky:
            c.drawString(72, 720, t)
            c.showPage()
        c.save()
        return b.getvalue()
    from pypdf import PdfReader
    vysl = sm.vloz_nabidku_do_pdf(pdf(["smlouva", "podpisy", "Priloha 1 " + sm.ZNACKA_NABIDKY, "Priloha 2"]),
                                  pdf(["nabidka 1", "nabidka 2"]))
    texty = [p.extract_text() for p in PdfReader(io.BytesIO(vysl)).pages]
    assert len(texty) == 6 and "nabidka 1" in texty[3] and "nabidka 2" in texty[4] and "Priloha 2" in texty[5]


def test_vop_a_gdpr(klient, admin, technik, prijem_zapnuty, claude):  # noqa: F811
    t = admin.get("/smlouvy/dokumenty").text
    assert "Všeobecné obchodní podmínky" in t and "Zvláštní ustanovení pro spotřebitele" in t
    assert "Zvláštní ustanovení pro podnikatele" in t and "adresa na webu chybí" in t
    assert "Zásady ochrany osobních údajů" in admin.get("/smlouvy/dokumenty?d=gdpr").text
    assert "Úřadu pro ochranu osobních údajů" in admin.get("/smlouvy/dokumenty?d=gdpr&zal=nahled").text
    # úprava článku, Claude, nový článek, posun
    admin.post("/smlouvy/dokumenty/vop/clanek", data={"clanek": "drevo", "nazev": "Vlastnosti dřeva",
               "text": "Dřevo pracuje.", "pro": "vse"})
    admin.post("/smlouvy/dokumenty/vop/clanek", data={"clanek": "drevo", "nazev": "Vlastnosti dřeva",
               "text": "Dřevo pracuje.", "pro": "vse", "akce": "ai", "pokyn": "doplň údržbu"})
    assert "doplň údržbu" in claude[-1] and "Dřevo pracuje." in claude[-1]
    admin.post("/smlouvy/dokumenty/vop/clanek", data={"akce": "novy", "nazev": "Doprava a vykládka",
               "zadani": "jeřáb, příjezd", "ai": "1"})
    admin.post("/smlouvy/dokumenty/vop/clanek", data={"clanek": "zaver", "akce": "nahoru"})
    with db.spojeni() as conn:
        d = pravni.dokument(conn, "vop")
    kody = [c["kod"] for c in d["clanky"]]
    drevo = next(c for c in d["clanky"] if c["kod"] == "drevo")
    assert drevo["text"].startswith("# Mezititulek")
    assert kody[-1] != "zaver" and any(c["nazev"] == "Doprava a vykládka" for c in d["clanky"])
    # vydání verzí a adresy na webu → nová smlouva na ně odkazuje
    admin.post("/smlouvy/dokumenty/gdpr/nastaveni", data={"url": "www.wood-forte.eu/ochrana-osobnich-udaju"})
    r = admin.post("/smlouvy/dokumenty/vop/nastaveni", data={"akce": "vydat", "verze": "2027/1", "platnost_od": "2027-01-01",
                                                             "url": "www.wood-forte.eu/vop"}, follow_redirects=False)
    assert r.status_code == 303
    t = admin.get("/smlouvy/dokumenty?d=vop&zal=verze").text
    assert "2027/1" in t and "platná" in t
    with db.spojeni() as conn:
        vid = pravni.verze(conn, "vop")[0]["id"]
    h = admin.get(f"/smlouvy/dokumenty/vop/soubor.html?verze={vid}")
    assert h.status_code == 200 and "<!DOCTYPE html>" in h.text and "verze 2027/1" in h.text and "www.wood-forte.eu/vop" in h.text
    x = _text(admin.get("/smlouvy/dokumenty/vop/soubor.docx").content)
    assert "VŠEOBECNÉ OBCHODNÍ PODMÍNKY" in x and "Comfort group" in x
    cz, _ = _zakazka(klient, technik)
    c = _cislo(admin.post("/smlouvy/nova", data={"vzor": "kupni_firma", "zakazka": cz}, follow_redirects=False))
    x = _text(admin.get(f"/smlouvy/{c}/soubor.docx").content)
    assert "ve znění 2027/1 účinném od 1. 1. 2027, zveřejněnými na www.wood-forte.eu/vop" in x
    assert "Zásadách ochrany osobních údajů zveřejněných na www.wood-forte.eu/ochrana-osobnich-udaju" in x
    # práva
    assert technik.get("/smlouvy/dokumenty").status_code == 200
    assert technik.post("/smlouvy/dokumenty/vop/clanek", data={"clanek": "drevo", "text": "x"}).status_code == 403
    assert technik.post("/smlouvy/vzory/sod_osoba/priloha", data={"nazev": "x"}).status_code == 403
