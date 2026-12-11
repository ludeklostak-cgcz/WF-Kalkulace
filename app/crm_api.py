"""API pro Make (x-wfk-token) místo Raynetu: klient (najít nebo založit) a úkol.

POST /api/crm/klient  {nazev | jmeno+prijmeni, ico, email, telefon, adresa, web, vztah (zakaznik|b2b|…), osoba_jmeno,
                       osoba_email, osoba_telefon, osoba_funkce, poznamka, kredit_poznamka, splatnost_dni}
                      → {firma_id, nova}
POST /api/crm/ukol    {nazev, popis, resitel (e-mail | „resitel_poptavek“ | „obchodnik“ | „planovac“), termin
                       (YYYY-MM-DD[ HH:MM], prázdné = příští pracovní den 9:00), priorita (nizka|normalni|vysoka),
                       firma_id | ico | email | kod_op | zakazka | poptavka} → {ukol_id}
"""
import datetime as dt
import html
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import aktivity, audit, firmy

KDO = "make"
PRAHA = ZoneInfo("Europe/Prague")


def _t(d, k, n=500):
    return str(d.get(k) or "").strip()[:n]


def _email(v):
    v = (v or "").strip().lower()
    return v if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v) else None


def najdi_klienta(conn, ico=None, email=None, telefon=None):
    if ico:
        r = conn.execute("SELECT id FROM zakaznik WHERE ico = %s AND smazano IS NULL ORDER BY id LIMIT 1", (ico,)).fetchone()
        if r:
            return r["id"]
    if email:
        r = conn.execute("SELECT id FROM zakaznik WHERE email = %s AND smazano IS NULL ORDER BY id LIMIT 1", (email,)).fetchone() \
            or conn.execute("SELECT zakaznik_id AS id FROM kontakt WHERE email = %s ORDER BY id LIMIT 1", (email,)).fetchone()
        if r:
            return r["id"]
    cisla = re.sub(r"\D", "", telefon or "")[-9:]
    if len(cisla) == 9:
        r = conn.execute("SELECT id FROM zakaznik WHERE right(regexp_replace(telefon, '\\D', '', 'g'), 9) = %s "
                         "AND smazano IS NULL ORDER BY id LIMIT 1", (cisla,)).fetchone()
        if r:
            return r["id"]
    return None


def klient(conn, d):
    ico = re.sub(r"\D", "", _t(d, "ico", 20))
    ico = ico if len(ico) == 8 else None
    email, telefon = _email(_t(d, "email", 200)), _t(d, "telefon", 50)
    nazev = _t(d, "nazev", 300) or " ".join(x for x in (_t(d, "prijmeni", 150), _t(d, "jmeno", 150)) if x)
    fid = najdi_klienta(conn, ico, email, telefon)
    nova = fid is None
    if nova and not nazev and not email and not telefon:
        raise HTTPException(status_code=400, detail="Chybí název / jméno, e-mail nebo telefon.")
    if nova:
        fid = conn.execute(
            "INSERT INTO zakaznik (typ, nazev, ico, adresa, email, telefon, web, poznamka, kredit_poznamka, splatnost_dni, "
            "vytvoril) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            ("firma" if ico or _t(d, "nazev") else "osoba", nazev or email or telefon, ico, _t(d, "adresa"), email, telefon,
             _t(d, "web", 300), _t(d, "poznamka", 4000), _t(d, "kredit_poznamka", 2000),
             int(d["splatnost_dni"]) if str(d.get("splatnost_dni") or "").isdigit() else None, KDO)).fetchone()["id"]
        firmy.sidlo_z_textu(conn, fid, _t(d, "adresa"))
        audit.zapis(conn, KDO, "zakaznik", fid, "zalozeni", None, {"nazev": nazev, "zdroj": _t(d, "zdroj", 100)})
    else:
        doplnit = {k: v for k, v in (("kredit_poznamka", _t(d, "kredit_poznamka", 2000)), ("web", _t(d, "web", 300)))
                   if v}
        if doplnit:
            conn.execute("UPDATE zakaznik SET " + ", ".join(f"{k} = %s" for k in doplnit) + ", zmeneno = now() WHERE id = %s",
                         (*doplnit.values(), fid))
    for v in (_t(d, "vztah", 200) or "zakaznik").split(","):
        if v.strip():
            firmy.pridej_vztah(conn, fid, v.strip())
    if _t(d, "osoba_jmeno", 200):
        oid = firmy.osoba_pro_kontakt(conn, KDO, _t(d, "osoba_jmeno", 200), _email(_t(d, "osoba_email", 200)),
                                      _t(d, "osoba_telefon", 50))
        if not conn.execute("SELECT 1 FROM kontakt WHERE zakaznik_id = %s AND osoba_id = %s", (fid, oid)).fetchone():
            firmy.vazba_pridej(conn, KDO, fid, oid, {"funkce": _t(d, "osoba_funkce", 200), "email": None, "telefon": "",
                                                     "hlavni": False, "poznamka": ""})
    return {"ok": True, "firma_id": fid, "nova": nova}


