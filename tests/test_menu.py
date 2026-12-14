"""Levé menu: moduly a podmoduly podle rolí, aktivní položka podle cesty a dotazu."""
from app.menu import menu


def _u(*role):
    return {"email": "x@wood-forte.eu", "role": list(role)}


def _klice(m):
    return [x["klic"] for x in m]


def _aktivni_dite(m, klic):
    sk = next(x for x in m if x["klic"] == klic)
    return [d["text"] for d in sk["deti"] if d["aktivni"]]


def test_moduly_podle_roli():
    assert _klice(menu(_u("vyroba"))) == ["prehled", "data", "aktivity", "zakazky", "smlouvy", "sklad", "logistika", "vyroba", "montaze", "servis"]
    assert _klice(menu(_u("obchodnik"))) == ["prehled", "data", "aktivity", "zakaznici", "komunikace", "poptavky", "kalkulace", "prodej", "zakazky", "faktury",
                                              "smlouvy", "sklad", "nakup", "logistika", "vyroba", "montaze", "servis", "ciselniky"]
    assert "sprava" in _klice(menu(_u("admin")))
    assert menu(_u()) == []                                  # bez role nic
    sml = next(x for x in menu(_u("vyroba")) if x["klic"] == "smlouvy")   # výroba vidí jen protokoly
    assert [d["text"] for d in sml["deti"]] == ["Předávací protokoly", "Dodací listy"] and sml["url"].startswith("/protokoly")


def test_podmoduly_podle_roli():
    pop = next(x for x in menu(_u("ctenar")) if x["klic"] == "poptavky")
    texty = [d["text"] for d in pop["deti"]]
    assert "Nová poptávka" not in texty and "Koš" not in texty and "Archiv" in texty
    sklad_obch = next(x for x in menu(_u("obchodnik")) if x["klic"] == "sklad")
    assert "Nová skladová karta" not in [d["text"] for d in sklad_obch["deti"]]
    sklad = next(x for x in menu(_u("sklad")) if x["klic"] == "sklad")
    assert "Nová skladová karta" in [d["text"] for d in sklad["deti"]]
    admin = next(x for x in menu(_u("admin")) if x["klic"] == "poptavky")
    assert "Koš" in [d["text"] for d in admin["deti"]]


def test_aktivni_polozka():
    u = _u("admin")
    m = menu(u, "/poptavky", "slozka=archiv")
    assert next(x for x in m if x["klic"] == "poptavky")["aktivni"]
    assert _aktivni_dite(m, "poptavky") == ["Archiv"]
    assert _aktivni_dite(menu(u, "/poptavky", ""), "poptavky") == ["Aktivní"]
    assert _aktivni_dite(menu(u, "/poptavky", "moje=1&stav=otevrene"), "poptavky") == ["Moje poptávky"]
    assert _aktivni_dite(menu(u, "/poptavky/P-26-0001", ""), "poptavky") == ["Aktivní"]
    assert _aktivni_dite(menu(u, "/cenik/material/MAT-001", ""), "ciselniky") == ["Materiál"]
    assert _aktivni_dite(menu(u, "/kontrola", ""), "kalkulace") == ["Kontrola a schválení"]
    assert _aktivni_dite(menu(u, "/sklad/karta/3", ""), "sklad") == ["Stavy skladu"]
    m = menu(u, "/", "")
    assert [x["klic"] for x in m if x["aktivni"]] == ["prehled"]
    assert not next(x for x in menu(u, "/poptavkyX", "") if x["klic"] == "poptavky")["aktivni"]
