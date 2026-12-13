"""Boční panel detailu záznamu: Historie (kdo, kdy, co) a Souvislosti (odkazy na navázané záznamy v jiných modulech).

Stránka nic nedeklaruje – panel se pozná podle adresy (STRANKY). base.html vloží prázdný panel a ten si obsah
načte z GET /api/panel?cesta=… (rychlé načtení stránky, panel jde zavřít). Stav rozbalení si pamatuje uživatel
(uzivatel.panel). Nový druh detailu = řádek ve STRANKY + větve v historie() a souvislosti().
"""
import re
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import prava

PRAHA = ZoneInfo("Europe/Prague")

# adresa detailu → druh záznamu (skupiny regexu = klíče)
STRANKY = [
    (re.compile(r"^/poptavky/(P-\d{2}-\d+)$"), "poptavka"),
    (re.compile(r"^/poptavky/(P-\d{2}-\d+)/kalkulace/(\d+)$"), "kalkulace"),
    (re.compile(r"^/firmy/(\d+)$"), "firma"),
    (re.compile(r"^/osoby/(\d+)$"), "osoba"),
    (re.compile(r"^/zakazky/(Z-\d{2}-\d+)$"), "zakazka"),
    (re.compile(r"^/aktivity/(\d+)$"), "aktivita"),
    (re.compile(r"^/nabidky/(NWF-\d{2}-\d+)$"), "nabidka"),
    (re.compile(r"^/smlouvy/(SWF-\d{2}-\d+(?:-D\d+)?)$"), "smlouva"),
    (re.compile(r"^/protokoly/((?:PP|DL)-\d{2}-\d+)$"), "protokol"),
    (re.compile(r"^/nakup/objednavky/(OBJ-\d{2}-\d+)$"), "objednavka"),
    (re.compile(r"^/logistika/(PR-\d{2}-\d+)$"), "preprava"),
    (re.compile(r"^/sklad/karta/(\d+)$"), "karta"),
    (re.compile(r"^/produkty/(\d+)$"), "produkt"),
    (re.compile(r"^/montaze/(MO-\d{2}-\d+)$"), "montaz"),
    (re.compile(r"^/reklamace/(RK-\d{2}-\d+)$"), "reklamace"),
    (re.compile(r"^/servis/(SV-\d{2}-\d+)$"), "servis"),
]
# druh → modul práv (čtení nutné pro panel i pro odkazy daného druhu)
MODUL = {"poptavka": "poptavky", "kalkulace": "kalkulace", "firma": "zakaznici", "osoba": "zakaznici",
         "zakazka": "zakazky", "aktivita": "aktivity", "nabidka": "kalkulace", "smlouva": "smlouvy",
         "protokol": "protokoly", "objednavka": "nakup", "preprava": "logistika", "karta": "sklad",
         "produkt": "produkty", "faktura": "faktury", "montaz": "montaze", "reklamace": "reklamace", "servis": "servis"}

VYCHOZI_STAV = {"skryt": False, "historie": True, "souvislosti": True}


def rozpoznej(cesta):
    """'/poptavky/P-26-0001?tab=x' → ('poptavka', ('P-26-0001',)) nebo None."""
    cesta = (cesta or "").split("?")[0].split("#")[0].rstrip("/") or "/"
    for vzor, druh in STRANKY:
        m = vzor.match(cesta)
        if m:
            return druh, m.groups()
    return None


def ma_panel(u, cesta):
    r = rozpoznej(cesta)
    return bool(u and u.get("role") and r and prava.smi(u, MODUL[r[0]], "cteni"))


def stav_panelu(u):
    s = dict(VYCHOZI_STAV)
    s.update((u or {}).get("panel") or {})
    return s


def uloz_stav(conn, u, zmena):
    s = stav_panelu(u)
    s.update({k: bool(v) for k, v in (zmena or {}).items() if k in VYCHOZI_STAV})
    conn.execute("UPDATE uzivatel SET panel = %s WHERE email = %s", (Jsonb(s), u["email"]))
    return s


# --- načtení záznamu (None = neexistuje / nepatří uživateli) ------------------------------------------------
def _jeden(conn, sql, arg):
    return conn.execute(sql, arg).fetchone()


