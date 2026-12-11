"""Faktury z iDokladu (Luděk 11. 12. 2026): synchronizace zálohových a vydaných faktur se stavem úhrady, spárování
se zakázkou (kód OWF, číslo zakázky nebo poptávky v čísle objednávky / popisu) a firmou (IČO), uhrazená záloha
otevře bránu zakázky. Z aplikace jde vystavit zálohovou fakturu, doplatek a daňový doklad k uhrazené záloze."""
import datetime as dt
import re
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import audit, idoklad

PRAHA = ZoneInfo("Europe/Prague")
DRUHY = {"zalohova": "Zálohová faktura", "vydana": "Faktura", "dobropis": "Dobropis"}
STAVY = {"neuhrazeno": "neuhrazeno", "castecne": "částečně uhrazeno", "uhrazeno": "uhrazeno", "preplaceno": "přeplaceno"}
UCELY = {"zaloha": "záloha", "doplatek": "doplatek", "jine": "jiné", "": ""}
_KODY = re.compile(r"\b(OWF-\d{2}-\d{4}|Z-\d{2}-\d{4}|P-\d{2}-\d{4})\b", re.I)


def _datum(v):
    if not v:
        return None
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _cas(v):
    if not v:
        return None
    try:
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=PRAHA)
    except ValueError:
        return None


