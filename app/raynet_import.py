"""Jednorázový převod dat z Raynetu do aplikace (Luděk 11. 12. 2026) – Raynet se ruší.

1. Firmy mimo kategorii „Klient“ (architekti, interiéroví designéři, stavební firmy; bez RAYNET s.r.o. a vlastní
   firmy): údaje, sídlo, kontakty, poznámka, splatnost a prověrka B2B; kategorie → vztah firmy, štítky → skupiny.
2. Vybrané obchodní případy klientů (Michal Holubec OWF-26-0059, Vojtěch Raven OWF-26-0061) → poptávky
   s parametry z vlastních polí OP, kódem OP a kalkulací V1; úkol Petře Čejkové dovolat klienta po Novém roce.
Opakované spuštění nic nezdvojí (firma podle Raynet ID / IČO / názvu, poptávka podle kódu OP).
"""
import datetime as dt
import html
import re
from zoneinfo import ZoneInfo

import os

import requests

from . import audit, firmy
from . import poptavky as pp
from .pole_vyrobku import POLE, SPOLECNE

KDO = "raynet-import"
API = "https://app.raynet.cz/api/v2/"
TYP_OP = {"pergola": 58, "carport": 138, "krov": 139, "schodiste": 140, "stoly": 141, "postele": 142, "dvere": 143,
          "akustika": 147}


class Chyba(Exception):
    pass


def zapnuto():
    return bool(os.environ.get("RAYNET_KLIC") and os.environ.get("RAYNET_UZIVATEL"))


def _volej(metoda, cesta, params=None):
    r = requests.request(metoda, API + cesta, params=params, timeout=60,
                         auth=(os.environ["RAYNET_UZIVATEL"], os.environ["RAYNET_KLIC"]),
                         headers={"X-Instance-Name": os.environ.get("RAYNET_INSTANCE") or "cgwf"})
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or data.get("success") in (False, "false"):
        raise Chyba(f"Raynet {cesta}: {r.status_code} {data.get('translatedMessage') or data.get('message') or r.text[:200]}")
    return data
PRAHA = ZoneInfo("Europe/Prague")
KATEGORIE = {104: "projektant", 105: "interierovy_designer", 106: "stavebni_firma", 175: "zakaznik"}
VYNECHAT = {1, 2}                                    # RAYNET s.r.o., Comfort group (vlastní firma)
OP_KLIENTU = (62, 64)                                # OWF-26-0059 Holubec (krov), OWF-26-0061 Raven (carport)
TYP_NA_PRODUKT = {v: k for k, v in TYP_OP.items()}
FAZE_NA_STAV = {"Odeslaná nabídka": "nabidka", "Poptávka": "v_reseni"}
TERMIN_UKOLU = dt.datetime(2027, 1, 11, 9, 0, tzinfo=PRAHA)   # 10. 1. 2027 je neděle → pondělí 11. 1.


def _text(v, n=500):
    return (str(v).strip() if v is not None else "")[:n]


def _html_na_text(v):
    v = re.sub(r"(?i)<br\s*/?>", "\n", v or "")
    return html.unescape(re.sub(r"<[^>]+>", "", v)).strip()


def _email(v):
    v = _text(v, 200).lower()
    return v if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v) else None


def _seznam(cesta, params=None):
    vse, offset = [], 0
    while True:
        d = _volej("GET", cesta, params={**(params or {}), "offset": offset, "limit": 1000})
        data = d.get("data") or []
        vse += data
        offset += len(data)
        if not data or offset >= int(d.get("totalCount") or 0):
            return vse


def _adresa(c):
    pa = c.get("primaryAddress") or {}
    a, k = pa.get("address") or {}, pa.get("contactInfo") or {}
    return a, k


def _vztah(conn, kod, nazev, poradi):
    conn.execute("INSERT INTO ciselnik_hodnota (ciselnik, kod, nazev, poradi) SELECT 'vztah_firmy', %s, %s, %s "
                 "WHERE NOT EXISTS (SELECT 1 FROM ciselnik_hodnota WHERE ciselnik = 'vztah_firmy' AND kod = %s)",
                 (kod, nazev, poradi, kod))