def zaznam(conn, u, druh, klice):
    k = klice[0]
    q = {
        "poptavka": lambda: ("SELECT * FROM poptavka WHERE cislo = %s", (k,)),
        "kalkulace": lambda: ("SELECT k.*, p.cislo, p.zakaznik_id, p.kontakt_id, p.obchodnik, p.technik, p.vytvoril AS p_vytvoril "
                      "FROM kalkulace k JOIN poptavka p ON p.id = k.poptavka_id WHERE p.cislo = %s AND k.verze = %s",
                      (k, int(klice[1]) if len(klice) > 1 else 0)),
        "firma": lambda: ("SELECT * FROM zakaznik WHERE id = %s", (int(k),)),
        "osoba": lambda: ("SELECT * FROM osoba WHERE id = %s", (int(k),)),
        "zakazka": lambda: ("SELECT z.*, p.cislo AS poptavka_cislo, p.zakaznik_id, p.obchodnik, p.technik, p.vytvoril AS p_vytvoril "
                    "FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.cislo = %s", (k,)),
        "aktivita": lambda: ("SELECT * FROM aktivita WHERE id = %s", (int(k),)),
        "nabidka": lambda: ("SELECT n.*, p.cislo AS poptavka_cislo, p.zakaznik_id FROM nabidka n "
                    "JOIN poptavka p ON p.id = n.poptavka_id WHERE n.cislo = %s", (k,)),
        "smlouva": lambda: ("SELECT * FROM smlouva WHERE cislo = %s", (k,)),
        "protokol": lambda: ("SELECT * FROM protokol WHERE cislo = %s", (k,)),
        "objednavka": lambda: ("SELECT o.*, d.firma_id AS dodavatel_firma_id, d.nazev AS dodavatel_nazev FROM objednavka o "
                       "LEFT JOIN dodavatel d ON d.id = o.dodavatel_id WHERE o.cislo = %s", (k,)),
        "preprava": lambda: ("SELECT * FROM preprava WHERE cislo = %s", (k,)),
        "karta": lambda: ("SELECT * FROM skladova_karta WHERE id = %s", (int(k),)),
        "produkt": lambda: ("SELECT * FROM skladova_karta WHERE id = %s", (int(k),)),
        "reklamace": lambda: ("SELECT * FROM servisni_pripad WHERE cislo = %s AND druh = 'reklamace'", (k,)),
        "servis": lambda: ("SELECT * FROM servisni_pripad WHERE cislo = %s AND druh = 'servis'", (k,)),
        "montaz": lambda: ("SELECT m.*, z.cislo AS zakazka_cislo, z.poptavka_id, p.zakaznik_id FROM montaz m "
                   "JOIN zakazka z ON z.id = m.zakazka_id JOIN poptavka p ON p.id = z.poptavka_id WHERE m.cislo = %s", (k,)),
    }[druh]()
    r = _jeden(conn, *q)
    if not r:
        return None
    modul = MODUL[druh]
    if prava.rozsah(u, modul, "cteni") == "moje":            # rozsah „Jen moje“ – stejně jako detail stránky
        e = u["email"]
        if druh == "aktivita":
            if e not in (r["resitel"], r["vytvoril"]) and e not in (r.get("ucastnici") or []):
                return None
        elif druh in ("kalkulace", "zakazka"):
            if e not in (r["obchodnik"], r["technik"], r["p_vytvoril"]):
                return None
        elif druh == "poptavka" and not prava.je_moje(u, r):
            return None
    return r


# --- historie -------------------------------------------------------------------------------------------------
AKCE = {"zalozeni": "Založeno", "zmena": "Změna", "smazani": "Přesunuto do koše", "obnoveni": "Obnoveno",
        "archivace": "Archivováno", "aktivace": "Aktivováno", "zamitnuti": "Zamítnuto", "zruseni": "Zrušeno",
        "trvale_smazano": "Trvale smazáno", "anonymizace": "Anonymizováno (GDPR)", "vztahy": "Vztahy firmy",
        "adresa_pridana": "Nová adresa", "adresa_zmenena": "Změna adresy", "adresa_smazana": "Smazaná adresa",
        "kredit": "Kredit a platby", "cenik": "Ceník firmy", "ares": "Doplněno z ARES", "dokument_nahran": "Nový dokument",
        "dokument_smazan": "Smazaný dokument", "stav": "Změna stavu", "odeslani": "Odesláno", "podpis": "Podepsáno"}
_SKRYTA_POLE = {"hromadne", "vstupy", "vysledek", "korekce", "koeficienty", "nabidka_korekce", "volne_polozky",
                "obsah", "podpis_predal", "podpis_prevzal", "pdf", "texty", "polozky", "udaje", "pasaze", "clanky"}


def _hodnota(v):
    if isinstance(v, bool):
        return "ano" if v else "ne"
    if v is None or v == "":
        return "—"
    if isinstance(v, (int, float)):
        return f"{v:,.0f}".replace(",", "\u00a0") if float(v).is_integer() else f"{v:,.2f}".replace(",", "\u00a0").replace(".", ",")
    if isinstance(v, (dict, list)):
        return "…"
    t = str(v)
    return t if len(t) <= 40 else t[:38] + "…"


def _popis_zmen(stare, nove):
    stare, nove = stare if isinstance(stare, dict) else {}, nove if isinstance(nove, dict) else {}
    casti = []
    for k in list(nove) + [k for k in stare if k not in nove]:
        if k in _SKRYTA_POLE or stare.get(k) == nove.get(k):
            continue
        jmeno = k.replace("_", " ")
        if k in stare and k in nove:
            casti.append(f"{jmeno}: {_hodnota(stare[k])} → {_hodnota(nove[k])}")
        else:
            casti.append(f"{jmeno}: {_hodnota(nove.get(k, stare.get(k)))}")
    return " · ".join(casti[:4]) + (" …" if len(casti) > 4 else "")


def _audit(conn, podminka, arg):
    return [{"kdy": r["kdy"], "kdo": r["kdo"],
             "text": AKCE.get(r["akce"], r["akce"].replace("_", " ").capitalize())
                     + ({"kontakt": " (osoba u firmy)", "dodavatel": " (nákup)"}.get(r["objekt"], "")),
             "detail": _popis_zmen(r["stare"], r["nove"])}
            for r in conn.execute(f"SELECT * FROM audit WHERE {podminka} ORDER BY kdy DESC, id DESC LIMIT 150", arg)]


