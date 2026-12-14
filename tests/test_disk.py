"""Google Disk: složka obchodního případu na 007_WOOD_FORTE / výrobek / „Klient – OWF-…“ (bez roku), přejmenování po
přidělení kódu, podsložky podle druhu souboru, složka firmy na 000_CG_APLIKACE / Wood-Forte, obsah pryč z databáze
a čtení z Disku, přesun starých souborů, Správa → Google Disk. Disk je v testu falešný (v paměti)."""
import json
import re
import uuid

import pytest

from app import db, disk, disk_zapis
from test_faktury import _zakazka
from test_kalkulace import technik  # noqa: F401  (fixture)
from test_montaze import PNG, _ceta  # noqa: F401
from test_prijem import prijem_zapnuty  # noqa: F401  (fixture)


class Odpoved:
    def __init__(self, data=None, obsah=b"", status=200, hlavicky=None):
        self._data, self.content, self.status_code, self.headers = data, obsah, status, hlavicky or {}
        self.text = json.dumps(data) if data is not None else ""

    def json(self):
        return self._data


class FalesnyDisk:
    def __init__(self):
        self.relace = {}
        self.soubory = {"0AEkMScTkD91QUk9PVA": {"name": "000_CG_APLIKACE", "parent": None, "slozka": True},
                        "0ACzK3doOh1ZOUk9PVA": {"name": "007_WOOD_FORTE", "parent": None, "slozka": True}}
        for nazev in disk.PRODUKTY.values():
            self.soubory["p-" + nazev] = {"name": nazev, "parent": "0ACzK3doOh1ZOUk9PVA", "slozka": True}

    def dotaz(self, metoda, url, **kw):
        p = kw.get("params") or {}
        if "upload" in url and p.get("uploadType") == "resumable":
            i = "r-" + uuid.uuid4().hex[:8]
            self.relace[i] = {"meta": kw["json"], "data": b""}
            return Odpoved({}, hlavicky={"Location": i})
        if "upload" in url:
            return self.nahraj(kw)
        if metoda == "GET" and url.endswith("drive/v3/files") and "name =" not in p["q"]:
            rodic = re.search(r"'(.*)' in parents", p["q"]).group(1)
            return Odpoved({"files": [self._meta(i) for i, f in self.soubory.items()
                                      if f["parent"] == rodic and not f.get("trashed")]})
        if metoda == "GET" and url.endswith("drive/v3/files"):
            m = re.search(r"name = '(.*)' and '(.*)' in parents", p["q"])
            jmeno, rodic = m.group(1).replace("\\'", "'"), m.group(2)
            return Odpoved({"files": [{"id": i} for i, f in self.soubory.items()
                                      if f["name"] == jmeno and f["parent"] == rodic and f["slozka"]
                                      and not f.get("trashed")]})
        if metoda == "POST" and url.endswith("drive/v3/files"):
            i = "s-" + uuid.uuid4().hex[:8]
            self.soubory[i] = {"name": kw["json"]["name"], "parent": kw["json"]["parents"][0], "slozka": True}
            return Odpoved({"id": i})
        return self.zbytek(metoda, url, p, kw)

    def nahraj(self, kw):
        if True:
            telo = kw["data"]
            meta = json.loads(telo.split(b"\r\n\r\n", 1)[1].split(b"\r\n--", 1)[0])
            obsah = telo.split(b"\r\n\r\n", 2)[2].rsplit(b"\r\n--", 1)[0]
            i = "f-" + uuid.uuid4().hex[:8]
            self.soubory[i] = {"name": meta["name"], "parent": meta["parents"][0], "slozka": False, "obsah": obsah}
            return Odpoved({"id": i, "webViewLink": "x"})

    def _meta(self, i):
        f = self.soubory[i]
        return {"id": i, "name": f["name"], "parents": [f["parent"]] if f["parent"] else [],
                "mimeType": disk.SLOZKA if f["slozka"] else f.get("mime", "application/octet-stream"),
                "size": None if f["slozka"] else str(len(f["obsah"])), "modifiedTime": "2026-12-13T18:00:00Z"}

    def kus(self, adresa, data, od, celkem):
        r = self.relace[adresa]
        assert od == len(r["data"])
        r["data"] += data
        if len(r["data"]) < celkem:
            return None
        i = "f-" + uuid.uuid4().hex[:8]
        self.soubory[i] = {"name": r["meta"]["name"], "parent": r["meta"]["parents"][0], "slozka": False, "obsah": r["data"]}
        return {"id": i, "md5Checksum": "abc", "size": str(celkem)}

    def proud(self, i, *a):
        yield self.soubory[i]["obsah"]

    def zbytek(self, metoda, url, p, kw):
        if metoda == "PATCH" and "trashed" in kw["json"]:
            self.soubory[url.rsplit("/", 1)[1]]["trashed"] = True
            return Odpoved({"id": url.rsplit("/", 1)[1]})
        if metoda == "PATCH":
            self.soubory[url.rsplit("/", 1)[1]]["name"] = kw["json"]["name"]
            return Odpoved({"id": url.rsplit("/", 1)[1]})
        if metoda == "GET" and p.get("fields", "").startswith("id,name,mimeType"):
            return Odpoved(self._meta(url.rsplit("/", 1)[1]))
        if metoda == "GET" and p.get("alt") == "media":
            return Odpoved(obsah=self.soubory[url.rsplit("/", 1)[1]]["obsah"])
        if metoda == "GET" and "/drives/" in url:
            i = url.rsplit("/", 1)[1]
            return Odpoved({"id": i, "name": self.soubory[i]["name"]})
        raise AssertionError((metoda, url))

    def cesta(self, i):
        casti = []
        while i:
            casti.append(self.soubory[i]["name"])
            i = self.soubory[i]["parent"]
        return " / ".join(reversed(casti))

    def soubor(self, nazev):
        return next((i, f) for i, f in self.soubory.items() if not f["slozka"] and nazev in f["name"])

    def slozky(self, nazev):
        return [i for i, f in self.soubory.items() if f["slozka"] and f["name"] == nazev]


