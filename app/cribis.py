"""CRIBIS Connected (CRIF) – lustrace firem webovou službou WS 2.1 (SOAP, https://ws.cribis.sk/v2.1/CribisSKWS.asmx).

Podle dokumentace „CribisCZSK WS2.1 UserManual_core“ (12/2026) a WSDL CribisSKWS21:
- každý dotaz nese <credentials> (UserName, Password) – v Secret Manageru wfk-cribis-uzivatel a wfk-cribis-heslo
  (proměnné CRIBIS_UZIVATEL, CRIBIS_HESLO); bez nich je napojení vypnuté a lustrace se zapisuje ručně,
- lustrace = CribisGetGlobalMicroReport (jednotná struktura CZ + SK): identifikace, Index CRIBIS (10stupňový),
  finanční situace, pravděpodobnost selhání, úvěrová kapacita a negativní informace (KeyResultsWarning),
- spojení a zbývající kredit = CribisGlobalValidateUser.
Odpověď má <Status><Code>: 101/102 OK, 103 bez dat, 201/202/203 oprávnění / přihlášení / kredit, 3xx chyba CRIF,
401 špatný vstup. Odpověď čteme volně (bez striktní validace – CRIF přidává prvky bez změny verze).
Každá lustrace stojí kredit podle smlouvy s CRIF – spouští se tlačítkem na kartě firmy, automaticky jen když je to
zapnuté v Pravidlech (kontrola firem CRIBIS) a jen u firem po termínu kontroly.
"""
import logging
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit

ADRESA = "https://ws.cribis.sk/v2.1/CribisSKWS.asmx"
NS = "https://ws.urplus.sk"
SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
TIMEOUT = 60
log = logging.getLogger(__name__)

STAVY = {101: "OK", 102: "OK – další data", 103: "Bez dat – subjekt nenalezen", 104: "Zpracovává se – zkuste znovu",
         201: "Uživatel CRIBIS nemá oprávnění k této službě", 202: "Špatné přihlašovací údaje CRIBIS",
         203: "Došel kredit CRIBIS", 301: "Časový limit u CRIBIS", 302: "Interní chyba CRIBIS",
         303: "Chyba zdroje dat u CRIBIS – zkuste znovu", 401: "Špatný vstup (IČO)"}
# Index CRIBIS 10 (číselník „codes“ ve WS2_1 functions): stupeň → (rating, popis, riziko na kartě firmy)
INDEX10 = {10: ("A1", "minimální riziko", "nizke"), 9: ("A2", "velmi nízké riziko", "nizke"),
           8: ("B1", "nízké riziko", "nizke"), 7: ("B2", "nižší riziko", "nizke"),
           6: ("C1", "mírné riziko", "stredni"), 5: ("C2", "mírně zvýšené riziko", "stredni"),
           4: ("C3", "zvýšené riziko", "stredni"), 3: ("D1", "vyšší riziko", "vysoke"),
           2: ("D2", "vysoké riziko", "vysoke"), 1: ("E", "velmi vysoké riziko", "vysoke"),
           0: ("–", "bez hodnocení (nedostatek informací, likvidace, zánik)", "")}
# Smlouva CRIBIS Individual (příloha 1, WS – API): typy volání Global Report a Diagram vazeb, roční limit 3 000
# unikátních IČ (opakovaný dotaz na stejné IČ v ročním období se nepočítá). Zkrácený (Micro) report smlouva
# nezahrnuje – vrací 203 „došel kredit“, proto se lustruje plným Global reportem.
METODY_LUSTRACE = ("CribisGetGlobalReport",)
NAZVY_METOD = {"CribisGetGlobalMicroReport": "zkrácený report", "CribisGetGlobalReport": "plný report",
               "CribisGetGlobalSimpleReport": "základní report (bez ratingu)"}
FINANCNI = {"1": "velmi stabilní", "2": "stabilní", "3": "průměrná", "4": "nejistá", "5": "nestabilní",
            "8": "nehodnoceno (bez finančních výkazů)"}
# Semafor CRIBIS (číselník „codes“): 1 zelený, 2 žlutý, 3 červený
SEMAFOR = {1: ("zelený", "ok"), 2: ("žlutý", "warn"), 3: ("červený", "bad")}
HLOUBKY_VAZEB = (1, 2, 3)


