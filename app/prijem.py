"""Příjem poptávek z webových formulářů (Tally → Make → aplikace).

Make předá odpověď formuláře beze změny (JSON z webhooku Tally). Aplikace:
1. dohledá nebo založí zákazníka (IČO s ARES, jinak e-mail), založí poptávku se zdrojem „formulář“,
2. převede odpovědi na parametry výrobku (štítky polí = list Vstupy matice) a stáhne přiložené soubory,
3. spočítá vzdálenost z mapy, nechá Clauda rozebrat přílohy (doplní jen prázdné parametry) a spočítá kalkulaci V1,
4. vrátí Make údaje pro e-mail Luďkovi (oznámení) a pro e-mail klientovi s návodem, když poptávka není úplná
   (stejná pravidla jako dřívější scénáře Make: „poradit“ / „zaměření“ / „neúplná“).
Stejná odpověď formuláře (responseId) se podruhé nezaloží.
"""
import json
import logging
import urllib.request

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import db
from . import poptavky as pp
from .engine import produkty
from .prijem_stitky import STITKY

log = logging.getLogger(__name__)
KDO = "formular"                                 # autor záznamů z formuláře

FORMULARE = {"4arDBY": "krov", "EqWrdr": "pergola", "aOdP2B": "carport", "xVY1EG": "schodiste", "yXYR8p": "dvere",
             "bZdEdg": "stoly", "VpJBzg": "postele", "Kp1NlA": "akustika", "jeQLjY": "rd"}
SKRYTY_PRODUKT = {"krov": "krov", "krovy": "krov", "pergola": "pergola", "pergoly": "pergola", "carport": "carport",
                  "carporty": "carport", "schodiste": "schodiste", "dvere": "dvere", "stoly-lavice": "stoly",
                  "stoly": "stoly", "postele": "postele", "akusticke-steny": "akustika", "akustika": "akustika",
                  "rd": "rd"}

# Texty pro e-mail klientovi (pomocný scénář Make „Neúplná poptávka“) – převzato ze scénářů poptávek
EMAIL = {
    "krov": ("krovu", "Krov", "<li>projektovou dokumentaci nebo výkres krovu,</li><li>rozměry objektu (délka a šířka),"
             "</li><li>tvar a sklon střechy,</li><li>typ krytiny,</li><li>v jaké fázi je stavba,</li>"),
    "pergola": ("pergoly", "Pergola", "<li>šířku a hloubku pergoly, případně náčrt s rozměry,</li><li>zda bude pergola "
                "přistavěná k domu, nebo samostatně stojící,</li><li>představu o zastřešení (pevná střecha, polykarbonát, "
                "bez střechy),</li><li>na čem bude pergola stát (dlažba, beton, trávník),</li><li>fotografie fasády domu "
                "v místě pergoly,</li>"),
    "carport": ("carportu", "Carport", "<li>počet aut a přibližné rozměry carportu,</li><li>zda bude carport přistavěný "
                "k domu, nebo samostatně stojící,</li><li>typ střechy a krytiny,</li><li>na čem bude carport stát "
                "(dlažba, beton, štěrk),</li><li>přístup pro dopravu materiálu na místo,</li>"),
    "schodiste": ("schodiště", "Schodiště", "<li>výšku od podlahy k podlaze,</li><li>rozměr otvoru ve stropě,</li><li>tvar "
                  "schodiště (rovné, do L, do U, točité),</li><li>typ konstrukce a zábradlí,</li><li>stav podlah (hotové / "
                  "před dokončením),</li>"),
    "dvere": ("dveří", "Dveře", "<li>počet dveří,</li><li>rozměry stavebních otvorů a tloušťku zdi,</li><li>typ zárubně,"
              "</li><li>zda mají být dveře plné, nebo prosklené, a směr otevírání,</li><li>zda jde o dveře do interiéru, "
              "nebo vstupní,</li>"),
    "stoly": ("stolů a lavic", "Stoly a lavice", "<li>co poptáváte (stůl, lavice, celá sestava),</li><li>rozměry nebo "
              "počet míst k sezení,</li><li>tvar desky a typ podnože,</li><li>druh dřeva,</li><li>kde bude nábytek "
              "(domácnost, restaurace, venku),</li>"),
    "postele": ("postele", "Postel na míru", "<li>rozměr matrace,</li><li>typ postele (jednolůžko, manželská, patrová),"
                "</li><li>zda chcete úložný prostor, rošt a matraci,</li><li>druh dřeva,</li><li>fotografie místnosti,"
                "</li>"),
    "akustika": ("akustického obkladu", "Akustické stěny", "<li>typ prostoru a co chcete vyřešit (ozvěna, hluk, design),"
                 "</li><li>zda jde o stěnu, strop, nebo zavěšené lamely,</li><li>rozměry ploch a světlou výšku "
                 "místnosti,</li><li>podklad (zděná stěna, sádrokarton, beton),</li><li>počet zásuvek, vypínačů a světel "
                 "v ploše obkladu,</li>"),
}


