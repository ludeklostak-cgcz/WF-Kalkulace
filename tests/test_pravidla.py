"""Pravidla v Nastavení: SMS okno 8–18 jen v pracovní dny, vypínání pravidel, API pro Make."""
import datetime as dt

from app import pravidla
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_poptavky import obchod  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)
from test_vyroba import _zakazka

P = pravidla.PRAHA
VYCHOZI = {"aktivni": True, "parametry": {"od": "08:00", "do": "18:00", "jen_pracovni": True, "zeme": "CZ"}}


def _c(*a):
    return dt.datetime(*a, tzinfo=P)


def test_sms_okno_vychozi():
    ok = lambda t, **k: pravidla.sms_okno(ted=t, nastaveni=VYCHOZI, **k)  # noqa: E731
    assert ok(_c(2026, 12, 10, 9, 0)) == (True, _c(2026, 12, 10, 9, 0))           # čtvrtek ráno
    assert ok(_c(2026, 12, 10, 18, 0))[0]                                         # 18:00 ještě ano
    assert ok(_c(2026, 12, 10, 7, 30)) == (False, _c(2026, 12, 10, 8, 0))         # ráno počká na 8:00
    assert ok(_c(2026, 12, 10, 18, 1)) == (False, _c(2026, 12, 11, 8, 0))         # večer → další den
    assert ok(_c(2026, 12, 11, 19, 0)) == (False, _c(2026, 12, 14, 8, 0))         # pátek večer → pondělí
    assert ok(_c(2026, 12, 12, 10, 0)) == (False, _c(2026, 12, 14, 8, 0))         # sobota
    assert ok(_c(2026, 12, 23, 19, 0)) == (False, _c(2026, 12, 28, 8, 0))         # Vánoce 24.–26. + neděle
    assert ok(_c(2026, 10, 28, 10, 0)) == (False, _c(2026, 10, 29, 8, 0))         # 28. 10. svátek v ČR
    assert ok(_c(2026, 10, 28, 10, 0), zeme="SK")[0]                              # na Slovensku pracovní den
    assert ok(_c(2026, 8, 29, 10, 0), zeme="SK")[0] is False                       # 29. 8. svátek SR (sobota i tak)
    vikend = {"aktivni": True, "parametry": {**VYCHOZI["parametry"], "jen_pracovni": False}}
    assert pravidla.sms_okno(ted=_c(2026, 12, 12, 10, 0), nastaveni=vikend)[0]
    vyp = {"aktivni": False, "parametry": VYCHOZI["parametry"]}
    assert pravidla.sms_okno(ted=_c(2026, 12, 12, 23, 0), nastaveni=vyp)[0]
    assert pravidla.zeme_z_telefonu("+421 905 123 456") == "SK"
    assert pravidla.zeme_z_telefonu("00420777123456") == "CZ"
    assert pravidla.zeme_z_telefonu("777 123 456") is None


def test_stranka_ulozeni_a_audit(admin, obchod):  # noqa: F811
    r = admin.get("/nastaveni/pravidla")
    assert r.status_code == 200
    assert "Čas odesílání SMS" in r.text and "Brána zálohy" in r.text and 'data-href="/nastaveni/pravidla/sms_okno"' in r.text
    assert "08:00–18:00 · jen v pracovní dny · svátky CZ" in r.text
    assert "Brána zálohy" not in admin.get("/nastaveni/pravidla?oblast=sms").text
    assert "Čas odesílání SMS" not in admin.get("/nastaveni/pravidla?stav=pevne").text
    d = admin.get("/nastaveni/pravidla/kurz_cnb").text
    assert "pevné – mění se v programu" in d and "Uložit" not in d
    assert 'name="od"' in admin.get("/nastaveni/pravidla/sms_okno").text
    assert admin.get("/nastaveni/pravidla/neznamy").status_code == 404
    assert 'href="/nastaveni/pravidla"' in admin.get("/nastaveni").text
    assert obchod.get("/nastaveni/pravidla").status_code == 403
    assert obchod.post("/nastaveni/pravidla/sms_okno", data={"od": "07:00"}).status_code == 403
    r = admin.post("/nastaveni/pravidla/sms_okno", data={"aktivni": "1", "od": "7:30", "do": "17:00", "zeme": "CZ"},
                   follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/nastaveni/pravidla/sms_okno")
    assert pravidla.plati("sms_okno")
    assert pravidla.hodnota("sms_okno", "od") == "07:30" and pravidla.hodnota("sms_okno", "jen_pracovni") is False
    assert admin.post("/nastaveni/pravidla/sms_okno", data={"od": "18:00", "do": "08:00", "zeme": "CZ"}).status_code == 400
    assert admin.post("/nastaveni/pravidla/sms_okno", data={"od": "25:00", "do": "08:00", "zeme": "CZ"}).status_code == 400
    assert admin.post("/nastaveni/pravidla/ceta_odpoved", data={"pracovnich_dnu": "0"}).status_code == 400
    assert admin.post("/nastaveni/pravidla/ceta_odpoved", data={"pracovnich_dnu": "3"}).status_code == 200
    assert pravidla.hodnota("ceta_odpoved", "pracovnich_dnu") == 3
    assert admin.post("/nastaveni/pravidla/kurz_cnb", data={}).status_code == 409             # pevné
    assert admin.post("/nastaveni/pravidla/neznamy", data={}).status_code == 404
    assert "pravidlo" in admin.get("/audit").text
    admin.post("/nastaveni/pravidla/sms_okno/vychozi")
    assert pravidla.hodnota("sms_okno", "od") == "08:00"


def test_vychozi_hodnoty_bez_zaznamu(klient):
    assert pravidla.plati("nabidka_po_raynetu") is True       # výchozí bez DB záznamu


def test_api_sms_okno(admin, klient, monkeypatch):
    monkeypatch.setenv("PRIJEM_TOKEN", "tajne")
    assert klient.get("/api/pravidla/sms-okno").status_code == 401
    h = {"x-wfk-token": "tajne"}
    r = klient.get("/api/pravidla/sms-okno?cas=2026-12-11T19:00", headers=h).json()
    assert r == {"smi": False, "nejdrive": "2026-12-14T08:00+01:00", "zeme": "CZ", "pravidlo_zapnuto": True}
    r = klient.get("/api/pravidla/sms-okno?cas=2026-10-28T10:00&telefon=%2B421905111222", headers=h).json()
    assert r["smi"] is True and r["zeme"] == "SK"
    admin.post("/nastaveni/pravidla/sms_okno", data={"od": "08:00", "do": "18:00", "zeme": "CZ"})    # vypnuto
    assert klient.get("/api/pravidla/sms-okno?cas=2026-12-12T23:00", headers=h).json()["smi"] is True


def test_vypnuta_brana_zalohy_a_nabidka_bez_op(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    from test_vyroba import _poptavka_z_formulare
    zc = _zakazka(klient, technik, "schodiste", "OWF-26-0990", zaloha=False)
    assert technik.post(f"/zakazky/{zc}/stav", data={"stav": "ve_fronte"}).status_code == 409
    admin.post("/nastaveni/pravidla/brana_zalohy", data={})                       # vypnout
    assert pravidla.plati("brana_zalohy") is False
    assert technik.post(f"/zakazky/{zc}/stav", data={"stav": "ve_fronte"}).status_code == 200
    # nabídka bez obchodního případu
    cislo = _poptavka_z_formulare(klient, "stoly")
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano").status_code == 409
    admin.post("/nastaveni/pravidla/nabidka_po_raynetu", data={})
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano").status_code == 200
