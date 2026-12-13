"""Práva uživatelů (Luděk 11. 12. 2026): moduly × akce (čtení, zápis, úprava, mazání) s rozsahem dat
a zvláštní práva. Role jsou upravitelné šablony práv (Správa → Role a práva), uživatel může mít více rolí
(práva se sčítají, platí širší rozsah) a u konkrétního člověka jde právo přidat nebo odebrat (výjimka).

Rozsah: „vse“ = všechny záznamy, „stredisko“ = jen přiřazená střediska (sklad, nákup, výroba, zakázky),
„moje“ = jen záznamy, kde je uživatel obchodníkem, technikem nebo je založil (poptávky, kalkulace, zakázky).
Mazání = do koše / vyřazení / zrušení s možností obnovy, nic se nemaže natrvalo.
Administrátor (role admin) smí vždy vše – pojistka, aby se nedalo zamknout.
"""
from fastapi import HTTPException

AKCE = {"cteni": "Čtení", "zapis": "Zápis", "uprava": "Úprava", "mazani": "Mazání"}
ROZSAHY = {"vse": "Vše", "stredisko": "Středisko", "moje": "Jen moje"}
PORADI_ROZSAHU = {"moje": 1, "stredisko": 2, "vse": 3}
ZADNE = "zadne"                       # výjimka u uživatele: právo odebrané

S, O, V = ("vse", "stredisko"), ("vse", "moje"), ("vse",)
SZ = ("vse", "stredisko", "moje")

