"""Levé menu aplikace: moduly a jejich podmoduly podle práv uživatele (jako v Raynetu).

Každý modul má hlavní odkaz, ikonu, „pravo“ a prefixy cest, podle kterých se pozná, že je modul aktivní.
Pravo: None = každý přihlášený s rolí; "modul" nebo ("modul", "modul2") = má v některém modulu aspoň jednu
akci; ("modul", "akce") = konkrétní akce; ("*", "klic") = zvláštní právo; funkce(u) = vlastní podmínka.
Podmoduly bez vlastního práva dědí právo modulu (u modulu se jménem modulu práv = jeho čtení).
Aktivní podmodul se určí podle cesty a parametrů dotazu (nejpřesnější shoda vyhrává).
"""
from urllib.parse import parse_qsl, urlsplit

from . import prava

DATA_SLOZKY = ("podklady", "projekt", "nabidka", "smlouvy", "montaz", "servis", "zamereni")

MENU = [
    {"klic": "prehled", "text": "Přehled", "ikona": "prehled", "url": "/", "pravo": None, "prefixy": ()},
    {"klic": "data", "text": "Data", "ikona": "dokumenty", "url": "/data",
     "pravo": lambda u: any(prava.smi(u, f"data_{k}", "cteni") for k in DATA_SLOZKY),
     "prefixy": ("/data", "/nahrat"), "deti": [
         ("Data zakázek", "/data", lambda u: any(prava.smi(u, f"data_{k}", "cteni") for k in DATA_SLOZKY)),
         ("Nahrát soubory", "/nahrat", lambda u: any(prava.smi(u, f"data_{k}", "zapis") for k in DATA_SLOZKY)),
     ]},
    {"klic": "aktivity", "text": "Úkoly a kalendář", "ikona": "historie", "url": "/ukoly", "pravo": "aktivity",
     "prefixy": ("/ukoly", "/kalendar", "/aktivity"), "deti": [
         ("Moje úkoly", "/ukoly", ("aktivity", "cteni")),
         ("Po termínu", "/ukoly?po_terminu=1", ("aktivity", "cteni")),
         ("Kalendář", "/kalendar", ("aktivity", "cteni")),
         ("Události", "/ukoly?druh=udalost", ("aktivity", "cteni")),
         ("Nový úkol", "/aktivity/nova?druh=ukol", ("aktivity", "zapis")),
     ]},
    {"klic": "zakaznici", "text": "Firmy (CRM)", "ikona": "zakaznici", "url": "/firmy", "pravo": "zakaznici",
     "prefixy": ("/firmy", "/osoby", "/zakaznici", "/chaty", "/posta"), "deti": [
         ("Všechny firmy", "/firmy", ("zakaznici", "cteni")),
         ("Zákazníci", "/firmy?vztah=zakaznik", ("zakaznici", "cteni")),
         ("Dodavatelé", "/firmy?vztah=dodavatel", ("zakaznici", "cteni")),
         ("Obchodní partneři", "/firmy?vztah=b2b", ("zakaznici", "cteni")),
         ("Osoby", "/osoby", ("zakaznici", "cteni")),
         ("Chaty z webu", "/chaty", ("zakaznici", "cteni")),
         ("E-maily", "/posta", ("zakaznici", "cteni")),
         ("Architekti a designéři", "/firmy?vztah=projektant", ("zakaznici", "cteni")),
         ("Stavební firmy", "/firmy?vztah=stavebni_firma", ("zakaznici", "cteni")),
         ("Nová firma", "/zakaznici/novy", ("zakaznici", "zapis")),
     ]},
    {"klic": "komunikace", "text": "SMS a marketing", "ikona": "email", "url": "/sms", "pravo": ("sms", "marketing"),
     "prefixy": ("/sms", "/marketing"), "deti": [
         ("SMS", "/sms", ("sms", "cteni")),
         ("Příchozí SMS", "/sms?smer=in", ("sms", "cteni")),
         ("Nová SMS", "/sms?smer=nova", ("sms", "zapis")),
         ("Kampaně", "/marketing", ("marketing", "cteni")),
         ("Skupiny příjemců", "/marketing/skupiny", ("marketing", "cteni")),
         ("Souhlasy a odhlášení", "/marketing/odhlaseni", ("marketing", "cteni")),
     ]},
    {"klic": "poptavky", "text": "Poptávky", "ikona": "poptavky", "url": "/poptavky", "pravo": "poptavky",
     "prefixy": ("/poptavky",), "deti": [
         ("Aktivní", "/poptavky", ("poptavky", "cteni")),
         ("Moje poptávky", "/poptavky?moje=1", ("poptavky", "cteni")),
         ("Archiv", "/poptavky?slozka=archiv", ("poptavky", "cteni")),
         ("Koš", "/poptavky?slozka=kos", ("poptavky", "mazani")),
         ("Nová poptávka", "/poptavky/nova", ("poptavky", "zapis")),
         ("Poptávka z e-mailu", "/poptavky/z-emailu", ("poptavky", "zapis")),
     ]},
    {"klic": "kalkulace", "text": "Kalkulace", "ikona": "kalkulace", "url": "/kalkulace", "pravo": "kalkulace",
     "prefixy": ("/kalkulace", "/kontrola", "/nabidky"), "deti": [
         ("Přehled kalkulací", "/kalkulace", ("kalkulace", "cteni")),
         ("Moje kalkulace", "/kalkulace?moje=1", ("kalkulace", "cteni")),
         ("Kontrola a schválení", "/kontrola", ("kalkulace", "cteni")),
         ("Nabídky", "/nabidky", ("kalkulace", "cteni")),
         ("Všechny verze", "/kalkulace?vse=1", ("kalkulace", "cteni")),
     ]},
    {"klic": "prodej", "text": "Prodej a ceníky", "ikona": "cenik", "url": "/produkty", "pravo": "produkty",
     "prefixy": ("/produkty", "/ceniky"), "deti": [
         ("Produkty a služby", "/produkty", ("produkty", "cteni")),
         ("Ceníky", "/ceniky", ("produkty", "cteni")),
         ("Nový produkt", "/produkty/novy", ("produkty", "zapis")),
         ("Nová služba", "/produkty/novy?sluzba=1", ("produkty", "zapis")),
         ("Nový ceník", "/ceniky/novy", ("produkty", "zapis")),
     ]},
    {"klic": "zakazky", "text": "Zakázky", "ikona": "zakazky", "url": "/zakazky", "pravo": "zakazky",
     "prefixy": ("/zakazky", "/vyhodnoceni"), "deti": [
         ("Otevřené", "/zakazky", ("zakazky", "cteni")),
         ("Čeká na zálohu", "/zakazky?stav=ceka_zaloha", ("zakazky", "cteni")),
         ("Příprava výroby", "/zakazky?stav=priprava", ("zakazky", "cteni")),
         ("Ve výrobě", "/zakazky?stav=ve_vyrobe", ("zakazky", "cteni")),
         ("Všechny zakázky", "/zakazky?stav=vse", ("zakazky", "cteni")),
         ("Vyhodnocení zakázek", "/vyhodnoceni", lambda u: prava.smi(u, "zakazky", "cteni") and prava.zvlastni(u, "ceny")),
     ]},
    {"klic": "faktury", "text": "Faktury", "ikona": "faktura", "url": "/faktury", "pravo": "faktury",
     "prefixy": ("/faktury",), "deti": [
         ("Všechny faktury", "/faktury", ("faktury", "cteni")),
         ("Neuhrazené", "/faktury?stav=neuhrazene", ("faktury", "cteni")),
         ("Po splatnosti", "/faktury?stav=po_splatnosti", ("faktury", "cteni")),
         ("Zálohové faktury", "/faktury?druh=zalohova", ("faktury", "cteni")),
         ("Nespárované", "/faktury?stav=nesparovane", ("faktury", "cteni")),
     ]},
    {"klic": "smlouvy", "text": "Smlouvy a protokoly", "ikona": "smlouva", "url": "/smlouvy",
     "pravo": lambda u: prava.vidi_modul(u, "smlouvy") or prava.vidi_modul(u, "protokoly"),
     "prefixy": ("/smlouvy", "/protokoly"), "deti": [
         ("Smlouvy", "/smlouvy", ("smlouvy", "cteni")),
         ("K podpisu", "/smlouvy?stav=odeslana", ("smlouvy", "cteni")),
         ("Předávací protokoly", "/protokoly?druh=predavaci", ("protokoly", "cteni")),
         ("Dodací listy", "/protokoly?druh=dodaci", ("protokoly", "cteni")),
         ("Vzory smluv", "/smlouvy/vzory", ("smlouvy", "cteni")),
         ("VOP a ochrana údajů", "/smlouvy/dokumenty", ("smlouvy", "cteni")),
     ]},
    {"klic": "sklad", "text": "Sklad", "ikona": "sklad", "url": "/sklad", "pravo": "sklad",
     "prefixy": ("/sklad",), "deti": [
         ("Stavy skladu", "/sklad", ("sklad", "cteni")),
         ("Pod minimem", "/sklad?minimum=1", ("sklad", "cteni")),
         ("Pohyby", "/sklad/pohyby", ("sklad", "cteni")),
         ("Nová skladová karta", "/sklad/karta/nova", ("sklad", "zapis")),
     ]},
    {"klic": "nakup", "text": "Nákup", "ikona": "nakup", "url": "/nakup", "pravo": ("nakup", "dodavatele"),
     "prefixy": ("/nakup",), "deti": [
         ("Co objednat", "/nakup", ("nakup", "cteni")),
         ("Objednávky", "/nakup/objednavky", ("nakup", "cteni")),
         ("Návrhy k odeslání", "/nakup/objednavky?stav=navrh", ("nakup", "cteni")),
         ("Dodavatelé", "/nakup/dodavatele", ("dodavatele", "cteni")),
         ("Nová objednávka", "/nakup/objednavky/nova", ("nakup", "zapis")),
     ]},
    {"klic": "logistika", "text": "Logistika", "ikona": "doprava", "url": "/logistika", "pravo": "logistika",
     "prefixy": ("/logistika",), "deti": [
         ("Otevřené přepravy", "/logistika", ("logistika", "cteni")),
         ("K vyřízení", "/logistika?stav=k_reseni", ("logistika", "cteni")),
         ("Plán přeprav", "/logistika?stav=plan", ("logistika", "cteni")),
         ("Všechny přepravy", "/logistika?stav=vse", ("logistika", "cteni")),
         ("Dopravci", "/logistika/dopravci", ("logistika", "cteni")),
         ("Nová přeprava", "/logistika/nova", ("logistika", "zapis")),
     ]},
    {"klic": "vyroba", "text": "Výroba", "ikona": "vyroba", "url": "/vyroba", "pravo": ("vyroba", "zdroje"),
     "prefixy": ("/vyroba", "/zdroje"), "deti": [
         ("Fronta a plán", "/vyroba", ("vyroba", "cteni")),
         ("Vytížení zdrojů", "/vyroba/vytizeni", ("vyroba", "cteni")),
         ("Zdroje", "/zdroje", ("zdroje", "cteni")),
         ("Nový zdroj", "/zdroje/novy", ("zdroje", "zapis")),
     ]},
    {"klic": "montaze", "text": "Montáže", "ikona": "montaz", "url": "/montaze", "pravo": "montaze",
     "prefixy": ("/montaze",), "deti": [
         ("Otevřené montáže", "/montaze", ("montaze", "cteni")),
         ("Poptávka u čet", "/montaze?stav=poptavka", ("montaze", "cteni")),
         ("Nástup do 14 dnů", "/montaze?stav=tyden", ("montaze", "cteni")),
         ("Nikdo nepřijal", "/montaze?stav=nikdo", ("montaze", "cteni")),
         ("Všechny montáže", "/montaze?stav=vse", ("montaze", "cteni")),
         ("Čety", "/montaze/cety", ("montaze", "cteni")),
     ]},
    {"klic": "servis", "text": "Reklamace a servis", "ikona": "servis", "url": "/reklamace", "pravo": ("reklamace", "servis"),
     "prefixy": ("/reklamace", "/servis"), "deti": [
         ("Reklamace", "/reklamace", ("reklamace", "cteni")),
         ("Lhůta reklamace", "/reklamace?stav=lhuta", ("reklamace", "cteni")),
         ("Nová reklamace", "/reklamace/nova", ("reklamace", "zapis")),
         ("Servisní zásahy", "/servis", ("servis", "cteni")),
         ("Nový servisní zásah", "/servis/nova", ("servis", "zapis")),
         ("Všechny reklamace", "/reklamace?stav=vse", ("reklamace", "cteni")),
     ]},
    {"klic": "ciselniky", "text": "Číselníky", "ikona": "ciselniky", "url": "/cenik", "pravo": ("cenik", "parametry"),
     "prefixy": ("/cenik",), "deti": [
         ("Přehled a verze ceníku", "/cenik", ("cenik", "cteni")),
         ("Materiál", "/cenik/material", ("cenik", "cteni")),
         ("Práce a sazby", "/cenik/prace", ("cenik", "cteni")),
         ("Parametry a koeficienty", "/cenik/parametr", ("parametry", "cteni")),
         ("Nabídky dodavatelů (B2B)", "/cenik/b2b",
          lambda u: prava.zvlastni(u, "b2b") and prava.smi(u, "cenik", "uprava")),
         ("Import", "/cenik/import", lambda u: prava.smi(u, "cenik", "zapis") or prava.smi(u, "parametry", "zapis")),
     ]},
    {"klic": "sprava", "text": "Správa", "ikona": "sprava", "url": "/uzivatele", "pravo": ("sprava", "kategorie"),
     "prefixy": ("/uzivatele", "/role", "/nastaveni", "/audit", "/strediska", "/kategorie", "/schranky"), "deti": [
         ("Uživatelé", "/uzivatele", ("sprava", "cteni")),
         ("Role a práva", "/role", ("sprava", "cteni")),
         ("Střediska", "/strediska", ("sprava", "cteni")),
         ("Číselníky kategorií", "/kategorie", ("kategorie", "uprava")),
         ("Nastavení", "/nastaveni", ("sprava", "cteni")),
         ("Vzhled aplikace", "/nastaveni/vzhled", ("sprava", "cteni")),
         ("Pravidla", "/nastaveni/pravidla", ("sprava", "cteni")),
         ("Šablony sestav", "/nastaveni/sestavy", ("sprava", "cteni")),
         ("Šablony nabídek", "/nastaveni/nabidky", ("sprava", "cteni")),
         ("Návod k aplikaci", "/nastaveni/navod", ("sprava", "cteni")),
         ("Google Disk", "/nastaveni/disk", ("sprava", "cteni")),
         ("Překlady (jazyky)", "/nastaveni/preklady", ("sprava", "cteni")),
         ("Pošta a kalendář (M365)", "/schranky", ("sprava", "cteni")),
         ("CRIBIS (lustrace firem)", "/nastaveni/cribis", ("sprava", "cteni")),
         ("Auditní záznam", "/audit", ("sprava", "cteni")),
     ]},
]


