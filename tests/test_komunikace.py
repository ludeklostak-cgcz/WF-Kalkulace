"""SMS (fronta s pravidlem času, doručenky, příchozí, STOP) a marketingové kampaně (způsobilost příjemců,
newsletter, hlavičky pro odhlášení jedním klikem, odhlášení, otevření, kliky) – brány GoSMS a Graph napodobené."""
import base64
import datetime as dt
import re

import pytest

from app import brany, db, marketing, newsletter, pravidla
from app import sms as smsm
from conftest import prihlas
from test_poptavky import ROK, obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)

P = pravidla.PRAHA


@pytest.fixture
def brana(monkeypatch):
    stav = {"sms": [], "emaily": [], "odpovedi": []}
    monkeypatch.setattr(brany, "gosms_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "schranka", lambda: "obchod@wood-forte.eu")

    def sms_odesli(tel, text):
        stav["sms"].append((tel, text))
        return f"g{len(stav['sms'])}"
    monkeypatch.setattr(brany, "sms_odesli", sms_odesli)
    monkeypatch.setattr(brany, "sms_detail", lambda gid: (True, stav["odpovedi"] if gid == "g1" else []))
    monkeypatch.setattr(brany, "email_odesli", lambda z: stav["emaily"].append(z))
    return stav


def _vsedni_den_v(hodina):
    d = dt.datetime.now(P)
    while d.weekday() > 4 or d.date() in __import__("app.vyroba", fromlist=["svatky"]).svatky("CZ", d.year):
        d += dt.timedelta(days=1)
    return d.replace(hour=hodina, minute=0, second=0, microsecond=0)


def test_sms_fronta_okno_dorucenka_stop(admin, obchod, brana, monkeypatch):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, telefon="+420 777 123 456"))
    # mimo povolený čas se SMS odloží na 8:00
    vecer = _vsedni_den_v(20)
    with db.spojeni() as conn:
        sid = smsm.zarad(conn, "petra@comfort-group.cz", "777 123 456", "Dobrý den, zítra v 9 přijedeme.", ted=vecer)
        z = smsm.zprava(conn, sid)
    assert z["telefon"] == "+420777123456" and z["firma_id"] is None
    assert z["naplanovano"].astimezone(P).hour == 8 and z["naplanovano"] > vecer
    with db.spojeni() as conn:
        assert smsm.zpracuj_frontu(conn, ted=vecer) == (0, 0, 0)                    # ještě není čas
        assert smsm.zpracuj_frontu(conn, ted=z["naplanovano"]) == (1, 0, 0)
    assert brana["sms"] == [("+420777123456", "Dobrý den, zítra v 9 přijedeme.\nDěkujeme, Comfort Group - WOOD FORTE")]
    # odeslání z aplikace: firma podle telefonu, zpráva s časem
    r = obchod.post("/sms/odeslat", data={"telefon": "+420777123456", "text": "Test"}, follow_redirects=False)
    assert r.status_code == 303 and "zprava=" in r.headers["location"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT firma_id FROM sms_zprava WHERE text LIKE 'Test%'").fetchone()["firma_id"] == zid
    # doručenka a odpověď STOP = odhlášení z marketingu
    brana["odpovedi"] = [("+420777123456", "STOP")]
    with db.spojeni() as conn:
        assert smsm.aktualizuj_stavy(conn) == (1, 1)
        assert smsm.zprava(conn, sid)["stav"] == "doruceno"
        assert smsm.odhlasen(conn, "+420777123456")
        assert smsm.aktualizuj_stavy(conn)[1] == 0                                  # odpověď se neduplikuje
    assert obchod.post("/sms/odeslat", data={"telefon": "123", "text": "x"}).status_code == 400
    assert "STOP" in obchod.get("/sms?smer=in").text
    assert "Test" in obchod.get(f"/firmy/{zid}?tab=komunikace").text
    assert smsm.pocet_sms("a" * 160) == 1 and smsm.pocet_sms("a" * 161) == 2 and smsm.pocet_sms("ř" * 71) == 2


def test_kampan_prijemci_souhlas_zakaznik_odhlaseni(admin, obchod, brana):  # noqa: F811
    zak = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Zákazník s.r.o.", email="info@zakaznik.cz"))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zak, "produkt": "pergola", "zdroj": "email"})   # stávající zákazník
    lead = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Lead s.r.o.", email="info@lead.cz"))
    souh = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Souhlas s.r.o.", email="info@souhlas.cz"))
    odhl = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Odhlášený s.r.o.", email="info@odhlaseny.cz"))
    obchod.post("/poptavky/nova", data={"zakaznik_id": odhl, "produkt": "krov", "zdroj": "email"})
    obchod.post(f"/firmy/{zak}/osoba", data={"jmeno": "Nákupčí Jana", "email": "jana@zakaznik.cz", "hlavni": "1"})
    obchod.post("/marketing/souhlas", data={"kanal": "email", "adresa": "INFO@souhlas.cz", "zdroj": "veletrh", "akce": "souhlas"})
    obchod.post("/marketing/souhlas", data={"kanal": "email", "adresa": "info@odhlaseny.cz", "akce": "odhlasit"})
    r = obchod.post("/marketing/nova", data={"nazev": "Jaro 2027", "kanal": "email"}, follow_redirects=False)
    cid = int(r.headers["location"].split("/marketing/")[1].split("?")[0])
    obchod.post(f"/marketing/{cid}/prijemci", data={"firma": [zak, lead, souh, odhl], "komu": "hlavni"})
    with db.spojeni() as conn:
        kand = {x["adresa"]: x for x in marketing.kandidati(conn, marketing.kampan(conn, cid))}
    assert kand["jana@zakaznik.cz"]["duvod"] == "zakaznik"                         # hlavní kontakt firmy
    assert kand["info@souhlas.cz"]["duvod"] == "souhlas"
    assert kand["info@lead.cz"]["vynechano"].startswith("bez souhlasu")
    assert kand["info@odhlaseny.cz"]["vynechano"] == "odhlášen"
    obchod.post(f"/marketing/{cid}/prijemci", data={"firma": [zak, lead, souh, odhl], "komu": "hlavni", "jen_souhlas": "1"})
    with db.spojeni() as conn:
        ok = [x["adresa"] for x in marketing.kandidati(conn, marketing.kampan(conn, cid)) if not x["vynechano"]]
    assert ok == ["info@souhlas.cz"]
    obchod.post(f"/marketing/{cid}/prijemci", data={"firma": [zak, lead, souh, odhl], "komu": "hlavni"})
    # obsah, náhled a test
    bloky = '[{"typ":"nadpis","text":"Jarní akce"},{"typ":"text","text":"{{osloveni}},\\n\\n**sleva 10 %** na [pergoly](https://www.wood-forte.eu/pergoly)"},{"typ":"tlacitko","text":"Chci nabídku","url":"https://www.wood-forte.eu"}]'
    assert obchod.post(f"/marketing/{cid}/spustit", data={"potvrzeno": "1"}).status_code == 400   # chybí předmět
    obchod.post(f"/marketing/{cid}/obsah", data={"predmet": "Jarní akce pergoly", "preheader": "Sleva 10 %", "rezim": "bloky",
                                                "bloky_json": bloky})
    n = obchod.get(f"/marketing/{cid}/nahled").text
    assert "Jarní akce" in n and "Dobrý den, Jan Novák" in n and "Toto je obchodní sdělení" in n and "/m/o/nahled" in n
    assert obchod.post(f"/marketing/{cid}/test", data={"komu": "petra@comfort-group.cz"}).status_code == 200
    assert brana["emaily"][0]["Subject"] == "[TEST] Jarní akce pergoly"
    # spuštění a fronta
    assert obchod.post(f"/marketing/{cid}/spustit", data={}).status_code == 400                    # bez potvrzení
    obchod.post(f"/marketing/{cid}/spustit", data={"potvrzeno": "1"})
    with db.spojeni() as conn:
        assert marketing.zpracuj(conn) == (2, 0)
        stat = marketing.statistiky(conn, cid)
        k = marketing.kampan(conn, cid)
        p = {x["adresa"]: x for x in marketing.prijemci(conn, cid)}
    assert k["stav"] == "odeslano" and stat["odeslano"] == 2 and stat["vynechano"] == 2
    zpravy = {z["To"]: z for z in brana["emaily"][1:]}
    z = zpravy["jana@zakaznik.cz"]
    assert z["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    token = p["jana@zakaznik.cz"]["token"]
    assert f"/m/o/{token}" in z["List-Unsubscribe"]
    html = z.get_body(("html",)).get_content()
    assert "Dobrý den, Nákupčí Jana" in html and f"/m/p/{token}.gif" in html and "jako náš zákazník" in html
    assert z.get_body(("plain",)).get_content().strip()                             # textová verze
    # klik (podepsaný odkaz), otevření, odhlášení jedním klikem
    odkaz = re.search(r'href="([^"]*/m/k/[^"]+)"', html).group(1).replace("&amp;", "&")
    cesta = odkaz.split("testserver")[-1] if "testserver" in odkaz else odkaz[odkaz.index("/m/k/"):]
    r = obchod.get(cesta, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://www.wood-forte.eu")
    assert obchod.get(f"/m/k/{token}?u=https://zly.example&s=spatne", follow_redirects=False).status_code == 404
    assert obchod.get(f"/m/p/{token}.gif").headers["content-type"] == "image/gif"
    assert "Ano, odhlásit" in obchod.get(f"/m/o/{token}").text
    r = obchod.post(f"/m/o/{token}", content="List-Unsubscribe=One-Click",
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert "Odhlášení proběhlo" in r.text
    with db.spojeni() as conn:
        assert marketing.je_odhlasen(conn, "email", "jana@zakaznik.cz")
        s2 = marketing.statistiky(conn, cid)
        assert conn.execute("SELECT zdroj FROM marketing_odhlaseni WHERE adresa = 'jana@zakaznik.cz'").fetchone()["zdroj"] == "jedním klikem"
    assert s2["otevreno"] == 1 and s2["kliknuto"] == 1 and s2["odhlaseno"] == 1
    t = obchod.get(f"/marketing/{cid}").text
    assert "Výsledky" in t and "odhlásil se" in t
    assert "jana@zakaznik.cz" in obchod.get("/marketing/odhlaseni").text
    # kopie kampaně – odhlášená adresa už nepůjde
    r = obchod.post(f"/marketing/{cid}/kopie", follow_redirects=False)
    nid = int(r.headers["location"].split("/marketing/")[1].split("?")[0])
    with db.spojeni() as conn:
        ok = [x["adresa"] for x in marketing.kandidati(conn, marketing.kampan(conn, nid)) if not x["vynechano"]]
    assert ok == ["info@souhlas.cz"]


def test_sms_kampan_html_rezim_a_prava(admin, obchod, brana, novy_klient):  # noqa: F811
    zid = zid_z(zaloz_zakaznika(obchod, typ="firma", nazev="Firma SMS", telefon="+421 905 111 222"))
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "telefon"})
    r = obchod.post("/marketing/nova", data={"nazev": "SMS akce", "kanal": "sms"}, follow_redirects=False)
    cid = int(r.headers["location"].split("/marketing/")[1].split("?")[0])
    obchod.post(f"/marketing/{cid}/prijemci", data={"firma": [zid], "komu": "firma"})
    obchod.post(f"/marketing/{cid}/obsah", data={"sms_text": "Jarní sleva 10 % na pergoly do 30. 4."})
    obchod.post(f"/marketing/{cid}/spustit", data={"potvrzeno": "1"})
    with db.spojeni() as conn:
        marketing.zpracuj(conn)
        z = conn.execute("SELECT * FROM sms_zprava WHERE kampan_id = %s", (cid,)).fetchone()
    assert z["telefon"] == "+421905111222" and z["ucel"] == "marketing" and z["text"].endswith("Odhlášení: odpovězte STOP")
    # HTML režim: patička s odhlášením se doplní vždy
    r = obchod.post("/marketing/nova", data={"nazev": "HTML", "kanal": "email"}, follow_redirects=False)
    hid = int(r.headers["location"].split("/marketing/")[1].split("?")[0])
    obchod.post(f"/marketing/{hid}/obsah", data={"predmet": "X", "rezim": "html",
                                                "html": "<html><body><h1>Ahoj {{jmeno}}</h1></body></html>"})
    n = obchod.get(f"/marketing/{hid}/nahled").text
    assert "Ahoj Jan Novák" in n and "Odhlásit odběr" in n
    # práva: čtenář jen čte, technik marketing nevidí
    admin.post("/uzivatele/pozvat", data={"email": "cte@comfort-group.cz", "role": ["ctenar"]})
    admin.post("/uzivatele/pozvat", data={"email": "tech@comfort-group.cz", "role": ["technik"]})
    cte, tech = novy_klient(), novy_klient()
    prihlas(cte, "cte@comfort-group.cz")
    prihlas(tech, "tech@comfort-group.cz")
    assert cte.get("/marketing").status_code == 200 and cte.post("/marketing/nova", data={"nazev": "x"}).status_code == 403
    assert tech.get("/marketing").status_code == 403 and tech.get("/sms").status_code == 200
    # veřejné odkazy bez přihlášení
    with db.spojeni() as conn:
        assert newsletter.text_verze("<p>Ahoj <a href='x'>a</a></p>").startswith("Ahoj")
    assert novy_klient().get("/m/o/neexistuje").status_code == 200


def test_mime_hlavicky_a_api_fronty(monkeypatch, klient):
    monkeypatch.setattr(brany, "schranka", lambda: "obchod@wood-forte.eu")
    z = brany.sestav_email("jan@example.cz", "Předmět", "<p>Ahoj</p>", "Ahoj", "WOOD FORTE",
                           "https://intranet.comfort-group.cz/m/o/abc")
    assert z["List-Unsubscribe"] == "<https://intranet.comfort-group.cz/m/o/abc>"
    assert z["From"] == "WOOD FORTE <obchod@wood-forte.eu>" and z["Precedence"] == "bulk"
    assert base64.b64decode(base64.b64encode(z.as_bytes())).startswith(b"From:") or b"From:" in z.as_bytes()
    monkeypatch.setenv("PRIJEM_TOKEN", "tajne")
    assert klient.post("/api/fronta/zpracuj").status_code == 401
    r = klient.post("/api/fronta/zpracuj", headers={"x-wfk-token": "tajne"}).json()
    assert r["sms_odeslano"] == 0 and r["kampane_odeslano"] == 0


def test_spatny_kanal_gosms_neshodi_frontu(admin, monkeypatch):
    """Ostrá chyba 12. 12. 2026: v GOSMS_KANAL bylo Client ID → int() spadl a „Zpracovat frontu“ vrátilo 500."""
    monkeypatch.setenv("GOSMS_CLIENT_ID", "28545_abc")
    monkeypatch.setenv("GOSMS_CLIENT_SECRET", "x")
    monkeypatch.setenv("GOSMS_KANAL", "28545_48mbmmf1wam8og8cgo8skoso48080ksckw444cw84k0cwokoco")
    ted = _vsedni_den_v(10)
    with db.spojeni() as conn:
        sid = smsm.zarad(conn, "admin@comfort-group.cz", "777 123 456", "Test", ted=ted)
        assert smsm.zpracuj_frontu(conn, ted=ted) == (0, 1, 0)
        z = smsm.zprava(conn, sid)
    assert z["stav"] == "chyba" and "GOSMS_KANAL" in z["chyba"] and "Client ID" in z["chyba"]
    monkeypatch.setenv("GOSMS_KANAL", "410076")
    assert brany._gosms_kanal() == 410076
    # ruční zpracování fronty nikdy neskončí 500
    monkeypatch.setattr("app.komunikace_web.zpracuj_vse", lambda conn: 1 / 0)
    r = admin.post("/sms/zpracovat", data={}, follow_redirects=False)
    assert r.status_code == 303 and "selhalo" in __import__("urllib.parse").parse.unquote(r.headers["location"])


def test_podpis_sms(admin, obchod, brana):  # noqa: F811
    """Podpis firmy na konci každé SMS (pravidlo), osobní podpis odesílatele jako volba, připomínky bez podpisu."""
    t = obchod.get("/sms?smer=nova").text
    assert "Děkujeme, Comfort Group - WOOD FORTE" in t and "můj podpis" in t and "chybí telefon" in t
    with db.spojeni() as conn:
        conn.execute("UPDATE uzivatel SET jmeno = 'Luděk Lošťák', telefon = '603 111 222' WHERE email = 'admin@comfort-group.cz'")
    obchod.post("/sms/odeslat", data={"telefon": "777 123 456", "text": "Firemní"})
    admin.post("/sms/odeslat", data={"telefon": "777 123 456", "text": "Osobní", "osobni_podpis": "1"})
    with db.spojeni() as conn:
        texty = {r["text"].split("\n")[0]: r["text"] for r in conn.execute("SELECT text FROM sms_zprava")}
        smsm.zarad(conn, "pripominka", "777 123 456", "Připomínka", ucel="pripominka")
        prip = conn.execute("SELECT text FROM sms_zprava WHERE ucel = 'pripominka'").fetchone()["text"]
    assert texty["Firemní"] == "Firemní\nDěkujeme, Comfort Group - WOOD FORTE"
    assert texty["Osobní"] == "Osobní\nDěkuji, Luděk Lošťák, tel. +420 603 111 222 - Comfort Group - WOOD FORTE"
    assert prip == "Připomínka"
    # úprava v Pravidlech, osobní podpis bez telefonu, vypnutí pravidla
    r = admin.post("/nastaveni/pravidla/sms_podpis", data={"aktivni": "1", "spolecny": "S pozdravem WOOD FORTE",
                   "osobni": "{jmeno}, tel. {telefon}, WOOD FORTE", "osobni_vychozi": "1"}, follow_redirects=False)
    assert r.status_code in (200, 303)
    pravidla.vymaz_cache()
    assert smsm.podpis() == "S pozdravem WOOD FORTE"
    assert smsm.podpis({"jmeno": "Petra", "telefon": ""}) == "Petra, WOOD FORTE"
    assert 'value="1" checked' in admin.get("/sms?smer=nova").text
    assert smsm.s_podpisem("Text\nS pozdravem WOOD FORTE") == "Text\nS pozdravem WOOD FORTE"     # bez zdvojení
    admin.post("/nastaveni/pravidla/sms_podpis", data={"spolecny": "x", "osobni": "y"})
    pravidla.vymaz_cache()
    assert smsm.s_podpisem("Bez podpisu") == "Bez podpisu"
