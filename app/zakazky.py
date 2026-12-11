"""Zakázky: vznikají z přijaté verze kalkulace (klient přijal / výhra OP v Raynetu).

Brána zálohy (Luděk 10. 12. 2026): dokud není uhrazená zálohová faktura, zakázku nejde posunout do přípravy,
plánovat ani rezervovat materiál. Výjimku smí udělat jen administrátor, s důvodem. Úhradu zálohy hlásí
iDoklad přes Make (POST /api/zakazky/zaloha), v nouzi ji zapíše administrátor ručně.
"""
import datetime as dt

from fastapi import HTTPException

from . import audit
from . import poptavky as pp
from . import sklad as sk

STAVY = {
    "ceka_zaloha": "Čeká na zálohu",
    "priprava": "Příprava výroby",
    "ve_fronte": "Ve frontě",
    "ve_vyrobe": "Ve výrobě",
    "expedovano": "Expedováno",
    "prevzato": "Převzato klientem",
    "montaz": "Montáž",
    "dokonceno": "Dokončeno",
    "uzavreno": "Uzavřeno",
    "pozastaveno": "Pozastaveno",
    "storno": "Storno",
}
PORADI = list(STAVY)[:9]
BEZ_BRANY = {"ceka_zaloha", "pozastaveno", "storno"}
OTEVRENE = set(STAVY) - {"uzavreno", "storno"}
FRONTA_STAVY = {"ve_fronte", "ve_vyrobe"}            # zakázky v těchto stavech mají místo ve frontě výroby


