"""Vysypání koše – trvalé smazání záznamů z koše (jen administrátor, nevratné).

Záznam s doklady (zakázka, odeslaná nabídka, faktura, smlouva, protokol, skladový pohyb…) trvale smazat nejde –
přeskočí se s důvodem. Auditní záznam zůstává (kdo, kdy, co); u firem a osob se z něj odstraní osobní údaje.
"""
from fastapi import HTTPException

from . import audit

# druh → název, tabulka, objekt v auditu, klíč v auditu, sloupec popisku
DRUHY = {
    "poptavka": {"nazev": "Poptávky", "tabulka": "poptavka", "objekt": "poptavka", "popisek": "cislo"},
    "firma": {"nazev": "Firmy", "tabulka": "zakaznik", "objekt": "zakaznik", "popisek": "nazev"},
    "osoba": {"nazev": "Osoby", "tabulka": "osoba", "objekt": "osoba", "popisek": "jmeno"},
    "karta": {"nazev": "Skladové karty a produkty", "tabulka": "skladova_karta", "objekt": "skladova_karta",
              "popisek": "kod"},
    "aktivita": {"nazev": "Úkoly a události", "tabulka": "aktivita", "objekt": "aktivita", "popisek": "nazev"},
}
DRUHY["produkt"] = DRUHY["karta"]

POTVRZENI = ("TRVALE smazat záznamy z koše? Tuto akci nejde vrátit. Záznamy s doklady (zakázka, odeslaná nabídka, "
             "faktura, smlouva, skladový pohyb) se přeskočí.")


def _pocet(conn, sql, arg):
    return conn.execute(sql, arg).fetchone()["n"]


def prekazky(conn, druh, r):
    """Proč záznam nejde trvale smazat (prázdný seznam = jde)."""
    i, d = r["id"], []
    if druh == "poptavka":
        if _pocet(conn, "SELECT count(*) AS n FROM zakazka WHERE poptavka_id = %s", (i,)):
            d.append("má zakázku")
        if _pocet(conn, "SELECT count(*) AS n FROM nabidka WHERE poptavka_id = %s AND stav <> 'koncept'", (i,)):
            d.append("má odeslanou nabídku")
        if _pocet(conn, "SELECT count(*) AS n FROM faktura WHERE poptavka_id = %s", (i,)):
            d.append("má fakturu")
        if _pocet(conn, "SELECT count(*) AS n FROM smlouva s JOIN nabidka n ON n.id = s.nabidka_id "
                        "WHERE n.poptavka_id = %s", (i,)):
            d.append("má smlouvu")
    elif druh == "firma":
        for sql, duvod in (
                ("SELECT count(*) AS n FROM poptavka WHERE zakaznik_id = %s", "má poptávky (i v koši – smažte je dřív)"),
                ("SELECT count(*) AS n FROM faktura WHERE firma_id = %s", "má faktury"),
                ("SELECT count(*) AS n FROM smlouva WHERE zakaznik_id = %s", "má smlouvy"),
                ("SELECT count(*) AS n FROM protokol WHERE zakaznik_id = %s", "má protokoly"),
                ("SELECT count(*) AS n FROM dodavatel WHERE firma_id = %s", "je dodavatelem v nákupu"),
                ("SELECT count(*) AS n FROM material WHERE dodavatel_firma_id = %s", "je dodavatelem v ceníku"),
                ("SELECT count(*) AS n FROM preprava WHERE dopravce_id = %s", "je dopravcem přepravy"),
                ("SELECT count(*) AS n FROM preprava_nabidka WHERE dopravce_id = %s", "má nabídky přepravy")):
            if _pocet(conn, sql, (i,)):
                d.append(duvod)
    elif druh in ("karta", "produkt"):
        for sql, duvod in (("SELECT count(*) AS n FROM pohyb WHERE karta_id = %s", "má skladové pohyby"),
                           ("SELECT count(*) AS n FROM rezervace WHERE karta_id = %s", "má rezervace v zakázkách"),
                           ("SELECT count(*) AS n FROM objednavka_polozka WHERE karta_id = %s", "je v objednávkách")):
            if _pocet(conn, sql, (i,)):
                d.append(duvod)
    return d


