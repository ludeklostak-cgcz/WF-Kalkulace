"""Přepočty kalkulace v aplikaci: změny parametrů, varianty, korekce, koeficienty, vlastní položky, ceník, schválení.

Invariant po každém kroku: uložená cena každé verze = engine(uložené vstupy verze, její korekce a koeficienty,
aktuální ceník v okamžiku přepočtu) + vlastní položky. Hlavně: úprava nebo schválení jedné varianty nesmí převzít
parametry, které technik mezitím změnil pro jinou variantu.
"""
import json
import random
from pathlib import Path

import pytest

from app import db, kalkulace as kk
from app.engine import produkty
from test_kalkulace import cenik_krovu, poptavka_krovu, technik  # noqa: F401  (fixture)
from test_kalkulace_pc import formular, ulozit_ciselniky

DATA = Path(__file__).parent / "data"


def _pripad(produkt):
    soubor = {"pergola": "pergola_sablona_v11.json", "carport": "carport_owf_26_0061.json",
              "schodiste": "schodiste_sablona_v1.json", "stoly": "stoly_sablona_v1.json"}[produkt]
    return json.loads((DATA / soubor).read_text(encoding="utf-8"))


def _verze():
    with db.spojeni() as conn:
        return {r["verze"]: r for r in conn.execute("SELECT * FROM kalkulace ORDER BY verze")}


def _engine_cena(produkt, k):
    """Přepočet verze mimo aplikaci: stejné vstupy, korekce, koeficienty a aktuální číselníky z databáze."""
    with db.spojeni() as conn:
        param, material, prace, _ = kk.ciselniky(conn, produkt)
    v = {x: h for x, h in k["vstupy"].items() if not x.startswith("_")}
    vys = produkty.engine(produkt).spocitej(v, param, material, prace, korekce=k["korekce"],
                                            koeficienty=k["koeficienty"])
    return vys["vystup"]["cena_bez_dph"] + sum(round((x.get("mnozstvi") or 1) * x["cena"], 2)
                                                for x in (k["volne_polozky"] or []))


def _over_vse(produkt):
    for verze, k in _verze().items():
        assert abs(float(k["cena"]) - _engine_cena(produkt, k)) < 0.5, f"V{verze}: uložená cena nesedí s výpočtem"
        assert float(k["cena"]) == k["vysledek"]["vystup"]["cena_bez_dph"]