def _udalosti(conn, tabulka, sloupec, i, filtr=None):
    sql = f"SELECT kdy, kdo, text FROM {tabulka} WHERE {sloupec} = %s"
    arg = [i]
    if filtr:
        sql += " AND text ~ %s"
        arg.append(filtr)
    return [{"kdy": r["kdy"], "kdo": r["kdo"], "text": r["text"], "detail": ""}
            for r in conn.execute(sql + " ORDER BY kdy DESC, id DESC LIMIT 150", arg)]


def historie(conn, druh, r):
    if druh == "poptavka":
        h = _udalosti(conn, "poptavka_udalost", "poptavka_id", r["id"])
    elif druh == "kalkulace":
        h = _audit(conn, "objekt = 'kalkulace' AND objekt_id = %s", (f"{r['cislo']}/V{r['verze']}",))
        h += [x for x in _udalosti(conn, "poptavka_udalost", "poptavka_id", r["poptavka_id"], rf"\mV{r['verze']}\M")
              if not any(abs((x["kdy"] - y["kdy"]).total_seconds()) < 2 for y in h)]
        h.append({"kdy": r["vytvoreno"], "kdo": r["vytvoril"], "text": f"Spočítána verze V{r['verze']}",
                  "detail": r.get("poznamka") or ""})
    elif druh == "firma":
        h = _audit(conn, "(objekt = 'zakaznik' AND objekt_id = %(f)s) OR (objekt = 'kontakt' AND objekt_id IN "
                         "(SELECT id::text FROM kontakt WHERE zakaznik_id = %(fi)s)) OR (objekt = 'dodavatel' AND "
                         "objekt_id IN (SELECT nazev FROM dodavatel WHERE firma_id = %(fi)s))",
                   {"f": str(r["id"]), "fi": r["id"]})
    elif druh == "zakazka":
        h = _udalosti(conn, "zakazka_udalost", "zakazka_id", r["id"])
        h += _audit(conn, "objekt = 'zakazka' AND objekt_id = %s AND akce NOT IN ('zmena', 'stav')", (r["cislo"],))
    elif druh == "objednavka":
        h = _udalosti(conn, "objednavka_udalost", "objednavka_id", r["id"])
    elif druh == "preprava":
        h = _udalosti(conn, "preprava_udalost", "preprava_id", r["id"])
    elif druh == "montaz":
        h = _udalosti(conn, "montaz_udalost", "montaz_id", r["id"])
    elif druh in ("reklamace", "servis"):
        h = _udalosti(conn, "servis_udalost", "pripad_id", r["id"])
    else:
        objekt, klic = {"osoba": ("osoba", r["id"]), "aktivita": ("aktivita", r["id"]),
                        "nabidka": ("nabidka", r.get("cislo")), "smlouva": ("smlouva", r.get("cislo")),
                        "protokol": ("protokol", r.get("cislo")), "karta": ("skladova_karta", r.get("kod")),
                        "produkt": ("skladova_karta", r.get("kod"))}[druh]
        h = _audit(conn, "objekt = %s AND objekt_id = %s", (objekt, str(klic)))
    if not any("založ" in x["text"].lower() for x in h) and r.get("vytvoreno") and druh != "kalkulace":
        h.append({"kdy": r["vytvoreno"], "kdo": r.get("vytvoril") or "", "text": "Založeno", "detail": ""})
    h.sort(key=lambda x: x["kdy"], reverse=True)
    h = h[:150]
    emaily = {x["kdo"] for x in h if x["kdo"]}
    jmena = {z["email"]: z["jmeno"] for z in conn.execute(
        "SELECT email, jmeno FROM uzivatel WHERE email = ANY(%s) AND coalesce(jmeno, '') <> ''", (list(emaily),))}
    for x in h:
        x["kdo_jmeno"] = jmena.get(x["kdo"], x["kdo"] or "systém")
        x["kdy_text"] = x["kdy"].astimezone(PRAHA).strftime("%d. %m. %Y %H:%M")
    return h


# --- souvislosti ----------------------------------------------------------------------------------------------
def _kc(x):
    return f"{round(float(x)):,} Kč".replace(",", " ") if x is not None else ""


def _skupina(nazev, ikona, druh, radky, text, url, popis=lambda r: ""):
    return {"nazev": nazev, "ikona": ikona, "druh": druh,
            "polozky": [{"text": text(x), "url": url(x), "popis": popis(x)} for x in radky]}


def _firma(conn, fid):
    return conn.execute("SELECT id, nazev, ico FROM zakaznik WHERE id = %s", (fid,)).fetchall() if fid else []


def _sk_firma(conn, fid, nazev="Firma"):
    return _skupina(nazev, "zakaznik", "firma", _firma(conn, fid), lambda x: x["nazev"], lambda x: f"/firmy/{x['id']}",
                    lambda x: f"IČO {x['ico']}" if x["ico"] else "")


