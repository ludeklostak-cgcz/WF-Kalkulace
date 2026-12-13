"""Hromadné akce v mřížkách (označené řádky): archiv, koš, GDPR anonymizace, stavy; export do Excelu / CSV.

Seznam řekne, co umí, atributy tabulky:  <table class="seznam" {{ hromadne('firma', u, slozka) }}>  a řádky  <tr data-id="…">.
Klient (static/mrizka.js) přidá sloupec zaškrtávátek, lištu akcí a pošle  POST /hromadne/<druh>/<akce>  s ids.
"""
import csv
import datetime as dt
import io
import json
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from markupsafe import Markup, escape

from . import audit, prava

PRAHA = ZoneInfo("Europe/Prague")

# --- akce: název, potřebné právo v modulu (nebo „admin“), potvrzení, nebezpečná (červené tlačítko)
AKCE = {
    "archivovat": {"nazev": "Archivovat", "pravo": "uprava"},
    "aktivovat": {"nazev": "Vrátit z archivu", "pravo": "uprava"},
    "kos": {"nazev": "Do koše", "pravo": "mazani", "nebezpecne": True,
            "potvrdit": "Přesunout označené záznamy do koše? Zmizí ze seznamů i výběrů, administrátor je může obnovit."},
    "obnovit": {"nazev": "Obnovit z koše", "pravo": "admin"},
    "trvale": {"nazev": "Smazat trvale", "pravo": "admin", "nebezpecne": True, "nevratne": True,
               "potvrdit": "TRVALE smazat označené záznamy z koše? Tuto akci nejde vrátit. Záznamy s doklady (zakázka, "
                           "odeslaná nabídka, faktura, smlouva, skladový pohyb) se přeskočí."},
    "gdpr": {"nazev": "GDPR – anonymizovat", "pravo": "admin", "nebezpecne": True, "nevratne": True,
             "potvrdit": "NEVRATNĚ anonymizovat osobní údaje označených záznamů? Jméno, e-mail, telefon, adresy a poznámky "
                         "se přepíšou, přílohy osoby se smažou. Poptávky, kalkulace, zakázky a částky zůstanou kvůli účetnictví."},
    "splnit": {"nazev": "Splněno", "pravo": "uprava"},
    "zrusit": {"nazev": "Zrušit", "pravo": "uprava", "potvrdit": "Zrušit označené záznamy?"},
    "otevrit": {"nazev": "Znovu otevřít", "pravo": "uprava"},
    "precteno": {"nazev": "Přečteno", "pravo": "cteni"},
    "odhlasit": {"nazev": "Odhlásit z obchodních sdělení", "pravo": "uprava",
                 "potvrdit": "Odhlásit označené adresy? Už jim nepůjdou e-maily ani SMS z kampaní."},
    "zrusit_odhlaseni": {"nazev": "Zrušit odhlášení", "pravo": "mazani",
                         "potvrdit": "Zrušit odhlášení? Adresa smí znovu dostávat kampaně jen se souhlasem nebo jako zákazník."},
    "odebrat_souhlas": {"nazev": "Odebrat souhlas", "pravo": "uprava"},
    "vyradit": {"nazev": "Vyřadit", "pravo": "mazani", "nebezpecne": True,
                "potvrdit": "Vyřadit označené položky? Vznikne nová verze ceníku; dřívější kalkulace se nezmění."},
}

