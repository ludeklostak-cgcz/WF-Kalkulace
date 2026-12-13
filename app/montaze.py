"""Montáže a čety (krok 3e, Luděk 13. 12. 2026).

Montáž patří k zakázce (MO-26-0001). Poptávka montáže jde četám PO ŘADĚ od nejbližší k místu stavby: aplikace
spočítá vzdálenost z výchozího místa každé čety (Google Maps), pořadí jde upravit a četu vynechat. Oslovená
četa dostane e-mail a SMS s odkazem, kde montáž přijme (s datem nástupu) nebo odmítne. Lhůta na odpověď je
v pracovních dnech (pravidlo „Lhůta čety na odpověď“, výchozí 2). Odmítnutí nebo vypršení lhůty = výzva jde
další četě; když nepřijme nikdo, montáž je ve stavu „Nikdo nepřijal“ a založí úkol tomu, kdo ji poptal.

Montáž za sjednanou cenu (výkaz hodin ne). Po přijetí vznikne událost „Montáž“ v kalendáři, zahájení montáže
posune zakázku do stavu Montáž a dokončení (hlášení čety, fotky) do stavu Dokončeno.

Stavy: koncept → poptavka → potvrzeno → probiha → dokonceno; nikdo (nikdo nepřijal), zruseno.
"""
import datetime as dt
import hashlib
import os
import secrets
from decimal import Decimal, InvalidOperation
from html import escape

from fastapi import HTTPException

from . import audit

STAVY = {"koncept": "Příprava", "poptavka": "Poptávka u čet", "nikdo": "Nikdo nepřijal", "potvrzeno": "Potvrzeno",
         "probiha": "Probíhá", "dokonceno": "Dokončeno", "zruseno": "Zrušeno"}
OTEVRENE = ("koncept", "poptavka", "nikdo", "potvrzeno", "probiha")
UPRAVITELNE = ("koncept", "poptavka", "nikdo", "potvrzeno", "probiha")
STAVY_VYZVY = {"ceka": "V pořadí", "oslovena": "Oslovena – čeká na odpověď", "prijato": "Přijala",
               "odmitnuto": "Odmítla", "vyprselo": "Neodpověděla včas", "zruseno": "Zrušeno"}
BARVY = {"koncept": "sedy", "poptavka": "warn", "nikdo": "pozor", "potvrzeno": "ok", "probiha": "modra",
         "dokonceno": "ok", "zruseno": "sedy"}
MENY = ("CZK", "EUR")
MAX_FOTO = 12 * 1024 * 1024
PLATNOST_ODKAZU_DNI = 60


def zaklad_url():
    return (os.environ.get("VEREJNA_ADRESA") or "https://intranet.comfort-group.cz").rstrip("/")


def _cislo(conn):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO montaz_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = montaz_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"MO-{rok % 100:02d}-{n['posledni']:04d}"


def udalost(conn, mid, kdo, text):
    conn.execute("INSERT INTO montaz_udalost (montaz_id, kdo, text) VALUES (%s, %s, %s)", (mid, kdo, text[:1000]))


def _dec(v, nazev):
    if v is None or str(v).strip() == "":
        return None
    try:
        d = Decimal(str(v).replace(" ", "").replace("\xa0", "").replace(",", "."))
    except InvalidOperation:
        raise HTTPException(status_code=400, detail=f"{nazev}: zadejte číslo.")
    if d < 0:
        raise HTTPException(status_code=400, detail=f"{nazev}: nesmí být záporné.")
    return d


def _datum(v, nazev):
    if not v:
        return None
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{nazev}: neplatné datum.")


def _d(v):
    return f"{v.day}. {v.month}. {v.year}" if v else ""


# --- čtení ------------------------------------------------------------------------------------------------------

_SELECT = (
    "SELECT m.*, z.cislo AS zakazka_cislo, z.stav AS zakazka_stav, p.cislo AS poptavka_cislo, p.produkt, "
    "p.obchodnik, p.technik, zk.id AS zakaznik_id, zk.nazev AS zakaznik, c.kod AS ceta_kod, c.nazev AS ceta_nazev, "
    "c.email AS ceta_email, c.telefon AS ceta_telefon, c.jazyk AS ceta_jazyk, "
    "coalesce(nullif(u.jmeno, ''), m.vytvoril) AS vytvoril_jmeno, "
    "(SELECT count(*) FROM montaz_vyzva v WHERE v.montaz_id = m.id AND v.stav <> 'zruseno') AS vyzev, "
    "(SELECT v.lhuta FROM montaz_vyzva v WHERE v.montaz_id = m.id AND v.stav = 'oslovena' ORDER BY v.poradi LIMIT 1) "
    "AS lhuta, "
    "(SELECT cc.nazev FROM montaz_vyzva v JOIN zdroj cc ON cc.id = v.ceta_id WHERE v.montaz_id = m.id "
    " AND v.stav = 'oslovena' ORDER BY v.poradi LIMIT 1) AS oslovena_ceta, "
    "coalesce(m.cena_skutecna, m.cena_sjednana) AS naklad "
    "FROM montaz m JOIN zakazka z ON z.id = m.zakazka_id JOIN poptavka p ON p.id = z.poptavka_id "
    "JOIN zakaznik zk ON zk.id = p.zakaznik_id LEFT JOIN zdroj c ON c.id = m.ceta_id "
    "LEFT JOIN uzivatel u ON u.email = m.vytvoril ")


