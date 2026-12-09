"""Parametry poptávky akustických stěn a stropů (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy
matice a formuláři Tally „Poptávka Akustické stěny a stropy“."""
from .krov_parametry import Par, na_vstupy as _na_vstupy

SKUPINY = [
    ("Prostor a zadání", [
        Par("co", "Co poptáváte", "volba",
            volby=("Akustická stěna", "Akustický strop", "Stěna i strop", "Zavěšené lamely"),
            napoveda="Určuje, zda se počítá stěna, strop nebo zavěšené lamely"),
        Par("typ_prostoru", "Typ prostoru", "volba",
            volby=("Recepce / lobby", "Kancelář", "Restaurace / kavárna", "Hala / atrium", "SPA / wellness",
                   "Domácnost", "Konferenční sál", "Jiné")),
        Par("cil", "Co chcete vyřešit", "text",
            napoveda="Ozvěna / dlouhý dozvuk, Hluk z provozu, Srozumitelnost řeči, Hlavně design"),
        Par("faze", "Fáze projektu", "volba",
            volby=("Nápad / studie", "Projekt v přípravě", "Stavba probíhá", "Rekonstrukce")),
        Par("kontakt", "Konzultace a zaměření", "volba",
            volby=("Zavolejte mi", "Pošlete e-mail", "Přijeďte na zaměření"),
            napoveda="„Přijeďte na zaměření“ = konzultace a zaměření v nabídce"),
        Par("vypocet", "Akustický výpočet", "volba", volby=("Nepotřebuji", "Chci návrh s výpočtem dozvuku")),
    ]),
    ("Rozměry", [
        Par("sirka_steny_mm", "Šířka stěny", jednotka="mm", napoveda="Plocha obkladu jedné stěny"),
        Par("vyska_steny_mm", "Výška stěny", jednotka="mm"),
        Par("pocet_sten", "Počet stěn", jednotka="ks", napoveda="Stejné rozměry"),
        Par("svetla_vyska_mm", "Světlá výška místnosti", jednotka="mm", napoveda="Lešení / plošina u vysokých prostor"),
        Par("delka_stropu_mm", "Délka stropu", jednotka="mm"),
        Par("sirka_stropu_mm", "Šířka stropu", jednotka="mm"),
        Par("podklad", "Podklad", "volba", volby=("Zděná stěna", "Sádrokarton", "Beton / strop", "Dřevo", "Nevím")),
        Par("prostupy", "Počet prostupů", jednotka="ks", napoveda="Zásuvky, světla, dveře…"),
    ]),
    ("Řešení a materiál", [
        Par("typ_reseni", "Typ řešení", "volba",
            volby=("Lamely rovné", "3D vlna / reliéf", "Zavěšené lamely", "Kombinace")),
        Par("profil", "Profil lamely", "volba", volby=("Obdélníkový", "Zkosený", "Zaoblený", "Vlnitý", "Navrhněte")),
        Par("roztec", "Rozteč lamel", "volba",
            volby=("Hustá (~10 mm)", "Střední (~20 mm)", "Řídká (~40 mm)", "Navrhněte")),
        Par("drevo", "Druh dřeva", "volba", volby=("Dub", "Buk", "Jasan", "Modřín", "Smrk"), napoveda="Prázdné = dub"),
        Par("povrch", "Povrchová úprava", "volba",
            volby=("Přírodní olej", "Bezbarvý lak", "Moření + lak", "Protipožární nátěr")),
        Par("barva_filc", "Barva absorpční vrstvy", "volba", volby=("Černá", "Antracit", "Šedá", "Navrhněte")),
        Par("pozar", "Požadovaná třída reakce na oheň", "volba",
            volby=("Bez požadavku", "Je požadována (uveďte v poznámce)", "Nevím")),
    ]),
    ("Montáž a doprava", [
        Par("montaz", "Montáž", "volba", volby=("Bez montáže (jen dodávka)", "S montáží"),
            napoveda="Bez odpovědi = s montáží"),
        Par("typ_stavby", "Typ stavby", "volba",
            volby=("Hotel", "Restaurace / bar", "Kancelář / firma", "Wellness", "Domácnost", "Jiné"),
            napoveda="Domácnost s montáží = snížená sazba DPH"),
        Par("vzdalenost_km", "Vzdálenost", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat. Prázdné = doprava se nepočítá"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
JEN_TECHNIK = ("vzdalenost_km",)
CASTI = False
POVINNE = ()          # chybějící rozměry dosadí engine z Parametrů a pošle nabídku ke kontrole
POPIS_PRO_CLAUDE = ("Akustické obklady z dřevěných lamel: stěny (šířka × výška × počet), strop (délka × šířka), "
                    "zavěšené lamely, typ řešení (lamely, 3D reliéf), podklad, prostupy.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


VZOR = {"co": "Akustická stěna", "typ_prostoru": "Kancelář", "faze": "Rekonstrukce", "sirka_steny_mm": 6000.0,
        "vyska_steny_mm": 3000.0, "pocet_sten": 1.0, "svetla_vyska_mm": 3000.0, "podklad": "Zděná stěna",
        "prostupy": 3.0, "typ_reseni": "Lamely rovné", "profil": "Obdélníkový", "roztec": "Střední (~20 mm)",
        "vypocet": "Nepotřebuji", "drevo": "Dub", "povrch": "Přírodní olej", "barva_filc": "Černá",
        "pozar": "Bez požadavku", "montaz": "S montáží", "typ_stavby": "Kancelář / firma", "vzdalenost_km": 60.0}
VZOR_POPIS = "akustická stěna 6 × 3 m, dubové lamely na černé plsti, s montáží"
