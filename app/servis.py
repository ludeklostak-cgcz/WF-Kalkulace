"""Reklamace a servis (Luděk 13. 12. 2026).

Reklamace RK-RR-NNNN a servisní zásah SV-RR-NNNN jsou jeden záznam (servisni_pripad) s druhem. Patří k firmě,
volitelně k zakázce. Reklamace spotřebitele má zákonnou lhůtu 30 dní od uplatnění (občanský zákoník – vyřízení
nejpozději do 30 dnů, pokud se strany nedohodnou na delší; lhůtu jde u záznamu upravit). Konec záruky = podepsaný předávací protokol zakázky
(jinak dokončení zakázky) + 24 měsíců. Klientovi se dává potvrzení o přijetí (datum, obsah, požadovaný způsob
vyřízení) a o vyřízení (způsob a datum vyřízení) – tisk a e-mail.

Řešitel je uživatel; zásah může dělat montážní četa (vidí ho v portálu, dostane e-mail a SMS). Termín zásahu
se zapíše do kalendáře (událost „Servis / reklamace“). Vlastní náklady se promítnou do vyhodnocení zakázky.
"""
import datetime as dt
from decimal import Decimal, InvalidOperation
from html import escape

from fastapi import HTTPException

from . import audit

DRUHY = {"reklamace": "Reklamace", "servis": "Servis"}
PREFIX = {"reklamace": "RK", "servis": "SV"}
URL = {"reklamace": "/reklamace", "servis": "/servis"}
MODUL = {"reklamace": "reklamace", "servis": "servis"}
STAVY = {"prijato": "Přijato", "posouzeni": "V posouzení", "v_reseni": "V řešení", "vyrizeno": "Vyřízeno",
         "zamitnuto": "Zamítnuto", "zruseno": "Zrušeno"}
STAVY_DRUHU = {"reklamace": ("prijato", "posouzeni", "v_reseni", "vyrizeno", "zamitnuto", "zruseno"),
               "servis": ("prijato", "v_reseni", "vyrizeno", "zruseno")}
OTEVRENE = ("prijato", "posouzeni", "v_reseni")
BARVY = {"prijato": "warn", "posouzeni": "warn", "v_reseni": "modra", "vyrizeno": "ok", "zamitnuto": "sedy", "zruseno": "sedy"}
TYPY = {"zarucni": "Záruční", "pozarucni": "Pozáruční", "udrzba": "Pravidelná údržba", "jine": "Jiný"}
ZPUSOBY = {"oprava": "Oprava", "vymena": "Výměna", "sleva": "Přiměřená sleva", "odstoupeni": "Odstoupení od smlouvy",
           "zamitnuto": "Zamítnuto (neuznáno)", "provedeno": "Servis proveden", "jine": "Jiné"}
UPLATNENI = ("e-mailem", "telefonicky", "osobně", "dopisem", "přes web", "jinak")
LHUTA_SPOTREBITEL_DNI = 30
ZARUKA_MESICU = 24
MAX_FOTO = 12 * 1024 * 1024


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


def _plus_mesice(d, n):
    m = d.month - 1 + n
    rok, mesic = d.year + m // 12, m % 12 + 1
    import calendar
    return dt.date(rok, mesic, min(d.day, calendar.monthrange(rok, mesic)[1]))


def _cislo(conn, druh):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO servis_rada (druh, rok, posledni) VALUES (%s, %s, 1) ON CONFLICT (druh, rok) "
                     "DO UPDATE SET posledni = servis_rada.posledni + 1 RETURNING posledni", (druh, rok)).fetchone()
    return f"{PREFIX[druh]}-{rok % 100:02d}-{n['posledni']:04d}"


def druh_z_cisla(cislo):
    return "reklamace" if (cislo or "").startswith("RK-") else "servis"


def udalost(conn, pid, kdo, text):
    conn.execute("INSERT INTO servis_udalost (pripad_id, kdo, text) VALUES (%s, %s, %s)", (pid, kdo, text[:1000]))


