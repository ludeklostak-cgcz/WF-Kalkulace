"""Zákazníci, kontaktní osoby a poptávky – datová vrstva.

Poptávka dostane číslo aplikace P-RR-NNNN hned při založení. Kód obchodního případu z Raynetu
(OWF-RR-NNNN) se doplní, jakmile OP v Raynetu existuje. Každá změna se zapíše do historie poptávky
a do auditu.
"""
import datetime as dt
import json
import re
import urllib.request

from fastapi import HTTPException

from . import audit

PRODUKTY = {
    "krov": "Krov", "pergola": "Pergola", "carport": "Carport", "postele": "Postele", "schodiste": "Schodiště",
    "dvere": "Dveře", "stoly": "Stoly a lavice", "akustika": "Akustické stěny", "rd": "Rodinný dům", "jine": "Jiné",
}
ZDROJE = {
    "formular": "Webový formulář (Tally)", "email": "E-mail", "telefon": "Telefon", "osobne": "Osobně",
    "technik": "Technik na místě", "raynet": "Převzato z Raynetu", "jine": "Jiné",
}
STAVY = {
    "nova": "Nová", "v_reseni": "V řešení", "nabidka": "Nabídka odeslána",
    "vyhrano": "Vyhráno", "prohrano": "Prohráno", "zruseno": "Zrušeno",
}
OTEVRENE = ("nova", "v_reseni", "nabidka")
POLE_POPTAVKY = {          # sloupec → popisek (pro historii změn)
    "produkt": "Produkt", "zdroj": "Zdroj", "kontakt_id": "Kontaktní osoba", "misto": "Místo realizace",
    "termin": "Požadovaný termín", "popis": "Popis od klienta", "kod_op": "Kód OP", "slozka_url": "Složka na Disku",
    "obchodnik": "Obchodník", "technik": "Technik",
}
KOD_OP = re.compile(r"^[A-Z]{2,5}-\d{2}-\d{3,5}$")


# --- ARES

def ico_platne(ico):
    """Kontrolní číslice IČO (modulo 11)."""
    if not re.fullmatch(r"\d{8}", ico or ""):
        return False
    s = sum(int(c) * w for c, w in zip(ico[:7], range(8, 1, -1)))
    return (11 - s % 11) % 10 == int(ico[7])


def ares(ico):
    """Údaje subjektu z ARES (veřejné REST API Ministerstva financí). Vrací dict, nebo vyhodí ValueError."""
    ico = (ico or "").strip().replace(" ", "")
    if not ico_platne(ico):
        raise ValueError("IČO nemá platný tvar (8 číslic s kontrolní číslicí).")
    url = f"https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/{ico}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}),
                                    timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        if not isinstance(d, dict):
            raise ValueError("neočekávaná odpověď")
        return _ares_udaje(d, ico)
    except Exception as e:  # noqa: BLE001 – výpadek i nečekaný tvar odpovědi = údaje se vyplní ručně
        raise ValueError(f"ARES neodpověděl ({e}). Údaje můžete vyplnit ručně.")


def _ares_udaje(d, ico):
    s = d.get("sidlo") or {}
    cislo = "/".join(str(x) for x in (s.get("cisloDomovni"), s.get("cisloOrientacni")) if x)
    ulice = " ".join(x for x in (s.get("nazevUlice") or s.get("nazevCastiObce") or "", cislo) if x)
    psc = str(s.get("psc") or "")
    return {"ico": d.get("ico", ico), "nazev": d.get("obchodniJmeno", ""), "dic": d.get("dic", "") or "",
            "adresa": s.get("textovaAdresa", ""), "zanikla": bool(d.get("datumZaniku")),
            "pravni_forma": PRAVNI_FORMY_ARES.get(str(d.get("pravniForma") or ""), ""),
            "datum_vzniku": d.get("datumVzniku") or "",
            "sidlo": {"ulice": ulice, "mesto": s.get("nazevObce", "") or "",
                      "psc": f"{psc[:3]} {psc[3:]}" if len(psc) == 5 else psc, "zeme": "CZ"}}