@pytest.fixture
def gdisk(monkeypatch, admin):
    d = FalesnyDisk()
    monkeypatch.setenv("DISK_ZAPNUTO", "1")
    monkeypatch.setattr(disk, "SYNCHRONNE", True)
    monkeypatch.setattr(disk, "_dotaz", d.dotaz)
    monkeypatch.setattr(disk, "kus", d.kus)
    monkeypatch.setattr(disk, "proud", d.proud)
    disk.vymaz_cache()
    r = admin.post("/nastaveni/disk", data={"zapnuto": "1"}, follow_redirects=False)
    assert r.status_code == 303
    yield d
    disk.vymaz_cache()


def test_slozka_pripadu_soubory_a_cteni(klient, admin, technik, prijem_zapnuty, gdisk):  # noqa: F811
    cislo_z, kod = _zakazka(klient, technik)                   # schválení kalkulace → složka OP + PDF nabídky
    with db.spojeni() as conn:
        p = conn.execute("SELECT p.*, z.nazev AS klient FROM zakazka zk JOIN poptavka p ON p.id = zk.poptavka_id "
                         "JOIN zakaznik z ON z.id = p.zakaznik_id WHERE zk.cislo = %s", (cislo_z,)).fetchone()
    vyrobek, kod = disk.PRODUKTY[p["produkt"]], p["disk"]["nazev"].rsplit(" – ", 1)[1]
    assert kod.startswith("OWF-")
    op = gdisk.slozky(f"{p['klient']} – {kod}")
    assert len(op) == 1 and gdisk.cesta(op[0]) == f"007_WOOD_FORTE / {vyrobek} / {p['klient']} – {kod}"   # bez roku
    assert p["disk"]["op"] == op[0]
    for nazev in disk.PODSLOZKY_OP.values():
        assert gdisk.slozky(nazev)
    i, f = gdisk.soubor(".pdf")
    assert gdisk.cesta(f["parent"]).endswith("03 Nabídky a kalkulace") and f["obsah"].startswith(b"%PDF")

    # příloha: výkres → Projektová dokumentace, fotka → Poptávka a podklady; obsah z DB pryč, stažení z Disku
    admin.post(f"/poptavky/{p['cislo']}/prilohy/nahrat", files=[("soubory", ("rez.pdf", b"%PDF-1.4 vykres", "application/pdf"))],
               data={"druh": "vykres"})
    admin.post(f"/poptavky/{p['cislo']}/prilohy/nahrat", files=[("soubory", ("stavba.png", PNG, "image/png"))])
    i, f = gdisk.soubor("rez.pdf")                             # kód OP změněný ručně → složka se přejmenovala
    assert gdisk.cesta(f["parent"]).endswith(f"{p['kod_op']} / 02 Projektová dokumentace") and len(gdisk.slozky("02 Projektová dokumentace")) == 1
    _, f2 = gdisk.soubor("stavba.png")
    assert gdisk.cesta(f2["parent"]).endswith("01 Poptávka a podklady klienta")
    with db.spojeni() as conn:
        r = conn.execute("SELECT id, octet_length(obsah) AS n, disk_id FROM priloha WHERE nazev = 'rez.pdf'").fetchone()
    assert r["n"] == 0 and r["disk_id"] == i
    assert admin.get(f"/poptavky/{p['cislo']}/prilohy/{r['id']}").content == b"%PDF-1.4 vykres"

    # dokument firmy → 000_CG_APLIKACE / Wood-Forte / Firmy / Název
    admin.post(f"/firmy/{p['zakaznik_id']}/dokument", files={"soubor": ("vypis.pdf", b"%PDF vypis", "application/pdf")},
               data={"druh": "vypis"})
    _, f = gdisk.soubor("vypis.pdf")
    assert gdisk.cesta(f["parent"]).startswith(f"000_CG_APLIKACE / Wood-Forte / Firmy / {p['klient']}")

    # fotka z montáže → Výroba a montáž
    r = admin.post("/montaze/nova", data={"zakazka": cislo_z, "misto": "Brno"}, follow_redirects=False)
    mo = r.headers["location"].split("/")[2].split("?")[0]
    admin.post(f"/montaze/{mo}/fotky", files=[("fotky", ("hotovo.png", PNG, "image/png"))])
    _, f = gdisk.soubor("hotovo.png")
    assert gdisk.cesta(f["parent"]).endswith("05 Výroba a montáž") and f["name"].startswith(mo)
    with db.spojeni() as conn:
        fid = conn.execute("SELECT id FROM montaz_foto").fetchone()["id"]
    assert admin.get(f"/montaze/{mo}/foto/{fid}").content == PNG

    t = admin.get("/nastaveni/disk").text
    assert "zapnuto" in t and "Klient – OWF" in t