def seznam(conn, stav="", q="", ceta_id=None, zakazka_id=None, limit=500):
    podm, arg = [], []
    if zakazka_id:
        podm.append("m.zakazka_id = %s")
        arg.append(zakazka_id)
    if ceta_id:
        podm.append("m.ceta_id = %s")
        arg.append(ceta_id)
    if stav == "vse" or zakazka_id:
        pass
    elif stav in STAVY:
        podm.append("m.stav = %s")
        arg.append(stav)
    elif stav == "tyden":
        podm.append("m.stav IN ('potvrzeno', 'probiha') AND coalesce(m.potvrzeno_od, m.termin_od) <= current_date + 14")
    else:
        podm.append("m.stav = ANY(%s)")
        arg.append(list(OTEVRENE))
    if q:
        podm.append("(m.cislo ILIKE %s OR z.cislo ILIKE %s OR zk.nazev ILIKE %s OR m.misto ILIKE %s OR c.nazev ILIKE %s)")
        arg += [f"%{q}%"] * 5
    arg.append(limit)
    return conn.execute(_SELECT + (" WHERE " + " AND ".join(podm) if podm else "") +
                        " ORDER BY coalesce(m.potvrzeno_od, m.termin_od) NULLS LAST, m.id DESC LIMIT %s", arg).fetchall()


def montaz(conn, cislo, zamknout=False):
    m = conn.execute(_SELECT + "WHERE m.cislo = %s", (cislo,)).fetchone()
    if m is None:
        raise HTTPException(status_code=404, detail="Montáž nenalezena.")
    if zamknout:
        conn.execute("SELECT 1 FROM montaz WHERE id = %s FOR UPDATE", (m["id"],))
    return m


