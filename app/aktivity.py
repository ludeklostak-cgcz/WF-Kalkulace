"""Úkoly a události (Luděk 11. 12. 2026).

Úkol = co má kdo udělat do kdy (termín v `zacatek`, nemusí být). Událost = zápis v kalendáři (schůzka, zaměření,
telefonát…) se začátkem a koncem. Obojí má řešitele (a účastníky), stav otevřeno / hotovo / zrušeno, vazbu na firmu,
osobu, poptávku a zakázku a připomenutí (kolik minut předem, kanál e-mail / SMS). Odesílání připomenutí
a synchronizace s kalendářem Outlooku přijdou s napojením Microsoft 365 (Graph) a modulem SMS.
"""
import datetime as dt
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import audit

PRAHA = ZoneInfo("Europe/Prague")
DRUHY = {"ukol": "Úkol", "udalost": "Událost"}
PRIORITY = {"vysoka": "vysoká", "normalni": "normální", "nizka": "nízká"}
STAVY = {"otevreno": "otevřeno", "hotovo": "hotovo", "zruseno": "zrušeno"}
PRIPOMENUTI = {"": "bez připomenutí", "0": "v čase začátku", "15": "15 minut předem", "30": "30 minut předem",
               "60": "1 hodinu předem", "120": "2 hodiny předem", "1440": "1 den předem", "2880": "2 dny předem"}
KANALY = {"email": "e-mail", "sms": "SMS"}

_SELECT = (
    "SELECT a.*, t.nazev AS typ, t.kod AS typ_kod, z.nazev AS firma, o.jmeno AS osoba, p.cislo AS poptavka_cislo, "
    "zk.cislo AS zakazka_cislo, coalesce(nullif(us.jmeno, ''), a.resitel) AS resitel_jmeno "
    "FROM aktivita a LEFT JOIN ciselnik_hodnota t ON t.id = a.typ_id LEFT JOIN zakaznik z ON z.id = a.firma_id "
    "LEFT JOIN osoba o ON o.id = a.osoba_id LEFT JOIN poptavka p ON p.id = a.poptavka_id "
    "LEFT JOIN zakazka zk ON zk.id = a.zakazka_id LEFT JOIN uzivatel us ON us.email = a.resitel")


def _t(v, n=500):
    return (v or "").strip()[:n]


def _cas(v, nazev, jen_datum=False):
    """Hodnota z <input type=datetime-local> / <input type=date> (čas Praha) → aware datetime."""
    v = _t(v, 30)
    if not v:
        return None
    try:
        if jen_datum or re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            d = dt.date.fromisoformat(v[:10])
            return dt.datetime.combine(d, dt.time(0, 0), PRAHA)
        return dt.datetime.fromisoformat(v).replace(tzinfo=PRAHA)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{nazev}: neplatné datum nebo čas.")


def _vice(f, klic):
    if hasattr(f, "getlist"):
        return f.getlist(klic)
    v = f.get(klic) or []
    return [v] if isinstance(v, str) else list(v)


def _uzivatel(conn, email, nazev):
    email = _t(email, 200).lower()
    if not email:
        return None
    if not conn.execute("SELECT 1 FROM uzivatel WHERE email = %s AND aktivni", (email,)).fetchone():
        raise HTTPException(status_code=400, detail=f"{nazev}: {email} není aktivní uživatel aplikace.")
    return email


def _vazba(conn, tabulka, sloupec, hodnota, nazev):
    hodnota = _t(str(hodnota) if hodnota is not None else "", 50)
    if not hodnota:
        return None
    r = conn.execute(f"SELECT id FROM {tabulka} WHERE {sloupec} = %s", (hodnota,)).fetchone()
    if r is None:
        raise HTTPException(status_code=400, detail=f"{nazev} {hodnota} neexistuje.")
    return r["id"]