def test_varianty_s_jinymi_parametry(technik):  # noqa: F811
    produkt = "pergola"
    pripad = _pripad(produkt)
    ulozit_ciselniky(produkt, pripad)
    cislo = poptavka_krovu(technik, produkt)
    zaklad = formular(produkt, pripad["vstupy"])
    assert technik.post(f"/poptavky/{cislo}/parametry", data=zaklad, follow_redirects=False).status_code == 303
    assert technik.post(f"/poptavky/{cislo}/kalkulace", follow_redirects=False).status_code == 303
    v1 = _verze()[1]
    assert float(v1["cena"]) == pripad["ocekavano"]["celkem"]
    assert "Parametry poptávky se od této verze liší" not in technik.get(f"/poptavky/{cislo}/kalkulace/1").text

    # varianta B: jiný materiál → V2
    technik.post(f"/poptavky/{cislo}/parametry", data={**zaklad, "material": "Modřín"})
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Parametry poptávky se od této verze liší" in t and "Materiál" in t
    r = technik.post(f"/poptavky/{cislo}/kalkulace/1/nova", data={"varianta": "Modřín"}, follow_redirects=False)
    assert r.headers["location"].startswith(f"/poptavky/{cislo}/kalkulace/2")
    vv = _verze()
    assert vv[2]["vstupy"]["material"] == "Modřín" and vv[2]["varianta"] == "Modřín"
    assert float(vv[2]["cena"]) != float(vv[1]["cena"])
    assert "Parametry poptávky se od této verze liší" not in technik.get(f"/poptavky/{cislo}/kalkulace/2").text

    # korekce, koeficient, texty a vlastní položka na V1 – V1 si drží svůj materiál
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"z_D04": "0", "koef_A": "1,6"})
    technik.post(f"/poptavky/{cislo}/kalkulace/1/volne",
                 data={"vp_nazev": "Zahradní lampa", "vp_mnozstvi": "2", "vp_cena": "1500", "vp_naklad": "900"})
    vv = _verze()
    assert vv[1]["vstupy"]["material"] == "KVH smrk"
    assert vv[1]["koeficienty"] == {"A": 1.6} and vv[1]["korekce"]["D04"]["vypnuto"]
    _over_vse(produkt)

    # schválení V1 = čerstvý výpočet se vstupy V1, ne s parametry varianty B
    cena_v1 = float(vv[1]["cena"])
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit", follow_redirects=False).status_code == 303
    vv = _verze()
    assert vv[1]["stav"] == "schvaleno" and float(vv[1]["cena"]) == cena_v1
    assert vv[1]["vstupy"]["material"] == "KVH smrk"
    # schválená verze se nemění
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"z_D04": "1"}).status_code == 409
    assert technik.post(f"/poptavky/{cislo}/kalkulace/1/prepocitat").status_code == 409

    # změna ceníku: koncept V2 po přepočtu zdraží, schválená V1 drží cenu
    zdrazeny = json.loads(json.dumps(pripad))
    for c in zdrazeny["cenik"].values():
        if c["klic_volby"] == "Řezivo|Modřín":
            c["cena_mj"] = c["cena_mj"] * 1.2
    ulozit_ciselniky(produkt, zdrazeny)
    cena_v2 = float(_verze()[2]["cena"])
    technik.post(f"/poptavky/{cislo}/kalkulace/2/prepocitat")
    vv = _verze()
    assert float(vv[2]["cena"]) > cena_v2 and float(vv[1]["cena"]) == cena_v1
    _over_vse(produkt)

    # porovnání variant ukazuje změněný parametr
    t = technik.get(f"/poptavky/{cislo}/porovnani", params={"a": 1, "b": 2}).text
    assert "Modřín" in t and "KVH smrk" in t

    # nová verze z V1 přebírá korekce, koeficienty i vlastní položky, ale aktuální parametry (Modřín)
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nova", data={"varianta": ""})
    v3 = _verze()[3]
    assert v3["korekce"] == vv[1]["korekce"] and v3["koeficienty"] == {"A": 1.6}
    assert v3["volne_polozky"] == vv[1]["volne_polozky"] and v3["vstupy"]["material"] == "Modřín"
    _over_vse(produkt)


def test_najezd_ze_vzdalenosti_se_dopocita_i_ve_verzi(technik):  # noqa: F811
    """Nájezd čety dopočtený ze vzdálenosti se při úpravě verze počítá znovu (podle dnů montáže po korekci)."""
    produkt = "pergola"
    pripad = _pripad(produkt)
    ulozit_ciselniky(produkt, pripad)
    cislo = poptavka_krovu(technik, produkt)
    data = formular(produkt, {**pripad["vstupy"], "najezd_km": None, "vzdalenost_km": 80.0})
    technik.post(f"/poptavky/{cislo}/parametry", data=data)
    technik.post(f"/poptavky/{cislo}/kalkulace")
    v1 = _verze()[1]
    assert v1["vstupy"].get(kk.NAJEZD_AUTO) == 1 and v1["vstupy"]["najezd_km"] > 0
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"koef_H": "1,5"})
    v1b = _verze()[1]
    assert v1b["vstupy"]["najezd_km"] == v1["vstupy"]["najezd_km"] and v1b["vstupy"].get(kk.NAJEZD_AUTO) == 1
    assert "Parametry poptávky se od této verze liší" not in technik.get(f"/poptavky/{cislo}/kalkulace/1").text