def _smaz(conn, druh, r):
    i = r["id"]
    if druh == "poptavka":
        conn.execute("DELETE FROM aktivita_vazba WHERE typ = 'poptavka' AND zaznam_id = %s", (r["cislo"],))
        conn.execute("DELETE FROM nabidka WHERE poptavka_id = %s", (i,))           # jen koncepty (odeslané brání)
        conn.execute("DELETE FROM poptavka WHERE id = %s", (i,))                   # kalkulace, přílohy, historie kaskádou
    elif druh == "firma":
        conn.execute("DELETE FROM zakaznik WHERE id = %s", (i,))                   # osoby u firmy, adresy, vztahy kaskádou
        conn.execute("UPDATE audit SET stare = NULL, nove = NULL WHERE objekt = 'zakaznik' AND objekt_id = %s", (str(i),))
    elif druh == "osoba":
        conn.execute("DELETE FROM kontakt WHERE osoba_id = %s", (i,))
        conn.execute("DELETE FROM osoba WHERE id = %s", (i,))
        conn.execute("UPDATE audit SET stare = NULL, nove = NULL WHERE objekt = 'osoba' AND objekt_id = %s", (str(i),))
    elif druh in ("karta", "produkt"):
        conn.execute("DELETE FROM aktivita_vazba WHERE typ IN ('karta', 'produkt') AND zaznam_id = %s", (str(i),))
        conn.execute("DELETE FROM skladova_karta WHERE id = %s", (i,))
    elif druh == "aktivita":
        conn.execute("DELETE FROM aktivita WHERE id = %s", (i,))


def vysypat(conn, u, druh, ids=None):
    """Trvale smaže záznamy z koše (ids = označené, None = celý koš). Vrací (smazáno, [(popisek, důvod)])."""
    if "admin" not in (u.get("role") or []):
        raise HTTPException(status_code=403, detail="Vysypat koš může jen administrátor.")
    d = DRUHY.get(druh)
    if not d:
        raise HTTPException(status_code=404, detail="Neznámý koš.")
    sql = f"SELECT * FROM {d['tabulka']} WHERE smazano IS NOT NULL"
    arg = ()
    if ids is not None:
        try:
            ids = sorted({int(x) for x in ids})
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Neplatný výběr záznamů.")
        if not ids:
            raise HTTPException(status_code=400, detail="Nic není označené.")
        sql += " AND id = ANY(%s)"
        arg = (ids,)
    smazano, preskoceno = 0, []
    for r in conn.execute(sql + " ORDER BY id", arg).fetchall():
        popisek = str(r.get(d["popisek"]) or r["id"])
        duvody = prekazky(conn, druh, r)
        if duvody:
            preskoceno.append((popisek, ", ".join(duvody)))
            continue
        try:
            with conn.transaction():                       # savepoint – nečekaná vazba nezastaví zbytek koše
                _smaz(conn, druh, r)
        except Exception as e:                             # noqa: BLE001 – cizí klíč, který kontrola nezná
            preskoceno.append((popisek, f"je navázaný v databázi ({type(e).__name__})"))
            continue
        klic = r["cislo"] if druh == "poptavka" else (r["kod"] if druh in ("karta", "produkt") else r["id"])
        audit.zapis(conn, u["email"], d["objekt"], klic, "trvale_smazano", None,
                    {"popis": popisek if druh not in ("firma", "osoba") else "(osobní údaje odstraněny)"})
        smazano += 1
    return smazano, preskoceno


def zprava(smazano, preskoceno):
    t = f"Trvale smazáno: {smazano}"
    if preskoceno:
        t += f"; ponecháno {len(preskoceno)}: " + "; ".join(f"{p} ({d})" for p, d in preskoceno[:8])
        if len(preskoceno) > 8:
            t += " …"
    return t