def podle_id(conn, mid):
    r = conn.execute("SELECT cislo FROM montaz WHERE id = %s", (mid,)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Montáž nenalezena.")
    return montaz(conn, r["cislo"])


def vyzvy(conn, mid):
    return conn.execute(
        "SELECT v.*, c.kod, c.nazev, c.email, c.telefon, c.vychozi_misto, c.aktivni FROM montaz_vyzva v "
        "JOIN zdroj c ON c.id = v.ceta_id WHERE v.montaz_id = %s ORDER BY v.poradi", (mid,)).fetchall()


def udalosti(conn, mid):
    return conn.execute("SELECT e.*, coalesce(nullif(u.jmeno, ''), e.kdo) AS kdo_jmeno FROM montaz_udalost e "
                        "LEFT JOIN uzivatel u ON u.email = e.kdo WHERE e.montaz_id = %s ORDER BY e.id DESC",
                        (mid,)).fetchall()


def fotky(conn, mid):
    return conn.execute("SELECT id, nazev, mime, vytvoril, vytvoreno FROM montaz_foto WHERE montaz_id = %s ORDER BY id",
                        (mid,)).fetchall()


def foto(conn, mid, fid):
    r = conn.execute("SELECT * FROM montaz_foto WHERE montaz_id = %s AND id = %s", (mid, fid)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Fotka nenalezena.")
    from .disk_zapis import nacti
    return {**r, "data": nacti(r["data"], r["disk_id"])}


def cety(conn, jen_aktivni=True):
    return conn.execute("SELECT z.*, f.nazev AS firma_nazev FROM zdroj z LEFT JOIN zakaznik f ON f.id = z.firma_id "
                        "WHERE z.druh = 'ceta'" + (" AND z.aktivni" if jen_aktivni else "") +
                        " ORDER BY z.poradi, z.nazev").fetchall()


def souhrn(conn):
    r = conn.execute(
        "SELECT count(*) FILTER (WHERE stav = 'koncept') AS koncept, "
        "count(*) FILTER (WHERE stav = 'poptavka') AS poptavka, count(*) FILTER (WHERE stav = 'nikdo') AS nikdo, "
        "count(*) FILTER (WHERE stav IN ('potvrzeno', 'probiha') AND coalesce(potvrzeno_od, termin_od) "
        " <= current_date + 14) AS tyden, count(*) FILTER (WHERE stav = 'probiha') AS probiha, "
        "count(*) FILTER (WHERE stav = 'dokonceno' AND dokonceno >= date_trunc('month', now())) AS mesic "
        "FROM montaz").fetchone()
    return r


def naklady(conn, zakazka_id):
    """Náklady na montáž zakázky po měnách (bez zrušených): skutečná cena, jinak sjednaná."""
    out = {}
    for r in conn.execute("SELECT mena, sum(coalesce(cena_skutecna, cena_sjednana)) AS c FROM montaz "
                          "WHERE zakazka_id = %s AND stav <> 'zruseno' GROUP BY mena", (zakazka_id,)).fetchall():
        if r["c"] is not None:
            out[r["mena"]] = r["c"]
    return out


# --- založení a úpravy ------------------------------------------------------------------------------------------

def predvyplnit(conn, zakazka_cislo):
    """Výchozí hodnoty nové montáže ze zakázky: místo stavby, termín expedice, dny a lidé z kalkulace."""
    from . import poptavky as pp
    z = conn.execute(
        "SELECT z.*, p.misto, p.produkt, k.vysledek, zk.nazev AS zakaznik, st.mena AS stredisko_mena FROM zakazka z "
        "JOIN poptavka p ON p.id = z.poptavka_id JOIN kalkulace k ON k.id = z.kalkulace_id "
        "JOIN zakaznik zk ON zk.id = p.zakaznik_id JOIN stredisko st ON st.id = z.stredisko_id WHERE z.cislo = %s",
        (zakazka_cislo,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    vy = (z["vysledek"] or {}).get("vystup") or {}
    dni = vy.get("montaz_dny") or None
    osob = vy.get("montaznici") or None
    try:
        dni = Decimal(str(dni)) if dni else None
        osob = int(float(osob)) if osob else None
    except (InvalidOperation, ValueError):
        dni, osob = None, None
    rozsah = f"Montáž: {pp.PRODUKTY.get(z['produkt'], z['produkt'])}"
    if vy.get("rozmery_souhrn"):
        rozsah += f" – {vy['rozmery_souhrn']}"
    return {"zakazka": z, "misto": z["misto"] or "", "termin_od": z["termin_expedice"], "termin_do": None,
            "dni": dni, "osob": osob, "rozsah": rozsah, "pokyny": "", "poznamka": "", "mena": z["stredisko_mena"],
            "cena_sjednana": None}


def _z_formulare(f):
    od, do = _datum(f.get("termin_od"), "Nástup"), _datum(f.get("termin_do"), "Dokončení")
    if od and do and do < od:
        raise HTTPException(status_code=400, detail="Dokončení je před nástupem.")
    osob = _dec(f.get("osob"), "Počet lidí")
    mena = f.get("mena") if f.get("mena") in MENY else "CZK"
    return {"misto": (f.get("misto") or "").strip()[:300], "termin_od": od, "termin_do": do,
            "dni": _dec(f.get("dni"), "Počet dní"), "osob": int(osob) if osob else None,
            "rozsah": (f.get("rozsah") or "").strip()[:3000], "pokyny": (f.get("pokyny") or "").strip()[:3000],
            "poznamka": (f.get("poznamka") or "").strip()[:3000], "mena": mena,
            "cena_sjednana": _dec(f.get("cena_sjednana"), "Sjednaná cena")}


def zaloz(conn, kdo, zakazka_cislo, f):
    z = conn.execute("SELECT id, stav FROM zakazka WHERE cislo = %s", (zakazka_cislo,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    if z["stav"] in ("uzavreno", "storno"):
        raise HTTPException(status_code=409, detail="K uzavřené nebo stornované zakázce už montáž nejde založit.")
    d = _z_formulare(f)
    if not d["misto"]:
        raise HTTPException(status_code=400, detail="Vyplňte místo montáže (adresu stavby).")
    cislo = _cislo(conn)
    m = conn.execute(f"INSERT INTO montaz (cislo, zakazka_id, vytvoril, {', '.join(d)}) VALUES (%s, %s, %s, "
                     f"{', '.join(['%s'] * len(d))}) RETURNING id", [cislo, z["id"], kdo, *d.values()]).fetchone()
    udalost(conn, m["id"], kdo, "Montáž založena")
    conn.execute("INSERT INTO zakazka_udalost (zakazka_id, kdo, druh, text) VALUES (%s, %s, 'montaz', %s)",
                 (z["id"], kdo, f"Založena montáž {cislo}"))
    audit.zapis(conn, kdo, "montaz", cislo, "zalozeni", None, {k: str(v) for k, v in d.items() if v not in (None, "")})
    return cislo


def uloz(conn, kdo, cislo, f):
    m = montaz(conn, cislo, zamknout=True)
    if m["stav"] not in UPRAVITELNE:
        raise HTTPException(status_code=409, detail="Dokončenou nebo zrušenou montáž už nejde upravit.")
    d = _z_formulare(f)
    if not d["misto"]:
        raise HTTPException(status_code=400, detail="Vyplňte místo montáže (adresu stavby).")
    zmeny = {k: v for k, v in d.items() if m[k] != v}
    if not zmeny:
        return False
    conn.execute(f"UPDATE montaz SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                 [*zmeny.values(), m["id"]])
    audit.zapis(conn, kdo, "montaz", cislo, "zmena", {k: str(m[k]) for k in zmeny}, {k: str(v) for k, v in zmeny.items()})
    if {"termin_od", "termin_do", "misto"} & set(zmeny):
        _kalendar(conn, kdo, montaz(conn, cislo))
    return True


# --- pořadí čet a výzvy -----------------------------------------------------------------------------------------

def navrh_poradi(conn, m):
    """Aktivní čety s kontaktem, které ještě nebyly osloveny, seřazené podle vzdálenosti od stavby.

    → [{ceta, km}] – bez mapy (nebo bez výchozího místa) jdou na konec podle pořadí v číselníku."""
    from . import mapy
    jiz = {r["ceta_id"] for r in conn.execute("SELECT ceta_id FROM montaz_vyzva WHERE montaz_id = %s AND stav <> 'zruseno'",
                                              (m["id"],)).fetchall()}
    kandidati = [c for c in cety(conn) if c["id"] not in jiz]
    km = mapy.vzdalenosti(m["misto"], [c["vychozi_misto"] for c in kandidati])
    radky = [{"ceta": c, "km": k, "kontakt": bool(c["email"] or c["telefon"])} for c, k in zip(kandidati, km)]
    radky.sort(key=lambda r: (not r["kontakt"], r["km"] is None, r["km"] or 0, r["ceta"]["poradi"], r["ceta"]["nazev"]))
    return radky


def lhuta(od, pracovnich_dnu, zeme="CZ"):
    """Konec lhůty: stejný čas po N pracovních dnech (víkendy a státní svátky země se nepočítají)."""
    from .pravidla import _pracovni
    den, zbyva = od, int(pracovnich_dnu)
    while zbyva > 0:
        den += dt.timedelta(days=1)
        if _pracovni(den.date() if isinstance(den, dt.datetime) else den, zeme):
            zbyva -= 1
    return den


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def vyzva_podle_tokenu(conn, token):
    v = conn.execute("SELECT v.*, c.nazev AS ceta_nazev, c.jazyk AS ceta_jazyk FROM montaz_vyzva v "
                     "JOIN zdroj c ON c.id = v.ceta_id WHERE v.token = %s", (_hash(token or ""),)).fetchone()
    if v is None or (v["odeslano"] and v["odeslano"] < dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=PLATNOST_ODKAZU_DNI)):
        return None
    return v


def spust(conn, kdo, cislo, ceta_ids, km=None, zaklad=None):
    """Založí výzvy pro vybrané čety v daném pořadí (za případné dosavadní) a osloví první, pokud nikdo
    zrovna nečeká na odpověď. Vrací počet přidaných čet."""
    m = montaz(conn, cislo, zamknout=True)
    if m["stav"] not in ("koncept", "poptavka", "nikdo"):
        raise HTTPException(status_code=409, detail="Poptávat jde jen montáž v přípravě nebo bez přijaté čety.")
    if not m["misto"]:
        raise HTTPException(status_code=400, detail="Doplňte místo montáže.")
    km = km or {}
    jiz = {r["ceta_id"]: r for r in conn.execute("SELECT * FROM montaz_vyzva WHERE montaz_id = %s", (m["id"],)).fetchall()}
    posledni = max([r["poradi"] for r in jiz.values()] or [0])
    pridano = 0
    for cid in ceta_ids:
        c = conn.execute("SELECT * FROM zdroj WHERE id = %s AND druh = 'ceta' AND aktivni", (cid,)).fetchone()
        if c is None or not (c["email"] or c["telefon"]):
            continue
        posledni += 1
        if cid in jiz:
            if jiz[cid]["stav"] not in ("zruseno",):
                continue
            conn.execute("UPDATE montaz_vyzva SET stav = 'ceka', poradi = %s, km = %s, odeslano = NULL, lhuta = NULL, "
                         "odpoved = NULL, nastup = NULL, duvod = '', token = NULL, kanaly = '' WHERE id = %s",
                         (posledni, km.get(cid), jiz[cid]["id"]))
        else:
            conn.execute("INSERT INTO montaz_vyzva (montaz_id, ceta_id, poradi, km) VALUES (%s, %s, %s, %s)",
                         (m["id"], cid, posledni, km.get(cid)))
        pridano += 1
    if not pridano:
        raise HTTPException(status_code=400, detail="Vyberte aspoň jednu aktivní četu s e-mailem nebo telefonem.")
    if m["stav"] != "poptavka":
        conn.execute("UPDATE montaz SET stav = 'poptavka', zmeneno = now() WHERE id = %s", (m["id"],))
    udalost(conn, m["id"], kdo, f"Poptávka montáže: přidáno {pridano} čet do pořadí")
    audit.zapis(conn, kdo, "montaz", cislo, "zmena", {"stav": m["stav"]}, {"stav": "poptavka", "cet": pridano})
    _dalsi(conn, kdo, m["id"], zaklad)
    return pridano


def _dalsi(conn, kdo, mid, zaklad=None):
    """Osloví další četu v pořadí, pokud žádná nečeká na odpověď. Když už nikdo nezbývá → stav „nikdo“."""
    if conn.execute("SELECT 1 FROM montaz_vyzva WHERE montaz_id = %s AND stav = 'oslovena'", (mid,)).fetchone():
        return None
    while True:
        v = conn.execute("SELECT v.*, c.email, c.telefon, c.aktivni FROM montaz_vyzva v JOIN zdroj c ON c.id = v.ceta_id "
                         "WHERE v.montaz_id = %s AND v.stav = 'ceka' ORDER BY v.poradi LIMIT 1 FOR UPDATE OF v",
                         (mid,)).fetchone()
        if v is None:
            m = podle_id(conn, mid)
            if m["stav"] == "poptavka":
                conn.execute("UPDATE montaz SET stav = 'nikdo', zmeneno = now() WHERE id = %s", (mid,))
                udalost(conn, mid, "system", "Žádná z oslovených čet montáž nepřijala")
                _ukol_nikdo(conn, m)
            return None
        if not v["aktivni"] or not (v["email"] or v["telefon"]):
            conn.execute("UPDATE montaz_vyzva SET stav = 'zruseno', duvod = 'četa vyřazena nebo bez kontaktu' WHERE id = %s",
                         (v["id"],))
            continue
        _oslov(conn, kdo, v["id"], zaklad)
        return v["id"]


def _oslov(conn, kdo, vid, zaklad=None):
    from . import brany, pravidla, sms
    v = conn.execute("SELECT v.*, c.nazev AS ceta_nazev, c.email, c.telefon, c.jazyk FROM montaz_vyzva v "
                     "JOIN zdroj c ON c.id = v.ceta_id WHERE v.id = %s", (vid,)).fetchone()
    m = podle_id(conn, v["montaz_id"])
    token = secrets.token_urlsafe(24)
    ted = dt.datetime.now(pravidla.PRAHA)
    zeme = pravidla.zeme_z_telefonu(v["telefon"]) or "CZ"
    konec = lhuta(ted, pravidla.hodnota("ceta_odpoved", "pracovnich_dnu") or 2, zeme)
    odkaz = f"{(zaklad or zaklad_url()).rstrip('/')}/portal/v/{token}"
    jaz = v["jazyk"] if v["jazyk"] in TEXTY else "cs"
    t = TEXTY[jaz]
    hodnoty = {"cislo": m["cislo"], "misto": m["misto"], "termin": _termin(m, jaz), "lhuta": konec.strftime("%-d. %-m. %Y %H:%M"),
               "odkaz": odkaz, "ceta": v["ceta_nazev"], "rozsah": m["rozsah"] or "",
               "cena": (f"{m['cena_sjednana']:,.0f} {m['mena']}".replace(",", " ") if m["cena_sjednana"] is not None else t["dohodou"])}
    kanaly = []
    if v["email"] and brany.graph_zapnuto():
        try:
            html = t["email_html"].format(**{k: escape(str(x)) for k, x in hodnoty.items()})
            brany.email_odesli(brany.sestav_email(v["email"], t["email_predmet"].format(**hodnoty), html,
                                                  t["email_text"].format(**hodnoty), "WOOD FORTE – montáže"))
            conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'montaz')",
                         (v["email"], t["email_predmet"].format(**hodnoty)))
            kanaly.append("e-mail")
        except brany.ChybaBrany as e:
            kanaly.append(f"e-mail chyba: {str(e)[:120]}")
    if v["telefon"] and sms.telefon(v["telefon"]):
        try:
            sms.zarad(conn, kdo or "system", v["telefon"], t["sms"].format(**hodnoty), ucel="provozni", podepsat=False)
            kanaly.append("SMS")
        except HTTPException as e:
            kanaly.append(f"SMS chyba: {e.detail}")
    conn.execute("UPDATE montaz_vyzva SET stav = 'oslovena', odeslano = now(), lhuta = %s, token = %s, kanaly = %s "
                 "WHERE id = %s", (konec, _hash(token), ", ".join(kanaly) or "bez odeslání (brány vypnuté)", vid))
    udalost(conn, m["id"], kdo or "system", f"Oslovena četa {v['ceta_nazev']} ({', '.join(kanaly) or 'bez odeslání'}), "
                                            f"odpověď do {konec.strftime('%-d. %-m. %Y %H:%M')}")
    return token


def _termin(m, jaz="cs"):
    od = m["termin_od"]
    if not od:
        return TEXTY[jaz]["dohodou"]
    return _d(od) + (f" – {_d(m['termin_do'])}" if m["termin_do"] else "") + \
        (f" ({m['dni']:g} {TEXTY[jaz]['dni']})" if m["dni"] else "")


def odpovez(conn, vid, prijmout, nastup=None, duvod="", kdo=None, zaklad=None):
    """Odpověď čety (odkaz ze zprávy nebo portál). Přijetí: montáž potvrzena, ostatní výzvy zrušeny."""
    v = conn.execute("SELECT v.*, c.nazev AS ceta_nazev FROM montaz_vyzva v JOIN zdroj c ON c.id = v.ceta_id "
                     "WHERE v.id = %s FOR UPDATE OF v", (vid,)).fetchone()
    if v is None:
        raise HTTPException(status_code=404, detail="Výzva nenalezena.")
    m = podle_id(conn, v["montaz_id"])
    kdo = kdo or f"četa {v['ceta_nazev']}"
    if v["stav"] != "oslovena" or m["stav"] != "poptavka":
        raise HTTPException(status_code=409, detail="Na tuto výzvu už nejde odpovědět (lhůta vypršela, montáž převzala "
                                                    "jiná četa nebo byla zrušena).")
    duvod = (duvod or "").strip()[:1000]
    if not prijmout:
        conn.execute("UPDATE montaz_vyzva SET stav = 'odmitnuto', odpoved = now(), duvod = %s WHERE id = %s", (duvod, vid))
        udalost(conn, m["id"], kdo, f"Četa {v['ceta_nazev']} montáž odmítla" + (f": {duvod}" if duvod else ""))
        _dalsi(conn, kdo, m["id"], zaklad)
        return "odmitnuto"
    nastup = _datum(nastup, "Nástup") or m["termin_od"]
    if nastup and nastup < dt.date.today():
        raise HTTPException(status_code=400, detail="Datum nástupu je v minulosti.")
    conn.execute("UPDATE montaz_vyzva SET stav = 'prijato', odpoved = now(), nastup = %s, duvod = %s WHERE id = %s",
                 (nastup, duvod, vid))
    conn.execute("UPDATE montaz_vyzva SET stav = 'zruseno' WHERE montaz_id = %s AND stav IN ('ceka', 'oslovena') "
                 "AND id <> %s", (m["id"], vid))
    conn.execute("UPDATE montaz SET stav = 'potvrzeno', ceta_id = %s, potvrzeno_od = %s, zmeneno = now() WHERE id = %s",
                 (v["ceta_id"], nastup, m["id"]))
    udalost(conn, m["id"], kdo, f"Četa {v['ceta_nazev']} montáž PŘIJALA" + (f", nástup {_d(nastup)}" if nastup else "")
            + (f" – {duvod}" if duvod else ""))
    audit.zapis(conn, kdo, "montaz", m["cislo"], "zmena", {"stav": "poptavka"}, {"stav": "potvrzeno", "ceta": v["ceta_nazev"]})
    m = podle_id(conn, m["id"])
    _kalendar(conn, kdo, m)
    _oznam(conn, m, f"Montáž {m['cislo']} přijala četa {v['ceta_nazev']}",
           f"Četa {v['ceta_nazev']} přijala montáž {m['cislo']} (zakázka {m['zakazka_cislo']}, {m['zakaznik']})"
           + (f", nástup {_d(nastup)}" if nastup else "") + (f". Poznámka čety: {duvod}" if duvod else "."))
    return "prijato"


def zpracuj_lhuty(conn, ted=None):
    """Výzvy po lhůtě → „neodpověděla včas“ a výzva jde další četě. Volá fronta (plánovač každých 5 minut)."""
    n = 0
    for v in conn.execute("SELECT v.id, v.montaz_id, c.nazev FROM montaz_vyzva v JOIN zdroj c ON c.id = v.ceta_id "
                          "JOIN montaz m ON m.id = v.montaz_id WHERE v.stav = 'oslovena' AND v.lhuta < %s "
                          "AND m.stav = 'poptavka' ORDER BY v.lhuta LIMIT 50",
                          (ted or dt.datetime.now(dt.timezone.utc),)).fetchall():
        conn.execute("UPDATE montaz_vyzva SET stav = 'vyprselo', odpoved = now() WHERE id = %s", (v["id"],))
        udalost(conn, v["montaz_id"], "system", f"Četa {v['nazev']} neodpověděla ve lhůtě")
        _dalsi(conn, "system", v["montaz_id"])
        n += 1
    return n


def zrus_poptavku(conn, kdo, cislo):
    """Zastaví poptávku (nevyřízené výzvy zruší) a vrátí montáž do přípravy."""
    m = montaz(conn, cislo, zamknout=True)
    if m["stav"] not in ("poptavka", "nikdo"):
        raise HTTPException(status_code=409, detail="Montáž není v poptávce.")
    n = conn.execute("UPDATE montaz_vyzva SET stav = 'zruseno' WHERE montaz_id = %s AND stav IN ('ceka', 'oslovena')",
                     (m["id"],)).rowcount
    conn.execute("UPDATE montaz SET stav = 'koncept', zmeneno = now() WHERE id = %s", (m["id"],))
    udalost(conn, m["id"], kdo, f"Poptávka zastavena ({n} nevyřízených výzev zrušeno)")


def prirad(conn, kdo, cislo, ceta_id, nastup=None):
    """Četa domluvená napřímo (telefonem): přiřadí ji bez poptávky, nevyřízené výzvy zruší."""
    m = montaz(conn, cislo, zamknout=True)
    if m["stav"] not in ("koncept", "poptavka", "nikdo", "potvrzeno"):
        raise HTTPException(status_code=409, detail="Četu jde přiřadit jen před zahájením montáže.")
    c = conn.execute("SELECT * FROM zdroj WHERE id = %s AND druh = 'ceta'", (ceta_id,)).fetchone()
    if c is None:
        raise HTTPException(status_code=400, detail="Vyberte četu.")
    nastup = _datum(nastup, "Nástup") or m["potvrzeno_od"] or m["termin_od"]
    conn.execute("UPDATE montaz_vyzva SET stav = 'zruseno' WHERE montaz_id = %s AND stav IN ('ceka', 'oslovena')", (m["id"],))
    conn.execute("UPDATE montaz SET stav = 'potvrzeno', ceta_id = %s, potvrzeno_od = %s, zmeneno = now() WHERE id = %s",
                 (c["id"], nastup, m["id"]))
    udalost(conn, m["id"], kdo, f"Přiřazena četa {c['nazev']} (domluveno napřímo)" + (f", nástup {_d(nastup)}" if nastup else ""))
    audit.zapis(conn, kdo, "montaz", cislo, "zmena", {"ceta": m["ceta_nazev"]}, {"ceta": c["nazev"], "nastup": str(nastup)})
    _kalendar(conn, kdo, montaz(conn, cislo))


def zmen_stav(conn, kdo, cislo, novy, f=None):
    """Zahájení (probiha), dokončení (dokonceno, s hlášením a skutečnou cenou), zrušení, obnovení do přípravy."""
    f = f or {}
    m = montaz(conn, cislo, zamknout=True)
    povolene = {"probiha": ("potvrzeno",), "dokonceno": ("potvrzeno", "probiha"), "potvrzeno": ("probiha",),
                "zruseno": OTEVRENE, "koncept": ("zruseno", "nikdo")}
    if novy not in povolene or m["stav"] not in povolene[novy]:
        raise HTTPException(status_code=409, detail=f"Ze stavu „{STAVY[m['stav']]}“ to nejde.")
    sady = {"stav": novy}
    text = f"Stav: {STAVY[m['stav']]} → {STAVY[novy]}"
    if novy == "probiha":
        sady["zahajeno"] = dt.datetime.now(dt.timezone.utc)
    elif novy == "potvrzeno":
        sady["zahajeno"] = None
    elif novy == "dokonceno":
        sady["dokonceno"] = dt.datetime.now(dt.timezone.utc)
        sady["zahajeno"] = m["zahajeno"] or sady["dokonceno"]
        hlaseni = (f.get("hlaseni") or "").strip()[:3000]
        if hlaseni:
            sady["hlaseni"] = hlaseni
            text += f" – {hlaseni}"
        if "cena_skutecna" in f:
            sady["cena_skutecna"] = _dec(f.get("cena_skutecna"), "Skutečná cena")
    elif novy == "zruseno":
        conn.execute("UPDATE montaz_vyzva SET stav = 'zruseno' WHERE montaz_id = %s AND stav IN ('ceka', 'oslovena')",
                     (m["id"],))
        duvod = (f.get("duvod") or "").strip()[:500]
        if duvod:
            text += f" – {duvod}"
    elif novy == "koncept":
        sady["ceta_id"] = None
        sady["potvrzeno_od"] = None
    conn.execute(f"UPDATE montaz SET {', '.join(k + ' = %s' for k in sady)}, zmeneno = now() WHERE id = %s",
                 [*sady.values(), m["id"]])
    udalost(conn, m["id"], kdo, text)
    audit.zapis(conn, kdo, "montaz", cislo, "zmena", {"stav": m["stav"]}, {k: str(v) for k, v in sady.items()})
    m2 = montaz(conn, cislo)
    if novy == "probiha":
        _zakazka_stav(conn, kdo, m2, "montaz", ("priprava", "ve_fronte", "ve_vyrobe", "expedovano", "prevzato"))
    elif novy == "dokonceno":
        _zakazka_stav(conn, kdo, m2, "dokonceno", ("montaz", "expedovano", "prevzato"))
        _oznam(conn, m2, f"Montáž {cislo} dokončena", f"Montáž {cislo} (zakázka {m2['zakazka_cislo']}, {m2['zakaznik']}) "
               f"je dokončena{' (četa ' + m2['ceta_nazev'] + ')' if m2['ceta_nazev'] else ''}."
               + (f" Hlášení: {m2['hlaseni']}" if m2["hlaseni"] else ""))
    if novy in ("zruseno", "koncept", "dokonceno") or novy == "potvrzeno":
        _kalendar(conn, kdo, m2)
    return m2


def _zakazka_stav(conn, kdo, m, novy, z_kterych):
    from . import zakazky as zk
    if m["zakazka_stav"] not in z_kterych:
        return
    try:
        with conn.transaction():
            zk.zmen_stav(conn, kdo, m["zakazka_cislo"], novy, f"montáž {m['cislo']}")
    except HTTPException:
        pass                                             # brána zálohy apod. – stav zakázky zůstane, montáž běží dál


# --- fotky ------------------------------------------------------------------------------------------------------

def pridej_fotky(conn, kdo, cislo, soubory):
    m = montaz(conn, cislo, zamknout=True)
    if m["stav"] == "zruseno":
        raise HTTPException(status_code=409, detail="Ke zrušené montáži nejde nahrávat.")
    n = 0
    for nazev, mime, data in soubory:
        if not data:
            continue
        if not (mime or "").startswith("image/"):
            raise HTTPException(status_code=400, detail="Nahrávat jde jen fotky.")
        if len(data) > MAX_FOTO:
            raise HTTPException(status_code=400, detail="Fotka je větší než 12 MB.")
        fid = conn.execute("INSERT INTO montaz_foto (montaz_id, data, mime, nazev, vytvoril) VALUES (%s, %s, %s, %s, %s) "
                           "RETURNING id", (m["id"], data, mime, (nazev or "foto.jpg")[:200], kdo)).fetchone()["id"]
        from . import disk, disk_zapis
        disk.na_pozadi(disk_zapis.montaz_foto, fid, conn=conn)
        n += 1
    if n:
        udalost(conn, m["id"], kdo, f"Nahráno fotek: {n}")
    return n


def smaz_fotku(conn, kdo, cislo, fid):
    m = montaz(conn, cislo)
    if conn.execute("DELETE FROM montaz_foto WHERE id = %s AND montaz_id = %s", (fid, m["id"])).rowcount:
        udalost(conn, m["id"], kdo, "Smazána fotka")


# --- kalendář, úkoly, oznámení ----------------------------------------------------------------------------------

def _kalendar(conn, kdo, m):
    """Událost „Montáž“ v kalendáři: po přijetí / přiřazení čety; zrušení montáže ji zruší."""
    from . import aktivity
    from .pravidla import PRAHA
    od = m["potvrzeno_od"] or m["termin_od"]
    aktivni = m["stav"] in ("potvrzeno", "probiha") and od
    if not aktivni:
        if m["aktivita_id"] and m["stav"] == "zruseno":
            conn.execute("UPDATE aktivita SET stav = 'zruseno', zmeneno = now() WHERE id = %s AND stav = 'otevreno'",
                         (m["aktivita_id"],))
        elif m["aktivita_id"] and m["stav"] == "dokonceno":
            conn.execute("UPDATE aktivita SET stav = 'hotovo', hotovo_kdy = now(), hotovo_kdo = %s, zmeneno = now() "
                         "WHERE id = %s AND stav = 'otevreno'", (kdo, m["aktivita_id"]))
        return
    do = m["termin_do"]
    if not do and m["dni"]:
        do, zbyva = od, int(max(1, round(float(m["dni"])))) - 1
        while zbyva > 0:
            do += dt.timedelta(days=1)
            if do.weekday() < 5:
                zbyva -= 1
    do = do if do and do >= od else od
    typ = conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = 'typ_udalosti' AND kod = 'montaz'").fetchone()
    resitel = m["vytvoril"] if conn.execute("SELECT 1 FROM uzivatel WHERE email = %s AND aktivni", (m["vytvoril"],)).fetchone() \
        else (m["obchodnik"] or m["vytvoril"])
    d = {"druh": "udalost", "typ_id": typ["id"] if typ else None,
         "nazev": f"Montáž {m['cislo']} – {m['zakaznik']}" + (f" ({m['ceta_nazev']})" if m["ceta_nazev"] else ""),
         "popis": (m["rozsah"] or "")[:2000], "zacatek": dt.datetime.combine(od, dt.time(0, 0), PRAHA),
         "konec": dt.datetime.combine(do, dt.time(23, 59), PRAHA), "cely_den": True, "misto": m["misto"][:300],
         "zakazka_id": m["zakazka_id"], "firma_id": m["zakaznik_id"]}
    if m["aktivita_id"] and conn.execute("SELECT 1 FROM aktivita WHERE id = %s", (m["aktivita_id"],)).fetchone():
        d["stav"] = "otevreno"
        aktivity.uprav(conn, kdo if "@" in (kdo or "") else m["vytvoril"], m["aktivita_id"], d)
    else:
        d["resitel"] = resitel
        aid = aktivity.zaloz(conn, kdo if "@" in (kdo or "") else m["vytvoril"],
                             {**d, "_vazby": [("zakazka", m["zakazka_id"], m["zakazka_cislo"])]})
        conn.execute("UPDATE montaz SET aktivita_id = %s WHERE id = %s", (aid, m["id"]))


def _ukol_nikdo(conn, m):
    from . import aktivity
    resitel = m["vytvoril"] if conn.execute("SELECT 1 FROM uzivatel WHERE email = %s AND aktivni",
                                            (m["vytvoril"],)).fetchone() else m["obchodnik"]
    if not resitel:
        return
    aktivity.zaloz(conn, "system", {
        "druh": "ukol", "nazev": f"Montáž {m['cislo']} – žádná četa nepřijala, zajistit montáž",
        "popis": f"Zakázka {m['zakazka_cislo']} ({m['zakaznik']}), místo {m['misto']}. Oslovte další četu nebo "
                 "domluvte montáž napřímo a četu přiřaďte.",
        "resitel": resitel, "zacatek": dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1), "priorita": "vysoka",
        "zakazka_id": m["zakazka_id"], "firma_id": m["zakaznik_id"],
        "_vazby": [("zakazka", m["zakazka_id"], m["zakazka_cislo"])]})
    _oznam(conn, m, f"Montáž {m['cislo']}: žádná četa nepřijala",
           f"Žádná z oslovených čet nepřijala montáž {m['cislo']} (zakázka {m['zakazka_cislo']}, {m['zakaznik']}). "
           "Založen úkol – oslovte další četu nebo ji přiřaďte napřímo.")


def _oznam(conn, m, predmet, text):
    """E-mail tomu, kdo montáž založil, a obchodníkovi zakázky (bez brány se nic neposílá)."""
    from . import brany
    if not brany.graph_zapnuto():
        return
    komu = {e for e in (m["vytvoril"], m["obchodnik"]) if e and "@" in e}
    odkaz = f"{zaklad_url()}/montaze/{m['cislo']}"
    for adresa in komu:
        try:
            brany.email_odesli(brany.sestav_email(adresa, predmet, f"<p>{escape(text)}</p><p><a href=\"{odkaz}\">{odkaz}</a></p>",
                                                  f"{text}\n\n{odkaz}", "WOOD FORTE ERP"))
            conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'montaz')", (adresa, predmet))
        except brany.ChybaBrany as e:
            conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel, chyba) VALUES (%s, %s, 'montaz', %s)",
                         (adresa, predmet, str(e)[:500]))


