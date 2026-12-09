"""Claude – poptávka z e-mailu a analýza příloh. Volání API je nahrazené připravenou odpovědí."""
import psycopg
import pytest

from app import ai
from conftest import URL, prihlas

ODPOVED_EMAIL = {
    "zakaznik": {"typ": "osoba", "nazev": "Kopecký Petr", "email": "Petr.Kopecky@Example.cz", "telefon": "+420 777 111 222",
                 "adresa": "Praha 9", "ico": "123"},
    "produkt": "krov", "misto": "Praha 9 – Horní Počernice", "termin": "leden 2027",
    "popis": "Klient poptává krov rodinného domu (mansarda + dvě ploché střechy) podle PD.",
    "parametry": [
        {"klic": "tvar_strechy", "hodnota": "Mansardová", "jistota": 0.95, "zdroj": "pd"},
        {"klic": "delka_mm", "hodnota": "12720", "jistota": 0.9, "zdroj": "pd", "poznamka": "výkres D.1.1.2.13"},
        {"klic": "sirka_mm", "hodnota": "9250", "jistota": 0.9, "zdroj": "pd"},
        {"klic": "material", "hodnota": "Dubové trámy", "jistota": 0.5, "zdroj": "email"},     # neplatná volba
        {"klic": "neznamy", "hodnota": "x", "jistota": 1, "zdroj": "email"},                   # neznámý klíč
        {"klic": "r_izolace", "hodnota": "ano", "jistota": 0.8, "zdroj": "email"},
        {"klic": "krytina", "hodnota": "Pálená taška", "jistota": 0.9, "zdroj": "pd"},
        {"klic": "montazniku", "hodnota": "4", "jistota": 0.9, "zdroj": "email"},           # jen technik
    ],
    "casti_strechy": [
        {"nazev_casti": "Plochá střecha dvorní části", "tvar_strechy": "Plochá", "delka_mm": 6000, "sirka_mm": "4500",
         "krytina": "EPDM / plochá fólie", "jistota": 0.85, "zdroj": "pd", "poznamka": "řez B-B"},
        {"nazev_casti": "Garáž", "tvar_strechy": "Plochá", "jistota": 0.5, "zdroj": "email"},          # bez rozměrů
        {"nazev_casti": "Altán", "tvar_strechy": "Kopule", "delka_mm": 3000, "sirka_mm": 3000, "sklon_st": -5,
         "krytina": "Rákos", "jistota": 0.7, "zdroj": "foto"},                                          # neplatné volby
        {"nazev_casti": " ", "tvar_strechy": "Pultová", "jistota": 1, "zdroj": "pd"},                  # bez názvu
    ],
    "kusovnik": [{"prvek": "krokev", "prurez_mm": "120/220", "delka_m": 6.2, "ks": 30, "m3": 4.91}],
    "chybi": ["typ krytiny", "požadovaný rozsah izolace"],
    "poznamka": "PD obsahuje řezy a půdorys krovu; statika uvádí CLT u dvorní části.",
}


@pytest.fixture
def claude(monkeypatch):
    volani = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    def falesne(obsah):
        volani.append(obsah)
        return dict(ODPOVED_EMAIL), {"model": "claude-test", "vstup_tokenu": 1000, "vystup_tokenu": 200}
    monkeypatch.setattr(ai, "zavolej", falesne)
    return volani


@pytest.fixture
def obchodnik(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "petra@comfort-group.cz", "jmeno": "Petra Čejková",
                                          "role": ["obchodnik", "technik"]})
    k = novy_klient()
    prihlas(k, "petra@comfort-group.cz")
    return k


def test_bez_klice_hlasi_nenastaveno(obchodnik, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert "Claude zatím není nastavený" in obchodnik.get("/poptavky/z-emailu").text
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "Dobrý den"})
    assert r.status_code == 503