def dalsi_cislo(conn, rok=None):
    rok = rok or dt.date.today().year
    n = conn.execute("INSERT INTO zakazka_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = zakazka_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"Z-{rok % 100:02d}-{n['posledni']:04d}"


def udalost(conn, zid, kdo, druh, text):
    conn.execute("INSERT INTO zakazka_udalost (zakazka_id, kdo, druh, text) VALUES (%s, %s, %s, %s)",
                 (zid, kdo, druh, text))


def zaloz(conn, kdo, p, k):
    """Zakázka z přijaté kalkulace. Druhé volání pro stejnou poptávku zakázku jen vrátí."""
    z = conn.execute("SELECT * FROM zakazka WHERE poptavka_id = %s", (p["id"],)).fetchone()
    if z:
        if z["kalkulace_id"] != k["id"]:
            conn.execute("UPDATE zakazka SET kalkulace_id = %s, zmeneno = now() WHERE id = %s", (k["id"], z["id"]))
            udalost(conn, z["id"], kdo, "zmena", f"Přijatá verze kalkulace: V{k['verze']}")
        return z
    cislo = dalsi_cislo(conn)
    stredisko = conn.execute("SELECT id FROM stredisko WHERE aktivni ORDER BY poradi, id LIMIT 1").fetchone()
    vyrobni = conn.execute("SELECT id FROM sklad WHERE aktivni AND stredisko_id = %s ORDER BY poradi, id LIMIT 1",
                           (stredisko["id"],)).fetchone()
    z = conn.execute("INSERT INTO zakazka (cislo, poptavka_id, kalkulace_id, sklad_id, stredisko_id, vytvoril) "
                     "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
                     (cislo, p["id"], k["id"], vyrobni["id"] if vyrobni else None, stredisko["id"], kdo)).fetchone()
    udalost(conn, z["id"], kdo, "stav", f"Zakázka založena z přijaté kalkulace V{k['verze']} poptávky {p['cislo']}; "
                                        "čeká na uhrazení zálohy")
    pp.udalost(conn, p["id"], kdo, "zmena", f"Založena zakázka {cislo}")
    audit.zapis(conn, kdo, "zakazka", cislo, "zalozeni", None, {"poptavka": p["cislo"], "verze": k["verze"]})
    return z


def zakazka(conn, cislo, zamknout=False):
    z = conn.execute("SELECT * FROM zakazka WHERE cislo = %s" + (" FOR UPDATE" if zamknout else ""),
                     (cislo,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    return z


def detail(conn, cislo):
    return conn.execute(
        "SELECT z.*, p.cislo AS poptavka_cislo, p.produkt, p.kod_op, p.raynet_op_id, p.misto, p.obchodnik, "
        "p.technik, zk.nazev AS zakaznik, zk.id AS zakaznik_id, k.verze, k.cena, k.naklady, "
        "s.nazev AS sklad_nazev, s.mena AS sklad_mena, st.nazev AS stredisko_nazev FROM zakazka z "
        "JOIN poptavka p ON p.id = z.poptavka_id JOIN stredisko st ON st.id = z.stredisko_id "
        "JOIN zakaznik zk ON zk.id = p.zakaznik_id JOIN kalkulace k ON k.id = z.kalkulace_id "
        "LEFT JOIN sklad s ON s.id = z.sklad_id WHERE z.cislo = %s", (cislo,)).fetchone()


def strediska_zakazky(conn, z):
    """Hlavní středisko zakázky + střediska zdrojů jejích operací."""
    ids = {z["stredisko_id"]}
    ids |= {r["stredisko_id"] for r in conn.execute(
        "SELECT DISTINCT d.stredisko_id FROM zakazka_operace o JOIN zdroj d ON d.id = o.zdroj_id "
        "WHERE o.zakazka_id = %s AND d.stredisko_id IS NOT NULL", (z["id"],)).fetchall()}
    return ids


def seznam(conn, stav="", q="", strediska=None, vlastnik=None):
    """Zakázky; strediska = id středisek v pohledu (hlavní středisko nebo operace na zdrojích střediska),
    vlastnik = e-mail: jen zakázky z poptávek, kde je obchodníkem, technikem nebo je založil."""
    podminky, arg = [], []
    if vlastnik:
        podminky.append("(p.obchodnik = %s OR p.technik = %s OR p.vytvoril = %s)")
        arg += [vlastnik] * 3
    if strediska is not None:
        podminky.append("(z.stredisko_id = ANY(%s) OR EXISTS (SELECT 1 FROM zakazka_operace o JOIN zdroj d "
                        "ON d.id = o.zdroj_id WHERE o.zakazka_id = z.id AND d.stredisko_id = ANY(%s)))")
        arg += [list(strediska), list(strediska)]
    if stav == "otevrene" or not stav:
        podminky.append("z.stav <> ALL(%s)")
        arg.append(["uzavreno", "storno"])
    elif stav != "vse":
        podminky.append("z.stav = %s")
        arg.append(stav)
    if q:
        podminky.append("(z.cislo ILIKE %s OR p.cislo ILIKE %s OR p.kod_op ILIKE %s OR zk.nazev ILIKE %s)")
        arg += [f"%{q}%"] * 4
    return conn.execute(
        "SELECT z.*, p.cislo AS poptavka_cislo, p.produkt, p.kod_op, zk.nazev AS zakaznik, k.verze, k.cena, "
        "(SELECT nazev FROM stredisko WHERE id = z.stredisko_id) AS stredisko_nazev, "
        "(SELECT count(*) FROM rezervace r WHERE r.zakazka_id = z.id AND r.stav = 'aktivni') AS rezervaci "
        "FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik zk ON zk.id = p.zakaznik_id "
        "JOIN kalkulace k ON k.id = z.kalkulace_id" + (" WHERE " + " AND ".join(podminky) if podminky else "") +
        " ORDER BY z.id DESC", arg).fetchall()


def brana_otevrena(z):
    from . import pravidla
    if not pravidla.plati("brana_zalohy"):
        return True
    return bool(z["zaloha_uhrazena"] or z["vyjimka"])


def _over_branu(z):
    if not brana_otevrena(z):
        raise HTTPException(status_code=409, detail=f"Zakázka {z['cislo']} čeká na uhrazení zálohové faktury: "
                                                    "plánovat a rezervovat zdroje zatím nejde (výjimku může "
                                                    "udělat jen administrátor).")


def zmen_stav(conn, kdo, cislo, novy, poznamka=""):
    if novy not in STAVY:
        raise HTTPException(status_code=400, detail="Neplatný stav zakázky.")
    z = zakazka(conn, cislo, zamknout=True)
    if z["stav"] == novy:
        return z
    if z["stav"] in ("uzavreno", "storno"):
        raise HTTPException(status_code=409, detail="Uzavřenou nebo stornovanou zakázku už nejde měnit.")
    if novy not in BEZ_BRANY:
        _over_branu(z)
    conn.execute("UPDATE zakazka SET stav = %s, zmeneno = now() WHERE id = %s", (novy, z["id"]))
    if novy in FRONTA_STAVY and z["fronta_poradi"] is None:
        conn.execute("UPDATE zakazka SET fronta_poradi = (SELECT coalesce(max(fronta_poradi), 0) + 1 FROM zakazka) "
                     "WHERE id = %s", (z["id"],))
        poznamka = (poznamka + "; " if poznamka else "") + "zařazena na konec fronty výroby"
    elif novy not in FRONTA_STAVY and z["fronta_poradi"] is not None:
        conn.execute("UPDATE zakazka SET fronta_poradi = NULL WHERE id = %s", (z["id"],))
        prerovnej_frontu(conn)
        poznamka = (poznamka + "; " if poznamka else "") + "vyřazena z fronty výroby"
    if novy == "storno":
        n = conn.execute("UPDATE rezervace SET stav = 'zruseno' WHERE zakazka_id = %s AND stav = 'aktivni'",
                         (z["id"],)).rowcount
        if n:
            poznamka = (poznamka + "; " if poznamka else "") + f"uvolněno {n} rezervací"
    udalost(conn, z["id"], kdo, "stav", f"Stav: {STAVY[z['stav']]} → {STAVY[novy]}" +
            (f" – {poznamka}" if poznamka else ""))
    audit.zapis(conn, kdo, "zakazka", cislo, "zmena", {"stav": z["stav"]}, {"stav": novy})
    return z


def prerovnej_frontu(conn):
    """Očísluje frontu znovu 1, 2, 3 … bez mezer (po vyřazení nebo posunu)."""
    conn.execute("UPDATE zakazka z SET fronta_poradi = r.n FROM (SELECT id, row_number() OVER "
                 "(ORDER BY fronta_poradi, id) AS n FROM zakazka WHERE fronta_poradi IS NOT NULL) r "
                 "WHERE z.id = r.id AND z.fronta_poradi IS DISTINCT FROM r.n")


def posun_ve_fronte(conn, kdo, cislo, kam, vedle=None):
    """Posun zakázky ve frontě: nahoru / dolu / zacatek / konec nebo číslo pozice (1 = první).

    Fronta je jedna společná priorita všech středisek; v pohledu střediska se posouvá vůči sousední zobrazené
    zakázce (vedle = její číslo): nahoru = těsně před ni, dolu = těsně za ni."""
    conn.execute("LOCK TABLE zakazka IN SHARE ROW EXCLUSIVE MODE")
    z = zakazka(conn, cislo, zamknout=True)
    _over_branu(z)
    if z["fronta_poradi"] is None:
        raise HTTPException(status_code=409, detail=f"Zakázka {cislo} není ve frontě výroby.")
    prerovnej_frontu(conn)
    z = zakazka(conn, cislo)
    poradi = [r["id"] for r in conn.execute("SELECT id FROM zakazka WHERE fronta_poradi IS NOT NULL "
                                             "ORDER BY fronta_poradi").fetchall()]
    i = poradi.index(z["id"])
    cil = {"nahoru": i - 1, "dolu": i + 1, "zacatek": 0, "konec": len(poradi) - 1}.get(kam)
    if vedle and kam in ("nahoru", "dolu"):
        sousedni = conn.execute("SELECT id FROM zakazka WHERE cislo = %s AND fronta_poradi IS NOT NULL",
                                (vedle,)).fetchone()
        if sousedni and sousedni["id"] in poradi and sousedni["id"] != z["id"]:
            j = poradi.index(sousedni["id"])
            cil = j if kam == "nahoru" else j
            if kam == "nahoru" and j > i:
                cil = j - 1
            if kam == "dolu" and j < i:
                cil = j + 1
    if cil is None:
        try:
            cil = int(kam) - 1
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Neplatný posun ve frontě.")
    cil = max(0, min(len(poradi) - 1, cil))
    if cil == i:
        return z["fronta_poradi"], cil + 1
    poradi.insert(cil, poradi.pop(i))
    conn.execute("UPDATE zakazka z SET fronta_poradi = v.n FROM unnest(%s::int[]) WITH ORDINALITY AS v(id, n) "
                 "WHERE z.id = v.id", (poradi,))
    udalost(conn, z["id"], kdo, "fronta", f"Fronta výroby: pozice {i + 1} → {cil + 1}")
    audit.zapis(conn, kdo, "zakazka", cislo, "zmena", {"fronta": i + 1}, {"fronta": cil + 1})
    return i + 1, cil + 1


def zapis_zalohu(conn, kdo, cislo, den, doklad="", castka=None, zdroj="ručně"):
    """Uhrazená zálohová faktura: otevře bránu a zakázku čekající na zálohu posune do přípravy výroby."""
    z = zakazka(conn, cislo, zamknout=True)
    if z["zaloha_uhrazena"]:
        return z, False
    conn.execute("UPDATE zakazka SET zaloha_uhrazena = %s, zaloha_doklad = %s, zaloha_castka = %s, zaloha_zdroj = %s, "
                 "zmeneno = now() WHERE id = %s", (den, doklad or None, castka, zdroj, z["id"]))
    text = f"Záloha uhrazena {den:%d. %m. %Y}" + (f", doklad {doklad}" if doklad else "") + \
           (f", {castka:,.2f} Kč".replace(",", " ").replace(".", ",") if castka else "") + f" ({zdroj})"
    udalost(conn, z["id"], kdo, "zaloha", text)
    audit.zapis(conn, kdo, "zakazka", cislo, "zmena", {"zaloha_uhrazena": None},
                {"zaloha_uhrazena": den.isoformat(), "doklad": doklad, "zdroj": zdroj})
    if z["stav"] == "ceka_zaloha":
        conn.execute("UPDATE zakazka SET stav = 'priprava' WHERE id = %s", (z["id"],))
        udalost(conn, z["id"], kdo, "stav", "Stav: Čeká na zálohu → Příprava výroby")
    return zakazka(conn, cislo), True


def najdi_pro_zalohu(conn, d):
    """Zakázka podle čísla zakázky, kódu OP v Raynetu nebo čísla poptávky (co pošle iDoklad / Make)."""
    for klic, sql in (("zakazka", "z.cislo = %s"), ("kod_op", "p.kod_op = %s"), ("poptavka", "p.cislo = %s"),
                      ("raynet_op_id", "p.raynet_op_id::text = %s")):
        v = str(d.get(klic) or "").strip()
        if v:
            r = conn.execute("SELECT z.cislo FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE " + sql,
                             (v,)).fetchone()
            if r:
                return r["cislo"]
    return None


def vyjimka(conn, kdo, cislo, duvod):
    duvod = (duvod or "").strip()
    if len(duvod) < 5:
        raise HTTPException(status_code=400, detail="Napište důvod výjimky.")
    z = zakazka(conn, cislo, zamknout=True)
    conn.execute("UPDATE zakazka SET vyjimka = %s, vyjimka_kdo = %s, vyjimka_kdy = now(), zmeneno = now() "
                 "WHERE id = %s", (duvod[:500], kdo, z["id"]))
    udalost(conn, z["id"], kdo, "zaloha", f"Výjimka z brány zálohy: {duvod}")
    audit.zapis(conn, kdo, "zakazka", cislo, "zmena", {"vyjimka": z["vyjimka"]}, {"vyjimka": duvod})


def nastav(conn, kdo, cislo, d):
    """Výrobní sklad, termíny a poznámka zakázky."""
    z = zakazka(conn, cislo, zamknout=True)
    nove = {"sklad_id": d.get("sklad_id") or z["sklad_id"], "termin_vyroby": d.get("termin_vyroby"),
            "termin_expedice": d.get("termin_expedice"), "poznamka": (d.get("poznamka") or "")[:2000]}
    if "material_od" in d:
        nove["material_od"] = d.get("material_od")
    if d.get("stredisko_id"):
        nove["stredisko_id"] = d["stredisko_id"]
    if nove["sklad_id"] and nove.get("stredisko_id", z["stredisko_id"]):
        sklad_st = conn.execute("SELECT stredisko_id FROM sklad WHERE id = %s", (nove["sklad_id"],)).fetchone()
        if sklad_st and sklad_st["stredisko_id"] != nove.get("stredisko_id", z["stredisko_id"]):
            # výrobní sklad musí patřit hlavnímu středisku – vezme se první sklad střediska
            nahrada = conn.execute("SELECT id FROM sklad WHERE stredisko_id = %s AND aktivni ORDER BY poradi, id LIMIT 1",
                                   (nove.get("stredisko_id", z["stredisko_id"]),)).fetchone()
            nove["sklad_id"] = nahrada["id"] if nahrada else None
    if (nove["termin_vyroby"] or nove["termin_expedice"]) and (
            nove["termin_vyroby"] != z["termin_vyroby"] or nove["termin_expedice"] != z["termin_expedice"]):
        _over_branu(z)
    zmeny = {k: v for k, v in nove.items() if z[k] != v}
    if not zmeny:
        return
    conn.execute(f"UPDATE zakazka SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                 list(zmeny.values()) + [z["id"]])
    audit.zapis(conn, kdo, "zakazka", cislo, "zmena", {k: str(z[k]) for k in zmeny}, {k: str(v) for k, v in zmeny.items()})


# --- rezervace materiálu

def rezervuj(conn, kdo, cislo, kid, sid, kusy, potreba_do=None):
    z = zakazka(conn, cislo, zamknout=True)
    _over_branu(z)
    if z["stav"] not in OTEVRENE or z["stav"] == "pozastaveno":
        raise HTTPException(status_code=409, detail="Do této zakázky už nejde rezervovat.")
    k = sk.karta(conn, kid)
    if not k["skladova"]:
        raise HTTPException(status_code=409, detail="Neskladovou položku (službu) nejde rezervovat.")
    s = sk.sklad(conn, sid)
    if kusy is None or kusy <= 0:
        raise HTTPException(status_code=400, detail="Zadejte rezervované kusy.")
    r = conn.execute("INSERT INTO rezervace (zakazka_id, karta_id, sklad_id, kusy, potreba_do, kdo) "
                     "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *", (z["id"], kid, sid, kusy, potreba_do, kdo)).fetchone()
    st = sk.stav(conn, kid, sid)
    chybi = -st["volne"] if st["volne"] < 0 else 0
    udalost(conn, z["id"], kdo, "material", f"Rezervace {sk._fmt(kusy)} ks {k['kod']} ({s['nazev']})" +
            (f" – chybí {sk._fmt(chybi)} ks, nutno objednat" if chybi else ""))
    audit.zapis(conn, kdo, "rezervace", r["id"], "zalozeni", None,
                {"zakazka": cislo, "karta": k["kod"], "sklad": s["kod"], "kusy": float(kusy)})
    return r, chybi


def zrus_rezervaci(conn, kdo, cislo, rid):
    z = zakazka(conn, cislo)
    r = conn.execute("SELECT r.*, k.kod FROM rezervace r JOIN skladova_karta k ON k.id = r.karta_id "
                     "WHERE r.id = %s AND r.zakazka_id = %s FOR UPDATE", (rid, z["id"])).fetchone()
    if r is None or r["stav"] != "aktivni":
        raise HTTPException(status_code=404, detail="Aktivní rezervace nenalezena.")
    conn.execute("UPDATE rezervace SET stav = 'zruseno' WHERE id = %s", (rid,))
    udalost(conn, z["id"], kdo, "material", f"Zrušena rezervace {r['kod']} ({sk._fmt(r['kusy'] - r['vydano'])} ks)")
    audit.zapis(conn, kdo, "rezervace", rid, "zmena", {"stav": "aktivni"}, {"stav": "zruseno"})


def rezervace(conn, zid):
    return conn.execute(
        "SELECT r.*, k.kod, k.nazev, s.nazev AS sklad_nazev, s.kod AS sklad_kod, "
        "coalesce(nullif(u.jmeno, ''), r.kdo) AS kdo_jmeno FROM rezervace r "
        "JOIN skladova_karta k ON k.id = r.karta_id JOIN sklad s ON s.id = r.sklad_id "
        "LEFT JOIN uzivatel u ON u.email = r.kdo WHERE r.zakazka_id = %s "
        "ORDER BY (r.stav = 'aktivni') DESC, r.id", (zid,)).fetchall()


def vydany_material(conn, zid):
    """Vydaný materiál zakázky v nákupních cenách (Kč) – podklad pro vyhodnocení."""
    return conn.execute(
        "SELECT k.kod, k.nazev, s.nazev AS sklad_nazev, -sum(p.kusy) AS kusy, -sum(p.kusy * p.cena_ks_czk) AS hodnota_czk "
        "FROM pohyb p JOIN skladova_karta k ON k.id = p.karta_id JOIN sklad s ON s.id = p.sklad_id "
        "WHERE p.zakazka_id = %s AND p.druh IN ('vydej', 'vraceni') GROUP BY k.kod, k.nazev, s.nazev "
        "HAVING sum(p.kusy) <> 0 ORDER BY k.kod", (zid,)).fetchall()


def udalosti(conn, zid):
    return conn.execute("SELECT e.*, coalesce(nullif(u.jmeno, ''), e.kdo) AS kdo_jmeno FROM zakazka_udalost e "
                        "LEFT JOIN uzivatel u ON u.email = e.kdo WHERE e.zakazka_id = %s ORDER BY e.id DESC",
                        (zid,)).fetchall()
