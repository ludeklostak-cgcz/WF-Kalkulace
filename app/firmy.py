"""CRM – firmy (tabulka zakaznik), vztahy, adresy, osoby u více firem, kredit a platební podmínky, dokumenty.

Firma je jeden záznam pro zákazníka, dodavatele, B2B partnera, konkurenci… (vztahy = vícenásobný výběr
z číselníku vztah_firmy). Dodavatel je nákupní profil firmy (tabulka dodavatel, firma_id 1 : 1).
Osoba (tabulka osoba) může být u více firem; vazba osoba ↔ firma je tabulka kontakt (funkce, pracovní
e-mail a telefon, hlavní kontakt).
"""
import datetime as dt
import re

from fastapi import HTTPException

from . import audit
from . import poptavky as pp

ZEME = {"CZ": "Česko", "SK": "Slovensko", "DE": "Německo", "AT": "Rakousko", "PL": "Polsko", "HU": "Maďarsko"}
RIZIKO = {"": "neověřeno", "nizke": "nízké", "stredni": "střední", "vysoke": "vysoké"}
DRUHY_DOKUMENTU = {"smlouva": "Smlouva", "vypis": "Výpis (OR, CRIBIS…)", "doklad": "Doklad", "jine": "Jiné"}
MAX_DOKUMENT = 25 * 1024 * 1024


def _t(v, n=500):
    return (v or "").strip()[:n]


def kod_hodnoty(conn, ciselnik, kod):
    r = conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = %s AND kod = %s", (ciselnik, kod)).fetchone()
    return r["id"] if r else None


def _hodnota_id(conn, ciselnik, v, povinne=False, nazev="Hodnota"):
    v = (str(v) if v is not None else "").strip()
    if not v:
        if povinne:
            raise HTTPException(status_code=400, detail=f"{nazev}: vyberte hodnotu.")
        return None
    if not v.isdigit() or not conn.execute("SELECT 1 FROM ciselnik_hodnota WHERE id = %s AND ciselnik = %s",
                                           (int(v), ciselnik)).fetchone():
        raise HTTPException(status_code=400, detail=f"{nazev}: neplatná hodnota číselníku.")
    return int(v)


# --- seznam a karta

def seznam(conn, q="", vztah="", jen_aktivni=True, limit=300, kos=False, nezajimavi=False):
    """Firmy s vztahy, městem sídla, hlavním kontaktem a počtem poptávek; vztah = kód nebo id hodnoty.
    kos = jen firmy v koši (jinak se smazané nezobrazují)."""
    podm, arg = ["z.smazano IS NOT NULL" if kos else "z.smazano IS NULL"], {"l": limit}
    if nezajimavi:
        podm.append("z.nezajimavy IS NOT NULL")
    elif jen_aktivni and not kos:
        podm.append("z.aktivni")
    if vztah:
        podm.append("EXISTS (SELECT 1 FROM firma_vztah fv JOIN ciselnik_hodnota h ON h.id = fv.vztah_id "
                    "WHERE fv.firma_id = z.id AND (h.kod = %(vz)s OR h.id::text = %(vz)s))")
        arg["vz"] = vztah
    q = (q or "").strip()
    if q:
        arg.update(v=f"%{q}%", q=q, c=re.sub(r"\D", "", q))
        podm.append(
            "(z.nazev ILIKE %(v)s OR z.ico = %(q)s OR z.email ILIKE %(v)s OR z.adresa ILIKE %(v)s "
            "OR (length(%(c)s) >= 6 AND regexp_replace(z.telefon, '\\D', '', 'g') LIKE '%%' || %(c)s || '%%') "
            "OR EXISTS (SELECT 1 FROM kontakt k WHERE k.zakaznik_id = z.id AND (k.jmeno ILIKE %(v)s OR k.email ILIKE %(v)s)) "
            "OR EXISTS (SELECT 1 FROM firma_adresa a WHERE a.firma_id = z.id AND (a.mesto ILIKE %(v)s OR a.ulice ILIKE %(v)s)) "
            "OR EXISTS (SELECT 1 FROM poptavka p WHERE p.zakaznik_id = z.id AND (p.cislo ILIKE %(v)s OR p.kod_op ILIKE %(v)s)))")
    sql = (
        "SELECT z.*, "
        "(SELECT array_agg(h.nazev ORDER BY h.poradi) FROM firma_vztah fv JOIN ciselnik_hodnota h ON h.id = fv.vztah_id "
        " WHERE fv.firma_id = z.id) AS vztahy, "
        "(SELECT array_agg(h.kod ORDER BY h.poradi) FROM firma_vztah fv JOIN ciselnik_hodnota h ON h.id = fv.vztah_id "
        " WHERE fv.firma_id = z.id) AS vztahy_kody, "
        "(SELECT a.mesto FROM firma_adresa a JOIN ciselnik_hodnota h ON h.id = a.druh_id WHERE a.firma_id = z.id "
        " AND a.mesto <> '' ORDER BY (h.kod = 'sidlo') DESC, a.id LIMIT 1) AS mesto, "
        "(SELECT k.jmeno FROM kontakt k WHERE k.zakaznik_id = z.id ORDER BY k.hlavni DESC, k.id LIMIT 1) AS kontakt, "
        "(SELECT count(*) FROM poptavka p WHERE p.zakaznik_id = z.id) AS poptavek, "
        "(SELECT max(p.zmeneno) FROM poptavka p WHERE p.zakaznik_id = z.id) AS posledni "
        "FROM zakaznik z" + (" WHERE " + " AND ".join(podm) if podm else "") +
        (" ORDER BY z.nazev" if q or vztah else " ORDER BY coalesce((SELECT max(p.zmeneno) FROM poptavka p "
                                                 "WHERE p.zakaznik_id = z.id), z.zmeneno, z.vytvoreno) DESC") +
        " LIMIT %(l)s")
    return conn.execute(sql, arg).fetchall()


