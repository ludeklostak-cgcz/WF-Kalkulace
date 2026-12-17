"""Časová osa zákazníka (karta firmy → Komunikace → Přehled): všechno, co se u klienta stalo, ze všech modulů na
jednom místě – e-maily (přijaté i odeslané z aplikace), SMS, chaty z webu, úkoly a události, poptávky, kalkulace
a nabídky, zakázky, smlouvy, protokoly, montáže, reklamace a servis, faktury a změny karty firmy.

Každá položka: kdy, kdo, kategorie (filtr), nadpis, podrobnosti (rozbalení) a odkaz na záznam. Každý zdroj se
načítá jen tehdy, když uživatel smí číst jeho modul.
"""
import datetime as dt
import re
from html import unescape

from . import prava
from .aktivity import PRAHA

KATEGORIE = {"komunikace": "E-maily, SMS a chaty", "ukoly": "Úkoly a události", "obchod": "Poptávky a nabídky",
             "realizace": "Zakázky, smlouvy a montáže", "servis": "Reklamace a servis", "finance": "Faktury",
             "karta": "Změny karty firmy"}
IKONY = {"komunikace": "email", "ukoly": "ok", "obchod": "poptavky", "realizace": "zakazky", "servis": "servis",
         "finance": "faktura", "karta": "zakaznik"}


def _cas(x):
    if x is None:
        return None
    if isinstance(x, dt.datetime):
        return x if x.tzinfo else x.replace(tzinfo=PRAHA)
    return dt.datetime.combine(x, dt.time(12, 0), PRAHA)


def _text(t, delka=4000):
    """Prostý text pro rozbalení (bez HTML značek)."""
    t = re.sub(r"<(br|/p|/div|/li)[^>]*>", "\n", t or "", flags=re.I)
    t = unescape(re.sub(r"<[^>]+>", "", t))
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:delka] + ("…" if len(t) > delka else "")


def _pol(kdy, kat, nadpis, kdo="", detail="", url="", ref="", ref_url=""):
    return {"kdy": _cas(kdy), "kat": kat, "ikona": IKONY[kat], "nadpis": nadpis, "kdo": kdo or "", "detail": detail or "",
            "url": url, "ref": ref, "ref_url": ref_url}