_SELECT = (
    "SELECT s.*, f.nazev AS firma, f.typ AS firma_typ, f.email AS firma_email, f.telefon AS firma_telefon, "
    "z.cislo AS zakazka_cislo, p.produkt, c.nazev AS ceta_nazev, c.email AS ceta_email, c.telefon AS ceta_telefon, "
    "coalesce(nullif(u.jmeno, ''), s.resitel) AS resitel_jmeno, coalesce(nullif(v.jmeno, ''), s.vytvoril) AS vytvoril_jmeno, "
    "CASE WHEN s.lhuta IS NOT NULL AND s.stav IN ('prijato', 'posouzeni', 'v_reseni') THEN s.lhuta - current_date END AS zbyva_dni "
    "FROM servisni_pripad s JOIN zakaznik f ON f.id = s.firma_id LEFT JOIN zakazka z ON z.id = s.zakazka_id "
    "LEFT JOIN poptavka p ON p.id = z.poptavka_id LEFT JOIN zdroj c ON c.id = s.ceta_id "
    "LEFT JOIN uzivatel u ON u.email = s.resitel LEFT JOIN uzivatel v ON v.email = s.vytvoril ")


def seznam(conn, druh=None, stav="", q="", firma_id=None, zakazka_id=None, ceta_id=None, limit=500):
    podm, arg = [], []
    if druh:
        podm.append("s.druh = %s")
        arg.append(druh)
    for sloupec, h in (("s.firma_id", firma_id), ("s.zakazka_id", zakazka_id), ("s.ceta_id", ceta_id)):
        if h:
            podm.append(f"{sloupec} = %s")
            arg.append(h)
    if firma_id or zakazka_id or stav == "vse":
        pass
    elif stav == "lhuta":
        podm.append("s.stav = ANY(%s) AND s.lhuta <= current_date + 5")
        arg.append(list(OTEVRENE))
    elif stav in STAVY:
        podm.append("s.stav = %s")
        arg.append(stav)
    else:
        podm.append("s.stav = ANY(%s)")
        arg.append(list(OTEVRENE))
    if q:
        podm.append("(s.cislo ILIKE %s OR s.nazev ILIKE %s OR f.nazev ILIKE %s OR z.cislo ILIKE %s OR s.misto ILIKE %s)")
        arg += [f"%{q}%"] * 5
    arg.append(limit)
    return conn.execute(_SELECT + (" WHERE " + " AND ".join(podm) if podm else "") +
                        " ORDER BY (s.stav = ANY('{prijato,posouzeni,v_reseni}')) DESC, s.lhuta NULLS LAST, s.id DESC LIMIT %s",
                        arg).fetchall()


def souhrn(conn, druh):
    return conn.execute(
        "SELECT count(*) FILTER (WHERE stav = 'prijato') AS prijato, count(*) FILTER (WHERE stav IN ('posouzeni', 'v_reseni')) "
        "AS resi, count(*) FILTER (WHERE stav = ANY(%(o)s) AND lhuta <= current_date + 5 AND lhuta >= current_date) AS lhuta, "
        "count(*) FILTER (WHERE stav = ANY(%(o)s) AND lhuta < current_date) AS po_lhute, "
        "count(*) FILTER (WHERE stav IN ('vyrizeno', 'zamitnuto') AND vyrizeno >= date_trunc('month', current_date)) AS mesic "
        "FROM servisni_pripad WHERE druh = %(d)s", {"o": list(OTEVRENE), "d": druh}).fetchone()


def pripad(conn, cislo, zamknout=False):
    s = conn.execute(_SELECT + "WHERE s.cislo = %s", (cislo,)).fetchone()
    if s is None:
        raise HTTPException(status_code=404, detail="Záznam nenalezen.")
    if zamknout:
        conn.execute("SELECT 1 FROM servisni_pripad WHERE id = %s FOR UPDATE", (s["id"],))
    return s


def udalosti(conn, pid):
    return conn.execute("SELECT e.*, coalesce(nullif(u.jmeno, ''), e.kdo) AS kdo_jmeno FROM servis_udalost e "
                        "LEFT JOIN uzivatel u ON u.email = e.kdo WHERE e.pripad_id = %s ORDER BY e.id DESC", (pid,)).fetchall()


def fotky(conn, pid):
    return conn.execute("SELECT id, nazev, mime, vytvoril, vytvoreno FROM servis_foto WHERE pripad_id = %s ORDER BY id",
                        (pid,)).fetchall()