def test_poptavka_z_emailu(obchodnik, claude):
    pdf = b"%PDF-1.4 test"
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "Dobrý den, poptávám krov…"},
                       files=[("soubory", ("rez_A-A.pdf", pdf, "application/pdf"))], follow_redirects=False)
    assert r.status_code == 303
    obsah = claude[0]
    assert obsah[0]["text"] == "Soubor: rez_A-A.pdf" and obsah[1]["type"] == "document"
    assert "Dobrý den, poptávám krov" in obsah[-1]["text"] and "tvar_strechy" in obsah[-1]["text"]
    navrh = obchodnik.get(r.headers["location"]).text
    assert "Kopecký Petr" in navrh and "Mansardová" in navrh and "typ krytiny" in navrh
    assert "Dubové trámy" not in navrh and "neznamy" not in navrh          # neplatné hodnoty vyřazené
    assert "12720" in navrh and "90 %" in navrh
    adresa_navrhu = r.headers["location"]
    r = obchodnik.post(adresa_navrhu, data={
        "zakaznik_volba": "novy", "typ": "osoba", "nazev": "Kopecký Petr", "email": "petr.kopecky@example.cz",
        "telefon": "+420 777 111 222", "adresa": "Praha 9", "produkt": "krov", "misto": "Praha 9", "termin": "leden 2027",
        "popis": "Krov dle PD", "obchodnik": "petra@comfort-group.cz",
        "par": ["tvar_strechy", "delka_mm", "sirka_mm", "r_izolace"]}, follow_redirects=False)
    assert r.status_code == 303
    cislo = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    with psycopg.connect(URL) as c:
        pars = {k: (h, z, float(j)) for k, h, z, j in c.execute(
            "SELECT klic, hodnota, zdroj, jistota FROM poptavka_parametr").fetchall()}
        zdroj = c.execute("SELECT zdroj FROM poptavka").fetchone()[0]
    assert pars["tvar_strechy"] == ("Mansardová", "pd", 0.95)
    assert pars["r_izolace"] == ("1", "email", 0.8)
    assert zdroj == "email"
    detail = obchodnik.get(f"/poptavky/{cislo}").text
    assert "Claude: PD obsahuje řezy" in detail and "Chybí: typ krytiny" in detail and "Původní e-mail" in detail
    assert "projektová dokumentace" in detail                               # zdroj parametru
    # návrh nejde použít dvakrát
    assert obchodnik.post(adresa_navrhu, data={"zakaznik_volba": "novy", "produkt": "krov"}).status_code == 409


def test_z_emailu_najde_existujiciho_zakaznika(obchodnik, claude):
    obchodnik.post("/zakaznici/novy", data={"typ": "osoba", "nazev": "Kopecký Petr", "email": "petr.kopecky@example.cz"})
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "poptávka"}, follow_redirects=False)
    navrh = obchodnik.get(r.headers["location"]).text
    assert "Zákazník už pravděpodobně existuje" in navrh
    with psycopg.connect(URL) as c:
        zid = c.execute("SELECT id FROM zakaznik").fetchone()[0]
    obchodnik.post(r.headers["location"], data={"zakaznik_volba": str(zid), "produkt": "krov", "par": ["delka_mm"]})
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM zakaznik").fetchone()[0] == 1
        assert c.execute("SELECT zakaznik_id FROM poptavka").fetchone()[0] == zid


def test_prilohy_neprepisou_rucni_hodnoty(obchodnik, claude):
    r = obchodnik.post("/zakaznici/novy", data={"typ": "osoba", "nazev": "Test", "email": "t@example.cz"},
                       follow_redirects=False)
    zid = r.headers["location"].split("/zakaznici/")[1].split("?")[0]
    r = obchodnik.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "telefon"},
                       follow_redirects=False)
    cislo = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    obchodnik.post(f"/poptavky/{cislo}/parametry", data={"delka_mm": "17345", "tvar_strechy": "Valbová"})
    r = obchodnik.post(f"/poptavky/{cislo}/prilohy", files=[("soubory", ("krov.png", b"\x89PNG", "image/png"))],
                       data={"poznamka": "jen hlavní část"}, follow_redirects=False)
    assert r.status_code == 303
    assert "jen hlavní část" in claude[0][-1]["text"] and "delka_mm: 17345 (zdroj technik)" in claude[0][-1]["text"]
    navrh = obchodnik.get(r.headers["location"]).text
    assert "rozpor" in navrh and "Kusovník z PD" in navrh and "4,91" in navrh
    # ruční délka a tvar nejsou předvybrané, šířka ano
    assert 'value="delka_mm" checked' not in navrh and 'value="tvar_strechy" checked' not in navrh
    assert 'value="sirka_mm" checked' in navrh
    obchodnik.post(r.headers["location"], data={"par": ["sirka_mm", "r_izolace"]})
    with psycopg.connect(URL) as c:
        pars = dict(c.execute("SELECT klic, zdroj FROM poptavka_parametr").fetchall())
        hodnoty = dict(c.execute("SELECT klic, hodnota FROM poptavka_parametr").fetchall())
    assert hodnoty["delka_mm"] == "17345" and pars["delka_mm"] == "technik"
    assert pars["sirka_mm"] == "pd" and hodnoty["sirka_mm"] == "9250"
    assert "Kusovník z PD: 1 prvků, 4,91 m³" in obchodnik.get(f"/poptavky/{cislo}").text


