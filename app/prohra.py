"""Prohra obchodu (tlačítko „Prohra“ u nabídky / kalkulace) a klient označený jako nezajímavý.

Prohra uzavře vše, co s poptávkou souvisí: poptávka → Prohráno (s důvodem), nabídky → odmítnuté (koncepty zrušené),
otevřené úkoly a události poptávky a jejích nabídek se zruší; volitelně se klient označí jako nezajímavý
(štítek, firma neaktivní, upozornění u nové poptávky). Když klient nemá jiné otevřené obchody, vypne se mu
automatická lustrace CRIBIS (volba Lustrace na kartě firmy). Výhra je dosavadní „Klient přijal“.
"""
from fastapi import HTTPException

from . import audit

DUVODY = {
    "cena": "Cena",
    "termin": "Termín",
    "konkurence": "Vybral konkurenci",
    "nereaguje": "Klient nereaguje",
    "odlozil": "Odložil nebo zrušil záměr",
    "technicky": "Technicky nevyhovuje",
    "jine": "Jiný důvod",
}


def ma_jine_obchody(conn, zakaznik_id, poptavka_id):
    """Má klient jinou otevřenou poptávku, nabídku nebo rozběhnutou zakázku? (pak se nezajímavý nepředvyplňuje
    a lustrace CRIBIS se nevypíná)"""
    from .poptavky import OTEVRENE
    r = conn.execute(
        "SELECT (SELECT count(*) FROM poptavka WHERE zakaznik_id = %(z)s AND id <> %(p)s AND stav = ANY(%(o)s) "
        "AND smazano IS NULL AND archivovano IS NULL) "
        "+ (SELECT count(*) FROM zakazka zk JOIN poptavka p ON p.id = zk.poptavka_id WHERE p.zakaznik_id = %(z)s "
        "AND zk.stav NOT IN ('uzavreno', 'storno', 'dokonceno')) "
        "+ (SELECT count(*) FROM nabidka n JOIN poptavka p ON p.id = n.poptavka_id WHERE p.zakaznik_id = %(z)s "
        "AND p.id <> %(p)s AND n.stav IN ('koncept', 'odeslana')) AS n",
        {"z": zakaznik_id, "p": poptavka_id, "o": list(OTEVRENE)}).fetchone()
    return r["n"] > 0


