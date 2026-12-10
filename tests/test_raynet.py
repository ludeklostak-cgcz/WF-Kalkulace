"""Přenos do Raynetu: klient, obchodní případ s parametry a položkami při schválení, nová verze, stav OP zpět."""
import json
import re

import pytest

from app import db, raynet
from app.raynet_pole import POLE, SPOLECNE
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_kalkulace_pc import DATA, PRIPADY, ulozit_ciselniky
from test_prijem import ODPOVEDI, posli, prijem_zapnuty  # noqa: F401  (fixture)


class FalesnyRaynet:
    """Paměťová náhrada Raynet API (jen volání, která aplikace používá)."""

    def __init__(self):
        self.firmy, self.osoby, self.op, self.ukoly, self.volani = {}, {}, {}, [], []
        self.dalsi = 500
        self.chyba = None

    def _id(self):
        self.dalsi += 1
        return self.dalsi

    def __call__(self, metoda, cesta, telo=None, params=None):
        self.volani.append((metoda, cesta))
        if self.chyba:
            raise raynet.Chyba(self.chyba)
        if cesta == "company/" and metoda == "GET":
            data = [f for f in self.firmy.values()
                    if (params.get("regNumber") and f.get("regNumber") == params["regNumber"])
                    or (params.get("primaryAddress-contactInfo.email")
                        and f["addresses"][0]["contactInfo"].get("email") == params["primaryAddress-contactInfo.email"])]
            return {"success": True, "data": [{"id": f["id"], "primaryAddress": {"contactInfo":
                                               f["addresses"][0]["contactInfo"]}} for f in data]}
        if cesta == "company/" and metoda == "PUT":
            i = self._id()
            self.firmy[i] = {**telo, "id": i}
            return {"success": True, "data": {"id": i}}
        if cesta == "person/" and metoda == "GET":
            return {"success": True, "data": [{"id": i} for i, o in self.osoby.items()
                                              if o["contactInfo"]["email"] == params["contactInfo.email"]]}
        if cesta == "person/" and metoda == "PUT":
            i = self._id()
            self.osoby[i] = telo
            return {"success": True, "data": {"id": i}}
        if cesta == "businessCase/" and metoda == "PUT":
            i = self._id()
            self.op[i] = {**telo, "id": i, "code": f"OWF-26-{len(self.op) + 100:04d}", "items": [], "status": "B_ACTIVE"}
            return {"success": True, "data": {"id": i}}
        if cesta == "businessCase/" and metoda == "GET":
            return {"success": True, "data": [{"id": o["id"]} for o in self.op.values() if o["code"] == params["code"]]}
        m = re.fullmatch(r"businessCase/(\d+)/(?:item/(?:(\d+)/)?)?", cesta)
        if m:
            op = self.op[int(m.group(1))]
            if metoda == "GET":
                return {"success": True, "data": op}
            if metoda == "POST":
                op["customFields"] = {**op.get("customFields", {}), **telo.get("customFields", {})}
                op.update({k: v for k, v in telo.items() if k != "customFields"})
                return {"success": True}
            if metoda == "PUT":
                op["items"].append({**telo, "id": self._id()})
                return {"success": True, "data": {"id": self.dalsi}}
            if metoda == "DELETE":
                op["items"] = [x for x in op["items"] if x["id"] != int(m.group(2))]
                return {"success": True}
        if cesta == "task/" and metoda == "PUT":
            self.ukoly.append(telo)
            return {"success": True, "data": {"id": self._id()}}
        raise AssertionError(f"Neočekávané volání {metoda} {cesta}")


@pytest.fixture
def ray(monkeypatch):
    f = FalesnyRaynet()
    monkeypatch.setenv("RAYNET_UZIVATEL", "lostak@wood-forte.eu")
    monkeypatch.setenv("RAYNET_KLIC", "test")
    monkeypatch.delenv("DISK_ZAPNUTO", raising=False)
    monkeypatch.setattr(raynet, "_volej", f)
    return f