# kód právní formy ARES → kód hodnoty číselníku pravni_forma
PRAVNI_FORMY_ARES = {"112": "sro", "121": "as", "101": "osvc", "105": "osvc", "107": "osvc", "108": "osvc",
                     "111": "vos", "113": "ks", "205": "druzstvo", "701": "spolek", "706": "spolek", "117": "spolek",
                     "118": "spolek", "801": "verejna", "331": "verejna", "325": "verejna"}


# --- pomocné

def _text(v):
    return (v or "").strip()


def _email(v):
    v = _text(v).lower()
    if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
        raise HTTPException(status_code=400, detail=f"„{v}“ není platný e-mail.")
    return v or None


def _cele(v, popis):
    v = _text(str(v) if v is not None else "")
    if not v:
        return None
    if not v.isdigit():
        raise HTTPException(status_code=400, detail=f"{popis} musí být číslo.")
    return int(v)


def _serializuj(r):
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for k, v in dict(r).items()}


# --- zákazníci

def zakaznik_data(form):
    """Zkontroluje a převede údaje zákazníka z formuláře."""
    typ = _text(form.get("typ")) or "osoba"
    if typ not in ("osoba", "firma"):
        raise HTTPException(status_code=400, detail="Neplatný typ zákazníka.")
    ico = re.sub(r"\s", "", _text(form.get("ico"))) or None
    if ico and not ico_platne(ico):
        raise HTTPException(status_code=400, detail=f"IČO {ico} není platné (8 číslic s kontrolní číslicí).")
    d = {"typ": typ, "nazev": _text(form.get("nazev")), "ico": ico, "dic": _text(form.get("dic")).upper() or None,
         "adresa": _text(form.get("adresa")), "email": _email(form.get("email")), "telefon": _text(form.get("telefon")),
         "raynet_id": None, "poznamka": _text(form.get("poznamka"))}
    if not d["nazev"]:
        raise HTTPException(status_code=400, detail="Vyplňte jméno (Příjmení Jméno) nebo název firmy.")
    return d


def duplicity(conn, d, krome_id=None):
    """Existující zákazníci se stejným IČO, e-mailem nebo Raynet ID (e-mail i u kontaktních osob)."""
    podminky, arg = [], []
    if d.get("ico"):
        podminky.append("z.ico = %s")
        arg.append(d["ico"])
    if d.get("email"):
        podminky.append("z.email = %s OR EXISTS (SELECT 1 FROM kontakt k WHERE k.zakaznik_id = z.id AND k.email = %s)")
        arg += [d["email"], d["email"]]
    if d.get("raynet_id"):
        podminky.append("z.raynet_id = %s")
        arg.append(d["raynet_id"])
    if not podminky:
        return []
    sql = "SELECT * FROM zakaznik z WHERE ((" + ") OR (".join(podminky) + "))"
    if krome_id:
        sql += " AND z.id <> %s"
        arg.append(krome_id)
    return conn.execute(sql + " ORDER BY id", arg).fetchall()


def zakaznik_zaloz(conn, kdo, d, prestoze_email=False, vztahy=("zakaznik",)):
    """Založí zákazníka. Shoda IČO / Raynet ID je chyba, shoda e-mailu jen varování (prestoze_email=True ji přejde)."""
    dup = duplicity(conn, d)
    tvrde = [z for z in dup if (d["ico"] and z["ico"] == d["ico"]) or (d["raynet_id"] and z["raynet_id"] == d["raynet_id"])]
    if tvrde:
        raise HTTPException(status_code=409, detail=f"Zákazník už existuje: {tvrde[0]['nazev']} (č. {tvrde[0]['id']}).")
    if dup and not prestoze_email:
        return None, dup
    z = conn.execute(
        "INSERT INTO zakaznik (typ, nazev, ico, dic, adresa, email, telefon, raynet_id, poznamka, vytvoril) "
        "VALUES (%(typ)s, %(nazev)s, %(ico)s, %(dic)s, %(adresa)s, %(email)s, %(telefon)s, %(raynet_id)s, "
        "%(poznamka)s, %(kdo)s) RETURNING *", {**d, "kdo": kdo}).fetchone()
    audit.zapis(conn, kdo, "zakaznik", z["id"], "zalozeni", None, {k: v for k, v in d.items() if v})
    from . import firmy
    for kod in vztahy:
        firmy.pridej_vztah(conn, z["id"], kod)
    firmy.sidlo_z_textu(conn, z["id"], d.get("adresa"))
    if firmy.kod_hodnoty(conn, "vztah_firmy", "dodavatel") in {
            r["vztah_id"] for r in conn.execute("SELECT vztah_id FROM firma_vztah WHERE firma_id = %s", (z["id"],))}:
        firmy.nakupni_profil(conn, kdo, z["id"])
    return z, []