# modul → název, povolené rozsahy, akce s popisem (co akce v modulu znamená)
MODULY = {
    "poptavky": {"nazev": "Poptávky", "rozsahy": O, "akce": {
        "cteni": "seznam a detail poptávek, přílohy, historie",
        "zapis": "nová poptávka (ručně, z e-mailu), nahrání příloh a fotek",
        "uprava": "údaje, stav, řešitelé, archiv, poznámky, chat s Claudem, analýza a smazání přílohy",
        "mazani": "smazání do koše, koš a obnova"}},
    "logistika": {"nazev": "Logistika (přepravy a dopravci)", "rozsahy": V, "akce": {
        "cteni": "přepravy, nabídky dopravců, stavy a náklady",
        "zapis": "nová přeprava, poptávka dopravcům", "uprava": "údaje, nabídky, výběr a objednávka dopravce, stavy",
        "mazani": "zrušení přepravy"}},
    "faktury": {"nazev": "Faktury (iDoklad)", "rozsahy": V, "akce": {
        "cteni": "seznam faktur, stavy úhrad, faktury u zakázky a firmy",
        "zapis": "vystavení zálohové faktury a doplatku do iDokladu, synchronizace",
        "uprava": "ruční přiřazení faktury k zakázce", "mazani": "—"}},
    "zakaznici": {"nazev": "Firmy a osoby (CRM)", "rozsahy": V, "akce": {
        "cteni": "seznam a karta firmy a osoby", "zapis": "nová firma (ARES), osoba, dokument",
        "uprava": "údaje, vztahy, adresy, kontaktní osoby", "mazani": "odebrání osoby, adresy, dokumentu"}},
    "produkty": {"nazev": "Produkty a prodejní ceníky", "rozsahy": V, "akce": {
        "cteni": "produkty a služby, ceníky, ceny v hladinách", "zapis": "nový produkt / služba, nový ceník",
        "uprava": "popisy, prodejní ceny, DPH, obrázky, hladiny a pravidla ceníku",
        "mazani": "vyřazení produktu, zrušení ceníku, smazání obrázku"}},
    "sms": {"nazev": "SMS", "rozsahy": V, "akce": {
        "cteni": "odchozí a příchozí SMS, historie", "zapis": "odeslání SMS (do fronty)",
        "uprava": "šablony SMS, označení příchozích", "mazani": "zrušení SMS ve frontě"}},
    "marketing": {"nazev": "Marketingové kampaně", "rozsahy": V, "akce": {
        "cteni": "kampaně, statistiky, skupiny, odhlášení", "zapis": "nová kampaň, skupina, souhlas",
        "uprava": "obsah, příjemci, test, odeslání a naplánování kampaně",
        "mazani": "zrušení kampaně, odebrání odhlášení"}},
    "aktivity": {"nazev": "Úkoly a události", "rozsahy": O, "akce": {
        "cteni": "úkoly a kalendář (Jen moje = kde je řešitelem, účastníkem nebo je založil)",
        "zapis": "nový úkol a událost", "uprava": "úprava, splnění, přeřazení řešiteli",
        "mazani": "zrušení úkolu nebo události"}},
    "kalkulace": {"nazev": "Kalkulace", "rozsahy": O, "akce": {
        "cteni": "kalkulace, verze, porovnání, kontrola", "zapis": "nová kalkulace, verze, varianta, import matice",
        "uprava": "parametry, části střechy, texty nabídky, přepočet, vzdálenost"}},
    "zakazky": {"nazev": "Zakázky", "rozsahy": SZ, "akce": {
        "cteni": "seznam a detail zakázek", "zapis": "rezervace materiálu",
        "uprava": "stav, termíny, středisko, výrobní sklad", "mazani": "zrušení rezervace"}},
    "smlouvy": {"nazev": "Smlouvy", "rozsahy": V, "akce": {
        "cteni": "seznam a detail smluv, PDF a Word", "zapis": "nová smlouva ze zakázky, rámcová smlouva, dodatek",
        "uprava": "pasáže, údaje, odeslání, nahrání podepsané smlouvy, knihovna pasáží",
        "mazani": "zrušení smlouvy"}},
    "protokoly": {"nazev": "Předávací protokoly a dodací listy", "rozsahy": V, "akce": {
        "cteni": "seznam a PDF protokolů a dodacích listů", "zapis": "nový protokol / dodací list ze zakázky",
        "uprava": "vyplnění, fotky, podpisy, uzavření a odeslání klientovi", "mazani": "zrušení rozpracovaného"}},
    "sklad": {"nazev": "Sklad", "rozsahy": S, "akce": {
        "cteni": "stavy, karty, pohyby", "zapis": "nová karta, příjem, převod, inventura",
        "uprava": "úprava karty, minima, obrázek", "mazani": "vyřazení karty"}},
    "nakup": {"nazev": "Nákup", "rozsahy": S, "akce": {
        "cteni": "co objednat, objednávky", "zapis": "objednávky (z návrhu i ruční), příjem proti objednávce",
        "uprava": "položky, termíny, odeslání, uzavření zbytku", "mazani": "zrušení objednávky"}},
    "dodavatele": {"nazev": "Dodavatelé", "rozsahy": V, "akce": {
        "cteni": "seznam a karta dodavatele", "zapis": "nový dodavatel (i tlačítkem + ve výběru)",
        "uprava": "údaje, zástupce, lhůta", "mazani": "vyřazení dodavatele"}},
    "montaze": {"nazev": "Montáže a čety", "rozsahy": V, "akce": {
        "cteni": "montáže, výzvy četám, čety, fotky", "zapis": "nová montáž ze zakázky, poptávka montáže četám",
        "uprava": "údaje, přiřazení čety, odpověď za četu, zahájení a dokončení, fotky",
        "mazani": "zrušení a obnovení montáže"}},
    "reklamace": {"nazev": "Reklamace", "rozsahy": V, "akce": {
        "cteni": "reklamace, lhůty, potvrzení, fotky", "zapis": "nová reklamace (z firmy, zakázky)",
        "uprava": "údaje, posouzení, vyřízení, zamítnutí, četa, náklady, potvrzení klientovi e-mailem",
        "mazani": "zrušení a obnovení reklamace"}},
    "servis": {"nazev": "Servis", "rozsahy": V, "akce": {
        "cteni": "servisní zásahy, termíny, fotky", "zapis": "nový servisní zásah",
        "uprava": "údaje, termín, četa, vyřízení, náklady", "mazani": "zrušení a obnovení zásahu"}},
    **{f"data_{k}": {"nazev": f"Data – {n}", "rozsahy": O, "akce": {
        "cteni": "vidět složku v aplikaci a stahovat soubory", "zapis": "nahrávat soubory (modul Nahrát)",
        "mazani": "mazat soubory (do koše Disku)"}}
       for k, n in (("podklady", "Poptávka a podklady klienta"), ("projekt", "Projektová dokumentace"),
                    ("nabidka", "Nabídky a kalkulace"), ("smlouvy", "Smlouvy a protokoly"),
                    ("montaz", "Výroba a montáž"), ("servis", "Reklamace a servis"), ("zamereni", "Data ze zaměření"))},
    "vyroba": {"nazev": "Výroba", "rozsahy": S, "akce": {
        "cteni": "fronta, plán, vytížení", "zapis": "odvedení operace (hotovo)",
        "uprava": "časy operací zakázky"}},
    "zdroje": {"nazev": "Zdroje výroby", "rozsahy": S, "akce": {
        "cteni": "stroje, pracoviště, čety", "zapis": "nový zdroj, odstávka",
        "uprava": "úprava zdroje", "mazani": "smazání odstávky, vyřazení zdroje"}},
    "cenik": {"nazev": "Ceník materiálu a práce", "rozsahy": V, "akce": {
        "cteni": "materiál, práce, verze ceníku", "zapis": "nová položka, import ceníku",
        "uprava": "ceny a pracnost", "mazani": "vyřazení položky"}},
    "parametry": {"nazev": "Parametry a koeficienty výrobků", "rozsahy": V, "akce": {
        "cteni": "parametry výrobků", "zapis": "import šablony kalkulace", "uprava": "úprava parametrů",
        "mazani": "vyřazení parametru"}},
    "kategorie": {"nazev": "Číselníky kategorií", "rozsahy": V, "akce": {
        "zapis": "nová hodnota tlačítkem +", "uprava": "přejmenování, pořadí (Správa)",
        "mazani": "vyřazení hodnoty"}},
    "sprava": {"nazev": "Správa (uživatelé, role, střediska, nastavení, audit)", "rozsahy": V, "akce": {
        "cteni": "uživatelé, role, střediska, audit", "uprava": "změny uživatelů, rolí, středisek a nastavení"}},
}

