"""Nákup (etapa 3d): dodavatelé, potřeba materiálu v čase, hromadné objednávky a příjem proti objednávce.

Potřeba (po kartě a skladu) = rezervace zakázek + minimální zásoba − stav skladu − objednáno, rozložená v čase:
- rezervace se čerpá k datu „potřeba do“, jinak k plánovanému začátku výroby zakázky (fronta), jinak k termínu
  výroby, jinak hned,
- otevřená objednávka přijde k potvrzenému termínu, jinak k požadovanému, jinak za dodací lhůtu od dneška,
- první den, kdy by stav klesl pod nulu, je „potřeba od“; „objednat nejpozději do“ = potřeba od − dodací lhůta
  (karta, jinak dodavatel). Chybí-li jen minimální zásoba, potřeba je hned.
Návrh se zaokrouhlí nahoru na celé nákupní jednotky (palety, balíky).
"""
import datetime as dt
import math
from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException

from . import audit
from . import sklad as sk

STAVY = {"navrh": "Návrh", "odeslana": "Odeslaná", "potvrzena": "Potvrzená", "castecne": "Částečně přijatá",
         "prijata": "Přijatá", "zrusena": "Zrušená"}
OTEVRENE = sk.OTEVRENE_OBJEDNAVKY
NULA = Decimal(0)


# --- dodavatelé

DODAVATEL_POLE = ("nazev", "ico", "email", "telefon", "kontakt", "dodaci_lhuta_tydny", "poznamka", "aktivni", "web",
                  "zastupce", "zastupce_telefon", "zastupce_email")


def dodavatele(conn, jen_aktivni=True):
    return conn.execute(
        "SELECT d.*, (SELECT count(*) FROM skladova_karta k WHERE k.dodavatel_id = d.id AND k.aktivni) AS karet, "
        "(SELECT count(*) FROM objednavka o WHERE o.dodavatel_id = d.id AND o.stav = ANY(%s)) AS otevrenych "
        "FROM dodavatel d" + (" WHERE d.aktivni" if jen_aktivni else "") + " ORDER BY d.aktivni DESC, d.nazev",
        (list(OTEVRENE),)).fetchall()


def dodavatel(conn, did):
    d = conn.execute("SELECT * FROM dodavatel WHERE id = %s", (did,)).fetchone()
    if d is None:
        raise HTTPException(status_code=404, detail="Dodavatel nenalezen.")
    return d


def dodavatel_data(f):
    nazev = (f.get("nazev") or "").strip()
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název dodavatele.")
    return {"nazev": nazev[:200], "ico": (f.get("ico") or "").strip()[:20], "email": (f.get("email") or "").strip()[:200],
            "telefon": (f.get("telefon") or "").strip()[:50], "kontakt": (f.get("kontakt") or "").strip()[:200],
            "dodaci_lhuta_tydny": sk.cislo(f.get("dodaci_lhuta_tydny"), "Dodací lhůta"),
            "poznamka": (f.get("poznamka") or "").strip()[:2000],
            "aktivni": bool(f.get("aktivni")) if f.get("aktivni_pole") else True,
            "web": _url(f.get("web")), "zastupce": (f.get("zastupce") or "").strip()[:200],
            "zastupce_telefon": (f.get("zastupce_telefon") or "").strip()[:50],
            "zastupce_email": (f.get("zastupce_email") or "").strip()[:200]}


def _url(v):
    v = (v or "").strip()[:300]
    return v if not v or v.lower().startswith(("http://", "https://")) else "https://" + v


def _dodavatel_duplicita(conn, nazev, krome=0):
    if conn.execute("SELECT 1 FROM dodavatel WHERE lower(nazev) = lower(%s) AND id <> %s", (nazev, krome)).fetchone():
        raise HTTPException(status_code=409, detail=f"Dodavatel {nazev} už existuje.")


def dodavatel_zaloz(conn, kdo, d):
    _dodavatel_duplicita(conn, d["nazev"])
    r = conn.execute(f"INSERT INTO dodavatel ({', '.join(d)}) VALUES ({', '.join(['%s'] * len(d))}) RETURNING *",
                     list(d.values())).fetchone()
    audit.zapis(conn, kdo, "dodavatel", r["nazev"], "zalozeni", None, sk._json(d))
    from . import firmy
    firmy.firma_pro_dodavatele(conn, kdo, r["id"])
    return dodavatel(conn, r["id"])


