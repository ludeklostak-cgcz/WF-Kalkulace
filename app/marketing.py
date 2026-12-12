"""Marketingové kampaně (Luděk 11. 12. 2026): e-mail (newsletter) nebo SMS skupinám příjemců.

Příjemci = firmy podle vztahu (zákazník, B2B partner…), skupin a ručního výběru → adresy podle volby „komu ve firmě“
(hlavní kontakt / všechny osoby / obecný e-mail firmy). Oslovit lze jen (§ 7 zák. 480/2004 Sb.):
  - adresu se souhlasem (marketing_souhlas), nebo
  - stávajícího zákazníka (firma má poptávku / zakázku) – vlastní obdobné výrobky a služby,
a nikdy adresu odhlášenou (marketing_odhlaseni). Každý e-mail je označený jako obchodní sdělení, má patičku
s identifikací, důvodem zaslání a odhlášením a hlavičky pro odhlášení jedním klikem.
"""
import datetime as dt
import re
import secrets

from fastapi import HTTPException

from . import audit, brany, newsletter
from . import sms as smsm

STAVY = {"koncept": "koncept", "naplanovano": "naplánováno", "odesila": "odesílá se", "odeslano": "odesláno",
         "zruseno": "zrušeno"}
KOMU = {"hlavni": "hlavní kontakt firmy", "vsichni": "všechny osoby firmy", "firma": "obecný e-mail / telefon firmy"}
DAVKA_EMAILU = 25                       # na jedno zpracování fronty (limit Exchange ~30 zpráv za minutu)


def email(e):
    e = (e or "").strip().lower()
    return e if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e) else None


def adresa(kanal, a):
    return email(a) if kanal == "email" else smsm.telefon(a)


# --- souhlasy a odhlášení

def ma_souhlas(conn, kanal, a):
    return bool(conn.execute("SELECT 1 FROM marketing_souhlas WHERE kanal = %s AND adresa = %s", (kanal, a)).fetchone())


def je_odhlasen(conn, kanal, a):
    return bool(conn.execute("SELECT 1 FROM marketing_odhlaseni WHERE kanal = %s AND adresa = %s", (kanal, a)).fetchone())


def souhlas(conn, kdo, kanal, a, zdroj="", udelen=True):
    a2 = adresa(kanal, a)
    if not a2:
        raise HTTPException(status_code=400, detail=f"Neplatná adresa {a}.")
    if udelen:
        conn.execute("INSERT INTO marketing_souhlas (kanal, adresa, zdroj, kdo) VALUES (%s, %s, %s, %s) ON CONFLICT "
                     "(kanal, adresa) DO UPDATE SET zdroj = EXCLUDED.zdroj, kdy = now(), kdo = EXCLUDED.kdo",
                     (kanal, a2, (zdroj or "").strip()[:200], kdo))
        conn.execute("DELETE FROM marketing_odhlaseni WHERE kanal = %s AND adresa = %s", (kanal, a2))   # nový souhlas
    else:
        conn.execute("DELETE FROM marketing_souhlas WHERE kanal = %s AND adresa = %s", (kanal, a2))
    audit.zapis(conn, kdo, "marketing", a2, "souhlas" if udelen else "souhlas_odebran", None, {"kanal": kanal, "zdroj": zdroj})


def odhlas(conn, kanal, a, zdroj, kampan_id=None, kdo="odběratel"):
    a2 = adresa(kanal, a) or a
    conn.execute("INSERT INTO marketing_odhlaseni (kanal, adresa, zdroj, kampan_id) VALUES (%s, %s, %s, %s) "
                 "ON CONFLICT DO NOTHING", (kanal, a2, zdroj[:100], kampan_id))
    conn.execute("DELETE FROM marketing_souhlas WHERE kanal = %s AND adresa = %s", (kanal, a2))
    audit.zapis(conn, kdo, "marketing", a2, "odhlaseni", None, {"kanal": kanal, "zdroj": zdroj, "kampan": kampan_id})