def foto(conn, pid, fid):
    r = conn.execute("SELECT * FROM servis_foto WHERE pripad_id = %s AND id = %s", (pid, fid)).fetchone()
    if r is None:
        raise HTTPException(status_code=404, detail="Fotka nenalezena.")
    from .disk_zapis import nacti
    return {**r, "data": nacti(r["data"], r["disk_id"])}


def zaruka_zakazky(conn, zakazka_id):
    """Konec záruky: podepsaný předávací protokol (jinak dokončení / poslední změna zakázky) + 24 měsíců."""
    if not zakazka_id:
        return None
    r = conn.execute("SELECT max(coalesce(uzavreno, datum))::date AS d FROM protokol WHERE zakazka_id = %s "
                     "AND druh = 'predavaci' AND stav = 'podepsano'", (zakazka_id,)).fetchone()
    d = r["d"] if r else None
    if d is None:
        z = conn.execute("SELECT stav, zmeneno::date AS d FROM zakazka WHERE id = %s", (zakazka_id,)).fetchone()
        d = z["d"] if z and z["stav"] in ("dokonceno", "uzavreno") else None
    return _plus_mesice(d, ZARUKA_MESICU) if d else None


def predvyplnit(conn, druh, firma_id=None, zakazka_cislo=None):
    v = {"druh": druh, "firma_id": None, "firma": "", "zakazka_cislo": "", "zakazka_id": None, "misto": "",
         "kontakt_jmeno": "", "kontakt_telefon": "", "kontakt_email": "", "nazev": "", "popis": "",
         "prijato": dt.date.today(), "zpusob_uplatneni": "", "pozadavek": "", "spotrebitel": False, "lhuta": None,
         "zaruka_do": None, "typ": "zarucni", "placeny": False, "cena": None, "naklady": None, "mena": "CZK",
         "resitel": None, "termin": None}
    if zakazka_cislo:
        z = conn.execute("SELECT z.id, z.cislo, p.misto, p.produkt, p.zakaznik_id, p.kontakt_id, p.obchodnik "
                         "FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s", (zakazka_cislo,)).fetchone()
        if z is None:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
        from .poptavky import PRODUKTY
        v.update(zakazka_cislo=z["cislo"], zakazka_id=z["id"], misto=z["misto"] or "", firma_id=z["zakaznik_id"],
                 nazev=PRODUKTY.get(z["produkt"], z["produkt"]), resitel=z["obchodnik"])
        if z["kontakt_id"]:
            k = conn.execute("SELECT jmeno, telefon, email FROM kontakt WHERE id = %s", (z["kontakt_id"],)).fetchone()
            if k:
                v.update(kontakt_jmeno=k["jmeno"] or "", kontakt_telefon=k["telefon"] or "", kontakt_email=k["email"] or "")
        v["zaruka_do"] = zaruka_zakazky(conn, z["id"])
    fid = v["firma_id"] or firma_id
    if fid:
        f = conn.execute("SELECT id, nazev, typ, email, telefon FROM zakaznik WHERE id = %s", (fid,)).fetchone()
        if f:
            v.update(firma_id=f["id"], firma=f["nazev"], spotrebitel=f["typ"] != "firma")
            v["kontakt_telefon"] = v["kontakt_telefon"] or f["telefon"] or ""
            v["kontakt_email"] = v["kontakt_email"] or f["email"] or ""
    if druh == "reklamace" and v["spotrebitel"]:
        v["lhuta"] = v["prijato"] + dt.timedelta(days=LHUTA_SPOTREBITEL_DNI)
    if druh == "servis" and v["zaruka_do"] and v["zaruka_do"] < dt.date.today():
        v["typ"] = "pozarucni"
    return v