def prohra(conn, kdo, cislo, duvod, poznamka="", nezajimavy=False):
    """Prohraná poptávka. Vrací souhrn uzavřeného (pro hlášku)."""
    from . import poptavky as pp
    if duvod and duvod not in DUVODY:
        raise HTTPException(status_code=400, detail="Neznámý důvod prohry.")
    poznamka = (poznamka or "").strip()[:2000]
    p = conn.execute("SELECT * FROM poptavka WHERE cislo = %s FOR UPDATE", (cislo,)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Poptávka nenalezena.")
    if p["stav"] == "vyhrano" or conn.execute("SELECT 1 FROM zakazka WHERE poptavka_id = %s", (p["id"],)).fetchone():
        raise HTTPException(status_code=409, detail="Poptávka je vyhraná a má zakázku – prohru nejde označit.")
    if p["stav"] == "prohrano":
        raise HTTPException(status_code=409, detail="Poptávka už je označená jako prohraná.")
    text = " – ".join(x for x in (DUVODY.get(duvod, ""), poznamka) if x)
    conn.execute("UPDATE poptavka SET prohra_duvod = %s, prohra_poznamka = %s, prohra_kdy = now(), prohra_kdo = %s "
                 "WHERE id = %s", (duvod or "", poznamka, kdo, p["id"]))
    pp.poptavka_stav(conn, kdo, cislo, "prohrano", text or "prohra")
    nab = conn.execute(
        "UPDATE nabidka SET stav = CASE WHEN stav = 'koncept' THEN 'zrusena' ELSE 'odmitnuta' END, zmeneno = now() "
        "WHERE poptavka_id = %s AND stav IN ('koncept', 'odeslana') RETURNING cislo, stav", (p["id"],)).fetchall()
    for n in nab:
        audit.zapis(conn, kdo, "nabidka", n["cislo"], "zmena", None, {"stav": n["stav"], "duvod": "prohra"})
    cisla_nab = [n["cislo"] for n in conn.execute("SELECT cislo FROM nabidka WHERE poptavka_id = %s", (p["id"],))]
    ukoly = conn.execute(
        "UPDATE aktivita a SET stav = 'zruseno', zruseno_s = %(znacka)s, zmeneno = now(), "
        "vysledek = coalesce(nullif(a.vysledek, ''), %(text)s) WHERE a.stav = 'otevreno' AND a.smazano IS NULL AND "
        "(a.poptavka_id = %(pid)s OR EXISTS (SELECT 1 FROM aktivita_vazba v WHERE v.aktivita_id = a.id AND "
        "((v.typ = 'poptavka' AND v.zaznam_id = %(cislo)s) OR (v.typ = 'nabidka' AND v.zaznam_id = ANY(%(nab)s))))) "
        "RETURNING a.id", {"znacka": f"prohra:{p['id']}", "pid": p["id"], "cislo": p["cislo"], "nab": cisla_nab,
                           "text": f"Zrušeno automaticky – poptávka {p['cislo']} prohraná."}).fetchall()
    for r in ukoly:
        audit.zapis(conn, kdo, "aktivita", r["id"], "zruseni", {"stav": "otevreno"},
                    {"stav": "zruseno", "duvod": f"prohra {p['cislo']}"})
    if nezajimavy:
        oznac_nezajimavy(conn, kdo, p["zakaznik_id"], f"Prohra {p['cislo']}" + (f": {text}" if text else ""))
    cribis_vypnuto = False
    z = conn.execute("SELECT cribis_lustrovat FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
    if z and z["cribis_lustrovat"] and not ma_jine_obchody(conn, p["zakaznik_id"], p["id"]):
        conn.execute("UPDATE zakaznik SET cribis_lustrovat = false, zmeneno = now() WHERE id = %s", (p["zakaznik_id"],))
        audit.zapis(conn, kdo, "zakaznik", p["zakaznik_id"], "zmena", {"cribis_lustrovat": True},
                    {"cribis_lustrovat": False, "duvod": f"prohra {p['cislo']} – klient nemá jiné obchody"})
        cribis_vypnuto = True
    return {"nabidky": len(nab), "ukoly": len(ukoly), "nezajimavy": bool(nezajimavy), "cribis_vypnuto": cribis_vypnuto}


def oznac_nezajimavy(conn, kdo, zakaznik_id, duvod):
    z = conn.execute("SELECT id, aktivni, nezajimavy FROM zakaznik WHERE id = %s", (zakaznik_id,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Firma neexistuje.")
    conn.execute("UPDATE zakaznik SET nezajimavy = now(), nezajimavy_duvod = %s, nezajimavy_kdo = %s, aktivni = false, "
                 "zmeneno = now() WHERE id = %s", ((duvod or "")[:500], kdo, zakaznik_id))
    audit.zapis(conn, kdo, "zakaznik", zakaznik_id, "zmena", {"aktivni": z["aktivni"], "nezajimavy": None},
                {"aktivni": False, "nezajimavy": duvod})


def zrus_nezajimavy(conn, kdo, zakaznik_id):
    """Zrušení označení – firma je zase aktivní."""
    z = conn.execute("SELECT nezajimavy_duvod FROM zakaznik WHERE id = %s AND nezajimavy IS NOT NULL",
                     (zakaznik_id,)).fetchone()
    if z is None:
        return False
    conn.execute("UPDATE zakaznik SET nezajimavy = NULL, nezajimavy_duvod = '', nezajimavy_kdo = NULL, aktivni = true, "
                 "zmeneno = now() WHERE id = %s", (zakaznik_id,))
    audit.zapis(conn, kdo, "zakaznik", zakaznik_id, "zmena", {"nezajimavy": z["nezajimavy_duvod"]},
                {"nezajimavy": None, "aktivni": True})
    return True