def _sk_poptavky(conn, kde, arg, nazev="Poptávky"):
    from .poptavky import STAVY
    radky = conn.execute(f"SELECT cislo, produkt, stav, smazano FROM poptavka WHERE {kde} ORDER BY vytvoreno DESC LIMIT 30",
                         arg).fetchall()
    return _skupina(nazev, "poptavky", "poptavka", radky, lambda x: x["cislo"], lambda x: f"/poptavky/{x['cislo']}",
                    lambda x: " · ".join(filter(None, [x["produkt"], STAVY.get(x["stav"], x["stav"]),
                                                       "v koši" if x["smazano"] else ""])))


def _sk_kalkulace(conn, pid, cislo, krome=None):
    from .kalkulace import STAVY
    radky = conn.execute("SELECT verze, varianta, stav, cena FROM kalkulace WHERE poptavka_id = %s ORDER BY verze DESC",
                         (pid,)).fetchall()
    radky = [x for x in radky if x["verze"] != krome]
    return _skupina("Kalkulace" if krome is None else "Další verze kalkulace", "kalkulace", "kalkulace", radky,
                    lambda x: f"V{x['verze']}" + (f" – {x['varianta']}" if x["varianta"] else ""),
                    lambda x: f"/poptavky/{cislo}/kalkulace/{x['verze']}",
                    lambda x: f"{STAVY.get(x['stav'], x['stav'])} · {_kc(x['cena'])}")


def _sk_nabidky(conn, kde, arg):
    from .nabidky import STAVY
    radky = conn.execute(f"SELECT cislo, stav, bez_dph FROM nabidka WHERE {kde} ORDER BY id DESC LIMIT 20", arg).fetchall()
    return _skupina("Nabídky", "faktura", "nabidka", radky, lambda x: x["cislo"], lambda x: f"/nabidky/{x['cislo']}",
                    lambda x: f"{STAVY.get(x['stav'], x['stav'])} · {_kc(x['bez_dph'])}")


def _sk_zakazky(conn, kde, arg):
    from .zakazky import STAVY
    radky = conn.execute(f"SELECT z.cislo, z.stav FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE {kde} "
                         "ORDER BY z.id DESC LIMIT 30", arg).fetchall()
    return _skupina("Zakázky", "zakazky", "zakazka", radky, lambda x: x["cislo"], lambda x: f"/zakazky/{x['cislo']}",
                    lambda x: STAVY.get(x["stav"], x["stav"]))


def _sk_smlouvy(conn, kde, arg):
    from .smlouvy import STAVY
    radky = conn.execute(f"SELECT DISTINCT s.id, s.cislo, s.nazev, s.stav FROM smlouva s WHERE {kde} ORDER BY s.id DESC LIMIT 20",
                         arg).fetchall()
    return _skupina("Smlouvy", "smlouva", "smlouva", radky, lambda x: x["cislo"], lambda x: f"/smlouvy/{x['cislo']}",
                    lambda x: " · ".join(filter(None, [x["nazev"], STAVY.get(x["stav"], x["stav"])])))


def _sk_protokoly(conn, kde, arg):
    from .protokoly import STAVY
    radky = conn.execute(f"SELECT cislo, druh, stav FROM protokol WHERE {kde} ORDER BY id DESC LIMIT 20", arg).fetchall()
    return _skupina("Protokoly", "protokol", "protokol", radky, lambda x: x["cislo"], lambda x: f"/protokoly/{x['cislo']}",
                    lambda x: ("předávací" if x["druh"] == "predavaci" else "dodací list") + " · " + STAVY.get(x["stav"], x["stav"]))


def _sk_faktury(conn, kde, arg):
    radky = conn.execute(f"SELECT id, cislo, druh, s_dph, uhrazeno, stav FROM faktura WHERE {kde} ORDER BY id DESC LIMIT 20",
                         arg).fetchall()
    return _skupina("Faktury", "faktura", "faktura", radky, lambda x: x["cislo"] or f"#{x['id']}",
                    lambda x: f"/faktury?q={x['cislo'] or ''}",
                    lambda x: f"{ {'zalohova': 'záloha', 'vydana': 'faktura', 'dobropis': 'dobropis'}.get(x['druh'], x['druh'])} · "
                              f"{_kc(x['s_dph'])} · {x['stav'] or ''}")


def _sk_aktivity(conn, kde, arg):
    radky = conn.execute(f"SELECT DISTINCT a.id, a.druh, a.nazev, a.stav, a.zacatek, a.soukroma, a.resitel, a.vytvoril "
                         f"FROM aktivita a WHERE a.smazano IS NULL AND ({kde}) ORDER BY a.zacatek DESC NULLS LAST, a.id DESC "
                         "LIMIT 30", arg).fetchall()

    def popis(x):
        cast = ["úkol" if x["druh"] == "ukol" else "událost",
                {"otevreno": "otevřeno", "hotovo": "hotovo", "zruseno": "zrušeno"}.get(x["stav"], x["stav"])]
        if x["zacatek"]:
            cast.append(x["zacatek"].astimezone(PRAHA).strftime("%d. %m. %Y"))
        return " · ".join(cast)
    return _skupina("Úkoly a události", "ok", "aktivita", radky,
                    lambda x: "Soukromé" if x["soukroma"] else x["nazev"], lambda x: f"/aktivity/{x['id']}", popis)


