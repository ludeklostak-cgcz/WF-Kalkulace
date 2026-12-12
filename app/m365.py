"""Synchronizace pošty a kalendáře s Microsoft 365 (Microsoft Graph, oprávnění aplikace omezená v Exchange
na rozsah „WF ERP schranky“ – schránky @wood-forte.eu a @comfort-group.cz).

Které schránky se synchronizují, určuje aplikace: tabulka schranka (u uživatele nebo společná), přepínače
Pošta a Kalendář. Běží s frontou (/api/fronta/zpracuj každých 5 minut) nebo tlačítkem „Synchronizovat teď“.

POŠTA – načítají se nové e-maily (od posledního kurzoru, napoprvé POSTA_ZPET_DNI dní zpět). Uloží se jen ty,
které jde přiřadit: adresa protistrany (mimo vlastní domény) patří firmě / osobě v CRM, nebo je v předmětu
číslo poptávky, OP, zakázky (P-26-0001, OWF-26-0001, Z-26-0001). Soukromé a interní e-maily se neukládají.
Stejný e-mail ve dvou schránkách = jeden záznam (Internet Message-ID).

KALENDÁŘ – obousměrně:
- z aplikace: událost (ne úkol), jejíž řešitel má schránku se zapnutým kalendářem, se zapíše / upraví v jeho
  Outlooku; zrušená se smaže. Odešle se vše, co se změnilo od poslední shody (aktivita.zmeneno > outlook_sync).
- z Outlooku: události v okně −7 až +180 dní; nová schůzka = nová událost v aplikaci (řešitel = majitel schránky,
  firma podle účastníků), změna času / názvu / místa se propíše, smazaná nebo zrušená = událost zrušena.
"""
import datetime as dt
import html
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import audit, brany, db

PRAHA = ZoneInfo("Europe/Prague")
POSTA_ZPET_DNI = 30
POSTA_MAX_NA_BEH = 200
KAL_OD_DNI, KAL_DO_DNI = 7, 180
KAL_MAX = 500
CISLO = re.compile(r"\b(OWF|P|Z)-(\d{2})-(\d{4})\b", re.I)
_SEL_POSTA = ("id,internetMessageId,conversationId,subject,bodyPreview,body,from,toRecipients,ccRecipients,"
              "receivedDateTime,hasAttachments,webLink,isDraft")
_SEL_KAL = "id,iCalUId,subject,start,end,isAllDay,location,bodyPreview,attendees,organizer,sensitivity,isCancelled,lastModifiedDateTime"


def vlastni_domeny():
    from . import nastaveni
    d = {x.lower() for x in nastaveni.povolene_domeny()}
    return d | {"wood-forte.eu", "comfort-group.cz"}


def _je_interni(adresa):
    return adresa.split("@")[-1].lower() in vlastni_domeny()


def _chyba_srozumitelne(e):
    t = str(e)
    if t.startswith("HTTP 403") or "ErrorAccessDenied" in t:
        return ("Aplikace nemá ke schránce přístup – schránka musí být v rozsahu „WF ERP schranky“ v Exchange "
                "(domény wood-forte.eu a comfort-group.cz).")
    if t.startswith("HTTP 404") or "MailboxNotEnabledForRESTAPI" in t or "ResourceNotFound" in t:
        return "Schránka v Microsoft 365 neexistuje nebo nemá Exchange Online."
    return t[:400]


# ---------------------------------------------------------------- schránky

def schranky(conn, uzivatel=None):
    podm, arg = "", []
    if uzivatel is not None:
        podm, arg = " WHERE s.uzivatel = %s", [uzivatel]
    return conn.execute(
        "SELECT s.*, coalesce(nullif(u.jmeno, ''), s.uzivatel) AS uzivatel_jmeno, "
        "(SELECT count(*) FROM email_zprava e WHERE e.schranka_id = s.id) AS emailu, "
        "(SELECT count(*) FROM aktivita a WHERE a.outlook_schranka_id = s.id AND a.stav <> 'zruseno') AS udalosti "
        "FROM schranka s LEFT JOIN uzivatel u ON u.email = s.uzivatel" + podm +
        " ORDER BY s.uzivatel NULLS FIRST, s.adresa", arg).fetchall()