class ChybaCribis(Exception):
    """Chyba služby; .xml = surové odpovědi CRIF (k dohledání v Správa → CRIBIS)."""
    def __init__(self, zprava, xml=""):
        super().__init__(zprava)
        self.xml = xml or POSLEDNI_XML


def zapnuto():
    return bool(os.environ.get("CRIBIS_UZIVATEL") and os.environ.get("CRIBIS_HESLO"))


# --- SOAP -----------------------------------------------------------------------------------------------------------

def _obalka(zprava, parametry):
    """SOAP obálka: <zprava xmlns=urplus><credentials/><parametry…/></zprava>; None = xsi:nil (povinné nillable)."""
    ET.register_namespace("soap", SOAP)
    env = ET.Element(f"{{{SOAP}}}Envelope")
    body = ET.SubElement(env, f"{{{SOAP}}}Body")
    z = ET.SubElement(body, f"{{{NS}}}{zprava}")
    cred = ET.SubElement(z, f"{{{NS}}}credentials")
    ET.SubElement(cred, f"{{{NS}}}UserName").text = os.environ.get("CRIBIS_UZIVATEL", "")
    ET.SubElement(cred, f"{{{NS}}}Password").text = os.environ.get("CRIBIS_HESLO", "")
    for k, v in parametry:
        el = ET.SubElement(z, f"{{{NS}}}{k}")
        if v is None:
            el.set("{http://www.w3.org/2001/XMLSchema-instance}nil", "true")
        else:
            el.text = ("true" if v else "false") if isinstance(v, bool) else str(v)
    return b'<?xml version="1.0" encoding="utf-8"?>' + ET.tostring(env, encoding="utf-8")


