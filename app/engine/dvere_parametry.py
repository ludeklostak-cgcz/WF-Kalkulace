"""Parametry poptávky dveří (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy matice
a formuláři Tally „Poptávka Dveře“."""
from .dvere import PROVEDENI, ZARUBNE
from .krov_parametry import Par, na_vstupy as _na_vstupy

SKUPINY = [
    ("Typ a rozměry", [
        Par("typ_dveri", "Typ dveří", "volba", volby=("Interiérové", "Vchodové"), napoveda="Prázdné = interiérové"),
        Par("provedeni", "Provedení", "volba", volby=PROVEDENI, napoveda="Prázdné = moderní linie"),
        Par("sirka_mm", "Šířka otvoru", jednotka="mm", napoveda="Stavební otvor vč. světlíku"),
        Par("vyska_mm", "Výška otvoru", jednotka="mm", napoveda="Stavební otvor vč. nadsvětlíku"),
        Par("zed_mm", "Síla zdi", jednotka="mm", napoveda="Šířka obložkové zárubně"),
        Par("svetlik_mm", "Šířka bočního světlíku", jednotka="mm", napoveda="Jen provedení s bočním světlíkem"),
        Par("nadsvetlik_mm", "Výška nadsvětlíku", jednotka="mm", napoveda="Jen provedení s nadsvětlíkem"),
        Par("pocet_ks", "Počet kusů", jednotka="ks", napoveda="Počet dveří; prázdné = 1"),
        Par("otevirani", "Otevírání", "volba",
            volby=("Levé dovnitř", "Pravé dovnitř", "Levé ven", "Pravé ven", "Posuvné")),
        Par("kridla", "Počet křídel", "volba", volby=("Jednokřídlé", "Dvoukřídlé")),
    ]),
    ("Materiál a výplň", [
        Par("drevo", "Druh dřeva", "volba", volby=("Dub", "Buk", "Modřín", "Borovice"), napoveda="Prázdné = dub"),
        Par("zpracovani", "Typ zpracování materiálu", "volba",
            volby=("Spárovka průběžná", "Spárovka mikrolamela", "Masiv"), napoveda="Prázdné = spárovka průběžná"),
        Par("vypln", "Výplň křídla", "volba", volby=("Plné masivní", "Kazetové", "S izolačním jádrem")),
        Par("sklo_volba", "Prosklení", "volba",
            volby=("Bez skla", "Čiré sklo", "Satinované sklo", "Bezpečnostní vrstvené sklo", "Izolační dvojsklo",
                   "Izolační trojsklo")),
        Par("tl_kridla_mm", "Tloušťka křídla", jednotka="mm", napoveda="Vyplňuje technik; prázdné = výchozí dle typu"),
        Par("povrch", "Povrchová úprava", "volba", volby=("Bez úpravy", "Bezbarvý lak", "Olejový lak", "Moření + lak"),
            napoveda="Prázdné = vchodové olejový lak, interiérové bezbarvý lak"),
        Par("odstin", "Odstín moření", "volba", volby=("Přírodní", "Bělený", "Medový", "Ořech", "Kávový", "Wenge")),
    ]),
    ("Zárubeň a kování", [
        Par("zarubne", "Zárubeň", "volba", volby=ZARUBNE,
            napoveda="Prázdné: vchodové = bloková, posuvné = pouzdro, jinak obložková"),
        Par("prah", "Práh", "volba",
            volby=("Bez prahu", "Dřevěný práh", "Hliníkový práh s přerušeným tepelným mostem"),
            napoveda="Jen vchodové dveře"),
        Par("zamek", "Zámek", "volba", volby=("Standardní", "Bezpečnostní vícebodový"), napoveda="Jen vchodové dveře"),
        Par("kovani", "Barva kování", "volba", volby=("Nerez", "Černá matná", "Mosaz", "Jiná")),
    ]),
    ("Montáž a doprava", [
        Par("montaz", "Montáž", "volba", volby=("Bez montáže (jen dodávka)", "S montáží")),
        Par("demontaz", "Demontáž starých dveří", "volba", volby=("Ne", "Ano")),
        Par("typ_stavby", "Typ stavby", "volba",
            volby=("Novostavba RD", "Rekonstrukce RD", "Bytový dům", "Komerční stavba"),
            napoveda="Komerční stavba = základní sazba DPH"),
        Par("vzdalenost_km", "Vzdálenost", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat. Prázdné = doprava se nepočítá"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
JEN_TECHNIK = ("tl_kridla_mm", "vzdalenost_km")
CASTI = False
POVINNE = ()          # chybějící rozměry dosadí engine z Parametrů a pošle nabídku ke kontrole
POPIS_PRO_CLAUDE = ("Dřevěné dveře na míru (interiérové / vchodové): rozměr stavebního otvoru (vč. světlíků), síla zdi, "
                    "provedení, zárubeň, prosklení, kování.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


VZOR = {"typ_dveri": "Interiérové", "provedeni": "Kazetové klasické", "sirka_mm": 900.0, "vyska_mm": 2050.0,
        "zed_mm": 150.0, "pocet_ks": 3.0, "otevirani": "Levé dovnitř", "kridla": "Jednokřídlé", "drevo": "Dub",
        "zpracovani": "Spárovka průběžná", "povrch": "Olejový lak", "sklo_volba": "Satinované sklo",
        "vypln": "Kazetové", "zarubne": "Obložková", "kovani": "Černá matná", "demontaz": "Ano",
        "montaz": "S montáží", "typ_stavby": "Rekonstrukce RD", "vzdalenost_km": 60.0}
VZOR_POPIS = "3 interiérové kazetové dveře 900 × 2050 mm, dub, obložková zárubeň, s montáží"
