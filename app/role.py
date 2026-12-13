"""Role uživatelů podle specifikace (část Uživatelé, role a přihlášení). Jeden uživatel může mít více rolí."""

ROLE = {
    "admin": ("Administrátor", "Vše: uživatelé a role, číselníky, koeficienty, šablony produktů, nastavení integrací"),
    "obchodnik": ("Obchodník", "Poptávky a zákazníci, zadání parametrů, spuštění kalkulace, návrh nabídky, "
                                "odeslání nabídky klientovi"),
    "technik": ("Technik", "Zadání a úprava parametrů u zákazníka, ruční korekce položek, schválení kalkulace"),
    "spravce_cen": ("Správce cen", "Úprava číselníků materiálu a práce, B2B nákupní ceny, import nabídek dodavatelů"),
    "vyroba": ("Výroba", "Zakázky, sklad a plán výroby bez cen, výdej materiálu do zakázky, hotové operace"),
    "sklad": ("Sklad a nákup", "Skladové karty, příjem, výdej, převody, inventura, dodavatelé, objednávky a příjem proti objednávce"),
    "planovac": ("Plánovač", "Zakázky, rezervace materiálu, fronta výroby, zdroje a odstávky, montáže a čety"),
    "ctenar": ("Čtenář", "Přehledy, porovnání verzí, marže"),
    "projektant": ("Projektant", "Projektová dokumentace a data ze zaměření zakázek (modul Data, Nahrát)"),
}

# Moduly aplikace (specifikace, část Moduly aplikace): kdo je vidí a ve které etapě přibudou.
MODULY = [
    {"klic": "poptavky", "nazev": "Zákazníci a poptávky", "etapa": 1, "url": "/poptavky",
     "role": {"obchodnik", "technik", "ctenar"}},
    {"klic": "material", "nazev": "Číselník materiálu", "etapa": 1, "url": "/cenik/material",
     "role": {"spravce_cen", "technik", "ctenar", "obchodnik"}},
    {"klic": "prace", "nazev": "Číselník práce", "etapa": 1, "url": "/cenik/prace",
     "role": {"spravce_cen", "technik", "ctenar", "obchodnik"}},
    {"klic": "koeficienty", "nazev": "Koeficienty a pravidla", "etapa": 1, "url": "/cenik/parametr",
     "role": {"spravce_cen", "technik", "ctenar", "obchodnik"}},
    {"klic": "kalkulace", "nazev": "Kalkulace", "etapa": 1, "url": "/kalkulace", "role": {"obchodnik", "technik", "ctenar"}},
    {"klic": "schvaleni", "nazev": "Kontrola a schválení", "etapa": 1, "url": "/kontrola",
     "role": {"technik", "obchodnik"}},
    {"klic": "verze", "nazev": "Verze a porovnání", "etapa": 2, "url": "/kalkulace?vse=1",
     "role": {"obchodnik", "technik", "ctenar"}},
    {"klic": "zakazky", "nazev": "Zakázky", "etapa": 3, "url": "/zakazky",
     "role": {"obchodnik", "technik", "planovac", "sklad", "vyroba", "ctenar"}},
    {"klic": "sklad", "nazev": "Sklad", "etapa": 3, "url": "/sklad",
     "role": {"sklad", "planovac", "technik", "obchodnik", "vyroba", "ctenar"}},
    {"klic": "nakup", "nazev": "Nákup – potřeba materiálu, objednávky, dodavatelé", "etapa": 3, "url": "/nakup",
     "role": {"sklad", "planovac", "technik", "obchodnik", "ctenar", "spravce_cen"}},
    {"klic": "vyroba", "nazev": "Výroba – fronta, plán a zdroje", "etapa": 3, "url": "/vyroba",
     "role": {"planovac", "technik", "vyroba", "sklad", "obchodnik", "ctenar"}},
    {"klic": "montaze", "nazev": "Montáže a čety", "etapa": 3, "url": "/montaze",
     "role": {"planovac", "technik", "obchodnik", "vyroba", "sklad", "ctenar"}},
    {"klic": "reklamace", "nazev": "Reklamace a servis", "etapa": 3, "url": "/reklamace",
     "role": {"obchodnik", "technik", "planovac", "vyroba", "ctenar"}},
]


def nazev(role):
    return ROLE.get(role, (role, ""))[0]


PRAVA_MODULU = {"poptavky": "poptavky", "material": "cenik", "prace": "cenik", "koeficienty": "parametry",
                "kalkulace": "kalkulace", "schvaleni": "kalkulace", "verze": "kalkulace", "zakazky": "zakazky",
                "sklad": "sklad", "nakup": "nakup", "vyroba": "vyroba", "montaze": "montaze", "reklamace": "reklamace"}


def moduly_pro(u):
    """Moduly (dlaždice na přehledu), které uživatel uvidí – podle práva čtení (Správa → Role a práva)."""
    from . import prava
    return [m for m in MODULY if prava.smi(u, PRAVA_MODULU[m["klic"]], "cteni")]
