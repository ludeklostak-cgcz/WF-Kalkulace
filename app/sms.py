"""SMS (Luděk 11. 12. 2026): odchozí fronta (pravidlo času odesílání), doručenky, příchozí odpovědi, STOP, šablony.

Odeslat = zařadit do fronty s časem „nejdříve“ podle pravidla (8–18, pracovní dny, svátky podle čísla +420 / +421).
Frontu zpracovává /api/fronta/zpracuj (plánovač každou minutu) nebo tlačítko „Zpracovat frontu“.
Odpověď STOP na marketingovou SMS číslo odhlásí (marketing_odhlaseni, kanál sms).
"""
import datetime as dt
import re

from fastapi import HTTPException

from . import audit, brany, pravidla

STAVY = {"fronta": "ve frontě", "odesila": "odesílá se", "odeslano": "odesláno", "doruceno": "doručeno",
         "chyba": "chyba", "zruseno": "zrušeno", "prijato": "přijato"}
UCELY = {"obchodni": "obchodní", "marketing": "marketing", "pripominka": "připomínka", "provozni": "provozní"}
STOP = {"STOP", "STOP SMS", "ODHLASIT", "ODHLÁSIT", "NE"}
MAX_ZNAKU = 612
_GSM = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
           "¿abcdefghijklmnopqrstuvwxyzäöñüà^{}\\[~]|€")


def telefon(t, zeme="CZ"):
    """Normalizace na +420… / +421…; neplatné → None."""
    t = re.sub(r"[^\d+]", "", t or "")
    if t.startswith("00"):
        t = "+" + t[2:]
    if re.fullmatch(r"\d{9}", t):
        t = ("+421" if zeme == "SK" else "+420") + t
    return t if re.fullmatch(r"\+\d{11,14}", t) else None