@pytest.mark.parametrize("produkt", ["pergola", "carport", "schodiste", "stoly"])
def test_nahodne_sekvence_uprav(produkt, technik):  # noqa: F811
    """Náhodné sekvence kroků technika; po každém kroku sedí všechny verze s výpočtem a schválené se nemění."""
    pripad = _pripad(produkt)
    ulozit_ciselniky(produkt, pripad)
    cislo = poptavka_krovu(technik, produkt)
    zaklad = dict(pripad["vstupy"])
    technik.post(f"/poptavky/{cislo}/parametry", data=formular(produkt, zaklad))
    technik.post(f"/poptavky/{cislo}/kalkulace")
    definice = produkty.definice(produkt)
    volby = [(k, p) for k, p in definice.PARAMETRY.items() if p.typ == "volba" and p.volby]
    rozmery = [k for k, p in definice.PARAMETRY.items() if p.typ == "cislo" and isinstance(zaklad.get(k), (int, float))
               and zaklad.get(k) and k.endswith("_mm")]
    r = random.Random(f"toky-{produkt}")
    schvalene = {}
    for krok in range(20):
        vv = _verze()
        pred = {c: k["vstupy"] for c, k in vv.items()}
        verze = r.choice(sorted(vv))
        akce = r.choice(["parametr", "parametr", "prepocitat", "korekce", "koeficient", "nova", "volne", "schvalit"])
        if akce == "parametr":
            if r.random() < 0.5 and volby:
                k, par = r.choice(volby)
                zaklad[k] = r.choice(par.volby)
            elif rozmery:
                k = r.choice(rozmery)
                zaklad[k] = float(round(pripad["vstupy"][k] * r.choice([0.8, 1.0, 1.2, 1.5])))
            technik.post(f"/poptavky/{cislo}/parametry", data=formular(produkt, zaklad))
        elif akce == "prepocitat":
            technik.post(f"/poptavky/{cislo}/kalkulace/{verze}/prepocitat")
        elif akce == "korekce":
            kod = r.choice([x["kod"] for x in vv[verze]["vysledek"]["polozky"]])
            technik.post(f"/poptavky/{cislo}/kalkulace/{verze}/korekce",
                         data=r.choice([{f"z_{kod}": "0"}, {f"m_{kod}": "3", f"d_{kod}": "test"}, {f"c_{kod}": "250"}]))
        elif akce == "koeficient":
            sekce = r.choice(sorted(vv[verze]["vysledek"]["sekce"]))
            technik.post(f"/poptavky/{cislo}/kalkulace/{verze}/korekce", data={f"koef_{sekce}": "1,45"})
        elif akce == "nova":
            technik.post(f"/poptavky/{cislo}/kalkulace/{verze}/nova", data={"varianta": f"var {krok}"})
        elif akce == "volne":
            technik.post(f"/poptavky/{cislo}/kalkulace/{verze}/volne",
                         data={"vp_nazev": "Příplatek", "vp_cena": "990", "vp_naklad": "500"})
        elif akce == "schvalit":
            technik.post(f"/poptavky/{cislo}/kalkulace/{verze}/schvalit")
        vv = _verze()
        for c, k in vv.items():
            if c in pred and not (akce == "prepocitat" and c == verze):
                assert k["vstupy"] == pred[c], f"krok {krok} {akce} V{verze}: změnily se vstupy V{c}"
            if k["stav"] == "schvaleno":
                schvalene.setdefault(c, (float(k["cena"]), k["vstupy"], k["korekce"]))
                assert (float(k["cena"]), k["vstupy"], k["korekce"]) == schvalene[c], f"schválená V{c} se změnila"
        _over_vse(produkt)


def _formular_casti(cast):
    return {k: (str(int(h)) if isinstance(h, float) and h.is_integer() else str(h)) for k, h in cast.items()
            if h not in (None, "")}


