"""Nastavení firmy a výchozí texty nabídky (upravuje administrátor na /nastaveni)."""
from psycopg.types.json import Jsonb

from . import audit

FIRMA_POLE = [
    ("nazev", "Název firmy", "WOOD FORTE"),
    ("adresa", "Adresa", ""),
    ("ico", "IČO", "28575903"),
    ("dic", "DIČ", "CZ28575903"),
    ("telefon", "Telefon", "+420 734 255 225"),
    ("email", "E-mail", "obchod@comfort-group.cz"),
    ("email_reklamace", "E-mail pro reklamace", "reklamace@wood-forte.eu"),
    ("web", "Web", "www.wood-forte.cz"),
    ("pravni_nazev", "Obchodní firma (do smluv)", "Comfort group, s.r.o. – divize WOOD FORTE"),
    ("sidlo", "Sídlo (do smluv)", "Argentinská 1027/20, Holešovice, 170 00 Praha 7"),
    ("zapis", "Zápis v OR (do smluv)", "vedeném Městským soudem v Praze, oddíl C, vložka 155503"),
    ("jednatel", "Jedná za firmu (do smluv)", "Luděk Lošťák"),
    ("ucet", "Bankovní účet (do smluv)", ""),
    ("provozovny", "Provozovny",
     "Bohdanečská 203, 190 17 Praha 9 – Vinoř; Rýmařov"),
    ("vychozi_obchodnik", "Výchozí obchodník (e-mail)",
     "lostak@wood-forte.eu"),
    ("resitel_poptavek", "Řešitel poptávek (e-mail)",
     "petra.cejkova@wood-forte.eu"),
]

# Vysvětlivky pod poli Nastavení → Firma (dají se skrýt tlačítkem Popisky).
FIRMA_NAPOVEDA = {
    "pravni_nazev": "Smluvní strana ve smlouvách; první část (před „–“) je v patičce a kartě firmy v nabídkách.",
    "ico": "Údaje firmy se tisknou do Word nabídek (patička, kontakty na konci) a do podpisu v e-mailech.",
    "email_reklamace": "V nabídkách v části o záruce a reklamacích.",
    "zapis": "Zápis v obchodním rejstříku.",
    "provozovny": "Pro výpočet vzdálenosti, oddělené středníkem.",
    "vychozi_obchodnik": "Dostane úkol odeslat nabídku, když poptávka nemá obchodníka.",
    "resitel_poptavek": "Volá nové poptávky a chaty z webu, dostává úkoly z formulářů a chatu.",
}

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

ZAVER_PERGOLA = (
    "Ceny jsou uvedeny bez DPH. Elektroinstalace, LED osvětlení (není-li v nabídce) a stavební práce nejsou součástí "
    "dodávky.\n"
    "STAVEBNÍ PŘIPRAVENOST (zajišťuje objednatel): rovný a přístupný terén nebo hotový podklad (terasa, dlažba) v místě "
    "stavby; u přistavěné pergoly nosná fasáda pro kotvení nástěnné vaznice; přístup pro dodávku materiálu a plocha "
    "pro jeho složení; přístup k elektřině 230 V. Betonové patky zajišťuje objednatel, není-li v nabídce uvedeno "
    "jinak. Případné stavební povolení / ohlášení není součástí nabídky.")

ZAVER_CARPORT = (
    "Ceny jsou uvedeny bez DPH. Dodávka fotovoltaiky, elektroinstalace a stavební práce nejsou součástí dodávky. "
    "Průřezy nosníků vycházejí z předběžného statického návrhu – před výrobou je ověří statik.\n"
    "STAVEBNÍ PŘIPRAVENOST (zajišťuje objednatel): rovný a přístupný terén nebo hotová zpevněná plocha v místě "
    "stavby; u přistavěného carportu nosná zeď domu pro kotvení nástěnné vaznice; přístup pro dodávku materiálu "
    "a plocha pro jeho složení; přístup k elektřině 230 V. Betonové patky zajišťuje objednatel, není-li v nabídce "
    "uvedeno jinak.")

ZAVER_SCHODISTE = (
    "Ceny jsou uvedeny bez DPH. Připojení LED osvětlení na elektroinstalaci (provede elektrikář), stavební úpravy "
    "otvoru ve stropě a dokončovací práce na omítkách nejsou součástí dodávky. Rozměry a tvar schodiště upřesní "
    "zaměření technikem.\n"
    "STAVEBNÍ PŘIPRAVENOST (zajišťuje objednatel): hotové podlahy v obou podlažích (nebo známá výška jejich skladeb), "
    "dokončené omítky a obklady stěn v prostoru schodiště, nosná zeď nebo strop pro kotvení, volný přístup a vynesení "
    "materiálu, přístup k elektřině 230 V.")

