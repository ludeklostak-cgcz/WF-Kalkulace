"""Číselníky s verzemi: materiál, práce a sazby, parametry produktů.

Každé uložení založí novou verzi ceníku (cenik_verze). Změněný řádek se neupravuje na místě:
starý dostane do_verze = nová verze a vloží se nový řádek s od_verze = nová verze. Historie
položky i stav celého ceníku k libovolné verzi tak zůstanou zachované.
"""
import datetime as dt
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from . import audit

ZAMEK_CENIKU = 4711_0001


@dataclass(frozen=True)
class Pole:
    nazev: str              # sloupec v DB
    popis: str              # popisek ve formuláři
    typ: str = "text"       # text | cislo | datum | volba | firma (odkaz na kartu firmy, id nebo prázdné)
    povinne: bool = False
    volby: tuple = ()
    citlive: bool = False   # B2B nákupní ceny – vidí jen admin, správce cen a čtenář
    napoveda: str = ""


@dataclass(frozen=True)
class Tabulka:
    jmeno: str
    nazev: str
    klic: tuple             # sloupce, které identifikují položku napříč verzemi
    pole: tuple
    sloupce_seznamu: tuple  # co ukázat v seznamu
    razeni: str


MATERIAL = Tabulka(
    jmeno="material", nazev="Materiál", klic=("id",),
    razeni="(SELECT min(x.rid) FROM material x WHERE x.id = material.id)",     # pořadí jako v tabulce
    pole=(
        Pole("id", "ID", povinne=True, napoveda="DR-001, KR-105 … Po založení se nemění."),
        Pole("kategorie", "Kategorie"),
        Pole("klic_volby", "Klíč volby", napoveda="Kategorie|text možnosti z formuláře, např. Řezivo|KVH smrk"),
        Pole("nazev", "Název", povinne=True),
        Pole("nakupni_jednotka", "Nákupní jednotka"),
        Pole("cena_nj", "Cena za NJ (Kč bez DPH)", "cislo", povinne=True, napoveda="Cena za jednu nákupní jednotku."),
        Pole("mnozstvi_nj", "Množství v nákupní jednotce", "cislo", povinne=True),
        Pole("mj", "Měrná jednotka (MJ)", povinne=True),
        Pole("dodavatel_firma_id", "Dodavatel", "firma",
             napoveda="Karta firmy (nepovinné). Neznámého dodavatele založíte tlačítkem + v okně výběru."),
        Pole("dodavatel", "Dodavatel (text)", napoveda="Název z tabulky ceníku; u propojené firmy její název"),
        Pole("url", "URL dodavatele / produktu"),
        Pole("stav_ceny", "Stav ceny"),
        Pole("produkty", "Použití (produkty)", napoveda="např. pergola, carport, krov"),
        Pole("kontrola_ceny", "Kontrola ceny", "volba", volby=("ruční", "automatická")),
        Pole("posledni_kontrola", "Poslední kontrola", "datum"),
        Pole("cena_z_webu", "Cena z webu", "cislo"),
        Pole("poznamka", "Poznámka ke kontrole"),
        Pole("b2b_cena_mj", "B2B cena za MJ (Kč bez DPH)", "cislo", citlive=True,
             napoveda="B2B nákupní cena; nepoužívá se v kalkulacích"),
        Pole("b2b_dodavatel", "B2B dodavatel a platnost", citlive=True),
        Pole("aktualizovano", "Aktualizováno", "datum"),
    ),
    sloupce_seznamu=("id", "nazev", "kategorie", "cena_mj", "mj", "dodavatel", "b2b_cena_mj", "aktualizovano"),
)

PRACE = Tabulka(
    jmeno="prace", nazev="Práce a sazby", klic=("id",),
    razeni="(SELECT min(x.rid) FROM prace x WHERE x.id = prace.id)",
    pole=(
        Pole("id", "ID", povinne=True, napoveda="PR-001 … Po založení se nemění."),
        Pole("klic", "Klíč", povinne=True, napoveda="Podle klíče hledá kalkulace – neměnit bez domluvy"),
        Pole("skupina", "Skupina"),
        Pole("nazev", "Činnost / sazba", povinne=True),
        Pole("hodnota", "Hodnota", "cislo", povinne=True),
        Pole("jednotka", "Jednotka"),
        Pole("produkty", "Použití (produkty)"),
        Pole("poznamka", "Poznámka"),
        Pole("aktualizovano", "Aktualizováno", "datum"),
    ),
    sloupce_seznamu=("id", "klic", "nazev", "hodnota", "jednotka", "produkty"),
)