def sparuj(conn, texty, ico=""):
    """(zakazka_id, poptavka_id, firma_id) podle kódů v textech dokladu a IČO odběratele."""
    zak = pop = firma = None
    for kod in _KODY.findall(" ".join(t or "" for t in texty)):
        kod = kod.upper()
        if kod.startswith("Z-"):
            r = conn.execute("SELECT z.id, z.poptavka_id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                             "WHERE z.cislo = %s", (kod,)).fetchone()
        else:
            sl = "kod_op" if kod.startswith("OWF") else "cislo"
            r = conn.execute(f"SELECT (SELECT id FROM zakazka WHERE poptavka_id = p.id ORDER BY id DESC LIMIT 1) AS id, "
                             f"p.id AS poptavka_id, p.zakaznik_id FROM poptavka p WHERE p.{sl} = %s", (kod,)).fetchone()
        if r:
            zak, pop, firma = r["id"], r["poptavka_id"], r["zakaznik_id"]
            break
    if not firma and ico:
        r = conn.execute("SELECT id FROM zakaznik WHERE ico = %s AND smazano IS NULL", (ico,)).fetchone()
        firma = r["id"] if r else None
    return zak, pop, firma


def uloz_doklad(conn, druh, d, meny=None, ucel=None, vystavil=None):
    """Doklad z API → řádek faktura (vloží / aktualizuje); vrací (faktura, změněno, uhrazená záloha poprvé)."""
    ceny = d.get("Prices") or {}
    adresa = d.get("PartnerAddress") or {}
    partner = adresa.get("CompanyName") or " ".join(x for x in (adresa.get("Firstname"), adresa.get("Surname")) if x)
    ico = (adresa.get("IdentificationNumber") or "").strip()
    stav = idoklad.STAVY_UHRADY.get(d.get("PaymentStatus"), "uhrazeno" if d.get("IsPaid") else "neuhrazeno")
    zak, pop, firma = sparuj(conn, [d.get("OrderNumber"), d.get("Description"), d.get("Note"), d.get("VariableSymbol")], ico)
    radek = {"cislo": d.get("DocumentNumber") or "", "variabilni_symbol": d.get("VariableSymbol") or "",
             "cislo_objednavky": d.get("OrderNumber") or "", "popis": (d.get("Description") or "")[:500],
             "partner": partner[:200], "partner_ico": ico, "datum_vystaveni": _datum(d.get("DateOfIssue")),
             "splatnost": _datum(d.get("DateOfMaturity")), "datum_uhrady": _datum(d.get("DateOfPayment")),
             "mena": (meny or {}).get(d.get("CurrencyId"), "CZK"),
             "bez_dph": Decimal(str(ceny.get("TotalWithoutVat") or 0)), "s_dph": Decimal(str(ceny.get("TotalWithVat") or 0)),
             "uhrazeno": Decimal(str(ceny.get("TotalPaid") or 0)), "stav": stav,
             "idoklad_zmeneno": _cas(d.get("DateLastChange"))}
    stary = conn.execute("SELECT * FROM faktura WHERE druh = %s AND idoklad_id = %s FOR UPDATE", (druh, d["Id"])).fetchone()
    if stary is None:
        radek.update(zakazka_id=zak, poptavka_id=pop, firma_id=firma,
                     ucel=ucel or ("zaloha" if druh == "zalohova" else
                                   "doplatek" if "doplat" in (d.get("Description") or "").lower() else ""),
                     vystavil=vystavil)
        f = conn.execute(f"INSERT INTO faktura (idoklad_id, druh, {', '.join(radek)}) VALUES (%s, %s, "
                         f"{', '.join(['%s'] * len(radek))}) RETURNING *", [d["Id"], druh, *radek.values()]).fetchone()
        zmena = True
    else:
        # ručně přiřazenou zakázku / firmu synchronizace nepřepíše
        radek.update(zakazka_id=stary["zakazka_id"] or zak, poptavka_id=stary["poptavka_id"] or pop,
                     firma_id=stary["firma_id"] or firma)
        zmena = any(stary[k] != v for k, v in radek.items())
        f = conn.execute(f"UPDATE faktura SET {', '.join(k + ' = %s' for k in radek)}, synchronizovano = now() "
                         "WHERE id = %s RETURNING *", [*radek.values(), stary["id"]]).fetchone()
    nove_uhrazena = (f["druh"] == "zalohova" and f["stav"] in ("uhrazeno", "preplaceno")
                     and (stary is None or stary["stav"] not in ("uhrazeno", "preplaceno")))
    return f, zmena, nove_uhrazena


def _otevri_branu(conn, f):
    """Uhrazená záloha spárovaná se zakázkou → zápis zálohy (brána zálohy, zakázka do přípravy)."""
    from . import zakazky
    if not f["zakazka_id"]:
        return
    z = conn.execute("SELECT cislo, zaloha_uhrazena FROM zakazka WHERE id = %s", (f["zakazka_id"],)).fetchone()
    if z and not z["zaloha_uhrazena"]:
        zakazky.zapis_zalohu(conn, "idoklad", z["cislo"], f["datum_uhrady"] or dt.date.today(), f["cislo"],
                             f["s_dph"], "iDoklad (synchronizace)")


def _meny():
    try:
        return {m["Id"]: m["Code"] for m in idoklad.volej("GET", "Currencies", dotaz={"pagesize": 200}).get("Items", [])}
    except idoklad.ChybaIdokladu:
        return {}


def synchronizuj(conn, kdo, vse=False):
    """Aktualizuje stav úhrady JEN dokladů vystavených z aplikace (Luděk 11. 12. 2026: ostatní faktury z iDokladu
    se nenačítají). Projde doklady změněné od poslední úspěšné synchronizace a cizí přeskočí."""
    if not idoklad.zapnuto():
        raise HTTPException(status_code=409, detail="iDoklad není napojený (chybí Client ID, Client secret nebo ID aplikace).")
    posledni = None if vse else conn.execute(
        "SELECT max(kdy) AS k FROM faktura_synchronizace WHERE chyba = ''").fetchone()["k"]
    od = (posledni - dt.timedelta(hours=2)).astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if posledni else None
    vystaveno_od = None if od else dt.date(dt.date.today().year - 1, 1, 1).isoformat()
    nacteno = zmeneno = 0
    nase = {(r["druh"], r["idoklad_id"]) for r in conn.execute(
        "SELECT druh, idoklad_id FROM faktura WHERE vystavil IS NOT NULL").fetchall()}
    if not nase:
        conn.execute("INSERT INTO faktura_synchronizace (kdo, nacteno, zmeneno) VALUES (%s, 0, 0)", (kdo,))
        return {"ok": True, "nacteno": 0, "zmeneno": 0}
    try:
        meny = _meny()
        for druh in idoklad.DOKLADY:
            for d in idoklad.seznam(druh, zmeneno_od=od, vystaveno_od=vystaveno_od):
                if (druh, d.get("Id")) not in nase:
                    continue                             # faktura vystavená mimo aplikaci
                f, zmena, uhrazena = uloz_doklad(conn, druh, d, meny)
                nacteno += 1
                zmeneno += int(zmena)
                if uhrazena:
                    _otevri_branu(conn, f)
    except idoklad.ChybaIdokladu as e:
        conn.execute("INSERT INTO faktura_synchronizace (kdo, nacteno, zmeneno, chyba) VALUES (%s, %s, %s, %s)",
                     (kdo, nacteno, zmeneno, str(e)[:1000]))
        return {"ok": False, "nacteno": nacteno, "zmeneno": zmeneno, "chyba": str(e)}
    conn.execute("INSERT INTO faktura_synchronizace (kdo, nacteno, zmeneno) VALUES (%s, %s, %s)", (kdo, nacteno, zmeneno))
    return {"ok": True, "nacteno": nacteno, "zmeneno": zmeneno}


def posledni_synchronizace(conn):
    return conn.execute("SELECT * FROM faktura_synchronizace ORDER BY id DESC LIMIT 1").fetchone()


_SELECT = ("SELECT f.*, z.cislo AS zakazka_cislo, p.cislo AS poptavka_cislo, p.kod_op, fi.nazev AS firma_nazev, "
           "(f.stav IN ('neuhrazeno', 'castecne') AND f.splatnost < current_date) AS po_splatnosti "
           "FROM faktura f LEFT JOIN zakazka z ON z.id = f.zakazka_id LEFT JOIN poptavka p ON p.id = f.poptavka_id "
           "LEFT JOIN zakaznik fi ON fi.id = f.firma_id")


def seznam(conn, druh="", stav="", q="", zakazka_id=None, firma_id=None, limit=1000):
    podm, arg = [], {"l": limit}
    if druh in DRUHY:
        podm.append("f.druh = %(druh)s")
        arg["druh"] = druh
    if stav == "neuhrazene":
        podm.append("f.stav IN ('neuhrazeno', 'castecne')")
    elif stav == "po_splatnosti":
        podm.append("f.stav IN ('neuhrazeno', 'castecne') AND f.splatnost < current_date")
    elif stav in STAVY:
        podm.append("f.stav = %(stav)s")
        arg["stav"] = stav
    elif stav == "nesparovane":
        podm.append("f.zakazka_id IS NULL")
    if zakazka_id:
        podm.append("f.zakazka_id = %(z)s")
        arg["z"] = zakazka_id
    if firma_id:
        podm.append("f.firma_id = %(fi)s")
        arg["fi"] = firma_id
    if q:
        podm.append("(f.cislo ILIKE %(v)s OR f.partner ILIKE %(v)s OR f.cislo_objednavky ILIKE %(v)s OR f.popis ILIKE %(v)s "
                    "OR f.variabilni_symbol ILIKE %(v)s OR z.cislo ILIKE %(v)s)")
        arg["v"] = f"%{q}%"
    return conn.execute(_SELECT + (" WHERE " + " AND ".join(podm) if podm else "") +
                        " ORDER BY f.datum_vystaveni DESC NULLS LAST, f.id DESC LIMIT %(l)s", arg).fetchall()


def souhrn(conn):
    return conn.execute(
        "SELECT count(*) FILTER (WHERE stav IN ('neuhrazeno', 'castecne')) AS neuhrazenych, "
        "coalesce(sum(s_dph - uhrazeno) FILTER (WHERE stav IN ('neuhrazeno', 'castecne') AND mena = 'CZK'), 0) AS k_uhrade, "
        "count(*) FILTER (WHERE stav IN ('neuhrazeno', 'castecne') AND splatnost < current_date) AS po_splatnosti, "
        "coalesce(sum(s_dph - uhrazeno) FILTER (WHERE stav IN ('neuhrazeno', 'castecne') AND splatnost < current_date "
        "AND mena = 'CZK'), 0) AS po_splatnosti_kc, count(*) FILTER (WHERE zakazka_id IS NULL) AS nesparovanych "
        "FROM faktura").fetchone()


def faktura(conn, fid):
    f = conn.execute(_SELECT + " WHERE f.id = %s", (fid,)).fetchone()
    if f is None:
        raise HTTPException(status_code=404, detail="Faktura nenalezena.")
    return f


def prirad(conn, kdo, fid, cislo_zakazky):
    """Ruční přiřazení faktury k zakázce (synchronizace ho nepřepíše)."""
    f = faktura(conn, fid)
    z = None
    if cislo_zakazky:
        z = conn.execute("SELECT z.id, z.poptavka_id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                         "WHERE z.cislo = %s", (cislo_zakazky.strip(),)).fetchone()
        if z is None:
            raise HTTPException(status_code=400, detail=f"Zakázka {cislo_zakazky} neexistuje.")
    conn.execute("UPDATE faktura SET zakazka_id = %s, poptavka_id = %s, firma_id = coalesce(%s, firma_id) WHERE id = %s",
                 (z and z["id"], z and z["poptavka_id"], z and z["zakaznik_id"], fid))
    audit.zapis(conn, kdo, "faktura", fid, "zmena", {"zakazka_id": f["zakazka_id"]}, {"zakazka": cislo_zakazky or None})
    f = faktura(conn, fid)
    if f["druh"] == "zalohova" and f["stav"] in ("uhrazeno", "preplaceno"):
        _otevri_branu(conn, f)
    return f


# --- zakázka: přehled fakturace a vystavení -----------------------------------------------------------------

def _zakazka(conn, cislo):
    z = conn.execute(
        "SELECT z.*, p.cislo AS poptavka_cislo, p.kod_op, p.produkt, p.zakaznik_id, k.cena, k.vysledek, "
        "f.nazev AS firma_nazev, f.ico, f.dic, f.email, f.telefon, f.adresa, f.zaloha_procent, f.splatnost_dni "
        "FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id JOIN kalkulace k ON k.id = z.kalkulace_id "
        "JOIN zakaznik f ON f.id = p.zakaznik_id WHERE z.cislo = %s", (cislo,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    return z


def sazba_dph(z):
    try:
        return float((z["vysledek"] or {}).get("vystup", {}).get("dph_sazba") or 21)
    except (AttributeError, TypeError, ValueError):
        return 21.0


def fakturace_zakazky(conn, cislo):
    """Faktury zakázky a součty bez DPH: cena, zálohy vystavené / uhrazené, vyfakturováno, zbývá vyfakturovat."""
    z = _zakazka(conn, cislo)
    f = seznam(conn, zakazka_id=z["id"])
    cena = Decimal(str(z["cena"] or 0))
    zalohy = sum((x["bez_dph"] for x in f if x["druh"] == "zalohova"), Decimal(0))
    uhrazene_zalohy = sum((x["bez_dph"] for x in f if x["druh"] == "zalohova" and x["stav"] in ("uhrazeno", "preplaceno")),
                          Decimal(0))
    faktury_ = sum((x["bez_dph"] for x in f if x["druh"] == "vydana" and x["ucel"] != "zaloha"), Decimal(0))
    dobropisy = sum((x["bez_dph"] for x in f if x["druh"] == "dobropis"), Decimal(0))
    vyfakturovano = zalohy + faktury_ + dobropisy
    return {"zakazka": z, "faktury": f, "cena": cena, "zalohy": zalohy, "uhrazene_zalohy": uhrazene_zalohy,
            "vyfakturovano": vyfakturovano, "zbyva": max(Decimal(0), cena - vyfakturovano),
            "sazba": sazba_dph(z), "zaloha_procent": Decimal(str(z["zaloha_procent"] or 50))}


def _firma(z):
    return {"nazev": z["firma_nazev"], "ico": z["ico"], "dic": z["dic"], "email": z["email"], "telefon": z["telefon"],
            "adresa": z["adresa"]}


def vystav(conn, kdo, cislo, ucel, castka_bez_dph):
    """Zálohová faktura (ucel=zaloha) nebo doplatek (vydaná faktura) do iDokladu za zakázku."""
    from .poptavky import PRODUKTY
    if not idoklad.zapnuto():
        raise HTTPException(status_code=409, detail="iDoklad není napojený.")
    fz = fakturace_zakazky(conn, cislo)
    z = fz["zakazka"]
    castka = Decimal(str(castka_bez_dph)).quantize(Decimal("0.01"))
    if castka <= 0:
        raise HTTPException(status_code=400, detail="Částka musí být kladná.")
    if castka > fz["zbyva"] + Decimal("0.5"):
        raise HTTPException(status_code=400, detail=f"Částka je vyšší než zbývá vyfakturovat ({fz['zbyva']} Kč bez DPH).")
    kod = z["kod_op"] or z["cislo"]
    vyrobek = PRODUKTY.get(z["produkt"], z["produkt"])
    nazev = (f"Záloha na zakázku {z['cislo']} – {vyrobek}" if ucel == "zaloha"
             else f"Doplatek za zakázku {z['cislo']} – {vyrobek}")
    poznamka = "" if ucel == "zaloha" else (
        f"Uhrazené zálohy bez DPH: {fz['uhrazene_zalohy']:.2f} Kč." if fz["uhrazene_zalohy"] else "")
    try:
        partner = idoklad.kontakt(_firma(z))
        d = idoklad.vystav("zalohova" if ucel == "zaloha" else "vydana", partner,
                           [{"nazev": nazev, "cena_bez_dph": castka, "mnozstvi": 1, "mj": "kpl", "sazba_dph": fz["sazba"]}],
                           cislo_objednavky=kod, popis=nazev, poznamka=poznamka,
                           splatnost_dni=z["splatnost_dni"])
    except idoklad.ChybaIdokladu as e:
        raise HTTPException(status_code=502, detail=str(e))
    f, _, _ = uloz_doklad(conn, "zalohova" if ucel == "zaloha" else "vydana", d, _meny(), ucel=ucel, vystavil=kdo)
    conn.execute("UPDATE faktura SET zakazka_id = %s, poptavka_id = %s, firma_id = %s WHERE id = %s",
                 (z["id"], z["poptavka_id"], z["zakaznik_id"], f["id"]))
    from . import zakazky
    zakazky.udalost(conn, z["id"], kdo, "zmena", f"Vystavena {'zálohová faktura' if ucel == 'zaloha' else 'faktura – doplatek'} "
                                                 f"{f['cislo']} na {castka:.2f} Kč bez DPH (iDoklad)")
    audit.zapis(conn, kdo, "faktura", f["id"], "zalozeni", None, {"zakazka": z["cislo"], "ucel": ucel, "castka": str(castka),
                                                                  "cislo": f["cislo"]})
    return faktura(conn, f["id"])


def danovy_doklad(conn, kdo, fid):
    """K uhrazené zálohové faktuře vystaví v iDokladu daňový doklad (vyúčtování zálohy)."""
    f = faktura(conn, fid)
    if f["druh"] != "zalohova" or f["stav"] not in ("uhrazeno", "preplaceno"):
        raise HTTPException(status_code=409, detail="Daňový doklad jde vystavit jen k uhrazené zálohové faktuře.")
    try:
        d = idoklad.vyuctuj_zalohu(f["idoklad_id"])
    except idoklad.ChybaIdokladu as e:
        raise HTTPException(status_code=502, detail=str(e))
    nova, _, _ = uloz_doklad(conn, "vydana", d, _meny(), ucel="zaloha", vystavil=kdo)
    conn.execute("UPDATE faktura SET zakazka_id = %s, poptavka_id = %s, firma_id = %s WHERE id = %s",
                 (f["zakazka_id"], f["poptavka_id"], f["firma_id"], nova["id"]))
    audit.zapis(conn, kdo, "faktura", nova["id"], "zalozeni", None, {"danovy_doklad_k": f["cislo"]})
    return faktura(conn, nova["id"])
