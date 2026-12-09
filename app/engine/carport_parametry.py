"""Parametry poptávky carportu (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy matice
a formuláři Tally „Poptávka Carporty“ (aOdP2B)."""
from .krov_parametry import Par, na_vstupy as _na_vstupy

KRYTINY = ("Trapézový plech", "Plech falcovaný", "Polykarbonát", "Taška (jako na domě)", "Asfaltový šindel",
           "EPDM / plochá fólie", "Vegetační střecha", "Zatím nevím")
TVARY = ("Plochá (min. sklon)", "Pultová", "Sedlová", "Valbová")
ANO_NE = ("Ano", "Ne")

SKUPINY = [
    ("Typ a rozměry", [
        Par("typ_carportu", "Typ carportu", "volba",
            volby=("Samostatně stojící", "Přistavěný k domu", "Se skladem / kůlnou", "Atypický")),
        Par("napojeni", "Napojení k domu", "volba",
            volby=("Delší stranou k domu", "Čelem k domu (střecha kolmo k domu)"), napoveda="Jen u přistavěného"),
        Par("pocet_stani", "Počet stání", "volba", volby=("1 auto", "2 auta", "3 a více aut"),
            napoveda="Informativní – rozhodují rozměry"),
        Par("delka_mm", "Délka", jednotka="mm", napoveda="Hloubka stání = směr podélných vaznic"),
        Par("sirka_mm", "Šířka", jednotka="mm", napoveda="Šířka vjezdu = směr krokví, vjezd je bez sloupů"),
        Par("vyska_mm", "Podjezdná výška", jednotka="mm",
            napoveda="Světlá výška pod nosníkem; prázdné = dopočet z celkové výšky (jinak 2 400)"),
        Par("vyska_celkova_mm", "Celková výška", jednotka="mm", napoveda="Nejvyšší bod střechy (jen bez podjezdné)"),
        Par("pocet_sloupu", "Počet sloupů", jednotka="ks", napoveda="Prázdné = dopočítá se"),
        Par("steny", "Uzavření stěn", "volba", volby=("Bez stěn", "Zadní stěna", "Boční stěna", "Zadní + boční")),
        Par("sklad_m2", "Plocha skladu", jednotka="m²", napoveda="Jen typ Se skladem / kůlnou"),
    ]),
    ("Střecha", [
        Par("tvar_strechy", "Tvar střechy", "volba", volby=TVARY),
        Par("sklon_st", "Sklon střechy", jednotka="°", napoveda="Prázdné = výchozí z parametrů; plochá = spádování"),
        Par("krytina", "Krytina", "volba", volby=KRYTINY,
            napoveda="Počítá se jen konkrétní typ; prázdné nebo „Zatím nevím“ = krytina není v ceně"),
        Par("okapy", "Okapy a svody", "volba", volby=ANO_NE),
        Par("oplechovani", "Oplechování okrajů", "volba", volby=ANO_NE, napoveda="Prázdné = ano"),
        Par("podhled", "Podhled střechy", "volba", volby=("Bez podhledu", "Palubkový podhled")),
        Par("fve", "Fotovoltaika na střeše", "volba",
            volby=("Ne", "Ano – připravit konstrukci", "Ano – i s dodávkou FVE"),
            napoveda="Dodávku FVE nenabízíme – jen příprava konstrukce"),
        Par("fve_kwp", "Výkon FVE", jednotka="kWp", napoveda="Informativní"),
        Par("snehova_oblast", "Sněhová oblast", "volba", volby=("I", "II", "III", "IV", "V", "VI", "VII", "VIII"),
            napoveda="Prázdné = automaticky (větší carport III, menší II)"),
    ]),
    ("Konstrukce a provedení", [
        Par("material", "Materiál", "volba", volby=("KVH smrk", "BSH lepený", "Modřín", "Douglaska")),
        Par("nosniky_mat", "Materiál hlavních nosníků", "volba", volby=("Automaticky", "BSH lepený"),
            napoveda="Automaticky = materiál klienta, BSH jen když nevyhoví statika"),
        Par("profil_sloupu", "Profil sloupů", "volba",
            volby=("120 × 120 mm", "140 × 140 mm", "160 × 160 mm", "180 × 180 mm", "200 × 200 mm", "Navrhněte")),
        Par("spoje", "Spoje", "volba", volby=("Šroubované", "Tesařské")),
        Par("kotveni", "Kotvení sloupů", "volba",
            volby=("Betonové patky – zajistíte vy", "Betonové patky – zajistíme my", "Na stávající zpevněnou plochu")),
        Par("povrch", "Povrchová úprava", "volba", volby=("Bez úpravy", "Impregnace", "Olej s UV ochranou")),
        Par("odstin", "Odstín", "text"),
        Par("projekt_povoleni", "Projekt a stavební povolení", "volba", volby=("Nepotřebuji", "Potřebuji vyřídit")),
    ]),
    ("Montáž a doprava", [
        Par("dodavka", "Dodávka", "volba", volby=("Dodávka s montáží", "Stavebnice")),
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
POPIS_PRO_CLAUDE = ("Carport (přístřešek pro auta) ze dřeva: délka = hloubka stání ve směru vaznic, šířka = vjezd "
                    "ve směru krokví (bez sloupu), podjezdná výška pod nosníkem.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


# Vzorová poptávka pro zkušební výpočet v Nastavení (kontrola, že číselníky výrobku stačí k výpočtu)
VZOR = {"typ_carportu": "Samostatně stojící", "delka_mm": 6000.0, "sirka_mm": 6000.0, "vyska_mm": 2400.0,
        "tvar_strechy": "Pultová", "sklon_st": 5.0, "krytina": "Trapézový plech", "okapy": "Ano",
        "material": "KVH smrk", "profil_sloupu": "160 × 160 mm", "spoje": "Šroubované",
        "kotveni": "Betonové patky – zajistíme my", "povrch": "Olej s UV ochranou", "dodavka": "Dodávka s montáží",
        "montazniku": 3.0, "najezd_km": 360.0}
VZOR_POPIS = "carport 6 × 6 m, pultová 5°, trapézový plech, KVH, s montáží"
