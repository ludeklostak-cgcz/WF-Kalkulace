import psycopg

from app import db
from conftest import URL, prihlas


def test_zdravi(klient):
    r = klient.get("/zdravi")
    assert r.status_code == 200
    assert r.json()["databaze"] == "ok"


def test_migrace_jsou_idempotentni(klient):
    assert db.migruj() == []
    with psycopg.connect(URL) as c:
        verze = [r[0] for r in c.execute("SELECT verze FROM schema_migrace ORDER BY verze")]
    assert verze[0] == "001_zaklad" and verze == sorted(p.stem for p in db.MIGRACE.glob("*.sql"))


def test_neprihlaseny_jde_na_prihlaseni(klient):
    r = klient.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/prihlaseni"
    assert klient.get("/uzivatele", follow_redirects=False).status_code == 303


def test_stranka_prihlaseni(klient, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "123.apps.googleusercontent.com")
    r = klient.get("/prihlaseni")
    assert r.status_code == 200
    assert "123.apps.googleusercontent.com" in r.text
    assert r.headers["x-frame-options"] == "DENY"


def test_cizi_domena_neprojde(klient):
    r = prihlas(klient, "nekdo@gmail.com")
    assert r.status_code == 403
    assert "firemním účtem" in r.json()["detail"]
    assert "wfk_relace" not in klient.cookies


def test_neplatny_token(klient):
    r = klient.post("/auth/google", json={"credential": "podvrh"})
    assert r.status_code == 401


def test_admin_z_promenne_admini(admin):
    r = admin.get("/")
    assert r.status_code == 200
    assert "Administrátor" in r.text
    assert "Zákazníci a poptávky" in r.text and "Zakázky" in r.text and "Sklad" in r.text


def test_novy_uzivatel_ceka_na_roli(klient):
    assert prihlas(klient, "petra@comfort-group.cz", "Petra Čejková").status_code == 200
    r = klient.get("/")
    assert r.status_code == 403
    assert "čeká na přidělení role" in r.text
    assert klient.get("/uzivatele").status_code == 403


def test_druha_povolena_domena(klient):
    assert prihlas(klient, "Technik@WoodForte.cz").status_code == 200
    with psycopg.connect(URL) as c:
        assert c.execute("SELECT email FROM uzivatel").fetchone()[0] == "technik@woodforte.cz"


def test_prirazeni_role_a_audit(admin, novy_klient):
    petra = novy_klient()
    prihlas(petra, "petra@comfort-group.cz", "Petra Čejková")
    r = admin.post("/uzivatele/upravit", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"],
                                               "aktivni": "1"}, follow_redirects=False)
    assert r.status_code == 303
    r = petra.get("/")
    assert r.status_code == 200
    assert "Obchodník" in r.text
    assert "Zákazníci a poptávky" in r.text
    assert "Zakázky" in r.text                         # etapa 3: obchodník vidí zakázky
    assert petra.get("/uzivatele").status_code == 403   # a nespravuje uživatele
    audit = admin.get("/audit?objekt=uzivatel").text
    assert "petra@comfort-group.cz" in audit and "obchodnik" in audit


def test_pozvany_uzivatel_ma_roli_hned(admin, novy_klient):
    r = admin.post("/uzivatele/pozvat", data={"email": "Mistr@comfort-group.cz", "jmeno": "Mistr Výroby",
                                              "role": ["vyroba"]}, follow_redirects=False)
    assert r.status_code == 303
    mistr = novy_klient()
    prihlas(mistr, "mistr@comfort-group.cz", "Jiné Jméno z Googlu")
    r = mistr.get("/")
    assert r.status_code == 200 and "Zakázky" in r.text and "Sklad" in r.text
    assert "Mistr Výroby" in r.text                     # jméno zadané administrátorem zůstane


def test_pozvat_dvakrat_nelze(admin):
    admin.post("/uzivatele/pozvat", data={"email": "x@comfort-group.cz", "role": []})
    r = admin.post("/uzivatele/pozvat", data={"email": "x@comfort-group.cz", "role": []})
    assert r.status_code == 409