ZVLASTNI = {
    "schvaleni_kalkulace": "Schválení kalkulace",
    "korekce_kalkulace": "Ruční korekce kalkulace a koeficienty",
    "odeslani_nabidky": "Odeslání nabídky, přijetí, kód obchodního případu",
    "ceny": "Nákupní ceny a marže",
    "b2b": "B2B ceny dodavatelů",
    "vyjimka_zalohy": "Výjimka brány zálohy a ruční zápis zálohy",
    "export": "Export do Excelu",
    "tisk": "Tisk a PDF",
    "vydej_materialu": "Výdej materiálu do zakázky",
    "zarazeni_vyroby": "Schválení výroby (zařazení zakázky do fronty)",
    "schvaleni_planu": "Schválení plánu (pořadí fronty)",
    "kredit": "Kredit, platební podmínky a ceník firmy",
    "mazani_aktivit": "Mazání úkolů a událostí (koš a obnovení)",
}


def _plna_matice():
    p = {(m, a): "vse" for m, d in MODULY.items() for a in d["akce"]}
    p.update({("*", z): "vse" for z in ZVLASTNI})
    return p


def efektivni(conn, u):
    """Výsledná práva uživatele: {(modul, akce): rozsah}; zvláštní práva pod modulem „*“."""
    role = list(u["role"] or [])
    if "admin" in role:
        return _plna_matice()
    prava = {}
    for r in conn.execute("SELECT modul, akce, rozsah FROM role_pravo WHERE role = ANY(%s)", (role,)).fetchall():
        k = (r["modul"], r["akce"])
        if PORADI_ROZSAHU.get(r["rozsah"], 0) > PORADI_ROZSAHU.get(prava.get(k), 0):
            prava[k] = r["rozsah"]
    for r in conn.execute("SELECT modul, akce, rozsah FROM uzivatel_pravo WHERE email = %s", (u["email"],)).fetchall():
        k = (r["modul"], r["akce"])
        if r["rozsah"] == ZADNE:
            prava.pop(k, None)
        else:
            prava[k] = r["rozsah"]
    return prava


def rozsah(u, modul, akce):
    """Rozsah práva (vse / stredisko / moje), nebo None = bez práva."""
    p = u.get("prava")
    if p is None:                                   # uživatel načtený bez DB (testy, skripty): výchozí matice rolí
        p = vychozi_prava(u.get("role") or [])
    return p.get((modul, akce))


