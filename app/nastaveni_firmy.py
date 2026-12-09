"""Nastavení firmy a výchozí texty nabídky (upravuje administrátor na /nastaveni)."""
from psycopg.types.json import Jsonb

from . import audit

FIRMA_POLE = [
    ("nazev", "Název firmy", "WOOD FORTE"),
    ("adresa", "Adresa", ""),
    ("ico", "IČO", ""),
    ("dic", "DIČ", ""),
    ("telefon", "Telefon", ""),
    ("email", "E-mail", ""),
    ("web", "Web", ""),
]

UVOD = ("děkujeme za Vaši poptávku a za zájem o naše řešení. Na základě údajů z Vaší poptávky jsme pro Vás připravili "
        "předběžnou cenovou nabídku. Před realizací doporučujeme ověřit rozměry a podmínky přímo na Vaší nemovitosti "
        "zaměřením naším technikem; podle výsledku nabídku upřesníme. Nabídka platí do uvedeného data, protože se ceny "
        "materiálů a dopravy průběžně mění – po tomto datu ji rádi aktualizujeme.")

ZAVER_KROV = (
    "Ceny jsou uvedeny bez DPH. Střešní okna, komíny, elektroinstalace a stavební práce nejsou součástí dodávky.\n"
    "STAVEBNÍ PŘIPRAVENOST (zajišťuje objednatel): dokončené a vyzrálé zdivo a věnec s kotevní úrovní dle PD; volný "
    "a zpevněný příjezd pro nákladní vůz a autojeřáb a plocha pro skládku materiálu u objektu; obvodové lešení po celém "
    "obvodu střechy (pracovní podlaha cca 1 m pod okapem, se zábradlím) po celou dobu montáže, není-li v nabídce "
    "uvedeno jinak; přístup k elektřině 230/400 V a vodě. Přesun hmot nad rámec skládky u objektu a manipulace "
    "s břemeny mimo dosah autojeřábu nejsou zahrnuty.")

NABIDKA_POLE = [
    ("platnost_dni", "Platnost nabídky (dní)", "30"),
    ("osloveni", "Výchozí oslovení", "Dobrý den,"),
    ("uvod", "Výchozí úvod dopisu", UVOD),
    ("zaver_krov", "Závěr nabídky – krov (stavební připravenost, co není v ceně)", ZAVER_KROV),
    ("podekovani", "Rozloučení", "S pozdravem"),
]


def nacti(conn, klic):
    vychozi = {k: v for k, _, v in (FIRMA_POLE if klic == "firma" else NABIDKA_POLE)}
    r = conn.execute("SELECT hodnota FROM nastaveni WHERE klic = %s", (klic,)).fetchone()
    return {**vychozi, **(r["hodnota"] if r else {})}


def uloz(conn, kdo, klic, hodnota):
    stare = nacti(conn, klic)
    conn.execute("INSERT INTO nastaveni (klic, hodnota, zmenil) VALUES (%s, %s, %s) ON CONFLICT (klic) DO UPDATE "
                 "SET hodnota = EXCLUDED.hodnota, zmenil = EXCLUDED.zmenil, zmeneno = now()", (klic, Jsonb(hodnota), kdo))
    zmeny = {k: (stare.get(k), v) for k, v in hodnota.items() if stare.get(k) != v}
    if zmeny:
        audit.zapis(conn, kdo, "nastaveni", klic, "zmena", {k: a for k, (a, _) in zmeny.items()},
                    {k: b for k, (_, b) in zmeny.items()})