def test_prejmenovani_po_kodu_a_presun(klient, admin, technik, prijem_zapnuty, monkeypatch, gdisk):  # noqa: F811
    from test_obchodni_pripad import _poptavka_z_formulare
    from app import obchodni_pripad
    cislo = _poptavka_z_formulare(klient)
    admin.post(f"/poptavky/{cislo}/prilohy/nahrat", files=[("soubory", ("foto.png", PNG, "image/png"))])
    with db.spojeni() as conn:
        p = conn.execute("SELECT p.*, z.nazev AS klient FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id "
                         "WHERE p.cislo = %s", (cislo,)).fetchone()
    assert gdisk.soubory[p["disk"]["op"]]["name"] == f"{p['klient']} – {cislo}"           # zatím číslo poptávky
    with db.spojeni() as conn:
        kod = obchodni_pripad.prirad_kod(conn, "admin@comfort-group.cz", p)
    assert gdisk.soubory[p["disk"]["op"]]["name"] == f"{p['klient']} – {kod}"            # přejmenováno na kód OP

    # soubor uložený, když byl Disk vypnutý, se přesune tlačítkem
    admin.post("/nastaveni/disk", data={})
    disk.vymaz_cache()
    admin.post(f"/poptavky/{cislo}/prilohy/nahrat", files=[("soubory", ("pozde.pdf", b"%PDF pozde", "application/pdf"))])
    with db.spojeni() as conn:
        assert conn.execute("SELECT octet_length(obsah) AS n FROM priloha WHERE nazev = 'pozde.pdf'").fetchone()["n"] > 0
    admin.post("/nastaveni/disk", data={"zapnuto": "1"})
    disk.vymaz_cache()
    assert "přesunuto 1" in disk_zapis.presun_vse()
    with db.spojeni() as conn:
        assert conn.execute("SELECT octet_length(obsah) AS n FROM priloha WHERE nazev = 'pozde.pdf'").fetchone()["n"] == 0
        assert disk_zapis.zbyva_presunout(conn)["přílohy a dokumenty firem"] == 0
    assert gdisk.soubor("pozde.pdf")[1]["obsah"] == b"%PDF pozde"


def test_bez_zapnuti_se_nic_nenahrava(klient, admin, technik, prijem_zapnuty, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DISK_ZAPNUTO", "1")
    monkeypatch.setattr(disk, "_dotaz", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Disk se nemá volat")))
    disk.vymaz_cache()
    cislo_z, _ = _zakazka(klient, technik)
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM poptavka WHERE disk ? 'op'").fetchone()["n"] == 0
    assert "vypnuto" in admin.get("/nastaveni/disk").text
