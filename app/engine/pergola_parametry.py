"""Parametry poptávky pergoly (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy matice
a formuláři Tally „Poptávka Pergoly“ (EqWrdr)."""
from .krov_parametry import Par, na_vstupy as _na_vstupy

KRYTINY = ("Polykarbonát čirý", "Polykarbonát opál", "Bezpečnostní sklo", "Trapézový plech", "Plech falcovaný",
           "Taška (jako na domě)", "Asfaltový šindel", "Bednění + fólie")
TVARY = ("Pultová", "Plochá (min. sklon)", "Sedlová", "Valbová")
ANO_NE = ("Ano", "Ne")

SKUPINY = [
    ("Typ a rozměry", [
        Par("typ_pergoly", "Typ pergoly", "volba",
            volby=("Samostatně stojící", "Přistavěná k domu", "Rohová (do L)", "Atypická")),
        Par("delka_mm", "Délka", jednotka="mm", napoveda="Rozměr podél vaznic"),
        Par("sirka_mm", "Šířka / hloubka", jednotka="mm", napoveda="Rozměr ve směru krokví"),
        Par("vyska_mm", "Průchozí výška", jednotka="mm"),
        Par("pocet_sloupu", "Počet sloupů", jednotka="ks", napoveda="Prázdné = dopočítá se z rozpětí"),
        Par("kotveni", "Kotvení sloupů", "volba",
            volby=("Betonové patky – zajistíte vy", "Betonové patky – zajistíme my",
                   "Na stávající terasu (kotevní patky)", "Zemní vruty")),
        Par("podklad", "Podklad", "text", napoveda="Informativní, např. tráva, dlažba, terasa"),
    ]),
    ("Zastřešení", [
        Par("typ_zastreseni", "Typ zastřešení", "volba",
            volby=("Pevná střecha", "Lamelový strop", "Plachta / textilie", "Bez střechy – jen konstrukce")),
        Par("tvar_strechy", "Tvar střechy", "volba", volby=TVARY),
        Par("sklon_st", "Sklon střechy", jednotka="°", napoveda="Prázdné = výchozí z parametrů"),
        Par("krytina", "Krytina", "volba", volby=KRYTINY,
            napoveda="Počítá se jen konkrétní typ; prázdné = krytina není v ceně"),
        Par("okapy", "Okapy a svody", "volba", volby=ANO_NE),
        Par("oplechovani", "Oplechování okrajů", "volba", volby=ANO_NE, napoveda="Prázdné = ano u pevné střechy"),
    ]),
    ("Konstrukce a provedení", [
        Par("material", "Materiál", "volba", volby=("KVH smrk", "BSH lepený", "Modřín", "Douglaska")),
        Par("profil_sloupu", "Profil sloupů", "volba",
            volby=("120 × 120 mm", "140 × 140 mm", "160 × 160 mm", "200 × 200 mm", "Navrhněte")),
        Par("spoje", "Spoje", "volba", volby=("Šroubované (vruty, svorníky)", "Tesařské (čepy, plátování)")),
        Par("doplnky", "Doplňky", "text",
            napoveda="Např. „Boční stěna z lamel, Zástěna / roleta“; co se nabízí, určují parametry produktu"),
        Par("povrch", "Povrchová úprava", "volba", volby=("Bez úpravy", "Impregnace", "Olej s UV ochranou")),
        Par("odstin", "Odstín", "text"),
    ]),
    ("Montáž a doprava", [
        Par("dodavka", "Dodávka", "volba", volby=("Dodávka s montáží", "Stavebnice (přířez + spojovací materiál)")),
        Par("montazniku", "Počet montážníků", jednotka="os.",
            napoveda="Vyplňuje technik. Prázdné = bez práce na stavbě (montáž, patky, vedlejší práce, četa)"),
        Par("vzdalenost_km", "Vzdálenost od provozovny", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat"),
        Par("najezd_km", "Celkový nájezd čety", jednotka="km",
            napoveda="Vyplňuje technik. Prázdné = dopočítá se ze vzdálenosti (denně tam a zpět, s ubytováním "
                     "jednou týdně); bez vzdálenosti se doprava čety nepočítá"),
        Par("ubytovani", "Ubytování čety", "anone"),
        Par("ai_leseni", "Pojízdné lešení", "anone"),
        Par("ai_demontaz", "Demontáž stávající konstrukce", "anone"),
        Par("ai_zatepleni", "Kotvení do zateplené fasády", "anone"),
        Par("ai_svah_cm", "Převýšení terénu", jednotka="cm", napoveda="Prodlouží sloupy"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
JEN_TECHNIK = ("montazniku", "najezd_km", "vzdalenost_km")
CASTI = False
POPIS_PRO_CLAUDE = ("Dřevěná pergola: délka = rozměr podél vaznic, šířka / hloubka = směr krokví, průchozí výška; "
                    "zastřešení pevné (krytina), lamelový strop, plachta nebo bez střechy.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


# Vzorová poptávka pro zkušební výpočet v Nastavení (kontrola, že číselníky výrobku stačí k výpočtu)
VZOR = {"typ_pergoly": "Samostatně stojící", "delka_mm": 5000.0, "sirka_mm": 4000.0, "vyska_mm": 2400.0,
        "typ_zastreseni": "Pevná střecha", "tvar_strechy": "Pultová", "sklon_st": 8.0, "krytina": "Polykarbonát opál",
        "okapy": "Ano", "material": "KVH smrk", "profil_sloupu": "140 × 140 mm",
        "spoje": "Šroubované (vruty, svorníky)", "kotveni": "Betonové patky – zajistíme my",
        "povrch": "Olej s UV ochranou", "dodavka": "Dodávka s montáží", "montazniku": 2.0, "najezd_km": 480.0}
VZOR_POPIS = "pergola 5 × 4 m, pultová 8°, polykarbonát opál, KVH, s montáží"