NAZEV_DOPLNIT = "– doplňte"


def zakaznik_podle_klice(conn, kdo, klic):
    """Nová poptávka: zákazník podle IČO nebo e-mailu. Nenalezený se založí automaticky (IČO s údaji z ARES).

    Vrací (zákazník | None, nově_založen, kandidáti, zpráva). Více shod e-mailu = kandidáti k výběru."""
    klic = re.sub(r"\s", "", _text(klic))
    if re.fullmatch(r"\d{6,8}", klic):
        ico = klic.zfill(8)
        if not ico_platne(ico):
            raise HTTPException(status_code=400, detail=f"IČO {ico} není platné (8 číslic s kontrolní číslicí).")
        z = conn.execute("SELECT * FROM zakaznik WHERE ico = %s", (ico,)).fetchone()
        if z:
            return z, False, [], f"Zákazník nalezen podle IČO: {z['nazev']}"
        try:
            a = ares(ico)
            d = {"typ": "firma", "nazev": a["nazev"] or f"IČO {ico} {NAZEV_DOPLNIT} název", "ico": ico,
                 "dic": (a["dic"] or "").upper() or None, "adresa": a["adresa"], "email": None, "telefon": "",
                 "raynet_id": None, "poznamka": ""}
            zprava = "Zákazník založen podle ARES" + (" – POZOR, subjekt je podle ARES zaniklý" if a["zanikla"] else "")
        except ValueError as e:
            d = {"typ": "firma", "nazev": f"IČO {ico} {NAZEV_DOPLNIT} název", "ico": ico, "dic": None, "adresa": "",
                 "email": None, "telefon": "", "raynet_id": None, "poznamka": ""}
            zprava = f"Zákazník založen bez údajů z ARES ({e})"
        z, _ = zakaznik_zaloz(conn, kdo, d, prestoze_email=True)
        return z, True, [], zprava
    if "@" in klic:
        email = _email(klic)
        dup = duplicity(conn, {"email": email})
        if len(dup) == 1:
            return dup[0], False, [], f"Zákazník nalezen podle e-mailu: {dup[0]['nazev']}"
        if len(dup) > 1:
            return None, False, dup, f"E-mail {email} má víc zákazníků – vyberte správného"
        z, _ = zakaznik_zaloz(conn, kdo, {"typ": "osoba", "nazev": email, "ico": None, "dic": None, "adresa": "",
                                          "email": email, "telefon": "", "raynet_id": None, "poznamka": ""})
        return z, True, [], "Zákazník založen podle e-mailu"
    raise HTTPException(status_code=400, detail="Zadejte IČO (8 číslic) nebo e-mail. Podle jména hledejte níže.")


def zakaznik_neuplny(z):
    """Chybí zákazníkovi údaje potřebné pro nabídku (jméno, kontakt)?"""
    return (NAZEV_DOPLNIT in (z["nazev"] or "") or (z["email"] and z["nazev"] == z["email"])
            or not (z["email"] or z["telefon"]))


