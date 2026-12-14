"""Obecný výběr záznamu (Luděk 10. 12. 2026): pole s vybranou hodnotou a tlačítkem „…“, okno se seznamem a
vyhledáváním (filtr podle části názvu, IČO, kódu…) a tlačítkem + pro rychlé založení nového záznamu.

Nový druh výběru = jedna položka v VYBERY: modul práv pro hledání (čtení) a zakládání (zápis), hledání (vrací položky {id, nazev, popis,
data}) a pole formuláře rychlého založení. Na stránce: makro `_vyber.html` → `vyber_zaznam(...)`, chování
`static/vyber.js`; po výběru pole vyšle událost `wf-vyber` s vybranou položkou (detail).
"""
from decimal import Decimal

from fastapi import HTTPException

from . import prava
from . import nakup as nk
from . import sklad as sk


def _cislo(v):
    return float(v) if isinstance(v, Decimal) else v


def _fmt(v, mist=1):
    if v is None:
        return ""
    t = f"{float(v):.{mist}f}".rstrip("0").rstrip(".")
    return t.replace(".", ",")


# --- dodavatelé

def _dodavatel_polozka(d):
    popis = " · ".join(x for x in (
        f"IČO {d['ico']}" if d["ico"] else "",
        f"lhůta {_fmt(d['dodaci_lhuta_tydny'])} týd." if d["dodaci_lhuta_tydny"] is not None else "",
        d["zastupce"] and f"zástupce {d['zastupce']}", d["email"]) if x)
    return {"id": d["id"], "nazev": d["nazev"], "popis": popis,
            "data": {k: _cislo(d[k]) for k in ("dodaci_lhuta_tydny", "zastupce", "zastupce_telefon", "zastupce_email",
                                               "email", "web", "ico")}}


def _hledej_dodavatele(conn, q, limit, u):
    arg = []
    sql = "SELECT * FROM dodavatel WHERE aktivni"
    if q:
        sql += " AND (nazev ILIKE %s OR ico ILIKE %s OR email ILIKE %s OR zastupce ILIKE %s OR kontakt ILIKE %s)"
        arg += [f"%{q}%"] * 5
    sql += " ORDER BY nazev LIMIT %s"
    return [_dodavatel_polozka(d) for d in conn.execute(sql, arg + [limit]).fetchall()]


def _pridej_dodavatele(conn, kdo, f):
    d = nk.dodavatel_zaloz(conn, kdo, nk.dodavatel_data(f))
    return _dodavatel_polozka(d)


# --- skladové karty

def _hledej_karty(conn, q, limit, u):
    arg = []
    sql = "SELECT * FROM skladova_karta WHERE aktivni AND skladova"
    if q:
        sql += (" AND (kod ILIKE %s OR nazev ILIKE %s OR druh ILIKE %s OR dodavatel ILIKE %s "
                "OR coalesce(material_id, '') ILIKE %s)")
        arg += [f"%{q}%"] * 5
    sql += " ORDER BY kod LIMIT %s"
    karty = conn.execute(sql, arg + [limit]).fetchall()
    stavy = {}
    if karty:
        from .strediska import pristupna
        prist_sklady = {r["id"] for r in conn.execute("SELECT id FROM sklad WHERE stredisko_id = ANY(%s) AND aktivni",
                                                      ([s["id"] for s in pristupna(conn, u, "sklad")],)).fetchall()}
        for r in conn.execute(sk._STAV_SQL + " AND k.id = ANY(%s) ORDER BY s.poradi", ([k["id"] for k in karty],)):
            if r["sklad_id"] in prist_sklady:
                stavy.setdefault(r["karta_id"], []).append(r)
    vysledek = []
    for k in karty:
        st = stavy.get(k["id"], [])
        popis = " · ".join(x for x in (
            k["nazev"], k["druh"], k["dodavatel"],
            ", ".join(f"{s['sklad_kod']} volné {_fmt(s['volne'], 3)}" for s in st)) if x)
        vysledek.append({"id": k["id"], "nazev": k["kod"], "popis": popis,
                         "data": {"nazev": k["nazev"], "ks_na_mj": _cislo(k["ks_na_mj"]), "nakupni_mj": k["nakupni_mj"],
                                  "dodavatel_id": k["dodavatel_id"],
                                  "volne": {str(s["sklad_id"]): _cislo(s["volne"]) for s in st}}})
    return vysledek


# --- firmy a osoby (CRM)