def _z_formulare(conn, druh, f, puvodni=None):
    nazev = (f.get("nazev") or "").strip()
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte předmět (co je reklamováno / co se servisuje).")
    fid = f.get("firma_id")
    if not str(fid or "").isdigit():
        raise HTTPException(status_code=400, detail="Vyberte firmu (zákazníka).")
    zakazka_id = None
    if (f.get("zakazka") or "").strip():
        z = conn.execute("SELECT z.id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s",
                         ((f.get("zakazka") or "").strip().upper(),)).fetchone()
        if z is None:
            raise HTTPException(status_code=400, detail="Zakázka s tímto číslem neexistuje.")
        zakazka_id = z["id"]
    resitel = (f.get("resitel") or "").strip().lower() or None
    if resitel and not conn.execute("SELECT 1 FROM uzivatel WHERE email = %s AND aktivni", (resitel,)).fetchone():
        raise HTTPException(status_code=400, detail="Řešitel není aktivní uživatel.")
    prijato = _datum(f.get("prijato"), "Přijato") or (puvodni["prijato"] if puvodni else dt.date.today())
    spotrebitel = bool(f.get("spotrebitel")) if druh == "reklamace" else False
    lhuta = _datum(f.get("lhuta"), "Lhůta")
    if druh == "reklamace" and spotrebitel and not lhuta:
        lhuta = prijato + dt.timedelta(days=LHUTA_SPOTREBITEL_DNI)
    d = {"firma_id": int(fid), "zakazka_id": zakazka_id, "nazev": nazev[:300], "popis": (f.get("popis") or "").strip()[:5000],
         "misto": (f.get("misto") or "").strip()[:300], "kontakt_jmeno": (f.get("kontakt_jmeno") or "").strip()[:200],
         "kontakt_telefon": (f.get("kontakt_telefon") or "").strip()[:50],
         "kontakt_email": (f.get("kontakt_email") or "").strip().lower()[:200], "prijato": prijato,
         "zpusob_uplatneni": (f.get("zpusob_uplatneni") or "").strip()[:50], "pozadavek": (f.get("pozadavek") or "").strip()[:1000],
         "spotrebitel": spotrebitel, "lhuta": lhuta, "zaruka_do": _datum(f.get("zaruka_do"), "Záruka do"),
         "typ": f.get("typ") if f.get("typ") in TYPY else ("zarucni" if druh == "reklamace" else "pozarucni"),
         "placeny": bool(f.get("placeny")) if druh == "servis" else False, "cena": _dec(f.get("cena"), "Cena"),
         "naklady": _dec(f.get("naklady"), "Náklady"), "mena": f.get("mena") if f.get("mena") in ("CZK", "EUR") else "CZK",
         "resitel": resitel, "termin": _datum(f.get("termin"), "Termín")}
    return d


def zaloz(conn, kdo, druh, f):
    if druh not in DRUHY:
        raise HTTPException(status_code=400, detail="Neplatný druh.")
    d = _z_formulare(conn, druh, f)
    if not d["zaruka_do"] and d["zakazka_id"]:
        d["zaruka_do"] = zaruka_zakazky(conn, d["zakazka_id"])
    d["resitel"] = d["resitel"] or kdo
    cislo = _cislo(conn, druh)
    s = conn.execute(f"INSERT INTO servisni_pripad (cislo, druh, vytvoril, {', '.join(d)}) VALUES (%s, %s, %s, "
                     f"{', '.join(['%s'] * len(d))}) RETURNING id", [cislo, druh, kdo, *d.values()]).fetchone()
    udalost(conn, s["id"], kdo, f"{DRUHY[druh]} založena" + (f" (uplatněno {d['zpusob_uplatneni']})" if d["zpusob_uplatneni"] else "")
            + (f", lhůta vyřízení {_d(d['lhuta'])}" if d["lhuta"] else ""))
    if d["zakazka_id"]:
        conn.execute("INSERT INTO zakazka_udalost (zakazka_id, kdo, druh, text) VALUES (%s, %s, 'servis', %s)",
                     (d["zakazka_id"], kdo, f"Založena {DRUHY[druh].lower()} {cislo}: {d['nazev']}"))
    audit.zapis(conn, kdo, "servis", cislo, "zalozeni", None, {k: str(v) for k, v in d.items() if v not in (None, "", False)})
    p = pripad(conn, cislo)
    _kalendar(conn, kdo, p)
    return cislo