def zrus_odhlaseni(conn, kdo, kanal, a):
    conn.execute("DELETE FROM marketing_odhlaseni WHERE kanal = %s AND adresa = %s", (kanal, a))
    audit.zapis(conn, kdo, "marketing", a, "odhlaseni_zruseno", {"kanal": kanal}, None)


def odhlaseni(conn, q=""):
    return conn.execute("SELECT o.*, k.nazev AS kampan FROM marketing_odhlaseni o LEFT JOIN kampan k ON k.id = o.kampan_id "
                        + ("WHERE o.adresa ILIKE %s " if q else "") + "ORDER BY o.kdy DESC LIMIT 500",
                        (f"%{q}%",) if q else ()).fetchall()


def souhlasy(conn, q=""):
    return conn.execute("SELECT * FROM marketing_souhlas " + ("WHERE adresa ILIKE %s " if q else "") +
                        "ORDER BY kdy DESC LIMIT 500", (f"%{q}%",) if q else ()).fetchall()


# --- skupiny

def skupiny(conn):
    return conn.execute("SELECT s.*, (SELECT count(*) FROM marketing_skupina_clen c WHERE c.skupina_id = s.id) AS clenu "
                        "FROM marketing_skupina s ORDER BY s.nazev").fetchall()


def skupina_uloz(conn, kdo, f, sid=None):
    nazev = (f.get("nazev") or "").strip()[:100]
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název skupiny.")
    if conn.execute("SELECT 1 FROM marketing_skupina WHERE lower(nazev) = lower(%s) AND id <> %s", (nazev, sid or 0)).fetchone():
        raise HTTPException(status_code=409, detail=f"Skupina {nazev} už existuje.")
    popis = (f.get("popis") or "").strip()[:500]
    if sid:
        conn.execute("UPDATE marketing_skupina SET nazev = %s, popis = %s WHERE id = %s", (nazev, popis, sid))
    else:
        sid = conn.execute("INSERT INTO marketing_skupina (nazev, popis) VALUES (%s, %s) RETURNING id", (nazev, popis)).fetchone()["id"]
    audit.zapis(conn, kdo, "marketing_skupina", sid, "zmena", None, {"nazev": nazev})
    return sid


def clenove(conn, sid):
    return conn.execute("SELECT z.id, z.nazev, z.email, z.ico FROM marketing_skupina_clen c JOIN zakaznik z ON z.id = c.firma_id "
                        "WHERE c.skupina_id = %s ORDER BY z.nazev", (sid,)).fetchall()


def clen(conn, kdo, sid, fid, pridat=True):
    if pridat:
        conn.execute("INSERT INTO marketing_skupina_clen (skupina_id, firma_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (sid, fid))
    else:
        conn.execute("DELETE FROM marketing_skupina_clen WHERE skupina_id = %s AND firma_id = %s", (sid, fid))
    audit.zapis(conn, kdo, "marketing_skupina", sid, "clen" if pridat else "clen_odebran", None, {"firma": fid})


# --- kampaně

def kampan(conn, cid):
    k = conn.execute("SELECT * FROM kampan WHERE id = %s", (cid,)).fetchone()
    if k is None:
        raise HTTPException(status_code=404, detail="Kampaň nenalezena.")
    return k


def kampane(conn):
    return conn.execute(
        "SELECT k.*, count(p.id) FILTER (WHERE p.stav <> 'vynechano') AS prijemcu, "
        "count(p.id) FILTER (WHERE p.stav = 'odeslano') AS odeslano, count(p.otevreno) AS otevreno, "
        "count(p.kliknuto) AS kliknuto, count(p.odhlaseno) AS odhlaseno FROM kampan k "
        "LEFT JOIN kampan_prijemce p ON p.kampan_id = k.id GROUP BY k.id ORDER BY k.vytvoreno DESC").fetchall()


def zaloz(conn, kdo, nazev, kanal):
    if kanal not in ("email", "sms"):
        raise HTTPException(status_code=400, detail="Kanál: e-mail nebo SMS.")
    nazev = (nazev or "").strip()[:200]
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název kampaně.")
    bloky = [{"typ": "nadpis", "text": "Novinky WOOD FORTE"},
             {"typ": "text", "text": "{{osloveni}},\n\npřipravili jsme pro Vás nabídku…"},
             {"typ": "tlacitko", "text": "Prohlédnout nabídku", "url": "https://www.wood-forte.eu"}] if kanal == "email" else []
    import json
    cid = conn.execute("INSERT INTO kampan (nazev, kanal, bloky, segment, vytvoril) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                       (nazev, kanal, json.dumps(bloky), json.dumps({"vztahy": [], "skupiny": [], "firmy": [], "komu": "hlavni",
                                                                     "jen_souhlas": False}), kdo)).fetchone()["id"]
    audit.zapis(conn, kdo, "kampan", cid, "zalozeni", None, {"nazev": nazev, "kanal": kanal})
    return cid