def zakaznik_uprav(conn, kdo, zid, d):
    stary = conn.execute("SELECT * FROM zakaznik WHERE id = %s FOR UPDATE", (zid,)).fetchone()
    if stary is None:
        raise HTTPException(status_code=404, detail="Zákazník nenalezen.")
    tvrde = [z for z in duplicity(conn, d, krome_id=zid)
             if (d["ico"] and z["ico"] == d["ico"]) or (d["raynet_id"] and z["raynet_id"] == d["raynet_id"])]
    if tvrde:
        raise HTTPException(status_code=409, detail=f"Stejné IČO / Raynet ID má zákazník {tvrde[0]['nazev']} "
                                                    f"(č. {tvrde[0]['id']}).")
    zmeny = {k: (stary[k], v) for k, v in d.items() if stary[k] != v}
    if not zmeny:
        return
    conn.execute("UPDATE zakaznik SET " + ", ".join(f"{k} = %({k})s" for k in d) + " WHERE id = %(id)s",
                 {**d, "id": zid})
    audit.zapis(conn, kdo, "zakaznik", zid, "zmena", {k: a for k, (a, _) in zmeny.items()},
                {k: b for k, (_, b) in zmeny.items()})


def zakaznik(conn, zid):
    z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (zid,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Zákazník nenalezen.")
    return z


def zakaznici_hledej(conn, q="", limit=200):
    """Hledá podle jména/názvu, IČO, e-mailu, telefonu, kontaktních osob a čísla poptávky / kódu OP."""
    q = _text(q)
    sql = ("SELECT z.*, (SELECT count(*) FROM poptavka p WHERE p.zakaznik_id = z.id) AS poptavek, "
           "(SELECT max(p.zmeneno) FROM poptavka p WHERE p.zakaznik_id = z.id) AS posledni FROM zakaznik z ")
    if not q:
        return conn.execute(sql + "WHERE z.smazano IS NULL ORDER BY coalesce((SELECT max(p.zmeneno) FROM poptavka p WHERE p.zakaznik_id = z.id),"
                            " z.vytvoreno) DESC LIMIT %s", (limit,)).fetchall()
    vzor = f"%{q}%"
    cislice = re.sub(r"\D", "", q)
    return conn.execute(
        sql + "WHERE z.smazano IS NULL AND (z.nazev ILIKE %(v)s OR z.ico = %(q)s OR z.email ILIKE %(v)s OR z.adresa ILIKE %(v)s "
        "OR (%(c)s <> '' AND length(%(c)s) >= 6 AND regexp_replace(z.telefon, '\\D', '', 'g') LIKE '%%' || %(c)s || '%%') "
        "OR EXISTS (SELECT 1 FROM kontakt k WHERE k.zakaznik_id = z.id AND (k.jmeno ILIKE %(v)s OR k.email ILIKE %(v)s)) "
        "OR EXISTS (SELECT 1 FROM poptavka p WHERE p.zakaznik_id = z.id AND (p.cislo ILIKE %(v)s OR p.kod_op ILIKE %(v)s))) "
        "ORDER BY z.nazev LIMIT %(l)s", {"v": vzor, "q": q, "c": cislice, "l": limit}).fetchall()


# --- kontaktní osoby

def kontakt_data(form):
    d = {"jmeno": _text(form.get("jmeno")), "funkce": _text(form.get("funkce")), "email": _email(form.get("email")),
         "telefon": _text(form.get("telefon")), "raynet_id": None}
    if not d["jmeno"]:
        raise HTTPException(status_code=400, detail="Vyplňte jméno kontaktní osoby.")
    return d


def kontakt_uloz(conn, kdo, zid, d, kid=None):
    from . import firmy
    zakaznik(conn, zid)
    if kid is None:
        oid = firmy.osoba_pro_kontakt(conn, kdo, d["jmeno"], d["email"], d["telefon"], d["raynet_id"])
        hlavni = not conn.execute("SELECT 1 FROM kontakt WHERE zakaznik_id = %s", (zid,)).fetchone()
        k = conn.execute("INSERT INTO kontakt (zakaznik_id, osoba_id, jmeno, funkce, email, telefon, raynet_id, hlavni) "
                         "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                         (zid, oid, d["jmeno"], d["funkce"], d["email"], d["telefon"], d["raynet_id"],
                          hlavni)).fetchone()
        audit.zapis(conn, kdo, "kontakt", k["id"], "zalozeni", None, {**{x: y for x, y in d.items() if y},
                                                                        "zakaznik": zid})
        return k["id"]
    stary = conn.execute("SELECT * FROM kontakt WHERE id = %s AND zakaznik_id = %s", (kid, zid)).fetchone()
    if stary is None:
        raise HTTPException(status_code=404, detail="Kontaktní osoba nenalezena.")
    zmeny = {k: (stary[k], v) for k, v in d.items() if stary[k] != v}
    if zmeny:
        conn.execute("UPDATE kontakt SET " + ", ".join(f"{k} = %({k})s" for k in d) + " WHERE id = %(id)s",
                     {**d, "id": kid})
        if "jmeno" in zmeny:                          # jméno patří osobě (platí u všech jejích firem)
            conn.execute("UPDATE osoba SET jmeno = %s WHERE id = %s", (d["jmeno"], stary["osoba_id"]))
        audit.zapis(conn, kdo, "kontakt", kid, "zmena", {k: a for k, (a, _) in zmeny.items()},
                    {k: b for k, (_, b) in zmeny.items()})
    return kid