def uloz(conn, kdo, cislo, f):
    s = pripad(conn, cislo, zamknout=True)
    if s["stav"] in ("vyrizeno", "zamitnuto", "zruseno") and not f.get("_po_vyrizeni"):
        raise HTTPException(status_code=409, detail="Vyřízený nebo zrušený záznam už nejde upravit (jen náklady).")
    d = _z_formulare(conn, s["druh"], f, s)
    zmeny = {k: v for k, v in d.items() if s[k] != v}
    if not zmeny:
        return False
    conn.execute(f"UPDATE servisni_pripad SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                 [*zmeny.values(), s["id"]])
    audit.zapis(conn, kdo, "servis", cislo, "zmena", {k: str(s[k]) for k in zmeny}, {k: str(v) for k, v in zmeny.items()})
    if {"termin", "resitel", "misto", "nazev"} & set(zmeny):
        _kalendar(conn, kdo, pripad(conn, cislo))
    return True


def uloz_naklady(conn, kdo, cislo, naklady):
    s = pripad(conn, cislo, zamknout=True)
    n = _dec(naklady, "Náklady")
    if n != s["naklady"]:
        conn.execute("UPDATE servisni_pripad SET naklady = %s, zmeneno = now() WHERE id = %s", (n, s["id"]))
        udalost(conn, s["id"], kdo, f"Náklady: {n if n is not None else '—'} {s['mena']}")


def zmen_stav(conn, kdo, cislo, novy, f=None):
    f = f or {}
    s = pripad(conn, cislo, zamknout=True)
    if novy not in STAVY_DRUHU[s["druh"]]:
        raise HTTPException(status_code=400, detail="Neplatný stav.")
    if s["stav"] in ("vyrizeno", "zamitnuto", "zruseno") and novy in ("vyrizeno", "zamitnuto"):
        raise HTTPException(status_code=409, detail="Záznam už je uzavřený.")
    sady = {"stav": novy}
    text = f"Stav: {STAVY[s['stav']]} → {STAVY[novy]}"
    if novy in ("vyrizeno", "zamitnuto"):
        zpusob = f.get("zpusob_vyrizeni") or ("zamitnuto" if novy == "zamitnuto" else ("provedeno" if s["druh"] == "servis" else ""))
        if zpusob not in ZPUSOBY:
            raise HTTPException(status_code=400, detail="Vyberte způsob vyřízení.")
        vyrizeni = (f.get("vyrizeni") or "").strip()[:3000]
        if s["druh"] == "reklamace" and novy == "zamitnuto" and not vyrizeni:
            raise HTTPException(status_code=400, detail="U zamítnuté reklamace napište zdůvodnění (dostane ho klient).")
        sady.update(zpusob_vyrizeni=zpusob, vyrizeni=vyrizeni, vyrizeno=_datum(f.get("vyrizeno"), "Vyřízeno") or dt.date.today(),
                    uznano=(novy == "vyrizeno" and zpusob != "zamitnuto") if s["druh"] == "reklamace" else None)
        if "naklady" in f:
            sady["naklady"] = _dec(f.get("naklady"), "Náklady")
        text += f" – {ZPUSOBY[zpusob]}" + (f": {vyrizeni}" if vyrizeni else "")
    elif novy in OTEVRENE and s["stav"] not in OTEVRENE:
        sady.update(vyrizeno=None, zpusob_vyrizeni="", uznano=None)
    elif novy == "zruseno":
        duvod = (f.get("duvod") or "").strip()[:500]
        if duvod:
            text += f" – {duvod}"
    conn.execute(f"UPDATE servisni_pripad SET {', '.join(k + ' = %s' for k in sady)}, zmeneno = now() WHERE id = %s",
                 [*sady.values(), s["id"]])
    udalost(conn, s["id"], kdo, text)
    audit.zapis(conn, kdo, "servis", cislo, "zmena", {"stav": s["stav"]}, {k: str(v) for k, v in sady.items()})
    _kalendar(conn, kdo, pripad(conn, cislo))


def prirad_cetu(conn, kdo, cislo, ceta_id, zaklad=None):
    """Přidělí zásah četě (nebo ho odebere: ceta_id None) a pošle jí e-mail a SMS s odkazem do portálu."""
    from . import brany, montaze, sms
    s = pripad(conn, cislo, zamknout=True)
    if s["stav"] not in OTEVRENE:
        raise HTTPException(status_code=409, detail="Četu jde přidělit jen otevřenému záznamu.")
    if not ceta_id:
        conn.execute("UPDATE servisni_pripad SET ceta_id = NULL, zmeneno = now() WHERE id = %s", (s["id"],))
        udalost(conn, s["id"], kdo, "Četa odebrána")
        return []
    c = conn.execute("SELECT * FROM zdroj WHERE id = %s AND druh = 'ceta' AND aktivni", (ceta_id,)).fetchone()
    if c is None:
        raise HTTPException(status_code=400, detail="Vyberte aktivní četu.")
    conn.execute("UPDATE servisni_pripad SET ceta_id = %s, stav = CASE WHEN stav = 'prijato' THEN 'v_reseni' ELSE stav END, "
                 "zmeneno = now() WHERE id = %s", (c["id"], s["id"]))
    odkaz = f"{(zaklad or montaze.zaklad_url()).rstrip('/')}/portal/servis/{cislo}"
    sk = c["jazyk"] == "sk"
    co = ("reklamácia" if sk else "reklamace") if s["druh"] == "reklamace" else ("servisný zásah" if sk else "servisní zásah")
    termin = _d(s["termin"]) if s["termin"] else ("dohodou")
    text = (f"WOOD FORTE: pridelený {co} {cislo}, {s['misto'] or s['firma']}, termín {termin}. Detail: {odkaz}" if sk else
            f"WOOD FORTE: přidělen {co} {cislo}, {s['misto'] or s['firma']}, termín {termin}. Detail: {odkaz}")
    kanaly = []
    if c["email"] and brany.graph_zapnuto():
        predmet = (f"Pridelený {co} {cislo}" if sk else f"Přidělen {co} {cislo}")
        try:
            brany.email_odesli(brany.sestav_email(c["email"], predmet, f"<p>{escape(text)}</p><p>{escape(s['popis'] or '')}</p>",
                                                  text + "\n\n" + (s["popis"] or ""), "WOOD FORTE – servis"))
            conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'servis')", (c["email"], predmet))
            kanaly.append("e-mail")
        except brany.ChybaBrany as e:
            kanaly.append(f"e-mail chyba: {str(e)[:100]}")
    if c["telefon"] and sms.telefon(c["telefon"]):
        try:
            sms.zarad(conn, kdo, c["telefon"], text, ucel="provozni", podepsat=False)
            kanaly.append("SMS")
        except HTTPException as e:
            kanaly.append(f"SMS chyba: {e.detail}")
    udalost(conn, s["id"], kdo, f"Přidělena četa {c['nazev']} ({', '.join(kanaly) or 'bez zprávy – brány vypnuté'})")
    audit.zapis(conn, kdo, "servis", cislo, "zmena", {"ceta": s["ceta_nazev"]}, {"ceta": c["nazev"]})
    return kanaly