def _upravitelna(k):
    if k["stav"] not in ("koncept", "naplanovano"):
        raise HTTPException(status_code=409, detail="Odeslanou nebo odesílanou kampaň už nejde měnit.")


def uloz_obsah(conn, kdo, cid, f):
    import json
    k = kampan(conn, cid)
    _upravitelna(k)
    d = {"nazev": (f.get("nazev") or k["nazev"]).strip()[:200], "predmet": (f.get("predmet") or "").strip()[:200],
         "preheader": (f.get("preheader") or "").strip()[:250], "odesilatel": (f.get("odesilatel") or "WOOD FORTE").strip()[:100],
         "rezim": f.get("rezim") if f.get("rezim") in ("bloky", "html") else k["rezim"],
         "html": f.get("html") if f.get("html") is not None else k["html"],
         "sms_text": (f.get("sms_text") if f.get("sms_text") is not None else k["sms_text"]).strip()[:smsm.MAX_ZNAKU]}
    hl = (f.get("cenik_hladina_id") or "").strip()
    d["cenik_hladina_id"] = int(hl) if hl.isdigit() else None
    if f.get("bloky_json") is not None:
        try:
            bloky = json.loads(f.get("bloky_json") or "[]")
            assert isinstance(bloky, list) and all(isinstance(b, dict) and b.get("typ") in newsletter.TYPY for b in bloky)
        except (ValueError, AssertionError):
            raise HTTPException(status_code=400, detail="Neplatné bloky newsletteru.")
        d["bloky"] = json.dumps(bloky)
    conn.execute(f"UPDATE kampan SET {', '.join(k2 + ' = %s' for k2 in d)}, zmeneno = now() WHERE id = %s",
                 list(d.values()) + [cid])
    audit.zapis(conn, kdo, "kampan", cid, "obsah", None, {k2: v for k2, v in d.items() if k2 not in ("html", "bloky")})


def uloz_segment(conn, kdo, cid, f):
    import json
    k = kampan(conn, cid)
    _upravitelna(k)

    def cisla(klic):
        return sorted({int(x) for x in (f.getlist(klic) if hasattr(f, "getlist") else f.get(klic) or []) if str(x).isdigit()})
    seg = {"vztahy": cisla("vztah"), "skupiny": cisla("skupina"), "firmy": cisla("firma"),
           "komu": f.get("komu") if f.get("komu") in KOMU else "hlavni", "jen_souhlas": bool(f.get("jen_souhlas"))}
    conn.execute("UPDATE kampan SET segment = %s, zmeneno = now() WHERE id = %s", (json.dumps(seg), cid))
    audit.zapis(conn, kdo, "kampan", cid, "prijemci", None, seg)


def _firmy_segmentu(conn, seg):
    ids = set(seg.get("firmy") or [])
    if seg.get("vztahy"):
        ids |= {r["firma_id"] for r in conn.execute(
            "SELECT DISTINCT fv.firma_id FROM firma_vztah fv JOIN zakaznik z ON z.id = fv.firma_id "
            "WHERE fv.vztah_id = ANY(%s) AND z.aktivni", (seg["vztahy"],))}
    if seg.get("skupiny"):
        ids |= {r["firma_id"] for r in conn.execute(
            "SELECT c.firma_id FROM marketing_skupina_clen c JOIN zakaznik z ON z.id = c.firma_id "
            "WHERE c.skupina_id = ANY(%s) AND z.aktivni", (seg["skupiny"],))}
    return sorted(ids)