def schranka(conn, sid):
    s = conn.execute("SELECT * FROM schranka WHERE id = %s", (sid,)).fetchone()
    if not s:
        raise HTTPException(status_code=404, detail="Schránka nenalezena.")
    return s


def pridej(conn, kdo, adresa, uzivatel=None, posta=True, kalendar=True):
    adresa = (adresa or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", adresa):
        raise HTTPException(status_code=400, detail="Zadejte platnou e-mailovou adresu schránky.")
    if adresa.split("@")[1] not in vlastni_domeny():
        raise HTTPException(status_code=400, detail="Synchronizovat jde jen firemní schránky "
                                                    f"({', '.join(sorted(vlastni_domeny()))}).")
    if uzivatel and not conn.execute("SELECT 1 FROM uzivatel WHERE email = %s", (uzivatel,)).fetchone():
        raise HTTPException(status_code=400, detail="Uživatel nenalezen.")
    if conn.execute("SELECT 1 FROM schranka WHERE adresa = %s", (adresa,)).fetchone():
        raise HTTPException(status_code=409, detail=f"Schránka {adresa} už je přidaná.")
    sid = conn.execute("INSERT INTO schranka (adresa, uzivatel, posta, kalendar, vytvoril) VALUES (%s, %s, %s, %s, %s) "
                       "RETURNING id", (adresa, uzivatel or None, posta, kalendar, kdo)).fetchone()["id"]
    audit.zapis(conn, kdo, "schranka", sid, "zalozeni", None, {"adresa": adresa, "uzivatel": uzivatel,
                                                               "posta": posta, "kalendar": kalendar})
    return sid


def nastav(conn, kdo, sid, posta, kalendar):
    s = schranka(conn, sid)
    conn.execute("UPDATE schranka SET posta = %s, kalendar = %s WHERE id = %s", (posta, kalendar, sid))
    audit.zapis(conn, kdo, "schranka", sid, "zmena", {"posta": s["posta"], "kalendar": s["kalendar"]},
                {"posta": posta, "kalendar": kalendar})


def odeber(conn, kdo, sid):
    s = schranka(conn, sid)
    conn.execute("UPDATE aktivita SET outlook_schranka_id = NULL WHERE outlook_schranka_id = %s", (sid,))
    conn.execute("DELETE FROM schranka WHERE id = %s", (sid,))
    audit.zapis(conn, kdo, "schranka", sid, "smazani", {"adresa": s["adresa"]}, None)


def over(conn, sid):
    """Zkusí poštu i kalendář; vrací (pošta_ok, kalendář_ok, text)."""
    s = schranka(conn, sid)
    a = s["adresa"]
    vysl = []
    for nazev, cesta in (("pošta", f"/users/{a}/messages?$top=1&$select=id"),
                         ("kalendář", f"/users/{a}/events?$top=1&$select=id")):
        try:
            brany.graph("GET", cesta)
            vysl.append((nazev, True, "v pořádku"))
        except brany.ChybaBrany as e:
            vysl.append((nazev, False, _chyba_srozumitelne(e)))
    ok = all(v[1] for v in vysl)
    conn.execute("UPDATE schranka SET stav = %s, chyba = %s WHERE id = %s",
                 ("ok" if ok else "chyba", "" if ok else "; ".join(f"{n}: {t}" for n, o, t in vysl if not o), sid))
    return vysl[0][1], vysl[1][1], " · ".join(f"{n}: {t}" for n, _, t in vysl)


# ---------------------------------------------------------------- přiřazení e-mailu

def prirad(conn, adresy, predmet):
    """(firma_id, osoba_id, poptavka_id, zakazka_id, jak) – podle čísla v předmětu, jinak podle adres protistrany."""
    firma = osoba = poptavka = zakazka = None
    jak = ""
    for m in CISLO.finditer(predmet or ""):
        kod = f"{m.group(1).upper()}-{m.group(2)}-{m.group(3)}"
        if kod.startswith("Z-"):
            r = conn.execute("SELECT z.id, z.poptavka_id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                             "WHERE z.cislo = %s", (kod,)).fetchone()
            if r:
                zakazka, poptavka, firma = r["id"], r["poptavka_id"], r["zakaznik_id"]
        else:
            r = conn.execute("SELECT id, zakaznik_id FROM poptavka WHERE cislo = %s OR kod_op = %s", (kod, kod)).fetchone()
            if r:
                poptavka, firma = r["id"], r["zakaznik_id"]
        if firma:
            jak = "cislo"
            break
    ext = [a for a in adresy if a and not _je_interni(a)]
    for a in ext:
        if osoba:
            break
        r = conn.execute("SELECT k.osoba_id, k.zakaznik_id FROM kontakt k WHERE k.email = %s "
                         "ORDER BY (k.zakaznik_id = %s) DESC, k.hlavni DESC, k.id LIMIT 1", (a, firma or 0)).fetchone()
        if r:
            osoba = r["osoba_id"]
            firma = firma or r["zakaznik_id"]
            jak = jak or "adresa"
            continue
        r = conn.execute("SELECT id FROM osoba WHERE email = %s ORDER BY id LIMIT 1", (a,)).fetchone()
        if r:
            osoba = r["id"]
            if not firma:
                f = conn.execute("SELECT zakaznik_id FROM kontakt WHERE osoba_id = %s ORDER BY hlavni DESC, id LIMIT 1",
                                 (osoba,)).fetchone()
                firma = f["zakaznik_id"] if f else None
            jak = jak or "adresa"
    if not firma:
        for a in ext:
            r = conn.execute("SELECT id FROM zakaznik WHERE lower(email) = %s AND smazano IS NULL ORDER BY id LIMIT 1",
                             (a,)).fetchone()
            if r:
                firma, jak = r["id"], jak or "adresa"
                break
    if firma and not poptavka:                       # jediná otevřená poptávka / zakázka firmy → přiřadit k ní
        p = conn.execute("SELECT id FROM poptavka WHERE zakaznik_id = %s AND stav IN ('nova', 'v_reseni', 'nabidka', 'vyhrano') "
                         "ORDER BY vytvoreno DESC LIMIT 2", (firma,)).fetchall()
        if len(p) == 1:
            poptavka = p[0]["id"]
    if poptavka and not zakazka:
        z = conn.execute("SELECT id FROM zakazka WHERE poptavka_id = %s ORDER BY id DESC LIMIT 1", (poptavka,)).fetchone()
        zakazka = z["id"] if z else None
    return firma, osoba, poptavka, zakazka, jak


def _adr(x):
    return ((x or {}).get("emailAddress") or {}).get("address", "").lower()


def _cas(t):
    if not t:
        return None
    return dt.datetime.fromisoformat(t.replace("Z", "+00:00"))


# ---------------------------------------------------------------- pošta

def synchronizuj_postu(conn, s, ted=None):
    """Načte nové e-maily schránky; vrací (uloženo, přeskočeno)."""
    ted = ted or dt.datetime.now(dt.timezone.utc)
    od = s["posta_od"] or ted - dt.timedelta(days=POSTA_ZPET_DNI)
    cesta = (f"/users/{s['adresa']}/messages?$filter=receivedDateTime ge {od.astimezone(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
             f"&$orderby=receivedDateTime asc&$top=50&$select={_SEL_POSTA}").replace(" ", "%20")
    ulozeno = preskoceno = nacteno = 0
    kurzor = od
    while cesta and nacteno < POSTA_MAX_NA_BEH:
        r = brany.graph("GET", cesta, prefer='outlook.body-content-type="text"')
        for m in r.get("value") or []:
            nacteno += 1
            kdy = _cas(m.get("receivedDateTime")) or ted
            kurzor = max(kurzor, kdy)
            if m.get("isDraft") or not m.get("internetMessageId"):
                continue
            if conn.execute("SELECT 1 FROM email_zprava WHERE internet_message_id = %s", (m["internetMessageId"],)).fetchone():
                continue
            od_a = _adr(m.get("from"))
            komu = [_adr(x) for x in m.get("toRecipients") or []]
            kopie = [_adr(x) for x in m.get("ccRecipients") or []]
            firma, osoba, poptavka, zakazka, jak = prirad(conn, [od_a] + komu + kopie, m.get("subject") or "")
            if not (firma or poptavka or zakazka):
                preskoceno += 1
                continue
            smer = "out" if od_a == s["adresa"] or _je_interni(od_a) else "in"
            conn.execute(
                "INSERT INTO email_zprava (schranka_id, graph_id, internet_message_id, conversation_id, smer, od, od_jmeno, "
                "komu, kopie, predmet, nahled, telo, prilohy, web_link, kdy, firma_id, osoba_id, poptavka_id, zakazka_id, "
                "prirazeno) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (internet_message_id) DO NOTHING",
                (s["id"], m["id"], m["internetMessageId"], m.get("conversationId") or "", smer, od_a,
                 ((m.get("from") or {}).get("emailAddress") or {}).get("name", "")[:200], komu, kopie,
                 (m.get("subject") or "")[:500], (m.get("bodyPreview") or "")[:500],
                 ((m.get("body") or {}).get("content") or "")[:100000], bool(m.get("hasAttachments")),
                 m.get("webLink") or "", kdy, firma, osoba, poptavka, zakazka, jak))
            ulozeno += 1
        cesta = r.get("@odata.nextLink")
    conn.execute("UPDATE schranka SET posta_od = %s, sync_posta = now(), stav = 'ok', chyba = '' WHERE id = %s",
                 (kurzor, s["id"]))
    return ulozeno, preskoceno


def emaily(conn, firma_id=None, poptavka_id=None, zakazka_id=None, osoba_id=None, q="", limit=100):
    podm, arg = [], []
    for sl, v in (("firma_id", firma_id), ("poptavka_id", poptavka_id), ("zakazka_id", zakazka_id), ("osoba_id", osoba_id)):
        if v:
            podm.append(f"e.{sl} = %s"); arg.append(v)
    if q:
        podm.append("(e.predmet ILIKE %s OR e.od ILIKE %s OR e.nahled ILIKE %s OR z.nazev ILIKE %s)"); arg += [f"%{q}%"] * 4
    return conn.execute(
        "SELECT e.id, e.smer, e.od, e.od_jmeno, e.komu, e.predmet, e.nahled, e.prilohy, e.kdy, e.web_link, e.firma_id, "
        "z.nazev AS firma, p.cislo AS poptavka_cislo, zk.cislo AS zakazka_cislo, s.adresa AS schranka "
        "FROM email_zprava e LEFT JOIN zakaznik z ON z.id = e.firma_id LEFT JOIN poptavka p ON p.id = e.poptavka_id "
        "LEFT JOIN zakazka zk ON zk.id = e.zakazka_id LEFT JOIN schranka s ON s.id = e.schranka_id"
        + (" WHERE " + " AND ".join(podm) if podm else "") + " ORDER BY e.kdy DESC LIMIT %s", (*arg, limit)).fetchall()


def email(conn, eid):
    e = conn.execute(
        "SELECT e.*, z.nazev AS firma, o.jmeno AS osoba, p.cislo AS poptavka_cislo, zk.cislo AS zakazka_cislo, "
        "s.adresa AS schranka FROM email_zprava e LEFT JOIN zakaznik z ON z.id = e.firma_id "
        "LEFT JOIN osoba o ON o.id = e.osoba_id LEFT JOIN poptavka p ON p.id = e.poptavka_id "
        "LEFT JOIN zakazka zk ON zk.id = e.zakazka_id LEFT JOIN schranka s ON s.id = e.schranka_id WHERE e.id = %s",
        (eid,)).fetchone()
    if not e:
        raise HTTPException(status_code=404, detail="E-mail nenalezen.")
    return e


def prirad_rucne(conn, kdo, eid, poptavka_cislo="", zakazka_cislo=""):
    email(conn, eid)
    firma = poptavka = zakazka = None
    if zakazka_cislo.strip():
        r = conn.execute("SELECT z.id, z.poptavka_id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                         "WHERE z.cislo = %s", (zakazka_cislo.strip().upper(),)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
        zakazka, poptavka, firma = r["id"], r["poptavka_id"], r["zakaznik_id"]
    elif poptavka_cislo.strip():
        k = poptavka_cislo.strip().upper()
        r = conn.execute("SELECT id, zakaznik_id FROM poptavka WHERE cislo = %s OR kod_op = %s", (k, k)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Poptávka nenalezena.")
        poptavka, firma = r["id"], r["zakaznik_id"]
    else:
        raise HTTPException(status_code=400, detail="Zadejte číslo poptávky / OP nebo zakázky.")
    conn.execute("UPDATE email_zprava SET firma_id = %s, poptavka_id = %s, zakazka_id = %s, prirazeno = 'rucne' "
                 "WHERE id = %s", (firma, poptavka, zakazka, eid))
    audit.zapis(conn, kdo, "email_zprava", eid, "zmena", None, {"poptavka_id": poptavka, "zakazka_id": zakazka})


# ---------------------------------------------------------------- kalendář

def _typ_schuzka(conn):
    r = conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = 'typ_udalosti' AND kod = 'schuzka'").fetchone()
    return r["id"] if r else None


def _udalost_graph(a):
    """Událost aplikace → tělo pro Graph (čas v Europe/Prague)."""
    z = a["zacatek"].astimezone(PRAHA)
    k = (a["konec"] or a["zacatek"] + dt.timedelta(hours=1)).astimezone(PRAHA)
    if a["cely_den"]:
        z = z.replace(hour=0, minute=0, second=0, microsecond=0)
        k = (k.replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1))
    import os
    odkaz = f"{(os.environ.get('VEREJNA_ADRESA') or 'https://intranet.comfort-group.cz').rstrip('/')}/aktivity/{a['id']}"
    popis = (a["popis"] or "") + (f"<p><a href=\"{odkaz}\">Otevřít ve WOOD FORTE ERP</a></p>" if odkaz else "")
    return {"subject": a["nazev"], "body": {"contentType": "HTML", "content": popis},
            "start": {"dateTime": z.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "Europe/Prague"},
            "end": {"dateTime": k.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "Europe/Prague"},
            "isAllDay": bool(a["cely_den"]), "location": {"displayName": a["misto"] or ""},
            "sensitivity": "private" if a["soukroma"] else "normal"}


def odesli_kalendar(conn, s):
    """Události řešitele (majitele schránky) z aplikace do Outlooku. Vrací (zapsáno, smazáno)."""
    zapsano = smazano = 0
    rows = conn.execute(
        "SELECT * FROM aktivita WHERE druh = 'udalost' AND ((resitel = %s AND stav <> 'zruseno') OR outlook_schranka_id = %s) "
        "AND (outlook_sync IS NULL OR zmeneno > outlook_sync) AND zacatek > now() - interval '30 days' "
        "ORDER BY zacatek LIMIT 100", (s["uzivatel"], s["id"])).fetchall()
    for a in rows:
        cizi = a["outlook_schranka_id"] and a["outlook_schranka_id"] != s["id"]
        if cizi:
            continue                                    # patří jiné schránce – vyřídí ji její běh
        if a["stav"] == "zruseno" or a["resitel"] != s["uzivatel"]:
            if a["outlook_id"]:
                try:
                    brany.graph("DELETE", f"/users/{s['adresa']}/events/{a['outlook_id']}")
                except brany.ChybaBrany as e:
                    if not str(e).startswith("HTTP 404"):
                        raise
                smazano += 1
            conn.execute("UPDATE aktivita SET outlook_id = NULL, outlook_schranka_id = NULL, outlook_zmeneno = NULL, "
                         "outlook_sync = greatest(now(), zmeneno) WHERE id = %s", (a["id"],))
            continue
        telo = _udalost_graph(a)
        r = None
        if a["outlook_id"]:
            try:
                r = brany.graph("PATCH", f"/users/{s['adresa']}/events/{a['outlook_id']}", telo)
            except brany.ChybaBrany as e:
                if not str(e).startswith("HTTP 404"):
                    raise
                r = None                                 # v Outlooku smazaná ručně → založit znovu
        if r is None:
            r = brany.graph("POST", f"/users/{s['adresa']}/events", telo)
        conn.execute("UPDATE aktivita SET outlook_id = %s, outlook_schranka_id = %s, outlook_zmeneno = %s, "
                     "outlook_ical = coalesce(%s, outlook_ical), outlook_sync = greatest(now(), zmeneno) WHERE id = %s",
                     (r.get("id") or a["outlook_id"], s["id"], _cas(r.get("lastModifiedDateTime")), r.get("iCalUId"), a["id"]))
        zapsano += 1
    return zapsano, smazano


def nacti_kalendar(conn, s, ted=None):
    """Události z Outlooku do aplikace. Vrací (nové, změněné, zrušené)."""
    ted = ted or dt.datetime.now(dt.timezone.utc)
    od, do = ted - dt.timedelta(days=KAL_OD_DNI), ted + dt.timedelta(days=KAL_DO_DNI)
    cesta = (f"/users/{s['adresa']}/calendarView?startDateTime={od:%Y-%m-%dT%H:%M:%SZ}&endDateTime={do:%Y-%m-%dT%H:%M:%SZ}"
             f"&$select={_SEL_KAL}&$top=100")
    videne, nove, zmenene, zrusene, celkem, uplne = set(), 0, 0, 0, 0, True
    typ = _typ_schuzka(conn)
    while cesta:
        r = brany.graph("GET", cesta, prefer='outlook.timezone="Europe/Prague"')
        for ev in r.get("value") or []:
            celkem += 1
            videne.add(ev["id"])
            zac = _cas_ev(ev.get("start"))
            kon = _cas_ev(ev.get("end"))
            if zac is None:
                continue
            if ev.get("isAllDay") and kon:
                kon = kon - dt.timedelta(minutes=1)
            zmena = _cas(ev.get("lastModifiedDateTime"))
            a = conn.execute("SELECT * FROM aktivita WHERE outlook_id = %s", (ev["id"],)).fetchone()
            if a:
                if ev.get("isCancelled") and a["stav"] == "otevreno":
                    conn.execute("UPDATE aktivita SET stav = 'zruseno', zmeneno = now(), outlook_sync = now(), "
                                 "outlook_zmeneno = %s WHERE id = %s", (zmena, a["id"]))
                    zrusene += 1
                elif zmena and (a["outlook_zmeneno"] is None or zmena > a["outlook_zmeneno"]):
                    zm = {"nazev": (ev.get("subject") or a["nazev"])[:300], "zacatek": zac, "konec": kon or a["konec"],
                          "cely_den": bool(ev.get("isAllDay")),
                          "misto": ((ev.get("location") or {}).get("displayName") or "")[:300]}
                    if any(a[k] != v for k, v in zm.items()):
                        conn.execute("UPDATE aktivita SET nazev = %s, zacatek = %s, konec = %s, cely_den = %s, misto = %s, "
                                     "pripomenuto = CASE WHEN zacatek <> %s THEN NULL ELSE pripomenuto END, "
                                     "zmeneno = now(), outlook_sync = now(), outlook_zmeneno = %s WHERE id = %s",
                                     (zm["nazev"], zm["zacatek"], zm["konec"], zm["cely_den"], zm["misto"], zac, zmena, a["id"]))
                        audit.zapis(conn, "outlook", "aktivita", a["id"], "zmena", None, {"z_outlooku": s["adresa"]})
                        zmenene += 1
                    else:
                        conn.execute("UPDATE aktivita SET outlook_zmeneno = %s WHERE id = %s", (zmena, a["id"]))
                continue
            if ev.get("isCancelled") or not s["uzivatel"]:
                continue
            if ev.get("iCalUId"):                       # stejná schůzka už je z kalendáře jiného uživatele → přidat účastníka
                b = conn.execute("SELECT id, resitel, ucastnici FROM aktivita WHERE outlook_ical = %s", (ev["iCalUId"],)).fetchone()
                if b:
                    if s["uzivatel"] != b["resitel"] and s["uzivatel"] not in (b["ucastnici"] or []):
                        conn.execute("UPDATE aktivita SET ucastnici = array_append(ucastnici, %s) WHERE id = %s",
                                     (s["uzivatel"], b["id"]))
                    continue
            ucastnici = [_adr(x) for x in ev.get("attendees") or []] + [_adr(ev.get("organizer"))]
            firma, osoba, poptavka, zakazka, _ = prirad(conn, ucastnici, ev.get("subject") or "")
            konec = kon if kon and kon >= zac else zac + dt.timedelta(hours=1)
            aid = conn.execute(
                "INSERT INTO aktivita (druh, typ_id, nazev, popis, zacatek, konec, cely_den, misto, resitel, soukroma, "
                "firma_id, osoba_id, poptavka_id, zakazka_id, outlook_id, outlook_schranka_id, outlook_zmeneno, outlook_sync, "
                "outlook_ical, vytvoril) VALUES ('udalost', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                "now(), %s, 'outlook') "
                "RETURNING id",
                (typ, (ev.get("subject") or "(bez názvu)")[:300], html.escape(ev.get("bodyPreview") or "")[:2000], zac, konec,
                 bool(ev.get("isAllDay")), ((ev.get("location") or {}).get("displayName") or "")[:300], s["uzivatel"],
                 ev.get("sensitivity") in ("private", "confidential"), firma, osoba, poptavka, zakazka, ev["id"], s["id"],
                 zmena, ev.get("iCalUId"))).fetchone()["id"]
            conn.execute("UPDATE aktivita SET zmeneno = outlook_sync WHERE id = %s", (aid,))
            nove += 1
        cesta = r.get("@odata.nextLink")
        if celkem >= KAL_MAX:
            uplne = cesta is None
            break
    if uplne:                                            # v Outlooku smazané → zrušit (jen při úplném načtení okna)
        for a in conn.execute("SELECT id, outlook_id FROM aktivita WHERE outlook_schranka_id = %s AND outlook_id IS NOT NULL "
                              "AND stav = 'otevreno' AND zacatek BETWEEN %s AND %s", (s["id"], od, do)).fetchall():
            if a["outlook_id"] not in videne:
                conn.execute("UPDATE aktivita SET stav = 'zruseno', outlook_id = NULL, zmeneno = now(), outlook_sync = now() "
                             "WHERE id = %s", (a["id"],))
                zrusene += 1
    conn.execute("UPDATE schranka SET sync_kalendar = now(), stav = 'ok', chyba = '' WHERE id = %s", (s["id"],))
    return nove, zmenene, zrusene


def _cas_ev(x):
    """{dateTime, timeZone} z Graphu (žádali jsme Europe/Prague) → aware datetime."""
    if not x or not x.get("dateTime"):
        return None
    t = dt.datetime.fromisoformat(x["dateTime"][:19])
    tz = x.get("timeZone") or "Europe/Prague"
    try:
        return t.replace(tzinfo=ZoneInfo("UTC" if tz.upper() in ("UTC", "COORDINATED UNIVERSAL TIME") else tz))
    except Exception:                                    # noqa: BLE001 – neznámé jméno časové zóny z Windows
        return t.replace(tzinfo=PRAHA)


# ---------------------------------------------------------------- běh

def synchronizuj(jen_id=None):
    """Projde zapnuté schránky (každá ve vlastní transakci). Vrací souhrn pro frontu / tlačítko."""
    if not brany.graph_zapnuto():
        return {"schranek": 0, "emailu": 0, "udalosti_z": 0, "udalosti_do": 0, "chyb": 0}
    with db.spojeni() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM schranka WHERE (posta OR kalendar)"
                                             + (" AND id = %s" if jen_id else "") + " ORDER BY id",
                                             (jen_id,) if jen_id else ()).fetchall()]
    souhrn = {"schranek": len(ids), "emailu": 0, "udalosti_z": 0, "udalosti_do": 0, "chyb": 0}
    for sid in ids:
        try:
            with db.spojeni() as conn:
                s = conn.execute("SELECT * FROM schranka WHERE id = %s FOR UPDATE SKIP LOCKED", (sid,)).fetchone()
                if not s:
                    continue
                if s["posta"]:
                    souhrn["emailu"] += synchronizuj_postu(conn, s)[0]
                if s["kalendar"] and s["uzivatel"]:
                    z, _ = odesli_kalendar(conn, s)
                    souhrn["udalosti_do"] += z
                    n, zm, zr = nacti_kalendar(conn, s)
                    souhrn["udalosti_z"] += n + zm + zr
        except Exception as e:                           # noqa: BLE001 – chyba jedné schránky nezastaví ostatní
            souhrn["chyb"] += 1
            with db.spojeni() as conn:
                conn.execute("UPDATE schranka SET stav = 'chyba', chyba = %s WHERE id = %s",
                             (_chyba_srozumitelne(e) if isinstance(e, brany.ChybaBrany) else f"{type(e).__name__}: {e}"[:400],
                              sid))
    return souhrn
