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

# vazba úkolu / události na záznam libovolného modulu: typ → (název, druh výběru, odkaz, SQL ověření a popisku)
VAZBY = {
    "poptavka": ("Poptávka", "poptavka", "/poptavky/{}",
                 "SELECT p.cislo AS id, concat_ws(' · ', p.cislo, z.nazev) AS nazev FROM poptavka p "
                 "JOIN zakaznik z ON z.id = p.zakaznik_id WHERE p.cislo = %s"),
    "zakazka": ("Zakázka", "zakazka", "/zakazky/{}",
                "SELECT z.cislo AS id, concat_ws(' · ', z.cislo, f.nazev) AS nazev FROM zakazka z JOIN poptavka p "
                "ON p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id WHERE z.cislo = %s"),
    "nabidka": ("Nabídka", "nabidka", "/nabidky/{}",
                "SELECT n.cislo AS id, concat_ws(' · ', n.cislo, z.nazev) AS nazev FROM nabidka n JOIN poptavka p "
                "ON p.id = n.poptavka_id JOIN zakaznik z ON z.id = p.zakaznik_id WHERE n.cislo = %s"),
    "smlouva": ("Smlouva", "smlouva", "/smlouvy/{}",
                "SELECT s.cislo AS id, concat_ws(' · ', s.cislo, z.nazev) AS nazev FROM smlouva s "
                "JOIN zakaznik z ON z.id = s.zakaznik_id WHERE s.cislo = %s"),
    "montaz": ("Montáž", "montaz", "/montaze/{}",
               "SELECT m.cislo AS id, concat_ws(' · ', m.cislo, f.nazev) AS nazev FROM montaz m JOIN zakazka z "
               "ON z.id = m.zakazka_id JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id "
               "WHERE m.cislo = %s"),
    "reklamace": ("Reklamace", "reklamace", "/reklamace/{}",
                  "SELECT s.cislo AS id, concat_ws(' · ', s.cislo, z.nazev) AS nazev FROM servisni_pripad s "
                  "LEFT JOIN zakaznik z ON z.id = s.firma_id WHERE s.cislo = %s AND s.druh = 'reklamace'"),
    "servis": ("Servis", "servis", "/servis/{}",
               "SELECT s.cislo AS id, concat_ws(' · ', s.cislo, z.nazev) AS nazev FROM servisni_pripad s "
               "LEFT JOIN zakaznik z ON z.id = s.firma_id WHERE s.cislo = %s AND s.druh = 'servis'"),
    "objednavka": ("Objednávka", "objednavka", "/nakup/objednavky/{}",
                   "SELECT o.cislo AS id, concat_ws(' · ', o.cislo, d.nazev) AS nazev FROM objednavka o "
                   "JOIN dodavatel d ON d.id = o.dodavatel_id WHERE o.cislo = %s"),
    "produkt": ("Produkt / služba", "produkt", "/produkty/{}",
                "SELECT id::text AS id, kod || ' ' || nazev AS nazev FROM skladova_karta WHERE id::text = %s"),
    "karta": ("Skladová karta", "karta", "/sklad/karta/{}",
              "SELECT id::text AS id, kod || ' ' || nazev AS nazev FROM skladova_karta WHERE id::text = %s"),
    "dodavatel": ("Dodavatel", "dodavatel", "/nakup/dodavatele/{}",
                  "SELECT id::text AS id, nazev FROM dodavatel WHERE id::text = %s"),
    "kampan": ("Marketingová akce", "kampan", "/marketing/{}",
               "SELECT id::text AS id, nazev FROM kampan WHERE id::text = %s"),
    "cenik": ("Prodejní ceník", "cenik_prodej", "/ceniky/{}",
              "SELECT id::text AS id, nazev FROM cenik_prodej WHERE id::text = %s"),
    "zdroj": ("Zdroj výroby", "zdroj", "/zdroje/{}",
              "SELECT id::text AS id, kod || ' ' || nazev AS nazev FROM zdroj WHERE id::text = %s"),
}


