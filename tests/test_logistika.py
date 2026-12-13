"""Logistika: přeprava k zakázce, poptávka více dopravcům, nabídky, výběr a objednávka, stavy, náklady, práva."""
import pytest

from app import brany, db
from test_faktury import _zakazka
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def _dopravce(nazev, email):
    with db.spojeni() as conn:
        fid = conn.execute("INSERT INTO zakaznik (typ, nazev, email, vytvoril) VALUES ('firma', %s, %s, 'test') RETURNING id",
                           (nazev, email)).fetchone()["id"]
        conn.execute("INSERT INTO firma_vztah (firma_id, vztah_id) SELECT %s, id FROM ciselnik_hodnota "
                     "WHERE ciselnik = 'vztah_firmy' AND kod = 'dopravce'", (fid,))
        return fid


def _nova(admin, cislo_z):
    r = admin.get(f"/logistika/nova?zakazka={cislo_z}")
    assert r.status_code == 200 and "Expedice zakázky" in r.text
    with db.spojeni() as conn:
        misto = conn.execute("SELECT p.misto FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s",
                             (cislo_z,)).fetchone()["misto"]
    if misto:
        assert misto in r.text
    r = admin.post("/logistika/nova", data={"typ": "expedice", "zakazka": cislo_z, "odkud": "WOOD FORTE – Rýmařov",
                                            "kam": misto or "Brno, Kounicova 1", "nakladka_od": "2027-01-11",
                                            "naklad": "Krov – 14 svazků", "hmotnost_kg": "6 500", "palet": "14",
                                            "delka_m": "12,5", "pozadavky": ["hydraulicka_ruka", "avizo"]},
                   follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"].split("/")[2].split("?")[0]


def test_preprava_od_poptavky_po_doruceni(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    cislo = _nova(admin, cislo_z)
    assert cislo.startswith("PR-")
    a = _dopravce("Kamion Novák s.r.o.", "nabidky@kamion.cz")
    b = _dopravce("Rychlá doprava", "")
    t = admin.get(f"/logistika/{cislo}").text
    assert "Kamion Novák" in t and "Hydraulická ruka" in t and "(bez e-mailu)" in t
    # bez Microsoft 365: poptávka se zapíše, odeslání pak z aplikace (okno Odeslat e-mailem)
    r = admin.post(f"/logistika/{cislo}/poptat", data={"dopravce": [str(a), str(b)]}, follow_redirects=False)
    assert "Neodesl%C3%A1no" in r.headers["location"]
    t = admin.get(f"/logistika/{cislo}").text
    assert "/email/napsat?ucel=preprava_poptavka&id=" in t and "mailto:" not in t
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM preprava WHERE cislo = %s", (cislo,)).fetchone()
        assert p["stav"] == "poptano" and p["hmotnost_kg"] == 6500 and p["pozadavky"] == ["hydraulicka_ruka", "avizo"]
        n = {r["dopravce_id"]: r["id"] for r in conn.execute("SELECT * FROM preprava_nabidka WHERE preprava_id = %s",
                                                             (p["id"],)).fetchall()}
    admin.post(f"/logistika/nabidka/{n[a]}", data={"cena": "12 000", "mena": "CZK", "termin": "2027-01-12"})
    admin.post(f"/logistika/nabidka/{n[b]}", data={"cena": "9500", "mena": "CZK", "termin": "2027-01-13"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM preprava WHERE id = %s", (p["id"],)).fetchone()["stav"] == "nabidky"
    assert "(nejlevnější)" in admin.get(f"/logistika/{cislo}").text
    r = admin.post(f"/logistika/nabidka/{n[b]}/vybrat", data={"odeslat": "1"}, follow_redirects=False)
    assert r.headers["location"] == f"/email/napsat?ucel=preprava&id={cislo}"       # dopravce bez e-mailu → okno
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM preprava WHERE id = %s", (p["id"],)).fetchone()
        assert p["stav"] == "objednano" and p["dopravce_id"] == b and p["cena_sjednana"] == 9500
        assert str(p["vykladka"]) == "2027-01-13"
        stavy = {r["dopravce_id"]: r["stav"] for r in conn.execute("SELECT * FROM preprava_nabidka WHERE preprava_id = %s",
                                                                   (p["id"],)).fetchall()}
        assert stavy == {a: "nevybrano", b: "vybrano"}
    # objednávka přepravy jako PDF sestava
    r = admin.get(f"/sestavy/objednavka_prepravy.pdf?id={p['id']}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    t = admin.get(f"/logistika/{cislo}").text
    assert "Poslat objednávku dopravci" in t and "Objednávka přepravy" in t
    # naloženo → doručeno se skutečnou cenou → náklady u zakázky
    admin.post(f"/logistika/{cislo}/stav", data={"stav": "nalozeno"})
    admin.post(f"/logistika/{cislo}/stav", data={"stav": "doruceno", "cena_skutecna": "9 800"})
    t = admin.get(f"/zakazky/{cislo_z}").text
    assert "Doprava" in t and cislo in t and "9\xa0800,00 CZK" in t
    assert admin.post(f"/logistika/{cislo}", data={"odkud": "x", "kam": "y"}).status_code == 409
    t = admin.get("/logistika?stav=vse").text
    assert cislo in t and "Doručeno" in t
    r = admin.get("/sestavy/prehled_preprav.xlsx?id=vse")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_poptavka_emailem_a_prava(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    poslane = []
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "email_odesli", lambda z: poslane.append(z))
    cislo_z, _ = _zakazka(klient, technik)
    cislo = _nova(admin, cislo_z)
    a = _dopravce("Kamion Novák s.r.o.", "nabidky@kamion.cz")
    r = admin.post(f"/logistika/{cislo}/poptat", data={"dopravce": [str(a)], "text": "Prosíme do čtvrtka."},
                   follow_redirects=False)
    assert "odesl%C3%A1na%20e-mailem" in r.headers["location"]
    assert poslane[0]["To"] == "nabidky@kamion.cz" and cislo in poslane[0]["Subject"]
    telo = poslane[0].get_body(("plain",)).get_content()
    assert "Prosíme do čtvrtka." in telo and "6500 kg" in telo and "Hydraulická ruka" in telo
    with db.spojeni() as conn:
        nid = conn.execute("SELECT id FROM preprava_nabidka").fetchone()["id"]
    admin.post(f"/logistika/nabidka/{nid}", data={"cena": "11000"})
    admin.post(f"/logistika/nabidka/{nid}/vybrat", data={"odeslat": "1"})
    assert len(poslane) == 2 and poslane[1]["Subject"] == f"Objednávka přepravy {cislo}"
    assert any(c.get_content_type() == "application/pdf" for c in poslane[1].iter_attachments())
    # technik logistiku jen čte
    assert technik.get("/logistika").status_code == 200
    assert technik.post("/logistika/nova", data={"odkud": "a", "kam": "b"}).status_code == 403
    assert technik.post(f"/logistika/{cislo}/stav", data={"stav": "zruseno"}).status_code == 403
    # hromadné zrušení
    with db.spojeni() as conn:
        pid = conn.execute("SELECT id FROM preprava WHERE cislo = %s", (cislo,)).fetchone()["id"]
    admin.post("/hromadne/preprava/zrusit", data={"ids": [str(pid)], "zpet": "/logistika"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM preprava WHERE id = %s", (pid,)).fetchone()["stav"] == "zruseno"
    assert "Dopravci" in admin.get("/logistika/dopravci").text


def test_neplatne_vstupy(admin):
    assert admin.post("/logistika/nova", data={"odkud": "", "kam": "b"}).status_code == 400
    assert admin.post("/logistika/nova", data={"odkud": "a", "kam": "b", "zakazka": "Z-99-9999"}).status_code == 400
    assert admin.post("/logistika/nova", data={"odkud": "a", "kam": "b", "nakladka_od": "2027-02-02",
                                               "nakladka_do": "2027-02-01"}).status_code == 400
    assert admin.get("/logistika/nova?zakazka=Z-99-9999").status_code == 404
    assert admin.get("/logistika/PR-00-0000").status_code == 404