def data(conn, f, kdo):
    druh = _t(f.get("druh"), 10) or "ukol"
    if druh not in DRUHY:
        raise HTTPException(status_code=400, detail="Neplatný druh.")
    cely_den = bool(f.get("cely_den"))
    zacatek = _cas(f.get("zacatek"), "Začátek" if druh == "udalost" else "Termín", jen_datum=cely_den)
    konec = _cas(f.get("konec"), "Konec", jen_datum=cely_den)
    if cely_den and konec:
        konec = konec.replace(hour=23, minute=59)
    if druh == "udalost":
        if zacatek is None:
            raise HTTPException(status_code=400, detail="Událost potřebuje začátek.")
        if konec is None:
            konec = zacatek.replace(hour=23, minute=59) if cely_den else zacatek + dt.timedelta(hours=1)
    if zacatek and konec and konec < zacatek:
        raise HTTPException(status_code=400, detail="Konec je dřív než začátek.")
    priorita = _t(f.get("priorita"), 10) or "normalni"
    if priorita not in PRIORITY:
        raise HTTPException(status_code=400, detail="Neplatná priorita.")
    prip = _t(f.get("pripomenout_min"), 6)
    if prip and (not prip.isdigit() or int(prip) > 20160):
        raise HTTPException(status_code=400, detail="Připomenutí: počet minut předem.")
    kanaly = [k for k in _vice(f, "kanal") if k in KANALY]
    ucastnici = []
    for e in _vice(f, "ucastnik"):
        e = _uzivatel(conn, e, "Účastník")
        if e and e not in ucastnici:
            ucastnici.append(e)
    typ_id = None
    if druh == "udalost" and _t(f.get("typ_id"), 10):
        t = _t(f.get("typ_id"), 10)
        r = conn.execute("SELECT id FROM ciselnik_hodnota WHERE id = %s AND ciselnik = 'typ_udalosti'",
                         (int(t) if t.isdigit() else 0,)).fetchone()
        if r is None:
            raise HTTPException(status_code=400, detail="Neplatný typ události.")
        typ_id = r["id"]
    d = {"druh": druh, "typ_id": typ_id, "nazev": _t(f.get("nazev"), 300), "popis": _t(f.get("popis"), 8000),
         "zacatek": zacatek, "konec": konec if druh == "udalost" else None, "cely_den": cely_den,
         "misto": _t(f.get("misto"), 300), "priorita": priorita,
         "resitel": _uzivatel(conn, f.get("resitel"), "Řešitel") or kdo, "ucastnici": ucastnici,
         "firma_id": _vazba(conn, "zakaznik", "id", f.get("firma_id"), "Firma"),
         "osoba_id": _vazba(conn, "osoba", "id", f.get("osoba_id"), "Osoba"),
         "poptavka_id": _vazba(conn, "poptavka", "cislo", f.get("poptavka"), "Poptávka"),
         "zakazka_id": _vazba(conn, "zakazka", "cislo", f.get("zakazka"), "Zakázka"),
         "pripomenout_min": int(prip) if prip else None, "pripomenout_kanaly": kanaly if prip else []}
    if not d["nazev"]:
        raise HTTPException(status_code=400, detail="Vyplňte, o co jde (název).")
    # poptávka doplní firmu, zakázka poptávku i firmu
    if d["zakazka_id"] and not d["poptavka_id"]:
        d["poptavka_id"] = conn.execute("SELECT poptavka_id FROM zakazka WHERE id = %s",
                                        (d["zakazka_id"],)).fetchone()["poptavka_id"]
    if d["poptavka_id"] and not d["firma_id"]:
        d["firma_id"] = conn.execute("SELECT zakaznik_id FROM poptavka WHERE id = %s",
                                     (d["poptavka_id"],)).fetchone()["zakaznik_id"]
    return d


def _serial(d):
    return {k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for k, v in d.items()
            if v not in (None, "", [], False)}