def _post(zprava, telo):
    """HTTP POST na službu – samostatně, aby šel v testech nahradit."""
    req = urllib.request.Request(ADRESA, data=telo, method="POST", headers={
        "Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{NS}/{zprava}"'})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        obsah = e.read()
        if b"Envelope" in obsah:                          # SOAP Fault – vrátíme ke čtení
            return obsah
        raise ChybaCribis(f"CRIBIS odpověděl chybou HTTP {e.code}.")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ChybaCribis(f"CRIBIS není dostupný ({getattr(e, 'reason', e)}).")


def _bez_ns(el):
    for x in el.iter():
        if isinstance(x.tag, str) and "}" in x.tag:
            x.tag = x.tag.split("}", 1)[1]
    return el


def volej(zprava, parametry):
    """Zavolá metodu, vrátí (kód stavu, element <Data> bez jmenných prostorů, surové XML)."""
    if not zapnuto():
        raise ChybaCribis("Napojení na CRIBIS není nastavené (chybí přihlašovací údaje v Secret Manageru).")
    surove = _post(zprava, _obalka(zprava, parametry))
    global POSLEDNI_XML
    POSLEDNI_XML = surove.decode("utf-8", "replace")[:500_000]
    try:
        koren = _bez_ns(ET.fromstring(surove))
    except ET.ParseError:
        raise ChybaCribis("CRIBIS vrátil nečitelnou odpověď.")
    fault = koren.find(".//Fault")
    if fault is not None:
        raise ChybaCribis(f"CRIBIS: {(fault.findtext('faultstring') or 'chyba služby').strip()[:300]}")
    vysledek = koren.find(f".//{zprava}Result")
    if vysledek is None:
        vysledek = koren.find(".//Status/..")
    if vysledek is None:
        raise ChybaCribis("CRIBIS vrátil odpověď bez výsledku.")
    try:
        kod = int(vysledek.findtext("Status/Code") or 0)
    except ValueError:
        kod = 0
    global POSLEDNI_POPIS
    POSLEDNI_POPIS = (vysledek.findtext("Status/Description") or "").strip()[:300]
    return kod, vysledek.find("Data"), surove.decode("utf-8", "replace")


POSLEDNI_POPIS = ""                                         # Status/Description posledního volání (do hlášení)
POSLEDNI_XML = ""                                           # surová odpověď posledního volání (k chybě)


def _t(el, cesta):
    if el is None:
        return ""
    return (el.findtext(cesta) or "").strip()


def _hlaseni(kod, popis=None):
    popis = POSLEDNI_POPIS if popis is None else popis
    zaklad = STAVY.get(kod, f"CRIBIS vrátil stav {kod}")
    return zaklad + (f" (CRIF: {popis})" if popis and popis.upper() != "OK" and popis.lower() not in zaklad.lower()
                     else "")


# --- metody ---------------------------------------------------------------------------------------------------------

def over_uzivatele():
    """Spojení a kredit: {"ucty": [{typ, zbyva, cerpano, jednotka, platnost}], "metody": [...]}."""
    kod, data, _ = volej("CribisGlobalValidateUser", [])
    if kod not in (101, 102):
        raise ChybaCribis(_hlaseni(kod))
    ucty = []
    for a in (data.iter("Account") if data is not None else []):
        ucty.append({"typ": _t(a, "AccountType"), "zbyva": _pocet(_t(a, "Remaining")),
                     "cerpano": _pocet(_t(a, "Obtained")), "jednotka": {"PCS": "ks"}.get(_t(a, "Unit"), _t(a, "Unit")),
                     "platnost": _datum(_t(a, "Expiration")), "od": _datum(_t(a, "ValidFrom")),
                     "od_iso": _t(a, "ValidFrom")[:10]})
    metody = [m.text for m in data.iter("Method")] if data is not None else []
    return {"ucty": ucty, "metody": metody}


def _pocet(t):
    n = _cislo(t)
    if n is None:
        return t
    return f"{n:,.0f}".replace(",", " ") if n == int(n) else f"{n:,.2f}".replace(",", " ").replace(".", ",")


def _datum(t):
    import datetime as dt
    try:
        return dt.date.fromisoformat(t[:10]).strftime("%d. %m. %Y")
    except ValueError:
        return t


def _cislo(t):
    try:
        return float(str(t).replace(",", "."))
    except (TypeError, ValueError):
        return None


def lustrace(ico, zeme="CZ"):
    """CribisGetGlobalMicroReport podle IČO → čitelný výsledek (dict) a surové XML."""
    ico = "".join(c for c in (ico or "") if c.isdigit())
    if not 6 <= len(ico) <= 10:
        raise ChybaCribis("Firma nemá platné IČO – lustrace v CRIBIS hledá podle IČO.")
    # Metody podle smlouvy (METODY_LUSTRACE); při 201/203 zkusí další v pořadí. iTrade (platební morálka, zvlášť
    # placený zdroj) nežádáme.
    pokusy, odpovedi, data, surove, metoda = [], [], None, "", ""
    for metoda in METODY_LUSTRACE:
        par = [("language", "CZ"), ("country", zeme or "CZ"), ("ico", ico), ("entId", None), ("currency", "CZK"),
               ("pdf", False), ("geoLocation", False)]
        if metoda != "CribisGetGlobalSimpleReport":
            par.append(("iTradeConsent", False))
        kod, data, surove = volej(metoda, par)
        if kod == 103:
            return {"stav": "nenalezeno", "ico": ico, "hlaseni": _hlaseni(kod), "metoda": metoda}, surove
        if kod in (101, 102) and data is not None:
            break
        pokusy.append(f"{NAZVY_METOD[metoda]}: {_hlaseni(kod)}")
        odpovedi.append(f"<!-- {metoda} -->\n{surove}")
        if kod not in (201, 203):                           # jen při chybějícím kreditu / oprávnění zkusit další
            raise ChybaCribis(_hlaseni(kod), "\n".join(odpovedi))
    else:
        raise ChybaCribis("; ".join(pokusy), "\n".join(odpovedi))
    rep = None
    for jmeno in ("CompanyGlobalMicroReport", "CompanyGlobalReport", "CompanyGlobalSimpleReport"):
        rep = data.find(f".//{jmeno}")
        if rep is not None:
            break
    if rep is None:                                         # neznámý obal – čteme z celého <Data>
        rep = data
    rep = rep if rep is not None else data
    ident = rep.find("CompanyIdentification")
    rating = rep.find("CompanyRatingCalculationResponse")
    adresa = None if ident is None else ident.find("Address")
    try:
        index10 = int(_t(rating, "IndexCribis10Level")) if _t(rating, "IndexCribis10Level") else None
    except ValueError:
        index10 = None
    stupen = INDEX10.get(index10) if index10 is not None else None
    varovani = []
    for w in rep.iter("Warning"):
        varovani.append({"kod": _t(w, "Code"), "text": _t(w, "Text"), "datum": _t(w, "Date"),
                         "konec": _t(w, "EndDate"), "castka": _t(w, "Amount"), "mena": _t(w, "Currency"),
                         "historicke": _t(w, "Historical").lower() == "true", "zdroj": _t(w, "Source"),
                         "spis": _t(w, "FileNumber"), "poznamka": _t(w, "Note")})
    import datetime as _dt
    dnes = _dt.date.today().isoformat()
    for w in varovani:                                      # s datem konce v minulosti = ukončené, i bez příznaku
        if w["konec"] and w["konec"][:10] < dnes:
            w["historicke"] = True
    aktualni = [w for w in varovani if not w["historicke"]]
    pd = _cislo(_t(rating, "ProbabilityOfDefault"))
    vysledek = {
        "stav": "ok", "ico": ico, "zeme": zeme or "CZ",
        "nazev": _t(ident, "Name") or _t(rep, ".//Name"),
        "dic": _t(ident, "VATID") or _t(rep, ".//VATID"),
        "adresa": _t(adresa, "FullAddress") or ", ".join(x for x in (
            " ".join(y for y in (_t(adresa, "Street"), _t(adresa, "StreetNumber")) if y),
            " ".join(y for y in (_t(adresa, "Zip"), _t(adresa, "City")) if y)) if x),
        "pravni_forma": _t(ident, "LegalForm") or _t(rep, ".//LegalForm"),
        "vznik": _t(ident, "DateOfCreation") or _t(rep, ".//DateOfCreation"),
        "zanik": _t(ident, "DateOfDissolution") or _t(rep, ".//DateOfDissolution"),
        "semafor": _int(_t(ident, "Semafor")), "semafor_skupina": _int(_t(ident, "SemaforGroup")),
        "index10": index10, "rating": stupen[0] if stupen else "",
        "index_popis": stupen[1] if stupen else "", "riziko": stupen[2] if stupen else "",
        "index_hvezdy": _t(rating, "IndexCribisLevel"),
        "financni_situace": FINANCNI.get(_t(rating, "FinancialSituation"), _t(rating, "FinancialSituation")),
        "pd": pd, "pd_jednotka": _t(rating, "ProbabilityUnit"),
        "uverova_kapacita": _cislo(_t(rating, "CreditCapacity")), "kapacita_mena": _t(rating, "CreditCurrency"),
        "hodnoceno": _t(rating, "DateOfLastRequest"),
        "varovani": varovani, "aktualnich_varovani": len(aktualni),
        "metoda": metoda, "report": NAZVY_METOD[metoda],
        "bez_ratingu": metoda == "CribisGetGlobalSimpleReport",
    }
    if vysledek["zanik"] and vysledek["riziko"] != "vysoke":
        vysledek["riziko"] = "vysoke"                       # zaniklá firma = vysoké riziko
    if aktualni and vysledek["riziko"] in ("", "nizke"):
        vysledek["riziko"] = "stredni"                      # aktuální negativní informace = aspoň střední
    return vysledek, surove


# --- diagram vazeb (CribisGetRelationsReport, schéma GlobalRR2.0) ----------------------------------------------------

def _int(t):
    try:
        return int(float(t))
    except (TypeError, ValueError):
        return None


def vazby(ico, zeme="CZ", hloubka=2):
    """Diagram vazeb: subjekty (firmy, osoby, semafor, negativní informace) a vazby mezi nimi do hloubky 1–3.
    Bez historických vazeb, bez zástavních / insolvenčních věřitelů a veřejných zakázek (CRIF varuje, že nafukují
    report). Vrací (výsledek, surové XML)."""
    ico = "".join(c for c in (ico or "") if c.isdigit())
    if not 6 <= len(ico) <= 10:
        raise ChybaCribis("Firma nemá platné IČO – vazby v CRIBIS se hledají podle IČO.")
    hloubka = hloubka if hloubka in HLOUBKY_VAZEB else 2
    par = [("language", "CZ"), ("country", zeme or "CZ"), ("ico", ico), ("entId", None), ("level", hloubka),
           ("historical", False), ("historyFrom", None), ("lienCreditor", False), ("publicProcurements", False),
           ("insolvencyCreditor", False), ("currency", "CZK"), ("addressEntities", False), ("customRelations", False),
           ("noNegativeInfo", False)]
    kod, data, surove = volej("CribisGetRelationsReport", par)
    if kod == 103:
        return {"stav": "nenalezeno", "ico": ico, "hlaseni": _hlaseni(kod)}, surove
    if kod not in (101, 102) or data is None:
        raise ChybaCribis(f"diagram vazeb: {_hlaseni(kod)}", surove)
    out = data.find(".//GetGlobalRelationsOutput")
    out = data if out is None else out
    err = out.find("Error")
    if err is not None and err.get("C"):
        raise ChybaCribis(f"diagram vazeb: CRIBIS {err.get('C')} – {err.get('D') or ''}".strip(" –"), surove)
    subjekty = []
    for s in out.iter("Subject"):
        neg = [{"kod": _t(w, "Code"), "text": _t(w, "Text") or _t(w, "Code"),
                "historicke": _t(w, "Historical").lower() == "true", "od": _t(w, "StartDate")[:10]}
               for w in s.iter("Warning")]
        rok = _t(s, "DateOfBirth")[:4] or _t(s, "BirthYear")
        ico_s = _t(s, "Ico")
        subjekty.append({"id": _int(_t(s, "EntityId")), "typ": _t(s, "Type"), "nazev": _t(s, "Name"), "ico": ico_s,
                         "dic": _t(s, "TaxId"), "rok_narozeni": rok, "semafor": _int(_t(s, "Semafor")),
                         "adresa": _t(s, "Address"), "zeme": _t(s, "CountryCode"),
                         "osoba": not ico_s or _t(s, "Type").upper() in ("PP", "PPE", "FO", "FOP", "P"),
                         "negativni": neg, "aktualnich_negativnich": sum(1 for w in neg if not w["historicke"])})
    rel = []
    for r in out.iter("Relation"):
        rel.append({"id": _int(_t(r, "RelationId")), "typ": _t(r, "RelationType"),
                    "nazev": _t(r, "RelationName") or _t(r, "RelationType"),
                    "od": _datum(_t(r, "StartDate")) if _t(r, "StartDate") else "",
                    "do": _datum(_t(r, "EndDate")) if _t(r, "EndDate") else "",
                    "rodic": _int(_t(r, "ParentId")), "dite": _int(_t(r, "ChildId")), "smer": _t(r, "Direction"),
                    "podil": _cislo(_t(r, "PercentageOfShares")) if _t(r, "PercentageOfShares") else None,
                    "vklad": _cislo(_t(r, "Deposit")) if _t(r, "Deposit") else None, "mena": _t(r, "Currency"),
                    "historicke": _t(r, "Historic").lower() == "true"})
    koren = _int(_t(out, "RootSubject"))
    if koren is None:
        koren = next((s["id"] for s in subjekty if s["ico"] == ico), subjekty[0]["id"] if subjekty else None)
    info = out.find("Info")
    return {"stav": "ok", "ico": ico, "zeme": zeme or "CZ", "hloubka": hloubka, "koren": koren,
            "subjekty": subjekty, "vazby": rel,
            "zbyva_ico": _int(info.get("RemainingIcos")) if info is not None else None}, surove


def nacti_vazby(conn, kdo, firma_id, hloubka=2):
    """Načte diagram vazeb firmy z CRIBIS a uloží ho (tabulka cribis_vazby). Údaje firmy se nemění."""
    z = conn.execute("SELECT * FROM zakaznik WHERE id = %s AND smazano IS NULL", (firma_id,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Firma neexistuje.")
    zeme = "SK" if (z.get("dic") or "").upper().startswith("SK") else "CZ"
    v, surove = vazby(z["ico"], zeme, hloubka)
    conn.execute("INSERT INTO cribis_vazby (zakaznik_id, ico, kdo, hloubka, stav, vysledek, xml) "
                 "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                 (firma_id, v["ico"], kdo, v.get("hloubka", hloubka), v["stav"], Jsonb(v), surove[:2_000_000]))
    return v


def posledni_vazby(conn, firma_id):
    """Poslední úspěšný diagram vazeb a případný novější neúspěšný pokus."""
    ok = conn.execute("SELECT id, kdy, kdo, hloubka, vysledek FROM cribis_vazby WHERE zakaznik_id = %s "
                      "AND stav = 'ok' ORDER BY id DESC LIMIT 1", (firma_id,)).fetchone()
    pokus = conn.execute("SELECT id, kdy, kdo, stav, chyba FROM cribis_vazby WHERE zakaznik_id = %s AND stav <> 'ok' "
                         "AND id > %s ORDER BY id DESC LIMIT 1", (firma_id, ok["id"] if ok else 0)).fetchone()
    return ok, pokus


def _zkrat(t, n):
    t = t or ""
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def _popis_vazby(vs):
    casti = []
    for r in vs:
        x = r["nazev"] or r["typ"]
        if r.get("podil"):
            x += f" {r['podil']:g} %".replace(".", ",")
        if x not in casti:
            casti.append(x)
    return ", ".join(casti)


def rozvrh_vazeb(v, firmy_crm=None):
    """Rozvržení diagramu: sloupce podle vzdálenosti od lustrované firmy (vlevo), v každém sloupci subjekty pod sebou
    seřazené podle sousedů v předchozím sloupci. Vrací {"svg": markup, "radky": tabulka, "pocet": …}."""
    from html import escape
    firmy_crm = firmy_crm or {}
    subj = {s["id"]: s for s in v.get("subjekty", []) if s.get("id") is not None}
    koren = v.get("koren")
    if koren not in subj:
        return {"svg": "", "radky": [], "pocet": 0}
    sousede, hrany = {k: set() for k in subj}, {}
    for r in v.get("vazby", []):
        a, b = r.get("rodic"), r.get("dite")
        if a not in subj or b not in subj or a == b or r.get("historicke"):
            continue
        sousede[a].add(b)
        sousede[b].add(a)
        hrany.setdefault(frozenset((a, b)), []).append(r)
    uroven, fronta = {koren: 0}, [koren]
    while fronta:
        x = fronta.pop(0)
        for y in sorted(sousede[x]):
            if y not in uroven:
                uroven[y] = uroven[x] + 1
                fronta.append(y)
    sloupce = {}
    for k in subj:
        if k in uroven:
            sloupce.setdefault(uroven[k], []).append(k)
    poradi = {koren: 0}
    for u in sorted(sloupce):
        if u == 0:
            sloupce[0] = [koren]
            continue

        def klic(k, u=u):
            pred = [poradi[p] for p in sousede[k] if uroven.get(p) == u - 1 and p in poradi]
            return (min(pred) if pred else 0, subj[k]["osoba"], subj[k]["nazev"])
        sloupce[u].sort(key=klic)
        for i, k in enumerate(sloupce[u]):
            poradi[k] = i
    SIR, VYS, MEZ_X, MEZ_Y, OKRAJ = 250, 64, 90, 14, 16
    nejvic = max(len(c) for c in sloupce.values())
    vyska = OKRAJ * 2 + nejvic * VYS + (nejvic - 1) * MEZ_Y
    sirka = OKRAJ * 2 + len(sloupce) * SIR + (len(sloupce) - 1) * MEZ_X
    poz = {}
    for u, c in sloupce.items():
        h = len(c) * VYS + (len(c) - 1) * MEZ_Y
        y0 = (vyska - h) / 2
        for i, k in enumerate(c):
            poz[k] = (OKRAJ + u * (SIR + MEZ_X), y0 + i * (VYS + MEZ_Y))
    cary, boxy = [], []
    for par, vs in hrany.items():
        a, b = sorted(par, key=lambda k: (uroven[k], poradi[k]))
        (xa, ya), (xb, yb) = poz[a], poz[b]
        titulek = escape(f"{subj[a]['nazev']} – {subj[b]['nazev']}: {_popis_vazby(vs)}")
        if uroven[a] == uroven[b]:                         # stejný sloupec – oblouk vpravo
            x = xa + SIR
            d = f"M{x},{ya + VYS / 2} C{x + 45},{ya + VYS / 2} {x + 45},{yb + VYS / 2} {x},{yb + VYS / 2}"
        else:
            x1, y1, x2, y2 = xa + SIR, ya + VYS / 2, xb, yb + VYS / 2
            d = f"M{x1},{y1} C{x1 + MEZ_X / 2},{y1} {x2 - MEZ_X / 2},{y2} {x2},{y2}"
        cary.append(f'<path class="vz-cara" d="{d}"><title>{titulek}</title></path>')
    radky = []
    for u in sorted(sloupce):
        for k in sloupce[u]:
            s = subj[k]
            x, y = poz[k]
            pred = [p for p in sousede[k] if uroven.get(p) == u - 1]
            k_pred = [r for p in pred for r in hrany.get(frozenset((p, k)), [])]
            popis = _popis_vazby(k_pred) if len(pred) == 1 else (f"{len(pred)} vazby" if pred else "")
            sem = SEMAFOR.get(s.get("semafor"), ("", "nic"))
            druhy = f"IČO {s['ico']}" if s["ico"] else ("osoba" + (f" · nar. {s['rok_narozeni']}" if s["rok_narozeni"]
                                                                     else ""))
            fid = firmy_crm.get(s["ico"]) if s["ico"] else None
            neg = s.get("aktualnich_negativnich") or 0
            tit = escape("\n".join(filter(None, [s["nazev"], druhy, s.get("adresa"),
                                                 f"Semafor CRIBIS: {sem[0]}" if sem[0] else "",
                                                 "; ".join(w["text"] for w in s["negativni"] if not w["historicke"])])))
            g = (f'<g class="vz-uzel{" vz-koren" if k == koren else ""}{" vz-osoba" if s["osoba"] else ""}" '
                 f'transform="translate({x:.0f},{y:.0f})"><title>{tit}</title>'
                 f'<rect class="vz-box" width="{SIR}" height="{VYS}" rx="8"/>'
                 f'<rect class="vz-sem vz-{sem[1]}" width="6" height="{VYS}" rx="3"/>'
                 f'<text class="vz-nazev" x="16" y="21">{escape(_zkrat(s["nazev"], 31))}</text>'
                 f'<text class="vz-druh" x="16" y="38">{escape(druhy)}</text>'
                 f'<text class="vz-popis" x="16" y="54">{escape(_zkrat(popis, 38))}</text>'
                 + (f'<text class="vz-neg" x="{SIR - 10}" y="21" text-anchor="end">⚠ {neg}</text>' if neg else "")
                 + "</g>")
            boxy.append(f'<a href="/firmy/{fid}">{g}</a>' if fid else g)
            radky.append({"nazev": s["nazev"], "ico": s["ico"], "osoba": s["osoba"], "rok": s["rok_narozeni"],
                          "uroven": u, "vazba": _popis_vazby(k_pred) if u else "lustrovaná firma",
                          "od": ", ".join(sorted({r["od"] for r in k_pred if r.get("od")})),
                          "semafor": sem[0], "semafor_trida": sem[1], "negativni": [w["text"] for w in s["negativni"]
                                                                                     if not w["historicke"]],
                          "firma_id": fid, "koren": k == koren})
    svg = (f'<svg class="vazby-svg" xmlns="http://www.w3.org/2000/svg" width="{sirka}" height="{vyska:.0f}" '
           f'viewBox="0 0 {sirka} {vyska:.0f}" role="img" aria-label="Diagram vazeb">'
           + "".join(cary) + "".join(boxy) + "</svg>")
    return {"svg": svg, "radky": radky, "pocet": len(radky), "mimo": len(subj) - len(radky)}


# --- zápis do firmy -------------------------------------------------------------------------------------------------

def shrnuti(v):
    """Krátký text do „Výsledek / poznámka“ na kartě firmy."""
    if v.get("stav") == "nenalezeno":
        return f"CRIBIS: subjekt s IČO {v['ico']} nenalezen."
    if v.get("bez_ratingu"):
        casti = ["základní údaje bez ratingu (účet nemá kredit na report s Indexem CRIBIS)"]
    else:
        casti = [f"Index CRIBIS {v['rating']} ({v['index_popis']})" if v.get("rating") else "Index CRIBIS bez hodnocení"]
    if v.get("financni_situace"):
        casti.append(f"finanční situace {v['financni_situace']}")
    if v.get("pd") is not None:
        casti.append(f"pravděpodobnost selhání {v['pd']:g} {v.get('pd_jednotka') or '%'}".strip())
    if v.get("zanik"):
        casti.append(f"ZANIKLÁ ({v['zanik']})")
    casti.append(f"negativní informace: {v['aktualnich_varovani']}" if v.get("aktualnich_varovani")
                 else "bez aktuálních negativních informací")
    return "CRIBIS: " + "; ".join(casti) + "."


def lustruj_firmu(conn, kdo, firma_id, automaticky=False):
    """Lustrace firmy: zavolá CRIBIS, uloží výsledek do historie a do polí firmy (index, rating, riziko, ověřeno)."""
    z = conn.execute("SELECT * FROM zakaznik WHERE id = %s AND smazano IS NULL", (firma_id,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Firma neexistuje.")
    zeme = "SK" if (z.get("dic") or "").upper().startswith("SK") else "CZ"
    v, surove = lustrace(z["ico"], zeme)
    conn.execute("INSERT INTO cribis_lustrace (zakaznik_id, ico, kdo, automaticky, stav, index10, rating, riziko, "
                 "vysledek, xml) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                 (firma_id, v["ico"], kdo, automaticky, v["stav"], v.get("index10"), v.get("rating") or "",
                  v.get("riziko") or "", Jsonb(v), surove[:2_000_000]))
    if v.get("bez_ratingu"):                                # bez Indexu CRIBIS firmu nepovažujeme za prověřenou
        conn.execute("UPDATE zakaznik SET cribis_poznamka = %s WHERE id = %s", (shrnuti(v), firma_id))
        return v
    stare = {k: z[k] for k in ("cribis_index", "cribis_rating", "cribis_riziko", "cribis_poznamka")}
    nove = {"cribis_index": str(v["index10"]) if v.get("index10") is not None else "",
            "cribis_rating": v.get("rating") or "", "cribis_riziko": v.get("riziko") or "",
            "cribis_poznamka": shrnuti(v)}
    conn.execute("UPDATE zakaznik SET cribis_index = %s, cribis_rating = %s, cribis_riziko = %s, cribis_poznamka = %s, "
                 "cribis_overeno = now() WHERE id = %s",
                 (nove["cribis_index"], nove["cribis_rating"], nove["cribis_riziko"], nove["cribis_poznamka"], firma_id))
    audit.zapis(conn, kdo, "zakaznik", firma_id, "zmena", stare, {**nove, "cribis": "automatická lustrace"
                                                                   if automaticky else "lustrace"})
    return v


def historie(conn, firma_id, limit=10):
    # semafor_xml: lustrace z doby před čtením semaforu (1.17.2) – semafor z uložené odpovědi CRIF
    return conn.execute("SELECT id, kdy, kdo, automaticky, stav, index10, rating, riziko, chyba, vysledek, "
                        "substring(xml from '<(?:[A-Za-z0-9]+:)?Semafor>([0-9])<') AS semafor_xml, "
                        "substring(xml from '<(?:[A-Za-z0-9]+:)?SemaforGroup>([0-9])<') AS semafor_skupina_xml "
                        "FROM cribis_lustrace WHERE zakaznik_id = %s ORDER BY id DESC LIMIT %s",
                        (firma_id, limit)).fetchall()


def automaticka_kontrola(conn, limit=3):
    """Z fronty: firmy se zaškrtnutou Lustrací (karta firmy → Kredit a platby), s IČO a po termínu kontroly
    (Pravidla → kontrola firem CRIBIS, volba automaticky).
    Nanejvýš `limit` za běh a `max_denne` za den; firmu s chybou zkusí znovu nejdřív za den."""
    from . import pravidla
    if not zapnuto() or not pravidla.plati("cribis_kontrola") or not pravidla.hodnota("cribis_kontrola", "automaticky"):
        return 0
    denne = int(pravidla.hodnota("cribis_kontrola", "max_denne") or 0)
    dnes = conn.execute("SELECT count(*) AS n FROM cribis_lustrace WHERE automaticky AND kdy > now() - interval '1 day'"
                        ).fetchone()["n"]
    zbyva = min(limit, max(0, denne - dnes))
    if not zbyva:
        return 0
    interval = int(pravidla.hodnota("cribis_kontrola", "interval_dni") or 90)
    firmy = conn.execute(
        "SELECT z.id FROM zakaznik z WHERE z.smazano IS NULL AND z.aktivni AND z.anonymizovano IS NULL "
        "AND coalesce(z.ico, '') ~ '^[0-9]{6,10}$' "
        "AND (z.cribis_overeno IS NULL OR z.cribis_overeno < now() - make_interval(days => %s)) "
        "AND z.cribis_lustrovat "
        "AND NOT EXISTS (SELECT 1 FROM cribis_lustrace l WHERE l.zakaznik_id = z.id AND l.kdy > now() - interval '1 day') "
        "ORDER BY z.cribis_overeno NULLS FIRST, z.id LIMIT %s", (interval, zbyva)).fetchall()
    n = 0
    for f in firmy:
        try:
            with conn.transaction():
                lustruj_firmu(conn, "system", f["id"], automaticky=True)
            n += 1
        except ChybaCribis as e:
            with conn.transaction():
                conn.execute("INSERT INTO cribis_lustrace (zakaznik_id, ico, kdo, automaticky, stav, chyba) "
                             "SELECT id, coalesce(ico, ''), 'system', true, 'chyba', %s FROM zakaznik WHERE id = %s",
                             (str(e), f["id"]))
            if "kredit" in str(e).lower() or "přihlašovací" in str(e).lower():
                break                                       # došel kredit / špatné heslo – nezkoušet další
    return n