def kandidati(conn, k):
    """Všechny adresy segmentu s rozhodnutím: [{adresa, jmeno, firma, firma_id, osoba_id, duvod, vynechano}]."""
    kanal, seg = k["kanal"], k["segment"] or {}
    firmy = _firmy_segmentu(conn, seg)
    if not firmy:
        return []
    zakaznici = {r["id"] for r in conn.execute(           # stávající zákazník = má poptávku (a tedy i případnou zakázku)
        "SELECT z.id FROM zakaznik z WHERE z.id = ANY(%s) AND EXISTS (SELECT 1 FROM poptavka p WHERE p.zakaznik_id = z.id)",
        (firmy,))}
    pole_k = "coalesce(k.email, o.email)" if kanal == "email" else "coalesce(nullif(k.telefon, ''), nullif(o.telefon, ''))"
    komu = seg.get("komu", "hlavni")
    radky = []
    for z in conn.execute("SELECT id, nazev, typ, email, telefon FROM zakaznik WHERE id = ANY(%s) ORDER BY nazev", (firmy,)):
        osoby = [] if komu == "firma" else conn.execute(
            f"SELECT k.osoba_id, o.jmeno, {pole_k} AS adresa, k.hlavni FROM kontakt k JOIN osoba o ON o.id = k.osoba_id "
            "WHERE k.zakaznik_id = %s ORDER BY k.hlavni DESC, k.id", (z["id"],)).fetchall()
        osoby = [o for o in osoby if o["adresa"]]
        if komu == "hlavni":
            osoby = osoby[:1]
        firemni = z["email"] if kanal == "email" else z["telefon"]
        if not osoby and firemni:
            osoby = [{"osoba_id": None, "jmeno": z["nazev"] if z["typ"] == "osoba" else "", "adresa": firemni}]
        for o in osoby:
            radky.append({"adresa": o["adresa"], "jmeno": o["jmeno"], "firma": z["nazev"], "firma_id": z["id"],
                          "osoba_id": o["osoba_id"]})
    vysledek, videno = [], set()
    for r in radky:
        a = adresa(kanal, r["adresa"])
        if not a:
            continue
        if a in videno:
            continue
        videno.add(a)
        r["adresa"] = a
        if je_odhlasen(conn, kanal, a):
            r.update(duvod="", vynechano="odhlášen")
        elif ma_souhlas(conn, kanal, a):
            r.update(duvod="souhlas", vynechano="")
        elif not seg.get("jen_souhlas") and r["firma_id"] in zakaznici:
            r.update(duvod="zakaznik", vynechano="")
        else:
            r.update(duvod="", vynechano="bez souhlasu (není zákazník)")
        vysledek.append(r)
    return vysledek


def spust(conn, kdo, cid, base, kdy=None):
    """Kampaň → příjemci do fronty (vynechaní se zapíšou s důvodem); odesílá zpracování fronty."""
    k = kampan(conn, cid)
    _upravitelna(k)
    if k["kanal"] == "email" and not k["predmet"].strip():
        raise HTTPException(status_code=400, detail="Doplňte předmět e-mailu.")
    if k["kanal"] == "email" and k["rezim"] == "html" and not k["html"].strip():
        raise HTTPException(status_code=400, detail="Vložte HTML newsletteru.")
    if k["kanal"] == "sms" and not k["sms_text"].strip():
        raise HTTPException(status_code=400, detail="Napište text SMS.")
    kand = kandidati(conn, k)
    if not [x for x in kand if not x["vynechano"]]:
        raise HTTPException(status_code=400, detail="Kampaň nemá žádného příjemce, kterého smíme oslovit.")
    conn.execute("DELETE FROM kampan_prijemce WHERE kampan_id = %s", (cid,))
    for x in kand:
        conn.execute("INSERT INTO kampan_prijemce (kampan_id, adresa, jmeno, firma_id, osoba_id, duvod, token, stav, chyba) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (cid, x["adresa"], x["jmeno"] or "", x["firma_id"], x["osoba_id"], x["duvod"], secrets.token_urlsafe(18),
                      "vynechano" if x["vynechano"] else "fronta", x["vynechano"]))
    budouci = kdy is not None and kdy > dt.datetime.now(dt.timezone.utc)
    conn.execute("UPDATE kampan SET stav = %s, naplanovano_na = %s, verejna_adresa = %s, spusteno = now(), zmeneno = now() "
                 "WHERE id = %s", ("naplanovano" if budouci else "odesila", kdy, base, cid))
    audit.zapis(conn, kdo, "kampan", cid, "spusteni", None,
                {"prijemcu": len([x for x in kand if not x["vynechano"]]), "vynechano": len([x for x in kand if x["vynechano"]]),
                 "naplanovano": kdy.isoformat() if kdy else None})