def osa(conn, u, fid, limit=400):
    """Položky časové osy firmy, nejnovější nahoře."""
    pop = "SELECT id FROM poptavka WHERE zakaznik_id = %(f)s"
    zak = f"SELECT id FROM zakazka WHERE poptavka_id IN ({pop})"
    a = {"f": fid, "n": limit}
    v = []
    smi = lambda modul: prava.smi(u, modul, "cteni")          # noqa: E731

    if smi("zakaznici"):
        for e in conn.execute(
                f"SELECT e.*, p.cislo AS pc, zk.cislo AS zc FROM email_zprava e LEFT JOIN poptavka p ON p.id = e.poptavka_id "
                f"LEFT JOIN zakazka zk ON zk.id = e.zakazka_id WHERE e.firma_id = %(f)s OR e.poptavka_id IN ({pop}) "
                f"OR e.zakazka_id IN ({zak}) ORDER BY e.kdy DESC LIMIT %(n)s", a):
            ven = e["smer"] == "out"
            hlav = f"Od: {e['od_jmeno'] or ''} <{e['od']}>\nKomu: {', '.join(e['komu'] or [])}" + \
                   (f"\nKopie: {', '.join(e['kopie'])}" if e["kopie"] else "") + ("\nS přílohami" if e["prilohy"] else "")
            ref = e["zc"] or e["pc"] or ""
            v.append(_pol(e["kdy"], "komunikace", ("E-mail odeslán: " if ven else "E-mail přijat: ") + (e["predmet"] or "(bez předmětu)"),
                          e["od_jmeno"] or e["od"], hlav + "\n\n" + _text(e["telo"] or e["nahled"]), f"/posta/{e['id']}",
                          ref, (f"/zakazky/{ref}" if e["zc"] else f"/poptavky/{ref}") if ref else ""))
        for c in conn.execute("SELECT * FROM chat_web WHERE firma_id = %(f)s ORDER BY prijato DESC LIMIT %(n)s", a):
            v.append(_pol(c["prijato"], "komunikace", f"Chat na webu – {c['obor'] or 'poptávka'}", c["jmeno"] or c["email"],
                          ((f"Co poptává: {c['popis']}\n\n" if c["popis"] else "") + (c["prubeh"] or "")),
                          f"/aktivity/{c['aktivita_id']}" if c["aktivita_id"] else ""))
    if smi("sms"):
        for s in conn.execute("SELECT * FROM sms_zprava WHERE firma_id = %(f)s OR poptavka_id IN (" + pop + ") "
                              "ORDER BY vytvoreno DESC LIMIT %(n)s", a):
            ven = s["smer"] == "out"
            stav = {"fronta": "ve frontě", "odeslano": "odesláno", "doruceno": "doručeno", "chyba": "chyba",
                    "zruseno": "zrušeno", "prijato": "přijato"}.get(s["stav"], s["stav"])
            v.append(_pol(s["odeslano"] or s["vytvoreno"], "komunikace",
                          ("SMS odeslána na " if ven else "SMS přijata z ") + s["telefon"], s["vytvoril"] if ven else s["telefon"],
                          f"{s['text']}\n\n({stav})", "/sms"))
    if smi("aktivity"):
        for x in conn.execute(
                f"SELECT DISTINCT a.*, p.cislo AS pc FROM aktivita a LEFT JOIN poptavka p ON p.id = a.poptavka_id "
                f"WHERE a.smazano IS NULL AND (a.firma_id = %(f)s OR a.poptavka_id IN ({pop}) OR a.zakazka_id IN ({zak})) "
                "ORDER BY a.vytvoreno DESC LIMIT %(n)s", a):
            if x["soukroma"] and u["email"] not in (x["resitel"], x["vytvoril"]):
                continue
            druh = "Úkol" if x["druh"] == "ukol" else "Událost"
            termin = f"\nTermín: {x['zacatek'].astimezone(PRAHA).strftime('%d. %m. %Y %H:%M')}" if x["zacatek"] else ""
            stav = {"otevreno": "otevřený", "hotovo": "hotovo", "zruseno": "zrušeno"}.get(x["stav"], x["stav"])
            v.append(_pol(x["vytvoreno"], "ukoly", f"{druh} založen: {x['nazev']}", x["vytvoril"],
                          f"Řeší: {x['resitel']}{termin}\nStav: {stav}\n\n{_text(x['popis'])}", f"/aktivity/{x['id']}",
                          x["pc"] or "", f"/poptavky/{x['pc']}" if x["pc"] else ""))
            if x["stav"] == "hotovo" and x["hotovo_kdy"]:
                v.append(_pol(x["hotovo_kdy"], "ukoly", f"{druh} splněn: {x['nazev']}", x["hotovo_kdo"],
                              _text(x["vysledek"]) or "Bez zapsaného výsledku.", f"/aktivity/{x['id']}"))
    if smi("poptavky"):
        for x in conn.execute(f"SELECT u.*, p.cislo FROM poptavka_udalost u JOIN poptavka p ON p.id = u.poptavka_id "
                              f"WHERE u.poptavka_id IN ({pop}) ORDER BY u.kdy DESC LIMIT %(n)s", a):
            v.append(_pol(x["kdy"], "obchod", x["text"], x["kdo"], "", f"/poptavky/{x['cislo']}", x["cislo"],
                          f"/poptavky/{x['cislo']}"))
        for x in conn.execute("SELECT cislo, produkt, popis, vytvoreno, vytvoril FROM poptavka WHERE zakaznik_id = %(f)s "
                              "AND smazano IS NULL", a):
            from .poptavky import PRODUKTY
            v.append(_pol(x["vytvoreno"], "obchod", f"Nová poptávka {x['cislo']} – {PRODUKTY.get(x['produkt'], x['produkt'])}",
                          x["vytvoril"], _text(x["popis"]), f"/poptavky/{x['cislo']}", x["cislo"], f"/poptavky/{x['cislo']}"))
    if smi("kalkulace"):
        from .nabidky import STAVY as SN
        for x in conn.execute(f"SELECT n.*, p.cislo AS pc FROM nabidka n JOIN poptavka p ON p.id = n.poptavka_id "
                              f"WHERE n.poptavka_id IN ({pop})", a):
            kc = f"{round(float(x['bez_dph'] or 0)):,} {'€' if x.get('mena') == 'EUR' else 'Kč'} bez DPH".replace(",", " ")
            v.append(_pol(x["vytvoreno"], "obchod", f"Připravena nabídka {x['cislo']} – {x['nazev']}", x["vytvoril"],
                          f"{kc}\nStav: {SN.get(x['stav'], x['stav'])}", f"/nabidky/{x['cislo']}", x["pc"],
                          f"/poptavky/{x['pc']}"))
    if smi("zakazky"):
        for x in conn.execute(f"SELECT u.*, z.cislo FROM zakazka_udalost u JOIN zakazka z ON z.id = u.zakazka_id "
                              f"WHERE u.zakazka_id IN ({zak}) ORDER BY u.kdy DESC LIMIT %(n)s", a):
            v.append(_pol(x["kdy"], "realizace", x["text"], x["kdo"], "", f"/zakazky/{x['cislo']}", x["cislo"],
                          f"/zakazky/{x['cislo']}"))
    if smi("smlouvy"):
        from .smlouvy import STAVY as SS
        for x in conn.execute("SELECT * FROM smlouva WHERE zakaznik_id = %(f)s", a):
            v.append(_pol(x["vytvoreno"], "realizace", f"Založena smlouva {x['cislo']} – {x['nazev']}", x["vytvoril"],
                          f"Stav: {SS.get(x['stav'], x['stav'])}", f"/smlouvy/{x['cislo']}"))
            if x["odeslano"]:
                v.append(_pol(x["odeslano"], "realizace", f"Smlouva {x['cislo']} odeslána k podpisu", "", "",
                              f"/smlouvy/{x['cislo']}"))
            if x["podepsano"]:
                v.append(_pol(x["podepsano"], "realizace", f"Smlouva {x['cislo']} podepsána", "", "", f"/smlouvy/{x['cislo']}"))
    if smi("protokoly"):
        for x in conn.execute("SELECT * FROM protokol WHERE zakaznik_id = %(f)s", a):
            co = "Předávací protokol" if x["druh"] == "predavaci" else "Dodací list"
            v.append(_pol(x["uzavreno"] or x["vytvoreno"], "realizace",
                          f"{co} {x['cislo']} " + ("podepsán" if x["uzavreno"] else "založen"),
                          x["uzavrel"] or x["vytvoril"], _text(x["vady"] or x["poznamka"]), f"/protokoly/{x['cislo']}"))
    if smi("montaze"):
        for x in conn.execute(f"SELECT u.*, m.cislo FROM montaz_udalost u JOIN montaz m ON m.id = u.montaz_id "
                              f"WHERE m.zakazka_id IN ({zak}) ORDER BY u.kdy DESC LIMIT %(n)s", a):
            v.append(_pol(x["kdy"], "realizace", f"Montáž {x['cislo']}: {x['text']}", x["kdo"], "", f"/montaze/{x['cislo']}"))
    for druh in ("reklamace", "servis"):
        if smi(druh):
            for x in conn.execute("SELECT u.*, s.cislo FROM servis_udalost u JOIN servisni_pripad s ON s.id = u.pripad_id "
                                  "WHERE s.druh = %(d)s AND s.firma_id = %(f)s ORDER BY u.kdy DESC LIMIT %(n)s",
                                  {**a, "d": druh}):
                v.append(_pol(x["kdy"], "servis", f"{'Reklamace' if druh == 'reklamace' else 'Servis'} {x['cislo']}: {x['text']}",
                              x["kdo"], "", f"/{druh}/{x['cislo']}"))
    if smi("faktury"):
        for x in conn.execute(f"SELECT * FROM faktura WHERE firma_id = %(f)s OR zakazka_id IN ({zak})", a):
            co = {"zalohova": "Zálohová faktura", "vydana": "Faktura", "dobropis": "Dobropis"}.get(x["druh"], "Faktura")
            castka = f"{round(float(x['s_dph'] or 0)):,} {x['mena'] or 'Kč'} s DPH".replace(",", " ").replace("CZK", "Kč")
            if x["datum_vystaveni"]:
                v.append(_pol(x["datum_vystaveni"], "finance", f"{co} {x['cislo'] or ''} vystavena", x["vystavil"],
                              f"{castka}\nSplatnost: {x['splatnost'].strftime('%d. %m. %Y') if x['splatnost'] else '–'}"
                              + (f"\n{x['popis']}" if x["popis"] else ""), f"/faktury?q={x['cislo'] or ''}"))
            if x["datum_uhrady"]:
                v.append(_pol(x["datum_uhrady"], "finance", f"{co} {x['cislo'] or ''} uhrazena", "", castka,
                              f"/faktury?q={x['cislo'] or ''}"))
    if smi("zakaznici"):
        from .souvislosti import AKCE, _popis_zmen
        for x in conn.execute(
                "SELECT * FROM audit WHERE (objekt = 'zakaznik' AND objekt_id = %(fs)s) OR (objekt = 'kontakt' AND objekt_id IN "
                "(SELECT id::text FROM kontakt WHERE zakaznik_id = %(f)s)) ORDER BY kdy DESC LIMIT %(n)s",
                {**a, "fs": str(fid)}):
            co = AKCE.get(x["akce"], x["akce"])
            v.append(_pol(x["kdy"], "karta", f"Karta firmy – {co.lower()}" + (" (osoba)" if x["objekt"] == "kontakt" else ""),
                          x["kdo"], _popis_zmen(x["stare"], x["nove"])))
    v = [x for x in v if x["kdy"]]
    v.sort(key=lambda x: x["kdy"], reverse=True)
    v = v[:limit]
    emaily = {x["kdo"] for x in v if x["kdo"] and "@" in x["kdo"]}
    jmena = {z["email"]: z["jmeno"] for z in conn.execute(
        "SELECT email, jmeno FROM uzivatel WHERE email = ANY(%s) AND coalesce(jmeno, '') <> ''", (list(emaily),))}
    for x in v:
        x["kdo"] = jmena.get(x["kdo"], x["kdo"])
        x["kdy_text"] = x["kdy"].astimezone(PRAHA).strftime("%d. %m. %Y %H:%M")
        x["den"] = x["kdy"].astimezone(PRAHA).date()
    return v