ZAVER_DVERE = (
    "Ceny jsou uvedeny bez DPH. Stavební úpravy otvorů, zednické zapravení, malby a elektroinstalace nejsou součástí "
    "dodávky. Rozměry upřesní zaměření stavebních otvorů technikem.\n"
    "STAVEBNÍ PŘIPRAVENOST (zajišťuje objednatel): stavební otvory v rozměrech dle zaměření, hotové omítky a podlahy "
    "(u skryté zárubně a stavebního pouzdra osazení před omítkou dle domluvy), volný přístup k otvorům, přístup "
    "k elektřině 230 V.")

ZAVER_STOLY = (
    "Ceny jsou uvedeny bez DPH. Masivní dřevo je živý materiál – drobné rozdíly v kresbě a barvě mezi vzorkem "
    "a výrobkem nejsou vadou. Před výrobou zašleme výkres ke schválení.\n"
    "DODÁNÍ: volný přístup a vynesení na místo určení; u nadrozměrných desek je potřeba ověřit průchodnost dveří "
    "a schodiště.")

ZAVER_POSTELE = (
    "Ceny jsou uvedeny bez DPH. Masivní dřevo je živý materiál – drobné rozdíly v kresbě a barvě mezi vzorkem "
    "a výrobkem nejsou vadou. Před výrobou zašleme výkres ke schválení.\n"
    "DODÁNÍ: volný přístup a vynesení na místo určení; u patrových a zvýšených postelí je potřeba ověřit výšku stropu "
    "a u montáže ke stěně nosnost stěny pro kotvení.")

ZAVER_AKUSTIKA = (
    "Ceny jsou uvedeny bez DPH. Přeložení elektroinstalace, úpravy podkladu a akustické měření po realizaci nejsou "
    "součástí dodávky, není-li v nabídce uvedeno jinak. Požadovanou třídu reakce na oheň je nutné sdělit předem.\n"
    "STAVEBNÍ PŘIPRAVENOST (zajišťuje objednatel): rovný a suchý podklad (stěna / strop) s nosností pro kotvení, "
    "dokončené mokré procesy a malby, vyklizený prostor v místě montáže, přístup k elektřině 230 V.")

NABIDKA_POLE = [
    ("platnost_dni", "Platnost nabídky (dní)", "30"),
    ("osloveni", "Výchozí oslovení", "Dobrý den,"),
    ("uvod", "Výchozí úvod dopisu", UVOD),
    ("zaver_krov", "Závěr nabídky – krov (stavební připravenost, co není v ceně)", ZAVER_KROV),
    ("zaver_pergola", "Závěr nabídky – pergola", ZAVER_PERGOLA),
    ("zaver_carport", "Závěr nabídky – carport", ZAVER_CARPORT),
    ("zaver_schodiste", "Závěr nabídky – schodiště", ZAVER_SCHODISTE),
    ("zaver_dvere", "Závěr nabídky – dveře", ZAVER_DVERE),
    ("zaver_stoly", "Závěr nabídky – stoly a lavice", ZAVER_STOLY),
    ("zaver_postele", "Závěr nabídky – postele", ZAVER_POSTELE),
    ("zaver_akustika", "Závěr nabídky – akustické stěny", ZAVER_AKUSTIKA),
    ("uvod_krov", "Úvod dopisu – krov (prázdné = obecný úvod)", ""),
    ("uvod_pergola", "Úvod dopisu – pergola (prázdné = obecný úvod)", ""),
    ("uvod_carport", "Úvod dopisu – carport (prázdné = obecný úvod)", ""),
    ("uvod_schodiste", "Úvod dopisu – schodiště (prázdné = obecný úvod)", ""),
    ("uvod_dvere", "Úvod dopisu – dveře (prázdné = obecný úvod)", ""),
    ("uvod_stoly", "Úvod dopisu – stoly a lavice (prázdné = obecný úvod)", ""),
    ("uvod_postele", "Úvod dopisu – postele (prázdné = obecný úvod)", ""),
    ("uvod_akustika", "Úvod dopisu – akustické stěny (prázdné = obecný úvod)", ""),
    ("podekovani", "Rozloučení", "S pozdravem"),
    ("sablona", "Výchozí šablona PDF nabídky", "jednoducha"),
]
# Záložky nastavení s texty a obrázky jednotlivých výrobků
PRODUKTY_NASTAVENI = {"krov": "Krov", "pergola": "Pergola", "carport": "Carport", "schodiste": "Schodiště",
                      "dvere": "Dveře", "stoly": "Stoly a lavice", "postele": "Postele", "akustika": "Akustika"}
SABLONY = {"jednoducha": "Čistá (bez grafiky)", "graficka": "Grafická (logo, barevná hlavička, fotka)"}


def nacti_vychozi():
    """Výchozí texty nabídky z kódu (pro tlačítko „vrátit výchozí text“)."""
    return {k: v for k, _, v in NABIDKA_POLE}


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


# --- obrázky pro grafickou nabídku (logo, úvodní fotografie)