# --- čtení odpovědi Tally

def _text_volby(pole):
    """Hodnota pole jako text: výběr (id voleb → texty, více voleb „, “), číslo, text."""
    hodnota = pole.get("value")
    if hodnota is None:
        return ""
    volby = {o.get("id"): o.get("text") for o in pole.get("options") or []}
    if isinstance(hodnota, list):
        if hodnota and isinstance(hodnota[0], dict):            # soubory
            return ""
        return ", ".join(str(volby.get(h, h)) for h in hodnota if h not in (None, ""))
    if isinstance(hodnota, bool):
        return "true" if hodnota else "false"
    if isinstance(hodnota, float) and hodnota.is_integer():
        hodnota = int(hodnota)
    return str(volby.get(hodnota, hodnota)).strip()


class Odpoved:
    def __init__(self, data):
        self.data = data.get("data") or data
        self.pole = self.data.get("fields") or []
        self.podle_stitku = {}                    # štítek → všechna pole (formulář má např. PSČ na 2 stránkách)
        for f in self.pole:
            stitek = (f.get("label") or "").strip()
            if stitek:
                self.podle_stitku.setdefault(stitek, []).append(f)

    def hodnota(self, *stitky):
        """První vyplněná hodnota (štítky v pořadí, u stejného štítku první vyplněný výskyt)."""
        for s in stitky:
            for f in self.podle_stitku.get(s, ()):
                t = _text_volby(f)
                if t:
                    return t
        return ""

    def soubory(self):
        for f in self.pole:
            if f.get("type") == "FILE_UPLOAD" and isinstance(f.get("value"), list):
                for s in f["value"]:
                    if isinstance(s, dict) and s.get("url"):
                        yield s

    def produkt(self):
        produkt = FORMULARE.get(self.data.get("formId") or "")
        if not produkt:
            produkt = SKRYTY_PRODUKT.get(self.hodnota("produkt").lower())
        if produkt not in pp.PRODUKTY:
            raise HTTPException(status_code=400, detail=f"Neznámý formulář {self.data.get('formId')} "
                                                        f"({self.data.get('formName')}).")
        return produkt


def _cislo(t):
    try:
        x = float(str(t).replace(",", ".").replace(" ", "").replace(" ", ""))
    except ValueError:
        return ""
    return f"{x:g}" if x else ""


# Texty voleb ve formulářích Tally, které se liší od voleb parametru (výpočet porovnává přesně)
ALIASY_VOLEB = {
    "krov": {"zatepleni": {"Na strop (nevytápěná půda)": "Na strop (neobytná půda)"}},
    "pergola": {"typ_zastreseni": {"Bez střechy": "Bez střechy – jen konstrukce"},
                "dodavka": {"Stavebnice (přířez + spojovací mat.)": "Stavebnice (přířez + spojovací materiál)"}},
    "carport": {"fve": {"Ano – konstrukce, FVE zajistí jiná firma": "Ano – připravit konstrukci"}},
    "stoly": {"druh_stolu": {"Pracovní / kancelářský stůl (výška 750 mm)": "Pracovní stůl (výška 750 mm)"}},
}