def aktivita(conn, aid):
    a = conn.execute(_SELECT + " WHERE a.id = %s", (aid,)).fetchone()
    if a is None:
        raise HTTPException(status_code=404, detail="Úkol / událost nenalezena.")
    return a


def je_moje(u, a):
    e = u["email"]
    return e == a["resitel"] or e == a["vytvoril"] or e in (a["ucastnici"] or [])


def zaloz(conn, kdo, d):
    a = conn.execute(f"INSERT INTO aktivita ({', '.join(d)}, vytvoril) VALUES "
                     f"({', '.join(['%s'] * len(d))}, %s) RETURNING id", list(d.values()) + [kdo]).fetchone()
    audit.zapis(conn, kdo, "aktivita", a["id"], "zalozeni", None, _serial(d))
    return a["id"]


def uprav(conn, kdo, aid, d):
    st = conn.execute("SELECT * FROM aktivita WHERE id = %s FOR UPDATE", (aid,)).fetchone()
    if st is None:
        raise HTTPException(status_code=404, detail="Úkol / událost nenalezena.")
    zmeny = {k: v for k, v in d.items() if st[k] != v}
    if not zmeny:
        return
    if "zacatek" in zmeny or "pripomenout_min" in zmeny:
        zmeny["pripomenuto"] = None                      # nový termín = připomenout znovu
    conn.execute(f"UPDATE aktivita SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                 list(zmeny.values()) + [aid])
    audit.zapis(conn, kdo, "aktivita", aid, "zmena", _serial({k: st[k] for k in zmeny if k in st}), _serial(zmeny))


def zmen_stav(conn, kdo, aid, stav, vysledek=""):
    if stav not in STAVY:
        raise HTTPException(status_code=400, detail="Neplatný stav.")
    st = conn.execute("SELECT stav FROM aktivita WHERE id = %s FOR UPDATE", (aid,)).fetchone()
    if st is None:
        raise HTTPException(status_code=404, detail="Úkol / událost nenalezena.")
    if st["stav"] == stav:
        return
    conn.execute("UPDATE aktivita SET stav = %s, hotovo_kdy = CASE WHEN %s = 'hotovo' THEN now() END, "
                 "hotovo_kdo = CASE WHEN %s = 'hotovo' THEN %s END, "
                 "vysledek = CASE WHEN %s <> '' THEN %s ELSE vysledek END, zmeneno = now() WHERE id = %s",
                 (stav, stav, stav, kdo, vysledek, vysledek, aid))
    audit.zapis(conn, kdo, "aktivita", aid, {"hotovo": "splneni", "zruseno": "zruseni", "otevreno": "obnoveni"}[stav],
                {"stav": st["stav"]}, {"stav": stav, **({"vysledek": vysledek} if vysledek else {})})


def seznam(conn, kdo=None, stav="otevreno", druh="", vlastnik=None, firma_id=None, poptavka_id=None,
           zakazka_id=None, osoba_id=None, od=None, do=None, po_terminu=False, limit=500):
    """kdo = jen řešitel / účastník; vlastnik = omezení rozsahem „jen moje“ (řešitel, účastník, zakladatel)."""
    podm, arg = [], {"l": limit}
    if stav == "otevreno":
        podm.append("a.stav = 'otevreno'")
    elif stav in STAVY:
        podm.append("a.stav = %(stav)s")
        arg["stav"] = stav
    elif stav != "vse":
        podm.append("a.stav <> 'zruseno'")
    if druh in DRUHY:
        podm.append("a.druh = %(druh)s")
        arg["druh"] = druh
    if kdo:
        podm.append("(a.resitel = %(kdo)s OR %(kdo)s = ANY(a.ucastnici))")
        arg["kdo"] = kdo
    if vlastnik:
        podm.append("(a.resitel = %(vl)s OR a.vytvoril = %(vl)s OR %(vl)s = ANY(a.ucastnici))")
        arg["vl"] = vlastnik
    for sl, hod in (("firma_id", firma_id), ("poptavka_id", poptavka_id), ("zakazka_id", zakazka_id),
                    ("osoba_id", osoba_id)):
        if hod:
            podm.append(f"a.{sl} = %({sl})s")
            arg[sl] = hod
    if od:
        podm.append("coalesce(a.konec, a.zacatek) >= %(od)s")
        arg["od"] = od
    if do:
        podm.append("a.zacatek < %(do)s")
        arg["do"] = do
    if po_terminu:
        podm.append("a.stav = 'otevreno' AND a.zacatek < now() AND (a.druh = 'ukol' OR a.konec < now())")
    return conn.execute(_SELECT + (" WHERE " + " AND ".join(podm) if podm else "") +
                        " ORDER BY (a.stav = 'otevreno') DESC, a.zacatek NULLS LAST, "
                        "CASE a.priorita WHEN 'vysoka' THEN 0 WHEN 'normalni' THEN 1 ELSE 2 END, a.id LIMIT %(l)s",
                        arg).fetchall()


def pocty(conn, email):
    """Moje otevřené úkoly: po termínu, dnes, celkem; události dnes."""
    zitra = dt.datetime.combine(dt.datetime.now(PRAHA).date() + dt.timedelta(days=1), dt.time(0), PRAHA)
    return conn.execute(
        "SELECT count(*) FILTER (WHERE druh = 'ukol' AND zacatek < now()) AS po_terminu, "
        "count(*) FILTER (WHERE druh = 'ukol' AND zacatek >= now() AND zacatek < %(z)s) AS dnes, "
        "count(*) FILTER (WHERE druh = 'ukol') AS ukolu, "
        "count(*) FILTER (WHERE druh = 'udalost' AND zacatek < %(z)s AND konec >= now()) AS udalosti_dnes "
        "FROM aktivita WHERE stav = 'otevreno' AND (resitel = %(e)s OR %(e)s = ANY(ucastnici))",
        {"e": email, "z": zitra}).fetchone()


def tyden(den=None):
    """Pondělí týdne (Praha) a 7 dní."""
    den = den or dt.datetime.now(PRAHA).date()
    po = den - dt.timedelta(days=den.weekday())
    return po, [po + dt.timedelta(days=i) for i in range(7)]


def kalendar(conn, po, kdo=None, vlastnik=None):
    """Aktivity týdne po dnech: {datum: [aktivita…]} (úkoly s termínem i události přes více dní)."""
    od = dt.datetime.combine(po, dt.time(0), PRAHA)
    do = od + dt.timedelta(days=7)
    dny = {po + dt.timedelta(days=i): [] for i in range(7)}
    for a in seznam(conn, kdo=kdo, stav="", vlastnik=vlastnik, od=od, do=do):
        if a["zacatek"] is None:
            continue
        zac = a["zacatek"].astimezone(PRAHA).date()
        kon = (a["konec"] or a["zacatek"]).astimezone(PRAHA).date()
        d = max(zac, po)
        while d <= kon and d in dny:
            dny[d].append(a)
            d += dt.timedelta(days=1)
    return dny


def k_pripomenuti(conn, ted=None):
    """Otevřené aktivity, kterým nastal čas připomenutí a ještě nebyly připomenuty (pro odesílání e-mailem / SMS)."""
    ted = ted or dt.datetime.now(PRAHA)
    return conn.execute(_SELECT + " WHERE a.stav = 'otevreno' AND a.pripomenout_min IS NOT NULL AND a.pripomenuto IS NULL "
                        "AND a.zacatek IS NOT NULL AND a.zacatek - make_interval(mins => a.pripomenout_min) <= %s "
                        "ORDER BY a.zacatek", (ted,)).fetchall()


def oznac_pripomenuto(conn, aid):
    conn.execute("UPDATE aktivita SET pripomenuto = now() WHERE id = %s", (aid,))