def odkaz_vazby(v):
    t = VAZBY.get(v.get("typ"))
    return t[2].format(v.get("id")) if t else ""


# popis = formátovaný text z editoru (HTML) – povolené jen bezpečné značky a styly
_ZNACKY = {"p", "br", "b", "strong", "i", "em", "u", "s", "span", "div", "a", "ul", "ol", "li", "h3", "h4", "blockquote"}


def cisty_html(v):
    import html
    import nh3
    v = (v or "").strip()[:20000]
    if not v:
        return ""
    if "<" not in v:                                    # starý prostý text → odstavce
        return "<br>".join(html.escape(r) for r in v.splitlines())
    return nh3.clean(v, tags=_ZNACKY, attributes={"a": {"href", "target"}, "span": {"style"}, "div": {"style"},
                                                  "p": {"style"}, "li": {"style"}, "h3": {"style"}, "h4": {"style"}},
                     filter_style_properties={"color", "background-color", "text-align", "font-weight", "font-size"},
                     url_schemes={"http", "https", "mailto", "tel"}, link_rel="noopener noreferrer")


def vazby_z_formulare(conn, f):
    """Řádky formuláře vazba_typ[] + vazba_id[] → [(typ, id, název)] ověřené v databázi."""
    vysledek = []
    for typ, zid in zip(_vice(f, "vazba_typ"), _vice(f, "vazba_id")):
        typ, zid = _t(typ, 20), _t(zid, 60)
        if not typ or not zid:
            continue
        if typ not in VAZBY:
            raise HTTPException(status_code=400, detail="Neznámý typ vazby.")
        r = conn.execute(VAZBY[typ][3], (zid,)).fetchone()
        if r is None:
            raise HTTPException(status_code=400, detail=f"{VAZBY[typ][0]} {zid} neexistuje.")
        if (typ, r["id"]) not in [(a, b) for a, b, _ in vysledek]:
            vysledek.append((typ, r["id"], r["nazev"]))
    return vysledek[:30]


def pripad_vazby(conn, typ, zid):
    """Obchodní případ záznamu z vazby: {'poptavka': číslo, 'zakazka': číslo, 'firma_id': id} (co jde zjistit)."""
    sql = {
        "nabidka": "SELECT p.cislo AS poptavka, z.cislo AS zakazka, p.zakaznik_id AS firma_id FROM nabidka n "
                   "JOIN poptavka p ON p.id = n.poptavka_id LEFT JOIN zakazka z ON z.kalkulace_id = n.kalkulace_id "
                   "WHERE n.cislo = %s",
        "smlouva": "SELECT coalesce(pz.cislo, pn.cislo) AS poptavka, z.cislo AS zakazka, s.zakaznik_id AS firma_id "
                   "FROM smlouva s LEFT JOIN zakazka z ON z.id = s.zakazka_id LEFT JOIN poptavka pz ON pz.id = z.poptavka_id "
                   "LEFT JOIN nabidka n ON n.id = s.nabidka_id LEFT JOIN poptavka pn ON pn.id = n.poptavka_id "
                   "WHERE s.cislo = %s",
        "montaz": "SELECT p.cislo AS poptavka, z.cislo AS zakazka, p.zakaznik_id AS firma_id FROM montaz m "
                  "JOIN zakazka z ON z.id = m.zakazka_id JOIN poptavka p ON p.id = z.poptavka_id WHERE m.cislo = %s",
        "reklamace": "SELECT p.cislo AS poptavka, z.cislo AS zakazka, s.firma_id FROM servisni_pripad s "
                     "LEFT JOIN zakazka z ON z.id = s.zakazka_id LEFT JOIN poptavka p ON p.id = z.poptavka_id "
                     "WHERE s.cislo = %s",
        "poptavka": "SELECT p.cislo AS poptavka, NULL AS zakazka, p.zakaznik_id AS firma_id FROM poptavka p "
                    "WHERE p.cislo = %s",
        "zakazka": "SELECT p.cislo AS poptavka, z.cislo AS zakazka, p.zakaznik_id AS firma_id FROM zakazka z "
                   "JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s",
    }.get("reklamace" if typ == "servis" else typ)
    r = conn.execute(sql, (zid,)).fetchone() if sql else None
    return dict(r) if r else {}