def _smi(u, pravo):
    if not u or not u.get("role"):
        return False
    if pravo is None:
        return True
    if callable(pravo):
        return bool(pravo(u))
    if isinstance(pravo, str):
        return prava.vidi_modul(u, pravo)
    if len(pravo) == 2 and (pravo[0] == "*" or pravo[1] in prava.AKCE):
        return prava.rozsah(u, *pravo) is not None
    return any(prava.vidi_modul(u, m) for m in pravo)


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
        if not _smi(u, m["pravo"]):
            continue
        aktivni = cesta == "/" if m["url"] == "/" else any(cesta == p or cesta.startswith(p + "/") for p in m["prefixy"])
        deti = [{"text": t, "url": url, "aktivni": False} for t, url, pravo in m.get("deti", [])
                if _smi(u, pravo if pravo is not None else m["pravo"])]
        if aktivni and deti:
            skore = [_shoda(d["url"], cesta, dotaz) for d in deti]
            nej = max(skore)
            if nej:
                deti[skore.index(nej)]["aktivni"] = True
        url = m["url"]
        if deti and not any(d["url"].split("?")[0] == url for d in deti):   # hlavní stránku nevidí → první dostupná
            url = deti[0]["url"]
        vysledek.append({"klic": m["klic"], "text": m["text"], "ikona": m["ikona"], "url": url,
                         "aktivni": aktivni, "deti": deti})
    return vysledek