def hlaseni_cety(conn, ceta, cislo, hotovo, hlaseni):
    s = pripad(conn, cislo, zamknout=True)
    if s["ceta_id"] != ceta["id"]:
        raise HTTPException(status_code=403, detail="Zásah vám není přidělen.")
    hlaseni = (hlaseni or "").strip()[:3000]
    conn.execute("UPDATE servisni_pripad SET hlaseni = %s, zmeneno = now() WHERE id = %s", (hlaseni, s["id"]))
    udalost(conn, s["id"], f"četa {ceta['nazev']}", ("Četa hlásí HOTOVO" if hotovo else "Hlášení čety") +
            (f": {hlaseni}" if hlaseni else ""))
    if hotovo:
        _oznam(conn, s, f"{cislo}: četa {ceta['nazev']} hlásí hotovo",
               f"Četa {ceta['nazev']} hlásí dokončení zásahu {cislo} ({s['firma']})." + (f" Hlášení: {hlaseni}" if hlaseni else "")
               + " Zkontrolujte a záznam vyřiďte.")


def pridej_fotky(conn, kdo, cislo, soubory):
    s = pripad(conn, cislo, zamknout=True)
    n = 0
    for nazev, mime, data in soubory:
        if not data:
            continue
        if not (mime or "").startswith("image/"):
            raise HTTPException(status_code=400, detail="Nahrávat jde jen fotky.")
        if len(data) > MAX_FOTO:
            raise HTTPException(status_code=400, detail="Fotka je větší než 12 MB.")
        fid = conn.execute("INSERT INTO servis_foto (pripad_id, data, mime, nazev, vytvoril) VALUES (%s, %s, %s, %s, %s) "
                           "RETURNING id", (s["id"], data, mime, (nazev or "foto.jpg")[:200], kdo)).fetchone()["id"]
        from . import disk, disk_zapis
        disk.na_pozadi(disk_zapis.servis_foto, fid, conn=conn)
        n += 1
    if n:
        udalost(conn, s["id"], kdo, f"Nahráno fotek: {n}")
    return n


