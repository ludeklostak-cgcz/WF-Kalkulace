"""Nastavení vzhledu aplikace (1.20, převzato z CRM DEV Stavby 0.36) – barvy ploch, nadpisy, popisky polí a písmo mřížek.

Hodnoty se ukládají do tabulky nastaveni pod klíčem 'vzhled' a do každé stránky se vkládají jako proměnné CSS
(:root{--v-…}) hned za styl.css. styl.css má stejné hodnoty jako výchozí, takže bez uloženého nastavení
vypadá aplikace stejně. Prázdné pole = výchozí hodnota.
"""
import re
import time

from . import db

# klíč → (výchozí, popis, skupina, druh)   druh: barva | px | tloustka
POLE = {
    # plochy
    "pozadi_stranky": ("#ffffff", "Pozadí stránky (plocha mimo formuláře)", "Plochy", "barva"),
    "pozadi_formulare": ("#eef2f6", "Podbarvení formulářů, karet a panelů", "Plochy", "barva"),
    "pozadi_vnorene": ("#f8fafc", "Karta uvnitř karty", "Plochy", "barva"),
    "ramecek_formulare": ("#cfd8e2", "Rámeček formulářů a karet", "Plochy", "barva"),
    "pozadi_pole": ("#ffffff", "Pozadí vstupních polí", "Plochy", "barva"),
    "ramecek_pole": ("#b9c4d0", "Rámeček vstupních polí", "Plochy", "barva"),
    "linka": ("#cdd6e0", "Dělicí linky", "Plochy", "barva"),
    # nadpisy
    "h1_velikost": ("24", "Nadpis stránky – velikost (px)", "Nadpisy", "px"),
    "h1_barva": ("#1d2733", "Nadpis stránky – barva", "Nadpisy", "barva"),
    "h2_velikost": ("17", "Nadpis formuláře / karty – velikost (px)", "Nadpisy", "px"),
    "h2_barva": ("#1d2733", "Nadpis formuláře / karty – barva", "Nadpisy", "barva"),
    "oddil_velikost": ("12", "Nadpis sekce ve formuláři – velikost (px)", "Nadpisy", "px"),
    "oddil_barva": ("#5d6b7b", "Nadpis sekce ve formuláři – barva", "Nadpisy", "barva"),
    # popisky polí
    "label_velikost": ("14", "Popisek pole – velikost (px)", "Popisky polí", "px"),
    "label_barva": ("#1d2733", "Popisek pole – barva", "Popisky polí", "barva"),
    "label_tloustka": ("600", "Popisek pole – tloušťka písma", "Popisky polí", "tloustka"),
    "pole_velikost": ("15", "Text ve vstupních polích – velikost (px)", "Popisky polí", "px"),
    # mřížky
    "mrizka_pismo": ("13", "Text v řádcích mřížek – velikost (px)", "Mřížky a tabulky", "px"),
    "mrizka_zahlavi_pismo": ("12", "Záhlaví sloupců – velikost (px)", "Mřížky a tabulky", "px"),
    "mrizka_zahlavi": ("#dbe2ea", "Záhlaví sloupců – podbarvení", "Mřížky a tabulky", "barva"),
    "mrizka_zahlavi_barva": ("#44515f", "Záhlaví sloupců – barva textu", "Mřížky a tabulky", "barva"),
    "zebra": ("#eef2f6", "Každý druhý řádek – podbarvení", "Mřížky a tabulky", "barva"),
    "radek_najeti": ("#dfeaf5", "Řádek pod myší", "Mřížky a tabulky", "barva"),
    "mrizka_linka": ("#d9e0e8", "Linky mezi řádky", "Mřížky a tabulky", "barva"),
}
SKUPINY = list(dict.fromkeys(v[2] for v in POLE.values()))
TLOUSTKY = [("400", "normální"), ("500", "středně tučné"), ("600", "polotučné"), ("700", "tučné")]
_BARVA = re.compile(r"^#[0-9a-fA-F]{6}$")
_MEZE_PX = (9, 40)

_CACHE = {"cas": 0.0, "hodnoty": None}
_TTL = 30            # s – po uložení se cache maže hned, jiné instance Cloud Run převezmou změnu do 30 s


def vychozi():
    return {k: v[0] for k, v in POLE.items()}


def _platna(k, v):
    druh = POLE[k][3]
    v = str(v or "").strip()
    if not v:
        return None
    if druh == "barva":
        return v.lower() if _BARVA.match(v) else None
    if druh == "tloustka":
        return v if v in dict(TLOUSTKY) else None
    try:
        x = float(v.replace(",", "."))
    except ValueError:
        return None
    if not _MEZE_PX[0] <= x <= _MEZE_PX[1]:
        return None
    return f"{x:g}"


def ulozene(conn):
    r = conn.execute("SELECT hodnota FROM nastaveni WHERE klic = 'vzhled'").fetchone()
    h = (r["hodnota"] if r else None) or {}
    return {k: v for k, v in h.items() if k in POLE and _platna(k, v) is not None}


def nacti(conn=None):
    """Výchozí hodnoty doplněné o uložené (s krátkou cache, volá se na každé stránce)."""
    if conn is None and _CACHE["hodnoty"] is not None and time.monotonic() - _CACHE["cas"] < _TTL:
        return _CACHE["hodnoty"]
    if conn is None:
        try:
            with db.spojeni() as c:
                h = {**vychozi(), **ulozene(c)}
        except Exception:                               # noqa: BLE001 – vzhled nesmí shodit stránku
            return vychozi()
    else:
        h = {**vychozi(), **ulozene(conn)}
    _CACHE.update(cas=time.monotonic(), hodnoty=h)
    return h


def zkontroluj(f):
    """Formulář → (hodnoty k uložení jen odlišné od výchozích, chyby)."""
    h, chyby = {}, []
    for k, (vych, popis, _, druh) in POLE.items():
        v = str(f.get(k) or "").strip()
        if not v:
            continue
        p = _platna(k, v)
        if p is None:
            chyby.append(f"{popis}: „{v}“ – " + ("barva ve tvaru #rrggbb" if druh == "barva" else
                                                 f"číslo {_MEZE_PX[0]}–{_MEZE_PX[1]}" if druh == "px" else "neplatná volba"))
        elif p != vych:
            h[k] = p
    return h, chyby


def uloz(conn, kdo, hodnoty):
    from . import nastaveni_firmy
    nastaveni_firmy.uloz(conn, kdo, "vzhled", hodnoty)
    _CACHE.update(cas=0.0, hodnoty=None)


def promenne(h):
    """Hodnoty → text :root{…} s proměnnými --v-… (px doplní jednotku)."""
    casti = []
    for k, (_, _, _, druh) in POLE.items():
        v = h.get(k, POLE[k][0])
        casti.append(f"--v-{k.replace('_', '-')}:{v}{'px' if druh == 'px' else ''}")
    return ":root{" + ";".join(casti) + "}"


def css():
    """Pro šablonu: prázdné, když nic není změněno (styl.css má výchozí hodnoty)."""
    h = nacti()
    return "" if h == vychozi() else promenne(h)