def _hledej_osoby(conn, q, limit, u):
    from . import firmy
    return [{"id": o["id"], "nazev": o["jmeno"],
             "popis": " · ".join(x for x in (o["email"], o["telefon"], ", ".join(o["firmy"] or [])) if x), "data": {}}
            for o in firmy.osoby_seznam(conn, q, limit)]


def _pridej_osobu(conn, kdo, f):
    from . import firmy
    d = firmy.osoba_data(f)
    if d["email"] and conn.execute("SELECT 1 FROM osoba WHERE email = %s", (d["email"],)).fetchone():
        raise HTTPException(status_code=409, detail=f"Osoba s e-mailem {d['email']} už existuje – vyhledejte ji.")
    o = firmy.osoba_zaloz(conn, kdo, d)
    return {"id": o["id"], "nazev": o["jmeno"], "popis": " · ".join(x for x in (o["email"], o["telefon"]) if x),
            "data": {}}


def _hledej_firmy(conn, q, limit, u):
    from . import firmy
    return [{"id": z["id"], "nazev": z["nazev"],
             "popis": " · ".join(x for x in (f"IČO {z['ico']}" if z["ico"] else "", z["mesto"],
                                             ", ".join(z["vztahy"] or [])) if x), "data": {}}
            for z in firmy.seznam(conn, q, limit=limit)]


def _hledej_firmy_dodavatele(conn, q, limit, u):
    """Firmy pro dodavatele materiálu: nejdřív firmy se vztahem Dodavatel, pak ostatní."""
    from . import firmy
    rady = firmy.seznam(conn, q, limit=max(limit, 300))
    rady = sorted(rady, key=lambda z: (0 if "dodavatel" in (z["vztahy_kody"] or []) else 1, (z["nazev"] or "").lower()))
    return [{"id": z["id"], "nazev": z["nazev"],
             "popis": " · ".join(x for x in (f"IČO {z['ico']}" if z["ico"] else "", z["mesto"],
                                             ", ".join(z["vztahy"] or [])) if x), "data": {}}
            for z in rady[:limit]]


def _pridej_firmu_dodavatele(conn, kdo, f):
    """Nová firma se vztahem Dodavatel (a nákupním profilem). Stejné IČO = existující firma, jen dostane vztah."""
    import re
    from . import firmy, poptavky as pp
    nazev = " ".join(str(f.get("nazev") or "").split())[:300]
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název firmy.")
    ico = re.sub(r"\s", "", str(f.get("ico") or ""))
    if ico:
        ico = ico.zfill(8)
        if not pp.ico_platne(ico):
            raise HTTPException(status_code=400, detail=f"IČO {ico} není platné.")
        z = conn.execute("SELECT * FROM zakaznik WHERE ico = %s AND smazano IS NULL", (ico,)).fetchone()
        if z:
            firmy.pridej_vztah(conn, z["id"], "dodavatel")
            return {"id": z["id"], "nazev": z["nazev"], "popis": f"IČO {ico} · už v CRM", "data": {}}
    email = str(f.get("email") or "").strip().lower() or None
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=400, detail="Neplatný e-mail.")
    d = {"typ": "firma", "nazev": nazev, "ico": ico or None, "dic": None, "adresa": "", "email": email,
         "telefon": str(f.get("telefon") or "").strip()[:50], "raynet_id": None, "poznamka": ""}
    z, _ = pp.zakaznik_zaloz(conn, kdo, d, prestoze_email=True, vztahy=("dodavatel",))
    web = str(f.get("web") or "").strip()[:300]
    if web:
        conn.execute("UPDATE zakaznik SET web = %s WHERE id = %s", (web, z["id"]))
    return {"id": z["id"], "nazev": z["nazev"], "popis": f"IČO {ico}" if ico else "nová firma", "data": {}}


def _hledej_produkty(conn, q, limit, u):
    from . import produkty
    return [{"id": k["id"], "nazev": k["kod"],
             "popis": " · ".join(x for x in (k["nazev"], k["kategorie"], "služba" if not k["skladova"] else "") if x),
             "data": {"nazev": k["nazev"]}} for k in produkty.seznam(conn, q, limit=limit)]


# --- záznamy pro vazby úkolů a událostí (poptávka, zakázka, objednávka, kampaň, ceník, zdroj)

def _hledej_sql(sql, hledat, poradi):
    def f(conn, q, limit, u):
        arg, w = [], ""
        if q:
            w = " AND (" + " OR ".join(f"{c} ILIKE %s" for c in hledat) + ")"
            arg = [f"%{q}%"] * len(hledat)
        return [{"id": r["id"], "nazev": r["nazev"], "popis": r["popis"] or "", "data": {}}
                for r in conn.execute(f"{sql}{w} ORDER BY {poradi} LIMIT %s", arg + [limit]).fetchall()]
    return f