# --- druhy záznamů: modul práv, tabulka, akce podle složky ('' = běžný seznam, 'archiv', 'kos'), jiné názvy akcí
DRUHY = {
    "firma": {"modul": "zakaznici", "tabulka": "zakaznik", "objekt": "zakaznik",
              "akce": {"": ["archivovat", "kos", "gdpr"], "vse": ["archivovat", "aktivovat", "kos", "gdpr"],
                       "kos": ["obnovit", "trvale", "gdpr"]},
              "nazvy": {"archivovat": "Označit neaktivní", "aktivovat": "Aktivovat"}},
    "osoba": {"modul": "zakaznici", "tabulka": "osoba", "objekt": "osoba",
              "akce": {"": ["archivovat", "kos", "gdpr"], "vse": ["archivovat", "aktivovat", "kos", "gdpr"],
                       "kos": ["obnovit", "trvale", "gdpr"]},
              "nazvy": {"archivovat": "Označit neaktivní", "aktivovat": "Aktivovat"}},
    "produkt": {"modul": "produkty", "tabulka": "skladova_karta", "objekt": "skladova_karta",
                "akce": {"": ["archivovat", "kos"], "vse": ["archivovat", "aktivovat", "kos"], "kos": ["obnovit", "trvale"]},
                "nazvy": {"archivovat": "Vyřadit", "aktivovat": "Vrátit do nabídky"}},
    "karta": {"modul": "sklad", "tabulka": "skladova_karta", "objekt": "skladova_karta",
              "akce": {"": ["archivovat", "kos"], "vse": ["archivovat", "aktivovat", "kos"], "kos": ["obnovit", "trvale"]},
              "nazvy": {"archivovat": "Vyřadit", "aktivovat": "Vrátit do evidence"}},
    "dodavatel": {"modul": "dodavatele", "tabulka": "dodavatel", "objekt": "dodavatel",
                  "akce": {"": ["archivovat"], "vse": ["archivovat", "aktivovat"]},
                  "nazvy": {"archivovat": "Označit neaktivní", "aktivovat": "Aktivovat"}},
    "zdroj": {"modul": "zdroje", "tabulka": "zdroj", "objekt": "zdroj",
              "akce": {"": ["archivovat", "aktivovat"]}, "nazvy": {"archivovat": "Vyřadit", "aktivovat": "Aktivovat"}},
    "uzivatel": {"modul": "sprava", "tabulka": "uzivatel", "objekt": "uzivatel", "klic": "email",
                 "akce": {"": ["archivovat", "aktivovat"]}, "nazvy": {"archivovat": "Vypnout", "aktivovat": "Zapnout"}},
    "aktivita": {"modul": "aktivity", "tabulka": "aktivita", "objekt": "aktivita",
                 "prava": {"kos": "zvlastni:mazani_aktivit", "obnovit": "zvlastni:mazani_aktivit"},
                 "akce": {"": ["splnit", "zrusit", "otevrit", "kos"], "kos": ["obnovit", "trvale"]},
                 "nazvy": {"kos": "Smazat (do koše)"}},
    "sms": {"modul": "sms", "tabulka": "sms_zprava", "objekt": "sms", "prava": {"zrusit": "mazani"},
            "akce": {"": ["zrusit", "gdpr"], "in": ["precteno", "gdpr"]}, "nazvy": {"zrusit": "Zrušit odeslání"}},
    "preprava": {"modul": "logistika", "tabulka": "preprava", "objekt": "preprava", "prava": {"zrusit": "mazani"},
                 "akce": {"": ["zrusit"]}, "nazvy": {"zrusit": "Zrušit přepravy"}},
    "sestava": {"modul": "sprava", "objekt": "sestava", "klic": "adresa", "prava": {"archivovat": "uprava", "aktivovat": "uprava"},
                "akce": {"": ["archivovat", "aktivovat"]}, "nazvy": {"archivovat": "Vypnout", "aktivovat": "Zapnout"}},
    "cenik": {"modul": "cenik", "objekt": "cenik", "klic": "adresa",
              "akce": {"material": ["vyradit"], "prace": ["vyradit"], "parametr": []}},
    "marketing_adresa": {"modul": "marketing", "objekt": "marketing", "klic": "adresa",
                         "prava": {"zrusit_odhlaseni": "mazani"},
                         "akce": {"": ["odhlasit", "odebrat_souhlas"], "odhlaseni": ["zrusit_odhlaseni"]}},
}


def je_admin(u):
    return "admin" in (u.get("role") or [])


def smi_akci(u, druh, akce):
    """GDPR a obnovení z koše jen administrátor (koš vidí jen on), ostatní podle práva modulu."""
    pravo = DRUHY[druh].get("prava", {}).get(akce, AKCE[akce]["pravo"])
    if pravo == "admin":
        return je_admin(u)
    if pravo.startswith("zvlastni:"):                     # zvláštní právo (Správa → Role a práva)
        return prava.zvlastni(u, pravo.split(":", 1)[1])
    return prava.smi(u, DRUHY[druh]["modul"], pravo)