def _norm(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return " ".join(t.replace("–", "-").replace("—", "-").split())


def volba_parametru(produkt, par, t):
    """Text volby z formuláře → volba parametru (přesně, alias, stejný text bez diakritiky, nebo jednoznačný začátek
    – „Nevím – poraďte“ → „Nevím“). Vrací (hodnota, poznal)."""
    if not par.volby or t in par.volby:
        return t, True
    alias = ALIASY_VOLEB.get(produkt, {}).get(par.klic, {}).get(t)
    if alias in par.volby:
        return alias, True
    n = _norm(t)
    stejne = [v for v in par.volby if _norm(v) == n]
    if len(stejne) == 1:
        return stejne[0], True
    zacatek = [v for v in par.volby if n.startswith(_norm(v)) or _norm(v).startswith(n)]
    if len(zacatek) == 1:
        return zacatek[0], True
    return t, False


def parametry_z_odpovedi(o, produkt, nezname=None):
    """Odpovědi formuláře → {klíč: text} jen pro parametry, které výrobek v aplikaci má.

    nezname (seznam) – sem se zapíšou volby, které parametr nezná (uloží se tak, jak přišly, a jdou do historie)."""
    definice = produkty.definice(produkt) if produkt in produkty.DEFINICE else None
    if definice is None:
        return {}
    hodnoty = {}
    for klic, (stitky, typ) in STITKY.get(produkt, {}).items():
        par = definice.PARAMETRY.get(klic)
        if par is None:
            continue
        t = o.hodnota(*stitky)
        if typ == "bool" or par.typ == "anone":
            if t:
                hodnoty[klic] = "1" if t.lower() in ("true", "ano", "1") else "0"
        elif typ == "cislo" or par.typ == "cislo":
            c = _cislo(t)
            if c:
                hodnoty[klic] = c
        elif t and t != "-":
            if par.typ == "volba":
                t, poznal = volba_parametru(produkt, par, t)
                if not poznal and nezname is not None:
                    nezname.append(f"{par.popis}: „{t}“ (volby: {', '.join(par.volby)})")
            hodnoty[klic] = t
    if "kontakt" in definice.PARAMETRY and o.hodnota("Jak se máme spojit?"):
        hodnoty["kontakt"] = o.hodnota("Jak se máme spojit?")
    return hodnoty


def stav_poptavky(produkt, h, znalost, kontakt_zpusob):
    """Úplnost poptávky jako dřívější scénáře Make → (stav, chybí)."""
    def chybi_pokud(*dvojice):
        return [popis for klic, popis in dvojice if not h.get(klic)]
    if produkt == "krov":
        chybi = chybi_pokud(("delka_mm", "délka objektu"), ("sirka_mm", "šířka objektu"), ("sklon_st", "sklon střechy"))
    elif produkt == "pergola":
        chybi = chybi_pokud(("delka_mm", "délka"), ("sirka_mm", "šířka / hloubka"))
    elif produkt == "carport":
        chybi = chybi_pokud(("delka_mm", "délka"), ("sirka_mm", "šířka")) \
            + ([] if h.get("vyska_mm") or h.get("vyska_celkova_mm") else ["podjezdná výška"])
    elif produkt == "schodiste":
        chybi = chybi_pokud(("vyska_mm", "konstrukční výška"))
    elif produkt == "dvere":
        chybi = chybi_pokud(("sirka_mm", "šířka otvoru"), ("vyska_mm", "výška otvoru"))
    elif produkt == "postele":
        chybi = [popis for volba, jina, popis in (("sirka_volba", "sirka_jina", "šířka matrace"),
                                                  ("delka_volba", "delka_jina", "délka matrace"))
                 if not _cislo(h.get(jina, "")) and not _cislo(h.get(volba, ""))]
    elif produkt == "stoly":
        typ = (h.get("typ_poptavky") or "").lower()
        chybi = (["co poptáváte (stůl / lavice)"] if not typ else []) \
            + (["délka stolu"] if "stůl" in typ and not h.get("delka_mm") else []) \
            + (["délka lavice"] if "lavic" in typ and not h.get("delka_lav_mm") else [])
    elif produkt == "akustika":
        co = (h.get("co") or "").lower()
        chybi = (["co poptáváte (stěna / strop / lamely)"] if not co else [])
        if "stěn" in co:
            chybi += chybi_pokud(("sirka_steny_mm", "šířka stěny"), ("vyska_steny_mm", "výška stěny"))
        if "strop" in co or "zavěš" in co:
            chybi += chybi_pokud(("delka_stropu_mm", "délka stropu"), ("sirka_stropu_mm", "šířka stropu"))
    else:
        chybi = []
    if "poradit" in (znalost or "").lower():
        return "poradit", chybi
    if not chybi:
        return "kompletni", chybi
    return ("zamereni" if "zaměření" in (kontakt_zpusob or "").lower() else "neuplna"), chybi


# --- zákazník a poptávka

def _zakaznik(conn, o):
    ico = "".join(o.hodnota("IČO").split())
    jmeno, prijmeni = o.hodnota("Jméno"), o.hodnota("Příjmení")
    osoba = " ".join(x for x in (prijmeni, jmeno) if x)
    email = o.hodnota("Email").lower() or None
    telefon = "".join(o.hodnota("Telefonní číslo").split())
    adresa = ", ".join(x for x in (o.hodnota("Ulice a číslo popisné"),
                                   " ".join(x for x in (o.hodnota("PSČ"), o.hodnota("Město")) if x)) if x)
    firma = "firm" in o.hodnota("Typ zákazníka").lower() or "podnikat" in o.hodnota("Typ zákazníka").lower()
    zprava = ""
    if ico and pp.ico_platne(ico.zfill(8)):
        try:
            z, _, _, zprava = pp.zakaznik_podle_klice(conn, KDO, ico)
        except ValueError as e:                 # (ares() hlásí výpadek jako ValueError – pojistka)
            z, zprava = None, str(e)
        if z is None:
            z, _ = pp.zakaznik_zaloz(conn, KDO, {
                "typ": "firma", "nazev": o.hodnota("Název společnosti") or f"IČO {ico}", "ico": ico.zfill(8),
                "dic": (o.hodnota("DIČ") or "").upper() or None, "adresa": adresa, "email": email,
                "telefon": telefon, "raynet_id": None, "poznamka": "založen z webového formuláře, ARES nedostupný"},
                prestoze_email=True)
            zprava = f"Zákazník založen z formuláře bez ARES ({zprava})"
        elif pp.NAZEV_DOPLNIT in (z["nazev"] or "") and o.hodnota("Název společnosti"):
            # ARES neodpověděl → název (a DIČ) z formuláře místo „doplnit název“
            conn.execute("UPDATE zakaznik SET nazev = %s, dic = coalesce(dic, %s) WHERE id = %s",
                         (o.hodnota("Název společnosti"), (o.hodnota("DIČ") or "").upper() or None, z["id"]))
            z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (z["id"],)).fetchone()
            zprava += " – název a DIČ převzaty z formuláře, ověřte v ARES"
        if osoba or email:
            kontakt = conn.execute("SELECT id FROM kontakt WHERE zakaznik_id = %s AND email = %s",
                                   (z["id"], email)).fetchone() if email else None
            if kontakt is None:
                kontakt = {"id": pp.kontakt_uloz(conn, KDO, z["id"], {
                    "jmeno": osoba or email, "funkce": "z webového formuláře", "email": email, "telefon": telefon,
                    "raynet_id": None})}
            return z, kontakt["id"], zprava
        return z, None, zprava
    jiny_typ = []
    if email:
        # e-mail páruje jen zákazníka stejného typu: soukromá osoba se nepřiřadí k firmě, u které má stejný e-mail
        # (např. jako kontaktní osoba), a firma ne k soukromé osobě
        hledany = "firma" if firma else "osoba"
        dup = pp.duplicity(conn, {"email": email})
        stejny = [z for z in dup if (z["typ"] or "osoba") == hledany]
        if firma and ico:                   # neplatné IČO: jen firma se stejným názvem (jinak nová firma bez IČO)
            nazev_f = " ".join(o.hodnota("Název společnosti").lower().split())
            stejny = [z for z in stejny if " ".join((z["nazev"] or "").lower().split()) == nazev_f]
        jiny_typ = [z for z in dup if z not in stejny]
        if stejny:
            return stejny[-1], None, f"Zákazník nalezen podle e-mailu: {stejny[-1]['nazev']}" + (
                f" (shoda u {len(stejny)} zákazníků – ověřte)" if len(stejny) > 1 else "") + (
                f". POZOR: IČO {ico} z formuláře je neplatné, firma {o.hodnota('Název společnosti') or '—'} "
                "nebyla dohledána – ověřte zákazníka" if ico else "")
    nazev = (o.hodnota("Název společnosti") if firma else "") or osoba or email or "Zákazník z formuláře"
    d = {"typ": "firma" if firma and o.hodnota("Název společnosti") else "osoba", "nazev": nazev, "ico": None,
         "dic": (o.hodnota("DIČ") or "").upper() or None, "adresa": adresa, "email": email, "telefon": telefon,
         "raynet_id": None, "poznamka": "založen z webového formuláře"
                                        + (f"; NEPLATNÉ IČO z formuláře: {ico} – ověřit" if ico else "")}
    z, _ = pp.zakaznik_zaloz(conn, KDO, d, prestoze_email=True)
    return z, None, "Zákazník založen z formuláře" + (
        f" (stejný e-mail má i {', '.join(x['nazev'] for x in jiny_typ[:3])} – ověřte, zda nejde o stejného klienta)"
        if jiny_typ else "")