PARAMETR = Tabulka(
    jmeno="parametr", nazev="Parametry a koeficienty", klic=("produkt", "klic"),
    razeni="produkt, (SELECT min(x.rid) FROM parametr x WHERE x.produkt = parametr.produkt AND x.klic = parametr.klic)",
    pole=(
        Pole("produkt", "Produkt", povinne=True, napoveda="krov, pergola … nebo * pro všechny produkty"),
        Pole("klic", "Klíč", povinne=True, napoveda="Podle klíče hledá kalkulace"),
        Pole("skupina", "Skupina"),
        Pole("nazev", "Parametr"),
        Pole("hodnota", "Hodnota (číslo)", "cislo", napoveda="Vyplňte číslo, nebo text níže"),
        Pole("hodnota_text", "Hodnota (text)"),
        Pole("jednotka", "Jednotka"),
        Pole("poznamka", "Poznámka"),
    ),
    sloupce_seznamu=("klic", "nazev", "hodnota", "jednotka", "poznamka"),
)

TABULKY = {t.jmeno: t for t in (MATERIAL, PRACE, PARAMETR)}


# --- převody hodnot

def precti_cislo(text, popis="Hodnota"):
    """'12 500,5' → Decimal('12500.5'); prázdné → None."""
    if text is None:
        return None
    if isinstance(text, (int, float, Decimal)):
        return Decimal(str(text))
    s = str(text).replace(" ", "").replace(" ", "").replace(",", ".").strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        raise HTTPException(status_code=400, detail=f"{popis}: „{text}“ není číslo.")


