"""Logistika (Luděk 11. 12. 2026): přepravy pro zakázky (expedice na stavbu), pro objednávky materiálu na sklady,
přesuny mezi sklady a jiné. Přeprava se poptá u více dopravců najednou (e-mail přes Microsoft 365, jinak odkazy
mailto), nabídky se zapíší a porovnají, vybraný dopravce dostane objednávku přepravy (PDF sestava
„Objednávka přepravy“). Stavy: koncept → poptáno → nabídky → objednáno → naloženo → doručeno (nebo zrušeno);
sjednaná a skutečná cena dopravy se sčítá u zakázky a objednávky.

Dopravce = firma v CRM se vztahem „Dopravce“ (číselník vztah_firmy, migrace 030).
"""
import datetime as dt
from decimal import Decimal, InvalidOperation
from html import escape
from urllib.parse import quote

from fastapi import HTTPException

from . import audit

TYPY = {"expedice": "Expedice zakázky", "material": "Dovoz materiálu", "presun": "Přesun mezi sklady", "jine": "Jiná"}
STAVY = {"koncept": "Koncept", "poptano": "Poptáno", "nabidky": "Nabídky", "objednano": "Objednáno",
         "nalozeno": "Naloženo", "doruceno": "Doručeno", "zruseno": "Zrušeno"}
PORADI = list(STAVY)
OTEVRENE = ("koncept", "poptano", "nabidky", "objednano", "nalozeno")
K_RESENI = ("koncept", "poptano", "nabidky")
STAVY_NABIDKY = {"poslano": "Poptáno", "nabidka": "Nabídka", "odmitnuto": "Odmítl", "vybrano": "Vybrán",
                 "nevybrano": "Nevybrán"}
POZADAVKY = {"hydraulicka_ruka": "Hydraulická ruka", "plachta": "Plachta / krytý", "navesu": "Návěs 13,6 m",
             "nadrozmer": "Nadrozměr", "vykladka_rucni": "Ruční vykládka", "avizo": "Avizovat příjezd",
             "adr_ne": "Bez ADR", "celni": "Celní / mezinárodní"}
MENY = ("CZK", "EUR")


# --- pomocné ----------------------------------------------------------------------------------------------------

def _dec(v):
    s = str(v or "").replace(" ", "").replace(" ", "").replace(",", ".").strip()
    if not s:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise HTTPException(status_code=400, detail=f"Neplatné číslo: {v}")
    if d < 0:
        raise HTTPException(status_code=400, detail="Číslo nesmí být záporné.")
    return d


def _int(v):
    d = _dec(v)
    return int(d) if d is not None else None


def _datum(v):
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Neplatné datum: {s}")


def _d(v):
    return v.strftime("%-d. %-m. %Y") if v else ""


def _cislo(conn):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO preprava_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = preprava_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"PR-{rok % 100:02d}-{n['posledni']:04d}"


def udalost(conn, kdo, pid, text):
    conn.execute("INSERT INTO preprava_udalost (preprava_id, kdo, text) VALUES (%s, %s, %s)", (pid, kdo, text[:500]))


# --- čtení ------------------------------------------------------------------------------------------------------

_SELECT = ("SELECT p.*, z.cislo AS zakazka_cislo, zk.nazev AS zakaznik, o.cislo AS objednavka_cislo, "
           "d.nazev AS dopravce_nazev, d.email AS dopravce_email, d.telefon AS dopravce_telefon, "
           "st.nazev AS stredisko_nazev, "
           "(SELECT count(*) FROM preprava_nabidka n WHERE n.preprava_id = p.id) AS poptano_u, "
           "(SELECT count(*) FROM preprava_nabidka n WHERE n.preprava_id = p.id AND n.cena IS NOT NULL) AS nabidek, "
           "(SELECT min(n.cena) FROM preprava_nabidka n WHERE n.preprava_id = p.id AND n.stav IN ('nabidka', 'vybrano')) "
           "AS nejlevnejsi, coalesce(p.cena_skutecna, p.cena_sjednana) AS naklad_kc "
           "FROM preprava p LEFT JOIN zakazka z ON z.id = p.zakazka_id "
           "LEFT JOIN poptavka pp ON pp.id = z.poptavka_id LEFT JOIN zakaznik zk ON zk.id = pp.zakaznik_id "
           "LEFT JOIN objednavka o ON o.id = p.objednavka_id LEFT JOIN zakaznik d ON d.id = p.dopravce_id "
           "LEFT JOIN stredisko st ON st.id = p.stredisko_id ")