def dodavatel_uprav(conn, kdo, did, d):
    stary = dodavatel(conn, did)
    _dodavatel_duplicita(conn, d["nazev"], did)
    zmeny = {k: v for k, v in d.items() if stary[k] != v}
    if zmeny:
        conn.execute(f"UPDATE dodavatel SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                     list(zmeny.values()) + [did])
        if "nazev" in zmeny:                     # karty nesou název i jako text (pro hledání a starší pohyby)
            conn.execute("UPDATE skladova_karta SET dodavatel = %s WHERE dodavatel_id = %s", (d["nazev"], did))
        audit.zapis(conn, kdo, "dodavatel", d["nazev"], "zmena", sk._json({k: stary[k] for k in zmeny}),
                    sk._json(zmeny))
        if "nazev" in zmeny or "ico" in zmeny:
            from . import firmy
            firmy.dodavatel_do_firmy(conn, did, d["nazev"], d["ico"])


# --- potřeba materiálu

def _lhuta_dni(karta, dod):
    t = karta["dodaci_lhuta_tydny"]
    if t is None and dod:
        t = dod["dodaci_lhuta_tydny"]
    return int(math.ceil(float(t or 0) * 7))


def _datumy_zakazek(conn, dnes):
    """Kdy zakázka potřebuje materiál: plánovaný začátek výroby (fronta), jinak termín výroby."""
    from . import vyroba
    plan = vyroba.planuj(conn, dnes)
    vysledek = {x["z"]["id"]: x["zacatek"] for x in plan["zakazky"] if x["zacatek"]}
    for z in conn.execute("SELECT id, termin_vyroby FROM zakazka WHERE termin_vyroby IS NOT NULL").fetchall():
        vysledek.setdefault(z["id"], z["termin_vyroby"])
    return vysledek


def potreba(conn, dnes=None, sklad_id=None, dodavatel_id=None, sklad_ids=None):
    """Potřeba materiálu po kartě a skladu, jen řádky, kde něco chybí. Seřazeno podle „objednat do“."""
    dnes = dnes or dt.date.today()
    karty = {k["id"]: k for k in conn.execute("SELECT * FROM skladova_karta WHERE aktivni AND skladova").fetchall()}
    if not karty:
        return []
    dods = {d["id"]: d for d in conn.execute("SELECT * FROM dodavatel").fetchall()}
    sklady = {s["id"]: s for s in sk.sklady(conn)}
    datumy = _datumy_zakazek(conn, dnes)
    stavy = {(r["karta_id"], r["sklad_id"]): r for r in conn.execute(_STAV, (list(karty),)).fetchall()}
    udalosti = defaultdict(list)                  # (karta, sklad) → [(den, poradi, kusy, popis)]
    for r in conn.execute(
            "SELECT r.*, z.cislo FROM rezervace r JOIN zakazka z ON z.id = r.zakazka_id "
            "WHERE r.stav = 'aktivni' AND r.kusy > r.vydano").fetchall():
        den = r["potreba_do"] or datumy.get(r["zakazka_id"]) or dnes
        udalosti[(r["karta_id"], r["sklad_id"])].append((max(den, dnes), 1, -(r["kusy"] - r["vydano"]), r["cislo"]))
    for p in conn.execute(
            "SELECT op.*, o.sklad_id, o.cislo, o.potvrzeny_termin, o.pozadovany_termin, o.stav FROM objednavka_polozka op "
            "JOIN objednavka o ON o.id = op.objednavka_id WHERE o.stav = ANY(%s) AND op.kusy > op.prijato_kusy",
            (list(OTEVRENE),)).fetchall():
        k = karty.get(p["karta_id"])
        if k is None:
            continue
        den = p["potvrzeny_termin"] or p["pozadovany_termin"] or \
            dnes + dt.timedelta(days=_lhuta_dni(k, dods.get(k["dodavatel_id"])))
        udalosti[(p["karta_id"], p["sklad_id"])].append((max(den, dnes), 0, p["kusy"] - p["prijato_kusy"], p["cislo"]))
    klice = set(udalosti) | {k for k, s in stavy.items() if s["min_zasoba"]}
    radky = []
    for kid, sid in klice:
        if kid not in karty or sid not in sklady or (sklad_id and sid != sklad_id):
            continue
        if sklad_ids is not None and sid not in sklad_ids:
            continue
        k = karty[kid]
        if dodavatel_id and k["dodavatel_id"] != dodavatel_id:
            continue
        st = stavy.get((kid, sid)) or {"fyzicky": NULA, "min_zasoba": NULA}
        zustatek = Decimal(st["fyzicky"])
        nejnizsi, potreba_od, zakazky = zustatek, None, []
        rezervovano = objednano = NULA
        for den, _, kusy, popis in sorted(udalosti[(kid, sid)]):
            zustatek += kusy
            if kusy < 0:
                rezervovano -= kusy
                if zustatek < 0 and popis not in zakazky:
                    zakazky.append(popis)
            else:
                objednano += kusy
            if zustatek < 0 and potreba_od is None:
                potreba_od = den
            nejnizsi = min(nejnizsi, zustatek)
        minimum = Decimal(st["min_zasoba"] or 0)
        chybi = max(-nejnizsi if nejnizsi < 0 else NULA, minimum - zustatek, NULA)
        if chybi <= 0:
            continue
        if potreba_od is None:
            potreba_od = dnes                      # chybí jen do minimální zásoby
        dod = dods.get(k["dodavatel_id"])
        lhuta = _lhuta_dni(k, dod)
        objednat_do = potreba_od - dt.timedelta(days=lhuta)
        mj = math.ceil(chybi / Decimal(k["ks_na_mj"]))
        radky.append({"karta": k, "sklad": sklady[sid], "dodavatel": dod, "fyzicky": st["fyzicky"],
                      "rezervovano": rezervovano, "objednano": objednano, "min_zasoba": minimum, "chybi": chybi,
                      "potreba_od": potreba_od, "lhuta_dni": lhuta, "objednat_do": objednat_do,
                      "pozde": objednat_do < dnes, "navrh_mj": mj, "navrh_kusy": mj * Decimal(k["ks_na_mj"]),
                      "zakazky": zakazky, "jen_minimum": nejnizsi >= 0})
    radky.sort(key=lambda r: (r["objednat_do"], r["dodavatel"]["nazev"] if r["dodavatel"] else "~", r["karta"]["kod"]))
    return radky


_STAV = ("SELECT k.id AS karta_id, s.id AS sklad_id, coalesce(p.kusy, 0) AS fyzicky, coalesce(ks.min_zasoba, 0) "
         "AS min_zasoba FROM skladova_karta k CROSS JOIN sklad s LEFT JOIN karta_sklad ks ON ks.karta_id = k.id "
         "AND ks.sklad_id = s.id LEFT JOIN (SELECT karta_id, sklad_id, sum(kusy) AS kusy FROM pohyb "
         "GROUP BY karta_id, sklad_id) p ON p.karta_id = k.id AND p.sklad_id = s.id WHERE s.aktivni AND k.id = ANY(%s)")


# --- objednávky

def _cislo(conn):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO objednavka_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = objednavka_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"OBJ-{rok % 100:02d}-{n['posledni']:04d}"


def udalost(conn, oid, kdo, text):
    conn.execute("INSERT INTO objednavka_udalost (objednavka_id, kdo, text) VALUES (%s, %s, %s)", (oid, kdo, text))


def objednavka(conn, cislo, zamknout=False):
    o = conn.execute("SELECT o.*, d.nazev AS dodavatel_nazev, d.email AS dodavatel_email, d.ico AS dodavatel_ico, "
                     "d.telefon AS dodavatel_telefon, d.kontakt AS dodavatel_kontakt, s.nazev AS sklad_nazev, "
                     "s.mena, s.stredisko_id, (SELECT nazev FROM stredisko WHERE id = s.stredisko_id) AS stredisko_nazev "
                     "FROM objednavka o JOIN dodavatel d ON d.id = o.dodavatel_id JOIN sklad s ON s.id = o.sklad_id "
                     "WHERE o.cislo = %s" + (" FOR UPDATE OF o" if zamknout else ""), (cislo,)).fetchone()
    if o is None:
        raise HTTPException(status_code=404, detail="Objednávka nenalezena.")
    return o


def polozky(conn, oid):
    return conn.execute("SELECT op.*, k.kod, k.nazev, k.nakupni_mj FROM objednavka_polozka op "
                        "JOIN skladova_karta k ON k.id = op.karta_id WHERE op.objednavka_id = %s ORDER BY k.kod",
                        (oid,)).fetchall()


def seznam(conn, stav="otevrene", dodavatel_id=None, sklad_ids=None):
    podminky, arg = [], []
    if sklad_ids is not None:
        podminky.append("o.sklad_id = ANY(%s)")
        arg.append(list(sklad_ids))
    if stav == "otevrene":
        podminky.append("o.stav = ANY(%s)")
        arg.append(list(OTEVRENE))
    elif stav in STAVY:
        podminky.append("o.stav = %s")
        arg.append(stav)
    if dodavatel_id:
        podminky.append("o.dodavatel_id = %s")
        arg.append(dodavatel_id)
    return conn.execute(
        "SELECT o.*, d.nazev AS dodavatel_nazev, s.nazev AS sklad_nazev, s.mena, "
        "(SELECT nazev FROM stredisko WHERE id = s.stredisko_id) AS stredisko_nazev, "
        "(SELECT count(*) FROM objednavka_polozka op WHERE op.objednavka_id = o.id) AS polozek, "
        "(SELECT sum(op.mnozstvi_mj * op.cena_mj) FROM objednavka_polozka op WHERE op.objednavka_id = o.id) AS hodnota "
        "FROM objednavka o JOIN dodavatel d ON d.id = o.dodavatel_id JOIN sklad s ON s.id = o.sklad_id" +
        (" WHERE " + " AND ".join(podminky) if podminky else "") + " ORDER BY o.id DESC", arg).fetchall()


def zaloz(conn, kdo, dodavatel_id, sklad_id, radky=(), pozadovany_termin=None, poznamka=""):
    """Nová objednávka (návrh). radky = [(karta_id, mnozstvi_mj)]."""
    dodavatel(conn, dodavatel_id)
    sk.sklad(conn, sklad_id)
    cislo = _cislo(conn)
    o = conn.execute("INSERT INTO objednavka (cislo, dodavatel_id, sklad_id, pozadovany_termin, poznamka, vytvoril) "
                     "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
                     (cislo, dodavatel_id, sklad_id, pozadovany_termin, (poznamka or "")[:2000], kdo)).fetchone()
    for kid, mj in radky:
        _pridej(conn, o, kid, mj)
    udalost(conn, o["id"], kdo, "Objednávka založena (návrh)" + (f", {len(radky)} " + ("položka" if len(radky) == 1 else "položky" if len(radky) < 5 else "položek") if radky else ""))
    audit.zapis(conn, kdo, "objednavka", cislo, "zalozeni", None,
                {"dodavatel_id": dodavatel_id, "sklad_id": sklad_id, "polozek": len(radky)})
    return o


def z_navrhu(conn, kdo, vybrane, dnes=None):
    """Hromadné objednávky z potřeby: vybrane = {(karta_id, sklad_id): mnozstvi_mj}. Jedna objednávka na
    dodavatele a cílový sklad; požadovaný termín = nejbližší „potřeba od“ jejích položek."""
    radky = {(r["karta"]["id"], r["sklad"]["id"]): r for r in potreba(conn, dnes)}
    skupiny = defaultdict(list)
    for (kid, sid), mj in vybrane.items():
        k = sk.karta(conn, kid)
        if not k["dodavatel_id"]:
            raise HTTPException(status_code=400, detail=f"Karta {k['kod']} nemá dodavatele – doplňte ho na kartě.")
        if mj is None or mj <= 0:
            continue
        skupiny[(k["dodavatel_id"], sid)].append((kid, mj, radky.get((kid, sid))))
    vysledek = []
    for (did, sid), polozky_ in sorted(skupiny.items()):
        terminy = [r["potreba_od"] for _, _, r in polozky_ if r]
        vysledek.append(zaloz(conn, kdo, did, sid, [(kid, mj) for kid, mj, _ in polozky_],
                              pozadovany_termin=min(terminy) if terminy else None))
    return vysledek


def _pridej(conn, o, kid, mj, cena_mj=None):
    k = sk.karta(conn, kid)
    if mj is None or mj <= 0:
        raise HTTPException(status_code=400, detail="Zadejte objednané množství.")
    if conn.execute("SELECT 1 FROM objednavka_polozka WHERE objednavka_id = %s AND karta_id = %s",
                    (o["id"], kid)).fetchone():
        raise HTTPException(status_code=409, detail=f"Karta {k['kod']} už v objednávce je – upravte množství.")
    conn.execute("INSERT INTO objednavka_polozka (objednavka_id, karta_id, mnozstvi_mj, ks_na_mj, kusy, cena_mj) "
                 "VALUES (%s, %s, %s, %s, %s, %s)", (o["id"], kid, mj, k["ks_na_mj"], mj * k["ks_na_mj"], cena_mj))


def _jen_navrh(o):
    if o["stav"] != "navrh":
        raise HTTPException(status_code=409, detail="Položky jde měnit jen u objednávky v návrhu.")


def pridej_polozku(conn, kdo, cislo, kid, mj, cena_mj=None):
    o = objednavka(conn, cislo, zamknout=True)
    _jen_navrh(o)
    _pridej(conn, o, kid, mj, cena_mj)
    udalost(conn, o["id"], kdo, f"Přidána položka {sk.karta(conn, kid)['kod']}: {sk._fmt(mj)} MJ")


def uprav_polozky(conn, kdo, cislo, zmeny):
    """zmeny = {polozka_id: (mnozstvi_mj | None = smazat, cena_mj)}."""
    o = objednavka(conn, cislo, zamknout=True)
    _jen_navrh(o)
    for pid, (mj, cena) in zmeny.items():
        p = conn.execute("SELECT * FROM objednavka_polozka WHERE id = %s AND objednavka_id = %s", (pid, o["id"])).fetchone()
        if p is None:
            continue
        if not mj:
            conn.execute("DELETE FROM objednavka_polozka WHERE id = %s", (pid,))
        elif mj != p["mnozstvi_mj"] or cena != p["cena_mj"]:
            conn.execute("UPDATE objednavka_polozka SET mnozstvi_mj = %s, kusy = %s, cena_mj = %s WHERE id = %s",
                         (mj, mj * p["ks_na_mj"], cena, pid))
    udalost(conn, o["id"], kdo, "Položky upraveny")


def nastav(conn, kdo, cislo, pozadovany_termin=None, potvrzeny_termin=None, poznamka=None):
    o = objednavka(conn, cislo, zamknout=True)
    if o["stav"] in ("prijata", "zrusena"):
        raise HTTPException(status_code=409, detail="Uzavřenou objednávku už nejde měnit.")
    zmeny = {}
    if pozadovany_termin != o["pozadovany_termin"]:
        zmeny["pozadovany_termin"] = pozadovany_termin
    if potvrzeny_termin != o["potvrzeny_termin"]:
        zmeny["potvrzeny_termin"] = potvrzeny_termin
    if poznamka is not None and poznamka != o["poznamka"]:
        zmeny["poznamka"] = poznamka[:2000]
    if not zmeny:
        return
    if zmeny.get("potvrzeny_termin") and o["stav"] == "odeslana":
        zmeny["stav"] = "potvrzena"
    conn.execute(f"UPDATE objednavka SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                 list(zmeny.values()) + [o["id"]])
    text = []
    if "pozadovany_termin" in zmeny:
        text.append(f"požadovaný termín {_d(pozadovany_termin)}")
    if "potvrzeny_termin" in zmeny:
        text.append(f"potvrzený termín {_d(potvrzeny_termin)}")
    if "poznamka" in zmeny:
        text.append("poznámka")
    udalost(conn, o["id"], kdo, "Změna: " + ", ".join(text))
    audit.zapis(conn, kdo, "objednavka", cislo, "zmena", None, {k: str(v) for k, v in zmeny.items()})


def _d(d):
    return f"{d.day}. {d.month}. {d.year}" if d else "—"


def zmen_stav(conn, kdo, cislo, akce):
    """odeslat (návrh → odeslaná), zrusit (otevřená bez příjmu → zrušená), uzavrit (částečně → přijatá)."""
    o = objednavka(conn, cislo, zamknout=True)
    if akce == "odeslat":
        if o["stav"] != "navrh":
            raise HTTPException(status_code=409, detail="Odeslat jde jen návrh objednávky.")
        if not polozky(conn, o["id"]):
            raise HTTPException(status_code=400, detail="Objednávka nemá žádné položky.")
        conn.execute("UPDATE objednavka SET stav = 'odeslana', odeslano = current_date, zmeneno = now() WHERE id = %s",
                     (o["id"],))
        udalost(conn, o["id"], kdo, "Objednávka odeslána dodavateli")
    elif akce == "zrusit":
        if o["stav"] not in OTEVRENE:
            raise HTTPException(status_code=409, detail="Tuto objednávku už nejde zrušit.")
        if any(p["prijato_kusy"] > 0 for p in polozky(conn, o["id"])):
            raise HTTPException(status_code=409, detail="Část objednávky je přijatá – použijte „Uzavřít zbytek“.")
        conn.execute("UPDATE objednavka SET stav = 'zrusena', zmeneno = now() WHERE id = %s", (o["id"],))
        udalost(conn, o["id"], kdo, "Objednávka zrušena")
    elif akce == "uzavrit":
        if o["stav"] != "castecne":
            raise HTTPException(status_code=409, detail="Uzavřít zbytek jde jen u částečně přijaté objednávky.")
        conn.execute("UPDATE objednavka SET stav = 'prijata', zmeneno = now() WHERE id = %s", (o["id"],))
        udalost(conn, o["id"], kdo, "Zbytek objednávky uzavřen (už nepřijde)")
    else:
        raise HTTPException(status_code=400, detail="Neznámá akce.")
    audit.zapis(conn, kdo, "objednavka", cislo, "zmena", {"stav": o["stav"]}, {"akce": akce})


def prijmi(conn, kdo, cislo, pid, mnozstvi, jednotka="mj", cena=None, den=None, doklad="", ks_na_mj=None,
           kurz_rucne=None):
    """Příjem položky objednávky na cílový sklad (i částečný). Cena za nákupní jednotku, jinak z objednávky."""
    o = objednavka(conn, cislo, zamknout=True)
    if o["stav"] not in ("odeslana", "potvrzena", "castecne"):
        raise HTTPException(status_code=409, detail="Přijímat jde jen odeslanou nebo potvrzenou objednávku.")
    p = conn.execute("SELECT * FROM objednavka_polozka WHERE id = %s AND objednavka_id = %s FOR UPDATE",
                     (pid, o["id"])).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Položka objednávky nenalezena.")
    cena = cena if cena is not None else p["cena_mj"]
    pohyb = sk.prijem(conn, kdo, p["karta_id"], o["sklad_id"], mnozstvi, jednotka=jednotka,
                      ks_na_mj=ks_na_mj or p["ks_na_mj"], cena=cena, cena_za="mj", den=den,
                      dodavatel=o["dodavatel_nazev"], doklad=(cislo + (f" / {doklad}" if doklad else ""))[:200],
                      kurz_rucne=kurz_rucne, objednavka_polozka_id=pid)
    prijato = p["prijato_kusy"] + pohyb["kusy"]
    conn.execute("UPDATE objednavka_polozka SET prijato_kusy = %s WHERE id = %s", (prijato, pid))
    zbyva = [x for x in polozky(conn, o["id"]) if x["prijato_kusy"] < x["kusy"]]
    novy = "prijata" if not zbyva else "castecne"
    conn.execute("UPDATE objednavka SET stav = %s, zmeneno = now() WHERE id = %s", (novy, o["id"]))
    k = sk.karta(conn, p["karta_id"])
    udalost(conn, o["id"], kdo, f"Příjem {k['kod']}: {sk._fmt(pohyb['kusy'])} ks" + (f" (DL {doklad})" if doklad else "")
            + (" – objednávka přijata celá" if novy == "prijata" else ""))
    return pohyb, novy


def udalosti(conn, oid):
    return conn.execute("SELECT e.*, coalesce(nullif(u.jmeno, ''), e.kdo) AS kdo_jmeno FROM objednavka_udalost e "
                        "LEFT JOIN uzivatel u ON u.email = e.kdo WHERE e.objednavka_id = %s ORDER BY e.id DESC",
                        (oid,)).fetchall()