def zrus(conn, kdo, cid):
    k = kampan(conn, cid)
    if k["stav"] in ("odeslano", "zruseno"):
        raise HTTPException(status_code=409, detail="Kampaň je už odeslaná nebo zrušená.")
    conn.execute("UPDATE kampan SET stav = 'zruseno', zmeneno = now() WHERE id = %s", (cid,))
    conn.execute("UPDATE sms_zprava SET stav = 'zruseno' WHERE kampan_id = %s AND stav = 'fronta'", (cid,))
    audit.zapis(conn, kdo, "kampan", cid, "zruseni", {"stav": k["stav"]}, {"stav": "zruseno"})


def kopie(conn, kdo, cid):
    k = kampan(conn, cid)
    import json
    nid = conn.execute("INSERT INTO kampan (nazev, kanal, predmet, preheader, odesilatel, rezim, bloky, html, sms_text, segment, "
                       "cenik_hladina_id, vytvoril) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                       (k["nazev"] + " (kopie)", k["kanal"], k["predmet"], k["preheader"], k["odesilatel"], k["rezim"],
                        json.dumps(k["bloky"]), k["html"], k["sms_text"], json.dumps(k["segment"]), k["cenik_hladina_id"],
                        kdo)).fetchone()["id"]
    audit.zapis(conn, kdo, "kampan", nid, "kopie", None, {"z_kampane": cid})
    return nid


def statistiky(conn, cid):
    return conn.execute(
        "SELECT count(*) FILTER (WHERE stav <> 'vynechano') AS prijemcu, count(*) FILTER (WHERE stav = 'fronta') AS fronta, "
        "count(*) FILTER (WHERE stav = 'odeslano') AS odeslano, count(*) FILTER (WHERE stav = 'chyba') AS chyb, "
        "count(*) FILTER (WHERE stav = 'vynechano') AS vynechano, count(otevreno) AS otevreno, count(kliknuto) AS kliknuto, "
        "count(odhlaseno) AS odhlaseno FROM kampan_prijemce WHERE kampan_id = %s", (cid,)).fetchone()


def prijemci(conn, cid, limit=1000):
    return conn.execute("SELECT p.*, z.nazev AS firma FROM kampan_prijemce p LEFT JOIN zakaznik z ON z.id = p.firma_id "
                        "WHERE p.kampan_id = %s ORDER BY (p.stav = 'vynechano'), p.adresa LIMIT %s", (cid, limit)).fetchall()


# --- obsah newsletteru

