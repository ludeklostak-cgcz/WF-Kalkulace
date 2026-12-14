"""Obchodní případ v souvislostech a na kartě klienta: po odeslání nabídky vznikne úkol ozvat se klientovi navázaný
na nabídku; v pravém panelu úkolu je nahoře nabídka a celý řetězec případu (kalkulace, poptávka…); karta firmy má
přehled „Vše u klienta“ ze všech modulů (e-maily odeslané z aplikace, úkoly, poptávky, nabídky…) s podrobnostmi."""
import re
import shutil

from app import db, nabidky, pravidla
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare
from test_odeslani import posta  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def _nabidka(klient, admin, technik, monkeypatch):  # noqa: F811
    if not shutil.which("soffice"):
        monkeypatch.setattr(nabidky, "na_pdf", lambda data: b"%PDF-1.4 test")
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka-word", follow_redirects=False)
    return cislo, r.headers["location"].split("/")[2].split("?")[0]


def _skupiny(html):
    """Názvy skupin panelu v pořadí a odkazy v nich."""
    return [(m.group(1).strip(), re.findall(r'href="([^"]+)"', m.group(2)))
            for m in re.finditer(r'<div class="ps-nadpis">.*?</svg>\s*([^<]+?)\s*<span.*?<ul>(.*?)</ul>', html, re.S)]