def seznam(conn, stav="", typ="", q="", zakazka_id=None, objednavka_id=None, dopravce_id=None):
    podminky, arg = [], []
    if stav == "k_reseni":
        podminky.append("p.stav = ANY(%s)")
        arg.append(list(K_RESENI))
    elif stav == "plan":
        podminky.append("p.stav IN ('objednano', 'nalozeno')")
    elif stav in STAVY:
        podminky.append("p.stav = %s")
        arg.append(stav)
    elif stav != "vse" and zakazka_id is None and objednavka_id is None and dopravce_id is None:
        podminky.append("p.stav = ANY(%s)")
        arg.append(list(OTEVRENE))
    if typ in TYPY:
        podminky.append("p.typ = %s")
        arg.append(typ)
    if zakazka_id is not None:
        podminky.append("p.zakazka_id = %s")
        arg.append(zakazka_id)
    if objednavka_id is not None:
        podminky.append("p.objednavka_id = %s")
        arg.append(objednavka_id)
    if dopravce_id is not None:
        podminky.append("(p.dopravce_id = %s OR EXISTS (SELECT 1 FROM preprava_nabidka n WHERE n.preprava_id = p.id "
                        "AND n.dopravce_id = %s))")
        arg += [dopravce_id, dopravce_id]
    if q:
        podminky.append("(p.cislo ILIKE %s OR p.odkud ILIKE %s OR p.kam ILIKE %s OR p.naklad ILIKE %s "
                        "OR z.cislo ILIKE %s OR zk.nazev ILIKE %s OR o.cislo ILIKE %s OR d.nazev ILIKE %s)")
        arg += [f"%{q}%"] * 8
    where = (" WHERE " + " AND ".join(podminky)) if podminky else ""
    poradi = (" ORDER BY p.nakladka_od NULLS LAST, p.id" if stav in ("plan", "k_reseni")
              else " ORDER BY (p.stav IN ('doruceno', 'zruseno')), p.nakladka_od NULLS LAST, p.id DESC")
    return conn.execute(_SELECT + where + poradi + " LIMIT 1000", arg).fetchall()