def _sk_prepravy(conn, kde, arg):
    from .logistika import STAVY
    radky = conn.execute(f"SELECT cislo, stav, kam FROM preprava WHERE {kde} ORDER BY id DESC LIMIT 20", arg).fetchall()
    return _skupina("Přepravy", "doprava", "preprava", radky, lambda x: x["cislo"], lambda x: f"/logistika/{x['cislo']}",
                    lambda x: " · ".join(filter(None, [STAVY.get(x["stav"], x["stav"]), x["kam"]])))


def _sk_objednavky(conn, kde, arg):
    from .nakup import STAVY
    radky = conn.execute(f"SELECT DISTINCT o.id, o.cislo, o.stav FROM objednavka o WHERE {kde} ORDER BY o.id DESC LIMIT 20",
                         arg).fetchall()
    return _skupina("Objednávky materiálu", "nakup", "objednavka", radky, lambda x: x["cislo"],
                    lambda x: f"/nakup/objednavky/{x['cislo']}", lambda x: STAVY.get(x["stav"], x["stav"]))


def _sk_karty(conn, kde, arg, nazev="Skladové karty"):
    radky = conn.execute(f"SELECT DISTINCT k.id, k.kod, k.nazev, k.skladova FROM skladova_karta k WHERE {kde} "
                         "ORDER BY k.kod LIMIT 30", arg).fetchall()
    return _skupina(nazev, "sklad", "karta", radky, lambda x: f"{x['kod']} {x['nazev']}",
                    lambda x: f"/sklad/karta/{x['id']}" if x["skladova"] else f"/produkty/{x['id']}")


def _sk_montaze(conn, kde, arg):
    from .montaze import STAVY
    radky = conn.execute(f"SELECT m.cislo, m.stav, m.potvrzeno_od, m.termin_od, c.nazev AS ceta FROM montaz m "
                         f"LEFT JOIN zdroj c ON c.id = m.ceta_id WHERE {kde} ORDER BY m.id DESC LIMIT 20", arg).fetchall()
    return _skupina("Montáže", "montaz", "montaz", radky, lambda x: x["cislo"], lambda x: f"/montaze/{x['cislo']}",
                    lambda x: " · ".join(filter(None, [STAVY.get(x["stav"], x["stav"]), x["ceta"],
                                                       (x["potvrzeno_od"] or x["termin_od"]).strftime("%d. %m. %Y")
                                                       if (x["potvrzeno_od"] or x["termin_od"]) else ""])))


def _sk_servis(conn, kde, arg, druh):
    from .servis import STAVY
    radky = conn.execute(f"SELECT s.cislo, s.stav, s.nazev FROM servisni_pripad s WHERE s.druh = %(druh)s AND ({kde}) "
                         "ORDER BY s.id DESC LIMIT 20", {**arg, "druh": druh}).fetchall()
    return _skupina("Reklamace" if druh == "reklamace" else "Servis", druh, druh, radky, lambda x: x["cislo"],
                    lambda x: f"/{druh}/{x['cislo']}", lambda x: f"{STAVY.get(x['stav'], x['stav'])} · {x['nazev']}")


def _sk_osoby_firmy(conn, fid):
    radky = conn.execute("SELECT o.id, coalesce(o.jmeno, k.jmeno) AS jmeno, k.funkce, k.hlavni FROM kontakt k "
                         "LEFT JOIN osoba o ON o.id = k.osoba_id WHERE k.zakaznik_id = %s AND (o.id IS NULL OR o.smazano IS NULL) "
                         "ORDER BY k.hlavni DESC, 2", (fid,)).fetchall()
    return _skupina("Osoby", "zakaznici", "osoba", [x for x in radky if x["id"]], lambda x: x["jmeno"],
                    lambda x: f"/osoby/{x['id']}", lambda x: " · ".join(filter(None, [x["funkce"], "hlavní" if x["hlavni"] else ""])))


def _sk_osoba(conn, kontakt_id):
    radky = conn.execute("SELECT o.id, o.jmeno, k.funkce FROM kontakt k JOIN osoba o ON o.id = k.osoba_id "
                         "WHERE k.id = %s", (kontakt_id,)).fetchall() if kontakt_id else []
    return _skupina("Kontaktní osoba", "zakaznici", "osoba", radky, lambda x: x["jmeno"], lambda x: f"/osoby/{x['id']}",
                    lambda x: x["funkce"] or "")


def _vazby_aktivity(conn, aid):
    """Libovolné vazby úkolu (aktivita_vazba) jako jedna skupina."""
    from .aktivity import VAZBY
    radky = conn.execute("SELECT typ, zaznam_id, nazev FROM aktivita_vazba WHERE aktivita_id = %s ORDER BY id", (aid,)).fetchall()
    druhy = {"poptavka": "poptavka", "zakazka": "zakazka", "objednavka": "objednavka", "produkt": "produkt",
             "karta": "karta", "kampan": None, "cenik": None, "zdroj": None, "dodavatel": None}
    sk = _skupina("Další vazby", "dokumenty", "", [x for x in radky if x["typ"] in VAZBY],
                  lambda x: x["nazev"] or x["zaznam_id"], lambda x: VAZBY[x["typ"]][2].format(x["zaznam_id"]),
                  lambda x: VAZBY[x["typ"]][0])
    for p, x in zip(sk["polozky"], [x for x in radky if x["typ"] in VAZBY]):
        p["druh"] = druhy.get(x["typ"])
    return sk


