"""Claude na každé stránce: kontext záznamu, čtecí nástroje, návrhy akcí a jejich provedení tlačítkem."""
import pytest

from app import asistent, db
from conftest import prihlas


@pytest.fixture
def claude(monkeypatch):
    """Nahradí API: odpověď z předlohy; před odpovědí zavolá zadané čtecí nástroje (jako by o ně Claude požádal)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    stav = {"odpoved": ("Rozumím.", []), "nastroje": [], "volani": [], "vysledky": []}

    def falesne(system, zpravy, nastroj):
        stav["volani"].append((system, zpravy))
        stav["vysledky"] = [nastroj(j, v) for j, v in stav["nastroje"]]
        text, akce = stav["odpoved"]
        return text, akce, {"model": "claude-test", "vstup_tokenu": 10, "vystup_tokenu": 5}
    monkeypatch.setattr(asistent, "zavolej", falesne)
    return stav


def _firma(admin):
    with db.spojeni() as conn:
        return conn.execute("INSERT INTO zakaznik (typ, nazev, ico, email, vytvoril, vlastnik) VALUES ('firma', "
                            "'Holubec stavby s.r.o.', '27835511', 'info@holubec.cz', 'test', "
                            "'admin@comfort-group.cz') RETURNING *").fetchone()


def test_tlacitko_vsude_krome_poptavky(admin):
    f = _firma(admin)
    assert 'id="claude-otevrit"' in admin.get(f"/firmy/{f['id']}").text
    assert 'id="claude-otevrit"' in admin.get("/ukoly").text
    assert not asistent.ma_chat({"role": ["admin"]}, "/poptavky/P-26-0001")
    assert not asistent.ma_chat({"role": ["admin"]}, "/poptavky/P-26-0001/kalkulace/2")


def test_rada_a_provedeni_na_karte_firmy(admin, claude):
    f = _firma(admin)
    cesta = f"/firmy/{f['id']}"
    claude["nastroje"] = [("najdi", {"dotaz": "Holubec"}), ("detail", {"url": cesta}), ("moje_ukoly", {})]
    claude["odpoved"] = ("Doplním telefon a založím úkol.", [
        {"druh": "uprava", "url": cesta, "pole": {"telefon": "+420 777 123 456", "ico": "27835511", "kredit": "x"},
         "duvod": "klient poslal nový telefon"},
        {"druh": "ukol", "url": cesta, "nazev": "Zavolat klientovi", "termin": "2030-01-10", "resitel": "Luděk"},
        {"druh": "poznamka", "url": cesta, "text": "něco"},                     # firma nemá deník → nepoužito
    ])
    r = admin.post("/claude/chat", data={"text": "doplň telefon 777 123 456 a připomeň mi zavolat", "cesta": cesta})
    assert r.status_code == 200
    system = claude["volani"][0][0]
    assert "OTEVŘENÝ ZÁZNAM" in system and "Holubec stavby" in system and f"/firmy/{f['id']}" in system
    najdi, detail, _ = claude["vysledky"]
    assert any(x["url"] == cesta for x in najdi) and detail["druh"] == "firma"
    assert "Telefon: " in r.text and "Nový úkol „Zavolat klientovi“ – Luděk Lošťák" in r.text
    assert "kredit: pole nejde upravit" in r.text and "nemá historii" in r.text
    assert r.text.count('data-akce="provest"') == 2
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM claude_zprava WHERE kontext = %s AND role = 'claude'", (f"firma:{f['id']}",)).fetchone()
    assert [n["druh"] for n in z["navrhy"]] == ["uprava", "ukol"] and list(z["navrhy"][0]["pole"]) == ["telefon"]

    r = admin.post(f"/claude/chat/{z['id']}/navrh/0", data={"akce": "provest", "cesta": cesta},
                   headers={"X-WFK-Fetch": "1"})
    assert r.status_code == 200 and r.json()["obnovit"]
    r = admin.post(f"/claude/chat/{z['id']}/navrh/1", data={"akce": "provest", "cesta": cesta},
                   headers={"X-WFK-Fetch": "1"})
    assert r.status_code == 200 and "Úkol založen" in r.json()["zprava"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT telefon FROM zakaznik WHERE id = %s", (f["id"],)).fetchone()["telefon"] == "+420 777 123 456"
        a = conn.execute("SELECT * FROM aktivita WHERE nazev = 'Zavolat klientovi'").fetchone()
        assert a["firma_id"] == f["id"] and a["resitel"] == "admin@comfort-group.cz"
        au = conn.execute("SELECT * FROM audit WHERE objekt = 'zakaznik' AND objekt_id = %s AND akce = 'zmena' "
                          "ORDER BY id DESC LIMIT 1", (str(f["id"]),)).fetchone()
        assert au["nove"]["claude"] is True and au["kdo"] == "admin@comfort-group.cz"
    r = admin.post(f"/claude/chat/{z['id']}/navrh/0", data={"akce": "provest", "cesta": cesta},
                   headers={"X-WFK-Fetch": "1"})
    assert r.status_code == 409                                  # dvakrát nejde
    t = admin.get(f"/claude/chat?cesta={cesta}").text
    assert "✓ provedeno · Luděk Lošťák" in t
    # konverzace k záznamu je společná – jiný uživatel ji vidí; osobní mimo záznam ne
    assert "doplň telefon" in t


def test_bez_prava_neprovede(admin, novy_klient, claude):
    f = _firma(admin)
    cesta = f"/firmy/{f['id']}"
    with db.spojeni() as conn:
        z = conn.execute("INSERT INTO claude_zprava (kontext, role, autor, text, navrhy) VALUES (%s, 'claude', 'claude', "
                         "'x', %s) RETURNING id", (f"osobni:dilna@comfort-group.cz",
                                                   asistent.Jsonb([{"druh": "uprava", "url": cesta, "stav": "navrzeno",
                                                                    "pole": {"telefon": "1"}, "popis": "x"}]))).fetchone()
    admin.post("/uzivatele/pozvat", data={"email": "dilna@comfort-group.cz", "role": ["vyroba"]})
    k = novy_klient()
    prihlas(k, "dilna@comfort-group.cz")
    r = k.post(f"/claude/chat/{z['id']}/navrh/0", data={"akce": "provest", "cesta": "/"}, headers={"X-WFK-Fetch": "1"})
    assert r.status_code in (403, 404)
    with db.spojeni() as conn:
        assert conn.execute("SELECT telefon FROM zakaznik WHERE id = %s", (f["id"],)).fetchone()["telefon"] in (None, "")


def test_osobni_konverzace_a_smazani(admin, claude):
    claude["odpoved"] = ("Máte 0 úkolů.", [])
    admin.post("/claude/chat", data={"text": "jaké mám úkoly?", "cesta": "/ukoly"})
    t = admin.get("/claude/chat?cesta=/").text
    assert "jaké mám úkoly?" in t and "Tato konverzace je jen vaše" not in t
    t = admin.post("/claude/chat/smazat", data={"cesta": "/"}).text
    assert "jaké mám úkoly?" not in t and "Tato konverzace je jen vaše" in t


def test_bez_klice(admin, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = admin.post("/claude/chat", data={"text": "ahoj", "cesta": "/"}, headers={"X-WFK-Fetch": "1"})
    assert r.status_code == 503


def test_poznamka_a_uprava_poptavky_z_prehledu(admin, claude):
    from test_kalkulace import poptavka_krovu
    cislo = poptavka_krovu(admin)
    url = f"/poptavky/{cislo}"
    claude["odpoved"] = ("Hotovo k potvrzení.", [{"druh": "poznamka", "url": url, "text": "Klient volal, chce termín v květnu."},
                                                {"druh": "uprava", "url": url, "pole": {"termin": "květen 2027"}}])
    r = admin.post("/claude/chat", data={"text": "zapiš poznámku a termín", "cesta": "/poptavky"})
    assert r.text.count('data-akce="provest"') == 2
    with db.spojeni() as conn:
        z = conn.execute("SELECT id FROM claude_zprava WHERE role = 'claude' ORDER BY id DESC LIMIT 1").fetchone()
    for i in (0, 1):
        assert admin.post(f"/claude/chat/{z['id']}/navrh/{i}", data={"akce": "provest", "cesta": "/poptavky"},
                          headers={"X-WFK-Fetch": "1"}).status_code == 200
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        texty = [r["text"] for r in conn.execute("SELECT text FROM poptavka_udalost WHERE poptavka_id = %s", (p["id"],))]
    assert p["termin"] == "květen 2027"
    assert any(t.startswith("Poznámka: Klient volal") and "navrhl Claude" in t for t in texty)
    assert any(t.startswith("Změna: ") and "Termín" in t for t in texty)