# --- texty zpráv četám (čeština / slovenština podle jazyka čety) ------------------------------------------------

TEXTY = {
    "cs": {
        "dohodou": "dohodou", "dni": "dní",
        "sms": "WOOD FORTE: poptávka montáže {cislo}, {misto}, termín {termin}. Přijměte nebo odmítněte do {lhuta}: {odkaz}",
        "email_predmet": "Poptávka montáže {cislo} – {misto}",
        "email_text": ("Dobrý den,\n\nposíláme poptávku montáže {cislo}.\n\nMísto: {misto}\nTermín: {termin}\n"
                       "Cena za montáž bez DPH: {cena}\nRozsah: {rozsah}\n\nPřijměte ji nebo odmítněte do {lhuta}:\n{odkaz}\n\n"
                       "Když neodpovíte včas, nabídneme montáž další četě.\n\nDěkujeme, WOOD FORTE"),
        "email_html": ("<p>Dobrý den,</p><p>posíláme poptávku montáže <strong>{cislo}</strong>.</p>"
                       "<table cellpadding=\"4\"><tr><td>Místo</td><td><strong>{misto}</strong></td></tr>"
                       "<tr><td>Termín</td><td>{termin}</td></tr><tr><td>Cena za montáž bez DPH</td><td>{cena}</td></tr>"
                       "<tr><td>Rozsah</td><td>{rozsah}</td></tr></table>"
                       "<p><a href=\"{odkaz}\" style=\"display:inline-block;padding:10px 18px;background:#1f5fa8;color:#fff;"
                       "border-radius:6px;text-decoration:none\">Přijmout nebo odmítnout</a></p>"
                       "<p>Odpovězte prosím do <strong>{lhuta}</strong>. Když neodpovíte včas, nabídneme montáž další četě.</p>"
                       "<p>Děkujeme, WOOD FORTE</p>"),
    },
    "sk": {
        "dohodou": "dohodou", "dni": "dní",
        "sms": "WOOD FORTE: dopyt na montáž {cislo}, {misto}, termín {termin}. Prijmite alebo odmietnite do {lhuta}: {odkaz}",
        "email_predmet": "Dopyt na montáž {cislo} – {misto}",
        "email_text": ("Dobrý deň,\n\nposielame dopyt na montáž {cislo}.\n\nMiesto: {misto}\nTermín: {termin}\n"
                       "Cena za montáž bez DPH: {cena}\nRozsah: {rozsah}\n\nPrijmite ho alebo odmietnite do {lhuta}:\n{odkaz}\n\n"
                       "Ak neodpoviete včas, ponúkneme montáž ďalšej partii.\n\nĎakujeme, WOOD FORTE"),
        "email_html": ("<p>Dobrý deň,</p><p>posielame dopyt na montáž <strong>{cislo}</strong>.</p>"
                       "<table cellpadding=\"4\"><tr><td>Miesto</td><td><strong>{misto}</strong></td></tr>"
                       "<tr><td>Termín</td><td>{termin}</td></tr><tr><td>Cena za montáž bez DPH</td><td>{cena}</td></tr>"
                       "<tr><td>Rozsah</td><td>{rozsah}</td></tr></table>"
                       "<p><a href=\"{odkaz}\" style=\"display:inline-block;padding:10px 18px;background:#1f5fa8;color:#fff;"
                       "border-radius:6px;text-decoration:none\">Prijať alebo odmietnuť</a></p>"
                       "<p>Odpovedzte prosím do <strong>{lhuta}</strong>. Ak neodpoviete včas, ponúkneme montáž ďalšej partii.</p>"
                       "<p>Ďakujeme, WOOD FORTE</p>"),
    },
}