def akce_pro(u, druh, slozka=""):
    d = DRUHY.get(druh)
    if not d:
        return []
    kody = d["akce"].get(slozka, d["akce"].get("", []))
    return [{"kod": k, "nazev": d.get("nazvy", {}).get(k, AKCE[k]["nazev"]),
             "potvrdit": AKCE[k].get("potvrdit", ""), "nebezpecne": AKCE[k].get("nebezpecne", False),
             "nevratne": AKCE[k].get("nevratne", False)} for k in kody if smi_akci(u, druh, k)]


def atributy(druh, u, slozka=""):
    """Jinja: <table class="seznam" {{ hromadne('firma', u) }}> – druh a povolené akce pro mřížku."""
    if not u or druh not in DRUHY:
        return Markup("")
    a = akce_pro(u, druh, slozka)
    return Markup(f'data-hromadne="{escape(druh)}" data-akce="{escape(json.dumps(a, ensure_ascii=False))}"')


# --- provedení ----------------------------------------------------------------------------------------------
def _ids(druh, ids):
    if DRUHY[druh].get("klic") in ("email", "adresa"):
        return [str(i).strip() for i in ids if str(i).strip()][:2000]
    try:
        return sorted({int(i) for i in ids})[:2000]
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Neplatný výběr záznamů.")


def proved(conn, u, druh, akce, ids):
    """Provede akci na označených záznamech; vrací (provedeno, přeskočeno)."""
    if druh not in DRUHY or akce not in AKCE or not any(akce in v for v in DRUHY[druh]["akce"].values()):
        raise HTTPException(status_code=404, detail="Neznámá hromadná akce.")
    if not smi_akci(u, druh, akce):
        raise HTTPException(status_code=403, detail="Na tuto hromadnou akci nemáte oprávnění.")
    ids = _ids(druh, ids)
    if not ids:
        raise HTTPException(status_code=400, detail="Nic není označené.")
    d, kdo = DRUHY[druh], u["email"]
    if druh == "uzivatel":
        return _uzivatele(conn, kdo, akce, ids)
    if druh == "aktivita":
        return _aktivity(conn, u, akce, ids)
    if druh == "sms":
        return _sms(conn, kdo, akce, ids)
    if druh == "marketing_adresa":
        return _marketing(conn, kdo, akce, ids)
    if druh == "cenik":
        return _cenik(conn, kdo, ids)
    if druh == "preprava":
        from . import logistika
        return logistika.zrus_hromadne(conn, kdo, ids)
    if druh == "sestava":
        from . import sestavy
        platne = [i for i in ids if i in sestavy.SESTAVY]
        sestavy.prepni(conn, kdo, platne, akce == "aktivovat")
        return len(platne), len(ids) - len(platne)
    if akce == "gdpr":
        f = {"firma": anonymizuj_firmu, "osoba": anonymizuj_osobu}[druh]
        n = sum(1 for i in ids if f(conn, kdo, i))
        return n, len(ids) - n
    t, ob = d["tabulka"], d["objekt"]
    ma_kos = t in ("zakaznik", "osoba", "skladova_karta")
    nekos = " AND smazano IS NULL" if ma_kos else ""
    sql = {"archivovat": f"UPDATE {t} SET aktivni = false WHERE id = ANY(%s) AND aktivni{nekos} RETURNING id",
           "aktivovat": f"UPDATE {t} SET aktivni = true WHERE id = ANY(%s) AND NOT aktivni{nekos} RETURNING id",
           "kos": f"UPDATE {t} SET smazano = now(), smazal = %s, aktivni = false WHERE id = ANY(%s) "
                  "AND smazano IS NULL RETURNING id",
           "obnovit": f"UPDATE {t} SET smazano = NULL, smazal = NULL, aktivni = true WHERE id = ANY(%s) "
                      "AND smazano IS NOT NULL RETURNING id"}[akce]
    if akce in ("kos", "obnovit") and not ma_kos:
        raise HTTPException(status_code=400, detail="Tento seznam koš nemá.")
    arg = (kdo, ids) if akce == "kos" else (ids,)
    hotovo = [r["id"] for r in conn.execute(sql, arg).fetchall()]
    nazev = {"archivovat": "archivace", "aktivovat": "aktivace", "kos": "smazani", "obnovit": "obnoveni"}[akce]
    for i in hotovo:
        audit.zapis(conn, kdo, ob, i, nazev, None, {"hromadne": True})
    return len(hotovo), len(ids) - len(hotovo)


