"""Levé menu aplikace: moduly a jejich podmoduly podle rolí uživatele (jako v Raynetu).

Každý modul má hlavní odkaz, ikonu, role (None = každý přihlášený s rolí; admin vidí vše) a prefixy cest,
podle kterých se pozná, že je modul aktivní. Podmoduly mají vlastní role (jinak stejné jako modul).
Aktivní podmodul se určí podle cesty a parametrů dotazu (nejpřesnější shoda vyhrává).
"""
from urllib.parse import parse_qsl, urlsplit

from . import auth

OBCHOD = ("obchodnik", "technik")
CTENI_OBCHOD = OBCHOD + ("ctenar",)
ZAKAZKY = ("obchodnik", "technik", "planovac", "sklad", "vyroba", "ctenar")
SKLAD = ("sklad", "planovac", "technik", "obchodnik", "vyroba", "ctenar")
CENIK = ("spravce_cen", "technik", "ctenar", "obchodnik")
NAKUP = ("sklad", "planovac", "technik", "obchodnik", "ctenar", "spravce_cen")
VYROBA = ("planovac", "technik", "vyroba", "sklad", "obchodnik", "ctenar")
ADMIN = ("admin",)

MENU = [
    {"klic": "prehled", "text": "Přehled", "ikona": "prehled", "url": "/", "role": None, "prefixy": ()},
    {"klic": "poptavky", "text": "Poptávky", "ikona": "poptavky", "url": "/poptavky", "role": CTENI_OBCHOD,
     "prefixy": ("/poptavky",), "deti": [
         ("Aktivní", "/poptavky", None),
         ("Moje poptávky", "/poptavky?moje=1", None),
         ("Archiv", "/poptavky?slozka=archiv", None),
         ("Koš", "/poptavky?slozka=kos", ADMIN),
         ("Nová poptávka", "/poptavky/nova", OBCHOD),
         ("Poptávka z e-mailu", "/poptavky/z-emailu", OBCHOD),
     ]},
    {"klic": "kalkulace", "text": "Kalkulace", "ikona": "kalkulace", "url": "/kalkulace", "role": CTENI_OBCHOD,
     "prefixy": ("/kalkulace", "/kontrola"), "deti": [
         ("Přehled kalkulací", "/kalkulace", None),
         ("Moje kalkulace", "/kalkulace?moje=1", None),
         ("Kontrola a schválení", "/kontrola", None),
         ("Všechny verze", "/kalkulace?vse=1", None),
     ]},
    {"klic": "zakaznici", "text": "Zákazníci", "ikona": "zakaznici", "url": "/zakaznici", "role": CTENI_OBCHOD,
     "prefixy": ("/zakaznici",), "deti": [
         ("Seznam zákazníků", "/zakaznici", None),
         ("Nový zákazník", "/zakaznici/novy", OBCHOD),
     ]},
    {"klic": "zakazky", "text": "Zakázky", "ikona": "zakazky", "url": "/zakazky", "role": ZAKAZKY,
     "prefixy": ("/zakazky",), "deti": [
         ("Otevřené", "/zakazky", None),
         ("Čeká na zálohu", "/zakazky?stav=ceka_zaloha", None),
         ("Příprava výroby", "/zakazky?stav=priprava", None),
         ("Ve výrobě", "/zakazky?stav=ve_vyrobe", None),
         ("Všechny zakázky", "/zakazky?stav=vse", None),
     ]},
    {"klic": "sklad", "text": "Sklad", "ikona": "sklad", "url": "/sklad", "role": SKLAD,
     "prefixy": ("/sklad",), "deti": [
         ("Stavy skladu", "/sklad", None),
         ("Pod minimem", "/sklad?minimum=1", None),
         ("Pohyby", "/sklad/pohyby", None),
         ("Nová skladová karta", "/sklad/karta/nova", ("sklad",)),
     ]},
    {"klic": "nakup", "text": "Nákup", "ikona": "nakup", "url": "/nakup", "role": NAKUP,
     "prefixy": ("/nakup",), "deti": [
         ("Co objednat", "/nakup", None),
         ("Objednávky", "/nakup/objednavky", None),
         ("Návrhy k odeslání", "/nakup/objednavky?stav=navrh", None),
         ("Dodavatelé", "/nakup/dodavatele", None),
         ("Nová objednávka", "/nakup/objednavky/nova", ("sklad",)),
     ]},
    {"klic": "vyroba", "text": "Výroba", "ikona": "vyroba", "url": "/vyroba", "role": VYROBA,
     "prefixy": ("/vyroba", "/zdroje"), "deti": [
         ("Fronta a plán", "/vyroba", None),
         ("Vytížení zdrojů", "/vyroba/vytizeni", None),
         ("Zdroje", "/zdroje", None),
         ("Nový zdroj", "/zdroje/novy", ("planovac",)),
     ]},
    {"klic": "ciselniky", "text": "Číselníky", "ikona": "ciselniky", "url": "/cenik", "role": CENIK,
     "prefixy": ("/cenik",), "deti": [
         ("Přehled a verze ceníku", "/cenik", None),
         ("Materiál", "/cenik/material", None),
         ("Práce a sazby", "/cenik/prace", None),
         ("Parametry a koeficienty", "/cenik/parametr", None),
         ("Nabídky dodavatelů (B2B)", "/cenik/b2b", ("spravce_cen",)),
         ("Import", "/cenik/import", ("spravce_cen",)),
     ]},
    {"klic": "sprava", "text": "Správa", "ikona": "sprava", "url": "/uzivatele", "role": ADMIN,
     "prefixy": ("/uzivatele", "/nastaveni", "/audit", "/strediska", "/kategorie"), "deti": [
         ("Uživatelé a role", "/uzivatele", ADMIN),
         ("Střediska", "/strediska", ADMIN),
         ("Číselníky kategorií", "/kategorie", ADMIN),
         ("Nastavení", "/nastaveni", ADMIN),
         ("Auditní záznam", "/audit", ADMIN),
     ]},
]