def test_krov_z_vice_casti_varianty(cenik_krovu, technik):  # noqa: F811
    """Krov z více částí v aplikaci: cena = engine, změna části → upozornění, korekce drží části verze,
    přepočet bere nové části, nová verze je přebírá, smazání části se projeví jen po přepočtu."""
    from test_kalkulace import PRIPAD, formular_parametru
    from app.engine import krov
    cislo = poptavka_krovu(technik)
    zaklad = {k: h for k, h in PRIPAD["vstupy"].items() if k in krov_parametry().PARAMETRY}
    zaklad.update(krytina="Pálená taška", r_krytina=0, r_latovani=1, montazniku=3.0, najezd_km=400.0)
    technik.post(f"/poptavky/{cislo}/parametry", data=formular_parametru(zaklad))
    casti = [{"nazev_casti": "Garáž", "tvar_strechy": "Pultová", "delka_mm": 6000.0, "sirka_mm": 4000.0,
              "sklon_st": 8.0, "krytina": "Plechová falcovaná"},
             {"nazev_casti": "Zádveří", "tvar_strechy": "Valbová", "delka_mm": 3500.0, "sirka_mm": 2500.0,
              "sklon_st": 40.0, "krytina": "Asfaltový šindel"}]
    for n, c in enumerate(casti, start=2):
        technik.post(f"/poptavky/{cislo}/casti", data={"nazev": c["nazev_casti"]})
        technik.post(f"/poptavky/{cislo}/casti/{n}", data=_formular_casti(c))
    technik.post(f"/poptavky/{cislo}/kalkulace")

    def ocekavana(vstupy):
        with db.spojeni() as conn:
            param, material, prace, _ = kk.ciselniky(conn, "krov")
        v = {k: h for k, h in vstupy.items() if not k.startswith("_")}
        return krov.spocitej(v, param, material, prace)

    v1 = _verze()[1]
    assert [c["nazev_casti"] for c in v1["vstupy"]["casti"]] == ["Garáž", "Zádveří"]
    e = ocekavana(v1["vstupy"])
    assert float(v1["cena"]) == e["vystup"]["cena_bez_dph"]
    # krytina není v dodávce, ale podklad se řídí krytinou každé části (bednění pod falc i šindel)
    podklady = {p["kod"]: p["cenik_id"] for p in v1["vysledek"]["polozky"] if p["kod"].startswith("D02")}
    assert len(podklady) == 3 and "chybí" not in podklady.values()

    # varianta: garáž se sklonem 15°
    technik.post(f"/poptavky/{cislo}/casti/2", data=_formular_casti({**casti[0], "sklon_st": 15.0}))
    t = technik.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Parametry poptávky se od této verze liší" in t and "části střechy" in t
    technik.post(f"/poptavky/{cislo}/kalkulace/1/nova", data={"varianta": "Garáž 15°"})
    vv = _verze()
    assert vv[2]["vstupy"]["casti"][0]["sklon_st"] == 15.0 and vv[1]["vstupy"]["casti"][0]["sklon_st"] == 8.0
    # korekce na V1 drží její části
    technik.post(f"/poptavky/{cislo}/kalkulace/1/korekce", data={"koef_D": "1,5"})
    vv = _verze()
    assert vv[1]["vstupy"]["casti"][0]["sklon_st"] == 8.0
    for c in (1, 2):
        assert abs(float(vv[c]["cena"]) - ocekavana_s_korekci(vv[c])) < 0.5
    # smazání části: verze beze změny, upozornění; přepočet V2 ji vynechá
    technik.post(f"/poptavky/{cislo}/casti/3/smazat")
    assert len(_verze()[2]["vstupy"]["casti"]) == 2
    technik.post(f"/poptavky/{cislo}/kalkulace/2/prepocitat")
    v2 = _verze()[2]
    assert [c["nazev_casti"] for c in v2["vstupy"]["casti"]] == ["Garáž"]
    assert abs(float(v2["cena"]) - ocekavana_s_korekci(v2)) < 0.5
    # schválení V1 = její tři střechy
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    v1 = _verze()[1]
    assert v1["stav"] == "schvaleno" and len(v1["vstupy"]["casti"]) == 2
    assert abs(float(v1["cena"]) - ocekavana_s_korekci(v1)) < 0.5


def krov_parametry():
    from app.engine import krov_parametry as kp
    return kp


def ocekavana_s_korekci(k):
    return _engine_cena("krov", k)