def _uzivatele(conn, kdo, akce, emaily):
    aktivni = akce == "aktivovat"
    emaily = [e.lower() for e in emaily if e.lower() != kdo or aktivni]     # sám sebe nevypne
    if not aktivni:
        zbyde = conn.execute("SELECT count(*) AS n FROM uzivatel WHERE aktivni AND 'admin' = ANY(role) "
                             "AND NOT (email = ANY(%s))", (emaily,)).fetchone()["n"]
        if zbyde == 0:
            raise HTTPException(status_code=400, detail="Musí zůstat alespoň jeden aktivní administrátor.")
    hotovo = [r["email"] for r in conn.execute(
        "UPDATE uzivatel SET aktivni = %s WHERE email = ANY(%s) AND aktivni <> %s RETURNING email",
        (aktivni, emaily, aktivni)).fetchall()]
    for e in hotovo:
        audit.zapis(conn, kdo, "uzivatel", e, "zmena", None, {"aktivni": aktivni, "hromadne": True})
    return len(hotovo), len(emaily) - len(hotovo)


def _aktivity(conn, u, akce, ids):
    from . import aktivity
    if akce in ("kos", "obnovit"):                        # právo „Mazání úkolů a událostí“ – na všechny záznamy
        f = aktivity.do_kose if akce == "kos" else aktivity.z_kose
        n = sum(1 for i in ids if f(conn, u["email"], i))
        return n, len(ids) - n
    stav = {"splnit": "hotovo", "zrusit": "zruseno", "otevrit": "otevreno"}[akce]
    moje = prava.jen_moje(u, "aktivity", "uprava")
    n = 0
    for a in conn.execute("SELECT id, stav, resitel, vytvoril FROM aktivita WHERE id = ANY(%s)", (ids,)).fetchall():
        if moje and moje not in (a["resitel"], a["vytvoril"]):
            continue
        if a["stav"] != stav:
            aktivity.zmen_stav(conn, u["email"], a["id"], stav)
            n += 1
    return n, len(ids) - n


def _sms(conn, kdo, akce, ids):
    n = 0
    if akce == "zrusit":
        for r in conn.execute("UPDATE sms_zprava SET stav = 'zruseno' WHERE id = ANY(%s) AND stav IN ('fronta', 'chyba') "
                              "RETURNING id", (ids,)).fetchall():
            audit.zapis(conn, kdo, "sms", r["id"], "zruseni", None, {"hromadne": True})
            n += 1
    elif akce == "precteno":
        n = len(conn.execute("UPDATE sms_zprava SET precteno = now() WHERE id = ANY(%s) AND smer = 'in' "
                             "AND precteno IS NULL RETURNING id", (ids,)).fetchall())
    elif akce == "gdpr":
        n = len(conn.execute("UPDATE sms_zprava SET telefon = '', text = '[anonymizováno]' WHERE id = ANY(%s) "
                             "AND text <> '[anonymizováno]' RETURNING id", (ids,)).fetchall())
        for i in ids:
            _vycisti_audit(conn, "sms", i)
        audit.zapis(conn, kdo, "sms", ",".join(map(str, ids))[:200], "anonymizace", None, {"pocet": n})
    return n, len(ids) - n


def _marketing(conn, kdo, akce, klice):
    from . import marketing
    n = 0
    for k in klice:
        kanal, _, adresa = k.partition(":")
        if kanal not in ("email", "sms") or not adresa:
            continue
        if akce == "odhlasit":
            marketing.odhlas(conn, kanal, adresa, "ručně (hromadně)", kdo=kdo)
        elif akce == "zrusit_odhlaseni":
            marketing.zrus_odhlaseni(conn, kdo, kanal, adresa)
        else:
            marketing.souhlas(conn, kdo, kanal, adresa, udelen=False)
        n += 1
    return n, len(klice) - n


