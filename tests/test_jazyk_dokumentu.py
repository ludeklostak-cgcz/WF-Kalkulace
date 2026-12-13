"""Jazyk tištěných dokumentů: Word po řádcích, PDF z reportlabu ve dvou průchodech, paměť překladů, volba u dokumentu."""
import io
import json
import re
import zipfile

import pytest

from app import ai, db, preklady, preklady_dok
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)

VOLANI = []


def falesny_claude(zadani):
    VOLANI.append(zadani)
    texty = json.loads(zadani[zadani.rindex("\n\n[") + 2:]) if "\n\n[" in zadani else []
    return json.dumps(["SK·" + t for t in texty], ensure_ascii=False)


@pytest.fixture
def claude(monkeypatch):
    VOLANI.clear()
    monkeypatch.setattr(preklady, "_claude", falesny_claude)
    monkeypatch.setattr(ai, "zapnuto", lambda: True)
    return VOLANI


def test_docx_po_radcich(admin, claude):
    from docx import Document
    d = Document()
    p = d.add_paragraph("Cenová nabídka")
    r = p.add_run()
    r.add_break()
    p.add_run("Platnost do: 31. 1. 2027")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "Položka"
    t.cell(0, 1).text = "150 000 Kč"
    b = io.BytesIO()
    d.save(b)
    vys = preklady_dok.prelozit_docx(b.getvalue(), "sk")
    xml = zipfile.ZipFile(io.BytesIO(vys)).read("word/document.xml").decode()
    assert "SK·Cenová nabídka" in xml and "SK·Platnost do: 31. 1. 2027" in xml and "SK·Položka" in xml
    assert "<w:br/>" in xml and "150 000 Kč</w:t>" in xml and "SK·150" not in xml   # čísla beze změny, zalomení zůstává
    pocet = len(claude)
    preklady_dok.prelozit_docx(b.getvalue(), "sk")                 # podruhé z paměti – bez Clauda
    assert len(claude) == pocet
    assert preklady_dok.prelozit_docx(b.getvalue(), "cs") == b.getvalue()


def test_pdf_kalkulace_a_nabidka_slovensky(klient, admin, technik, prijem_zapnuty, claude):  # noqa: F811
    from pypdf import PdfReader
    cislo = _poptavka_z_formulare(klient)
    r = admin.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf?jazyk=sk")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    text = "".join(s.extract_text() for s in PdfReader(io.BytesIO(r.content)).pages)
    assert "SK·" in text
    cz = "".join(s.extract_text() for s in PdfReader(io.BytesIO(admin.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf").content)).pages)
    assert "SK·" not in cz
    t = admin.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert 'id="jazyk-odkazy"' in t and "data-dokument" in t
    # nabídka: jazyk u dokumentu (předvyplněný podle uživatele), Word ve slovenštině
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    c = r.headers["location"].split("/")[2].split("?")[0]
    with db.spojeni() as conn:
        assert conn.execute("SELECT jazyk FROM nabidka WHERE cislo = %s", (c,)).fetchone()["jazyk"] == "cs"
    assert 'action="/nabidky/' + c + '/jazyk"' in admin.get(f"/nabidky/{c}").text
    admin.post(f"/nabidky/{c}/jazyk", data={"jazyk": "sk"})
    xml = zipfile.ZipFile(io.BytesIO(admin.get(f"/nabidky/{c}/soubor.docx").content)).read("word/document.xml").decode()
    assert "SK·CENOVÁ NABÍDKA" in xml or "SK·" in xml
    assert not re.findall(r"\{[^{}]{1,40}\}", re.sub(r"<[^>]+>", "", xml))
    assert admin.post(f"/nabidky/{c}/jazyk", data={"jazyk": "xx"}).status_code == 400


def test_excel_a_bez_clauda(admin, monkeypatch):
    """Bez Clauda dokument vznikne česky (nic nespadne)."""
    monkeypatch.setattr(ai, "zapnuto", lambda: False)
    from openpyxl import Workbook

    def vytvor():
        wb = Workbook()
        wb.active.append(["Položka", "Cena"])
        b = io.BytesIO()
        wb.save(b)
        return b.getvalue()
    data = preklady_dok.vyrob("sk", vytvor)
    from openpyxl import load_workbook
    assert load_workbook(io.BytesIO(data)).active["A1"].value == "Položka"


def test_excel_preklad(admin, claude):
    from openpyxl import Workbook, load_workbook

    def vytvor():
        wb = Workbook()
        wb.active.append(["Položka", "=SUM(A1:A2)", 12])
        b = io.BytesIO()
        wb.save(b)
        return b.getvalue()
    ws = load_workbook(io.BytesIO(preklady_dok.vyrob("sk", vytvor))).active
    assert ws["A1"].value == "SK·Položka" and ws["B1"].value == "=SUM(A1:A2)" and ws["C1"].value == 12


def test_protokol_a_smlouva_jazyk(klient, admin, technik, prijem_zapnuty, claude):  # noqa: F811
    from pypdf import PdfReader
    from test_faktury import _zakazka
    cislo_z, _ = _zakazka(klient, technik, kod="OWF-26-0905")
    r = technik.post("/protokoly/novy", data={"druh": "dodaci", "zakazka": cislo_z}, follow_redirects=False)
    c = r.headers["location"].split("/protokoly/")[1].split("?")[0]
    assert 'action="/protokoly/' + c + '/jazyk"' in technik.get(f"/protokoly/{c}").text
    technik.post(f"/protokoly/{c}/jazyk", data={"jazyk": "sk"})
    r = technik.get(f"/protokoly/{c}/pdf")
    assert r.status_code == 200 and "SK·" in "".join(s.extract_text() for s in PdfReader(io.BytesIO(r.content)).pages)
    # smlouva: volba jazyka a upozornění
    r = admin.post("/smlouvy/nova", data={"druh": "sod", "zakazka": cislo_z}, follow_redirects=False)
    s = r.headers["location"].split("/smlouvy/")[1].split("?")[0]
    admin.post(f"/smlouvy/{s}/jazyk", data={"jazyk": "sk"})
    assert "zkontrolovat advokátem" in admin.get(f"/smlouvy/{s}").text
    xml = zipfile.ZipFile(io.BytesIO(admin.get(f"/smlouvy/{s}/soubor.docx").content)).read("word/document.xml").decode()
    assert "SK·" in xml