_hledej_poptavky = _hledej_sql(
    "SELECT p.cislo AS id, p.cislo AS nazev, concat_ws(' · ', z.nazev, p.produkt, p.kod_op) AS popis "
    "FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id WHERE p.smazano IS NULL",
    ["p.cislo", "p.kod_op", "z.nazev"], "p.zmeneno DESC")
_hledej_zakazky = _hledej_sql(
    "SELECT z.cislo AS id, z.cislo AS nazev, concat_ws(' · ', f.nazev, p.cislo, p.kod_op) AS popis "
    "FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id WHERE true",
    ["z.cislo", "p.cislo", "p.kod_op", "f.nazev"], "z.id DESC")
_hledej_nabidky = _hledej_sql(
    "SELECT n.cislo AS id, n.cislo AS nazev, concat_ws(' · ', f.nazev, p.kod_op, n.nazev) AS popis FROM nabidka n "
    "JOIN poptavka p ON p.id = n.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id WHERE n.stav <> 'zrusena'",
    ["n.cislo", "p.cislo", "p.kod_op", "f.nazev"], "n.id DESC")
_hledej_smlouvy = _hledej_sql(
    "SELECT s.cislo AS id, s.cislo AS nazev, concat_ws(' · ', f.nazev, s.nazev) AS popis FROM smlouva s "
    "JOIN zakaznik f ON f.id = s.zakaznik_id WHERE s.stav <> 'zrusena'", ["s.cislo", "s.nazev", "f.nazev"], "s.id DESC")
_hledej_montaze = _hledej_sql(
    "SELECT m.cislo AS id, m.cislo AS nazev, concat_ws(' · ', f.nazev, z.cislo, m.misto) AS popis FROM montaz m "
    "JOIN zakazka z ON z.id = m.zakazka_id JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id "
    "WHERE true", ["m.cislo", "z.cislo", "f.nazev"], "m.id DESC")


def _hledej_servis(druh):
    return _hledej_sql(
        "SELECT s.cislo AS id, s.cislo AS nazev, concat_ws(' · ', f.nazev, s.nazev) AS popis FROM servisni_pripad s "
        f"LEFT JOIN zakaznik f ON f.id = s.firma_id WHERE s.druh = '{druh}'", ["s.cislo", "s.nazev", "f.nazev"], "s.id DESC")


_hledej_objednavky = _hledej_sql(
    "SELECT o.cislo AS id, o.cislo AS nazev, concat_ws(' · ', d.nazev, o.stav) AS popis "
    "FROM objednavka o JOIN dodavatel d ON d.id = o.dodavatel_id WHERE true",
    ["o.cislo", "d.nazev"], "o.id DESC")
_hledej_kampane = _hledej_sql(
    "SELECT k.id::text AS id, k.nazev, concat_ws(' · ', CASE k.kanal WHEN 'email' THEN 'e-mail' ELSE 'SMS' END, k.stav) "
    "AS popis FROM kampan k WHERE true", ["k.nazev"], "k.id DESC")
_hledej_ceniky = _hledej_sql(
    "SELECT c.id::text AS id, c.nazev, concat_ws(' · ', c.mena, 'od ' || to_char(c.platnost_od, 'DD.MM.YYYY')) AS popis "
    "FROM cenik_prodej c WHERE true", ["c.nazev"], "c.platnost_od DESC")
_hledej_zdroje = _hledej_sql(
    "SELECT z.id::text AS id, z.kod || ' ' || z.nazev AS nazev, z.druh AS popis FROM zdroj z WHERE z.aktivni",
    ["z.kod", "z.nazev"], "z.kod")


def _jen_cteni(titulek, modul, hledej):
    return {"titulek": titulek, "novy": None, "cteni": modul, "pridani": None, "hledej": hledej, "pridej": None,
            "pole": []}


