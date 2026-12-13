"""Data zakázek a modul Nahrát: nahrávání po kusech jen přes aplikaci do podsložky případu (07 Data ze zaměření…),
práva po podsložkách (projektant jen projekt, zaměření a podklady), prohlížení složky a stahování jen v rámci případu,
mazání do koše Disku, výchozí složka podle souboru a role."""
import json

from app import data, db, disk
from conftest import prihlas
from test_disk import FalesnyDisk, gdisk  # noqa: F401  (fixture)
from test_faktury import _zakazka
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


def _nahraj(k, pripad, nazev, obsah, slozka="auto", popis="", velikost_kusu=None):
    r = k.post("/nahrat/start", data={"pripad": pripad, "slozka": slozka, "nazev": nazev, "velikost": str(len(obsah)),
                                      "mime": "application/octet-stream", "popis": popis}).json()
    if not r["ok"]:
        return r
    kus = velikost_kusu or r["kus"]
    od, x = 0, None
    while od < len(obsah):
        x = k.post(f"/nahrat/{r['id']}/kus?od={od}", content=obsah[od:od + kus],
                   headers={"content-type": "application/octet-stream"}).json()
        assert x["ok"], x
        od = x["prijato"]
    return {**r, **x}


def test_nahrani_prava_a_prohlizeni(klient, admin, technik, prijem_zapnuty, gdisk, novy_klient, monkeypatch):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:
        p = conn.execute("SELECT p.* FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s",
                         (cislo_z,)).fetchone()
    # technik: data ze zaměření (mračno bodů → automaticky 07), velký soubor po kusech
    monkeypatch.setattr(data, "KUS", 1024)
    obsah = bytes(range(256)) * 10                                  # 2 560 B = 3 kusy po 1 024 B
    v = _nahraj(technik, cislo_z, "sken.e57", obsah, popis="laserový sken")
    assert v["hotovo"] and v["slozka"] == "07 Data ze zaměření"
    i, f = gdisk.soubor("sken.e57")
    assert f["obsah"] == obsah and gdisk.cesta(f["parent"]).endswith(f"{p['kod_op']} / 07 Data ze zaměření")
    with db.spojeni() as conn:
        pr = conn.execute("SELECT * FROM priloha WHERE nazev = 'sken.e57'").fetchone()
        assert pr["disk_id"] == i and pr["slozka"] == "zamereni" and pr["druh"] == "zamereni" and not len(pr["obsah"])
        assert pr["velikost"] == len(obsah) and pr["zdroj"] == "data"
        assert conn.execute("SELECT stav FROM nahravani").fetchone()["stav"] == "hotovo"
    # technik nesmí do nabídek; špatný offset → server vrátí, odkud pokračovat
    assert not _nahraj(technik, cislo_z, "nabidka.pdf", b"x", slozka="nabidka")["ok"]
    r = technik.post("/nahrat/start", data={"pripad": cislo_z, "slozka": "projekt", "nazev": "rez.dwg", "velikost": "2000"}).json()
    assert technik.post(f"/nahrat/{r['id']}/kus?od=500", content=b"a" * 1024).json()["prijato"] == 0

    # projektant: vidí jen podklady, projekt a zaměření, nahrává jen projekt
    admin.post("/uzivatele/pozvat", data={"email": "projektant@comfort-group.cz", "jmeno": "Jana Projektantka",
                                          "role": ["projektant"]})
    pk = novy_klient()
    prihlas(pk, "projektant@comfort-group.cz")
    t = pk.get("/data").text
    assert p["kod_op"] in t and "07 Data ze zaměření" in t and "03 Nabídky a kalkulace" not in t
    t = pk.get(f"/data/{p['cislo']}").text
    assert "02 Projektová dokumentace" in t and "07 Data ze zaměření" in t and "04 Smlouvy" not in t
    assert pk.get(f"/data/{p['cislo']}?slozka={p['disk']['nabidka']}").status_code == 404
    t = pk.get(f"/data/{p['cislo']}?slozka={p['disk']['zamereni']}").text
    assert "sken.e57" in t and "Smazat" not in t                   # zaměření jen čte
    assert pk.get(f"/data/{p['cislo']}/soubor/{i}").content == obsah
    pdf_nabidky = gdisk.soubor(".pdf")[0]                           # PDF nabídky ze schválení – projektant ho nevidí
    assert pk.get(f"/data/{p['cislo']}/soubor/{pdf_nabidky}").status_code == 404
    v = _nahraj(pk, cislo_z, "projekt.pln", b"archicad")
    assert v["slozka"] == "02 Projektová dokumentace"
    assert not _nahraj(pk, cislo_z, "foto.jpg", b"x", slozka="montaz")["ok"]
    t = pk.get("/nahrat").text
    assert 'data-slozky="projekt"' in t
    # projektant smaže svůj projekt (do koše Disku)
    pid_projekt = gdisk.soubor("projekt.pln")[0]
    r = pk.post(f"/data/{p['cislo']}/soubor/{pid_projekt}/smazat", data={"slozka": p["disk"]["projekt"]}, follow_redirects=False)
    assert r.status_code == 303 and gdisk.soubory[pid_projekt]["trashed"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT smazano FROM priloha WHERE nazev = 'projekt.pln'").fetchone()["smazano"]
    assert pk.post(f"/data/{p['cislo']}/soubor/{i}/smazat").status_code == 403    # zaměření smazat nesmí

    # bez práv k datům: nic
    admin.post("/uzivatele/pozvat", data={"email": "sklad@comfort-group.cz", "jmeno": "Skladník", "role": ["sklad"]})
    sk = novy_klient()
    prihlas(sk, "sklad@comfort-group.cz")
    assert sk.get("/data").status_code == 403 and sk.get(f"/data/{p['cislo']}/soubor/{i}").status_code == 403
    assert sk.post("/nahrat/start", data={"pripad": cislo_z, "nazev": "a", "velikost": "1"}).status_code == 403
    # odkazy u zakázky a poptávky, historie poptávky
    assert f"/data/{cislo_z}" in admin.get(f"/zakazky/{cislo_z}").text
    t = admin.get(f"/poptavky/{p['cislo']}").text
    assert f"/data/{p['cislo']}" in t and "Nahrán soubor sken.e57 → 07 Data ze zaměření – laserový sken" in t


def test_vychozi_slozka_a_vypnuty_disk(klient, admin, technik, prijem_zapnuty):  # noqa: F811
    cislo_z, _ = _zakazka(klient, technik)
    r = admin.post("/nahrat/start", data={"pripad": cislo_z, "nazev": "a.pdf", "velikost": "10"}).json()
    assert not r["ok"] and "není zapnuté" in r["zprava"]
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka LIMIT 1").fetchone()
    u = {"email": "x@comfort-group.cz", "role": ["projektant"]}
    assert data.vychozi_slozka(u, p, "dum.rvt") == "projekt" and data.vychozi_slozka(u, p, "foto.jpg") == "projekt"
    u = {"email": "x@comfort-group.cz", "role": ["technik"]}
    assert data.vychozi_slozka(u, p, "mracno.las") == "zamereni" and data.vychozi_slozka(u, p, "rez.dwg") == "projekt"
    assert data.vychozi_slozka({"email": "x", "role": ["vyroba"]}, p, "foto.jpg") == "montaz"
    assert "07 Data ze zaměření" in json.dumps(disk.PODSLOZKY_OP, ensure_ascii=False)