def kontakt_smaz(conn, kdo, zid, kid):
    k = conn.execute("DELETE FROM kontakt WHERE id = %s AND zakaznik_id = %s RETURNING *", (kid, zid)).fetchone()
    if k is None:
        raise HTTPException(status_code=404, detail="Kontaktní osoba nenalezena.")
    audit.zapis(conn, kdo, "kontakt", kid, "smazani", _serializuj(k), None)


def kontakty(conn, zid):
    return conn.execute("SELECT * FROM kontakt WHERE zakaznik_id = %s ORDER BY id", (zid,)).fetchall()


# --- poptávky

def dalsi_cislo(conn, rok=None):
    rok = rok or dt.date.today().year
    n = conn.execute("INSERT INTO poptavka_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = poptavka_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"P-{rok % 100:02d}-{n['posledni']:04d}"


def poptavka_data(conn, form, zid):
    produkt, zdroj = _text(form.get("produkt")), _text(form.get("zdroj"))
    if produkt not in PRODUKTY:
        raise HTTPException(status_code=400, detail="Vyberte produkt.")
    if zdroj not in ZDROJE:
        raise HTTPException(status_code=400, detail="Vyberte, odkud poptávka přišla.")
    kod = _text(form.get("kod_op")).upper() or None
    if kod and not KOD_OP.match(kod):
        raise HTTPException(status_code=400, detail=f"Kód OP „{kod}“ nemá tvar OWF-26-0054.")
    kontakt_id = _cele(form.get("kontakt_id"), "Kontaktní osoba")
    if kontakt_id and not conn.execute("SELECT 1 FROM kontakt WHERE id = %s AND zakaznik_id = %s",
                                       (kontakt_id, zid)).fetchone():
        raise HTTPException(status_code=400, detail="Kontaktní osoba nepatří k tomuto zákazníkovi.")
    slozka = _text(form.get("slozka_url")) or None
    if slozka and not slozka.startswith("https://"):
        raise HTTPException(status_code=400, detail="Odkaz na složku musí začínat https://")
    return {"produkt": produkt, "zdroj": zdroj, "kontakt_id": kontakt_id, "misto": _text(form.get("misto")),
            "termin": _text(form.get("termin")), "popis": _text(form.get("popis")), "kod_op": kod,
            "slozka_url": slozka, "obchodnik": _text(form.get("obchodnik")).lower() or None,
            "technik": _text(form.get("technik")).lower() or None}


def _kod_volny(conn, kod, krome_id=None):
    if not kod:
        return
    jina = conn.execute("SELECT cislo FROM poptavka WHERE kod_op = %s AND id <> %s", (kod, krome_id or 0)).fetchone()
    if jina:
        raise HTTPException(status_code=409, detail=f"Kód OP {kod} už má poptávka {jina['cislo']}.")


def udalost(conn, pid, kdo, druh, text):
    conn.execute("INSERT INTO poptavka_udalost (poptavka_id, kdo, druh, text) VALUES (%s, %s, %s, %s)",
                 (pid, kdo, druh, text))


def poptavka_zaloz(conn, kdo, zid, d):
    zakaznik(conn, zid)
    _kod_volny(conn, d["kod_op"])
    cislo = dalsi_cislo(conn)
    p = conn.execute(
        "INSERT INTO poptavka (cislo, zakaznik_id, kontakt_id, produkt, zdroj, misto, termin, popis, kod_op, "
        "slozka_url, obchodnik, technik, vytvoril) VALUES (%(cislo)s, %(zid)s, %(kontakt_id)s, %(produkt)s, "
        "%(zdroj)s, %(misto)s, %(termin)s, %(popis)s, %(kod_op)s, %(slozka_url)s, %(obchodnik)s, %(technik)s, "
        "%(kdo)s) RETURNING *", {**d, "cislo": cislo, "zid": zid, "kdo": kdo}).fetchone()
    udalost(conn, p["id"], kdo, "zalozeni",
            f"Poptávka založena ({PRODUKTY[d['produkt']]}, zdroj: {ZDROJE[d['zdroj']]})")
    audit.zapis(conn, kdo, "poptavka", cislo, "zalozeni", None,
                {k: v for k, v in {**d, "zakaznik": zid}.items() if v})
    return p


def poptavka(conn, cislo):
    p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Poptávka nenalezena.")
    return p


def _popis_hodnoty(conn, pole, v):
    if v in (None, ""):
        return "—"
    if pole == "produkt":
        return PRODUKTY.get(v, v)
    if pole == "zdroj":
        return ZDROJE.get(v, v)
    if pole == "kontakt_id":
        k = conn.execute("SELECT jmeno FROM kontakt WHERE id = %s", (v,)).fetchone()
        return k["jmeno"] if k else str(v)
    return str(v)


def poptavka_uprav(conn, kdo, cislo, d):
    p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s FOR UPDATE", (cislo,)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Poptávka nenalezena.")
    _kod_volny(conn, d["kod_op"], p["id"])
    zmeny = {k: (p[k], v) for k, v in d.items() if p[k] != v}
    if not zmeny:
        return False
    conn.execute("UPDATE poptavka SET " + ", ".join(f"{k} = %({k})s" for k in d) + ", zmeneno = now() "
                 "WHERE id = %(id)s", {**d, "id": p["id"]})
    text = "; ".join(f"{POLE_POPTAVKY[k]}: {_popis_hodnoty(conn, k, a)[:80]} → {_popis_hodnoty(conn, k, b)[:80]}"
                     for k, (a, b) in zmeny.items())
    udalost(conn, p["id"], kdo, "zmena", text)
    audit.zapis(conn, kdo, "poptavka", cislo, "zmena", {k: a for k, (a, _) in zmeny.items()},
                {k: b for k, (_, b) in zmeny.items()})
    if {"kod_op", "zakaznik_id"} & set(zmeny):
        from . import disk, disk_zapis
        disk.na_pozadi(disk_zapis.prejmenuj_op, p["id"], conn=conn)   # složka na Disku „Klient – kód OP“
    return True