def precti_datum(text, popis="Datum"):
    if text in (None, ""):
        return None
    if isinstance(text, dt.datetime):
        return text.date()
    if isinstance(text, dt.date):
        return text
    try:
        return dt.date.fromisoformat(str(text).strip()[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{popis}: „{text}“ není datum.")


def normalizuj(tab, zaznam):
    """Převede hodnoty podle typů polí, zkontroluje povinná pole a vrátí čistý slovník."""
    vysledek = {}
    for p in tab.pole:
        v = zaznam.get(p.nazev)
        if p.typ == "cislo":
            v = precti_cislo(v, p.popis)
            if v is not None:
                v = v.quantize(Decimal("0.0001"))
        elif p.typ == "datum":
            v = precti_datum(v, p.popis)
        elif p.typ == "firma":
            v = int(v) if str(v or "").strip().isdigit() else None
        else:
            v = (str(v).strip() if v is not None else "")
            if p.typ == "volba" and v and v not in p.volby:
                raise HTTPException(status_code=400, detail=f"{p.popis}: neplatná volba „{v}“.")
            if p.typ == "volba" and not v:
                v = p.volby[0]
        if p.povinne and v in (None, ""):
            raise HTTPException(status_code=400, detail=f"Chybí povinné pole: {p.popis}.")
        vysledek[p.nazev] = v
    # textová pole, která v DB smí být NULL
    for nullable in ("klic_volby", "url", "hodnota_text"):
        if nullable in vysledek and vysledek[nullable] == "":
            vysledek[nullable] = None
    if tab is PARAMETR and (vysledek["hodnota"] is None) == (vysledek["hodnota_text"] is None):
        raise HTTPException(status_code=400, detail="Parametr musí mít buď číselnou, nebo textovou hodnotu.")
    return vysledek


def _porovnatelne(tab, zaznam):
    out = {}
    for p in tab.pole:
        v = zaznam.get(p.nazev)
        if isinstance(v, Decimal):
            v = v.quantize(Decimal("0.0001"))
        if v == "":
            v = None
        out[p.nazev] = v
    return out


def rozdil(tab, stary, novy):
    """Seznam (pole, stará, nová) hodnot, které se liší."""
    a, b = _porovnatelne(tab, stary), _porovnatelne(tab, novy)
    return [(p.nazev, a[p.nazev], b[p.nazev]) for p in tab.pole if a[p.nazev] != b[p.nazev]]


def _json(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


# --- čtení

def _klic_where(tab):
    return " AND ".join(f"{k} = %s" for k in tab.klic)


def aktualni_verze(conn):
    r = conn.execute("SELECT max(cislo) AS n FROM cenik_verze").fetchone()
    return r["n"] or 0


def seznam(conn, tab, hledat="", filtr=None, verze=None):
    """Aktuální položky (nebo stav k verzi). filtr = {sloupec: hodnota}."""
    podminky, arg = [], []
    if verze is None:
        podminky.append("do_verze IS NULL")
    else:
        podminky.append("od_verze <= %s AND (do_verze IS NULL OR do_verze > %s)")
        arg += [verze, verze]
    for sl, hodnota in (filtr or {}).items():
        if hodnota:
            podminky.append(f"{sl} = %s")
            arg.append(hodnota)
    if hledat:
        textova = [p.nazev for p in tab.pole if p.typ in ("text", "volba")]
        podminky.append("(" + " OR ".join(f"{c} ILIKE %s" for c in textova) + ")")
        arg += [f"%{hledat}%"] * len(textova)
    sql = f"SELECT * FROM {tab.jmeno} WHERE {' AND '.join(podminky)} ORDER BY {tab.razeni}"
    return conn.execute(sql, arg).fetchall()


def polozka(conn, tab, klic):
    return conn.execute(f"SELECT * FROM {tab.jmeno} WHERE {_klic_where(tab)} AND do_verze IS NULL",
                        klic).fetchone()


def historie(conn, tab, klic):
    return conn.execute(
        f"SELECT t.*, v.vytvoreno AS verze_kdy, v.autor AS verze_autor, v.zdroj AS verze_zdroj, "
        f"v.poznamka AS verze_poznamka FROM {tab.jmeno} t JOIN cenik_verze v ON v.cislo = t.od_verze "
        f"WHERE {' AND '.join('t.' + k + ' = %s' for k in tab.klic)} ORDER BY t.od_verze DESC", klic).fetchall()


def hodnoty_sloupce(conn, tab, sloupec):
    return [r["h"] for r in conn.execute(
        f"SELECT DISTINCT {sloupec} AS h FROM {tab.jmeno} WHERE do_verze IS NULL AND {sloupec} <> '' ORDER BY 1")]


# --- zápis

@dataclass
class Zmena:
    tab: Tabulka
    klic: tuple
    novy: dict | None        # None = vyřadit položku


def firma_podle_nazvu(conn, nazev):
    """Jediná nesmazaná firma s tímto názvem (bez ohledu na velikost písmen), jinak None."""
    nazev = (nazev or "").strip()
    if not nazev:
        return None
    r = conn.execute("SELECT min(id) AS id, count(*) AS n FROM zakaznik WHERE smazano IS NULL "
                     "AND lower(trim(nazev)) = lower(%s)", (nazev,)).fetchone()
    return r["id"] if r["n"] == 1 else None


def dodavatel_materialu(conn, novy, stary, zapis=True):
    """Dodavatel materiálu: vybraná firma → text = její název; jen text (import z tabulky, starší položka) →
    propojí se s firmou stejného názvu; import se stejným textem jako dosud nezruší ruční propojení."""
    fid = novy.get("dodavatel_firma_id")
    if fid is None and novy.get("dodavatel"):
        fid = firma_podle_nazvu(conn, novy["dodavatel"])
        if fid is None and stary is not None and stary.get("dodavatel_firma_id") \
                and (stary.get("dodavatel") or "").strip().lower() == novy["dodavatel"].strip().lower():
            fid = stary["dodavatel_firma_id"]
    if fid is not None:
        f = conn.execute("SELECT id, nazev FROM zakaznik WHERE id = %s", (fid,)).fetchone()
        if f is None:
            raise HTTPException(status_code=400, detail="Vybraná firma dodavatele neexistuje.")
        novy["dodavatel_firma_id"], novy["dodavatel"] = f["id"], f["nazev"]
        if zapis:
            from . import firmy
            firmy.pridej_vztah(conn, f["id"], "dodavatel")
    else:
        novy["dodavatel_firma_id"] = None


def uloz(conn, autor, zmeny, zdroj="ruční úprava", poznamka=""):
    """Uloží změny jako jednu novou verzi ceníku. Vrací (číslo verze | None, souhrn).

    Položky beze změny se přeskočí; když se nezměnilo nic, verze nevznikne.
    """
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (ZAMEK_CENIKU,))
    plan = []
    for z in zmeny:
        stary = conn.execute(f"SELECT * FROM {z.tab.jmeno} WHERE {_klic_where(z.tab)} AND do_verze IS NULL "
                             "FOR UPDATE", z.klic).fetchone()
        if z.novy is None:
            if stary is not None:
                plan.append((z, stary, "vyrazeni", []))
            continue
        if z.tab is MATERIAL:
            z.novy = dict(z.novy)
            dodavatel_materialu(conn, z.novy, stary)
        if stary is None:
            plan.append((z, None, "zalozeni", []))
            continue
        d = rozdil(z.tab, stary, z.novy)
        if d:
            plan.append((z, stary, "zmena", d))
    souhrn = {"zalozeni": 0, "zmena": 0, "vyrazeni": 0}
    if not plan:
        return None, souhrn
    verze = conn.execute("INSERT INTO cenik_verze (autor, zdroj, poznamka) VALUES (%s, %s, %s) RETURNING cislo",
                         (autor, zdroj, poznamka)).fetchone()["cislo"]
    for z, stary, akce, d in plan:
        tab = z.tab
        if stary is not None:
            conn.execute(f"UPDATE {tab.jmeno} SET do_verze = %s WHERE rid = %s", (verze, stary["rid"]))
        if z.novy is not None:
            sloupce = [p.nazev for p in tab.pole]
            conn.execute(
                f"INSERT INTO {tab.jmeno} ({', '.join(sloupce)}, od_verze) "
                f"VALUES ({', '.join(['%s'] * len(sloupce))}, %s)",
                [z.novy[s] for s in sloupce] + [verze])
        obj_id = "/".join(z.klic)
        if akce == "zmena":
            audit.zapis(conn, autor, tab.jmeno, obj_id, "zmena",
                        {p: _json(a) for p, a, _ in d} | {"verze": verze - 1},
                        {p: _json(b) for p, _, b in d} | {"verze": verze})
        elif akce == "zalozeni":
            audit.zapis(conn, autor, tab.jmeno, obj_id, "zalozeni", None,
                        {k: _json(v) for k, v in z.novy.items() if v not in (None, "")} | {"verze": verze})
        else:
            audit.zapis(conn, autor, tab.jmeno, obj_id, "vyrazeni", {"nazev": stary.get("nazev")}, {"verze": verze})
        souhrn[akce] += 1
    return verze, souhrn


def verze_seznam(conn, limit=50):
    return conn.execute(
        "SELECT v.*, "
        " (SELECT count(*) FROM material WHERE od_verze = v.cislo OR do_verze = v.cislo) "
        "+(SELECT count(*) FROM prace WHERE od_verze = v.cislo OR do_verze = v.cislo) "
        "+(SELECT count(*) FROM parametr WHERE od_verze = v.cislo OR do_verze = v.cislo) AS radku "
        "FROM cenik_verze v ORDER BY cislo DESC LIMIT %s", (limit,)).fetchall()


def zmeny_ve_verzi(conn, cislo):
    """Pro každou tabulku seznam (akce, klíč, starý řádek, nový řádek, rozdíly) změněných ve verzi."""
    vysledek = {}
    for tab in TABULKY.values():
        nove = {tuple(r[k] for k in tab.klic): r for r in
                conn.execute(f"SELECT * FROM {tab.jmeno} WHERE od_verze = %s", (cislo,))}
        stare = {tuple(r[k] for k in tab.klic): r for r in
                 conn.execute(f"SELECT * FROM {tab.jmeno} WHERE do_verze = %s", (cislo,))}
        polozky = []
        for k in sorted(set(nove) | set(stare)):
            n, s = nove.get(k), stare.get(k)
            akce = "zmena" if n and s else ("zalozeni" if n else "vyrazeni")
            polozky.append((akce, k, s, n, rozdil(tab, s, n) if n and s else []))
        if polozky:
            vysledek[tab.jmeno] = polozky
    return vysledek