def test_nepodporovany_soubor(obchodnik, claude):
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "x"},
                       files=[("soubory", ("vykres.dwg", b"AC1027", "application/octet-stream"))])
    assert r.status_code == 400 and "podporované jsou PDF" in r.text


def test_ai_doplneno_spusti_kontrolu():
    from app.engine import krov
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).parent / "data" / "krov_owf_26_0058.json").read_text(encoding="utf-8"))
    v = krov.spocitej({**d["vstupy"], "reziva_m3_pd": 0}, d["param"], d["cenik"], d["prace"], ai_doplneno=2)
    assert v["vystup"]["kontrola_nutna"] == 1 and "hodnoty doplněné z příloh" in v["vystup"]["kontrola_duvod"]


def test_zavolej_bez_vynuceneho_nastroje(monkeypatch):
    """Novější modely odmítají tool_choice „tool“ – volá se s „auto“ a případně se jednou připomene nástroj."""
    import types

    import anthropic

    volani = []

    class Zpravy:
        def create(self, **kw):
            volani.append(kw)
            usage = types.SimpleNamespace(input_tokens=10, output_tokens=5)
            if len(volani) == 1:
                obsah = [types.SimpleNamespace(type="text", text="Rozumím.")]
            else:
                obsah = [types.SimpleNamespace(type="tool_use", name=ai.NASTROJ["name"], input={"parametry": []})]
            return types.SimpleNamespace(content=obsah, usage=usage, model="claude-test")

    class Klient:
        def __init__(self, **kw):
            self.messages = Zpravy()

    monkeypatch.setattr(anthropic, "Anthropic", Klient)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    data, meta = ai.zavolej([{"type": "text", "text": "poptávka"}])
    assert data == {"parametry": []}
    assert meta == {"model": "claude-test", "vstup_tokenu": 20, "vystup_tokenu": 10}
    assert all(k["tool_choice"] == {"type": "auto"} for k in volani)
    assert len(volani) == 2 and volani[1]["messages"][-1]["role"] == "user"


def test_ocisteni_casti():
    casti = ai._ocisti({**ODPOVED_EMAIL, "parametry": []})["casti_strechy"]
    assert [c["hodnoty"]["nazev_casti"] for c in casti] == ["Plochá střecha dvorní části", "Garáž", "Altán"]
    assert casti[0]["hodnoty"] == {"nazev_casti": "Plochá střecha dvorní části", "tvar_strechy": "Plochá",
                                   "delka_mm": "6000", "sirka_mm": "4500", "krytina": "EPDM / plochá fólie"}
    assert casti[0]["uplna"] and not casti[1]["uplna"]
    assert casti[2]["hodnoty"] == {"nazev_casti": "Altán", "delka_mm": "3000", "sirka_mm": "3000"}


def test_z_emailu_navrhne_casti_strechy(obchodnik, claude):
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "krov dle PD"}, follow_redirects=False)
    assert "casti_strechy" in ai.NASTROJ["input_schema"]["properties"]
    assert "HLAVNÍ střechu" in ai.SYSTEM
    navrh = obchodnik.get(r.headers["location"]).text
    assert "Další části střechy" in navrh and "Plochá střecha dvorní části" in navrh and "chybí rozměry" in navrh
    assert 'name="cast" value="0" checked' in navrh and 'name="cast" value="1" checked' not in navrh
    r = obchodnik.post(r.headers["location"], data={
        "zakaznik_volba": "novy", "typ": "osoba", "nazev": "Kopecký Petr", "produkt": "krov",
        "par": ["tvar_strechy", "delka_mm", "sirka_mm"], "cast": ["0", "99", "x"]}, follow_redirects=False)
    cislo = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    with psycopg.connect(URL) as c:
        cast = {k: (h, z, None if j is None else float(j)) for k, h, z, j in c.execute(
            "SELECT klic, hodnota, zdroj, jistota FROM poptavka_parametr WHERE cast_strechy = 2").fetchall()}
        assert c.execute("SELECT count(DISTINCT cast_strechy) FROM poptavka_parametr").fetchone()[0] == 2
    assert cast["tvar_strechy"] == ("Plochá", "pd", 0.85) and cast["delka_mm"][0] == "6000"
    assert "krytina" not in cast and "sklon_st" not in cast    # krytinu klient nepoptává; bez sklonu hlavní střechy
    detail = obchodnik.get(f"/poptavky/{cislo}").text
    assert "Parametry části Plochá střecha dvorní části (Claude z e-mailu)" in detail