def _cenik(conn, kdo, ids):
    from . import cenik
    zmeny = []
    for i in ids:
        jmeno, _, klic = i.partition("|")
        if jmeno not in ("material", "prace"):
            continue
        try:
            k = json.loads(klic)
        except ValueError:
            continue
        tab = cenik.TABULKY[jmeno]
        if isinstance(k, list) and len(k) == len(tab.klic):
            zmeny.append(cenik.Zmena(tab, tuple(str(x) for x in k), None))
    if not zmeny:
        return 0, len(ids)
    verze, _ = cenik.uloz(conn, kdo, zmeny, poznamka="hromadné vyřazení")
    n = len(zmeny) if verze else 0
    return n, len(ids) - n


# --- GDPR ---------------------------------------------------------------------------------------------------
ANONYM = "Anonymizováno"


def _vycisti_audit(conn, objekt, oid):
    """Staré a nové hodnoty v auditu obsahují osobní údaje – ponechá se jen kdo, kdy a co (bez obsahu)."""
    conn.execute("UPDATE audit SET stare = NULL, nove = NULL WHERE objekt = %s AND objekt_id = %s", (objekt, str(oid)))


def _anonymizuj_adresy(conn, adresy):
    adresy = [a for a in adresy if a]
    if not adresy:
        return
    conn.execute("DELETE FROM marketing_souhlas WHERE adresa = ANY(%s)", (adresy,))
    conn.execute("UPDATE kampan_prijemce SET adresa = 'anonymizovano-' || id, jmeno = '' WHERE adresa = ANY(%s)", (adresy,))
    conn.execute("UPDATE email_odeslany SET komu = 'anonymizovano' WHERE komu = ANY(%s)", (adresy,))
    # odhlášení zůstávají – jen odkaz, že adresa nechce obchodní sdělení (oprávněný zájem, zamezí dalšímu oslovení)


def anonymizuj_osobu(conn, kdo, oid):
    o = conn.execute("SELECT * FROM osoba WHERE id = %s FOR UPDATE", (oid,)).fetchone()
    if not o or o["anonymizovano"]:
        return False
    kontakty = conn.execute("SELECT email, telefon FROM kontakt WHERE osoba_id = %s", (oid,)).fetchall()
    adresy = [o["email"], *(k["email"] for k in kontakty)]
    telefony = [t for t in [o["telefon"], o["telefon2"], *(k["telefon"] for k in kontakty)] if t]
    conn.execute("UPDATE osoba SET jmeno = %s, titul = '', email = NULL, telefon = '', telefon2 = '', poznamka = '', "
                 "raynet_id = NULL, aktivni = false, anonymizovano = now() WHERE id = %s", (f"{ANONYM} {oid}", oid))
    conn.execute("UPDATE kontakt SET jmeno = %s, email = NULL, telefon = '', poznamka = '', raynet_id = NULL "
                 "WHERE osoba_id = %s", (f"{ANONYM} {oid}", oid))
    conn.execute("UPDATE sms_zprava SET telefon = '', text = '[anonymizováno]' WHERE osoba_id = %s", (oid,))
    _anonymizuj_adresy(conn, adresy + telefony)
    _vycisti_audit(conn, "osoba", oid)
    audit.zapis(conn, kdo, "osoba", oid, "anonymizace", None, {"gdpr": True})
    return True


