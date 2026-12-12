"""Odolnost příjmu: výpadek ARES, map, Clauda, stažení přílohy, poškozená data – poptávka se nesmí ztratit."""
import json

from app import ai, db, mapy, prijem
from app import poptavky as pp
from tally_generator import odpoved
from test_prijem_formulare import posli, prostredi  # noqa: F401  (fixture)


def _poptavka(cislo):
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        historie = [r["text"] for r in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s",
                                                    (p["id"],))]
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
    return p, historie, z


def test_vypadek_ares_mapy_a_clauda(klient, prostredi, monkeypatch):  # noqa: F811
    import urllib.request

    def urlopen(*a, **k):
        raise TimeoutError("ARES neodpovídá")
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)       # skutečná funkce ares() s výpadkem sítě
    monkeypatch.setattr(pp, "ares", prostredi.puvodni_ares)
    monkeypatch.setattr(mapy, "_dotaz", lambda puvody, cil: (_ for _ in ()).throw(OSError("mapy nejdou")))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(ai, "zavolej", lambda obsah: (_ for _ in ()).throw(RuntimeError("Claude přetížen")))
    data, ocek = odpoved("pergola", 3, "plna", znalost="Ano, znám rozměry", typ="firma", soubory=1,
                         popis="Pergola k domu, prosím i okapy.")
    r = posli(klient, data)
    assert r.status_code == 200, r.text
    v = r.json()
    p, historie, z = _poptavka(v["cislo"])
    assert v["kalkulace"] and v["kalkulace"]["cena"] > 0                  # kalkulace i bez map a Clauda
    assert any(t.startswith("Výpočet vzdálenosti se nepodařil") for t in historie)
    assert any(t.startswith("Rozbor příloh Claudem se nepodařil") for t in historie)
    assert z["ico"] == ocek["ico"] and "DOPLNIT" not in z["nazev"].upper() and v["oznameni_html"]
    assert any("ověřte v ARES" in t or "bez ARES" in t for t in historie)


def test_priloha_nejde_stahnout(klient, prostredi, monkeypatch):  # noqa: F811
    monkeypatch.setattr(prijem, "_stahni", lambda url: (_ for _ in ()).throw(OSError("403 Forbidden")))
    data, _ = odpoved("carport", 4, "plna", soubory=2)
    v = posli(klient, data).json()
    p, historie, _ = _poptavka(v["cislo"])
    assert sum("se nepodařilo stáhnout" in t for t in historie) == 2, historie


def test_make_posle_data_jako_text_a_divne_vstupy(klient, prostredi):  # noqa: F811
    data, _ = odpoved("stoly", 5, "okraje")
    text = {"data": json.dumps(data["data"], ensure_ascii=False)}
    assert posli(klient, text).status_code == 200
    assert klient.post("/api/prijem/tally", content=b"{nejson", headers={"x-wfk-token": "k"}).status_code == 400
    assert posli(klient, {"data": {"formId": "x"}}).status_code == 400
    neznamy = odpoved("dvere", 6, "plna")[0]
    neznamy["data"]["formId"] = "NOVY01"                                   # nový formulář – produkt z pole „produkt“
    v = posli(klient, neznamy).json()
    assert v["produkt"] == "dvere"
    neznamy["data"]["responseId"] += "-b"
    neznamy["data"]["fields"] = [f for f in neznamy["data"]["fields"] if f["label"] != "produkt"]
    assert posli(klient, neznamy).status_code == 400                     # bez produktu nejde určit výrobek


def test_email_velkymi_pismeny_a_stejna_osoba(klient, prostredi):  # noqa: F811
    a, oa = odpoved("postele", 8, "plna", typ="osoba")
    b, _ = odpoved("schodiste", 8, "plna", typ="osoba")
    for f in b["data"]["fields"]:
        if f["label"] == "Email":
            f["value"] = " " + oa["email"].upper() + " "
    va, vb = posli(klient, a).json(), posli(klient, b).json()
    assert _poptavka(va["cislo"])[2]["id"] == _poptavka(vb["cislo"])[2]["id"]   # stejný klient, dvě poptávky