def test_prilohy_doplni_existujici_cast(obchodnik, claude):
    r = obchodnik.post("/zakaznici/novy", data={"typ": "osoba", "nazev": "Test", "email": "t@example.cz"},
                       follow_redirects=False)
    zid = r.headers["location"].split("/zakaznici/")[1].split("?")[0]
    r = obchodnik.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "telefon"},
                       follow_redirects=False)
    cislo = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    obchodnik.post(f"/poptavky/{cislo}/casti", data={"nazev": "plochá střecha DVORNÍ části"})
    obchodnik.post(f"/poptavky/{cislo}/casti/2", data={"nazev_casti": "plochá střecha DVORNÍ části",
                                                       "delka_mm": "6200"})
    r = obchodnik.post(f"/poptavky/{cislo}/prilohy", files=[("soubory", ("pd.pdf", b"%PDF", "application/pdf"))],
                       follow_redirects=False)
    assert "nazev_casti: plochá střecha DVORNÍ části" in claude[0][-1]["text"]
    navrh = obchodnik.get(r.headers["location"]).text
    assert "doplní část 2" in navrh and "nová část" in navrh
    r = obchodnik.post(r.headers["location"], data={"cast": ["0", "1"]}, follow_redirects=False)
    assert "a+2+%C4%8D%C3%A1st%C3%AD" in r.headers["location"]
    with psycopg.connect(URL) as c:
        cast2 = dict(c.execute("SELECT klic, hodnota FROM poptavka_parametr WHERE cast_strechy = 2").fetchall())
        zdroje2 = dict(c.execute("SELECT klic, zdroj FROM poptavka_parametr WHERE cast_strechy = 2").fetchall())
        garaz = dict(c.execute("SELECT klic, hodnota FROM poptavka_parametr WHERE cast_strechy = 3").fetchall())
    assert cast2["delka_mm"] == "6200" and zdroje2["delka_mm"] == "technik"      # ruční hodnota zůstala
    assert cast2["sirka_mm"] == "4500" and zdroje2["sirka_mm"] == "pd"
    assert garaz == {"nazev_casti": "Garáž", "tvar_strechy": "Plochá"}


def test_krytina_jen_kdyz_ji_klient_poptava(obchodnik, claude):
    navrh = ai._ocisti({**ODPOVED_EMAIL})
    assert "montazniku" not in [x["klic"] for x in navrh["parametry"]]       # počet montážníků určuje technik
    assert "montazniku" not in ai._popis_parametru() and "Vyplňuj jen to, co klient POPTÁVÁ" in ai.SYSTEM
    r = obchodnik.post("/poptavky/z-emailu", data={"text": "krov"}, follow_redirects=False)
    r = obchodnik.post(r.headers["location"], data={
        "zakaznik_volba": "novy", "typ": "osoba", "nazev": "Bez krytiny", "produkt": "krov",
        "par": ["tvar_strechy", "krytina"], "cast": ["0"]}, follow_redirects=False)
    cislo = r.headers["location"].split("/poptavky/")[1].split("?")[0]
    with psycopg.connect(URL) as c:
        klice = {k for (k,) in c.execute("SELECT klic FROM poptavka_parametr")}
    assert "krytina" not in klice and "tvar_strechy" in klice
    # klient krytinu poptává (r_krytina u poptávky) → z příloh se krytina převezme, i u části
    obchodnik.post(f"/poptavky/{cislo}/parametry", data={"r_krytina": "1", "r_krytina__zobrazeno": "1",
                                                        "tvar_strechy": "Mansardová"})
    r = obchodnik.post(f"/poptavky/{cislo}/prilohy", files=[("soubory", ("pd.pdf", b"%PDF", "application/pdf"))],
                       follow_redirects=False)
    obchodnik.post(r.headers["location"], data={"par": ["krytina"], "cast": ["0"]})
    with psycopg.connect(URL) as c:
        hodnoty = dict(c.execute("SELECT cast_strechy::text || klic, hodnota FROM poptavka_parametr").fetchall())
    assert hodnoty["1krytina"] == "Pálená taška" and hodnoty["2krytina"] == "EPDM / plochá fólie"
