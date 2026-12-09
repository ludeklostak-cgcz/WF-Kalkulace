"""Parametry poptávky stolů a lavic (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy matice
a formuláři Tally „Poptávka Stoly a lavice“."""
from .krov_parametry import Par, na_vstupy as _na_vstupy
from .stoly import TVARY

ANO_NE = ("Ne", "Ano")

SKUPINY = [
    ("Sortiment a použití", [
        Par("typ_poptavky", "Co poptáváte?", "volba", volby=("Stůl", "Stůl s lavicemi (set)", "Lavice"),
            napoveda="Určuje, zda se počítá stůl, lavice nebo obojí"),
        Par("pouziti", "Použití", "volba", volby=("Interiér", "Exteriér", "Sauna / wellness")),
        Par("provoz", "Pro provoz", "volba", volby=("Domácnost", "Restaurace / bar", "Hotel", "Kancelář", "Wellness")),
        Par("kontakt", "Zaměření / konzultace", "volba",
            volby=("Zavolejte mi", "Pošlete e-mail", "Přijeďte na zaměření"),
            napoveda="„Přijeďte na zaměření“ = konzultace na místě v nabídce"),
    ]),
    ("Stůl", [
        Par("druh_stolu", "Typ stolu", "volba",
            volby=("Jídelní stůl (výška 750 mm)", "Barový stůl / pult (výška 1100 mm)",
                   "Konferenční stolek (výška 450 mm)", "Pracovní stůl (výška 750 mm)"),
            napoveda="Určuje výšku; prázdné = jídelní"),
        Par("tvar", "Tvar desky", "volba", volby=TVARY),
        Par("delka_mm", "Délka / průměr", jednotka="mm"),
        Par("sirka_mm", "Šířka", jednotka="mm"),
        Par("tl_desky", "Tloušťka desky", "volba", volby=("30 mm", "40 mm", "50 mm", "60 mm a více")),
        Par("konstrukce", "Konstrukce desky", "volba", volby=("Masivní fošny", "Lepené lamely", "Organická deska")),
        Par("podnoz", "Podnož", "volba",
            volby=("Dřevěná trámová", "Kovová – tvar U", "Kovová – tvar X", "Kovová – centrální noha",
                   "Kombinace dřevo + kov")),
        Par("barva_kovu", "Barva kovu", "volba", volby=("Černá matná", "Antracit", "Nerez", "Jiná RAL")),
        Par("pocet_stolu", "Počet stolů", jednotka="ks"),
        Par("sklo", "Skleněná deska / vložka", "volba", volby=ANO_NE),
        Par("pruchodka", "Kabelová průchodka", "volba", volby=ANO_NE),
    ]),
    ("Lavice", [
        Par("druh_lavice", "Typ lavice", "volba",
            volby=("Lavice bez opěradla", "Lavice s opěradlem", "Saunová lavice")),
        Par("delka_lav_mm", "Délka lavice", jednotka="mm", napoveda="Prázdné = délka stolu − 200 mm"),
        Par("hloubka_mm", "Hloubka sedáku", jednotka="mm"),
        Par("podnoz_lav", "Podnož lavice", "volba", volby=("Dřevěná", "Kovová", "Stejná jako u stolu")),
        Par("calouneni", "Čalounění sedáku", "volba", volby=ANO_NE),
        Par("pocet_lavic", "Počet lavic", jednotka="ks", napoveda="Set bez počtu = 2 lavice na stůl"),
    ]),
    ("Materiál a povrch", [
        Par("drevo", "Druh dřeva", "volba", volby=("Dub", "Buk", "Jasan", "Modřín", "Smrk", "Borovice"),
            napoveda="Prázdné = dub (sauna smrk)"),
        Par("povrch", "Povrchová úprava", "volba",
            volby=("Olej", "Tvrdý voskový olej (gastro)", "Lak", "Venkovní olej s UV", "Bez úpravy (sauna)")),
        Par("odstin", "Odstín", "volba", volby=("Přírodní", "Bělený", "Medový", "Ořech", "Kávový", "Wenge")),
    ]),
    ("Montáž a doprava", [
        Par("montaz", "Montáž", "volba", volby=("Bez montáže (jen dodávka)", "S montáží")),
        Par("vzdalenost_km", "Vzdálenost", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat. Prázdné = doprava se nepočítá"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
JEN_TECHNIK = ("vzdalenost_km",)
CASTI = False
POVINNE = ()          # chybějící rozměry dosadí engine z Parametrů a pošle nabídku ke kontrole
POPIS_PRO_CLAUDE = ("Masivní stoly a lavice: stůl (deska, tvar, rozměry, podnož), lavice (délka, hloubka sedáku, "
                    "opěradlo), set stůl + lavice; interiér, exteriér nebo sauna.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


VZOR = {"typ_poptavky": "Stůl s lavicemi (set)", "pouziti": "Interiér", "provoz": "Domácnost", "tvar": "Obdélník",
        "delka_mm": 2000.0, "sirka_mm": 900.0, "druh_stolu": "Jídelní stůl (výška 750 mm)", "tl_desky": "40 mm",
        "konstrukce": "Lepené lamely", "podnoz": "Kovová – tvar U", "pocet_stolu": 1.0, "barva_kovu": "Černá matná",
        "druh_lavice": "Lavice bez opěradla", "podnoz_lav": "Stejná jako u stolu", "pocet_lavic": 2.0,
        "drevo": "Dub", "povrch": "Olej", "odstin": "Přírodní", "montaz": "S montáží", "vzdalenost_km": 60.0}
VZOR_POPIS = "jídelní stůl 2000 × 900 mm se 2 lavicemi, dub lamely, kovová podnož U, s montáží"
