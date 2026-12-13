"""Montáže a čety: poptávka montáže četám po řadě (vzdálenost, lhůta, odmítnutí, vypršení), přijetí v portálu,
kalendář, zahájení a dokončení (stav zakázky), fotky, přiřazení napřímo, portál čet (přihlášení odkazem), práva."""
import datetime as dt
import re

import pytest

from app import brany, db, mapy, montaze
from app.pravidla import PRAHA
from conftest import prihlas
from test_faktury import _zakazka
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def _ceta(kod, nazev, misto, email="", telefon="", jazyk="cs"):
    with db.spojeni() as conn:
        return conn.execute("INSERT INTO zdroj (kod, nazev, druh, hodin_den, vychozi_misto, email, telefon, jazyk) "
                            "VALUES (%s, %s, 'ceta', 0, %s, %s, %s, %s) RETURNING id",
                            (kod, nazev, misto, email, telefon, jazyk)).fetchone()["id"]


@pytest.fixture
def posta(monkeypatch):
    odeslane = []
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "email_odesli", lambda z: odeslane.append(z))
    return odeslane


def _text(z):
    return z.get_body(("plain",)).get_content()


def _token(z):
    return re.search(r"/portal/v/([\w-]+)", _text(z)).group(1)


def test_montaz_od_poptavky_cetam_po_dokonceni(klient, admin, technik, prijem_zapnuty, posta, novy_klient, monkeypatch):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:                      # záloha uhrazena, zakázka expedovaná (brána otevřená)
        conn.execute("UPDATE zakazka SET zaloha_uhrazena = current_date, stav = 'expedovano' WHERE cislo = %s", (cislo_z,))
    a = _ceta("C-JIH", "Četa Jih", "Brno", "jih@cety.cz", "+420 601 111 111")
    b = _ceta("C-SEVER", "Četa Sever", "Liberec", "sever@cety.cz", "")
    c = _ceta("C-SK", "Čata Snina", "Snina", "snina@cety.sk", "+421 905 222 333", jazyk="sk")
    _ceta("C-NIC", "Četa bez kontaktu", "Ostrava")
    km = {"Brno": 80.0, "Liberec": 210.0, "Snina": 450.0, "Ostrava": 30.0}
    monkeypatch.setattr(mapy, "vzdalenosti", lambda misto, puvody: [km.get(p) for p in puvody])

    # nová montáž ze zakázky – předvyplněná místem a rozsahem
    t = admin.get(f"/montaze/nova?zakazka={cislo_z}").text
    assert "Nová montáž" in t and cislo_z in t
    r = admin.post("/montaze/nova", data={"zakazka": cislo_z, "misto": "Brno, Kounicova 1", "termin_od": "2027-02-15",
                                          "dni": "3", "osob": "3", "rozsah": "Montáž krovu", "pokyny": "Klíče u souseda",
                                          "poznamka": "interní – četa nevidí", "cena_sjednana": "45 000", "mena": "CZK"},
                   follow_redirects=False)
    assert r.status_code == 303, r.text
    cislo = r.headers["location"].split("/")[2].split("?")[0]
    assert cislo.startswith("MO-")
    t = admin.get(f"/montaze/{cislo}").text
    # pořadí podle vzdálenosti, četa bez kontaktu na konci a nejde vybrat
    assert t.index("Četa Jih") < t.index("Četa Sever") < t.index("Čata Snina") < t.index("Četa bez kontaktu")
    assert "bez kontaktu</span>" in t
    assert cislo in admin.get(f"/zakazky/{cislo_z}").text               # sekce Montáž u zakázky

    # poptávka: Jih (1), Sever (2) – osloví se jen první
    r = admin.post(f"/montaze/{cislo}/poptat", data={"ceta": [str(a), str(b)], f"poradi_{a}": "1", f"poradi_{b}": "2",
                                                     f"km_{a}": "80", f"km_{b}": "210"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    with db.spojeni() as conn:
        v = {x["ceta_id"]: x for x in conn.execute("SELECT * FROM montaz_vyzva").fetchall()}
        assert v[a]["stav"] == "oslovena" and v[b]["stav"] == "ceka" and v[a]["lhuta"] > dt.datetime.now(dt.timezone.utc)
        assert "e-mail" in v[a]["kanaly"] and "SMS" in v[a]["kanaly"]
        s = conn.execute("SELECT * FROM sms_zprava").fetchone()
        assert s["ucel"] == "provozni" and "/portal/v/" in s["text"] and "Děkujeme, Comfort" not in s["text"]
        assert conn.execute("SELECT stav FROM montaz WHERE cislo = %s", (cislo,)).fetchone()["stav"] == "poptavka"
    assert len(posta) == 1 and posta[0]["To"] == "jih@cety.cz" and "45 000 CZK" in _text(posta[0])
    token_a = _token(posta[0])

    # odkaz z výzvy přihlásí četu do portálu; kontakt na klienta a interní poznámku zatím nevidí
    ka = novy_klient()
    r = ka.get(f"/portal/v/{token_a}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/portal/montaz/{cislo}" and "wfk_portal" in ka.cookies
    t = ka.get(f"/portal/montaz/{cislo}").text
    assert "Vezmete tuto montáž?" in t and "Brno, Kounicova 1" in t and "interní" not in t and "Klíče u souseda" not in t
    assert "Klient</th>" not in t
    assert cislo in ka.get("/portal").text
    # Jih odmítne → výzva jde Severu
    r = ka.post(f"/portal/montaz/{cislo}/odpoved", data={"odpoved": "odmitnout", "duvod": "plno"}, follow_redirects=False)
    assert r.status_code == 303
    assert len(posta) == 2 and posta[1]["To"] == "sever@cety.cz"
    # Jih už odpovědět nemůže a cizí montáž v portálu nevidí jako svou
    t = ka.get(f"/portal/montaz/{cislo}").text
    assert "Odmítli jste" in t and "Vezmete tuto montáž?" not in t

    # Sever neodpoví včas → nikdo nepřijal, úkol pro toho, kdo poptal
    with db.spojeni() as conn:
        conn.execute("UPDATE montaz_vyzva SET lhuta = now() - interval '1 minute' WHERE ceta_id = %s", (b,))
        assert montaze.zpracuj_lhuty(conn) == 1
        m = conn.execute("SELECT * FROM montaz WHERE cislo = %s", (cislo,)).fetchone()
        assert m["stav"] == "nikdo"
        ukol = conn.execute("SELECT * FROM aktivita WHERE druh = 'ukol' AND nazev LIKE %s", (f"Montáž {cislo}%",)).fetchone()
        assert ukol and ukol["resitel"] == "admin@comfort-group.cz" and ukol["priorita"] == "vysoka"
    assert any("žádná četa nepřijala" in z["Subject"] for z in posta)

    # další četa: Snina (slovensky)
    admin.post(f"/montaze/{cislo}/poptat", data={"ceta": [str(c)], f"poradi_{c}": "1"})
    zprava_sk = [z for z in posta if z["To"] == "snina@cety.sk"][-1]
    assert "Dopyt na montáž" in zprava_sk["Subject"] and "Prijmite" in _text(zprava_sk)
    kc = novy_klient()
    kc.get(f"/portal/v/{_token(zprava_sk)}")
    t = kc.get(f"/portal/montaz/{cislo}").text
    assert 'lang="sk"' in t
    r = kc.post(f"/portal/montaz/{cislo}/odpoved", data={"odpoved": "prijmout", "nastup": "2027-02-16", "duvod": "OK"},
                follow_redirects=False)
    assert r.status_code == 303
    with db.spojeni() as conn:
        m = conn.execute("SELECT * FROM montaz WHERE cislo = %s", (cislo,)).fetchone()
        assert m["stav"] == "potvrzeno" and m["ceta_id"] == c and str(m["potvrzeno_od"]) == "2027-02-16"
        ak = conn.execute("SELECT a.*, t.kod FROM aktivita a JOIN ciselnik_hodnota t ON t.id = a.typ_id WHERE a.id = %s",
                          (m["aktivita_id"],)).fetchone()
        assert ak["kod"] == "montaz" and ak["cely_den"] and ak["stav"] == "otevreno" and "Čata Snina" in ak["nazev"]
        assert ak["konec"].astimezone(PRAHA).date() >= dt.date(2027, 2, 18)          # 3 pracovní dny od 16. 2.
    assert any("přijala četa Čata Snina" in z["Subject"] for z in posta)
    # přidělená četa vidí pokyny a kontakt na klienta
    t = kc.get(f"/portal/montaz/{cislo}").text
    assert "Klíče u souseda" in t and "Klient</th>" in t and "interní" not in t
    # zahájení v portálu → zakázka do stavu Montáž; fotky; dokončení → zakázka Dokončeno, událost hotovo
    kc.post(f"/portal/montaz/{cislo}/stav", data={"stav": "probiha"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM zakazka WHERE cislo = %s", (cislo_z,)).fetchone()["stav"] == "montaz"
    r = kc.post(f"/portal/montaz/{cislo}/fotky", files=[("fotky", ("hotovo.png", PNG, "image/png"))], follow_redirects=False)
    assert r.status_code == 303
    kc.post(f"/portal/montaz/{cislo}/stav", data={"stav": "dokonceno", "hlaseni": "chybí 2 lišty"})
    with db.spojeni() as conn:
        m = conn.execute("SELECT * FROM montaz WHERE cislo = %s", (cislo,)).fetchone()
        assert m["stav"] == "dokonceno" and m["hlaseni"] == "chybí 2 lišty" and m["dokonceno"]
        assert conn.execute("SELECT stav FROM zakazka WHERE cislo = %s", (cislo_z,)).fetchone()["stav"] == "dokonceno"
        assert conn.execute("SELECT stav FROM aktivita WHERE id = %s", (m["aktivita_id"],)).fetchone()["stav"] == "hotovo"
        fid = conn.execute("SELECT id FROM montaz_foto").fetchone()["id"]
    assert admin.get(f"/montaze/{cislo}/foto/{fid}").content == PNG
    assert kc.get(f"/portal/montaz/{cislo}/foto/{fid}").content == PNG
    assert ka.get(f"/portal/montaz/{cislo}/foto/{fid}").status_code == 404          # cizí četa fotky nevidí
    t = admin.get(f"/montaze/{cislo}").text
    assert "chybí 2 lišty" in t and "Neodpověděla včas" in t and "Odmítla" in t
    # panel souvislostí montáže
    p = admin.get(f"/api/panel?cesta=/montaze/{cislo}").text
    assert "Čata Snina" in p and cislo_z in p and "PŘIJALA" in p


def test_lhuta_v_pracovnich_dnech():
    patek = dt.datetime(2027, 1, 8, 10, 0, tzinfo=PRAHA)
    assert montaze.lhuta(patek, 2) == dt.datetime(2027, 1, 12, 10, 0, tzinfo=PRAHA)           # přes víkend
    pred_vanoci = dt.datetime(2026, 12, 23, 10, 0, tzinfo=PRAHA)
    assert montaze.lhuta(pred_vanoci, 2) == dt.datetime(2026, 12, 29, 10, 0, tzinfo=PRAHA)    # 24.–27. 12. volno


def test_prirazeni_napřimo_zruseni_a_prava(klient, admin, technik, prijem_zapnuty, novy_klient):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    a = _ceta("C-1", "Četa Jedna", "Brno", "", "+420 777 000 111")
    r = admin.post("/montaze/nova", data={"zakazka": cislo_z, "misto": "Brno", "termin_od": "2027-03-01"},
                   follow_redirects=False)
    cislo = r.headers["location"].split("/")[2].split("?")[0]
    admin.post(f"/montaze/{cislo}/priradit", data={"ceta_id": str(a), "nastup": "2027-03-02"})
    with db.spojeni() as conn:
        m = conn.execute("SELECT * FROM montaz WHERE cislo = %s", (cislo,)).fetchone()
        assert m["stav"] == "potvrzeno" and m["ceta_id"] == a and m["aktivita_id"]
    admin.post(f"/montaze/{cislo}/stav", data={"stav": "zruseno", "duvod": "klient odložil"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM aktivita WHERE id = %s", (m["aktivita_id"],)).fetchone()["stav"] == "zruseno"
    # výroba montáže vidí, ale nezakládá
    admin.post("/uzivatele/pozvat", data={"email": "dilna@comfort-group.cz", "jmeno": "Dílna", "role": ["vyroba"]})
    k = novy_klient()
    prihlas(k, "dilna@comfort-group.cz")
    assert k.get("/montaze").status_code == 200 and k.get(f"/montaze/{cislo}").status_code == 200
    assert k.post("/montaze/nova", data={"zakazka": cislo_z, "misto": "x"}).status_code == 403
    assert k.post(f"/montaze/{cislo}/stav", data={"stav": "koncept"}).status_code == 403
    # nepřihlášený do portálu → přihlašovací stránka
    anonym = novy_klient()
    r = anonym.get("/portal", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/portal/prihlaseni"
    assert anonym.get(f"/portal/montaz/{cislo}", follow_redirects=False).status_code == 303


def test_portal_prihlaseni_odkazem(klient, posta, novy_klient):
    klient.get("/zdravi")
    cid = _ceta("C-P", "Četa Portál", "Brno", "Portal@Cety.cz", "")
    k = novy_klient()
    # neznámý e-mail: stejná hláška, nic se neodešle
    r = k.post("/portal/prihlaseni", data={"email": "nikdo@nikde.cz"}, follow_redirects=True)
    assert "poslali jsme na něj odkaz" in r.text and not posta
    k.post("/portal/prihlaseni", data={"email": "portal@cety.cz"})
    assert len(posta) == 1 and posta[0]["To"] == "Portal@Cety.cz"
    token = re.search(r"/portal/vstup/([\w-]+)", _text(posta[0])).group(1)
    r = k.get(f"/portal/vstup/{token}", follow_redirects=False)
    assert r.headers["location"] == "/portal" and "Četa Portál" in k.get("/portal").text
    # odkaz je jednorázový
    k2 = novy_klient()
    assert k2.get(f"/portal/vstup/{token}", follow_redirects=False).headers["location"] == "/portal/prihlaseni?chyba=1"
    # nejvýš 5 odkazů za hodinu
    for _ in range(7):
        k.post("/portal/prihlaseni", data={"email": "portal@cety.cz"})
    assert len(posta) == 5
    # odhlásit všude (vyšší verze) / vyřazená četa → přihlášení neplatí
    with db.spojeni() as conn:
        from app import portal
        portal.odhlas_vsude(conn, "admin@comfort-group.cz", cid)
    assert k.get("/portal", follow_redirects=False).status_code == 303
