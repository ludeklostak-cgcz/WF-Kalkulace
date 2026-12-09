"""Parametry poptávky schodiště (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy matice
a formuláři Tally „Poptávka Schodiště“ (xVY1EG)."""
from .krov_parametry import Par, na_vstupy as _na_vstupy
from .schodiste import TVARY

ANO_NE = ("Ano", "Ne")

SKUPINY = [
    ("Tvar a rozměry", [
        Par("tvar", "Tvar schodiště", "volba", volby=TVARY, napoveda="Prázdné = přímé"),
        Par("vyska_mm", "Konstrukční výška", jednotka="mm", napoveda="Podlaha – podlaha; prázdné = výchozí + kontrola"),
        Par("sirka_mm", "Šířka schodiště", jednotka="mm", napoveda="Šířka ramene"),
        Par("delka_mm", "Půdorysná délka", jednotka="mm",
            napoveda="U L a U delší rameno vč. podesty; prázdné = hloubka stupně z pravidla kroku"),
        Par("delka2_mm", "Délka druhého ramene", jednotka="mm", napoveda="Jen schodiště do L a do U"),
        Par("otvor_sirka", "Šířka otvoru ve stropě", jednotka="mm"),
        Par("otvor_delka", "Délka otvoru ve stropě", jednotka="mm"),
        Par("pocet_ks", "Počet kusů", jednotka="ks", napoveda="Počet schodišť; prázdné = 1"),
    ]),
    ("Konstrukce a materiál", [
        Par("konstrukce", "Typ konstrukce", "volba",
            volby=("Bočnicové (stupně mezi dvěma bočnicemi)", "Na středovém nosníku (ocelový hřbet pod stupni)",
                   "Samonosné (stupně kotvené do zdi)", "Obklad betonového schodiště", "Navrhněte")),
        Par("drevo", "Druh dřeva", "volba", volby=("Dub", "Buk", "Borovice"), napoveda="Prázdné = dub"),
        Par("zpracovani", "Typ zpracování materiálu", "volba",
            volby=("Spárovka průběžná", "Spárovka mikrolamela", "Masiv"), napoveda="Prázdné = spárovka průběžná"),
        Par("tl_stupne", "Tloušťka stupňů", "volba", volby=("30 mm", "40 mm", "50 mm", "Navrhněte"),
            napoveda="Prázdné / Navrhněte = výchozí z parametrů"),
        Par("podstupnice", "Podstupnice", "volba", volby=ANO_NE),
        Par("bocnice", "Krycí bočnice podél zdi", "volba", volby=("Bez bočnice", "Levá", "Pravá", "Obě"),
            napoveda="Jen u středového nosníku, samonosných a obkladu – bočnicové má bočnice vždy"),
        Par("tl_bocnice_mm", "Tloušťka bočnic", jednotka="mm", napoveda="Vyplňuje technik; prázdné = výchozí"),
        Par("tl_podstupnice_mm", "Tloušťka podstupnic", jednotka="mm", napoveda="Vyplňuje technik; prázdné = výchozí"),
        Par("povrch", "Povrchová úprava", "volba", volby=("Bez úpravy", "Bezbarvý lak", "Olejový lak", "Moření + lak")),
        Par("odstin", "Odstín moření", "volba", volby=("Přírodní", "Bělený", "Medový", "Ořech", "Kávový", "Wenge")),
    ]),
    ("Zábradlí, madlo a osvětlení", [
        Par("zabradli", "Zábradlí u schodiště", "volba", volby=("Bez zábradlí", "Levé", "Pravé", "Obě")),
        Par("typ_zabradli", "Typ zábradlí", "volba", volby=("Dřevěné", "Kovové", "Skleněné", "Kombinované"),
            napoveda="Prázdné = dřevěné"),
        Par("zabradli_patro", "Zábradlí v patře kolem otvoru", jednotka="mm"),
        Par("madlo", "Madlo na zeď", "volba", volby=("Ne", "Ano")),
        Par("led", "LED osvětlení stupňů", "volba",
            volby=("Bez osvětlení", "LED pásek pod stupni", "Bodová světla ve zdi")),
    ]),
    ("Montáž a doprava", [
        Par("montaz", "Montáž", "volba", volby=("Bez montáže (jen dodávka)", "S montáží")),
        Par("demontaz", "Demontáž původního schodiště", "volba", volby=("Ne", "Ano")),
        Par("typ_stavby", "Typ stavby", "volba", volby=("Novostavba RD", "Rekonstrukce RD", "Komerční stavba"),
            napoveda="Komerční stavba = základní sazba DPH"),
        Par("vzdalenost_km", "Vzdálenost", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat. Prázdné = doprava se nepočítá"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
JEN_TECHNIK = ("tl_bocnice_mm", "tl_podstupnice_mm", "vzdalenost_km")
CASTI = False
POVINNE = ()          # chybějící rozměry dosadí engine z Parametrů a pošle nabídku ke kontrole
POPIS_PRO_CLAUDE = ("Dřevěné schodiště na míru: konstrukční výška podlaha – podlaha, šířka ramene, půdorysná délka "
                    "(u L a U delší rameno vč. podesty), otvor ve stropě, zábradlí, madlo, povrch.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


# Vzorová poptávka pro zkušební výpočet v Nastavení (kontrola, že číselníky výrobku stačí k výpočtu)
VZOR = {"tvar": "Do L s podestou", "vyska_mm": 2850.0, "sirka_mm": 900.0, "delka_mm": 3200.0, "delka2_mm": 1900.0,
        "konstrukce": "Bočnicové (stupně mezi dvěma bočnicemi)", "tl_stupne": "40 mm", "drevo": "Dub",
        "zpracovani": "Spárovka průběžná", "povrch": "Bezbarvý lak", "zabradli": "Pravé", "typ_zabradli": "Dřevěné",
        "zabradli_patro": 2400.0, "podstupnice": "Ano", "madlo": "Ano", "montaz": "S montáží",
        "typ_stavby": "Novostavba RD", "vzdalenost_km": 60.0}
VZOR_POPIS = "schodiště do L s podestou, H 2850 mm, dub spárovka, dřevěné zábradlí, s montáží"