def poptavka_stav(conn, kdo, cislo, stav, poznamka=""):
    if stav not in STAVY:
        raise HTTPException(status_code=400, detail="Neplatný stav.")
    p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s FOR UPDATE", (cislo,)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Poptávka nenalezena.")
    if p["stav"] == stav:
        return False
    conn.execute("UPDATE poptavka SET stav = %s, zmeneno = now() WHERE id = %s", (stav, p["id"]))
    text = f"Stav: {STAVY[p['stav']]} → {STAVY[stav]}" + (f" – {poznamka.strip()}" if poznamka.strip() else "")
    udalost(conn, p["id"], kdo, "stav", text)
    audit.zapis(conn, kdo, "poptavka", cislo, "zmena", {"stav": p["stav"]}, {"stav": stav})
    return True


def pocty_slozek(conn):
    r = conn.execute("SELECT count(*) FILTER (WHERE archivovano IS NULL AND smazano IS NULL) AS aktivni, "
                     "count(*) FILTER (WHERE archivovano IS NOT NULL AND smazano IS NULL) AS archiv, "
                     "count(*) FILTER (WHERE smazano IS NOT NULL) AS kos FROM poptavka").fetchone()
    return {"": r["aktivni"], "archiv": r["archiv"], "kos": r["kos"]}


# --- archiv a koš (měkké – nic se nemaže natrvalo)