def preprava(conn, pid, zamknout=False):
    p = conn.execute(_SELECT + "WHERE p.id = %s", (pid,)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Přeprava nenalezena.")
    if zamknout:
        conn.execute("SELECT id FROM preprava WHERE id = %s FOR UPDATE", (pid,))
    return p


def podle_cisla(conn, cislo):
    r = conn.execute("SELECT id FROM preprava WHERE cislo = %s", (cislo,)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Přeprava nenalezena.")
    return preprava(conn, r["id"])


def nabidky(conn, pid):
    return conn.execute(
        "SELECT n.*, d.nazev AS dopravce_nazev, d.telefon AS dopravce_telefon FROM preprava_nabidka n "
        "JOIN zakaznik d ON d.id = n.dopravce_id WHERE n.preprava_id = %s "
        "ORDER BY (n.cena IS NULL), n.cena, d.nazev", (pid,)).fetchall()


def udalosti(conn, pid):
    return conn.execute("SELECT * FROM preprava_udalost WHERE preprava_id = %s ORDER BY kdy DESC, id DESC",
                        (pid,)).fetchall()


def dopravci(conn):
    """Firmy se vztahem Dopravce (aktivní, ne v koši) – e-mail firmy, jinak první kontaktní osoby s e-mailem."""
    return conn.execute(
        "SELECT z.id, z.nazev, z.telefon, coalesce(nullif(z.email, ''), (SELECT coalesce(nullif(k.email, ''), o.email) FROM kontakt k "
        "LEFT JOIN osoba o ON o.id = k.osoba_id WHERE k.zakaznik_id = z.id AND coalesce(nullif(k.email, ''), o.email) "
        "IS NOT NULL ORDER BY k.hlavni DESC, k.id LIMIT 1), '') "
        "AS email, (SELECT count(*) FROM preprava p WHERE p.dopravce_id = z.id AND p.stav <> 'zruseno') AS preprav "
        "FROM zakaznik z JOIN firma_vztah fv ON fv.firma_id = z.id "
        "JOIN ciselnik_hodnota h ON h.id = fv.vztah_id AND h.ciselnik = 'vztah_firmy' AND h.kod = 'dopravce' "
        "WHERE z.aktivni AND z.smazano IS NULL ORDER BY z.nazev").fetchall()


def souhrn(conn):
    r = conn.execute(
        "SELECT count(*) FILTER (WHERE stav = 'koncept') AS koncept, "
        "count(*) FILTER (WHERE stav IN ('poptano', 'nabidky')) AS poptavane, "
        "count(*) FILTER (WHERE stav IN ('objednano', 'nalozeno') AND nakladka_od <= current_date + 7) AS tyden, "
        "count(*) FILTER (WHERE stav IN ('objednano', 'nalozeno') AND (vykladka < current_date OR "
        "(vykladka IS NULL AND nakladka_do < current_date))) AS zpozdene, "
        "coalesce(sum(coalesce(cena_skutecna, cena_sjednana)) FILTER (WHERE stav = 'doruceno' AND mena = 'CZK' "
        "AND date_trunc('month', coalesce(doruceno, zmeneno)) = date_trunc('month', now())), 0) AS mesic_kc "
        "FROM preprava").fetchone()
    return r


def naklady(conn, zakazka_id=None, objednavka_id=None):
    """Součet dopravy (skutečná, jinak sjednaná cena) bez zrušených – po měnách {mena: částka}."""
    sl, hodnota = ("zakazka_id", zakazka_id) if zakazka_id is not None else ("objednavka_id", objednavka_id)
    return {r["mena"]: r["castka"] for r in conn.execute(
        f"SELECT mena, sum(coalesce(cena_skutecna, cena_sjednana)) AS castka FROM preprava WHERE {sl} = %s "
        "AND stav <> 'zruseno' AND coalesce(cena_skutecna, cena_sjednana) IS NOT NULL GROUP BY mena",
        (hodnota,)).fetchall()}


# --- předvyplnění nové přepravy -----------------------------------------------------------------------------------

def _adresa_strediska(conn, sid):
    r = conn.execute("SELECT nazev, adresa FROM stredisko WHERE id = %s", (sid,)).fetchone()
    return ", ".join(x for x in (f"WOOD FORTE – {r['nazev']}", r["adresa"]) if x) if r else ""


def predvyplnit(conn, zakazka="", objednavka=""):
    """Výchozí hodnoty formuláře podle zakázky (expedice z výrobního střediska na místo realizace) nebo objednávky
    materiálu (od dodavatele na cílový sklad)."""
    v = {"typ": "jine", "odkud": "", "kam": "", "zakazka": "", "objednavka": "", "stredisko_id": None,
         "nakladka_od": None, "naklad": "", "kontakt_vykladka": ""}
    if zakazka:
        z = conn.execute(
            "SELECT z.id, z.cislo, z.stredisko_id, z.termin_expedice, p.misto, p.produkt, zk.nazev, zk.telefon "
            "FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik zk ON zk.id = p.zakaznik_id "
            "WHERE z.cislo = %s", (zakazka,)).fetchone()
        if z is None:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
        from .poptavky import PRODUKTY
        v.update(typ="expedice", zakazka=z["cislo"], stredisko_id=z["stredisko_id"],
                 odkud=_adresa_strediska(conn, z["stredisko_id"]), kam=z["misto"] or "",
                 nakladka_od=z["termin_expedice"],
                 naklad=f"{PRODUKTY.get(z['produkt'], z['produkt'] or '')} – zakázka {z['cislo']}".strip(" –"),
                 kontakt_vykladka=" ".join(x for x in (z["nazev"], z["telefon"]) if x))
    elif objednavka:
        o = conn.execute(
            "SELECT o.cislo, o.potvrzeny_termin, o.pozadovany_termin, d.nazev AS dodavatel, "
            "coalesce(nullif(f.adresa, ''), '') AS dodavatel_adresa, s.nazev AS sklad, s.stredisko_id "
            "FROM objednavka o JOIN dodavatel d ON d.id = o.dodavatel_id LEFT JOIN zakaznik f ON f.id = d.firma_id "
            "JOIN sklad s ON s.id = o.sklad_id WHERE o.cislo = %s", (objednavka,)).fetchone()
        if o is None:
            raise HTTPException(status_code=404, detail="Objednávka nenalezena.")
        cil = conn.execute("SELECT adresa FROM stredisko WHERE id = %s", (o["stredisko_id"],)).fetchone()
        v.update(typ="material", objednavka=o["cislo"], stredisko_id=o["stredisko_id"],
                 odkud=", ".join(x for x in (o["dodavatel"], o["dodavatel_adresa"]) if x),
                 kam=", ".join(x for x in (f"Sklad {o['sklad']}", cil["adresa"] if cil else "") if x),
                 nakladka_od=o["potvrzeny_termin"] or o["pozadovany_termin"], naklad=f"Materiál – objednávka {o['cislo']}")
    return v


# --- zápis ------------------------------------------------------------------------------------------------------

_POLE = ("typ", "odkud", "kam", "nakladka_od", "nakladka_do", "vykladka", "naklad", "hmotnost_kg", "palet", "delka_m",
         "pozadavky", "vzdalenost_km", "mena", "kontakt_nakladka", "kontakt_vykladka", "poznamka", "stredisko_id",
         "zakazka_id", "objednavka_id")


def _z_formulare(conn, f, pozadavky):
    typ = f.get("typ") if f.get("typ") in TYPY else "jine"
    zid = oid = None
    if (f.get("zakazka") or "").strip():
        r = conn.execute("SELECT id FROM zakazka WHERE cislo = %s", (f["zakazka"].strip().upper(),)).fetchone()
        if r is None:
            raise HTTPException(status_code=400, detail=f"Zakázka {f['zakazka']} neexistuje.")
        zid = r["id"]
    if (f.get("objednavka") or "").strip():
        r = conn.execute("SELECT id FROM objednavka WHERE cislo = %s", (f["objednavka"].strip().upper(),)).fetchone()
        if r is None:
            raise HTTPException(status_code=400, detail=f"Objednávka {f['objednavka']} neexistuje.")
        oid = r["id"]
    sid = _int(f.get("stredisko_id"))
    od, do, vyk = _datum(f.get("nakladka_od")), _datum(f.get("nakladka_do")), _datum(f.get("vykladka"))
    if od and do and do < od:
        raise HTTPException(status_code=400, detail="Konec okna nakládky je před začátkem.")
    if od and vyk and vyk < od:
        raise HTTPException(status_code=400, detail="Vykládka je před nakládkou.")
    odkud, kam = (f.get("odkud") or "").strip()[:500], (f.get("kam") or "").strip()[:500]
    if not odkud or not kam:
        raise HTTPException(status_code=400, detail="Vyplňte odkud a kam.")
    return {"typ": typ, "odkud": odkud, "kam": kam, "nakladka_od": od, "nakladka_do": do, "vykladka": vyk,
            "naklad": (f.get("naklad") or "").strip()[:1000], "hmotnost_kg": _dec(f.get("hmotnost_kg")),
            "palet": _int(f.get("palet")), "delka_m": _dec(f.get("delka_m")),
            "pozadavky": [p for p in pozadavky if p in POZADAVKY],
            "vzdalenost_km": _dec(f.get("vzdalenost_km")),
            "mena": f.get("mena") if f.get("mena") in MENY else "CZK",
            "kontakt_nakladka": (f.get("kontakt_nakladka") or "").strip()[:300],
            "kontakt_vykladka": (f.get("kontakt_vykladka") or "").strip()[:300],
            "poznamka": (f.get("poznamka") or "").strip()[:3000], "stredisko_id": sid,
            "zakazka_id": zid, "objednavka_id": oid}


def zaloz(conn, kdo, f, pozadavky=()):
    h = _z_formulare(conn, f, pozadavky)
    cislo = _cislo(conn)
    sl = ", ".join(_POLE)
    r = conn.execute(f"INSERT INTO preprava (cislo, vytvoril, {sl}) VALUES (%s, %s, {', '.join(['%s'] * len(_POLE))}) "
                     "RETURNING id", (cislo, kdo, *[h[k] for k in _POLE])).fetchone()
    udalost(conn, kdo, r["id"], "Přeprava založena")
    audit.zapis(conn, kdo, "preprava", r["id"], "zalozeni", None, {"cislo": cislo, "typ": h["typ"]})
    return r["id"], cislo


def uloz(conn, kdo, pid, f, pozadavky=()):
    p = preprava(conn, pid, zamknout=True)
    if p["stav"] in ("doruceno", "zruseno"):
        raise HTTPException(status_code=409, detail="Uzavřenou přepravu nelze upravit.")
    h = _z_formulare(conn, f, pozadavky)
    conn.execute(f"UPDATE preprava SET {', '.join(f'{k} = %s' for k in _POLE)}, zmeneno = now() WHERE id = %s",
                 (*[h[k] for k in _POLE], pid))
    udalost(conn, kdo, pid, "Údaje upraveny")
    audit.zapis(conn, kdo, "preprava", pid, "zmena", None, {k: str(h[k]) for k in ("odkud", "kam", "nakladka_od")})


# --- poptávka dopravcům -------------------------------------------------------------------------------------------

def _radky_zadani(p):
    poz = ", ".join(POZADAVKY[x] for x in (p["pozadavky"] or []) if x in POZADAVKY)
    okno = _d(p["nakladka_od"]) + (f" – {_d(p['nakladka_do'])}" if p["nakladka_do"] else "")
    return [(n, h) for n, h in (
        ("Číslo přepravy", p["cislo"]), ("Nakládka", p["odkud"]), ("Termín nakládky", okno),
        ("Vykládka", p["kam"]), ("Termín vykládky", _d(p["vykladka"])), ("Náklad", p["naklad"]),
        ("Hmotnost", f"{p['hmotnost_kg']:.0f} kg" if p["hmotnost_kg"] else ""),
        ("Palet", str(p["palet"]) if p["palet"] else ""),
        ("Nejdelší kus", f"{p['delka_m']} m".replace(".", ",") if p["delka_m"] else ""),
        ("Vzdálenost", f"cca {p['vzdalenost_km']:.0f} km" if p["vzdalenost_km"] else ""),
        ("Požadavky", poz), ("Kontakt na nakládce", p["kontakt_nakladka"]),
        ("Kontakt na vykládce", p["kontakt_vykladka"]), ("Poznámka", p["poznamka"])) if h]


def email_poptavky(p, text_navic=""):
    """(předmět, html, text) poptávky přepravy."""
    predmet = f"Poptávka přepravy {p['cislo']} – {p['odkud'][:40]} → {p['kam'][:40]}"
    radky = _radky_zadani(p)
    uvod = ("Dobrý den,\n\nprosíme o cenovou nabídku na přepravu podle zadání níže. Uveďte prosím cenu bez DPH "
            "a termín, který můžete zajistit. Odpovězte prosím na tento e-mail a v předmětu ponechte číslo přepravy.")
    text = uvod + ("\n\n" + text_navic.strip() if text_navic.strip() else "") + "\n\n" + \
        "\n".join(f"{n}: {h}" for n, h in radky) + "\n\nDěkujeme\nWOOD FORTE – logistika"
    html = ("<p>Dobrý den,</p><p>prosíme o cenovou nabídku na přepravu podle zadání níže. Uveďte prosím "
            "<strong>cenu bez DPH</strong> a <strong>termín</strong>, který můžete zajistit. Odpovězte prosím na tento "
            "e-mail a v předmětu ponechte číslo přepravy.</p>"
            + (f"<p>{escape(text_navic.strip())}</p>" if text_navic.strip() else "")
            + "<table cellpadding='4' style='border-collapse:collapse'>"
            + "".join(f"<tr><td style='color:#556;vertical-align:top'>{escape(n)}</td><td><strong>{escape(h)}</strong></td></tr>"
                      for n, h in radky)
            + "</table><p>Děkujeme<br>WOOD FORTE – logistika</p>")
    return predmet, html, text


def mailto(email, predmet, text):
    return f"mailto:{quote(email or '')}?subject={quote(predmet)}&body={quote(text)}"


def poptej(conn, kdo, pid, dopravce_ids, text_navic=""):
    """Zapíše poptávku vybraným dopravcům a pošle e-maily (Graph). Vrací {odeslano: [...], rucne: [(nazev, mailto)],
    chyby: [...]} – bez Microsoft 365 nebo bez e-mailu dopravce vrátí odkazy mailto k ručnímu odeslání."""
    from . import brany
    p = preprava(conn, pid, zamknout=True)
    if p["stav"] not in K_RESENI:
        raise HTTPException(status_code=409, detail="Přeprava už je objednaná nebo uzavřená.")
    platni = {d["id"]: d for d in dopravci(conn)}
    vybrani = [platni[i] for i in dict.fromkeys(dopravce_ids) if i in platni]
    if not vybrani:
        raise HTTPException(status_code=400, detail="Vyberte aspoň jednoho dopravce.")
    predmet, html, text = email_poptavky(p, text_navic)
    vysledek = {"odeslano": [], "rucne": [], "chyby": []}
    graph = brany.graph_zapnuto()
    for d in vybrani:
        poslano = False
        if graph and d["email"]:
            try:
                brany.email_odesli(brany.sestav_email(d["email"], predmet, html, text, "WOOD FORTE – logistika"))
                poslano = True
                vysledek["odeslano"].append(d["nazev"])
            except Exception as e:                       # noqa: BLE001 – chyba jednoho dopravce nezastaví ostatní
                vysledek["chyby"].append(f"{d['nazev']}: {e}")
        if not poslano:
            vysledek["rucne"].append((d["nazev"], mailto(d["email"], predmet, text)))
        conn.execute("INSERT INTO preprava_nabidka (preprava_id, dopravce_id, email, poslano, kdo) "
                     "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (preprava_id, dopravce_id) DO UPDATE SET "
                     "email = EXCLUDED.email, poslano = coalesce(EXCLUDED.poslano, preprava_nabidka.poslano), "
                     "stav = CASE WHEN preprava_nabidka.stav = 'odmitnuto' THEN 'poslano' ELSE preprava_nabidka.stav END",
                     (pid, d["id"], d["email"], dt.datetime.now(dt.timezone.utc) if poslano else None, kdo))
    if p["stav"] == "koncept":
        conn.execute("UPDATE preprava SET stav = 'poptano', zmeneno = now() WHERE id = %s", (pid,))
    udalost(conn, kdo, pid, "Poptáno u: " + ", ".join(d["nazev"] for d in vybrani)
            + (" (e-mailem)" if vysledek["odeslano"] else " (k ručnímu odeslání)"))
    audit.zapis(conn, kdo, "preprava", pid, "poptavka", None, {"dopravci": [d["id"] for d in vybrani]})
    return vysledek


def uloz_nabidku(conn, kdo, nid, f):
    n = conn.execute("SELECT * FROM preprava_nabidka WHERE id = %s", (nid,)).fetchone()
    if n is None:
        raise HTTPException(status_code=404, detail="Nabídka nenalezena.")
    p = preprava(conn, n["preprava_id"], zamknout=True)
    if p["stav"] not in K_RESENI:
        raise HTTPException(status_code=409, detail="Přeprava už je objednaná nebo uzavřená.")
    odmitl = bool(f.get("odmitnuto"))
    cena = None if odmitl else _dec(f.get("cena"))
    stav = "odmitnuto" if odmitl else ("nabidka" if cena is not None else "poslano")
    conn.execute("UPDATE preprava_nabidka SET cena = %s, mena = %s, termin = %s, poznamka = %s, stav = %s, "
                 "odpoved = CASE WHEN %s THEN coalesce(odpoved, now()) ELSE odpoved END WHERE id = %s",
                 (cena, f.get("mena") if f.get("mena") in MENY else p["mena"], _datum(f.get("termin")),
                  (f.get("poznamka") or "").strip()[:500], stav, stav != "poslano", nid))
    if stav == "nabidka" and p["stav"] == "poptano":
        conn.execute("UPDATE preprava SET stav = 'nabidky', zmeneno = now() WHERE id = %s", (p["id"],))
    d = conn.execute("SELECT nazev FROM zakaznik WHERE id = %s", (n["dopravce_id"],)).fetchone()
    udalost(conn, kdo, p["id"], f"{d['nazev']}: " + ("odmítl" if odmitl else
                                                     f"nabídka {cena} {f.get('mena') or p['mena']}" if cena is not None
                                                     else "odpověď smazána"))
    return p


def vyber(conn, u, nid, odeslat=True):
    """Vybere nabídku: dopravce a sjednaná cena na přepravu, stav objednáno, ostatní nabídky nevybrány;
    objednávku pošle dopravci e-mailem s PDF (Graph), jinak vrátí mailto."""
    from . import brany
    kdo = u["email"]
    n = conn.execute("SELECT * FROM preprava_nabidka WHERE id = %s", (nid,)).fetchone()
    if n is None:
        raise HTTPException(status_code=404, detail="Nabídka nenalezena.")
    p = preprava(conn, n["preprava_id"], zamknout=True)
    if p["stav"] not in K_RESENI:
        raise HTTPException(status_code=409, detail="Přeprava už je objednaná nebo uzavřená.")
    if n["cena"] is None:
        raise HTTPException(status_code=400, detail="Nabídka nemá cenu – nejdřív ji zapište.")
    conn.execute("UPDATE preprava_nabidka SET stav = CASE WHEN id = %s THEN 'vybrano' WHEN stav = 'odmitnuto' "
                 "THEN 'odmitnuto' ELSE 'nevybrano' END WHERE preprava_id = %s", (nid, p["id"]))
    conn.execute("UPDATE preprava SET dopravce_id = %s, cena_sjednana = %s, mena = %s, stav = 'objednano', "
                 "objednano = now(), vykladka = coalesce(vykladka, %s), zmeneno = now() WHERE id = %s",
                 (n["dopravce_id"], n["cena"], n["mena"], n["termin"], p["id"]))
    p = preprava(conn, p["id"])
    udalost(conn, kdo, p["id"], f"Objednáno u {p['dopravce_nazev']} za {n['cena']} {n['mena']}")
    audit.zapis(conn, kdo, "preprava", p["id"], "objednavka", None,
                {"dopravce": n["dopravce_id"], "cena": str(n["cena"]), "mena": n["mena"]})
    vysledek = {"odeslano": False, "mailto": None, "chyba": None}
    if not odeslat:
        return vysledek
    email = n["email"] or p["dopravce_email"] or ""
    predmet, html, text = email_objednavky(p)
    if brany.graph_zapnuto() and email:
        try:
            z = brany.sestav_email(email, predmet, html, text, "WOOD FORTE – logistika")
            try:
                obsah, jmeno = pdf_objednavky(conn, u, p["id"])
                z.add_attachment(obsah, maintype="application", subtype="pdf", filename=jmeno)
            except Exception:                            # noqa: BLE001 – bez přílohy se objednávka pošle i tak
                pass
            brany.email_odesli(z)
            vysledek["odeslano"] = True
            udalost(conn, kdo, p["id"], f"Objednávka odeslána na {email}")
        except Exception as e:                           # noqa: BLE001
            vysledek["chyba"] = str(e)
    if not vysledek["odeslano"]:
        vysledek["mailto"] = mailto(email, predmet, text)
    return vysledek


def email_objednavky(p):
    """(předmět, html, text) objednávky přepravy vybranému dopravci."""
    predmet = f"Objednávka přepravy {p['cislo']}"
    cena = f"{p['cena_sjednana']} {p['mena']}".replace(".", ",") if p["cena_sjednana"] is not None else ""
    radky = _radky_zadani(p) + ([("Sjednaná cena bez DPH", cena)] if cena else [])
    text = ("Dobrý den,\n\nna základě Vaší nabídky závazně objednáváme přepravu podle zadání níže. "
            "Prosíme o potvrzení.\n\n" + "\n".join(f"{a}: {b}" for a, b in radky)
            + "\n\nDěkujeme\nWOOD FORTE – logistika")
    html = ("<p>Dobrý den,</p><p>na základě Vaší nabídky <strong>závazně objednáváme</strong> přepravu podle zadání níže "
            "(objednávka v příloze). Prosíme o potvrzení.</p><table cellpadding='4' style='border-collapse:collapse'>"
            + "".join(f"<tr><td style='color:#556'>{escape(a)}</td><td><strong>{escape(b)}</strong></td></tr>" for a, b in radky)
            + "</table><p>Děkujeme<br>WOOD FORTE – logistika</p>")
    return predmet, html, text


def odkazy_mailto(p, nabidky_):
    """Ruční odeslání: {nabídka_id: mailto poptávky} a mailto objednávky (když je vybraný dopravce)."""
    predmet, _, text = email_poptavky(p)
    poptavky = {n["id"]: mailto(n["email"], predmet, text) for n in nabidky_}
    objednavka = None
    if p["dopravce_id"]:
        pr, _, tx = email_objednavky(p)
        objednavka = mailto(p["dopravce_email"] or "", pr, tx)
    return poptavky, objednavka


def pdf_objednavky(conn, u, pid):
    from . import nastaveni_firmy, sestavy, sestavy_render
    dok = sestavy.SESTAVY["objednavka_prepravy"]["gen"](conn, u, pid)
    n = sestavy.nastaveni(conn)["objednavka_prepravy"]
    logo = nastaveni_firmy.obrazek(conn, "logo") if n["logo"] else None
    return (sestavy_render.pdf(dok, n, nastaveni_firmy.nacti(conn, "firma"), logo, u.get("jmeno") or u["email"]),
            dok["soubor"] + ".pdf")


def zmen_stav(conn, kdo, pid, stav, f=None):
    f = f or {}
    p = preprava(conn, pid, zamknout=True)
    povolene = {"nalozeno": ("objednano",), "doruceno": ("objednano", "nalozeno"),
                "zruseno": OTEVRENE, "koncept": ("zruseno",), "objednano": ("nalozeno",)}
    if stav not in povolene or p["stav"] not in povolene[stav]:
        raise HTTPException(status_code=409, detail=f"Ze stavu {STAVY[p['stav']]} nelze přejít na {STAVY.get(stav, stav)}.")
    sady = ["stav = %s", "zmeneno = now()"]
    arg = [stav]
    if stav == "nalozeno":
        sady.append("nalozeno = now()")
    if stav == "doruceno":
        sady.append("doruceno = now()")
        sk = _dec(f.get("cena_skutecna"))
        sady.append("cena_skutecna = %s")
        arg.append(sk if sk is not None else p["cena_sjednana"])
    if stav == "koncept":
        sady += ["dopravce_id = NULL", "cena_sjednana = NULL", "objednano = NULL"]
        conn.execute("DELETE FROM preprava_nabidka WHERE preprava_id = %s", (pid,))
    conn.execute(f"UPDATE preprava SET {', '.join(sady)} WHERE id = %s", (*arg, pid))
    pozn = (f.get("poznamka") or "").strip()
    udalost(conn, kdo, pid, f"Stav: {STAVY[stav]}" + (f" – {pozn}" if pozn else ""))
    audit.zapis(conn, kdo, "preprava", pid, "stav", {"stav": p["stav"]}, {"stav": stav})


def zrus_hromadne(conn, kdo, ids):
    n = 0
    for r in conn.execute("SELECT id FROM preprava WHERE id = ANY(%s) AND stav = ANY(%s)", (ids, list(OTEVRENE))).fetchall():
        zmen_stav(conn, kdo, r["id"], "zruseno", {"poznamka": "hromadně"})
        n += 1
    return n, len(ids) - n