def vychozi_prava(role):
    """Práva podle výchozí (seed) matice, bez databáze."""
    if "admin" in role:
        return _plna_matice()
    prava = {}
    for r, m, a, rz in vychozi_radky():
        if r in role and PORADI_ROZSAHU.get(rz, 0) > PORADI_ROZSAHU.get(prava.get((m, a)), 0):
            prava[(m, a)] = rz
    return prava


def smi(u, modul, akce="cteni"):
    return rozsah(u, modul, akce) is not None


def zvlastni(u, klic):
    return rozsah(u, "*", klic) is not None


def vidi_modul(u, modul):
    """Modul se ukáže v menu, když má uživatel některou akci (pro modul bez čtení – kategorie – zápis)."""
    return any(smi(u, modul, a) for a in MODULY[modul]["akce"])


def over(u, modul, akce):
    if not smi(u, modul, akce):
        raise HTTPException(status_code=403, detail=f"K této akci nemáte oprávnění ({MODULY[modul]['nazev']} – "
                                                    f"{AKCE.get(akce, akce).lower()}).")


def over_zvlastni(u, klic):
    if not zvlastni(u, klic):
        raise HTTPException(status_code=403, detail=f"K této akci nemáte oprávnění ({ZVLASTNI[klic]}).")


def jen_moje(u, modul, akce="cteni"):
    """E-mail uživatele, pokud smí jen „svoje“ záznamy, jinak None (bez omezení vlastníkem)."""
    return u["email"] if rozsah(u, modul, akce) == "moje" else None


def je_moje(u, p):
    """Patří poptávka (nebo záznam s poptávkou) uživateli: obchodník, technik nebo zakladatel."""
    e = u["email"]
    return e in (p.get("obchodnik"), p.get("technik"), p.get("vytvoril"))


# --- výchozí matice rolí = chování aplikace do verze 0.28 (role se dají v aplikaci upravit)