def _skupina(conn, nazev):
    r = conn.execute("INSERT INTO marketing_skupina (nazev, popis) VALUES (%s, 'štítek z Raynetu') ON CONFLICT (nazev) "
                     "DO UPDATE SET nazev = EXCLUDED.nazev RETURNING id", (nazev[:200],)).fetchone()
    return r["id"]


def firma(conn, c, vztah_kod=None):
    """Raynet firma → id firmy v aplikaci (založí, nebo doplní prázdné údaje stávající). Vrací (id, nová?)."""
    a, k = _adresa(c)
    ico = re.sub(r"\D", "", c.get("regNumber") or "")
    ico = ico if len(ico) == 8 else None
    nazev = _text(c.get("name"), 300)
    if c.get("person") and (c.get("lastName") or c.get("firstName")):
        nazev = " ".join(x for x in (c.get("lastName"), c.get("firstName")) if x)
    stara = conn.execute("SELECT * FROM zakaznik WHERE raynet_id = %s", (c["id"],)).fetchone()
    if stara is None and ico:
        stara = conn.execute("SELECT * FROM zakaznik WHERE ico = %s AND smazano IS NULL ORDER BY id LIMIT 1",
                             (ico,)).fetchone()
    if stara is None:
        stara = conn.execute("SELECT * FROM zakaznik WHERE lower(nazev) = lower(%s) AND smazano IS NULL "
                             "ORDER BY id LIMIT 1", (nazev,)).fetchone()
    cf = c.get("customFields") or {}
    b2b = [f"{n}: {cf[kl]}" for n, kl in (("Bonita", "B2B_BONITA_8b470"), ("Stav subjektu", "B2B_STAV_S_3050c"),
                                          ("Insolvence", "B2B_INSOLV_cb424"), ("Nespolehlivý plátce", "B2B_NESPOL_95794"),
                                          ("Prověřeno", "B2B_PROVER_41f08"), ("Statutáři", "B2B_STATUT_adc12"),
                                          ("Platební podmínky", "B2B_PLATEB_f882d")) if cf.get(kl) not in (None, "")]
    ulice = _text(a.get("street"), 200)
    psc = re.sub(r"\D", "", a.get("zipCode") or "")
    psc = f"{psc[:3]} {psc[3:]}" if len(psc) == 5 else _text(a.get("zipCode"), 20)
    mesto = _text(a.get("city"), 200)
    adresa = ", ".join(x for x in (ulice, " ".join(x for x in (psc, mesto) if x)) if x)
    udaje = {"nazev": nazev, "ico": ico, "dic": _text(c.get("taxNumber"), 20) or None, "adresa": adresa,
             "email": _email(k.get("email")), "telefon": _text(k.get("tel1"), 50), "web": _text(k.get("www"), 300),
             "poznamka": _html_na_text(c.get("notice"))[:4000],
             "splatnost_dni": int(cf["B2B_SPLATN_7156e"]) if str(cf.get("B2B_SPLATN_7156e") or "").isdigit()
             and 0 <= int(cf["B2B_SPLATN_7156e"]) <= 365 else None,
             "kredit_poznamka": ("Prověrka z Raynetu: " + "; ".join(b2b))[:2000] if b2b else ""}
    nova = stara is None
    if nova:
        fid = conn.execute(
            "INSERT INTO zakaznik (typ, nazev, ico, dic, adresa, email, telefon, web, poznamka, splatnost_dni, "
            "kredit_poznamka, raynet_id, vytvoril) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "RETURNING id", ("osoba" if c.get("person") else "firma", udaje["nazev"], udaje["ico"], udaje["dic"],
                             udaje["adresa"], udaje["email"], udaje["telefon"], udaje["web"], udaje["poznamka"],
                             udaje["splatnost_dni"], udaje["kredit_poznamka"], c["id"], KDO)).fetchone()["id"]
        if ulice or mesto:
            conn.execute("INSERT INTO firma_adresa (firma_id, druh_id, ulice, mesto, psc, zeme) VALUES (%s, %s, %s, %s, "
                         "%s, %s)", (fid, firmy.kod_hodnoty(conn, "druh_adresy", "sidlo"), ulice, mesto, psc,
                                     (a.get("countryCode") or "CZ")[:2]))
        audit.zapis(conn, KDO, "zakaznik", fid, "zalozeni", None, {"raynet_id": c["id"], "nazev": udaje["nazev"]})
    else:
        fid = stara["id"]
        doplnit = {kl: v for kl, v in udaje.items() if v and not stara.get(kl)}
        if not stara.get("raynet_id") and not conn.execute("SELECT 1 FROM zakaznik WHERE raynet_id = %s",
                                                            (c["id"],)).fetchone():
            doplnit["raynet_id"] = c["id"]
        if doplnit:
            conn.execute("UPDATE zakaznik SET " + ", ".join(f"{kl} = %s" for kl in doplnit) + ", zmeneno = now() "
                         "WHERE id = %s", (*doplnit.values(), fid))
            audit.zapis(conn, KDO, "zakaznik", fid, "zmena", None, {"doplneno_z_raynetu": list(doplnit)})
    kod = vztah_kod or KATEGORIE.get((c.get("category") or {}).get("id"))
    if kod:
        firmy.pridej_vztah(conn, fid, kod)
    if c.get("role") == "C_SUPPLIER":
        firmy.pridej_vztah(conn, fid, "dodavatel")
    for stitek in c.get("tags") or []:
        conn.execute("INSERT INTO marketing_skupina_clen (skupina_id, firma_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                     (_skupina(conn, stitek), fid))
    return fid, nova


def importuj_firmy(conn):
    _vztah(conn, "interierovy_designer", "Interiérový designer", 8)
    _vztah(conn, "stavebni_firma", "Stavební firma", 9)
    vysledek = {"nacteno": 0, "nove": 0, "doplnene": 0, "vynechano": 0, "chyby": []}
    for c in _seznam("company/"):
        vysledek["nacteno"] += 1
        if c["id"] in VYNECHAT or (c.get("category") or {}).get("id") == 175:
            vysledek["vynechano"] += 1
            continue
        try:
            with conn.transaction():
                _, nova = firma(conn, c)
            vysledek["nove" if nova else "doplnene"] += 1
        except Exception as e:                           # noqa: BLE001 – jedna vadná firma nezastaví převod
            vysledek["chyby"].append(f"{c.get('name')}: {str(e)[:200]}")
    return vysledek


def _parametry(produkt, cf):
    hodnoty = {}
    for klic, (nazev, typ, _) in POLE.get(produkt, {}).items():
        v = cf.get(nazev)
        if v is None or v == "":
            continue
        if typ == "BOOLEAN":
            hodnoty[klic] = "1" if v is True or str(v).lower() in ("true", "ano", "1") else "0"
        elif isinstance(v, float) and v.is_integer():
            hodnoty[klic] = str(int(v))
        else:
            hodnoty[klic] = str(v)
    return hodnoty


def resitel_petra(conn):
    r = conn.execute("SELECT email FROM uzivatel WHERE jmeno ILIKE '%%čejkov%%' OR email ILIKE 'petra.cejkova%%' "
                     "ORDER BY aktivni DESC LIMIT 1").fetchone()
    return (r["email"] if r else "petra.cejkova@wood-forte.eu"), bool(r)


def importuj_op(conn, op_id):
    """Obchodní případ klienta → poptávka (+ kalkulace V1, úkol Petře). Vrací text výsledku."""
    from . import aktivity, kalkulace as kk
    op = _volej("GET", f"businessCase/{op_id}/").get("data") or {}
    kod = op.get("code")
    hotova = conn.execute("SELECT cislo FROM poptavka WHERE kod_op = %s", (kod,)).fetchone()
    if hotova:
        return f"{kod}: už je v aplikaci jako {hotova['cislo']}"
    produkt = TYP_NA_PRODUKT.get((op.get("businessCaseType") or {}).get("id"))
    if not produkt:
        return f"{kod}: neznámý typ obchodního případu"
    c = _volej("GET", f"company/{op['company']['id']}/").get("data") or {}
    fid, _ = firma(conn, c, "zakaznik")
    cf = op.get("customFields") or {}
    def pole(vyznam):
        definice = SPOLECNE.get(produkt, {}).get(vyznam)
        v = cf.get(definice[0]) if definice else None
        return None if v in (None, "") else v
    psc = str(pole("PSC_REALIZACE") or "")
    a, _ = _adresa(c)
    misto = _text(pole("POPIS_KLIENTA"), 300) if produkt == "krov" and pole("POPIS_KLIENTA") else \
        " ".join(x for x in (psc, a.get("city") or "") if x)
    polozky = op.get("items") or []
    souhrn = "\n".join(f"- {x.get('name')}: {x.get('totalPrice') or x.get('price')} Kč bez DPH" for x in polozky)
    nabidky = ", ".join(f"{o.get('code')} ({o.get('totalAmount')} Kč)" for o in op.get("offers") or [])
    popis = (f"Převzato z Raynetu {dt.date.today():%d. %m. %Y}: obchodní případ {kod} „{op.get('name')}“, "
             f"fáze {((op.get('businessCasePhase') or {}).get('value'))}, cena {op.get('totalAmount')} Kč bez DPH"
             + (f", nabídka {nabidky}" if nabidky else "") + ".\n\nPoložky nabídky z Raynetu:\n" + souhrn
             + "\n\n" + _html_na_text(op.get("description")))[:8000]
    termin = pole("TERMIN_DODANI")
    p = pp.poptavka_zaloz(conn, KDO, fid, {
        "produkt": produkt, "zdroj": "raynet", "kontakt_id": None, "misto": misto,
        "termin": str(termin)[:10] if termin else "", "popis": popis, "kod_op": kod, "slozka_url": None,
        "obchodnik": None, "technik": None})
    conn.execute("UPDATE poptavka SET raynet_op_id = %s, stav = %s, vytvoreno = %s WHERE id = %s",
                 (op_id, FAZE_NA_STAV.get((op.get("businessCasePhase") or {}).get("value"), "v_reseni"),
                  (op.get("validFrom") or dt.date.today().isoformat()), p["id"]))
    hodnoty = _parametry(produkt, cf)
    if hodnoty:
        kk.uloz_parametry(conn, KDO, p, hodnoty, "matice", popis_zdroje="obchodní případ z Raynetu")
    vysledek = f"{kod} → poptávka {p['cislo']} ({len(hodnoty)} parametrů)"
    try:
        with conn.transaction():
            k = kk.zaloz_verzi(conn, KDO, pp.poptavka(conn, p["cislo"]), poznamka="převzato z Raynetu")
            vysledek += f", kalkulace V{k['verze']} {round(float(k['cena'])):,} Kč".replace(",", " ")
    except Exception as e:                               # noqa: BLE001
        vysledek += f", kalkulace se nespočítala ({str(e)[:120]})"
    resitel, je_uzivatel = resitel_petra(conn)
    aktivity.zaloz(conn, KDO, {
        "druh": "ukol", "nazev": f"Dovolat klienta {c.get('name')} – nabídka {kod}",
        "popis": f"<p>Klient dostal v prosinci nabídku ({nabidky or kod}). Zavolat, zda má zájem, případně domluvit "
                 f"zaměření nebo úpravu nabídky.</p>",
        "zacatek": TERMIN_UKOLU, "resitel": resitel, "priorita": "normalni", "firma_id": fid, "poptavka_id": p["id"]})
    vysledek += f", úkol {resitel} na 11. 1. 2027" + ("" if je_uzivatel else " (Petra zatím není uživatel aplikace!)")
    pp.udalost(conn, p["id"], KDO, "poznamka", vysledek)
    return vysledek


def proved(conn):
    v = importuj_firmy(conn)
    v["op"] = []
    for op_id in OP_KLIENTU:
        try:
            with conn.transaction():
                v["op"].append(importuj_op(conn, op_id))
        except Exception as e:                           # noqa: BLE001
            v["op"].append(f"OP {op_id}: chyba {str(e)[:300]}")
    audit.zapis(conn, KDO, "import", "raynet", "import", None,
                {k: (val if k != "chyby" else val[:20]) for k, val in v.items()})
    return v