def produkty_newsletteru(conn, k):
    """Produkty z bloků: {id: {id, nazev, popis, mj, obrazek, cena}} a měna (ceny z hladiny kampaně, jinak základní)."""
    ids = sorted({int(i) for b in k["bloky"] or [] if b.get("typ") == "produkty" for i in b.get("karta_ids") or []
                  if str(i).isdigit()})
    mena = "CZK"
    if not ids:
        return {}, mena
    ceny = {}
    if k["cenik_hladina_id"]:
        from . import ceniky
        try:
            h = ceniky.hladina(conn, k["cenik_hladina_id"])
            t = ceniky.vypocet(conn, h["cenik_id"])
            mena = t["cenik"]["mena"]
            ceny = {r["k"]["id"]: r["ceny"][h["id"]]["bez"] for r in t["radky"]}
        except HTTPException:
            pass
    out = {}
    for p in conn.execute("SELECT k.id, k.nazev, k.popis_kratky, k.prodejni_mj, k.prodejni_cena, k.url_produktu, "
                          "EXISTS (SELECT 1 FROM karta_obrazek o WHERE o.karta_id = k.id) AS obrazek "
                          "FROM skladova_karta k WHERE k.id = ANY(%s)", (ids,)):
        out[p["id"]] = {"id": p["id"], "nazev": p["nazev"], "popis": p["popis_kratky"], "mj": p["prodejni_mj"],
                        "obrazek": p["obrazek"], "url": "",
                        "cena": ceny.get(p["id"], p["prodejni_cena"] if not k["cenik_hladina_id"] else None)}
    return out, mena


def firma_pro_email(conn):
    from . import nastaveni_firmy
    return {**nastaveni_firmy.nacti(conn, "firma"), "_logo": nastaveni_firmy.obrazek(conn, "logo") is not None}


def vykresli(conn, k, base, prijemce=None, sledovat=False):
    produkty, mena = produkty_newsletteru(conn, k)
    return newsletter.vykresli(k, firma_pro_email(conn), base, produkty, mena, prijemce, sledovat)


def sms_text(k):
    """Text SMS kampaně: text + podpis firmy (pravidlo „Podpis SMS“) + odhlášení."""
    t = smsm.s_podpisem(k["sms_text"].strip())
    return t if "STOP" in t.upper() else t + " Odhlášení: odpovězte STOP"


def test(conn, kdo, cid, komu, base):
    """Testovací odeslání na jednu adresu (e-mail nebo telefon) – bez fronty, s předmětem [TEST]."""
    k = kampan(conn, cid)
    if k["kanal"] == "sms":
        return smsm.zarad(conn, kdo, komu, sms_text(k), ucel="obchodni", kampan_id=cid, podepsat=False)
    a = email(komu)
    if not a:
        raise HTTPException(status_code=400, detail="Zadejte platný e-mail pro test.")
    h, t = vykresli(conn, k, base, {"jmeno": "Jan Novák", "firma": "Testovací firma", "token": "test", "duvod": "zakaznik"})
    try:
        brany.email_odesli(brany.sestav_email(a, f"[TEST] {k['predmet'] or k['nazev']}", h, t, k["odesilatel"],
                                              f"{base}/m/o/test"))
    except brany.ChybaBrany as e:
        conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel, chyba) VALUES (%s, %s, 'test', %s)",
                     (a, k["predmet"], str(e)[:500]))
        raise HTTPException(status_code=502, detail=str(e))
    conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'test')", (a, k["predmet"]))


# --- zpracování fronty kampaní

