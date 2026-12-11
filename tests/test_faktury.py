"""Faktury z iDokladu: synchronizace (napodobené API), párování se zakázkou, brána zálohy, vystavení zálohy a doplatku."""
import pytest

from app import db, faktury, idoklad
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_raynet import _poptavka_z_formulare


def _doklad(i, cislo, objednavka, s_dph, uhrazeno, stav=0, popis="", ico="", zmena="2026-12-11T10:00:00"):
    return {"Id": i, "DocumentNumber": cislo, "OrderNumber": objednavka, "Description": popis, "VariableSymbol": cislo[-6:],
            "DateOfIssue": "2026-12-01", "DateOfMaturity": "2026-12-08", "DateOfPayment": "2026-12-05" if stav == 1 else None,
            "CurrencyId": 1, "PaymentStatus": stav, "DateLastChange": zmena,
            "PartnerAddress": {"CompanyName": "Stavby Novák s.r.o.", "IdentificationNumber": ico},
            "Prices": {"TotalWithoutVat": round(s_dph / 1.21, 2), "TotalWithVat": s_dph, "TotalPaid": uhrazeno}}


@pytest.fixture
def api(monkeypatch):
    stav = {"zalohova": [], "vydana": [], "dobropis": [], "vystaveno": [], "kontakty": []}
    monkeypatch.setattr(idoklad, "zapnuto", lambda: True)
    monkeypatch.setattr(idoklad, "seznam", lambda druh, zmeneno_od=None, vystaveno_od=None: list(stav[druh]))
    monkeypatch.setattr(faktury, "_meny", lambda: {1: "CZK"})
    monkeypatch.setattr(idoklad, "kontakt", lambda firma: stav["kontakty"].append(firma) or 77)

    def vystav(druh, partner, polozky, cislo_objednavky="", popis="", poznamka="", splatnost_dni=None):
        stav["vystaveno"].append((druh, partner, polozky, cislo_objednavky))
        castka = float(polozky[0]["cena_bez_dph"])
        return _doklad(900 + len(stav["vystaveno"]), f"ZF-{len(stav['vystaveno'])}", cislo_objednavky,
                       round(castka * 1.21, 2), 0, popis=popis)
    monkeypatch.setattr(idoklad, "vystav", vystav)
    return stav


def _zakazka(klient, technik, kod="OWF-26-0900"):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET kod_op = %s WHERE cislo = %s", (kod, cislo))
    technik.post(f"/poptavky/{cislo}/kalkulace/1/prijato")
    with db.spojeni() as conn:
        return conn.execute("SELECT cislo FROM zakazka").fetchone()["cislo"], kod


def test_synchronizace_parovani_a_brana(klient, admin, technik, prijem_zapnuty, api):  # noqa: F811
    cislo_z, kod = _zakazka(klient, technik)
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM zakazka WHERE cislo = %s", (cislo_z,)).fetchone()["stav"] == "ceka_zaloha"
    api["zalohova"] = [_doklad(1, "ZF20260001", kod, 60500, 0)]
    api["vydana"] = [_doklad(2, "FV20260001", "", 12100, 0, popis="Montáž – bez kódu")]
    r = admin.post("/faktury/synchronizovat", follow_redirects=False)
    assert "na%C4%8Dteno%202" in r.headers["location"]
    t = admin.get("/faktury").text
    assert "ZF20260001" in t and cislo_z in t and "po splatnosti" in t and "Bez zakázky" in t
    # záloha zaplacena → brána otevřená, zakázka v přípravě
    api["zalohova"] = [_doklad(1, "ZF20260001", kod, 60500, 60500, stav=1)]
    admin.post("/faktury/synchronizovat")
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM zakazka WHERE cislo = %s", (cislo_z,)).fetchone()
        assert z["zaloha_uhrazena"] and z["stav"] == "priprava" and z["zaloha_doklad"] == "ZF20260001"
        fid = conn.execute("SELECT id FROM faktura WHERE cislo = 'FV20260001'").fetchone()["id"]
    # ruční přiřazení nespárované faktury
    admin.post(f"/faktury/{fid}/zakazka", data={"zakazka": cislo_z})
    with db.spojeni() as conn:
        assert conn.execute("SELECT zakazka_id FROM faktura WHERE id = %s", (fid,)).fetchone()["zakazka_id"] == z["id"]
    admin.post("/faktury/synchronizovat")                                 # synchronizace přiřazení nepřepíše
    with db.spojeni() as conn:
        assert conn.execute("SELECT zakazka_id FROM faktura WHERE id = %s", (fid,)).fetchone()["zakazka_id"] == z["id"]
    assert technik.post(f"/faktury/{fid}/zakazka", data={"zakazka": ""}).status_code == 403
    assert "ZF20260001" in technik.get("/faktury").text


def test_vystaveni_zalohy_a_doplatku(klient, admin, technik, prijem_zapnuty, api):  # noqa: F811
    cislo_z, kod = _zakazka(klient, technik)
    d = admin.get(f"/zakazky/{cislo_z}").text
    assert "Fakturace" in d and "Vystavit zálohovou fakturu" in d
    assert admin.post(f"/zakazky/{cislo_z}/fakturovat", data={"ucel": "zaloha", "castka": "1000"}).status_code == 400
    r = admin.post(f"/zakazky/{cislo_z}/fakturovat", data={"ucel": "zaloha", "castka": "10 000,50", "potvrzeno": "1"},
                   follow_redirects=False)
    assert r.status_code == 303
    druh, partner, polozky, obj = api["vystaveno"][0]
    assert druh == "zalohova" and partner == 77 and obj == kod and float(polozky[0]["cena_bez_dph"]) == 10000.5
    assert polozky[0]["nazev"].startswith(f"Záloha na zakázku {cislo_z}")
    with db.spojeni() as conn:
        fz = faktury.fakturace_zakazky(conn, cislo_z)
    assert float(fz["zalohy"]) == pytest.approx(10000.5, abs=0.02) and fz["faktury"][0]["vystavil"] == "admin@comfort-group.cz"
    zbyva = float(fz["zbyva"])
    assert admin.post(f"/zakazky/{cislo_z}/fakturovat", data={"ucel": "doplatek", "castka": str(zbyva + 1000),
                                                              "potvrzeno": "1"}).status_code == 400
    admin.post(f"/zakazky/{cislo_z}/fakturovat", data={"ucel": "doplatek", "castka": f"{zbyva:.2f}", "potvrzeno": "1"})
    with db.spojeni() as conn:
        assert float(faktury.fakturace_zakazky(conn, cislo_z)["zbyva"]) < 0.05
    assert api["vystaveno"][1][0] == "vydana"


def test_parovani_podle_kodu():
    with db.spojeni() as conn:
        assert faktury.sparuj(conn, ["nic"], "") == (None, None, None)