def datum_cesky(t):
    """„2026-12-18“ → „18. 12. 2026“ (jiný text vrátí beze změny)."""
    import datetime
    try:
        d = datetime.date.fromisoformat((t or "").strip()[:10])
    except ValueError:
        return t or ""
    return f"{d.day}. {d.month}. {d.year}"


def termin_kontaktu(o):
    return datum_cesky(o.hodnota("Preferovaný termín kontaktu / zaměření", "Termín kontaktu / zaměření"))


def _popis(o):
    casti = [o.hodnota("Stručně popište, co potřebujete"), o.hodnota("Další popis k poptávce")]
    kontakt = ", ".join(x for x in (o.hodnota("Jak se máme spojit?"), termin_kontaktu(o),
                                    o.hodnota("Preferovaná doba")) if x and x != "-")
    if kontakt:
        casti.append(f"Kontakt: {kontakt}")
    if o.hodnota("Znáte technické parametry své poptávky?"):
        casti.append(f"Zná parametry: {o.hodnota('Znáte technické parametry své poptávky?')}")
    return "\n".join(x for x in casti if x)


def _stahni(url):
    req = urllib.request.Request(url, headers={"User-Agent": "WF-Kalkulace/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(25 * 1024 * 1024 + 1)


def zaloz(data):
    """Krok 1: zákazník, poptávka, parametry, přílohy (jedna transakce). Vrací (cislo, nová?)."""
    o = Odpoved(data)
    rid = o.data.get("responseId") or o.data.get("submissionId")
    produkt = o.produkt()
    soubory = []
    for s in o.soubory():
        try:
            soubory.append((s.get("name") or "soubor", s.get("mimeType") or "", _stahni(s["url"])))
        except Exception as e:  # noqa: BLE001 – soubor se nepodařilo stáhnout, poptávka se založí i tak
            log.warning("Tally: soubor %s nestažen: %s", s.get("name"), e)
            soubory.append((s.get("name") or "soubor", None, str(e)))
    from . import kalkulace as kk
    from . import prilohy
    with db.spojeni() as conn:
        if rid:
            conn.execute("SELECT pg_advisory_xact_lock(4711_0003, hashtext(%s))", (rid,))
            stara = conn.execute("SELECT cislo FROM poptavka WHERE externi_id = %s", (rid,)).fetchone()
            if stara:
                return stara["cislo"], False
        z, kontakt_id, zprava_z = _zakaznik(conn, o)
        psc, mesto, ulice = o.hodnota("PSČ místa realizace"), o.hodnota("Město"), o.hodnota("Ulice a číslo popisné")
        misto = ", ".join(x for x in (ulice, " ".join(x for x in (psc, mesto) if x)) if x)
        p = pp.poptavka_zaloz(conn, KDO, z["id"], {
            "produkt": produkt, "zdroj": "formular", "kontakt_id": kontakt_id, "misto": misto,
            "termin": o.hodnota("Předběžný termín dodání"), "popis": _popis(o), "kod_op": None, "slozka_url": None,
            "obchodnik": None, "technik": None})
        conn.execute("UPDATE poptavka SET externi_id = %s, prijem = %s WHERE id = %s",
                     (rid, Jsonb(o.data), p["id"]))
        pp.udalost(conn, p["id"], KDO, "poznamka", f"Webový formulář {o.data.get('formName') or ''}: {zprava_z}")
        nezname = []
        hodnoty = parametry_z_odpovedi(o, produkt, nezname)
        if hodnoty:
            kk.uloz_parametry(conn, KDO, p, hodnoty, "formular", popis_zdroje="webový formulář")
        if nezname:
            pp.udalost(conn, p["id"], KDO, "poznamka", "POZOR – formulář poslal volbu, kterou výpočet nezná "
                       "(zkontrolujte parametr): " + "; ".join(nezname))
        for nazev, mime, obsah in soubory:
            if mime is None:
                pp.udalost(conn, p["id"], KDO, "poznamka", f"Soubor {nazev} z formuláře se nepodařilo stáhnout: {obsah}")
                continue
            try:
                prilohy.uloz(conn, KDO, p["id"], nazev, mime, obsah, "formular")
            except HTTPException as e:
                pp.udalost(conn, p["id"], KDO, "poznamka", f"Soubor {nazev} z formuláře neuložen: {e.detail}")
        return p["cislo"], True


def _krok(nazev, cislo, fce):
    """Navazující krok (mapa, Claude, kalkulace): chyba nezastaví příjem, zapíše se do historie poptávky."""
    try:
        return fce()
    except Exception as e:  # noqa: BLE001
        detail = getattr(e, "detail", None) or str(e)
        log.warning("Příjem %s – %s: %s", cislo, nazev, detail)
        with db.spojeni() as conn:
            p = pp.poptavka(conn, cislo)
            pp.udalost(conn, p["id"], KDO, "poznamka", f"{nazev} se nepodařil: {detail}")
        return None


def _vzdalenost(cislo):
    from . import mapy
    with db.spojeni() as conn:
        return mapy.doplnit(conn, KDO, pp.poptavka(conn, cislo))


def _prilohy_claude(cislo):
    """Claude rozebere PDF a obrázky z formuláře a doplní jen prázdné parametry (jako matice: AI až za formulářem)."""
    from . import ai
    from . import kalkulace as kk
    from . import prilohy
    from .ai_web import ZDROJ_PARAMETRU
    if not ai.zapnuto():
        return None
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        ids = [str(r["id"]) for r in prilohy.seznam(conn, p["id"]) if r["mime"] in prilohy.PRO_CLAUDE]
        soubory = [(n, m, o) for _, n, m, o in prilohy.pro_analyzu(conn, p["id"], ids)] if ids else []
        stavajici = kk.parametry(conn, p["id"])
    text_klienta = popis_klienta(p["popis"])
    if p["produkt"] not in produkty.DEFINICE or not soubory and len(text_klienta) < 15:
        return None
    if not soubory and not stav_poptavky(p["produkt"], {k: r["hodnota"] for k, r in stavajici.items()}, "", "")[1]:
        return None                               # bez příloh a nic nechybí → popis Claude číst nemusí
    v = ai.z_priloh(p, stavajici, soubory, jen_popis=not soubory)
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        stavajici = kk.parametry(conn, p["id"])
        nid = conn.execute("INSERT INTO ai_navrh (druh, poptavka_id, vstup, vysledek, autor, pouzito) "
                           "VALUES ('prilohy', %s, %s, %s, %s, now()) RETURNING id",
                           (p["id"], Jsonb({"soubory": [s[0] for s in soubory], "poznamka": "příjem z formuláře"}),
                            Jsonb(v), KDO)).fetchone()["id"]
        nove = [x for x in v.get("parametry") or [] if x["klic"] not in stavajici]
        if nove:
            kk.uloz_parametry(conn, KDO, p, {x["klic"]: x["hodnota"] for x in nove},
                              {x["klic"]: ZDROJ_PARAMETRU.get(x["zdroj"], "ai") for x in nove},
                              popis_zdroje="Claude z příloh formuláře" if soubory else "Claude z popisu formuláře",
                              jistota={x["klic"]: x["jistota"] for x in nove})
        rozpory = [x for x in v.get("parametry") or []
                   if x["klic"] in stavajici and x["hodnota"] != stavajici[x["klic"]]["hodnota"]]
        zdroj = f"přílohy z formuláře ({', '.join(s[0] for s in soubory)})" if soubory else "popis z formuláře"
        text = f"Claude – {zdroj}: {v.get('poznamka') or ''}"
        if v.get("chybi"):
            text += "\nChybí: " + "; ".join(v["chybi"])
        if rozpory:
            text += "\nRozpor s formulářem (ponechán formulář): " + "; ".join(
                f"{x['klic']} {stavajici[x['klic']]['hodnota']} × {x['hodnota']}" for x in rozpory)
        text += f"\nNávrh celý: /poptavky/{cislo}/ai/{nid}"
        pp.udalost(conn, p["id"], KDO, "poznamka", text)
    return {"doplneno": len(nove), "rozpory": len(rozpory), "zdroj": "přílohy" if soubory else "popis"}


AUTO_RADKY = ("Kontakt:", "Zná parametry:")


def popis_klienta(popis):
    """Text, který klient sám napsal (bez řádků, které k popisu přidává příjem)."""
    return "\n".join(r for r in (popis or "").splitlines() if not r.startswith(AUTO_RADKY)).strip()


def _kalkulace(cislo):
    from . import kalkulace as kk
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if p["produkt"] not in kk.ENGINY:
            return None
        k = kk.zaloz_verzi(conn, KDO, p, poznamka="automaticky z formuláře")
        return {"verze": k["verze"], "cena": float(k["cena"]), "kontrola": k["kontrola"] or ""}


def zpracuj(data, zaklad_url=""):
    """Celý příjem. Vrací údaje pro Make (oznámení Luďkovi, e-mail klientovi s návodem)."""
    cislo, nova = zaloz(data)
    o = Odpoved(data)
    produkt = o.produkt()
    vysledek = {"ok": True, "cislo": cislo, "nova": nova, "url": f"{zaklad_url.rstrip('/')}/poptavky/{cislo}"}
    if nova:
        vysledek["vzdalenost"] = _krok("Výpočet vzdálenosti", cislo, lambda: _vzdalenost(cislo))
        vysledek["claude"] = _krok("Rozbor příloh Claudem", cislo, lambda: _prilohy_claude(cislo))
        vysledek["kalkulace"] = _krok("Výpočet kalkulace", cislo, lambda: _kalkulace(cislo))
    hodnoty = parametry_z_odpovedi(o, produkt)
    zakaznik = nezajimavy = None
    try:                                    # parametry po doplnění Claudem (a technikem) – úplnost podle nich
        from . import kalkulace as kk
        with db.spojeni() as conn:
            p = pp.poptavka(conn, cislo)
            hodnoty.update({k: r["hodnota"] for k, r in kk.parametry(conn, p["id"]).items() if r["hodnota"]})
            zakaznik = conn.execute("SELECT nazev, ico FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
            nezajimavy = conn.execute("SELECT nezajimavy, nezajimavy_duvod FROM zakaznik WHERE id = %s",
                                      (p["zakaznik_id"],)).fetchone()
    except Exception as e:                  # noqa: BLE001 – úplnost se pak určí jen z formuláře
        log.warning("Příjem %s – parametry pro úplnost: %s", cislo, e)
    znalost, kontakt_zpusob = o.hodnota("Znáte technické parametry své poptávky?"), o.hodnota("Jak se máme spojit?")
    stav, chybi = stav_poptavky(produkt, hodnoty, znalost, kontakt_zpusob)
    text_produktu, nazev_pdf, seznam = EMAIL.get(produkt, (pp.PRODUKTY[produkt].lower(), pp.PRODUKTY[produkt], ""))
    jmeno = " ".join(x for x in (o.hodnota("Jméno"), o.hodnota("Příjmení")) if x)
    vysledek.update({
        "produkt": produkt, "produkt_nazev": nazev_pdf, "produkt_text": text_produktu, "stav": stav,
        "poslat_navod": nova and stav != "kompletni" and bool(EMAIL.get(produkt)),
        "chybi": ", ".join(chybi), "seznam_html": seznam, "email": o.hodnota("Email").lower(), "jmeno": jmeno,
        "kontakt_zpusob": "" if kontakt_zpusob == "-" else kontakt_zpusob,
        "kontakt_termin": termin_kontaktu(o),
        "kontakt_doba": o.hodnota("Preferovaná doba"), "popis": _popis(o),
        "zakaznik_aplikace": dict(zakaznik) if zakaznik else None,
    })
    ico = "".join(o.hodnota("IČO").split())
    vysledek["varovani"] = [x for x in (
        (vysledek.get("vzdalenost") or {}).get("varovani"),
        f"IČO {ico} z formuláře je neplatné – firma nebyla dohledána, ověřte zákazníka."
        if ico and not pp.ico_platne(ico.zfill(8)) else "",
        _nezajimavy(nezajimavy)) if x]
    vysledek["oznameni_predmet"], vysledek["oznameni_html"] = oznameni(vysledek, o, produkt)
    if nova:
        vysledek["ukol"] = _krok("Úkol pro řešitele poptávek", cislo, lambda: _ukol(cislo, vysledek))
    return vysledek


def _ukol(cislo, v):
    """Úkol jako dřív v Raynetu: řešitel poptávek (Petra) kontaktuje klienta / doplní údaje / domluví zaměření."""
    from . import aktivity, chat_z_webu
    co = {"kompletni": "zkontrolovat kalkulaci a ozvat se klientovi",
          "neuplna": "neúplná – zavolat klientovi a doplnit údaje",
          "zamereni": "klient chce zaměření – domluvit termín", "poradit": "klient potřebuje poradit – zavolat"}[v["stav"]]
    k = v.get("kalkulace") or {}
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        return aktivity.zaloz(conn, KDO, {
            "druh": "ukol", "nazev": f"Poptávka {cislo} – {pp.PRODUKTY[p['produkt']]} – {v['jmeno'] or v['email']}: {co}",
            "popis": f"<p>Poptávka z webového formuláře ({_e(v['stav'])}). "
                     + (f"Chybí: {_e(v['chybi'])}. " if v["chybi"] else "")
                     + (f"Kalkulace V{k['verze']}: {round(k['cena']):,} Kč bez DPH. ".replace(",", " ") if k.get("cena") else "")
                     + (f"Kontakt: {_e(', '.join(x for x in (v['kontakt_zpusob'], v['kontakt_termin'], v['kontakt_doba']) if x))}. "
                        if v["kontakt_zpusob"] or v["kontakt_termin"] else "")
                     + "".join(f"</p><p><b>POZOR:</b> {_e(x)}" for x in v.get("varovani") or [])
                     + f"</p><p>{_e(v['popis']).replace(chr(10), '<br>')}</p>",
            "zacatek": chat_z_webu.termin_zitra(), "resitel": chat_z_webu.resitel(conn),
            "priorita": "normalni" if v["stav"] == "kompletni" else "vysoka",
            "firma_id": p["zakaznik_id"], "poptavka_id": p["id"]})


def _e(t):
    import html
    return html.escape(str(t or ""))


def _pocet(n, jeden, dva, pet):
    return f"{n} {jeden if n == 1 else dva if 2 <= n <= 4 else pet}"


def _nezajimavy(zakaznik):
    """Upozornění, když poptávka přišla od klienta označeného jako nezajímavý (prohra)."""
    if not zakaznik or not zakaznik.get("nezajimavy"):
        return ""
    d = zakaznik["nezajimavy"]
    return (f"Klient je od {d.day}. {d.month}. {d.year} označený jako nezajímavý"
            + (f" ({zakaznik.get('nezajimavy_duvod')})" if zakaznik.get("nezajimavy_duvod") else "") + ".")


def oznameni(v, o, produkt):
    """E-mail Luďkovi o nové poptávce (posílá Make)."""
    from . import mapy
    from .formaty import cislo as fc
    k = v.get("kalkulace") or {}
    vz = v.get("vzdalenost") or {}
    stav = {"kompletni": "úplná", "neuplna": "neúplná – klientovi jde návod", "zamereni": "klient chce zaměření – "
            "klientovi jde návod", "poradit": "klient potřebuje poradit – klientovi jde návod"}[v["stav"]]
    predmet = (f"Nová poptávka {v['cislo']} – {pp.PRODUKTY[produkt]} – {v['jmeno'] or v['email']}"
               + (f" – {fc(round(k['cena']), 0)} Kč bez DPH" if k.get("cena") else ""))
    cervene = "<br><span style='color:#b42318'>{}</span>".format
    ico = "".join(o.hodnota("IČO").split())
    firma = ", ".join(x for x in (_e(o.hodnota("Název společnosti")), f"IČO {_e(ico)}" if ico else "",
                                  f"DIČ {_e(o.hodnota('DIČ'))}" if o.hodnota("DIČ") else "") if x)
    if ico and not pp.ico_platne(ico.zfill(8)):
        firma += cervene("IČO je neplatné (nesedí kontrolní číslice) – firma nebyla dohledána v ARES, ověřte.")
    za = v.get("zakaznik_aplikace")
    radky = [("Poptávka", f"<a href='{_e(v['url'])}'>{_e(v['cislo'])}</a> – {_e(pp.PRODUKTY[produkt])}"),
             ("Zákazník", f"{_e(v['jmeno'])}, {_e(v['email'])}, {_e(o.hodnota('Telefonní číslo'))}")]
    if firma:
        radky.append(("Firma", firma))
    if za:
        radky.append(("V aplikaci u", _e(za["nazev"]) + (f" (IČO {_e(za['ico'])})" if za.get("ico") else "")))
    radky += [
        ("Místo", _e(", ".join(x for x in (o.hodnota("Ulice a číslo popisné"), " ".join(
           x for x in (mapy.psc_text(o.hodnota("PSČ místa realizace")), o.hodnota("Město")) if x)) if x))),
        ("Úplnost", _e(stav) + (f" (chybí: {_e(v['chybi'])})" if v["chybi"] else "")),
        ("Kontakt", _e(", ".join(x for x in (v["kontakt_zpusob"], v["kontakt_termin"], v["kontakt_doba"]) if x))),
        ("Vzdálenost", (f"{fc(vz['km'], 1)} km z {_e(vz['provozovna'])}<br><span style='color:#555'>"
                        f"{_e(vz.get('adresa'))}</span>"
                        + (cervene(_e(vz["varovani"])) if vz.get("varovani") else "")) if vz else "nespočítána"),
        ("Kalkulace", (f"V{k['verze']}: {fc(round(k['cena']), 0)} Kč bez DPH"
                       + (f"<br><span style='color:#b42318'>Kontrola: {_e(k['kontrola'])}</span>"
                          if k.get("kontrola") else "")) if k else "nespočítána"),
        ("Claude", f"z {'příloh' if v['claude'].get('zdroj', 'přílohy') == 'přílohy' else 'popisu'} doplnil "
                   f"{_pocet(v['claude']['doplneno'], 'parametr', 'parametry', 'parametrů')}, "
                   f"rozporů {v['claude']['rozpory']}"
         if v.get("claude") else "–"),
        ("Popis", _e(v["popis"]).replace("\n", "<br>"))]
    html = ("<div style='font-family:Arial,sans-serif;font-size:14px'><p>Z webového formuláře přišla nová poptávka.</p>"
            "<table cellpadding='4' style='border-collapse:collapse'>"
            + "".join(f"<tr><td style='color:#555;vertical-align:top'>{a}</td><td>{b}</td></tr>" for a, b in radky)
            + f"</table><p><a href='{_e(v['url'])}'>Otevřít poptávku v aplikaci</a></p></div>")
    return predmet, html


def nacti_telo(telo):
    """Tělo požadavku: JSON odpovědi Tally (Make může poslat i jako text v poli „data“)."""
    try:
        data = json.loads(telo or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Tělo požadavku není JSON.")
    if isinstance(data.get("data"), str):
        try:
            data["data"] = json.loads(data["data"])
        except ValueError:
            raise HTTPException(status_code=400, detail="Pole data není JSON.")
    if not isinstance(data, dict) or not (data.get("data") or {}).get("fields") and not data.get("fields"):
        raise HTTPException(status_code=400, detail="Chybí pole formuláře (data.fields).")
    return data