def uloz_vazby(conn, aid, vazby):
    """Nastaví vazby aktivity; první poptávka / zakázka se propíše i do sloupců (filtry a přehledy)."""
    conn.execute("DELETE FROM aktivita_vazba WHERE aktivita_id = %s", (aid,))
    for typ, zid, nazev in vazby:
        conn.execute("INSERT INTO aktivita_vazba (aktivita_id, typ, zaznam_id, nazev) VALUES (%s, %s, %s, %s)",
                     (aid, typ, zid, nazev))

_SELECT = (
    "SELECT a.*, t.nazev AS typ, t.kod AS typ_kod, z.nazev AS firma, o.jmeno AS osoba, p.cislo AS poptavka_cislo, "
    "zk.cislo AS zakazka_cislo, coalesce(nullif(us.jmeno, ''), a.resitel) AS resitel_jmeno, "
    "(SELECT json_agg(json_build_object('typ', v.typ, 'id', v.zaznam_id, 'nazev', v.nazev) ORDER BY v.id) "
    " FROM aktivita_vazba v WHERE v.aktivita_id = a.id) AS vazby "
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
    lat, lon = _t(f.get("misto_lat"), 30), _t(f.get("misto_lon"), 30)
    try:
        lat, lon = (float(lat), float(lon)) if lat and lon else (None, None)
    except ValueError:
        lat = lon = None
    vazby = vazby_z_formulare(conn, f)
    pop = next((v[1] for v in vazby if v[0] == "poptavka"), None) or _t(f.get("poptavka"), 50)
    zak = next((v[1] for v in vazby if v[0] == "zakazka"), None) or _t(f.get("zakazka"), 50)
    if not pop and not zak:                              # úkol k nabídce, smlouvě, montáži… patří i k obchodnímu případu
        for v in vazby:
            pr = pripad_vazby(conn, v[0], v[1])
            if pr.get("zakazka"):
                zak = pr["zakazka"]
            if pr.get("poptavka"):
                pop = pr["poptavka"]
            if pop or zak:
                break
    d = {"druh": druh, "typ_id": typ_id, "nazev": _t(f.get("nazev"), 300), "popis": cisty_html(f.get("popis")),
         "soukroma": bool(f.get("soukroma")),
         "misto_lat": lat if druh == "udalost" else None, "misto_lon": lon if druh == "udalost" else None,
         "misto_typ": _t(f.get("misto_typ"), 100) if druh == "udalost" and lat is not None else "",
         "misto_zdroj": _t(f.get("misto_zdroj"), 20) if druh == "udalost" and lat is not None else "",
         "zacatek": zacatek, "konec": konec if druh == "udalost" else None, "cely_den": cely_den,
         "misto": _t(f.get("misto"), 300), "priorita": priorita,
         "resitel": _uzivatel(conn, f.get("resitel"), "Řešitel") or kdo, "ucastnici": ucastnici,
         "firma_id": _vazba(conn, "zakaznik", "id", f.get("firma_id"), "Firma"),
         "osoba_id": _vazba(conn, "osoba", "id", f.get("osoba_id"), "Osoba"),
         "poptavka_id": _vazba(conn, "poptavka", "cislo", pop, "Poptávka"),
         "zakazka_id": _vazba(conn, "zakazka", "cislo", zak, "Zakázka"),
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
    # poptávka / zakázka zadaná postaru (číslem) nebo odvozená – i mezi vazbami
    for typ, sl in (("poptavka", "poptavka_id"), ("zakazka", "zakazka_id")):
        if d[sl] and not any(v[0] == typ for v in vazby):
            r = conn.execute(VAZBY[typ][3].replace("= %s", "= (SELECT cislo FROM " + typ + " WHERE id = %s)"),
                             (d[sl],)).fetchone()
            if r:
                vazby.append((typ, r["id"], r["nazev"]))
    d["_vazby"] = vazby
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


def vidi(u, a):
    """Soukromou aktivitu vidí jen řešitel, zakladatel a účastníci."""
    return not a.get("soukroma") or je_moje(u, a)


def zaloz(conn, kdo, d):
    d = dict(d)
    vazby = d.pop("_vazby", [])
    a = conn.execute(f"INSERT INTO aktivita ({', '.join(d)}, vytvoril) VALUES "
                     f"({', '.join(['%s'] * len(d))}, %s) RETURNING id", list(d.values()) + [kdo]).fetchone()
    uloz_vazby(conn, a["id"], vazby)
    audit.zapis(conn, kdo, "aktivita", a["id"], "zalozeni", None, {**_serial(d), "vazby": [list(v[:2]) for v in vazby]})
    return a["id"]


def uprav(conn, kdo, aid, d):
    d = dict(d)
    vazby = d.pop("_vazby", None)
    if vazby is not None:
        stare_v = [(r["typ"], r["zaznam_id"]) for r in conn.execute(
            "SELECT typ, zaznam_id FROM aktivita_vazba WHERE aktivita_id = %s ORDER BY id", (aid,)).fetchall()]
        if stare_v != [v[:2] for v in vazby]:
            uloz_vazby(conn, aid, vazby)
            audit.zapis(conn, kdo, "aktivita", aid, "zmena", {"vazby": [list(v) for v in stare_v]},
                        {"vazby": [list(v[:2]) for v in vazby]})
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


def do_kose(conn, kdo, aid):
    """Smazání do koše: zmizí ze seznamů, kalendáře, připomínek i Outlooku (jako zrušená); obnovit jde z koše."""
    a = conn.execute("UPDATE aktivita SET smazano = now(), smazal = %s, stav_pred = stav, stav = 'zruseno', "
                     "zmeneno = now() WHERE id = %s AND smazano IS NULL RETURNING id, stav_pred", (kdo, aid)).fetchone()
    if a:
        audit.zapis(conn, kdo, "aktivita", aid, "smazani", {"kos": False, "stav": a["stav_pred"]}, {"kos": True})
    return bool(a)


def z_kose(conn, kdo, aid):
    a = conn.execute("UPDATE aktivita SET smazano = NULL, smazal = NULL, stav = coalesce(stav_pred, 'otevreno'), "
                     "stav_pred = NULL, zmeneno = now() WHERE id = %s AND smazano IS NOT NULL RETURNING id, stav",
                     (aid,)).fetchone()
    if a:
        audit.zapis(conn, kdo, "aktivita", aid, "zmena", {"kos": True}, {"kos": False, "stav": a["stav"]})
    return bool(a)


_S_POPTAVKOU = ("a.smazano IS NULL AND (a.poptavka_id = %(pid)s OR EXISTS (SELECT 1 FROM aktivita_vazba v "
                "WHERE v.aktivita_id = a.id AND v.typ = 'poptavka' AND v.zaznam_id = %(cislo)s))")


def zrus_s_poptavkou(conn, kdo, p):
    """Poptávka jde do koše → její otevřené úkoly a události se zruší (s poznámkou). Vrací počet."""
    rows = conn.execute(
        "UPDATE aktivita a SET stav = 'zruseno', zruseno_s = %(znacka)s, zmeneno = now(), "
        "vysledek = coalesce(nullif(a.vysledek, ''), %(text)s) WHERE a.stav = 'otevreno' AND " + _S_POPTAVKOU
        + " RETURNING a.id", {"znacka": f"poptavka:{p['id']}", "pid": p["id"], "cislo": p["cislo"],
                              "text": f"Zrušeno automaticky – poptávka {p['cislo']} přesunuta do koše."}).fetchall()
    for r in rows:
        audit.zapis(conn, kdo, "aktivita", r["id"], "zruseni", {"stav": "otevreno"},
                    {"stav": "zruseno", "duvod": f"poptávka {p['cislo']} v koši"})
    return len(rows)


def obnov_s_poptavkou(conn, kdo, p):
    """Poptávka obnovena z koše → úkoly zrušené spolu s ní se znovu otevřou. Vrací počet."""
    rows = conn.execute(
        "UPDATE aktivita a SET stav = 'otevreno', zruseno_s = NULL, zmeneno = now(), "
        "vysledek = CASE WHEN a.vysledek = %(text)s THEN '' ELSE a.vysledek END "
        "WHERE a.stav = 'zruseno' AND a.zruseno_s = %(znacka)s AND a.smazano IS NULL RETURNING a.id",
        {"znacka": f"poptavka:{p['id']}", "text": f"Zrušeno automaticky – poptávka {p['cislo']} přesunuta do koše."}
    ).fetchall()
    for r in rows:
        audit.zapis(conn, kdo, "aktivita", r["id"], "obnoveni", {"stav": "zruseno"},
                    {"stav": "otevreno", "duvod": f"poptávka {p['cislo']} obnovena z koše"})
    return len(rows)


def seznam(conn, kdo=None, stav="otevreno", druh="", vlastnik=None, firma_id=None, poptavka_id=None,
           zakazka_id=None, osoba_id=None, od=None, do=None, po_terminu=False, limit=500, divak=None, vazba=None,
           delegovane=None):
    """kdo = jen řešitel / účastník; vlastnik = omezení rozsahem „jen moje“ (řešitel, účastník, zakladatel);
    divak = kdo se dívá – soukromé aktivity jiných se nezobrazí; vazba = (typ, id) záznamu libovolného modulu;
    delegovane = e-mail: úkoly, které uživatel založil a řeší je někdo jiný."""
    podm, arg = [], {"l": limit}
    if divak:
        podm.append("(NOT a.soukroma OR a.resitel = %(dv)s OR a.vytvoril = %(dv)s OR %(dv)s = ANY(a.ucastnici))")
        arg["dv"] = divak
    if vazba:
        podm.append("EXISTS (SELECT 1 FROM aktivita_vazba v WHERE v.aktivita_id = a.id AND v.typ = %(vt)s "
                    "AND v.zaznam_id = %(vi)s)")
        arg.update(vt=vazba[0], vi=str(vazba[1]))
    if delegovane:
        podm.append("a.vytvoril = %(dg)s AND a.resitel <> %(dg)s")
        arg["dg"] = delegovane
    if stav == "kos":
        podm.append("a.smazano IS NOT NULL")
    else:
        podm.append("a.smazano IS NULL")
    if stav == "otevreno":
        podm.append("a.stav = 'otevreno'")
    elif stav in STAVY:
        podm.append("a.stav = %(stav)s")
        arg["stav"] = stav
    elif stav not in ("vse", "kos"):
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


def kalendar(conn, po, kdo=None, vlastnik=None, dni=7, divak=None):
    """Aktivity od dne `po` na `dni` dní: {datum: [aktivita…]} (úkoly s termínem i události přes více dní).
    Soukromé aktivity jiných (divak) se ukážou jen jako „soukromé“ bez podrobností."""
    od = dt.datetime.combine(po, dt.time(0), PRAHA)
    do = od + dt.timedelta(days=dni)
    dny = {po + dt.timedelta(days=i): [] for i in range(dni)}
    for a in seznam(conn, kdo=kdo, stav="", vlastnik=vlastnik, od=od, do=do, limit=2000):
        if divak and a["soukroma"] and divak not in (a["resitel"], a["vytvoril"], *(a["ucastnici"] or [])):
            a = {**a, "nazev": "Soukromé", "firma": None, "typ": None, "skryta": True, "vazby": None}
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
