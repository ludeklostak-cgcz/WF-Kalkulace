"""Reklamace a servis: založení ze zakázky (lhůta 30 dní u spotřebitele, záruka z předávacího protokolu), stavy,
vyřízení / zamítnutí, potvrzení klientovi (tisk, e-mail), četa a portál, kalendář, karta firmy, vyhodnocení, práva."""
import datetime as dt
import re

import pytest

from app import brany, db, vyhodnoceni
from app.pravidla import PRAHA
from conftest import prihlas
from test_faktury import _zakazka
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_montaze import PNG, _ceta
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


@pytest.fixture
def posta(monkeypatch):
    odeslane = []
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "email_odesli", lambda z: odeslane.append(z))
    return odeslane


def test_reklamace_od_prijeti_po_vyrizeni(klient, admin, technik, prijem_zapnuty, posta, novy_klient):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:
        z = conn.execute("SELECT z.id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                         "WHERE z.cislo = %s", (cislo_z,)).fetchone()
        conn.execute("UPDATE zakaznik SET typ = 'osoba', email = 'klient@seznam.cz' WHERE id = %s", (z["zakaznik_id"],))
        conn.execute("INSERT INTO protokol (cislo, druh, zakazka_id, zakaznik_id, stav, uzavreno, vytvoril) "
                     "VALUES ('PP-26-0001', 'predavaci', %s, %s, 'podepsano', '2026-03-10', 'test')", (z["id"], z["zakaznik_id"]))
    # nová reklamace ze zakázky: firma, místo, spotřebitel, záruka (předání + 24 měsíců)
    t = admin.get(f"/reklamace/nova?zakazka={cislo_z}").text
    assert "Nová reklamace" in t and 'name="spotrebitel" value="1" checked' in t and "2028-03-10" in t
    r = admin.post("/reklamace/nova", data={"firma_id": str(z["zakaznik_id"]), "zakazka": cislo_z, "nazev": "Praskající schod",
                                            "popis": "3. stupeň vrže a praská", "misto": "Brno", "prijato": "2026-12-01",
                                            "zpusob_uplatneni": "e-mailem", "pozadavek": "oprava", "spotrebitel": "1",
                                            "zaruka_do": "2028-03-10", "termin": "2026-12-18"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    cislo = r.headers["location"].split("/")[2].split("?")[0]
    assert cislo.startswith("RK-")
    with db.spojeni() as conn:
        s = conn.execute("SELECT * FROM servisni_pripad WHERE cislo = %s", (cislo,)).fetchone()
        assert str(s["lhuta"]) == "2026-12-31" and s["spotrebitel"] and s["resitel"] == "admin@comfort-group.cz"
        ak = conn.execute("SELECT a.*, t.kod FROM aktivita a JOIN ciselnik_hodnota t ON t.id = a.typ_id WHERE a.id = %s",
                          (s["aktivita_id"],)).fetchone()
        assert ak["kod"] == "servis" and ak["zacatek"].astimezone(PRAHA).date() == dt.date(2026, 12, 18)
    t = admin.get(f"/reklamace/{cislo}").text
    assert "v záruce" in t and "spotřebitel" in t
    # potvrzení o přijetí: tisk a e-mail
    t = admin.get(f"/reklamace/{cislo}/potvrzeni?druh_p=prijeti").text
    assert "Potvrzení o přijetí reklamace" in t and "1. 12. 2026" in t and "31. 12. 2026" in t and "oprava" in t
    admin.post(f"/reklamace/{cislo}/potvrzeni", data={"druh_p": "prijeti"})
    assert posta[-1]["To"] == "klient@seznam.cz" and "přijetí reklamace" in posta[-1]["Subject"]
    # vyřízení potvrzení zatím nejde
    assert admin.post(f"/reklamace/{cislo}/potvrzeni", data={"druh_p": "vyrizeni"}).status_code == 409

    # četa: přidělení → e-mail + SMS s odkazem do portálu; četa nahlásí hotovo a nahraje fotku
    c = _ceta("C-S", "Servisní četa", "Brno", "servis@cety.cz", "+420 602 000 000")
    r = admin.post(f"/reklamace/{cislo}/ceta", data={"ceta_id": str(c)}, follow_redirects=False)
    assert "SMS" in r.headers["location"] or "SMS" in admin.get(r.headers["location"]).text
    assert posta[-1]["To"] == "servis@cety.cz" and f"/portal/servis/{cislo}" in posta[-1].get_body(("plain",)).get_content()
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM servisni_pripad WHERE cislo = %s", (cislo,)).fetchone()["stav"] == "v_reseni"
    k = novy_klient()
    k.post("/portal/prihlaseni", data={"email": "servis@cety.cz"})
    token = re.search(r"/portal/vstup/([\w-]+)", posta[-1].get_body(("plain",)).get_content()).group(1)
    k.get(f"/portal/vstup/{token}")
    assert cislo in k.get("/portal").text
    t = k.get(f"/portal/servis/{cislo}").text
    assert "Praskající schod" in t and "3. stupeň vrže" in t
    k.post(f"/portal/servis/{cislo}/fotky", files=[("fotky", ("vada.png", PNG, "image/png"))])
    k.post(f"/portal/servis/{cislo}/hlaseni", data={"hotovo": "1", "hlaseni": "stupeň přišroubován"})
    assert any("hlásí hotovo" in z_["Subject"] for z_ in posta)
    # jiná četa zásah nevidí
    _ceta("C-X", "Cizí četa", "Brno", "cizi@cety.cz", "")
    k2 = novy_klient()
    k2.post("/portal/prihlaseni", data={"email": "cizi@cety.cz"})
    token2 = re.search(r"/portal/vstup/([\w-]+)", posta[-1].get_body(("plain",)).get_content()).group(1)
    k2.get(f"/portal/vstup/{token2}")
    assert k2.get(f"/portal/servis/{cislo}").status_code == 404

    # vyřízení s náklady → potvrzení o vyřízení, událost hotovo, náklady ve vyhodnocení zakázky
    admin.post(f"/reklamace/{cislo}/stav", data={"stav": "vyrizeno", "zpusob_vyrizeni": "oprava",
                                                 "vyrizeni": "stupeň přišroubován a podložen", "vyrizeno": "2026-12-19",
                                                 "naklady": "2 500"})
    with db.spojeni() as conn:
        s = conn.execute("SELECT * FROM servisni_pripad WHERE cislo = %s", (cislo,)).fetchone()
        assert s["stav"] == "vyrizeno" and s["uznano"] and s["naklady"] == 2500 and str(s["vyrizeno"]) == "2026-12-19"
        assert conn.execute("SELECT stav FROM aktivita WHERE id = %s", (s["aktivita_id"],)).fetchone()["stav"] == "hotovo"
        v = vyhodnoceni.zakazka(conn, cislo_z)
    assert any(r_["klic"] == "servis" and r_["skutecnost"] == 2500 for r_ in v["radky"])
    t = admin.get(f"/reklamace/{cislo}/potvrzeni?druh_p=vyrizeni").text
    assert "vyřídili dne 19. 12. 2026" in t and "Doba vyřízení: 18 dní" in t
    # karta firmy, zakázka, panel
    assert cislo in admin.get(f"/firmy/{z['zakaznik_id']}?tab=reklamace").text
    assert cislo in admin.get(f"/zakazky/{cislo_z}").text
    assert "Servisní četa" in admin.get(f"/api/panel?cesta=/reklamace/{cislo}").text


def test_zamitnuti_servis_a_prava(klient, admin, technik, prijem_zapnuty, novy_klient):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:
        fid = conn.execute("SELECT p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s",
                           (cislo_z,)).fetchone()["zakaznik_id"]
        conn.execute("UPDATE zakaznik SET typ = 'firma' WHERE id = %s", (fid,))
    r = admin.post("/reklamace/nova", data={"firma_id": str(fid), "nazev": "Odstín", "popis": "jiný odstín"}, follow_redirects=False)
    cislo = r.headers["location"].split("/")[2].split("?")[0]
    with db.spojeni() as conn:
        s = conn.execute("SELECT * FROM servisni_pripad WHERE cislo = %s", (cislo,)).fetchone()
        assert not s["spotrebitel"] and s["lhuta"] is None                     # podnikatel: bez zákonné lhůty
    # zamítnutí bez zdůvodnění nejde
    assert admin.post(f"/reklamace/{cislo}/stav", data={"stav": "zamitnuto", "zpusob_vyrizeni": "zamitnuto"}).status_code == 400
    admin.post(f"/reklamace/{cislo}/stav", data={"stav": "zamitnuto", "zpusob_vyrizeni": "zamitnuto",
                                                 "vyrizeni": "odstín odpovídá vzorku ze smlouvy"})
    t = admin.get(f"/reklamace/{cislo}/potvrzeni?druh_p=vyrizeni").text
    assert "Zamítnuto" in t and "Českou obchodní inspekci" in t
    # servis: pozáruční, placený
    r = admin.post("/servis/nova", data={"firma_id": str(fid), "nazev": "Roční prohlídka pergoly", "typ": "udrzba",
                                         "placeny": "1", "cena": "1 500", "termin": "2027-04-01"}, follow_redirects=False)
    cs = r.headers["location"].split("/")[2].split("?")[0]
    assert cs.startswith("SV-")
    admin.post(f"/servis/{cs}/stav", data={"stav": "vyrizeno", "zpusob_vyrizeni": "provedeno"})
    with db.spojeni() as conn:
        s = conn.execute("SELECT * FROM servisni_pripad WHERE cislo = %s", (cs,)).fetchone()
        assert s["stav"] == "vyrizeno" and s["placeny"] and s["cena"] == 1500 and s["uznano"] is None
    assert admin.get(f"/reklamace/{cs}").status_code == 404                     # servis není pod /reklamace
    assert "Roční prohlídka" in admin.get("/servis?stav=vse").text
    # výroba čte, nezakládá; čtenář bez přístupu do servisu nemá… (výchozí matice: čte)
    admin.post("/uzivatele/pozvat", data={"email": "dilna@comfort-group.cz", "jmeno": "Dílna", "role": ["vyroba"]})
    k = novy_klient()
    prihlas(k, "dilna@comfort-group.cz")
    assert k.get("/reklamace").status_code == 200 and k.get(f"/reklamace/{cislo}").status_code == 200
    assert k.post("/reklamace/nova", data={"firma_id": str(fid), "nazev": "x"}).status_code == 403
    assert k.post(f"/servis/{cs}/stav", data={"stav": "zruseno"}).status_code == 403