def test_neznama_role(admin):
    r = admin.post("/uzivatele/pozvat", data={"email": "y@comfort-group.cz", "role": ["superadmin"]})
    assert r.status_code == 400


def test_zablokovany_je_odhlasen(admin, novy_klient):
    petra = novy_klient()
    prihlas(petra, "petra@comfort-group.cz")
    admin.post("/uzivatele/upravit", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"],
                                           "aktivni": "1"})
    assert petra.get("/").status_code == 200
    admin.post("/uzivatele/upravit", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"]})
    assert petra.get("/", follow_redirects=False).status_code == 303
    assert prihlas(petra, "petra@comfort-group.cz").status_code == 403


def test_posledni_admin_se_nemuze_odebrat(admin):
    r = admin.post("/uzivatele/upravit", data={"email": "admin@comfort-group.cz", "role": ["ctenar"],
                                               "aktivni": "1"})
    assert r.status_code == 400
    assert "alespoň jeden aktivní administrátor" in r.text
    assert admin.get("/uzivatele").status_code == 200


def test_prvni_uzivatel_je_admin_bez_promenne(klient, monkeypatch, novy_klient):
    monkeypatch.setenv("ADMINI", "")
    prihlas(klient, "prvni@comfort-group.cz")
    assert klient.get("/uzivatele").status_code == 200
    druhy = novy_klient()
    prihlas(druhy, "druhy@comfort-group.cz")
    assert druhy.get("/").status_code == 403


def test_odhlaseni(admin):
    r = admin.post("/odhlaseni", follow_redirects=False)
    assert r.status_code == 303
    assert admin.get("/", follow_redirects=False).status_code == 303


def test_podvrzena_cookie(klient):
    klient.cookies.set("wfk_relace", "admin@comfort-group.cz")
    assert klient.get("/", follow_redirects=False).status_code == 303


def test_seznam_uzivatelu_aktivni_a_vypnuti(admin, novy_klient):
    petra = novy_klient()
    prihlas(petra, "petra@comfort-group.cz", "Petra Čejková")
    r = admin.post("/uzivatele/upravit", data={"email": "petra@comfort-group.cz", "role": ["obchodnik"]},
                   follow_redirects=False)                                       # bez „aktivni“ = vypnout
    assert r.headers["location"].startswith("/uzivatele/detail?email=petra%40comfort-group.cz")
    aktivni = admin.get("/uzivatele").text
    assert "admin@comfort-group.cz" in aktivni and "petra@comfort-group.cz" not in aktivni
    assert 'data-href="/uzivatele/detail?email=admin%40comfort-group.cz"' in aktivni
    vypnuti = admin.get("/uzivatele?stav=vypnuti").text
    assert "Petra Čejková" in vypnuti and "detail?email=admin%40" not in vypnuti
    assert "Petra" in admin.get("/uzivatele?stav=vse&q=petra").text
    assert "Nikdo nenalezen" in admin.get("/uzivatele?stav=vse&q=nikdotakovy").text
    d = admin.get("/uzivatele/detail?email=petra@comfort-group.cz")
    assert d.status_code == 200 and "vypnutý" in d.text and 'name="role" value="obchodnik" checked' in d.text
    assert admin.get("/uzivatele/detail?email=nikdo@comfort-group.cz").status_code == 404
    assert admin.get("/uzivatele/novy").status_code == 200
    r = admin.post("/uzivatele/pozvat", data={"email": "Nova@comfort-group.cz", "role": []}, follow_redirects=False)
    assert r.headers["location"].startswith("/uzivatele/detail?email=nova%40comfort-group.cz")


def test_mrizka_skript_a_volitelne_sloupce(admin):
    r = admin.get("/uzivatele")
    assert '/static/mrizka.js' in r.text and '<th data-skryty>Raynet ID</th>' in r.text
    assert admin.get("/static/mrizka.js").status_code == 200
    assert "<th data-skryty>E-mail zákazníka</th>" in admin.get("/poptavky").text
    assert "<th data-skryty>IČO</th>" in admin.get("/firmy").text