def firma(conn, fid):
    z = conn.execute(
        "SELECT z.*, pf.nazev AS pravni_forma, fu.nazev AS forma_uhrady, "
        "(SELECT jmeno FROM uzivatel WHERE email = z.vlastnik) AS vlastnik_jmeno "
        "FROM zakaznik z LEFT JOIN ciselnik_hodnota pf ON pf.id = z.pravni_forma_id "
        "LEFT JOIN ciselnik_hodnota fu ON fu.id = z.forma_uhrady_id WHERE z.id = %s", (fid,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Firma nenalezena.")
    z = dict(z)
    v = conn.execute("SELECT h.id, h.kod, h.nazev FROM firma_vztah fv JOIN ciselnik_hodnota h ON h.id = fv.vztah_id "
                     "WHERE fv.firma_id = %s ORDER BY h.poradi", (fid,)).fetchall()
    z["vztahy"] = v
    z["vztahy_ids"] = {x["id"] for x in v}
    z["vztahy_kody"] = {x["kod"] for x in v if x["kod"]}
    return z


# --- základní údaje

def zaklad_data(conn, form):
    typ = _t(form.get("typ")) or "firma"
    if typ not in ("osoba", "firma"):
        raise HTTPException(status_code=400, detail="Neplatný typ.")
    ico = re.sub(r"\s", "", _t(form.get("ico"))) or None
    if ico and not pp.ico_platne(ico):
        raise HTTPException(status_code=400, detail=f"IČO {ico} není platné (8 číslic s kontrolní číslicí).")
    datum = _t(form.get("datum_zalozeni"))
    try:
        datum = dt.date.fromisoformat(datum) if datum else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Datum založení zadejte jako datum.")
    ds = _t(form.get("datova_schranka"), 20).lower()
    if ds and not re.fullmatch(r"[a-z0-9]{7}", ds):
        raise HTTPException(status_code=400, detail="ID datové schránky má 7 znaků (písmena a číslice).")
    iban = re.sub(r"\s", "", _t(form.get("iban"), 40)).upper()
    if iban and not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", iban):
        raise HTTPException(status_code=400, detail="IBAN nemá platný tvar (např. CZ65 0800 0000 1920 0014 5399).")
    web = _t(form.get("web"), 300)
    if web and not web.lower().startswith(("http://", "https://")):
        web = "https://" + web
    vlastnik = _t(form.get("vlastnik"), 200).lower() or None
    d = {"typ": typ, "nazev": _t(form.get("nazev"), 300), "ico": ico, "dic": _t(form.get("dic"), 20).upper() or None,
         "pravni_forma_id": _hodnota_id(conn, "pravni_forma", form.get("pravni_forma_id"), nazev="Typ společnosti"),
         "datum_zalozeni": datum, "datova_schranka": ds, "cislo_uctu": _t(form.get("cislo_uctu"), 50), "iban": iban,
         "web": web, "email": pp._email(form.get("email")), "telefon": _t(form.get("telefon"), 50),
         "vlastnik": vlastnik,
         "poznamka": _t(form.get("poznamka"), 4000), "aktivni": bool(form.get("aktivni"))}
    if not d["nazev"]:
        raise HTTPException(status_code=400, detail="Vyplňte název firmy (u osoby Příjmení Jméno).")
    return d


def uloz_zaklad(conn, kdo, fid, d, vztahy):
    stary = conn.execute("SELECT * FROM zakaznik WHERE id = %s FOR UPDATE", (fid,)).fetchone()
    if stary is None:
        raise HTTPException(status_code=404, detail="Firma nenalezena.")
    tvrde = [z for z in pp.duplicity(conn, d, krome_id=fid)
             if d["ico"] and z["ico"] == d["ico"]]
    if tvrde:
        raise HTTPException(status_code=409, detail=f"Stejné IČO má firma {tvrde[0]['nazev']} "
                                                    f"(č. {tvrde[0]['id']}).")
    zmeny = {k: (stary[k], v) for k, v in d.items() if stary[k] != v}
    if zmeny:
        conn.execute("UPDATE zakaznik SET " + ", ".join(f"{k} = %({k})s" for k in zmeny) + ", zmeneno = now() "
                     "WHERE id = %(id)s", {**{k: v for k, (_, v) in zmeny.items()}, "id": fid})
        audit.zapis(conn, kdo, "zakaznik", fid, "zmena", pp._serializuj({k: a for k, (a, _) in zmeny.items()}),
                    pp._serializuj({k: b for k, (_, b) in zmeny.items()}))
    nastav_vztahy(conn, kdo, fid, vztahy)


def nastav_vztahy(conn, kdo, fid, ids):
    ids = {int(x) for x in ids if str(x).isdigit()}
    platne = {r["id"]: r for r in conn.execute("SELECT * FROM ciselnik_hodnota WHERE ciselnik = 'vztah_firmy'").fetchall()}
    if ids - set(platne):
        raise HTTPException(status_code=400, detail="Neplatný vztah firmy.")
    if not ids:
        raise HTTPException(status_code=400, detail="Vyberte alespoň jeden vztah (zákazník, dodavatel…).")
    stare = {r["vztah_id"] for r in conn.execute("SELECT vztah_id FROM firma_vztah WHERE firma_id = %s", (fid,))}
    if stare == ids:
        return
    conn.execute("DELETE FROM firma_vztah WHERE firma_id = %s", (fid,))
    for i in ids:
        conn.execute("INSERT INTO firma_vztah (firma_id, vztah_id) VALUES (%s, %s)", (fid, i))
    audit.zapis(conn, kdo, "zakaznik", fid, "vztahy", {"vztahy": sorted(platne[i]["nazev"] for i in stare if i in platne)},
                {"vztahy": sorted(platne[i]["nazev"] for i in ids)})
    dod = kod_hodnoty(conn, "vztah_firmy", "dodavatel")
    if dod in ids:
        nakupni_profil(conn, kdo, fid)
    elif dod in stare:
        conn.execute("UPDATE dodavatel SET aktivni = false, zmeneno = now() WHERE firma_id = %s", (fid,))


def pridej_vztah(conn, fid, kod):
    """kod = kód hodnoty (zakaznik, dodavatel…) nebo id hodnoty číselníku vztah_firmy."""
    if isinstance(kod, int) or str(kod).isdigit():
        vid = conn.execute("SELECT id FROM ciselnik_hodnota WHERE id = %s AND ciselnik = 'vztah_firmy'",
                           (int(kod),)).fetchone()
        vid = vid["id"] if vid else None
    else:
        vid = kod_hodnoty(conn, "vztah_firmy", kod)
    if vid:
        conn.execute("INSERT INTO firma_vztah (firma_id, vztah_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (fid, vid))


# --- dodavatel = nákupní profil firmy

def nakupni_profil(conn, kdo, fid):
    """Nákupní profil (dodavatel) firmy; založí se, když chybí, vypnutý se znovu zapne."""
    d = conn.execute("SELECT * FROM dodavatel WHERE firma_id = %s", (fid,)).fetchone()
    if d:
        if not d["aktivni"]:
            conn.execute("UPDATE dodavatel SET aktivni = true, zmeneno = now() WHERE id = %s", (d["id"],))
        return d["id"]
    z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (fid,)).fetchone()
    did = conn.execute("INSERT INTO dodavatel (nazev, ico, telefon, web, firma_id) VALUES (%s, %s, %s, %s, %s) "
                       "RETURNING id", (z["nazev"], z["ico"] or "", z["telefon"], z["web"], fid)).fetchone()["id"]
    audit.zapis(conn, kdo, "dodavatel", z["nazev"], "zalozeni", None, {"firma": fid})
    return did


def firma_pro_dodavatele(conn, kdo, did):
    """Dodavatel založený v nákupu / skladu dostane firmu: podle IČO, jinak novou. Vrací id firmy."""
    d = conn.execute("SELECT * FROM dodavatel WHERE id = %s", (did,)).fetchone()
    if d["firma_id"]:
        return d["firma_id"]
    fid = None
    ico = d["ico"] if re.fullmatch(r"\d{8}", d["ico"] or "") else None
    if ico:
        r = conn.execute("SELECT z.id FROM zakaznik z WHERE z.ico = %s AND NOT EXISTS "
                         "(SELECT 1 FROM dodavatel x WHERE x.firma_id = z.id)", (ico,)).fetchone()
        fid = r["id"] if r else None
        if fid is None and conn.execute("SELECT 1 FROM zakaznik WHERE ico = %s", (ico,)).fetchone():
            ico = None
    if fid is None:
        email = (d["email"] or "").strip().lower() or None
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            email = None
        fid = conn.execute(
            "INSERT INTO zakaznik (typ, nazev, ico, email, telefon, web, poznamka, aktivni, vytvoril) "
            "VALUES ('firma', %s, %s, %s, %s, %s, '', %s, %s) RETURNING id",
            (d["nazev"], ico, email, d["telefon"], d["web"], d["aktivni"], kdo)).fetchone()["id"]
        audit.zapis(conn, kdo, "zakaznik", fid, "zalozeni", None, {"nazev": d["nazev"], "z_dodavatele": did})
    conn.execute("UPDATE dodavatel SET firma_id = %s WHERE id = %s", (fid, did))
    pridej_vztah(conn, fid, "dodavatel")
    return fid


def dodavatel_do_firmy(conn, did, nazev, ico):
    """Změna názvu / IČO v nákupním profilu se propíše do firmy (IČO jen platné a volné)."""
    d = conn.execute("SELECT firma_id FROM dodavatel WHERE id = %s", (did,)).fetchone()
    if not d or not d["firma_id"]:
        return
    conn.execute("UPDATE zakaznik SET nazev = %s, zmeneno = now() WHERE id = %s AND nazev <> %s",
                 (nazev, d["firma_id"], nazev))
    if re.fullmatch(r"\d{8}", ico or "") and not conn.execute(
            "SELECT 1 FROM zakaznik WHERE ico = %s AND id <> %s", (ico, d["firma_id"])).fetchone():
        conn.execute("UPDATE zakaznik SET ico = %s WHERE id = %s AND ico IS DISTINCT FROM %s", (ico, d["firma_id"], ico))


# --- adresy

def adresa_text(a):
    mesto = " ".join(x for x in (a["psc"], a["mesto"]) if x)
    casti = [x for x in (a["ulice"], mesto) if x]
    if a["zeme"] and a["zeme"] != "CZ":
        casti.append(ZEME.get(a["zeme"], a["zeme"]))
    return ", ".join(casti)


def adresy(conn, fid):
    return [{**dict(r), "text": adresa_text(r)} for r in conn.execute(
        "SELECT a.*, h.nazev AS druh, h.kod AS druh_kod FROM firma_adresa a JOIN ciselnik_hodnota h ON h.id = a.druh_id "
        "WHERE a.firma_id = %s ORDER BY h.poradi, a.id", (fid,)).fetchall()]


def adresa_data(conn, form):
    zeme = _t(form.get("zeme"), 2).upper() or "CZ"
    psc = re.sub(r"\s", "", _t(form.get("psc"), 10))
    if zeme == "CZ" and psc and not re.fullmatch(r"\d{5}", psc):
        raise HTTPException(status_code=400, detail="PSČ má 5 číslic.")
    if len(psc) == 5 and psc.isdigit():
        psc = f"{psc[:3]} {psc[3:]}"
    d = {"druh_id": _hodnota_id(conn, "druh_adresy", form.get("druh_id"), povinne=True, nazev="Druh adresy"),
         "nazev": _t(form.get("nazev"), 200), "ulice": _t(form.get("ulice"), 300), "mesto": _t(form.get("mesto"), 200),
         "psc": psc, "zeme": zeme, "poznamka": _t(form.get("poznamka"), 1000)}
    if not (d["ulice"] or d["mesto"]):
        raise HTTPException(status_code=400, detail="Vyplňte ulici nebo obec.")
    return d


def _sync_adresa(conn, fid):
    """zakaznik.adresa (nabídky, Raynet, hledání) = sídlo, jinak fakturační, jinak první adresa."""
    a = conn.execute(
        "SELECT a.* FROM firma_adresa a JOIN ciselnik_hodnota h ON h.id = a.druh_id WHERE a.firma_id = %s "
        "ORDER BY (h.kod = 'sidlo') DESC, (h.kod = 'fakturacni') DESC, a.id LIMIT 1", (fid,)).fetchone()
    conn.execute("UPDATE zakaznik SET adresa = %s, zmeneno = now() WHERE id = %s", (adresa_text(a) if a else "", fid))


def adresa_uloz(conn, kdo, fid, d, aid=None):
    firma(conn, fid)
    if aid is None:
        aid = conn.execute("INSERT INTO firma_adresa (firma_id, druh_id, nazev, ulice, mesto, psc, zeme, poznamka) "
                           "VALUES (%(fid)s, %(druh_id)s, %(nazev)s, %(ulice)s, %(mesto)s, %(psc)s, %(zeme)s, "
                           "%(poznamka)s) RETURNING id", {**d, "fid": fid}).fetchone()["id"]
        audit.zapis(conn, kdo, "zakaznik", fid, "adresa_pridana", None, d)
    else:
        st = conn.execute("SELECT * FROM firma_adresa WHERE id = %s AND firma_id = %s", (aid, fid)).fetchone()
        if st is None:
            raise HTTPException(status_code=404, detail="Adresa nenalezena.")
        conn.execute("UPDATE firma_adresa SET " + ", ".join(f"{k} = %({k})s" for k in d) + " WHERE id = %(id)s",
                     {**d, "id": aid})
        audit.zapis(conn, kdo, "zakaznik", fid, "adresa_zmenena", {k: st[k] for k in d}, d)
    _sync_adresa(conn, fid)
    return aid


def adresa_smaz(conn, kdo, fid, aid):
    a = conn.execute("DELETE FROM firma_adresa WHERE id = %s AND firma_id = %s RETURNING *", (aid, fid)).fetchone()
    if a is None:
        raise HTTPException(status_code=404, detail="Adresa nenalezena.")
    audit.zapis(conn, kdo, "zakaznik", fid, "adresa_smazana", {"adresa": adresa_text(a)}, None)
    _sync_adresa(conn, fid)


def sidlo_z_textu(conn, fid, text):
    """Nově založená firma: textová adresa (formulář, ARES) se uloží jako sídlo."""
    text = (text or "").strip()
    if not text or conn.execute("SELECT 1 FROM firma_adresa WHERE firma_id = %s", (fid,)).fetchone():
        return
    m = re.fullmatch(r"(.*?),\s*(\d{3}\s?\d{2})\s+(.+)", text)
    ulice, psc, mesto = (m.group(1), m.group(2), m.group(3)) if m else (text, "", "")
    if len(psc) == 5:
        psc = f"{psc[:3]} {psc[3:]}"
    conn.execute("INSERT INTO firma_adresa (firma_id, druh_id, ulice, mesto, psc) VALUES (%s, %s, %s, %s, %s)",
                 (fid, kod_hodnoty(conn, "druh_adresy", "sidlo"), ulice.strip(), mesto.strip(), psc))


# --- osoby

def osoba_data(form):
    d = {"jmeno": _t(form.get("jmeno"), 200), "titul": _t(form.get("titul"), 50),
         "email": pp._email(form.get("email")), "telefon": _t(form.get("telefon"), 50),
         "telefon2": _t(form.get("telefon2"), 50), "poznamka": _t(form.get("poznamka"), 4000)}
    if not d["jmeno"]:
        raise HTTPException(status_code=400, detail="Vyplňte jméno osoby (Příjmení Jméno).")
    return d


def osoba(conn, oid):
    o = conn.execute("SELECT * FROM osoba WHERE id = %s", (oid,)).fetchone()
    if o is None:
        raise HTTPException(status_code=404, detail="Osoba nenalezena.")
    return o


def osoba_zaloz(conn, kdo, d):
    o = conn.execute("INSERT INTO osoba (jmeno, titul, email, telefon, telefon2, poznamka, raynet_id, vytvoril) "
                     "VALUES (%(jmeno)s, %(titul)s, %(email)s, %(telefon)s, %(telefon2)s, %(poznamka)s, %(raynet_id)s, "
                     "%(kdo)s) RETURNING *", {"raynet_id": None, **d, "kdo": kdo}).fetchone()
    audit.zapis(conn, kdo, "osoba", o["id"], "zalozeni", None, {k: v for k, v in d.items() if v})
    return o


def osoba_uprav(conn, kdo, oid, d):
    st = osoba(conn, oid)
    zmeny = {k: (st[k], v) for k, v in d.items() if st[k] != v}
    if zmeny:
        conn.execute("UPDATE osoba SET " + ", ".join(f"{k} = %({k})s" for k in zmeny) + " WHERE id = %(id)s",
                     {**{k: v for k, (_, v) in zmeny.items()}, "id": oid})
        audit.zapis(conn, kdo, "osoba", oid, "zmena", {k: a for k, (a, _) in zmeny.items()},
                    {k: b for k, (_, b) in zmeny.items()})


def osoba_pro_kontakt(conn, kdo, jmeno, email, telefon, raynet_id=None):
    """Kontakt zadaný postaru (jméno, e-mail, telefon): osoba podle e-mailu, jinak nová."""
    if email:
        o = conn.execute("SELECT id FROM osoba WHERE email = %s ORDER BY id LIMIT 1", (email,)).fetchone()
        if o:
            return o["id"]
    return osoba_zaloz(conn, kdo, {"jmeno": jmeno, "titul": "", "email": email, "telefon": telefon or "",
                                   "telefon2": "", "poznamka": "", "raynet_id": raynet_id})["id"]


def osoby_seznam(conn, q="", limit=300, slozka=""):
    """slozka: '' aktivní, 'vse' i neaktivní, 'kos' smazané."""
    q = (q or "").strip()
    sql = ("SELECT o.*, (SELECT array_agg(z.nazev || CASE WHEN k.funkce <> '' THEN ' (' || k.funkce || ')' ELSE '' END "
           " ORDER BY k.hlavni DESC, z.nazev) FROM kontakt k JOIN zakaznik z ON z.id = k.zakaznik_id "
           " WHERE k.osoba_id = o.id) AS firmy FROM osoba o")
    zaklad = ("o.smazano IS NOT NULL" if slozka == "kos" else "o.smazano IS NULL") + \
        (" AND o.aktivni" if slozka == "" and not q else "")
    if not q:
        return conn.execute(sql + f" WHERE {zaklad} ORDER BY o.jmeno LIMIT %s", (limit,)).fetchall()
    c = re.sub(r"\D", "", q)
    return conn.execute(
        sql + f" WHERE {zaklad} AND (o.jmeno ILIKE %(v)s OR o.email ILIKE %(v)s "
        "OR (length(%(c)s) >= 6 AND regexp_replace(o.telefon, '\\D', '', 'g') LIKE '%%' || %(c)s || '%%') "
        "OR EXISTS (SELECT 1 FROM kontakt k JOIN zakaznik z ON z.id = k.zakaznik_id WHERE k.osoba_id = o.id "
        " AND (z.nazev ILIKE %(v)s OR k.email ILIKE %(v)s))) ORDER BY o.jmeno LIMIT %(l)s",
        {"v": f"%{q}%", "c": c, "l": limit}).fetchall()


def vazby_osoby(conn, oid):
    return conn.execute("SELECT k.*, z.nazev AS firma, z.typ AS firma_typ FROM kontakt k JOIN zakaznik z ON z.id = k.zakaznik_id "
                        "WHERE k.osoba_id = %s ORDER BY k.hlavni DESC, z.nazev", (oid,)).fetchall()


def kontakty_firmy(conn, fid):
    return conn.execute(
        "SELECT k.*, o.titul, o.email AS osoba_email, o.telefon AS osoba_telefon, o.telefon2, "
        "(SELECT count(*) - 1 FROM kontakt x WHERE x.osoba_id = k.osoba_id) AS dalsich_firem, "
        "(SELECT array_agg(z.nazev ORDER BY z.nazev) FROM kontakt x JOIN zakaznik z ON z.id = x.zakaznik_id "
        " WHERE x.osoba_id = k.osoba_id AND x.zakaznik_id <> k.zakaznik_id) AS dalsi_firmy "
        "FROM kontakt k JOIN osoba o ON o.id = k.osoba_id WHERE k.zakaznik_id = %s ORDER BY k.hlavni DESC, k.jmeno",
        (fid,)).fetchall()


def vazba_data(form):
    return {"funkce": _t(form.get("funkce"), 200), "email": pp._email(form.get("pracovni_email")),
            "telefon": _t(form.get("pracovni_telefon"), 50), "hlavni": bool(form.get("hlavni")),
            "poznamka": _t(form.get("vazba_poznamka"), 1000)}


def vazba_pridej(conn, kdo, fid, oid, d):
    firma(conn, fid)
    o = osoba(conn, oid)
    if conn.execute("SELECT 1 FROM kontakt WHERE zakaznik_id = %s AND osoba_id = %s", (fid, oid)).fetchone():
        raise HTTPException(status_code=409, detail=f"{o['jmeno']} už u firmy je.")
    if d["hlavni"]:
        conn.execute("UPDATE kontakt SET hlavni = false WHERE zakaznik_id = %s", (fid,))
    elif not conn.execute("SELECT 1 FROM kontakt WHERE zakaznik_id = %s", (fid,)).fetchone():
        d = {**d, "hlavni": True}                       # první osoba firmy je hlavní kontakt
    kid = conn.execute("INSERT INTO kontakt (zakaznik_id, osoba_id, jmeno, funkce, email, telefon, hlavni, poznamka) "
                       "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                       (fid, oid, o["jmeno"], d["funkce"], d["email"] or o["email"], d["telefon"] or o["telefon"],
                        d["hlavni"], d["poznamka"])).fetchone()["id"]
    audit.zapis(conn, kdo, "kontakt", kid, "zalozeni", None, {"osoba": o["jmeno"], "zakaznik": fid, **{
        k: v for k, v in d.items() if v}})
    return kid


def vazba_uprav(conn, kdo, fid, kid, d):
    st = conn.execute("SELECT * FROM kontakt WHERE id = %s AND zakaznik_id = %s", (kid, fid)).fetchone()
    if st is None:
        raise HTTPException(status_code=404, detail="Kontaktní osoba nenalezena.")
    if d["hlavni"]:
        conn.execute("UPDATE kontakt SET hlavni = false WHERE zakaznik_id = %s AND id <> %s", (fid, kid))
    zmeny = {k: (st[k], v) for k, v in d.items() if st[k] != v}
    if zmeny:
        conn.execute("UPDATE kontakt SET " + ", ".join(f"{k} = %({k})s" for k in zmeny) + " WHERE id = %(id)s",
                     {**{k: v for k, (_, v) in zmeny.items()}, "id": kid})
        audit.zapis(conn, kdo, "kontakt", kid, "zmena", {k: a for k, (a, _) in zmeny.items()},
                    {k: b for k, (_, b) in zmeny.items()})


# --- kredit, platební podmínky, ceník

def _cislo(v, nazev, desetinne=True, maximum=None):
    v = (str(v) if v is not None else "").strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not v:
        return None
    try:
        n = float(v) if desetinne else int(v)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{nazev}: zadejte číslo.")
    if n < 0 or (maximum is not None and n > maximum):
        raise HTTPException(status_code=400, detail=f"{nazev}: mimo povolený rozsah.")
    return n


def kredit_data(conn, form):
    mena = _t(form.get("limit_mena"), 3) or "CZK"
    if mena not in ("CZK", "EUR"):
        raise HTTPException(status_code=400, detail="Měna limitu: CZK nebo EUR.")
    riziko = _t(form.get("cribis_riziko"), 10)
    if riziko not in RIZIKO:
        raise HTTPException(status_code=400, detail="Neplatné riziko.")
    overeno = _t(form.get("cribis_overeno"))
    try:
        overeno = dt.datetime.fromisoformat(overeno) if overeno else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Datum ověření zadejte jako datum.")
    return {"uverovy_limit": _cislo(form.get("uverovy_limit"), "Úvěrový limit"), "limit_mena": mena,
            "splatnost_dni": _cislo(form.get("splatnost_dni"), "Splatnost", desetinne=False, maximum=365),
            "forma_uhrady_id": _hodnota_id(conn, "forma_uhrady", form.get("forma_uhrady_id"), nazev="Forma úhrady"),
            "zaloha_procent": _cislo(form.get("zaloha_procent"), "Záloha", maximum=100),
            "kredit_blokace": bool(form.get("kredit_blokace")), "kredit_poznamka": _t(form.get("kredit_poznamka"), 2000),
            "cribis_index": _t(form.get("cribis_index"), 50), "cribis_rating": _t(form.get("cribis_rating"), 50),
            "cribis_riziko": riziko, "cribis_overeno": overeno, "cribis_poznamka": _t(form.get("cribis_poznamka"), 2000),
            "cribis_lustrovat": bool(form.get("cribis_lustrovat"))}


def cenik_data(conn, form):
    hid = _t(form.get("cenik_hladina_id"), 10)
    if hid and not (hid.isdigit() and conn.execute("SELECT 1 FROM cenik_hladina WHERE id = %s", (int(hid),)).fetchone()):
        raise HTTPException(status_code=400, detail="Neplatná cenová hladina.")
    return {"cenik_hladina_id": int(hid) if hid else None, "cenova_hladina": _t(form.get("cenova_hladina"), 100),
            "sleva_procent": _cislo(form.get("sleva_procent"), "Sleva", maximum=100)}


def uloz_pole(conn, kdo, fid, d, akce="zmena"):
    st = conn.execute("SELECT * FROM zakaznik WHERE id = %s FOR UPDATE", (fid,)).fetchone()
    if st is None:
        raise HTTPException(status_code=404, detail="Firma nenalezena.")

    def stejne(a, b):
        if isinstance(a, dt.datetime) and isinstance(b, dt.datetime):
            return a.date() == b.date()
        return (float(a) == float(b)) if isinstance(a, (int, float)) or hasattr(a, "as_tuple") else a == b
    zmeny = {k: (st[k], v) for k, v in d.items() if not (st[k] is None and v is None) and
             (st[k] is None or v is None or not stejne(st[k], v))}
    if zmeny:
        conn.execute("UPDATE zakaznik SET " + ", ".join(f"{k} = %({k})s" for k in zmeny) + ", zmeneno = now() "
                     "WHERE id = %(id)s", {**{k: v for k, (_, v) in zmeny.items()}, "id": fid})
        audit.zapis(conn, kdo, "zakaznik", fid, akce, pp._serializuj({k: a for k, (a, _) in zmeny.items()}),
                    pp._serializuj({k: b for k, (_, b) in zmeny.items()}))


def kontrola_cribis(z, interval_dni):
    """Stav pravidelné kontroly: None = nekontroluje se (firma nemá zaškrtnutou Lustraci), jinak (po_terminu, termin)."""
    if not z.get("cribis_lustrovat"):
        return None
    if z["cribis_overeno"] is None:
        return True, None
    termin = (z["cribis_overeno"] + dt.timedelta(days=interval_dni)).date()
    return termin < dt.date.today(), termin


# --- obchod, nákup, historie, dokumenty

def zakazky_firmy(conn, fid):
    return conn.execute(
        "SELECT z.*, p.cislo AS poptavka_cislo, p.produkt, p.kod_op, k.verze, k.cena FROM zakazka z "
        "JOIN poptavka p ON p.id = z.poptavka_id JOIN kalkulace k ON k.id = z.kalkulace_id "
        "WHERE p.zakaznik_id = %s ORDER BY z.id DESC", (fid,)).fetchall()


def nakup_firmy(conn, fid):
    d = conn.execute("SELECT * FROM dodavatel WHERE firma_id = %s", (fid,)).fetchone()
    if d is None:
        return None, [], 0
    obj = conn.execute("SELECT o.*, s.nazev AS sklad_nazev FROM objednavka o LEFT JOIN sklad s ON s.id = o.sklad_id "
                       "WHERE o.dodavatel_id = %s ORDER BY o.id DESC LIMIT 100", (d["id"],)).fetchall()
    karet = conn.execute("SELECT count(*) AS n FROM skladova_karta WHERE dodavatel_id = %s AND aktivni",
                         (d["id"],)).fetchone()["n"]
    return d, obj, karet


def historie(conn, fid):
    return conn.execute(
        "SELECT * FROM audit WHERE (objekt = 'zakaznik' AND objekt_id = %(f)s) "
        "OR (objekt = 'kontakt' AND objekt_id IN (SELECT id::text FROM kontakt WHERE zakaznik_id = %(fi)s)) "
        "OR (objekt = 'dodavatel' AND objekt_id IN (SELECT nazev FROM dodavatel WHERE firma_id = %(fi)s)) "
        "ORDER BY kdy DESC LIMIT 200", {"f": str(fid), "fi": fid}).fetchall()


def dokumenty(conn, fid):
    vlastni = conn.execute("SELECT id, nazev, mime, velikost, druh, popis, autor, vytvoreno FROM priloha "
                           "WHERE firma_id = %s AND smazano IS NULL ORDER BY vytvoreno DESC", (fid,)).fetchall()
    z_poptavek = conn.execute(
        "SELECT pr.id, pr.nazev, pr.druh, pr.velikost, pr.vytvoreno, p.cislo FROM priloha pr "
        "JOIN poptavka p ON p.id = pr.poptavka_id WHERE p.zakaznik_id = %s AND pr.smazano IS NULL "
        "ORDER BY pr.vytvoreno DESC LIMIT 200", (fid,)).fetchall()
    return vlastni, z_poptavek


def dokument_uloz(conn, kdo, fid, nazev, mime, obsah, druh, popis):
    import hashlib

    from . import prilohy
    firma(conn, fid)
    if druh not in DRUHY_DOKUMENTU:
        raise HTTPException(status_code=400, detail="Neplatný druh dokumentu.")
    if not obsah:
        raise HTTPException(status_code=400, detail="Soubor je prázdný.")
    if len(obsah) > MAX_DOKUMENT:
        raise HTTPException(status_code=413, detail="Soubor je větší než 25 MB.")
    nazev = (nazev or "soubor").strip()[:200]
    r = conn.execute("INSERT INTO priloha (firma_id, nazev, mime, velikost, sha256, obsah, druh, zdroj, popis, autor) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s, 'nahrano', %s, %s) RETURNING id",
                     (fid, nazev, prilohy.mime_souboru(nazev, mime), len(obsah), hashlib.sha256(obsah).hexdigest(),
                      obsah, druh, (popis or "").strip()[:500], kdo)).fetchone()
    audit.zapis(conn, kdo, "zakaznik", fid, "dokument_nahran", None, {"nazev": nazev, "druh": druh})
    from . import disk, disk_zapis
    disk.na_pozadi(disk_zapis.priloha, r["id"], conn=conn)           # do složky firmy na Google Disku
    return r["id"]


def dokument(conn, fid, did):
    r = conn.execute("SELECT * FROM priloha WHERE id = %s AND firma_id = %s AND smazano IS NULL", (did, fid)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Dokument nenalezen.")
    from .disk_zapis import nacti
    return {**r, "obsah": nacti(r["obsah"], r["disk_id"])}


def dokument_smaz(conn, kdo, fid, did):
    r = dokument(conn, fid, did)
    conn.execute("UPDATE priloha SET smazano = now(), smazal = %s WHERE id = %s", (kdo, did))
    audit.zapis(conn, kdo, "zakaznik", fid, "dokument_smazan", {"nazev": r["nazev"]}, None)


# --- ARES

def doplnit_z_ares(conn, kdo, fid):
    """Doplní název, DIČ, typ společnosti, datum založení a sídlo (když chybí) podle ARES."""
    z = firma(conn, fid)
    if not z["ico"]:
        raise HTTPException(status_code=400, detail="Firma nemá IČO.")
    try:
        a = pp.ares(z["ico"])
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    d = {}
    if a["nazev"]:
        d["nazev"] = a["nazev"]
    if a["dic"]:
        d["dic"] = a["dic"].upper()
    if a["pravni_forma"]:
        d["pravni_forma_id"] = kod_hodnoty(conn, "pravni_forma", a["pravni_forma"])
    if a["datum_vzniku"]:
        try:
            d["datum_zalozeni"] = dt.date.fromisoformat(a["datum_vzniku"][:10])
        except ValueError:
            pass
    uloz_pole(conn, kdo, fid, d, akce="ares")
    sidlo = kod_hodnoty(conn, "druh_adresy", "sidlo")
    if a["sidlo"]["mesto"] and not conn.execute("SELECT 1 FROM firma_adresa WHERE firma_id = %s AND druh_id = %s",
                                                (fid, sidlo)).fetchone():
        adresa_uloz(conn, kdo, fid, {"druh_id": sidlo, "nazev": "", "poznamka": "z ARES", **a["sidlo"]})
    return a