def _zamkni(conn, cislo):
    p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s FOR UPDATE", (cislo,)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail=f"Poptávka {cislo} nenalezena.")
    return p


def archivuj(conn, kdo, cislo):
    p = _zamkni(conn, cislo)
    if p["archivovano"] or p["smazano"]:
        return False
    conn.execute("UPDATE poptavka SET archivovano = now(), archivoval = %s WHERE id = %s", (kdo, p["id"]))
    udalost(conn, p["id"], kdo, "stav", "Poptávka přesunuta do archivu")
    audit.zapis(conn, kdo, "poptavka", cislo, "zmena", {"archiv": False}, {"archiv": True})
    return True


def obnov_z_archivu(conn, kdo, cislo):
    p = _zamkni(conn, cislo)
    if not p["archivovano"] or p["smazano"]:
        return False
    conn.execute("UPDATE poptavka SET archivovano = NULL, archivoval = NULL, zmeneno = now() WHERE id = %s", (p["id"],))
    udalost(conn, p["id"], kdo, "stav", "Poptávka obnovena z archivu")
    audit.zapis(conn, kdo, "poptavka", cislo, "zmena", {"archiv": True}, {"archiv": False})
    return True


def smaz(conn, kdo, cislo):
    """Přesun do koše (jen administrátor) – poptávka zmizí ze všech přehledů, data zůstávají a jde ji obnovit."""
    p = _zamkni(conn, cislo)
    if p["smazano"]:
        return False
    conn.execute("UPDATE poptavka SET smazano = now(), smazal = %s WHERE id = %s", (kdo, p["id"]))
    from . import aktivity
    n = aktivity.zrus_s_poptavkou(conn, kdo, p)
    udalost(conn, p["id"], kdo, "stav", "Poptávka přesunuta do koše"
            + (f" – zrušeno otevřených úkolů a událostí: {n}" if n else ""))
    audit.zapis(conn, kdo, "poptavka", cislo, "smazani", {"kos": False}, {"kos": True})
    return True


def obnov_z_kose(conn, kdo, cislo):
    p = _zamkni(conn, cislo)
    if not p["smazano"]:
        return False
    conn.execute("UPDATE poptavka SET smazano = NULL, smazal = NULL, zmeneno = now() WHERE id = %s", (p["id"],))
    from . import aktivity
    n = aktivity.obnov_s_poptavkou(conn, kdo, p)
    udalost(conn, p["id"], kdo, "stav", "Poptávka obnovena z koše"
            + (f" – znovu otevřeno úkolů a událostí: {n}" if n else ""))
    audit.zapis(conn, kdo, "poptavka", cislo, "zmena", {"kos": True}, {"kos": False})
    return True


def prirad(conn, kdo, cislo, role, email):
    """Hromadné přiřazení obchodníka / technika."""
    p = _zamkni(conn, cislo)
    if p[role] == (email or None):
        return False
    conn.execute(f"UPDATE poptavka SET {role} = %s, zmeneno = now() WHERE id = %s", (email or None, p["id"]))
    jmeno = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS j FROM uzivatel WHERE email = %s",
                         (email,)).fetchone() if email else None
    udalost(conn, p["id"], kdo, "zmena", f"{'Obchodník' if role == 'obchodnik' else 'Technik'}: "
                                         f"{jmeno['j'] if jmeno else '—'}")
    audit.zapis(conn, kdo, "poptavka", cislo, "zmena", {role: p[role]}, {role: email or None})
    return True


def poptavka_poznamka(conn, kdo, cislo, text):
    text = _text(text)
    if not text:
        raise HTTPException(status_code=400, detail="Poznámka je prázdná.")
    p = poptavka(conn, cislo)
    udalost(conn, p["id"], kdo, "poznamka", text)
    conn.execute("UPDATE poptavka SET zmeneno = now() WHERE id = %s", (p["id"],))


def historie(conn, pid):
    return conn.execute("SELECT u.*, coalesce(nullif(z.jmeno, ''), u.kdo) AS kdo_jmeno FROM poptavka_udalost u "
                        "LEFT JOIN uzivatel z ON z.email = u.kdo WHERE u.poptavka_id = %s ORDER BY u.kdy DESC, u.id DESC",
                        (pid,)).fetchall()