def _poptavka_z_formulare(klient, produkt="schodiste"):
    pripad = json.loads((DATA / PRIPADY[produkt]).read_text(encoding="utf-8"))
    ulozit_ciselniky(produkt, pripad)
    v = posli(klient, ODPOVEDI[produkt]).json()
    assert v["kalkulace"]["verze"] == 1
    return v["cislo"]


def test_hodnoty_poli():
    assert raynet.hodnota_pole("ENUMERATION", ("Ano", "Ne"), "1") == "Ano"
    assert raynet.hodnota_pole("ENUMERATION", ("Stavebnice (přířez + spojovací mat.)", "Dodávka s montáží"),
                               "Stavebnice (přířez + spojovací materiál)") == "Stavebnice (přířez + spojovací mat.)"
    assert raynet.hodnota_pole("ENUMERATION", ("Pultová", "Sedlová"), "Mansardová") is None
    assert raynet.hodnota_pole("BIG_DECIMAL", (), "2 850") == 2850
    assert raynet.hodnota_pole("BOOLEAN", (), "0") is False
    assert raynet.hodnota_pole("DATE", (), "2027-05-15") == "2027-05-15"
    assert raynet.hodnota_pole("STRING", (), "-") is None
    # každý výrobek má typ OP a cenu / verzi / číslo poptávky ve společných polích
    for produkt in raynet.TYP_OP:
        assert POLE[produkt] and {"CENA_BEZ_DPH", "VERZE_KALKULACE", "POPTAVKA_ID"} <= set(SPOLECNE[produkt])