def _resitel(conn, kdo):
    from . import nastaveni_firmy
    f = nastaveni_firmy.nacti(conn, "firma")
    kdo = (kdo or "").strip().lower()
    if "@" in kdo:
        return kdo
    if kdo in ("obchodnik", "planovac"):
        return (f.get("vychozi_obchodnik") or "lostak@wood-forte.eu").strip()
    return (f.get("resitel_poptavek") or "petra.cejkova@wood-forte.eu").strip()


def _termin(v):
    s = (v or "").strip()
    if s:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                t = dt.datetime.strptime(s[:16], fmt)
                return (t if fmt != "%Y-%m-%d" else t.replace(hour=9)).replace(tzinfo=PRAHA)
            except ValueError:
                continue
    d = dt.date.today() + dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time(9, 0), tzinfo=PRAHA)


def ukol(conn, d):
    nazev = _t(d, "nazev", 250)
    if not nazev:
        raise HTTPException(status_code=400, detail="Chybí název úkolu.")
    fid = int(d["firma_id"]) if str(d.get("firma_id") or "").isdigit() else None
    pid = zid = None
    kod, cislo_z, cislo_p = _t(d, "kod_op", 50), _t(d, "zakazka", 50), _t(d, "poptavka", 50)
    if kod or cislo_p:
        r = conn.execute("SELECT id, zakaznik_id FROM poptavka WHERE kod_op = %s OR cislo = %s ORDER BY id LIMIT 1",
                         (kod or None, cislo_p or None)).fetchone()
        if r:
            pid, fid = r["id"], fid or r["zakaznik_id"]
            z = conn.execute("SELECT id FROM zakazka WHERE poptavka_id = %s", (pid,)).fetchone()
            zid = z["id"] if z else None
    if cislo_z and not zid:
        r = conn.execute("SELECT z.id, p.id AS pid, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                         "WHERE z.cislo = %s", (cislo_z,)).fetchone()
        if r:
            zid, pid, fid = r["id"], r["pid"], fid or r["zakaznik_id"]
    if not fid:
        ico = re.sub(r"\D", "", _t(d, "ico", 20))
        fid = najdi_klienta(conn, ico if len(ico) == 8 else None, _email(_t(d, "email", 200)), _t(d, "telefon", 50))
    popis = str(d.get("popis") or "")
    if popis and "<" not in popis:
        popis = "<p>" + html.escape(popis).replace("\n", "<br>") + "</p>"
    aid = aktivity.zaloz(conn, KDO, {
        "druh": "ukol", "nazev": nazev, "popis": aktivity.cisty_html(popis)[:20000] if popis else "",
        "zacatek": _termin(_t(d, "termin", 30)), "resitel": _resitel(conn, _t(d, "resitel", 200)),
        "priorita": _t(d, "priorita", 20) if _t(d, "priorita", 20) in ("nizka", "normalni", "vysoka") else "normalni",
        "firma_id": fid, "poptavka_id": pid, "zakazka_id": zid})
    return {"ok": True, "ukol_id": aid, "firma_id": fid}