def smaz_fotku(conn, kdo, cislo, fid):
    s = pripad(conn, cislo)
    if conn.execute("DELETE FROM servis_foto WHERE id = %s AND pripad_id = %s", (fid, s["id"])).rowcount:
        udalost(conn, s["id"], kdo, "Smazána fotka")


def pro_cetu(conn, ceta_id):
    """Otevřené zásahy přidělené četě (portál)."""
    return [dict(r, stav_nazev=STAVY[r["stav"]]) for r in conn.execute(
        "SELECT cislo, druh, stav, nazev, misto, termin FROM servisni_pripad WHERE ceta_id = %s AND stav = ANY(%s) "
        "ORDER BY termin NULLS LAST, id", (ceta_id, list(OTEVRENE))).fetchall()]


def naklady_zakazky(conn, zakazka_id):
    """Náklady reklamací a záručního servisu zakázky v Kč (vyhodnocení zakázky)."""
    r = conn.execute("SELECT count(*) AS n, sum(naklady) FILTER (WHERE mena = 'CZK') AS czk, "
                     "count(*) FILTER (WHERE mena <> 'CZK' AND naklady IS NOT NULL) AS cizi FROM servisni_pripad "
                     "WHERE zakazka_id = %s AND stav <> 'zruseno' AND NOT placeny AND naklady IS NOT NULL", (zakazka_id,)).fetchone()
    return (Decimal(str(r["czk"] or 0)), r["cizi"]) if r["n"] else (None, 0)


# --- kalendář a oznámení ----------------------------------------------------------------------------------------

def _kalendar(conn, kdo, s):
    from . import aktivity
    from .pravidla import PRAHA
    if s["aktivita_id"] and (not s["termin"] or s["stav"] not in OTEVRENE):
        stav = "hotovo" if s["stav"] in ("vyrizeno", "zamitnuto") else "zruseno"
        conn.execute("UPDATE aktivita SET stav = %s, zmeneno = now() WHERE id = %s AND stav = 'otevreno'", (stav, s["aktivita_id"]))
        return
    if not s["termin"] or s["stav"] not in OTEVRENE:
        return
    typ = conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = 'typ_udalosti' AND kod = 'servis'").fetchone()
    resitel = s["resitel"] or s["vytvoril"]
    autor = kdo if "@" in (kdo or "") else s["vytvoril"]
    d = {"druh": "udalost", "typ_id": typ["id"] if typ else None,
         "nazev": f"{DRUHY[s['druh']]} {s['cislo']} – {s['firma']}" + (f" ({s['ceta_nazev']})" if s["ceta_nazev"] else ""),
         "popis": (s["popis"] or "")[:2000], "zacatek": dt.datetime.combine(s["termin"], dt.time(0, 0), PRAHA),
         "konec": dt.datetime.combine(s["termin"], dt.time(23, 59), PRAHA), "cely_den": True, "misto": (s["misto"] or "")[:300],
         "firma_id": s["firma_id"], "zakazka_id": s["zakazka_id"], "resitel": resitel}
    if s["aktivita_id"] and conn.execute("SELECT 1 FROM aktivita WHERE id = %s", (s["aktivita_id"],)).fetchone():
        aktivity.uprav(conn, autor, s["aktivita_id"], {**d, "stav": "otevreno"})
    else:
        vazby = [("zakazka", s["zakazka_id"], s["zakazka_cislo"])] if s["zakazka_id"] else []
        aid = aktivity.zaloz(conn, autor, {**d, "_vazby": vazby})
        conn.execute("UPDATE servisni_pripad SET aktivita_id = %s WHERE id = %s", (aid, s["id"]))


def _oznam(conn, s, predmet, text):
    from . import brany, montaze
    if not brany.graph_zapnuto():
        return
    odkaz = f"{montaze.zaklad_url()}{URL[s['druh']]}/{s['cislo']}"
    for adresa in {e for e in (s["resitel"], s["vytvoril"]) if e and "@" in e}:
        try:
            brany.email_odesli(brany.sestav_email(adresa, predmet, f"<p>{escape(text)}</p><p><a href=\"{odkaz}\">{odkaz}</a></p>",
                                                  f"{text}\n\n{odkaz}", "WOOD FORTE ERP"))
        except brany.ChybaBrany:
            pass