def _smi(u, role):
    if not u or not u.get("role"):
        return False
    return role is None or auth.ma_roli(u, *role)


def _shoda(url, cesta, dotaz):
    """Skóre shody odkazu podmodulu s aktuální stránkou (0 = neshoduje se)."""
    c = urlsplit(url)
    parametry = dict(parse_qsl(c.query))
    if any(dotaz.get(k) != v for k, v in parametry.items()):
        return 0
    if cesta == c.path:
        return 1000 + 10 * len(parametry) + len(c.path)
    if cesta.startswith(c.path.rstrip("/") + "/"):
        # detail pod seznamem (např. /poptavky/P-26-0001) – ale ne pod jiným podmodulem s delší cestou
        return 100 + len(c.path)
    return 0


def menu(u, cesta="", dotaz=""):
    """Položky menu pro uživatele: [{text, ikona, url, aktivni, deti: [{text, url, aktivni}]}]."""
    dotaz = dict(parse_qsl(dotaz or ""))
    vysledek = []
    for m in MENU:
        if not _smi(u, m["role"]):
            continue
        aktivni = cesta == "/" if m["url"] == "/" else any(cesta == p or cesta.startswith(p + "/") for p in m["prefixy"])
        deti = [{"text": t, "url": url, "aktivni": False} for t, url, role in m.get("deti", [])
                if _smi(u, role if role is not None else m["role"])]
        if aktivni and deti:
            skore = [_shoda(d["url"], cesta, dotaz) for d in deti]
            nej = max(skore)
            if nej:
                deti[skore.index(nej)]["aktivni"] = True
        vysledek.append({"klic": m["klic"], "text": m["text"], "ikona": m["ikona"], "url": m["url"],
                         "aktivni": aktivni, "deti": deti})
    return vysledek