def souvislosti(conn, druh, r):
    s = []
    if druh in ("poptavka", "kalkulace"):
        pid = r["id"] if druh == "poptavka" else r["poptavka_id"]
        cislo = r["cislo"]
        s += [_sk_firma(conn, r["zakaznik_id"]), _sk_osoba(conn, r.get("kontakt_id"))]
        if druh == "kalkulace":
            s.append(_sk_poptavky(conn, "id = %s", (pid,), "Poptávka"))
            s.append(_sk_kalkulace(conn, pid, cislo, krome=r["verze"]))
            s.append(_sk_nabidky(conn, "kalkulace_id = %s", (r["id"],)))
            s.append(_sk_zakazky(conn, "z.kalkulace_id = %s", (r["id"],)))
        else:
            s.append(_sk_kalkulace(conn, pid, cislo))
            s.append(_sk_nabidky(conn, "poptavka_id = %s", (pid,)))
            s.append(_sk_zakazky(conn, "z.poptavka_id = %s", (pid,)))
            s.append(_sk_smlouvy(conn, "s.zakazka_id IN (SELECT id FROM zakazka WHERE poptavka_id = %(p)s) OR "
                                       "s.nabidka_id IN (SELECT id FROM nabidka WHERE poptavka_id = %(p)s)", {"p": pid}))
            s.append(_sk_protokoly(conn, "zakazka_id IN (SELECT id FROM zakazka WHERE poptavka_id = %s)", (pid,)))
            s.append(_sk_faktury(conn, "poptavka_id = %(p)s OR zakazka_id IN (SELECT id FROM zakazka WHERE poptavka_id = %(p)s)",
                                 {"p": pid}))
            s.append(_sk_aktivity(conn, "a.poptavka_id = %(p)s OR EXISTS (SELECT 1 FROM aktivita_vazba v WHERE "
                                        "v.aktivita_id = a.id AND v.typ = 'poptavka' AND v.zaznam_id = %(c)s)",
                                  {"p": pid, "c": cislo}))
    elif druh == "zakazka":
        zid = r["id"]
        s += [_sk_firma(conn, r["zakaznik_id"]), _sk_poptavky(conn, "id = %s", (r["poptavka_id"],), "Poptávka")]
        k = conn.execute("SELECT verze, varianta, stav, cena FROM kalkulace WHERE id = %s", (r["kalkulace_id"],)).fetchall()
        from .kalkulace import STAVY as SK
        s.append(_skupina("Kalkulace", "kalkulace", "kalkulace", k,
                          lambda x: f"V{x['verze']}" + (f" – {x['varianta']}" if x["varianta"] else ""),
                          lambda x: f"/poptavky/{r['poptavka_cislo']}/kalkulace/{x['verze']}",
                          lambda x: f"{SK.get(x['stav'], x['stav'])} · {_kc(x['cena'])}"))
        s.append(_sk_nabidky(conn, "kalkulace_id = %s", (r["kalkulace_id"],)))
        s.append(_sk_smlouvy(conn, "s.zakazka_id = %s", (zid,)))
        s.append(_sk_protokoly(conn, "zakazka_id = %s", (zid,)))
        s.append(_sk_faktury(conn, "zakazka_id = %s", (zid,)))
        s.append(_sk_prepravy(conn, "zakazka_id = %s", (zid,)))
        s.append(_sk_montaze(conn, "m.zakazka_id = %s", (zid,)))
        s.append(_sk_servis(conn, "s.zakazka_id = %(z)s", {"z": zid}, "reklamace"))
        s.append(_sk_servis(conn, "s.zakazka_id = %(z)s", {"z": zid}, "servis"))
        s.append(_sk_karty(conn, "k.id IN (SELECT karta_id FROM rezervace WHERE zakazka_id = %s)", (zid,),
                           "Materiál v rezervaci"))
        s.append(_sk_aktivity(conn, "a.zakazka_id = %(z)s OR EXISTS (SELECT 1 FROM aktivita_vazba v WHERE "
                                    "v.aktivita_id = a.id AND v.typ = 'zakazka' AND v.zaznam_id = %(c)s)",
                              {"z": zid, "c": r["cislo"]}))
    elif druh == "firma":
        fid = r["id"]
        s.append(_sk_osoby_firmy(conn, fid))
        s.append(_sk_poptavky(conn, "zakaznik_id = %s AND smazano IS NULL", (fid,)))
        s.append(_sk_zakazky(conn, "p.zakaznik_id = %s", (fid,)))
        s.append(_sk_nabidky(conn, "poptavka_id IN (SELECT id FROM poptavka WHERE zakaznik_id = %s AND smazano IS NULL)",
                             (fid,)))
        s.append(_sk_smlouvy(conn, "s.zakaznik_id = %s", (fid,)))
        s.append(_sk_protokoly(conn, "zakaznik_id = %s", (fid,)))
        s.append(_sk_faktury(conn, "firma_id = %s", (fid,)))
        s.append(_sk_objednavky(conn, "o.dodavatel_id IN (SELECT id FROM dodavatel WHERE firma_id = %s)", (fid,)))
        s.append(_sk_prepravy(conn, "dopravce_id = %s", (fid,)))
        s.append(_sk_montaze(conn, "m.zakazka_id IN (SELECT z.id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                                   "WHERE p.zakaznik_id = %(f)s) OR m.ceta_id IN (SELECT id FROM zdroj WHERE firma_id = %(f)s)",
                             {"f": fid}))
        s.append(_sk_servis(conn, "s.firma_id = %(f)s", {"f": fid}, "reklamace"))
        s.append(_sk_servis(conn, "s.firma_id = %(f)s", {"f": fid}, "servis"))
        s.append(_sk_aktivity(conn, "a.firma_id = %s", (fid,)))
    elif druh == "osoba":
        oid = r["id"]
        firmy = conn.execute("SELECT z.id, z.nazev, k.funkce FROM kontakt k JOIN zakaznik z ON z.id = k.zakaznik_id "
                             "WHERE k.osoba_id = %s AND z.smazano IS NULL ORDER BY z.nazev", (oid,)).fetchall()
        s.append(_skupina("Firmy", "zakaznik", "firma", firmy, lambda x: x["nazev"], lambda x: f"/firmy/{x['id']}",
                          lambda x: x["funkce"] or ""))
        s.append(_sk_poptavky(conn, "kontakt_id IN (SELECT id FROM kontakt WHERE osoba_id = %s) AND smazano IS NULL", (oid,)))
        s.append(_sk_aktivity(conn, "a.osoba_id = %s", (oid,)))
    elif druh == "aktivita":
        s.append(_sk_firma(conn, r["firma_id"]))
        osoba = conn.execute("SELECT id, jmeno FROM osoba WHERE id = %s", (r["osoba_id"],)).fetchall() if r["osoba_id"] else []
        s.append(_skupina("Osoba", "zakaznici", "osoba", osoba, lambda x: x["jmeno"], lambda x: f"/osoby/{x['id']}"))
        if r["poptavka_id"]:
            s.append(_sk_poptavky(conn, "id = %s", (r["poptavka_id"],), "Poptávka"))
        if r["zakazka_id"]:
            s.append(_sk_zakazky(conn, "z.id = %s", (r["zakazka_id"],)))
        s.append(_vazby_aktivity(conn, r["id"]))
    elif druh == "nabidka":
        s.append(_sk_firma(conn, r["zakaznik_id"]))
        s.append(_sk_poptavky(conn, "id = %s", (r["poptavka_id"],), "Poptávka"))
        if r["kalkulace_id"]:
            k = conn.execute("SELECT verze, varianta, stav, cena FROM kalkulace WHERE id = %s", (r["kalkulace_id"],)).fetchall()
            from .kalkulace import STAVY as SK
            s.append(_skupina("Kalkulace", "kalkulace", "kalkulace", k,
                              lambda x: f"V{x['verze']}" + (f" – {x['varianta']}" if x["varianta"] else ""),
                              lambda x: f"/poptavky/{r['poptavka_cislo']}/kalkulace/{x['verze']}",
                              lambda x: f"{SK.get(x['stav'], x['stav'])} · {_kc(x['cena'])}"))
            s.append(_sk_zakazky(conn, "z.kalkulace_id = %s", (r["kalkulace_id"],)))
        s.append(_sk_smlouvy(conn, "s.nabidka_id = %s", (r["id"],)))
    elif druh == "smlouva":
        s.append(_sk_firma(conn, r["zakaznik_id"]))
        if r["zakazka_id"]:
            s.append(_sk_zakazky(conn, "z.id = %s", (r["zakazka_id"],)))
        if r["nabidka_id"]:
            s.append(_sk_nabidky(conn, "id = %s", (r["nabidka_id"],)))
        if r["nadrazena_id"]:
            s.append(dict(_sk_smlouvy(conn, "s.id = %s", (r["nadrazena_id"],)), nazev="Hlavní smlouva"))
        s.append(dict(_sk_smlouvy(conn, "s.nadrazena_id = %s", (r["id"],)), nazev="Dodatky"))
    elif druh == "protokol":
        s.append(_sk_firma(conn, r["zakaznik_id"]))
        s.append(_sk_zakazky(conn, "z.id = %s", (r["zakazka_id"],)))
        s.append(_sk_poptavky(conn, "id = (SELECT poptavka_id FROM zakazka WHERE id = %s)", (r["zakazka_id"],), "Poptávka"))
        s.append(dict(_sk_protokoly(conn, "zakazka_id = %s AND id <> %s", (r["zakazka_id"], r["id"])),
                      nazev="Další protokoly zakázky"))
    elif druh == "objednavka":
        s.append(_sk_firma(conn, r["dodavatel_firma_id"], "Dodavatel"))
        s.append(_sk_karty(conn, "k.id IN (SELECT karta_id FROM objednavka_polozka WHERE objednavka_id = %s)", (r["id"],),
                           "Položky (skladové karty)"))
        s.append(_sk_prepravy(conn, "objednavka_id = %s", (r["id"],)))
    elif druh == "preprava":
        s.append(_sk_firma(conn, r["dopravce_id"], "Dopravce"))
        if r["zakazka_id"]:
            s.append(_sk_zakazky(conn, "z.id = %s", (r["zakazka_id"],)))
            s.append(_sk_poptavky(conn, "id = (SELECT poptavka_id FROM zakazka WHERE id = %s)", (r["zakazka_id"],), "Poptávka"))
        if r["objednavka_id"]:
            s.append(_sk_objednavky(conn, "o.id = %s", (r["objednavka_id"],)))
    elif druh in ("karta", "produkt"):
        kid = r["id"]
        firma = conn.execute("SELECT firma_id FROM dodavatel WHERE id = %s", (r["dodavatel_id"],)).fetchone() \
            if r.get("dodavatel_id") else None
        if firma and firma["firma_id"]:
            s.append(_sk_firma(conn, firma["firma_id"], "Dodavatel"))
        if r.get("material_id"):
            s.append(_skupina("Ceník materiálu", "cenik", "", [r], lambda x: x["material_id"],
                              lambda x: f"/cenik/material/polozka?k={x['material_id']}", lambda x: "kalkulační ceník"))
        s.append(_sk_zakazky(conn, "z.id IN (SELECT zakazka_id FROM rezervace WHERE karta_id = %s)", (kid,)))
        s.append(_sk_objednavky(conn, "o.id IN (SELECT objednavka_id FROM objednavka_polozka WHERE karta_id = %s)", (kid,)))
    elif druh == "montaz":
        s.append(_sk_firma(conn, r["zakaznik_id"], "Zákazník"))
        s.append(_sk_zakazky(conn, "z.id = %s", (r["zakazka_id"],)))
        s.append(_sk_poptavky(conn, "id = %s", (r["poptavka_id"],), "Poptávka"))
        ceta = conn.execute("SELECT id, nazev, firma_id FROM zdroj WHERE id = %s", (r["ceta_id"],)).fetchall() if r["ceta_id"] else []
        s.append(_skupina("Četa", "montaz", "", ceta, lambda x: x["nazev"], lambda x: f"/zdroje/{x['id']}"))
        if ceta and ceta[0]["firma_id"]:
            s.append(_sk_firma(conn, ceta[0]["firma_id"], "Firma čety"))
        s.append(_sk_prepravy(conn, "zakazka_id = %s", (r["zakazka_id"],)))
        s.append(dict(_sk_montaze(conn, "m.zakazka_id = %s AND m.id <> %s", (r["zakazka_id"], r["id"])),
                      nazev="Další montáže zakázky"))
        s.append(_sk_aktivity(conn, "a.id = %(a)s OR (a.zakazka_id = %(z)s AND a.typ_id IN (SELECT id FROM ciselnik_hodnota "
                                    "WHERE ciselnik = 'typ_udalosti' AND kod = 'montaz'))",
                              {"a": r["aktivita_id"] or 0, "z": r["zakazka_id"]}))
    elif druh in ("reklamace", "servis"):
        s.append(_sk_firma(conn, r["firma_id"], "Zákazník"))
        if r["zakazka_id"]:
            s.append(_sk_zakazky(conn, "z.id = %s", (r["zakazka_id"],)))
            s.append(_sk_montaze(conn, "m.zakazka_id = %s", (r["zakazka_id"],)))
            s.append(_sk_protokoly(conn, "zakazka_id = %s", (r["zakazka_id"],)))
            jiny = "servis" if druh == "reklamace" else "reklamace"
            s.append(_sk_servis(conn, "s.zakazka_id = %(z)s", {"z": r["zakazka_id"]}, jiny))
        if r["ceta_id"]:
            ceta = conn.execute("SELECT id, nazev FROM zdroj WHERE id = %s", (r["ceta_id"],)).fetchall()
            s.append(_skupina("Četa", "montaz", "", ceta, lambda x: x["nazev"], lambda x: f"/zdroje/{x['id']}"))
        if r["aktivita_id"]:
            s.append(_sk_aktivity(conn, "a.id = %s", (r["aktivita_id"],)))
    return s


def pro_uzivatele(u, skupiny):
    """Jen skupiny s položkami a moduly, které uživatel smí číst; počet položek."""
    out = []
    for g in skupiny:
        if not g["polozky"]:
            continue
        if g["druh"] and g["druh"] in MODUL and not prava.smi(u, MODUL[g["druh"]], "cteni"):
            continue
        pol = [p for p in g["polozky"] if not p.get("druh") or p["druh"] not in MODUL
               or prava.smi(u, MODUL[p["druh"]], "cteni")]
        if pol:
            out.append(dict(g, polozky=pol))
    return out


def panel(conn, u, cesta):
    """Data pro panel: {'druh', 'historie', 'souvislosti'} nebo None (stránka panel nemá / nesmí)."""
    r = rozpoznej(cesta)
    if not r or not prava.smi(u, MODUL[r[0]], "cteni"):
        return None
    druh, klice = r
    try:
        z = zaznam(conn, u, druh, klice)
    except ValueError:
        return None
    if not z:
        return None
    return {"druh": druh, "historie": historie(conn, druh, z), "souvislosti": pro_uzivatele(u, souvislosti(conn, druh, z))}