VYCHOZI = {
    "obchodnik": {
        "poptavky": {"cteni": "vse", "zapis": "vse", "uprava": "vse"},
        "zakaznici": {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"},
        "kalkulace": {"cteni": "vse", "zapis": "vse", "uprava": "vse"},
        "zakazky": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko", "mazani": "stredisko"},
        "sklad": {"cteni": "stredisko"}, "nakup": {"cteni": "stredisko"}, "dodavatele": {"cteni": "vse"},
        "vyroba": {"cteni": "stredisko"}, "zdroje": {"cteni": "stredisko"},
        "cenik": {"cteni": "vse"}, "parametry": {"cteni": "vse"},
        "*": ["odeslani_nabidky", "ceny", "export", "tisk"]},
    "technik": {
        "poptavky": {"cteni": "vse", "zapis": "vse", "uprava": "vse"},
        "zakaznici": {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"},
        "kalkulace": {"cteni": "vse", "zapis": "vse", "uprava": "vse"},
        "zakazky": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko", "mazani": "stredisko"},
        "sklad": {"cteni": "stredisko"}, "nakup": {"cteni": "stredisko"}, "dodavatele": {"cteni": "vse"},
        "vyroba": {"cteni": "stredisko", "uprava": "stredisko"}, "zdroje": {"cteni": "stredisko"},
        "cenik": {"cteni": "vse"}, "parametry": {"cteni": "vse"},
        "*": ["schvaleni_kalkulace", "korekce_kalkulace", "odeslani_nabidky", "ceny", "export", "tisk"]},
    "spravce_cen": {
        "cenik": {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"}, "parametry": {"cteni": "vse"},
        "nakup": {"cteni": "stredisko"}, "dodavatele": {"cteni": "vse"}, "kategorie": {"zapis": "vse"},
        "*": ["ceny", "b2b", "export", "tisk"]},
    "vyroba": {
        "zakazky": {"cteni": "stredisko"}, "sklad": {"cteni": "stredisko"},
        "vyroba": {"cteni": "stredisko", "zapis": "stredisko"}, "zdroje": {"cteni": "stredisko"},
        "*": ["vydej_materialu", "tisk"]},
    "sklad": {
        "sklad": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko", "mazani": "stredisko"},
        "nakup": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko", "mazani": "stredisko"},
        "dodavatele": {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"},
        "zakazky": {"cteni": "stredisko"}, "vyroba": {"cteni": "stredisko"}, "zdroje": {"cteni": "stredisko"},
        "kategorie": {"zapis": "vse"},
        "*": ["vydej_materialu", "ceny", "export", "tisk"]},
    "planovac": {
        "zakazky": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko", "mazani": "stredisko"},
        "sklad": {"cteni": "stredisko"}, "nakup": {"cteni": "stredisko"}, "dodavatele": {"cteni": "vse"},
        "vyroba": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko"},
        "zdroje": {"cteni": "stredisko", "zapis": "stredisko", "uprava": "stredisko", "mazani": "stredisko"},
        "*": ["zarazeni_vyroby", "schvaleni_planu", "ceny", "export", "tisk"]},
    "ctenar": {
        "poptavky": {"cteni": "vse"}, "zakaznici": {"cteni": "vse"}, "kalkulace": {"cteni": "vse"},
        "zakazky": {"cteni": "stredisko"}, "sklad": {"cteni": "stredisko"}, "nakup": {"cteni": "stredisko"},
        "dodavatele": {"cteni": "vse"}, "vyroba": {"cteni": "stredisko"}, "zdroje": {"cteni": "stredisko"},
        "cenik": {"cteni": "vse"}, "parametry": {"cteni": "vse"},
        "*": ["ceny", "b2b", "export", "tisk"]},
}

# úkoly a události (v0.32.0, migrace 023): tým vidí vše, ostatní jen svoje; upravuje a ruší každý svoje
for _r in ("obchodnik", "technik", "planovac"):
    VYCHOZI[_r]["aktivity"] = {"cteni": "vse", "zapis": "vse", "uprava": "moje", "mazani": "moje"}
for _r in ("spravce_cen", "vyroba", "sklad"):
    VYCHOZI[_r]["aktivity"] = {"cteni": "moje", "zapis": "vse", "uprava": "moje", "mazani": "moje"}
VYCHOZI["ctenar"]["aktivity"] = {"cteni": "vse"}

# produkty a prodejní ceníky (v0.33.0, migrace 024): ceníky spravuje správce cen, ostatní čtou
for _r in ("obchodnik", "technik", "sklad", "ctenar"):
    VYCHOZI[_r]["produkty"] = {"cteni": "vse"}
VYCHOZI["spravce_cen"]["produkty"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"}

# SMS a marketing (v0.34.0, migrace 025)
for _r in ("obchodnik", "technik", "planovac"):
    VYCHOZI[_r]["sms"] = {"cteni": "vse", "zapis": "vse"}
VYCHOZI["obchodnik"]["marketing"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse"}
VYCHOZI["ctenar"]["sms"] = {"cteni": "vse"}
VYCHOZI["ctenar"]["marketing"] = {"cteni": "vse"}


def vychozi_radky():
    """Řádky (role, modul, akce, rozsah) výchozí matice – pro založení v migraci / testech."""
    for role, moduly in VYCHOZI.items():
        for modul, akce in moduly.items():
            if modul == "*":
                for z in akce:
                    yield role, "*", z, "vse"
            else:
                for a, r in akce.items():
                    yield role, modul, a, r


# --- správa rolí

def role_seznam(conn):
    return conn.execute(
        "SELECT r.*, (SELECT count(*) FROM uzivatel u WHERE r.kod = ANY(u.role) AND u.aktivni) AS uzivatelu "
        "FROM role r ORDER BY r.poradi, r.nazev").fetchall()


def role(conn, kod):
    r = conn.execute("SELECT * FROM role WHERE kod = %s", (kod,)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Role nenalezena.")
    return r


def matice_role(conn, kod):
    return {(r["modul"], r["akce"]): r["rozsah"] for r in conn.execute(
        "SELECT modul, akce, rozsah FROM role_pravo WHERE role = %s", (kod,)).fetchall()}


def matice_z_formulare(f, vyjimky=False):
    """Formulář matice → {(modul, akce): rozsah}. Pole p__<modul>__<akce> = rozsah / prázdné / zadne;
    zvláštní z__<klic> = 1 (u výjimek z__<klic> = pridat / odebrat / prázdné)."""
    m = {}
    for modul, d in MODULY.items():
        for akce in d["akce"]:
            v = (f.get(f"p__{modul}__{akce}") or "").strip()
            if not v:
                continue
            if v == ZADNE and vyjimky:
                m[(modul, akce)] = ZADNE
            elif v in d["rozsahy"]:
                m[(modul, akce)] = v
            else:
                raise HTTPException(status_code=400, detail=f"Neplatný rozsah {v} u {d['nazev']}.")
    for klic in ZVLASTNI:
        v = (f.get(f"z__{klic}") or "").strip()
        if vyjimky:
            if v == "pridat":
                m[("*", klic)] = "vse"
            elif v == "odebrat":
                m[("*", klic)] = ZADNE
        elif v:
            m[("*", klic)] = "vse"
    return m


def uloz_roli(conn, kdo, kod, nazev, popis, matice):
    from . import audit
    r = role(conn, kod)
    if r["kod"] == "admin":
        raise HTTPException(status_code=409, detail="Administrátor má vždy všechna práva a nejde upravit.")
    stara = matice_role(conn, kod)
    conn.execute("UPDATE role SET nazev = %s, popis = %s WHERE kod = %s",
                 ((nazev or r["nazev"]).strip()[:100], (popis or "").strip()[:500], kod))
    conn.execute("DELETE FROM role_pravo WHERE role = %s", (kod,))
    for (modul, akce), rozsah_ in matice.items():
        conn.execute("INSERT INTO role_pravo (role, modul, akce, rozsah) VALUES (%s, %s, %s, %s)",
                     (kod, modul, akce, rozsah_))
    if stara != matice or r["nazev"] != nazev:
        audit.zapis(conn, kdo, "role", kod, "zmena", {"nazev": r["nazev"], "prava": _txt(stara)},
                    {"nazev": nazev, "prava": _txt(matice)})


def zaloz_roli(conn, kdo, kod, nazev, podle=None):
    import re

    from . import audit
    kod = re.sub(r"[^a-z0-9_]", "", (kod or "").strip().lower().replace(" ", "_"))[:30]
    if len(kod) < 2 or not (nazev or "").strip():
        raise HTTPException(status_code=400, detail="Vyplňte kód (písmena a číslice) a název role.")
    if conn.execute("SELECT 1 FROM role WHERE kod = %s", (kod,)).fetchone():
        raise HTTPException(status_code=409, detail=f"Role {kod} už existuje.")
    poradi = conn.execute("SELECT coalesce(max(poradi), 0) + 1 AS n FROM role").fetchone()["n"]
    conn.execute("INSERT INTO role (kod, nazev, popis, poradi) VALUES (%s, %s, '', %s)", (kod, nazev.strip()[:100], poradi))
    if podle and podle != "admin":
        conn.execute("INSERT INTO role_pravo (role, modul, akce, rozsah) SELECT %s, modul, akce, rozsah FROM role_pravo "
                     "WHERE role = %s", (kod, podle))
    audit.zapis(conn, kdo, "role", kod, "zalozeni", None, {"nazev": nazev, "podle": podle})
    return kod


def smaz_roli(conn, kdo, kod):
    from . import audit
    r = role(conn, kod)
    if r["systemova"]:
        raise HTTPException(status_code=409, detail="Výchozí roli nejde smazat (jde upravit její práva).")
    if conn.execute("SELECT 1 FROM uzivatel WHERE %s = ANY(role)", (kod,)).fetchone():
        raise HTTPException(status_code=409, detail="Roli mají přiřazenou uživatelé – nejdřív jim ji odeberte.")
    conn.execute("DELETE FROM role WHERE kod = %s", (kod,))
    audit.zapis(conn, kdo, "role", kod, "smazani", {"nazev": r["nazev"]}, None)


def vyjimky(conn, email):
    return {(r["modul"], r["akce"]): r["rozsah"] for r in conn.execute(
        "SELECT modul, akce, rozsah FROM uzivatel_pravo WHERE email = %s", (email,)).fetchall()}


def uloz_vyjimky(conn, kdo, email, matice):
    from . import audit
    stare = vyjimky(conn, email)
    if stare == matice:
        return
    conn.execute("DELETE FROM uzivatel_pravo WHERE email = %s", (email,))
    for (modul, akce), rozsah_ in matice.items():
        conn.execute("INSERT INTO uzivatel_pravo (email, modul, akce, rozsah) VALUES (%s, %s, %s, %s)",
                     (email, modul, akce, rozsah_))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", {"vyjimky": _txt(stare)}, {"vyjimky": _txt(matice)})


def _txt(m):
    return {f"{k[0]}.{k[1]}": v for k, v in sorted(m.items())}

# faktury z iDokladu (v0.38.0, migrace 028)
VYCHOZI["obchodnik"]["faktury"] = {"cteni": "vse", "zapis": "vse"}
for _r in ("technik", "planovac", "ctenar"):
    VYCHOZI[_r]["faktury"] = {"cteni": "vse"}

# logistika (v0.40.0, migrace 030)
for _r in ("planovac", "sklad"):
    VYCHOZI[_r]["logistika"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"}
VYCHOZI["obchodnik"]["logistika"] = {"cteni": "vse", "zapis": "vse"}
for _r in ("technik", "vyroba", "ctenar"):
    VYCHOZI[_r]["logistika"] = {"cteni": "vse"}

# smlouvy, protokoly a dodací listy (v1.0.5, migrace 036)
VYCHOZI["obchodnik"]["smlouvy"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"}
for _r in ("technik", "planovac", "ctenar"):
    VYCHOZI[_r]["smlouvy"] = {"cteni": "vse"}
for _r in ("obchodnik", "technik", "planovac", "vyroba", "sklad"):
    VYCHOZI[_r]["protokoly"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse"}
VYCHOZI["ctenar"]["protokoly"] = {"cteni": "vse"}

# montáže a čety (v1.6.0, migrace 049)
VYCHOZI["planovac"]["montaze"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"}
for _r in ("obchodnik", "technik"):
    VYCHOZI[_r]["montaze"] = {"cteni": "vse", "zapis": "vse", "uprava": "vse"}
for _r in ("vyroba", "sklad", "ctenar"):
    VYCHOZI[_r]["montaze"] = {"cteni": "vse"}

# reklamace a servis (v1.8.0, migrace 050)
for _r in ("obchodnik", "technik"):
    for _m in ("reklamace", "servis"):
        VYCHOZI[_r][_m] = {"cteni": "vse", "zapis": "vse", "uprava": "vse", "mazani": "vse"}
for _m in ("reklamace", "servis"):
    VYCHOZI["planovac"][_m] = {"cteni": "vse", "zapis": "vse", "uprava": "vse"}
    VYCHOZI["vyroba"][_m] = {"cteni": "vse"}
    VYCHOZI["ctenar"][_m] = {"cteni": "vse"}

# data zakázek na Google Disku – práva po podsložkách (v1.9.0, migrace 052)
_VSE = ("podklady", "projekt", "nabidka", "smlouvy", "montaz", "servis", "zamereni")
for _k in _VSE:
    VYCHOZI["obchodnik"][f"data_{_k}"] = {"cteni": "vse", "zapis": "vse"}
    VYCHOZI["technik"][f"data_{_k}"] = {"cteni": "vse"}
    VYCHOZI["ctenar"][f"data_{_k}"] = {"cteni": "vse"}
for _k in ("podklady", "projekt", "montaz", "servis", "zamereni"):
    VYCHOZI["technik"][f"data_{_k}"]["zapis"] = "vse"
for _k in ("projekt", "smlouvy", "montaz", "servis", "zamereni"):
    VYCHOZI["planovac"][f"data_{_k}"] = {"cteni": "vse"}
VYCHOZI["planovac"]["data_montaz"]["zapis"] = "vse"
for _k in ("projekt", "montaz", "zamereni"):
    VYCHOZI["vyroba"][f"data_{_k}"] = {"cteni": "vse"}
VYCHOZI["vyroba"]["data_montaz"]["zapis"] = "vse"
VYCHOZI["projektant"] = {"data_projekt": {"cteni": "vse", "zapis": "vse", "mazani": "vse"},
                         "data_zamereni": {"cteni": "vse"}, "data_podklady": {"cteni": "vse"}}