VYBERY = {
    "poptavka": _jen_cteni("Vyberte poptávku", "poptavky", _hledej_poptavky),
    "zakazka": _jen_cteni("Vyberte zakázku", "zakazky", _hledej_zakazky),
    "objednavka": _jen_cteni("Vyberte objednávku", "nakup", _hledej_objednavky),
    "nabidka": _jen_cteni("Vyberte nabídku", "kalkulace", _hledej_nabidky),
    "smlouva": _jen_cteni("Vyberte smlouvu", "smlouvy", _hledej_smlouvy),
    "montaz": _jen_cteni("Vyberte montáž", "montaze", _hledej_montaze),
    "reklamace": _jen_cteni("Vyberte reklamaci", "reklamace", _hledej_servis("reklamace")),
    "servis": _jen_cteni("Vyberte servisní případ", "servis", _hledej_servis("servis")),
    "kampan": _jen_cteni("Vyberte marketingovou akci", "marketing", _hledej_kampane),
    "cenik_prodej": _jen_cteni("Vyberte prodejní ceník", "produkty", _hledej_ceniky),
    "zdroj": _jen_cteni("Vyberte zdroj výroby", "zdroje", _hledej_zdroje),
    "dodavatel": {
        "titulek": "Vyberte dodavatele", "novy": "Nový dodavatel",
        "cteni": "dodavatele", "pridani": "dodavatele",
        "hledej": _hledej_dodavatele, "pridej": _pridej_dodavatele,
        "pole": [{"jmeno": "nazev", "popis": "Název", "povinne": True},
                 {"jmeno": "ico", "popis": "IČO"},
                 {"jmeno": "email", "popis": "E-mail pro objednávky", "typ": "email"},
                 {"jmeno": "dodaci_lhuta_tydny", "popis": "Výchozí dodací lhůta (týdny)", "typ": "cislo"},
                 {"jmeno": "zastupce", "popis": "Obchodní zástupce"},
                 {"jmeno": "zastupce_telefon", "popis": "Telefon zástupce"},
                 {"jmeno": "web", "popis": "Web"}],
    },
    "osoba": {
        "titulek": "Vyberte osobu", "novy": "Nová osoba",
        "cteni": "zakaznici", "pridani": "zakaznici",
        "hledej": _hledej_osoby, "pridej": _pridej_osobu,
        "pole": [{"jmeno": "jmeno", "popis": "Příjmení a jméno", "povinne": True},
                 {"jmeno": "email", "popis": "E-mail", "typ": "email"},
                 {"jmeno": "telefon", "popis": "Telefon"}],
    },
    "produkt": {
        "titulek": "Vyberte produkt nebo službu", "novy": None,
        "cteni": "produkty", "pridani": None,
        "hledej": _hledej_produkty, "pridej": None, "pole": [],
    },
    "firma": {
        "titulek": "Vyberte firmu", "novy": None,
        "cteni": "zakaznici", "pridani": None,
        "hledej": _hledej_firmy, "pridej": None, "pole": [],
    },
    "dodavatel_firma": {
        "titulek": "Vyberte firmu dodavatele", "novy": "Nová firma – dodavatel",
        "cteni": "cenik", "pridani": "cenik",
        "hledej": _hledej_firmy_dodavatele, "pridej": _pridej_firmu_dodavatele,
        "pole": [{"jmeno": "nazev", "popis": "Název firmy", "povinne": True},
                 {"jmeno": "ico", "popis": "IČO"},
                 {"jmeno": "email", "popis": "E-mail", "typ": "email"},
                 {"jmeno": "telefon", "popis": "Telefon"},
                 {"jmeno": "web", "popis": "Web"}],
    },
    "karta": {
        "titulek": "Vyberte skladovou kartu", "novy": None,
        "cteni": "sklad", "pridani": None,
        "hledej": _hledej_karty, "pridej": None, "pole": [],
    },
}


def vyber(druh):
    if druh not in VYBERY:
        raise HTTPException(status_code=404, detail="Neznámý výběr.")
    return VYBERY[druh]


def muze_pridat(u, druh):
    v = VYBERY.get(druh)
    return bool(v and v["pridej"] and v["pridani"] and prava.smi(u, v["pridani"], "zapis"))


def hledej(conn, u, druh, q="", limit=50):
    v = vyber(druh)
    if not prava.smi(u, v["cteni"], "cteni"):
        raise HTTPException(status_code=403, detail="K tomuto seznamu nemáte přístup.")
    q = " ".join((q or "").split())[:100]
    return {"titulek": v["titulek"], "novy": v["novy"] if muze_pridat(u, druh) else None, "pole": v["pole"],
            "polozky": v["hledej"](conn, q, max(1, min(200, limit)), u)}


def pridej(conn, u, druh, f):
    v = vyber(druh)
    if not muze_pridat(u, druh):
        raise HTTPException(status_code=403, detail="Nový záznam tady zakládat nemůžete.")
    return v["pridej"](conn, u["email"], f)
