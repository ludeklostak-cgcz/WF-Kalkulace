"""Vyhodnocení zakázky (krok 3f, Luděk 13. 12. 2026): kalkulace (plán) proti skutečnosti.

Plán = přijatá verze kalkulace rozdělená do skupin nákladů stejně jako Ekonomické zhodnocení. Skutečnost bere
z toho, co aplikace eviduje: materiál = výdeje ze skladu do zakázky v nákupních cenách, montáž = montáže
(skutečná cena, jinak sjednaná), doprava = přepravy (skutečná, jinak sjednaná cena), výnos = vyfakturováno
bez DPH. Práce v dílně, služby a ostatní se zvlášť neevidují – ve skutečnosti se počítají podle kalkulace
a jsou tak označené. Částky v EUR se přepočtou kurzem ČNB ke dni dokončení / doručení.

Skupiny plánu: materiál; výroba v dílně (hodiny v dílně); montáž na stavbě (hodiny na stavbě + cestovné čety,
sekce L – u subdodavatelské montáže bývá v její ceně); doprava materiálu (sekce I); služby; ostatní (+ vlastní položky).
"""
import datetime as dt
from decimal import Decimal

from fastapi import HTTPException

SKUPINY = [("material", "Materiál"), ("dilna", "Výroba v dílně"), ("montaz", "Montáž na stavbě a cestovné"),
           ("doprava", "Doprava materiálu"), ("sluzby", "Služby a subdodávky"), ("ostatni", "Ostatní a vlastní položky"),
           ("servis", "Reklamace a záruční servis")]
ZDROJE = {"material": "výdeje ze skladu (nákupní ceny)", "montaz": "montáže – skutečná, jinak sjednaná cena",
          "doprava": "přepravy – skutečná, jinak sjednaná cena", "servis": "náklady reklamací a neplaceného servisu"}
STAVY_FILTRU = {"dokoncene": "Dokončené a uzavřené", "otevrene": "Rozpracované", "vse": "Všechny"}


def _d(x):
    return Decimal(str(x or 0))


def plan(k, produkt):
    """Plánované náklady po skupinách z výsledku kalkulace."""
    from .zhodnoceni_pdf import skupina, v_dilne
    v = k["vysledek"] or {}
    souhrn = v.get("souhrn") or {}
    s = {kl: Decimal(0) for kl, _ in SKUPINY}
    for r in v.get("polozky") or []:
        n = _d(r.get("naklad"))
        g = skupina(r)
        if g == "prace":
            g = "dilna" if v_dilne(r, produkt) else "montaz"
        elif g == "doprava":
            g = "montaz" if r.get("sekce") == "L" else "doprava"
        s[g] += n
    s["ostatni"] += _d(souhrn.get("volne_naklad"))
    celkem = _d(k["naklady"])
    rozdil = celkem - sum(s.values())
    if abs(rozdil) >= 1:                                    # ruční korekce nákladů apod.
        s["ostatni"] += rozdil
    return s


def _czk(conn, castka, mena, den):
    if castka is None:
        return None
    if mena == "CZK":
        return _d(castka)
    from . import sklad as sk
    try:
        return (_d(castka) * sk.kurz(conn, den or dt.date.today(), mena)).quantize(Decimal("0.01"))
    except HTTPException:
        return None


def skutecnost(conn, z):
    """Evidovaná skutečnost zakázky: {skupina: Decimal | None}, poznámky (co chybí), výnos."""
    pozn = []
    out = {}
    r = conn.execute("SELECT count(*) AS n, -sum(kusy * cena_ks_czk) AS hodnota FROM pohyb WHERE zakazka_id = %s "
                     "AND druh IN ('vydej', 'vraceni')", (z["id"],)).fetchone()
    out["material"] = _d(r["hodnota"]) if r["n"] else None
    if not r["n"]:
        pozn.append("ze skladu zatím nebyl do zakázky vydán žádný materiál")
    m = conn.execute("SELECT mena, coalesce(cena_skutecna, cena_sjednana) AS c, dokonceno, cena_skutecna IS NULL AS odhad "
                     "FROM montaz WHERE zakazka_id = %s AND stav <> 'zruseno'", (z["id"],)).fetchall()
    if m:
        castky = [_czk(conn, x["c"], x["mena"], x["dokonceno"].date() if x["dokonceno"] else None) for x in m if x["c"] is not None]
        out["montaz"] = sum(castky, Decimal(0)) if castky and None not in castky else None
        if any(x["c"] is None for x in m):
            pozn.append("montáž nemá zadanou cenu")
        elif any(x["odhad"] for x in m):
            pozn.append("montáž zatím podle sjednané ceny")
        if None in castky:
            pozn.append("kurz ČNB pro montáž v EUR se nepodařilo načíst")
    else:
        out["montaz"] = None
    p = conn.execute("SELECT mena, coalesce(cena_skutecna, cena_sjednana) AS c, vykladka, cena_skutecna IS NULL AS odhad "
                     "FROM preprava WHERE zakazka_id = %s AND stav <> 'zruseno' AND coalesce(cena_skutecna, cena_sjednana) "
                     "IS NOT NULL", (z["id"],)).fetchall()
    if p:
        castky = [_czk(conn, x["c"], x["mena"], x["vykladka"]) for x in p]
        out["doprava"] = sum(castky, Decimal(0)) if None not in castky else None
        if any(x["odhad"] for x in p):
            pozn.append("doprava zatím podle sjednané ceny")
    else:
        out["doprava"] = None
    from . import servis
    out["servis"], cizi = servis.naklady_zakazky(conn, z["id"])
    if cizi:
        pozn.append("náklady reklamací v EUR nejsou v součtu")
    f = conn.execute("SELECT count(*) AS n, sum(bez_dph) AS s FROM faktura WHERE zakazka_id = %s AND druh IN "
                     "('zalohova', 'vydana', 'dobropis') AND NOT (druh = 'vydana' AND ucel = 'zaloha')", (z["id"],)).fetchone()
    vynos = _d(f["s"]) if f["n"] else None
    return out, pozn, vynos


