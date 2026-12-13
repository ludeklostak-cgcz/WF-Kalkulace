"""Popisky stránek: vypnutí za uživatele, výjimky po stránkách, data zůstávají."""
import re

import pytest

from app import napoveda
from conftest import prihlas


def vypnuto(r):
    """Má <body> třídu bez-napovedy?"""
    body = re.search(r"<body[^>]*>", r.text).group(0)
    return "bez-napovedy" in body


@pytest.fixture
def technik(admin, novy_klient):
    admin.post("/uzivatele/pozvat", data={"email": "technik@comfort-group.cz", "jmeno": "Pavel Technik",
                                          "role": ["technik"]})
    k = novy_klient()
    prihlas(k, "technik@comfort-group.cz")
    return k


def test_klic_stranky():
    assert napoveda.klic_stranky("/poptavky/P-26-0017/kalkulace/2") == "/poptavky/:id/kalkulace/:id"
    assert napoveda.klic_stranky("/firmy/483?tab=nakup") == "/firmy/:id"
    assert napoveda.klic_stranky("/") == "/"


def test_vypnuti_vsude_a_vyjimka_stranky(admin, technik):
    assert not vypnuto(admin.get("/uzivatele"))                          # výchozí: popisky zapnuté
    assert admin.post("/api/napoveda", json={"rozsah": "vse", "zapnuto": False}).status_code == 200
    assert vypnuto(admin.get("/uzivatele"))
    assert vypnuto(admin.get("/cenik"))
    # výjimka: na číselníku zapnuto, jinde dál vypnuto
    admin.post("/api/napoveda", json={"rozsah": "stranka", "zapnuto": True, "cesta": "/cenik"})
    assert not vypnuto(admin.get("/cenik"))
    assert vypnuto(admin.get("/uzivatele"))
    # jiný uživatel má vlastní nastavení
    assert not vypnuto(technik.get("/poptavky"))
    # „zobrazit všude“ smaže výjimky
    admin.post("/api/napoveda", json={"rozsah": "vse", "zapnuto": True})
    admin.post("/api/napoveda", json={"rozsah": "stranka", "zapnuto": False, "cesta": "/cenik/material"})
    assert vypnuto(admin.get("/cenik/material")) and not vypnuto(admin.get("/cenik"))


def test_pomoc_jen_u_vysvetlivek(admin):
    t = admin.get("/cenik/material/novy").text
    assert 'class="napoveda pomoc"' in t                 # nápověda polí formuláře
    assert admin.post("/api/napoveda", json={"rozsah": "vse", "zapnuto": False}).status_code == 200
    r = admin.get("/cenik/material/novy")
    assert vypnuto(r) and 'class="napoveda pomoc"' in r.text   # v HTML zůstávají, skryje je CSS


def test_neprihlaseny_nemuze_menit(klient):
    assert klient.post("/api/napoveda", json={"rozsah": "vse", "zapnuto": False}, follow_redirects=False).status_code in (303, 401, 307)