def test_ukol_po_nabidce_a_souvislosti(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    cislo, nab = _nabidka(klient, admin, technik, monkeypatch)
    r = admin.post(f"/nabidky/{nab}/odeslano", follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        a = conn.execute("SELECT * FROM aktivita WHERE nazev LIKE %s", (f"Ozvat se klientovi k nabídce {nab}%",)).fetchone()
        assert a and a["druh"] == "ukol" and a["stav"] == "otevreno" and a["poptavka_id"] and a["firma_id"]
        assert a["resitel"] == "admin@comfort-group.cz" and a["zacatek"] is not None
        v = [(x["typ"], x["zaznam_id"]) for x in conn.execute("SELECT * FROM aktivita_vazba WHERE aktivita_id = %s",
                                                               (a["id"],))]
        assert ("nabidka", nab) in v
        k = conn.execute("SELECT k.id FROM kalkulace k JOIN poptavka p ON p.id = k.poptavka_id WHERE p.cislo = %s",
                         (cislo,)).fetchone()
    # panel úkolu: nahoře nabídka, pak firma, osoba a řetězec případu (kalkulace, poptávka); poptávka až dole
    s = _skupiny(admin.get(f"/api/panel?cesta=/aktivity/{a['id']}").text)
    nazvy = [n for n, _ in s]
    odkazy = [o for _, x in s for o in x]
    assert nazvy[0] == "Navázáno na" and s[0][1][0] == f"/nabidky/{nab}"
    assert f"/poptavky/{cislo}/kalkulace/1" in odkazy and f"/poptavky/{cislo}" in odkazy
    assert nazvy.index("Kalkulace") < nazvy.index("Poptávka") if "Poptávka" in nazvy else True
    assert odkazy.count(f"/nabidky/{nab}") == 1 and f"/aktivity/{a['id']}" not in odkazy    # bez opakování a sebe
    # panel nabídky: úkol ozvat se, kalkulace, poptávka – a tlačítko nového úkolu navázaného na nabídku
    t = admin.get(f"/api/panel?cesta=/nabidky/{nab}").text
    assert f"/aktivity/{a['id']}" in t and f"/poptavky/{cislo}/kalkulace/1" in t
    assert f"vazba=nabidka:{nab}" in t and "Úkol k tomuto záznamu" in t
    assert f'href="/nabidky/{nab}"' not in t
    # panel kalkulace i poptávky ukazují nabídku nad poptávkou
    s = _skupiny(admin.get(f"/api/panel?cesta=/poptavky/{cislo}/kalkulace/1").text)
    assert [n for n, _ in s].index("Nabídky") < [n for n, _ in s].index("Poptávka")
    # nový úkol z nabídky: firma předvyplněná, po uložení patří i k poptávce
    t = admin.get(f"/aktivity/nova?druh=ukol&vazba=nabidka:{nab}").text
    assert nab in t
    with db.spojeni() as conn:
        f = conn.execute("SELECT zakaznik_id, id FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
    assert f'value="{f["zakaznik_id"]}"' in t
    r = admin.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Poslat vzorky dřeva", "vazba_typ": "nabidka",
                                           "vazba_id": nab}, follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        b = conn.execute("SELECT * FROM aktivita WHERE nazev = 'Poslat vzorky dřeva'").fetchone()
        assert b["poptavka_id"] == f["id"] and b["firma_id"] == f["zakaznik_id"]
    assert k


def test_bez_pravidla_ukol_nevznikne(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    admin.post("/nastaveni/pravidla/ozvat_se_po_nabidce", data={"pracovnich_dnu": "5"})       # bez „aktivni“ = vypnout
    pravidla.vymaz_cache()
    try:
        cislo, nab = _nabidka(klient, admin, technik, monkeypatch)
        admin.post(f"/nabidky/{nab}/odeslano")
        with db.spojeni() as conn:
            assert not conn.execute("SELECT 1 FROM aktivita WHERE nazev LIKE 'Ozvat se klientovi%'").fetchone()
    finally:
        pravidla.vymaz_cache()


def test_vse_u_klienta(klient, admin, technik, prijem_zapnuty, posta, monkeypatch):  # noqa: F811
    cislo, nab = _nabidka(klient, admin, technik, monkeypatch)
    with db.spojeni() as conn:
        p = conn.execute("SELECT p.*, z.email AS zemail FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id "
                         "WHERE p.cislo = %s", (cislo,)).fetchone()
    admin.post("/email/napsat", data={"ucel": "nabidka", "id": f"{cislo}/1", "komu": p["zemail"] or "klient@example.cz",
                                      "predmet": "Vaše cenová nabídka na krov", "text": "Dobrý den,\n\nposíláme nabídku."})
    t = admin.get(f"/firmy/{p['zakaznik_id']}?tab=prehled").text
    assert "Vše u klienta" in t and 'id="p-prehled"' in t
    assert "E-mail odeslán: Vaše cenová nabídka na krov" in t and "posíláme nabídku" in t           # i s textem
    assert f"Ozvat se klientovi k nabídce {nab}" in t and f"Nová poptávka {cislo}" in t
    assert f"Připravena nabídka {nab}" in t and "Nabídka V1 odeslána klientovi" in t
    assert f"/nabidky/{nab}" in t and "/posta/" in t
    i_email, i_popt = t.index("E-mail odeslán: Vaše cenová"), t.index(f"Nová poptávka {cislo}")
    assert i_email < i_popt                                                                     # nejnovější nahoře
    # panel firmy: poslední e-maily
    assert "Poslední e-maily" in admin.get(f"/api/panel?cesta=/firmy/{p['zakaznik_id']}").text



def test_prehled_kalkulaci_ukazuje_platnou_verzi(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    """Zamítnutá novější varianta nepřekryje odeslanou V1 (jako P-26-0001: V1 odeslána, V2 zamítnuta);
    nová rozpracovaná verze po odeslání se naopak ukáže (je ve frontě ke kontrole)."""
    from app import kalkulace as kk

    def kopie(conn, kid, verze, stav):
        sl = [r["column_name"] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'kalkulace' "
            "AND column_name NOT IN ('id', 'verze', 'stav') AND is_generated = 'NEVER' AND column_default IS DISTINCT FROM "
            "'nextval(''kalkulace_id_seq''::regclass)'")]
        conn.execute(f"INSERT INTO kalkulace (verze, stav, {', '.join(sl)}) SELECT %s, %s, {', '.join(sl)} "
                     f"FROM kalkulace WHERE id = %s", (verze, stav, kid))
    cislo = _poptavka_z_formulare(klient)
    with db.spojeni() as conn:
        pid = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()["id"]
        k1 = conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s AND verze = 1", (pid,)).fetchone()
        kopie(conn, k1["id"], 2, "zamitnuto")
        conn.execute("UPDATE kalkulace SET stav = 'odeslano' WHERE id = %s", (k1["id"],))

    def platna():
        with db.spojeni() as conn:
            return [(r["verze"], r["stav"]) for r in kk.prehled(conn) if r["cislo"] == cislo]
    assert platna() == [(1, "odeslano")]
    assert ">Zamítnuto</span>" not in admin.get(f"/kalkulace?q={cislo}").text
    with db.spojeni() as conn:
        kopie(conn, k1["id"], 3, "ke_kontrole")
    assert platna() == [(3, "ke_kontrole")]
