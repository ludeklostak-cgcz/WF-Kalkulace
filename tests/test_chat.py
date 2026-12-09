"""Chat s Claudem u poptávky: kontext, návrhy změn, oprávnění, provedení. Volání API je nahrazené."""
import json

import psycopg
import pytest

from app import chat
from conftest import URL, prihlas
from test_kalkulace import PRIPAD, cenik_krovu, formular_parametru, obchodnik, poptavka_krovu, technik  # noqa: F401

FETCH = {"X-WFK-Fetch": "1"}


@pytest.fixture
def claude(monkeypatch):
    """Nahradí API: vrací předem nastavenou odpověď, zaznamená systémový prompt a zprávy."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    stav = {"odpoved": ("Rozumím.", []), "volani": []}

    def falesne(system, zpravy):
        stav["volani"].append((system, zpravy))
        text, zmeny = stav["odpoved"]
        return text, zmeny, {"model": "claude-test", "vstup_tokenu": 100, "vystup_tokenu": 20}
    monkeypatch.setattr(chat, "zavolej", falesne)
    return stav


@pytest.fixture
def poptavka(cenik_krovu, technik):  # noqa: F811
    cislo = poptavka_krovu(technik)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(PRIPAD["vstupy"]))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    return cislo


def navrhy():
    with psycopg.connect(URL) as c:
        return c.execute("SELECT id, navrhy FROM chat_zprava WHERE role = 'claude' ORDER BY id DESC").fetchone()


def test_dotaz_a_kontext(poptavka, technik, claude):  # noqa: F811
    cislo = poptavka
    claude["odpoved"] = ("Montáž krovu vychází z plochy střechy.", [])
    r = technik.post(f"/poptavky/{cislo}/chat", data={"text": "Proč je montáž drahá?", "verze": "1"}, headers=FETCH)
    assert r.status_code == 200 and "Montáž krovu vychází z plochy" in r.text and "Proč je montáž drahá?" in r.text
    system, zpravy = claude["volani"][0]
    data = json.loads(system.split("DATA POPTÁVKY (JSON):\n")[1])
    assert data["poptavka"]["cislo"] == cislo
    assert data["kalkulace_v_kontextu"]["verze"] == 1 and data["kalkulace_v_kontextu"]["lze_upravit"]
    assert any(r["kod"] == "A04" for r in data["kalkulace_v_kontextu"]["radky"])
    assert data["hlavni_strecha_parametry"]["tvar_strechy"]["hodnota"] == "Valbová"
    assert "tvar_strechy" in system                                       # povolené parametry
    assert zpravy == [{"role": "user", "content": "[Pavel Technik] Proč je montáž drahá?"}]
    # druhý dotaz nese historii se střídáním rolí
    technik.post(f"/poptavky/{cislo}/chat", data={"text": "A doprava?"}, headers=FETCH)
    _, zpravy = claude["volani"][1]
    assert [z["role"] for z in zpravy] == ["user", "assistant", "user"]
    # panel na stránkách
    assert 'id="chat-panel"' in technik.get(f"/poptavky/{cislo}").text
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert 'data-verze="1"' in t and "Montáž krovu vychází" in t


def test_navrhy_a_provedeni(poptavka, technik, obchodnik, claude):  # noqa: F811
    cislo = poptavka
    claude["odpoved"] = ("Navrhuji vypnout hambalky a upravit parametry.", [
        {"druh": "korekce", "kod": "A04", "zahrnout": False, "duvod": "klient nechce hambalky"},
        {"druh": "parametr", "klic": "sklon_st", "hodnota": "45"},
        {"druh": "koeficient", "sekce": "H", "hodnota": 1.4},
        {"druh": "parametr", "klic": "neexistuje", "hodnota": "x"},
        {"druh": "korekce", "kod": "Z99", "cena": 1},
        {"druh": "cast", "hodnoty": {"nazev_casti": "Garáž", "tvar_strechy": "Plochá", "delka_mm": 6000,
                                     "sirka_mm": 4000}},
    ])
    r = obchodnik.post(f"/poptavky/{cislo}/chat", data={"text": "klient nechce hambalky", "verze": "1"},
                       headers=FETCH)
    assert "Provést" in r.text and "Některé návrhy nešly použít" in r.text and "Z99" in r.text
    zid, n = navrhy()
    assert [x["druh"] for x in n] == ["korekce", "parametr", "koeficient", "cast"]
    assert n[0]["popis"].startswith("V1 · A04") and "vypnout" in n[0]["popis"]
    assert n[1]["popis"] == "Sklon střechy: 50 → 45"
    # obchodník korekci provést nesmí (vidí jen informaci), parametr ano
    assert "Provést může technik" in r.text
    assert obchodnik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/0", data={"akce": "provest"},
                          headers=FETCH).status_code == 403
    r = technik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/0", data={"akce": "provest"}, headers=FETCH)
    assert r.status_code == 200 and r.json()["obnovit"] and "A04" in r.json()["zprava"]
    with psycopg.connect(URL) as c:
        korekce = c.execute("SELECT korekce FROM kalkulace WHERE verze = 1").fetchone()[0]
    assert korekce["A04"] == {"vypnuto": True, "duvod": "klient nechce hambalky"}
    assert technik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/0", data={"akce": "provest"},
                        headers=FETCH).status_code == 409
    # parametr provede obchodník → uloží se a poslední verze se přepočítá
    r = obchodnik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/1", data={"akce": "provest"}, headers=FETCH)
    assert "kalkulace V1 přepočtena" in r.json()["zprava"]
    with psycopg.connect(URL) as c:
        sklon, zdroj = c.execute("SELECT hodnota, zdroj FROM poptavka_parametr WHERE klic = 'sklon_st'").fetchone()
        vstup = c.execute("SELECT vstupy FROM kalkulace WHERE verze = 1").fetchone()[0]["sklon_st"]
    assert (sklon, zdroj, vstup) == ("45", "technik", 45.0)
    # zamítnutí koeficientu, přidání části
    r = technik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/2", data={"akce": "zamitnout"}, headers=FETCH)
    assert not r.json()["obnovit"]
    technik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/3", data={"akce": "provest"}, headers=FETCH)
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT count(*) FROM poptavka_parametr WHERE cast_strechy = 2").fetchone()[0] == 4
        koef = c.execute("SELECT koeficienty FROM kalkulace WHERE verze = 1").fetchone()[0]
    assert "H" not in koef
    _, n = navrhy()
    assert [x["stav"] for x in n] == ["provedeno", "provedeno", "zamitnuto", "provedeno"]
    detail = technik.get(f"/poptavky/{cislo}").text
    assert "Chat s Claudem – provedeno: V1 · A04" in detail and "Parametry (chat s Claudem)" in detail
    # stav návrhů jde Claudovi v historii
    technik.post(f"/poptavky/{cislo}/chat", data={"text": "díky"}, headers=FETCH)
    assert "[provedeno]" in claude["volani"][-1][1][1]["content"]


def test_schvalena_verze_nejde_menit(poptavka, technik, claude):  # noqa: F811
    cislo = poptavka
    claude["odpoved"] = ("", [{"druh": "korekce", "kod": "A01", "cena": 17000}])
    technik.post(f"/poptavky/{cislo}/chat", data={"text": "sniž cenu řeziva", "verze": "1"}, headers=FETCH)
    zid, _ = navrhy()
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    r = technik.post(f"/poptavky/{cislo}/chat/{zid}/navrh/0", data={"akce": "provest"}, headers=FETCH)
    assert r.status_code == 409 and "schválená" in r.json()["chyba"]


def test_opravneni_a_bez_klice(poptavka, technik, admin, novy_klient, claude, monkeypatch):  # noqa: F811
    cislo = poptavka
    admin.post("/uzivatele/pozvat", data={"email": "cte@comfort-group.cz", "role": ["ctenar"]})
    ctenar = novy_klient()
    prihlas(ctenar, "cte@comfort-group.cz")
    assert ctenar.get(f"/poptavky/{cislo}/chat").status_code == 200
    assert ctenar.post(f"/poptavky/{cislo}/chat", data={"text": "x"}, headers=FETCH).status_code == 403
    assert "Psát mohou obchodník a technik" in ctenar.get(f"/poptavky/{cislo}").text
    r = technik.post(f"/poptavky/{cislo}/chat", data={"text": " "}, headers=FETCH)
    assert r.status_code == 400 and r.json()["chyba"] == "Napište dotaz."
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    r = technik.post(f"/poptavky/{cislo}/chat", data={"text": "ahoj"}, headers=FETCH)
    assert r.status_code == 503 and "není nastavený" in r.json()["chyba"]


def test_chat_bez_kalkulace(cenik_krovu, technik, claude):  # noqa: F811
    cislo = poptavka_krovu(technik)
    claude["odpoved"] = ("Nejdřív vyplňte rozměry.", [{"druh": "parametr", "klic": "delka_mm", "hodnota": "12 000"},
                                                      {"druh": "korekce", "kod": "A01", "cena": 1}])
    r = technik.post(f"/poptavky/{cislo}/chat", data={"text": "co chybí?"}, headers=FETCH)
    assert "Délka objektu: — → 12000" in r.text and "změna kalkulace bez kalkulace" in r.text
    system, _ = claude["volani"][0]
    assert "kalkulace_v_kontextu" not in system
