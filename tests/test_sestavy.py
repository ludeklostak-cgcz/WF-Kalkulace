"""Šablony sestav: seznam v Nastavení, zapnutí / vypnutí, generování PDF a Excelu z modulů."""
import io

from openpyxl import load_workbook

from app import db, sestavy
from test_faktury import _zakazka  # noqa: F401
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def test_nastaveni_a_generovani(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:
        kid = conn.execute("INSERT INTO skladova_karta (kod, nazev) VALUES ('BSH-1', 'Hranol') RETURNING id").fetchone()["id"]
    s = admin.get("/nastaveni/sestavy").text
    assert "Zakázkový list" in s and "Výpis skladu" in s and 'data-hromadne="sestava"' in s
    assert "Tisk a sestavy" in admin.get(f"/zakazky/{cislo_z}").text
    r = admin.get(f"/sestavy/zakazkovy_list.pdf?id={cislo_z}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    r = admin.get(f"/sestavy/zakazkovy_list.xlsx?id={cislo_z}")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.active["A1"].value.startswith("Zakázkový list")
    for kod, zaznam in (("vypis_skladu", ""), ("skladova_karta", kid), ("plan_vyroby", ""), ("seznam_zakazek", "vse"),
                        ("neuhrazene_faktury", ""), ("produktovy_list", kid)):
        r = admin.get(f"/sestavy/{kod}.pdf?id={zaznam}")
        assert r.status_code == 200 and r.content[:4] == b"%PDF", kod
    # nastavení: vlastní název, jen PDF, vypnutí
    admin.post("/nastaveni/sestavy/zakazkovy_list", data={"aktivni": "1", "titul": "Výrobní list", "format_pdf": "1",
                                                          "zapati": "WOOD FORTE s.r.o.", "barva": "#12a19b", "logo": "1"})
    assert admin.get(f"/sestavy/zakazkovy_list.xlsx?id={cislo_z}").status_code == 409
    assert "Výrobní list" in admin.get(f"/zakazky/{cislo_z}").text
    admin.post("/hromadne/sestava/archivovat", data={"ids": ["zakazkovy_list", "neexistuje"]})
    assert admin.get(f"/sestavy/zakazkovy_list.pdf?id={cislo_z}").status_code == 409
    assert "Výrobní list" not in admin.get(f"/zakazky/{cislo_z}").text
    with db.spojeni() as conn:
        assert not sestavy.nastaveni(conn)["zakazkovy_list"]["aktivni"]
    # vypnutá grafická nabídka zmizí z kalkulace
    admin.post("/hromadne/sestava/archivovat", data={"ids": ["nabidka_graficka"]})
    with db.spojeni() as conn:
        cislo_p = conn.execute("SELECT cislo FROM poptavka").fetchone()["cislo"]
    assert "sablona=graficka" not in admin.get(f"/poptavky/{cislo_p}/kalkulace/1").text
    assert admin.get("/sestavy/neco.pdf").status_code == 404