def pocet_sms(text):
    """Počet SMS (GSM 160/153, s diakritikou Unicode 70/67)."""
    n = len(text or "")
    if all(c in _GSM for c in text or ""):
        return 1 if n <= 160 else -(-n // 153)
    return 1 if n <= 70 else -(-n // 67)


def odhlasen(conn, cislo):
    return bool(conn.execute("SELECT 1 FROM marketing_odhlaseni WHERE kanal = 'sms' AND adresa = %s", (cislo,)).fetchone())


def podpis(autor=None):
    """Podpis SMS podle pravidla „Podpis SMS“: autor = {jmeno, telefon, email} → osobní podpis, jinak podpis firmy."""
    if not pravidla.plati("sms_podpis"):
        return ""
    if not autor:
        return (pravidla.hodnota("sms_podpis", "spolecny") or "").strip()
    t = pravidla.hodnota("sms_podpis", "osobni") or ""
    tel = (autor.get("telefon") or "").strip()
    c = telefon(tel)
    if c and len(c) == 13:                                    # +420603111222 → +420 603 111 222
        c = f"{c[:4]} {c[4:7]} {c[7:10]} {c[10:]}"
    tel = c or tel
    if not tel:
        t = re.sub(r"[,;\s]*(tel\.?|telefon|mob\.?)[:\s]*\{telefon\}", "", t)
    t = t.replace("{jmeno}", autor.get("jmeno") or "").replace("{telefon}", tel).replace("{email}", autor.get("email") or "")
    return " ".join(t.split())


def s_podpisem(text, autor=None):
    p = podpis(autor)
    if not p or p in text:
        return text
    return text.rstrip() + "\n" + p


def autor_sms(conn, email):
    """Údaje uživatele pro osobní podpis SMS."""
    r = conn.execute("SELECT email, jmeno, telefon FROM uzivatel WHERE email = %s", (email,)).fetchone()
    return {"email": email, "jmeno": (r or {}).get("jmeno") or email, "telefon": (r or {}).get("telefon") or ""}


def zarad(conn, kdo, cislo, text, ucel="obchodni", firma_id=None, osoba_id=None, poptavka_id=None, kampan_id=None,
          ted=None, podepsat=True, autor=None):
    """Zařadí SMS do fronty; vrací id. Čas odeslání podle pravidla (zobrazí se uživateli).
    podepsat: doplní podpis podle pravidla „Podpis SMS“ (autor = osobní podpis); připomínky se nepodepisují."""
    c = telefon(cislo)
    if not c:
        raise HTTPException(status_code=400, detail=f"Telefon {cislo} není platné číslo.")
    text = (text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Napište text SMS.")
    if podepsat and ucel not in ("pripominka", "provozni"):
        text = s_podpisem(text, autor)
    if len(text) > MAX_ZNAKU:
        raise HTTPException(status_code=400, detail=f"SMS je moc dlouhá (max. {MAX_ZNAKU} znaků).")
    if ucel not in UCELY:
        raise HTTPException(status_code=400, detail="Neplatný účel SMS.")
    if ucel == "marketing" and odhlasen(conn, c):
        raise HTTPException(status_code=409, detail=f"Číslo {c} je odhlášené z marketingových SMS.")
    _, kdy = pravidla.sms_okno(ted=ted, zeme=pravidla.zeme_z_telefonu(c))
    sid = conn.execute("INSERT INTO sms_zprava (smer, telefon, text, stav, ucel, naplanovano, firma_id, osoba_id, "
                       "poptavka_id, kampan_id, vytvoril) VALUES ('out', %s, %s, 'fronta', %s, %s, %s, %s, %s, %s, %s) "
                       "RETURNING id", (c, text, ucel, kdy, firma_id, osoba_id, poptavka_id, kampan_id, kdo)).fetchone()["id"]
    if ucel != "marketing":
        audit.zapis(conn, kdo, "sms", sid, "zalozeni", None, {"telefon": c, "ucel": ucel, "naplanovano": kdy.isoformat()})
    return sid


def zprava(conn, sid):
    z = conn.execute(_SELECT + " WHERE s.id = %s", (sid,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="SMS nenalezena.")
    return z


def zrus(conn, kdo, sid):
    z = zprava(conn, sid)
    if z["stav"] not in ("fronta", "chyba"):
        raise HTTPException(status_code=409, detail="Zrušit jde jen SMS ve frontě nebo s chybou.")
    conn.execute("UPDATE sms_zprava SET stav = 'zruseno' WHERE id = %s", (sid,))
    audit.zapis(conn, kdo, "sms", sid, "zruseni", {"stav": z["stav"]}, {"stav": "zruseno"})


def znovu(conn, kdo, sid):
    z = zprava(conn, sid)
    if z["stav"] != "chyba":
        raise HTTPException(status_code=409, detail="Znovu jde odeslat jen SMS s chybou.")
    _, kdy = pravidla.sms_okno(zeme=pravidla.zeme_z_telefonu(z["telefon"]))
    conn.execute("UPDATE sms_zprava SET stav = 'fronta', chyba = '', naplanovano = %s WHERE id = %s", (kdy, sid))


_SELECT = ("SELECT s.*, z.nazev AS firma, o.jmeno AS osoba, p.cislo AS poptavka_cislo, k.nazev AS kampan, "
           "coalesce(nullif(u.jmeno, ''), s.vytvoril) AS kdo_jmeno FROM sms_zprava s "
           "LEFT JOIN zakaznik z ON z.id = s.firma_id LEFT JOIN osoba o ON o.id = s.osoba_id "
           "LEFT JOIN poptavka p ON p.id = s.poptavka_id LEFT JOIN kampan k ON k.id = s.kampan_id "
           "LEFT JOIN uzivatel u ON u.email = s.vytvoril")


def seznam(conn, smer="out", stav="", q="", firma_id=None, limit=300):
    podm, arg = ["s.smer = %(smer)s"], {"smer": smer, "l": limit}
    if stav:
        podm.append("s.stav = %(stav)s")
        arg["stav"] = stav
    if firma_id:
        podm.append("(s.firma_id = %(f)s OR s.telefon IN (SELECT x.tel FROM (SELECT regexp_replace(k.telefon, '[^0-9+]', '', 'g') AS tel "
                    "FROM kontakt k WHERE k.zakaznik_id = %(f)s UNION SELECT regexp_replace(telefon, '[^0-9+]', '', 'g') "
                    "FROM zakaznik WHERE id = %(f)s) x WHERE x.tel <> ''))")
        arg["f"] = firma_id
    if q:
        podm.append("(s.telefon LIKE %(c)s OR s.text ILIKE %(v)s OR z.nazev ILIKE %(v)s OR o.jmeno ILIKE %(v)s)")
        arg.update(v=f"%{q}%", c=f"%{re.sub(r'[^0-9]', '', q) or q}%")
    return conn.execute(_SELECT + " WHERE " + " AND ".join(podm) + " ORDER BY s.vytvoreno DESC LIMIT %(l)s", arg).fetchall()


def firma_dle_telefonu(conn, cislo):
    """(firma_id, osoba_id) podle čísla v kontaktech / firmách."""
    holy = re.sub(r"\D", "", cislo or "")[-9:]
    if len(holy) < 9:
        return None, None
    r = conn.execute("SELECT k.zakaznik_id, k.osoba_id FROM kontakt k WHERE right(regexp_replace(k.telefon, '\\D', '', 'g'), 9) = %s "
                     "UNION ALL SELECT k.zakaznik_id, o.id FROM osoba o JOIN kontakt k ON k.osoba_id = o.id "
                     "WHERE right(regexp_replace(o.telefon, '\\D', '', 'g'), 9) = %s LIMIT 1", (holy, holy)).fetchone()
    if r:
        return r["zakaznik_id"], r["osoba_id"]
    r = conn.execute("SELECT id FROM zakaznik WHERE right(regexp_replace(telefon, '\\D', '', 'g'), 9) = %s LIMIT 1",
                     (holy,)).fetchone()
    return (r["id"], None) if r else (None, None)


def prijmi(conn, cislo, text, gosms_id=None, odpoved_na=None, kdy=None):
    """Příchozí SMS (odpověď). STOP = odhlášení z marketingu. Vrací id, nebo None (duplicita)."""
    c = telefon(cislo) or cislo
    firma_id, osoba_id = firma_dle_telefonu(conn, c)
    r = conn.execute("INSERT INTO sms_zprava (smer, telefon, text, stav, gosms_id, odpoved_na, firma_id, osoba_id, vytvoreno) "
                     "VALUES ('in', %s, %s, 'prijato', %s, %s, %s, %s, coalesce(%s, now())) ON CONFLICT DO NOTHING RETURNING id",
                     (c, text.strip(), gosms_id, odpoved_na, firma_id, osoba_id, kdy)).fetchone()
    if r and text.strip().upper().rstrip(".!") in STOP:
        conn.execute("INSERT INTO marketing_odhlaseni (kanal, adresa, zdroj) VALUES ('sms', %s, 'odpověď STOP') "
                     "ON CONFLICT DO NOTHING", (c,))
    return r["id"] if r else None


def neprectene(conn):
    return conn.execute("SELECT count(*) AS n FROM sms_zprava WHERE smer = 'in' AND NOT precteno").fetchone()["n"]


def precteno(conn, sid):
    conn.execute("UPDATE sms_zprava SET precteno = true WHERE id = %s AND smer = 'in'", (sid,))


# --- šablony

def sablony(conn, jen_aktivni=True):
    return conn.execute("SELECT * FROM sms_sablona" + (" WHERE aktivni" if jen_aktivni else "") + " ORDER BY nazev").fetchall()


def sablona_uloz(conn, kdo, f, sid=None):
    nazev, text = (f.get("nazev") or "").strip()[:100], (f.get("text") or "").strip()[:MAX_ZNAKU]
    if not nazev or not text:
        raise HTTPException(status_code=400, detail="Vyplňte název a text šablony.")
    aktivni = bool(f.get("aktivni")) if f.get("aktivni_pole") else True
    if sid:
        conn.execute("UPDATE sms_sablona SET nazev = %s, text = %s, aktivni = %s WHERE id = %s", (nazev, text, aktivni, sid))
    else:
        sid = conn.execute("INSERT INTO sms_sablona (nazev, text, vytvoril) VALUES (%s, %s, %s) RETURNING id",
                           (nazev, text, kdo)).fetchone()["id"]
    audit.zapis(conn, kdo, "sms_sablona", sid, "zmena", None, {"nazev": nazev, "text": text, "aktivni": aktivni})
    return sid


def dosad(text, hodnoty):
    """{klic} → hodnota (neznámé zůstanou)."""
    return re.sub(r"\{(\w+)\}", lambda m: str(hodnoty.get(m.group(1), m.group(0))), text or "")


# --- zpracování fronty

def zpracuj_frontu(conn, limit=30, ted=None):
    """Odešle SMS, kterým nastal čas (a pravidlo je pustí). Vrací (odesláno, chyb, odloženo)."""
    if not brany.gosms_zapnuto():
        return 0, 0, 0
    ted = ted or dt.datetime.now(pravidla.PRAHA)
    odeslano = chyb = odlozeno = 0
    rows = conn.execute("SELECT id, telefon, text FROM sms_zprava WHERE stav = 'fronta' AND naplanovano <= %s "
                        "ORDER BY naplanovano, id LIMIT %s FOR UPDATE SKIP LOCKED", (ted, limit)).fetchall()
    for z in rows:
        smi, kdy = pravidla.sms_okno(ted=ted, zeme=pravidla.zeme_z_telefonu(z["telefon"]))
        if not smi:
            conn.execute("UPDATE sms_zprava SET naplanovano = %s WHERE id = %s", (kdy, z["id"]))
            odlozeno += 1
            continue
        try:
            gid = brany.sms_odesli(z["telefon"], z["text"])
            conn.execute("UPDATE sms_zprava SET stav = 'odeslano', odeslano = now(), gosms_id = %s, chyba = '' WHERE id = %s",
                         (gid, z["id"]))
            odeslano += 1
        except Exception as e:                           # noqa: BLE001 – chyba jedné SMS nesmí shodit celou frontu
            conn.execute("UPDATE sms_zprava SET stav = 'chyba', chyba = %s WHERE id = %s",
                         ((str(e) if isinstance(e, brany.ChybaBrany) else f"{type(e).__name__}: {e}")[:500], z["id"]))
            chyb += 1
    return odeslano, chyb, odlozeno


def aktualizuj_stavy(conn, limit=40):
    """Doručenky a odpovědi u SMS odeslaných za poslední 3 dny."""
    if not brany.gosms_zapnuto():
        return 0, 0
    doruceno = prijato = 0
    for z in conn.execute("SELECT id, gosms_id FROM sms_zprava WHERE smer = 'out' AND gosms_id IS NOT NULL "
                          "AND stav IN ('odeslano', 'doruceno') AND odeslano > now() - interval '3 days' "
                          "ORDER BY odeslano DESC LIMIT %s", (limit,)).fetchall():
        try:
            dor, odpovedi = brany.sms_detail(z["gosms_id"])
        except Exception:                                # noqa: BLE001 – doručenka se zkusí příště
            continue
        if dor and conn.execute("UPDATE sms_zprava SET stav = 'doruceno', doruceno = coalesce(doruceno, now()) "
                                "WHERE id = %s AND stav = 'odeslano'", (z["id"],)).rowcount:
            doruceno += 1
        for tel, text in odpovedi:
            if prijmi(conn, tel, text, gosms_id=z["gosms_id"], odpoved_na=z["id"]):
                prijato += 1
    return doruceno, prijato
