"""Obecný výběr záznamu (Luděk 10. 12. 2026): pole s vybranou hodnotou a tlačítkem „…“, okno se seznamem a
vyhledáváním (filtr podle části názvu, IČO, kódu…) a tlačítkem + pro rychlé založení nového záznamu.

Nový druh výběru = jedna položka v VYBERY: kdo smí hledat a zakládat, hledání (vrací položky {id, nazev, popis,
data}) a pole formuláře rychlého založení. Na stránce: makro `_vyber.html` → `vyber_zaznam(...)`, chování
`static/vyber.js`; po výběru pole vyšle událost `wf-vyber` s vybranou položkou (detail).
"""
from decimal import Decimal

from fastapi import HTTPException

from . import auth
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
    sql = "SELECT * FROM skladova_karta WHERE aktivni"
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
                                                      ([s["id"] for s in pristupna(conn, u)],)).fetchall()}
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


VYBERY = {
    "dodavatel": {
        "titulek": "Vyberte dodavatele", "novy": "Nový dodavatel",
        "cteni": ("sklad", "planovac", "technik", "obchodnik", "ctenar", "spravce_cen"), "pridani": ("sklad",),
        "hledej": _hledej_dodavatele, "pridej": _pridej_dodavatele,
        "pole": [{"jmeno": "nazev", "popis": "Název", "povinne": True},
                 {"jmeno": "ico", "popis": "IČO"},
                 {"jmeno": "email", "popis": "E-mail pro objednávky", "typ": "email"},
                 {"jmeno": "dodaci_lhuta_tydny", "popis": "Výchozí dodací lhůta (týdny)", "typ": "cislo"},
                 {"jmeno": "zastupce", "popis": "Obchodní zástupce"},
                 {"jmeno": "zastupce_telefon", "popis": "Telefon zástupce"},
                 {"jmeno": "web", "popis": "Web"}],
    },
    "karta": {
        "titulek": "Vyberte skladovou kartu", "novy": None,
        "cteni": ("sklad", "planovac", "technik", "obchodnik", "vyroba", "ctenar", "spravce_cen"), "pridani": (),
        "hledej": _hledej_karty, "pridej": None, "pole": [],
    },
}


def vyber(druh):
    if druh not in VYBERY:
        raise HTTPException(status_code=404, detail="Neznámý výběr.")
    return VYBERY[druh]


def muze_pridat(u, druh):
    v = VYBERY.get(druh)
    return bool(v and v["pridej"] and auth.ma_roli(u, *v["pridani"]))


def hledej(conn, u, druh, q="", limit=50):
    v = vyber(druh)
    if not auth.ma_roli(u, *v["cteni"]):
        raise HTTPException(status_code=403, detail="K tomuto seznamu nemáte přístup.")
    q = " ".join((q or "").split())[:100]
    return {"titulek": v["titulek"], "novy": v["novy"] if muze_pridat(u, druh) else None, "pole": v["pole"],
            "polozky": v["hledej"](conn, q, max(1, min(200, limit)), u)}


def pridej(conn, u, druh, f):
    v = vyber(druh)
    if not muze_pridat(u, druh):
        raise HTTPException(status_code=403, detail="Nový záznam tady zakládat nemůžete.")
    return v["pridej"](conn, u["email"], f)