SLOZKY = {"": "Aktivní", "archiv": "Archiv", "kos": "Koš"}


def poptavky_seznam(conn, q="", stav="otevrene", produkt="", osoba="", zakaznik_id=None, limit=300, raynet="",
                    slozka="", vlastnik=""):
    """vlastnik = e-mail: jen poptávky, kde je obchodníkem, technikem nebo je založil (právo „jen moje“)."""
    podminky, arg = [], {}
    if vlastnik:
        podminky.append("(p.obchodnik = %(vlastnik)s OR p.technik = %(vlastnik)s OR p.vytvoril = %(vlastnik)s)")
        arg["vlastnik"] = vlastnik
    if slozka == "archiv":
        podminky.append("p.archivovano IS NOT NULL AND p.smazano IS NULL")
    elif slozka == "kos":
        podminky.append("p.smazano IS NOT NULL")
    elif slozka == "vse":
        podminky.append("p.smazano IS NULL")
    else:
        podminky.append("p.archivovano IS NULL AND p.smazano IS NULL")
    if stav == "otevrene":
        podminky.append("p.stav = ANY(%(otevrene)s)")
        arg["otevrene"] = list(OTEVRENE)
    elif stav in STAVY:
        podminky.append("p.stav = %(stav)s")
        arg["stav"] = stav
    if produkt:
        podminky.append("p.produkt = %(produkt)s")
        arg["produkt"] = produkt
    if osoba:
        podminky.append("(p.obchodnik = %(osoba)s OR p.technik = %(osoba)s)")
        arg["osoba"] = osoba
    if zakaznik_id:
        podminky.append("p.zakaznik_id = %(zid)s")
        arg["zid"] = zakaznik_id
    q = _text(q)
    if q:
        podminky.append("(p.cislo ILIKE %(v)s OR p.kod_op ILIKE %(v)s OR z.nazev ILIKE %(v)s OR z.ico = %(q)s "
                        "OR z.email ILIKE %(v)s OR p.popis ILIKE %(v)s OR p.misto ILIKE %(v)s "
                        "OR EXISTS (SELECT 1 FROM kontakt k WHERE k.zakaznik_id = z.id "
                        "AND (k.jmeno ILIKE %(v)s OR k.email ILIKE %(v)s)))")
        arg.update(v=f"%{q}%", q=q)
    where = ("WHERE " + " AND ".join(podminky)) if podminky else ""
    arg["l"] = limit
    return conn.execute(
        "SELECT p.*, z.nazev AS zakaznik_nazev, z.typ AS zakaznik_typ, z.email AS zakaznik_email, k.jmeno AS kontakt_jmeno, "
        "coalesce(nullif(uo.jmeno, ''), p.obchodnik) AS obchodnik_jmeno, "
        "coalesce(nullif(ut.jmeno, ''), p.technik) AS technik_jmeno, "
        "kal.verze AS kalk_verze, kal.varianta AS kalk_varianta, kal.cena AS kalk_cena, kal.stav AS kalk_stav, "
        "(SELECT count(*) FROM kalkulace kk WHERE kk.poptavka_id = p.id) AS kalk_pocet "
        "FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id LEFT JOIN kontakt k ON k.id = p.kontakt_id "
        "LEFT JOIN uzivatel uo ON uo.email = p.obchodnik LEFT JOIN uzivatel ut ON ut.email = p.technik "
        "LEFT JOIN LATERAL (SELECT verze, varianta, cena, stav FROM kalkulace WHERE poptavka_id = p.id "
        "ORDER BY (stav = 'prijato') DESC, (stav = 'zamitnuto') ASC, verze DESC LIMIT 1) kal ON true "
        f"{where} ORDER BY p.zmeneno DESC LIMIT %(l)s", arg).fetchall()


def lide_s_rolemi(conn, *role):
    """Aktivní uživatelé s některou z rolí (pro výběr obchodníka / technika)."""
    return conn.execute("SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel "
                        "WHERE aktivni AND role && %s ORDER BY jmeno", (list(role),)).fetchall()