# --- potvrzení klientovi ----------------------------------------------------------------------------------------

def potvrzeni_text(s, druh_potvrzeni, firma_nazev):
    """Text potvrzení o přijetí / vyřízení reklamace (tisk i e-mail) → (předmět, odstavce)."""
    if druh_potvrzeni == "prijeti":
        predmet = f"Potvrzení o přijetí reklamace {s['cislo']}"
        odst = [f"Potvrzujeme, že dne {_d(s['prijato'])} jste u společnosti {firma_nazev} uplatnili reklamaci"
                + (f" ({s['zpusob_uplatneni']})" if s["zpusob_uplatneni"] else "") + ".",
                f"Předmět reklamace: {s['nazev']}" + (f" – zakázka {s['zakazka_cislo']}" if s["zakazka_cislo"] else ""),
                f"Popis vady: {s['popis'] or '—'}",
                f"Požadovaný způsob vyřízení: {s['pozadavek'] or '—'}"]
        if s["lhuta"]:
            odst.append(f"Reklamaci vyřídíme nejpozději do {_d(s['lhuta'])}." +
                        (" (zákonná lhůta 30 dnů od uplatnění)" if s["spotrebitel"] else ""))
        odst.append("O vyřízení vás budeme informovat.")
    else:
        predmet = f"Potvrzení o vyřízení reklamace {s['cislo']}"
        odst = [f"Reklamaci {s['cislo']} ({s['nazev']}) uplatněnou dne {_d(s['prijato'])} jsme vyřídili dne {_d(s['vyrizeno'])}.",
                f"Způsob vyřízení: {ZPUSOBY.get(s['zpusob_vyrizeni'], '—')}"
                + (f" – {s['vyrizeni']}" if s["vyrizeni"] else "") + "."]
        if s["vyrizeno"] and s["prijato"]:
            odst.append(f"Doba vyřízení: {(s['vyrizeno'] - s['prijato']).days} dní.")
        if s["stav"] == "zamitnuto":
            odst.append("S vyřízením reklamace nemusíte souhlasit; máte právo obrátit se na soud nebo, jste-li spotřebitel, "
                        "na Českou obchodní inspekci (mimosoudní řešení spotřebitelských sporů, www.coi.cz).")
    return predmet, odst


def posli_potvrzeni(conn, kdo, cislo, druh_potvrzeni, firma_nazev):
    from . import brany
    s = pripad(conn, cislo)
    if s["druh"] != "reklamace":
        raise HTTPException(status_code=400, detail="Potvrzení se vydává jen k reklamaci.")
    if druh_potvrzeni == "vyrizeni" and s["stav"] not in ("vyrizeno", "zamitnuto"):
        raise HTTPException(status_code=409, detail="Reklamace ještě není vyřízená.")
    komu = s["kontakt_email"] or s["firma_email"]
    if not komu:
        raise HTTPException(status_code=400, detail="Klient nemá e-mail – potvrzení vytiskněte.")
    if not brany.graph_zapnuto():
        raise HTTPException(status_code=409, detail="Odesílání e-mailů (Microsoft 365) není zapnuté – potvrzení vytiskněte.")
    predmet, odst = potvrzeni_text(s, druh_potvrzeni, firma_nazev)
    html = "".join(f"<p>{escape(o)}</p>" for o in ["Dobrý den,", *odst, f"S pozdravem\n{firma_nazev}"])
    text = "\n\n".join(["Dobrý den,", *odst, f"S pozdravem\n{firma_nazev}"])
    try:
        brany.email_odesli(brany.sestav_email(komu, predmet, html, text, firma_nazev or "WOOD FORTE"))
    except brany.ChybaBrany as e:
        raise HTTPException(status_code=502, detail=f"E-mail se nepodařilo odeslat: {e}")
    conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'reklamace')", (komu, predmet))
    udalost(conn, s["id"], kdo, f"Klientovi odesláno {predmet.lower()} ({komu})")
    return komu
