"""Parametry poptávky postele (průvodce zadáním). Klíče a texty voleb odpovídají listu Vstupy matice
a formuláři Tally „Poptávka Postele“."""
from .krov_parametry import Par, na_vstupy as _na_vstupy
from .postele import TYPY

SKUPINY = [
    ("Typ a rozměry", [
        Par("typ_postele", "Typ postele", "volba", volby=TYPY, napoveda="Prázdné = podle šířky matrace"),
        Par("pocet_ks", "Počet kusů", jednotka="ks", napoveda="Počet sestav; prázdné = 1"),
        Par("pro_koho", "Pro koho", "volba", volby=("Dospělí", "Děti", "Hotel / penzion")),
        Par("umisteni", "Umístění postele", "volba",
            volby=("Volně v prostoru", "Hlavou ke stěně", "Do rohu", "Pod šikmou střechou")),
        Par("sirka_volba", "Šířka matrace", "volba",
            volby=("800", "900", "1000", "1200", "1400", "1600", "1800", "2000", "Jiná"), jednotka="mm"),
        Par("sirka_jina", "Jiná šířka matrace", jednotka="mm"),
        Par("delka_volba", "Délka matrace", "volba", volby=("1400", "1600", "1800", "2000", "2100", "2200", "Jiná"), jednotka="mm"),
        Par("delka_jina", "Jiná délka matrace", jednotka="mm"),
        Par("vyska_volba", "Výška ložné plochy", "volba",
            volby=("Nízká (~300 mm)", "Standardní (~450 mm)", "Zvýšená (~550 mm)", "Vlastní")),
        Par("vyska_vlastni", "Vlastní výška", jednotka="mm"),
        Par("strop_mm", "Výška stropu místnosti", jednotka="mm", napoveda="Kontrola u patrových a zvýšených postelí"),
    ]),
    ("Konstrukce a materiál", [
        Par("konstrukce", "Konstrukce postele", "volba",
            volby=("Na nohách (klasická)", "Soklová (bočnice až k podlaze)", "Levitující (skryté nohy)")),
        Par("hmotnost", "Hmotnost nejtěžšího uživatele", "volba",
            volby=("do 100 kg", "100–130 kg", "130–160 kg", "nad 160 kg")),
        Par("uzivatelu", "Počet uživatelů", "volba", volby=("1", "2")),
        Par("drevo", "Druh dřeva", "volba", volby=("Dub", "Buk", "Jasan", "Modřín", "Smrk", "Borovice"),
            napoveda="Prázdné = buk"),
        Par("zpracovani", "Typ zpracování materiálu", "volba",
            volby=("Spárovka průběžná", "Spárovka mikrolamela", "Masiv"), napoveda="Prázdné = spárovka průběžná"),
        Par("povrch", "Povrchová úprava", "volba", volby=("Bez úpravy", "Bezbarvý lak", "Olejový lak", "Moření + lak")),
        Par("odstin", "Odstín moření", "volba", volby=("Přírodní", "Bělený", "Medový", "Ořech", "Kávový", "Wenge")),
    ]),
    ("Výbava", [
        Par("zahlavi", "Záhlaví", "volba", volby=("Bez záhlaví", "Masivní deska", "Lamelové", "Čalouněné", "S poličkami")),
        Par("potah", "Potah čalouněného záhlaví", "volba",
            volby=("Standardní potahová látka", "Prémiová látka (samet, bouclé)", "Ekokůže")),
        Par("ulozny", "Úložný prostor", "volba", volby=("Bez", "2 šuplíky", "4 šuplíky", "Výklopný rošt")),
        Par("rost", "Rošt", "volba", volby=("Bez roštu (mám vlastní)", "Lamelový pevný", "Lamelový polohovací")),
        Par("matrace", "Matrace", "volba",
            volby=("Bez matrace (mám vlastní)", "Pěnová (studená pěna)", "Taštičková pružinová", "Latexová",
                   "Hybridní (pěna + taštičky)")),
        Par("tvrdost", "Tvrdost matrace", "volba", volby=("Měkká (H2)", "Středně tvrdá (H3)", "Tvrdá (H4)", "Poraďte")),
        Par("d_stolky", "Noční stolky", "anone"),
        Par("d_zabrany", "Bezpečnostní zábrany", "anone", napoveda="U patrových postelí je zábrana horního lůžka vždy"),
        Par("d_schudky", "Schůdky s úložným prostorem", "anone"),
        Par("d_gravir", "Gravírování", "anone", napoveda="Motiv dle dohody"),
    ]),
    ("Montáž a doprava", [
        Par("montaz", "Montáž", "volba", volby=("Bez montáže (jen dodávka)", "S montáží")),
        Par("kontakt", "Zaměření", "volba", volby=("Zavolejte mi", "Pošlete e-mail", "Přijeďte na zaměření"),
            napoveda="„Přijeďte na zaměření“ = zaměření v nabídce"),
        Par("vzdalenost_km", "Vzdálenost", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat. Prázdné = doprava se nepočítá"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
JEN_TECHNIK = ("vzdalenost_km",)
CASTI = False
POVINNE = ()          # chybějící rozměry dosadí engine z Parametrů a pošle nabídku ke kontrole
POPIS_PRO_CLAUDE = ("Postel z masivu / spárovky na míru: typ (manželská, jednolůžko, patrová, zvýšená …), rozměr "
                    "matrace (šířka × délka), výška ložné plochy, záhlaví, úložný prostor, rošt, matrace, doplňky.")


def na_vstupy(radky, povolene=None):
    return _na_vstupy(radky, povolene, PARAMETRY)


VZOR = {"typ_postele": "Manželská", "pocet_ks": 1.0, "pro_koho": "Dospělí", "umisteni": "Hlavou ke stěně",
        "sirka_volba": "1800", "delka_volba": "2000", "vyska_volba": "Standardní (~450 mm)",
        "konstrukce": "Na nohách (klasická)", "hmotnost": "100–130 kg", "uzivatelu": "2", "drevo": "Dub",
        "zpracovani": "Spárovka mikrolamela", "povrch": "Olejový lak", "zahlavi": "Čalouněné",
        "potah": "Prémiová látka (samet, bouclé)", "ulozny": "2 šuplíky", "rost": "Lamelový polohovací",
        "matrace": "Taštičková pružinová", "tvrdost": "Středně tvrdá (H3)", "d_stolky": 1, "montaz": "S montáží",
        "vzdalenost_km": 60.0}
VZOR_POPIS = "manželská postel 1800 × 2000 mm, dub, čalouněné záhlaví, šuplíky, rošt a matrace, s montáží"