def test_schvaleni_prenese_op_a_nova_verze_ho_aktualizuje(klient, admin, technik, prijem_zapnuty, ray):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit", follow_redirects=False)
    assert r.status_code == 303 and "Raynetu" in r.headers["location"]
    (firma,) = ray.firmy.values()
    assert firma["name"] == "Svoboda Petr" and firma["person"] is True and firma["lastName"] == "Svoboda"
    (op,) = ray.op.values()
    assert op["businessCaseType"] == 140 and op["company"] == firma["id"] and op["owner"] == 2 and op["source"] == 73
    cf = op["customFields"]
    pole = {kl: n for kl, (n, _, _) in POLE["schodiste"].items()}
    spol = {kl: n for kl, (n, _, _) in SPOLECNE["schodiste"].items()}
    assert cf[pole["vyska_mm"]] == 2850 and cf[spol["POPTAVKA_ID"]] == cislo and cf[spol["VERZE_KALKULACE"]] == 1
    assert cf[spol["DOPRAVA_KM"]] == 168.2
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        k = conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s AND verze = 1", (p["id"],)).fetchone()
        z = conn.execute("SELECT raynet_id FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
    assert cf[spol["CENA_BEZ_DPH"]] == float(k["cena"])
    assert p["raynet_op_id"] == op["id"] and p["kod_op"] == op["code"] and p["raynet_verze"] == 1
    assert not p["raynet_chyba"] and z["raynet_id"] == firma["id"]
    radky = [x for x in k["vysledek"]["nabidka"] if x["zahrnout"] and x["cena"] > 0]
    assert len(op["items"]) == len(radky) and sum(x["price"] * x["count"] for x in op["items"]) == float(k["cena"])
    assert {x["taxRate"] for x in op["items"]} == {float(k["vysledek"]["vystup"]["dph_sazba"])}
    assert len(ray.ukoly) == 1 and ray.ukoly[0]["businessCase"] == op["id"] and ray.ukoly[0]["resolver"] == 4
    assert "odeslat nabídku V1" in ray.ukoly[0]["title"]
    # nabídku lze označit jako odeslanou (OP existuje)
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/odeslano").status_code == 200

    # nová verze se změněným parametrem → stejný OP, položky nahrazené
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nova")
    technik.post(f"/poptavky/{cislo}/parametry", data={"vyska_mm": "3000"})
    technik.post(f"/poptavky/{cislo}/kalkulace/2/prepocitat")
    technik.post(f"/poptavky/{cislo}/kalkulace/2/schvalit")
    assert len(ray.op) == 1 and len(ray.firmy) == 1
    with db.spojeni() as conn:
        k2 = conn.execute("SELECT k.* FROM kalkulace k JOIN poptavka p ON p.id = k.poptavka_id "
                          "WHERE p.cislo = %s AND verze = 2", (cislo,)).fetchone()
    assert op["customFields"][spol["VERZE_KALKULACE"]] == 2 and op["customFields"][pole["vyska_mm"]] == 3000
    assert sum(x["price"] * x["count"] for x in op["items"]) == float(k2["cena"])
    assert len(ray.ukoly) == 2 and "nová verze nabídky V2" in ray.ukoly[1]["title"]
    t = technik.get(f"/poptavky/{cislo}/kalkulace/2").text
    assert op["code"] in t and "s kalkulací V2" in t

    # výhra v Raynetu → poptávka vyhraná, přenesená verze přijatá
    op["status"] = "E_WIN"
    r = klient.post("/api/raynet/synchronizace", headers={"x-wfk-token": "tajny-klic"})
    assert r.status_code == 200 and r.json()["zmeny"] == [f"{cislo}: vyhráno (V2)"]
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        k2 = conn.execute("SELECT stav FROM kalkulace WHERE poptavka_id = %s AND verze = 2", (p["id"],)).fetchone()
    assert p["stav"] == "vyhrano" and k2["stav"] == "prijato" and p["raynet_stav"] == "E_WIN"


def test_chyba_raynetu_neblokuje_schvaleni(klient, admin, technik, prijem_zapnuty, ray):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    ray.chyba = "Raynet 503 nedostupný"
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit", follow_redirects=False)
    assert r.status_code == 303 and "nepoda" in r.headers["location"]
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        k = conn.execute("SELECT stav FROM kalkulace WHERE poptavka_id = %s", (p["id"],)).fetchone()
    assert k["stav"] == "schvaleno" and "503" in p["raynet_chyba"] and p["raynet_op_id"] is None
    assert "Poslední přenos do Raynetu se nepodařil" in technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    # zopakování tlačítkem
    ray.chyba = None
    technik.post(f"/poptavky/{cislo}/kalkulace/1/raynet")
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
    assert p["raynet_op_id"] and not p["raynet_chyba"] and len(ray.op) == 1
    # opakovaný přenos stejné verze: položky se nahradí, další úkol nevznikne
    technik.post(f"/poptavky/{cislo}/kalkulace/1/raynet")
    (op,) = ray.op.values()
    assert len(ray.ukoly) == 1 and len(op["items"]) == len({x["name"] for x in op["items"]})


def test_firma_s_kontaktni_osobou_a_existujici_op(klient, admin, technik, prijem_zapnuty, ray):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    # OP založený dřív (starý scénář v Make) – aplikace ho najde podle kódu a nezaloží nový
    ray.op[77] = {"id": 77, "code": "OWF-26-0077", "items": [{"id": 1, "name": "stará"}], "status": "B_ACTIVE",
                  "customFields": {}}
    with db.spojeni() as conn:
        conn.execute("UPDATE poptavka SET kod_op = 'OWF-26-0077' WHERE cislo = %s", (cislo,))
        conn.execute("UPDATE zakaznik SET typ = 'firma', nazev = 'Svoboda s.r.o.', ico = '27074358' "
                     "WHERE id = (SELECT zakaznik_id FROM poptavka WHERE cislo = %s)", (cislo,))
        zid = conn.execute("SELECT zakaznik_id FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()["zakaznik_id"]
        conn.execute("INSERT INTO kontakt (zakaznik_id, jmeno, email) VALUES (%s, 'Petr Svoboda', 'petr@example.cz')",
                     (zid,))
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    assert set(ray.op) == {77} and all(x["name"] != "stará" for x in ray.op[77]["items"])
    (firma,) = ray.firmy.values()
    assert firma["person"] is False and firma["regNumber"] == "27074358"
    (osoba,) = ray.osoby.values()
    assert osoba["lastName"] == "Svoboda" and osoba["relationship"]["company"] == firma["id"]


POTREBNE = {  # klíče, které čtou scénáře „Nabídka … – vygenerovat nabídku z OP“ (modul 5)
    "krov": "s_montazi montaz_dny montaznici plocha_strechy_m2 reziva_m3 konstrukce_vypocet provedeni_vypocet krokve_vypocet",
    "pergola": "s_montazi montaz_dny montaznici pocet_sloupu pudorys_m2",
    "carport": "s_montazi montaz_dny montaznici pocet_sloupu pudorys_m2 vaznice_profil krokve_profil snehova_oblast",
    "schodiste": "s_montazi montaz_dny montaznici rozmery stupnu drevo_vypocet tvar_vypocet konstrukce_vypocet tloustky "
                 "zabradli_bm",
    "postele": "s_montazi montaz_dny montaznici rozmer_matrace luzek drevo_vypocet typ_vypocet",
    "dvere": "s_montazi montaz_dny montaznici rozmery rozmer_kridla pocet_dveri drevo_vypocet typ_vypocet "
             "provedeni_vypocet zarubne_vypocet vypln_sklo tl_kridla_mm",
    "stoly": "s_montazi montaz_dny montaznici sortiment_vypocet pocet_stolu pocet_lavic rozmery_stolu rozmery_lavic "
             "drevo_vypocet povrch_vypocet",
    "akustika": "s_montazi montaz_dny montaznici sortiment_vypocet rozmery_souhrn reseni_vypocet plocha_celkem_m2 "
                "drevo_vypocet povrch_vypocet filc_vypocet",
}


def _jako_make(sloupce, klic):
    """Stejný výraz jako modul 5 scénářů Nabídka: pozice klíče = počet „|“ před prvním výskytem v join(klíče)."""
    klice, _, hodnoty = sloupce["valueRanges"][0]["values"]
    spojene = "|".join(klice)
    i = spojene.index(klic)
    pred = spojene[:i]
    poradi = len([x for x in pred.split("|") if x]) + 1      # split v Make vynechá prázdné části
    return hodnoty[poradi - 1] if poradi <= len(hodnoty) else None


@pytest.mark.parametrize("produkt", sorted(POTREBNE))
def test_vystup_pro_scenare_nabidka(produkt):
    from test_engine_pc import ENGINY, nacti
    from pathlib import Path
    data = Path(__file__).parent / "data"
    if produkt == "krov":
        from app.engine import krov
        d = json.loads((data / "krov_owf_26_0058.json").read_text(encoding="utf-8"))
        v = krov.spocitej(d["vstupy"], d["param"], d["cenik"], d["prace"], korekce=d.get("korekce"),
                          koeficienty=d.get("koeficienty"))
    else:
        assert produkt in ENGINY
        _, v = nacti(sorted(data.glob(f"{produkt}_*.json"))[0])
    sloupce = raynet.vystup_sloupce(v["vystup"])
    for klic in POTREBNE[produkt].split():
        assert klic in v["vystup"], f"{produkt}: engine nemá {klic}"
        assert _jako_make(sloupce, klic) == (1 if v["vystup"][klic] is True else 0 if v["vystup"][klic] is False
                                             else "" if v["vystup"][klic] is None else v["vystup"][klic]), klic


def test_vystup_api(klient, admin, technik, prijem_zapnuty, ray):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    (op,) = ray.op.values()
    assert klient.get(f"/api/raynet/vystup?op={op['id']}").status_code == 401
    r = klient.get(f"/api/raynet/vystup?op={op['id']}", headers={"x-wfk-token": "tajny-klic"})
    assert r.status_code == 200 and r.json()["verze"] == 1
    assert _jako_make(r.json(), "s_montazi") in (0, 1) and r.json()["vystup"]["s_montazi"] in (0, 1)
    assert klient.get("/api/raynet/vystup?op=999", headers={"x-wfk-token": "tajny-klic"}).status_code == 404