def anonymizuj_firmu(conn, kdo, fid):
    """Soukromá osoba: přepíše jméno, kontakty, adresy, poznámky, popis a místo poptávek, smaže přílohy firmy.
    Firma (právnická osoba): obchodní údaje z rejstříku zůstanou, anonymizují se kontaktní osoby, e-mail, telefon,
    poznámky a SMS. Poptávky, kalkulace, zakázky a částky zůstávají (účetnictví)."""
    z = conn.execute("SELECT * FROM zakaznik WHERE id = %s FOR UPDATE", (fid,)).fetchone()
    if not z or z["anonymizovano"]:
        return False
    adresy = [z["email"]]
    telefony = [z["telefon"]]
    for k in conn.execute("SELECT k.*, (SELECT count(*) FROM kontakt k2 WHERE k2.osoba_id = k.osoba_id "
                          "AND k2.zakaznik_id <> k.zakaznik_id) AS jinde FROM kontakt k WHERE k.zakaznik_id = %s",
                          (fid,)).fetchall():
        adresy.append(k["email"])
        telefony.append(k["telefon"])
        if k["jinde"]:          # osoba je i u jiné firmy – anonymizuje se jen vazba na tuto firmu
            conn.execute("UPDATE kontakt SET jmeno = %s, email = NULL, telefon = '', poznamka = '' WHERE id = %s",
                         (f"{ANONYM} {k['osoba_id']}", k["id"]))
        else:
            anonymizuj_osobu(conn, kdo, k["osoba_id"])
    osoba = z["typ"] == "osoba"
    conn.execute(
        "UPDATE zakaznik SET email = NULL, telefon = '', poznamka = '', raynet_id = NULL, kredit_poznamka = '', "
        "cribis_poznamka = '', aktivni = false, anonymizovano = now()"
        + (", nazev = %(n)s, adresa = '', dic = NULL, web = '', datova_schranka = '', cislo_uctu = '', iban = '', "
           "datum_zalozeni = NULL" if osoba else "") + " WHERE id = %(id)s",
        {"n": f"{ANONYM} {fid}", "id": fid})
    if osoba:
        conn.execute("DELETE FROM firma_adresa WHERE firma_id = %s", (fid,))
        conn.execute("UPDATE poptavka SET popis = '', misto = '' WHERE zakaznik_id = %s", (fid,))
        conn.execute("UPDATE priloha SET smazano = now() WHERE firma_id = %s AND smazano IS NULL", (fid,))
        for p in conn.execute("SELECT id FROM poptavka WHERE zakaznik_id = %s", (fid,)).fetchall():
            _vycisti_audit(conn, "poptavka", p["id"])
    conn.execute("UPDATE sms_zprava SET telefon = '', text = '[anonymizováno]' WHERE firma_id = %s", (fid,))
    if osoba:
        conn.execute("UPDATE aktivita SET popis = '', misto = '', vysledek = '' WHERE firma_id = %s", (fid,))
    _anonymizuj_adresy(conn, adresy + telefony)
    _vycisti_audit(conn, "zakaznik", fid)
    audit.zapis(conn, kdo, "zakaznik", fid, "anonymizace", None, {"gdpr": True, "typ": z["typ"]})
    return True


# --- export -------------------------------------------------------------------------------------------------
_CISLO = re.compile(r"^-?\d+(?:[.,]\d+)?$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[+-]\d{2}:?\d{2}|Z)?)?$")


def _hodnota(v):
    """Text buňky → číslo / datum pro Excel, jinak text."""
    s = (v or "").strip()
    if _CISLO.match(s):
        return float(s.replace(",", ".")) if ("." in s or "," in s) else int(s)
    if _ISO.match(s):
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
            if d.tzinfo:
                d = d.astimezone(PRAHA).replace(tzinfo=None)
            return d.date() if len(s) == 10 else d
        except ValueError:
            return s
    return s


def _jmeno_souboru(nazev, pripona):
    zaklad = re.sub(r"[^\w\- ]+", "", nazev or "Export", flags=re.UNICODE).strip().replace(" ", "_") or "Export"
    return f"{zaklad}_{dt.datetime.now(PRAHA):%Y-%m-%d}.{pripona}"


def export(nazev, hlavicky, radky, format_):
    """Vrací (bytes, content_type, jméno souboru)."""
    hlavicky = [str(h)[:200] for h in hlavicky][:100]
    radky = [[str(c)[:5000] for c in r][:len(hlavicky)] for r in radky][:20000]
    if format_ == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(hlavicky)
        w.writerows(radky)
        return ("﻿" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", _jmeno_souboru(nazev, "csv")
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = (re.sub(r"[\[\]:*?/\\]", "", nazev or "Export") or "Export")[:31]
    ws.append(hlavicky)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0F70B7")
    for r in radky:
        ws.append([_hodnota(c) for c in r])
    for i, h in enumerate(hlavicky, 1):
        delka = max([len(h)] + [len(str(r[i - 1])) for r in radky[:500] if len(r) >= i])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, delka + 2), 60)
        for c in ws[get_column_letter(i)][1:]:
            if isinstance(c.value, dt.datetime):
                c.number_format = "dd.mm.yyyy hh:mm"
            elif isinstance(c.value, dt.date):
                c.number_format = "dd.mm.yyyy"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    out = io.BytesIO()
    wb.save(out)
    return (out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            _jmeno_souboru(nazev, "xlsx"))