def zakazka(conn, z_cislo=None, z=None):
    """Kompletní vyhodnocení zakázky pro kartu i přehled."""
    if z is None:
        z = conn.execute("SELECT z.*, p.produkt, p.cislo AS poptavka_cislo, zk.nazev AS zakaznik, k.verze, k.cena, "
                         "k.naklady, k.vysledek FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                         "JOIN zakaznik zk ON zk.id = p.zakaznik_id JOIN kalkulace k ON k.id = z.kalkulace_id "
                         "WHERE z.cislo = %s", (z_cislo,)).fetchone()
        if z is None:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    pl = plan(z, z["produkt"])
    sk, pozn, vynos = skutecnost(conn, z)
    radky = []
    for kl, nazev in SKUPINY:
        p_ = pl[kl]
        s_ = sk.get(kl)
        evidovano = kl in ZDROJE and s_ is not None
        hodnota = s_ if evidovano else p_
        if not p_ and not hodnota:
            continue
        radky.append({"klic": kl, "nazev": nazev, "plan": p_, "skutecnost": hodnota, "evidovano": evidovano,
                      "zdroj": ZDROJE.get(kl) if evidovano else "podle kalkulace (neeviduje se)" if kl not in ZDROJE
                      else "zatím neevidováno – podle kalkulace",
                      "odchylka": hodnota - p_, "procent": ((hodnota - p_) / p_ * 100).quantize(Decimal("0.1")) if p_ else None})
    naklady_plan = sum((r["plan"] for r in radky), Decimal(0))
    naklady_skut = sum((r["skutecnost"] for r in radky), Decimal(0))
    cena = _d(z["cena"])
    vynos_skut = vynos if vynos else cena
    if not vynos:
        pozn.append("zatím nic nevyfakturováno – výnos podle ceny kalkulace")
    elif abs(vynos - cena) >= 1:
        pozn.append(f"vyfakturováno {'více' if vynos > cena else 'méně'} než cena kalkulace")
    hotova = z["stav"] in ("dokonceno", "uzavreno")
    evidovano = sum(1 for r in radky if r["evidovano"] and r["klic"] in ("material", "montaz", "doprava"))
    return {"z": z, "radky": radky, "naklady_plan": naklady_plan, "naklady_skut": naklady_skut,
            "cena": cena, "vynos": vynos, "vynos_skut": vynos_skut,
            "zisk_plan": cena - naklady_plan, "zisk_skut": vynos_skut - naklady_skut,
            "marze_plan": ((cena - naklady_plan) / cena * 100).quantize(Decimal("0.1")) if cena else None,
            "marze_skut": ((vynos_skut - naklady_skut) / vynos_skut * 100).quantize(Decimal("0.1")) if vynos_skut else None,
            "odchylka": naklady_skut - naklady_plan,
            "odchylka_pct": ((naklady_skut - naklady_plan) / naklady_plan * 100).quantize(Decimal("0.1")) if naklady_plan else None,
            "poznamky": pozn, "hotova": hotova, "evidovano": evidovano}


def seznam(conn, stav="dokoncene", q="", strediska=None, vlastnik=None):
    """Vyhodnocení více zakázek (přehled) + součty."""
    podm, arg = [], []
    if stav == "dokoncene":
        podm.append("z.stav IN ('dokonceno', 'uzavreno')")
    elif stav == "otevrene":
        podm.append("z.stav NOT IN ('dokonceno', 'uzavreno', 'storno')")
    else:
        podm.append("z.stav <> 'storno'")
    if q:
        podm.append("(z.cislo ILIKE %s OR p.cislo ILIKE %s OR zk.nazev ILIKE %s OR p.kod_op ILIKE %s)")
        arg += [f"%{q}%"] * 4
    if strediska is not None:
        podm.append("z.stredisko_id = ANY(%s)")
        arg.append(list(strediska))
    if vlastnik:
        podm.append("(p.obchodnik = %s OR p.technik = %s OR p.vytvoril = %s)")
        arg += [vlastnik] * 3
    zakazky = conn.execute(
        "SELECT z.*, p.produkt, p.cislo AS poptavka_cislo, p.kod_op, zk.nazev AS zakaznik, k.verze, k.cena, k.naklady, "
        "k.vysledek FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik zk ON zk.id = p.zakaznik_id "
        "JOIN kalkulace k ON k.id = z.kalkulace_id WHERE " + " AND ".join(podm) + " ORDER BY z.id DESC LIMIT 300",
        arg).fetchall()
    radky = [zakazka(conn, z=z) for z in zakazky]
    soucet = {k: sum((r[k] for r in radky), Decimal(0)) for k in ("cena", "vynos_skut", "naklady_plan", "naklady_skut",
                                                                  "zisk_plan", "zisk_skut")}
    soucet["marze_plan"] = (soucet["zisk_plan"] / soucet["cena"] * 100).quantize(Decimal("0.1")) if soucet["cena"] else None
    soucet["marze_skut"] = (soucet["zisk_skut"] / soucet["vynos_skut"] * 100).quantize(Decimal("0.1")) \
        if soucet["vynos_skut"] else None
    return radky, soucet