def zpracuj(conn, ted=None):
    """Spustí naplánované kampaně, odešle další dávku e-mailů, SMS kampaně předá do fronty SMS. Vrací (odesláno, chyb)."""
    ted = ted or dt.datetime.now(dt.timezone.utc)
    conn.execute("UPDATE kampan SET stav = 'odesila' WHERE stav = 'naplanovano' AND naplanovano_na <= %s", (ted,))
    odeslano = chyb = 0
    for k in conn.execute("SELECT * FROM kampan WHERE stav = 'odesila' ORDER BY spusteno").fetchall():
        if k["kanal"] == "sms":
            for p in conn.execute("SELECT * FROM kampan_prijemce WHERE kampan_id = %s AND stav = 'fronta'", (k["id"],)).fetchall():
                if je_odhlasen(conn, "sms", p["adresa"]):
                    conn.execute("UPDATE kampan_prijemce SET stav = 'vynechano', chyba = 'odhlášen' WHERE id = %s", (p["id"],))
                    continue
                text = newsletter.osobni(sms_text(k), {"jmeno": p["jmeno"], "firma": ""}).replace("&amp;", "&")
                smsm.zarad(conn, k["vytvoril"] or "kampan", p["adresa"], text, ucel="marketing", firma_id=p["firma_id"],
                           osoba_id=p["osoba_id"], kampan_id=k["id"], podepsat=False)
                conn.execute("UPDATE kampan_prijemce SET stav = 'odeslano', odeslano = now() WHERE id = %s", (p["id"],))
                odeslano += 1
        else:
            if not brany.graph_zapnuto():
                continue
            base = k["verejna_adresa"]
            produkty, mena = produkty_newsletteru(conn, k)
            firma = firma_pro_email(conn)
            davka = conn.execute("SELECT p.*, z.nazev AS firma FROM kampan_prijemce p LEFT JOIN zakaznik z ON z.id = p.firma_id "
                                 "WHERE p.kampan_id = %s AND p.stav = 'fronta' ORDER BY p.id LIMIT %s FOR UPDATE OF p SKIP LOCKED",
                                 (k["id"], DAVKA_EMAILU)).fetchall()
            for p in davka:
                if je_odhlasen(conn, "email", p["adresa"]):
                    conn.execute("UPDATE kampan_prijemce SET stav = 'vynechano', chyba = 'odhlášen' WHERE id = %s", (p["id"],))
                    continue
                h, t = newsletter.vykresli(k, firma, base, produkty, mena,
                                           {"jmeno": p["jmeno"], "firma": p["firma"] or "", "token": p["token"],
                                            "duvod": p["duvod"]}, sledovat=True)
                try:
                    brany.email_odesli(brany.sestav_email(p["adresa"], newsletter.osobni(k["predmet"], {"jmeno": p["jmeno"],
                                                                                                       "firma": p["firma"]}),
                                                          h, t, k["odesilatel"], f"{base}/m/o/{p['token']}",
                                                          hlavicky={"X-WFK-Kampan": str(k["id"])}))
                    conn.execute("UPDATE kampan_prijemce SET stav = 'odeslano', odeslano = now(), chyba = '' WHERE id = %s",
                                 (p["id"],))
                    odeslano += 1
                except brany.ChybaBrany as e:
                    conn.execute("UPDATE kampan_prijemce SET stav = 'chyba', chyba = %s WHERE id = %s", (str(e)[:500], p["id"]))
                    chyb += 1
        if not conn.execute("SELECT 1 FROM kampan_prijemce WHERE kampan_id = %s AND stav = 'fronta' LIMIT 1", (k["id"],)).fetchone():
            conn.execute("UPDATE kampan SET stav = 'odeslano', dokonceno = now() WHERE id = %s", (k["id"],))
    return odeslano, chyb


# --- veřejné akce příjemce (bez přihlášení)

def prijemce_tokenu(conn, token):
    return conn.execute("SELECT p.*, k.kanal, k.nazev AS kampan, k.verejna_adresa FROM kampan_prijemce p "
                        "JOIN kampan k ON k.id = p.kampan_id WHERE p.token = %s", (token,)).fetchone()


def odhlas_token(conn, token, zdroj):
    p = prijemce_tokenu(conn, token)
    if p is None:
        return None
    odhlas(conn, p["kanal"], p["adresa"], zdroj, p["kampan_id"])
    conn.execute("UPDATE kampan_prijemce SET odhlaseno = coalesce(odhlaseno, now()) WHERE id = %s", (p["id"],))
    return p


def otevreni(conn, token):
    conn.execute("UPDATE kampan_prijemce SET otevreno = coalesce(otevreno, now()), otevreni = otevreni + 1 WHERE token = %s",
                 (token,))


def klik(conn, token, url):
    p = conn.execute("UPDATE kampan_prijemce SET kliknuto = coalesce(kliknuto, now()), kliku = kliku + 1, "
                     "otevreno = coalesce(otevreno, now()) WHERE token = %s RETURNING id", (token,)).fetchone()
    if p:
        conn.execute("INSERT INTO kampan_klik (prijemce_id, url) VALUES (%s, %s)", (p["id"], url[:1000]))
