"""Vlastní (volné) položky kalkulace: cena, náklad, nabídka, nová verze, odebrání."""
from app import db, pole_op
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_obchodni_pripad import _poptavka_z_formulare
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def _k(cislo, verze=1):
    with db.spojeni() as conn:
        return conn.execute("SELECT k.* FROM kalkulace k JOIN poptavka p ON p.id = k.poptavka_id "
                            "WHERE p.cislo = %s AND k.verze = %s", (cislo, verze)).fetchone()


def test_vlastni_polozky(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo = _poptavka_z_formulare(klient)
    puvodni = _k(cislo)
    cena0, naklady0 = float(puvodni["cena"]), float(puvodni["naklady"])
    r = admin.post(f"/poptavky/{cislo}/kalkulace/1/volne", data={
        "vp_id": ["", ""], "vp_nazev": ["Demontáž starého schodiště", ""], "vp_popis": ["Rozebrání a odvoz", ""],
        "vp_mnozstvi": ["2", "1"], "vp_mj": ["ks", "ks"], "vp_cena": ["1 500", ""], "vp_naklad": ["1000", ""]},
        follow_redirects=False)
    assert r.status_code == 303
    k = _k(cislo)
    assert float(k["cena"]) == cena0 + 3000 and round(float(k["naklady"]), 2) == round(naklady0 + 2000, 2)
    radek = [x for x in k["vysledek"]["nabidka"] if x.get("volna")]
    assert len(radek) == 1 and radek[0]["cislo"] == "V1" and radek[0]["cena"] == 3000
    assert k["vysledek"]["souhrn"]["volne_cena"] == 3000
    pol = [x for x in pole_op.polozky(k) if x["name"].startswith("Demontáž")][0]
    assert pol["count"] == 2 and pol["price"] == 1500
    t = admin.get(f"/poptavky/{cislo}/kalkulace/1").text
    assert "Vlastní položky" in t and "Demontáž starého schodiště" in t and "vlastní položka" in t
    # texty nabídky (ostatní položky) jdou dál uložit, vlastní položka zůstane
    assert admin.post(f"/poptavky/{cislo}/kalkulace/1/nabidka", data={}, follow_redirects=False).status_code == 303
    assert [x for x in _k(cislo)["vysledek"]["nabidka"] if x.get("volna")]
    assert admin.get(f"/poptavky/{cislo}/kalkulace/1/zhodnoceni.pdf").status_code == 200
    assert admin.get(f"/poptavky/{cislo}/kalkulace/1/nabidka.pdf").status_code == 200
    # schválení a nová verze vlastní položky přenese
    technik.post(f"/poptavky/{cislo}/kalkulace/1/schvalit")
    assert admin.post(f"/poptavky/{cislo}/kalkulace/1/volne", data={"vp_nazev": "x", "vp_cena": "1"}).status_code == 409
    admin.post(f"/poptavky/{cislo}/kalkulace/1/nova")
    k2 = _k(cislo, 2)
    assert k2 and len(k2["volne_polozky"]) == 1 and float(k2["cena"]) == float(k["cena"])
    # odebrání a chybějící cena
    assert admin.post(f"/poptavky/{cislo}/kalkulace/2/volne", data={"vp_nazev": "Bez ceny", "vp_cena": ""}).status_code == 400
    admin.post(f"/poptavky/{cislo}/kalkulace/2/volne", data={
        "vp_id": "1", "vp_nazev": "Demontáž starého schodiště", "vp_cena": "1500", "vp_mnozstvi": "2", "vp_smazat": "1"})
    k2 = _k(cislo, 2)
    assert k2["volne_polozky"] == [] and float(k2["cena"]) == cena0