OBRAZKY = {
    "logo": ("Logo firmy – světlé", "PNG s průhledným pozadím nebo JPG; v grafické nabídce leží na modrém pruhu – "
                                    "nejlépe světlá / bílá verze loga.", 2 * 1024 * 1024),
    "logo_dokument": ("Logo firmy – barevné (Word nabídky, podpis)", "Barevná verze loga na bílé pozadí: nahradí logo "
                                                                     "v hlavičce Word nabídek a nabídne se do podpisu "
                                                                     "v e-mailech. PNG s průhledným pozadím.",
                      2 * 1024 * 1024),
    "foto_nabidky": ("Výchozí fotografie grafické nabídky", "Použije se u výrobku, který nemá vlastní fotku. "
                                                          "JPG/PNG; ořízne se na široký pruh pod hlavičkou.",
                     8 * 1024 * 1024),
    "foto_krov": ("Fotografie – krov", "Realizace krovu pro grafickou nabídku krovů.", 8 * 1024 * 1024),
    "foto_pergola": ("Fotografie – pergola", "Realizace pergoly pro grafickou nabídku pergol.", 8 * 1024 * 1024),
    "foto_carport": ("Fotografie – carport", "Realizace carportu pro grafickou nabídku carportů.", 8 * 1024 * 1024),
    "foto_schodiste": ("Fotografie – schodiště", "Realizace schodiště pro grafickou nabídku.", 8 * 1024 * 1024),
    "foto_dvere": ("Fotografie – dveře", "Realizace dveří pro grafickou nabídku.", 8 * 1024 * 1024),
    "foto_stoly": ("Fotografie – stoly a lavice", "Realizace stolu / lavic pro grafickou nabídku.", 8 * 1024 * 1024),
    "foto_postele": ("Fotografie – postele", "Realizace postele pro grafickou nabídku.", 8 * 1024 * 1024),
    "foto_akustika": ("Fotografie – akustika", "Realizace akustického obkladu pro grafickou nabídku.", 8 * 1024 * 1024),
}


def foto_nabidky(conn, produkt):
    """Fotka do grafické nabídky: vlastní fotka výrobku, jinak výchozí."""
    return obrazek(conn, f"foto_{produkt}") or obrazek(conn, "foto_nabidky")


def uloz_obrazek(conn, kdo, klic, obsah):
    """Uloží logo / fotku (zkontroluje, zmenší, logo jako PNG, fotku jako JPG)."""
    import base64
    import io

    from fastapi import HTTPException
    from PIL import Image
    if klic not in OBRAZKY:
        raise HTTPException(status_code=404, detail="Neznámý obrázek.")
    nazev, _, limit = OBRAZKY[klic]
    if not obsah or len(obsah) > limit:
        raise HTTPException(status_code=400, detail=f"{nazev}: soubor chybí nebo je větší než {limit // 1024 // 1024} MB.")
    try:
        img = Image.open(io.BytesIO(obsah))
        img.load()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"{nazev}: soubor není obrázek (PNG nebo JPG).")
    buf = io.BytesIO()
    if klic in ("logo", "logo_dokument"):
        img.thumbnail((1600, 800))
        img.save(buf, "PNG")
        mime = "image/png"
    else:
        img = img.convert("RGB")
        img.thumbnail((2400, 2400))
        img.save(buf, "JPEG", quality=85)
        mime = "image/jpeg"
    data = buf.getvalue()
    conn.execute("INSERT INTO nastaveni (klic, hodnota, zmenil) VALUES (%s, %s, %s) ON CONFLICT (klic) DO UPDATE "
                 "SET hodnota = EXCLUDED.hodnota, zmenil = EXCLUDED.zmenil, zmeneno = now()",
                 (f"obrazek_{klic}", Jsonb({"mime": mime, "data": base64.b64encode(data).decode()}), kdo))
    audit.zapis(conn, kdo, "nastaveni", f"obrazek_{klic}", "zmena", None, {"velikost": len(data), "mime": mime})


def obrazek(conn, klic):
    """Bajty obrázku, nebo None."""
    import base64
    r = conn.execute("SELECT hodnota FROM nastaveni WHERE klic = %s", (f"obrazek_{klic}",)).fetchone()
    return base64.b64decode(r["hodnota"]["data"]) if r else None


def smaz_obrazek(conn, kdo, klic):
    conn.execute("DELETE FROM nastaveni WHERE klic = %s", (f"obrazek_{klic}",))
    audit.zapis(conn, kdo, "nastaveni", f"obrazek_{klic}", "smazani", None, None)


def logo_dokumentu(conn):
    """Barevné logo pro Word nabídky a podpis: nahrané v Nastavení, jinak výchozí logo WOOD FORTE ze šablon nabídek."""
    data = obrazek(conn, "logo_dokument")
    if data:
        return data
    import zipfile
    from pathlib import Path
    try:
        with zipfile.ZipFile(Path(__file__).parent / "sablony_nabidek" / "krov.docx") as z:
            return z.read("word/media/image1.png")
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


def firma_dokumentu(conn):
    """Údaje firmy pro dokumenty (nabídky, podpis): prázdná pole nahradí výchozí hodnoty z FIRMA_POLE."""
    vychozi = {k: v for k, _, v in FIRMA_POLE}
    f = nacti(conn, "firma") or {}
    return {k: (f.get(k) or "").strip() or vychozi.get(k, "") for k in vychozi}
