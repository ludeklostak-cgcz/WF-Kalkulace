"""Prodejní ceníky (Luděk 11. 12. 2026).

Ceník: měna (CZK / EUR), země DPH (CZ / SK), platnost od–do, kategorie (prázdné = všechny prodejní produkty),
hladiny. Cena položky v hladině (první, co platí):
  1. pevná cena položky v hladině,
  2. pravidlo hladiny pro kategorii produktu,
  3. pravidlo hladiny: „prodej“ = základní prodejní cena − sleva %, „nakup“ = nákupní cena + přirážka %.
Výsledek se zaokrouhlí na krok hladiny (0,01 / 1 / 10…). EUR: prodejní cena v EUR z karty, jinak přepočet kurzem
ČNB dne výpočtu; nákupní cena je vždy v Kč a přepočítá se.
"""
import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException

from . import audit
from . import produkty as pr
from . import sklad as sk

ZAKLADY = {"prodej": "sleva % ze základní prodejní ceny", "nakup": "přirážka % k nákupní ceně"}
ZAOKROUHLENI = {"0.01": "na haléře / centy", "0.1": "na desetníky", "1": "na celé koruny / eura", "10": "na desítky"}


def klic_zaokrouhleni(x):
    return f"{Decimal(str(x)):f}".rstrip("0").rstrip(".") if "." in f"{Decimal(str(x)):f}" else f"{Decimal(str(x)):f}"


def _t(v, n):
    return (str(v) if v is not None else "").strip()[:n]


def _d(v):
    return v if v is None or isinstance(v, Decimal) else Decimal(str(v))


def stav(c, dnes=None, predem_dni=14):
    """('platny' | 'konci' | 'budouci' | 'expirovany' | 'neaktivni', dní do konce)."""
    dnes = dnes or dt.date.today()
    if not c["aktivni"]:
        return "neaktivni", None
    if c["platnost_od"] > dnes:
        return "budouci", None
    if c["platnost_do"] and c["platnost_do"] < dnes:
        return "expirovany", None
    if c["platnost_do"]:
        zbyva = (c["platnost_do"] - dnes).days
        if zbyva <= predem_dni:
            return "konci", zbyva
    return "platny", None


STAVY = {"platny": "platný", "konci": "brzy končí", "budouci": "budoucí", "expirovany": "expirovaný",
         "neaktivni": "zrušený"}


# --- ceník

def cenik(conn, cid):
    c = conn.execute("SELECT * FROM cenik_prodej WHERE id = %s", (cid,)).fetchone()
    if c is None:
        raise HTTPException(status_code=404, detail="Ceník nenalezen.")
    return c


def seznam(conn, jen_aktivni=False):
    return conn.execute(
        "SELECT c.*, (SELECT count(*) FROM cenik_hladina h WHERE h.cenik_id = c.id) AS hladin, "
        "(SELECT array_agg(h.nazev ORDER BY h.poradi) FROM cenik_hladina h WHERE h.cenik_id = c.id) AS hladiny, "
        "(SELECT count(*) FROM zakaznik z JOIN cenik_hladina h ON h.id = z.cenik_hladina_id WHERE h.cenik_id = c.id) "
        "AS firem FROM cenik_prodej c" + (" WHERE c.aktivni" if jen_aktivni else "") +
        " ORDER BY c.aktivni DESC, c.platnost_od DESC, c.nazev").fetchall()


def cenik_data(conn, f):
    mena, zeme = _t(f.get("mena"), 3) or "CZK", _t(f.get("zeme_dph"), 2) or "CZ"
    if mena not in ("CZK", "EUR") or zeme not in ("CZ", "SK"):
        raise HTTPException(status_code=400, detail="Neplatná měna nebo země DPH.")
    od = sk.datum(f.get("platnost_od"), "Platnost od") or dt.date.today()
    do = sk.datum(f.get("platnost_do"), "Platnost do") if _t(f.get("platnost_do"), 20) else None
    if do and do < od:
        raise HTTPException(status_code=400, detail="Platnost do je dřív než platnost od.")
    kat = []
    for v in (f.getlist("kategorie") if hasattr(f, "getlist") else f.get("kategorie") or []):
        if str(v).isdigit():
            kat.append(int(v))
    if kat and len(conn.execute("SELECT id FROM ciselnik_hodnota WHERE ciselnik = 'kategorie_sortimentu' AND id = ANY(%s)",
                                (kat,)).fetchall()) != len(set(kat)):
        raise HTTPException(status_code=400, detail="Neplatná kategorie.")
    d = {"nazev": _t(f.get("nazev"), 200), "mena": mena, "zeme_dph": zeme, "platnost_od": od, "platnost_do": do,
         "kategorie_ids": sorted(set(kat)), "popis": _t(f.get("popis"), 2000),
         "poznamka_pdf": _t(f.get("poznamka_pdf"), 4000)}
    if not d["nazev"]:
        raise HTTPException(status_code=400, detail="Vyplňte název ceníku.")
    return d


def zaloz(conn, kdo, d, hladiny=(("Základní", "prodej", 0),)):
    c = conn.execute(f"INSERT INTO cenik_prodej ({', '.join(d)}, vytvoril) VALUES ({', '.join(['%s'] * len(d))}, %s) "
                     "RETURNING id", list(d.values()) + [kdo]).fetchone()
    for i, (n, z, p) in enumerate(hladiny):
        conn.execute("INSERT INTO cenik_hladina (cenik_id, nazev, poradi, zaklad, procento) VALUES (%s, %s, %s, %s, %s)",
                     (c["id"], n, i, z, p))
    audit.zapis(conn, kdo, "cenik_prodej", c["id"], "zalozeni", None, sk._json({**d, "platnost_od": str(d["platnost_od"]),
                                                                              "platnost_do": str(d["platnost_do"] or "")}))
    return c["id"]


def uprav(conn, kdo, cid, d, aktivni=True):
    st = cenik(conn, cid)
    d = {**d, "aktivni": aktivni}
    zmeny = {k: v for k, v in d.items() if st[k] != v}
    if zmeny:
        conn.execute(f"UPDATE cenik_prodej SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                     list(zmeny.values()) + [cid])
        audit.zapis(conn, kdo, "cenik_prodej", cid, "zmena", {k: str(st[k]) for k in zmeny}, {k: str(v) for k, v in zmeny.items()})


def kopiruj(conn, kdo, cid, platnost_od=None):
    """Nová verze ceníku: kopie hlavičky, hladin, pravidel a pevných cen; stará platí do dne před novou."""
    c = cenik(conn, cid)
    od = platnost_od or max(dt.date.today(), c["platnost_od"] + dt.timedelta(days=1))
    novy = conn.execute(
        "INSERT INTO cenik_prodej (nazev, mena, zeme_dph, platnost_od, platnost_do, kategorie_ids, popis, poznamka_pdf, "
        "vytvoril) SELECT nazev, mena, zeme_dph, %s, NULL, kategorie_ids, popis, poznamka_pdf, %s FROM cenik_prodej "
        "WHERE id = %s RETURNING id", (od, kdo, cid)).fetchone()["id"]
    for h in hladiny(conn, cid):
        nh = conn.execute("INSERT INTO cenik_hladina (cenik_id, nazev, poradi, zaklad, procento, zaokrouhleni) "
                          "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                          (novy, h["nazev"], h["poradi"], h["zaklad"], h["procento"], h["zaokrouhleni"])).fetchone()["id"]
        conn.execute("INSERT INTO cenik_pravidlo SELECT %s, kategorie_id, zaklad, procento FROM cenik_pravidlo "
                     "WHERE hladina_id = %s", (nh, h["id"]))
        conn.execute("INSERT INTO cenik_pevna_cena SELECT %s, karta_id, cena FROM cenik_pevna_cena WHERE hladina_id = %s",
                     (nh, h["id"]))
    if c["platnost_do"] is None or c["platnost_do"] >= od:
        conn.execute("UPDATE cenik_prodej SET platnost_do = %s WHERE id = %s",
                     (max(c["platnost_od"], od - dt.timedelta(days=1)), cid))
    audit.zapis(conn, kdo, "cenik_prodej", novy, "kopie", None, {"z_ceniku": cid, "platnost_od": str(od)})
    return novy


# --- hladiny, pravidla, pevné ceny

def hladiny(conn, cid):
    return [{**dict(h), "zaokr_klic": klic_zaokrouhleni(h["zaokrouhleni"])} for h in conn.execute(
        "SELECT * FROM cenik_hladina WHERE cenik_id = %s ORDER BY poradi, id", (cid,)).fetchall()]


def hladina(conn, hid):
    h = conn.execute("SELECT h.*, c.nazev AS cenik_nazev, c.mena FROM cenik_hladina h JOIN cenik_prodej c "
                     "ON c.id = h.cenik_id WHERE h.id = %s", (hid,)).fetchone()
    if h is None:
        raise HTTPException(status_code=404, detail="Cenová hladina nenalezena.")
    return h


def _pravidlo(f, prefix=""):
    z = _t(f.get(prefix + "zaklad"), 10) or "prodej"
    if z not in ZAKLADY:
        raise HTTPException(status_code=400, detail="Neplatný základ ceny.")
    t = _t(f.get(prefix + "procento"), 20).replace(" ", "").replace(",", ".").replace("−", "-") or "0"
    try:
        p = Decimal(t)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Procento: zadejte číslo.")
    if z == "prodej" and not (-100 < p < 100):
        raise HTTPException(status_code=400, detail="Sleva musí být mezi −100 a 100 %.")
    if z == "nakup" and not (-100 < p <= 1000):
        raise HTTPException(status_code=400, detail="Přirážka mimo rozsah.")
    return z, p


def hladina_uloz(conn, kdo, cid, f, hid=None):
    cenik(conn, cid)
    nazev = _t(f.get("nazev"), 100)
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název hladiny.")
    z, p = _pravidlo(f)
    zaokr = _t(f.get("zaokrouhleni"), 10) or "0.01"
    if zaokr not in ZAOKROUHLENI:
        raise HTTPException(status_code=400, detail="Neplatné zaokrouhlení.")
    if conn.execute("SELECT 1 FROM cenik_hladina WHERE cenik_id = %s AND lower(nazev) = lower(%s) AND id <> %s",
                    (cid, nazev, hid or 0)).fetchone():
        raise HTTPException(status_code=409, detail=f"Hladina {nazev} už v ceníku je.")
    if hid is None:
        poradi = conn.execute("SELECT coalesce(max(poradi), -1) + 1 AS n FROM cenik_hladina WHERE cenik_id = %s",
                              (cid,)).fetchone()["n"]
        hid = conn.execute("INSERT INTO cenik_hladina (cenik_id, nazev, poradi, zaklad, procento, zaokrouhleni) "
                           "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id", (cid, nazev, poradi, z, p, zaokr)).fetchone()["id"]
    else:
        if hladina(conn, hid)["cenik_id"] != cid:
            raise HTTPException(status_code=404, detail="Hladina nepatří k ceníku.")
        conn.execute("UPDATE cenik_hladina SET nazev = %s, zaklad = %s, procento = %s, zaokrouhleni = %s WHERE id = %s",
                     (nazev, z, p, zaokr, hid))
    audit.zapis(conn, kdo, "cenik_prodej", cid, "hladina", None, {"hladina": nazev, "zaklad": z, "procento": float(p),
                                                                  "zaokrouhleni": zaokr})
    return hid


def hladina_smaz(conn, kdo, cid, hid):
    h = hladina(conn, hid)
    if h["cenik_id"] != cid:
        raise HTTPException(status_code=404, detail="Hladina nepatří k ceníku.")
    if conn.execute("SELECT count(*) AS n FROM cenik_hladina WHERE cenik_id = %s", (cid,)).fetchone()["n"] <= 1:
        raise HTTPException(status_code=409, detail="Ceník musí mít aspoň jednu hladinu.")
    conn.execute("DELETE FROM cenik_hladina WHERE id = %s", (hid,))
    audit.zapis(conn, kdo, "cenik_prodej", cid, "hladina_smazana", {"hladina": h["nazev"]}, None)


def pravidla(conn, cid):
    """{hladina_id: {kategorie_id: (zaklad, procento)}}"""
    v = {}
    for r in conn.execute("SELECT p.* FROM cenik_pravidlo p JOIN cenik_hladina h ON h.id = p.hladina_id "
                          "WHERE h.cenik_id = %s", (cid,)).fetchall():
        v.setdefault(r["hladina_id"], {})[r["kategorie_id"]] = (r["zaklad"], r["procento"])
    return v


def pravidlo_uloz(conn, kdo, cid, f):
    hid = int(f.get("hladina_id") or 0)
    if hladina(conn, hid)["cenik_id"] != cid:
        raise HTTPException(status_code=404, detail="Hladina nepatří k ceníku.")
    kat = int(f.get("kategorie_id") or 0)
    if not conn.execute("SELECT 1 FROM ciselnik_hodnota WHERE id = %s AND ciselnik = 'kategorie_sortimentu'",
                        (kat,)).fetchone():
        raise HTTPException(status_code=400, detail="Vyberte kategorii.")
    z, p = _pravidlo(f)
    conn.execute("INSERT INTO cenik_pravidlo (hladina_id, kategorie_id, zaklad, procento) VALUES (%s, %s, %s, %s) "
                 "ON CONFLICT (hladina_id, kategorie_id) DO UPDATE SET zaklad = EXCLUDED.zaklad, procento = EXCLUDED.procento",
                 (hid, kat, z, p))
    audit.zapis(conn, kdo, "cenik_prodej", cid, "pravidlo", None, {"hladina": hid, "kategorie": kat, "zaklad": z,
                                                                   "procento": float(p)})


def pravidlo_smaz(conn, kdo, cid, hid, kat):
    if hladina(conn, hid)["cenik_id"] != cid:
        raise HTTPException(status_code=404, detail="Hladina nepatří k ceníku.")
    conn.execute("DELETE FROM cenik_pravidlo WHERE hladina_id = %s AND kategorie_id = %s", (hid, kat))
    audit.zapis(conn, kdo, "cenik_prodej", cid, "pravidlo_smazano", {"hladina": hid, "kategorie": kat}, None)


def pevne_ceny(conn, cid):
    """{hladina_id: {karta_id: cena}}"""
    v = {}
    for r in conn.execute("SELECT p.* FROM cenik_pevna_cena p JOIN cenik_hladina h ON h.id = p.hladina_id "
                          "WHERE h.cenik_id = %s", (cid,)).fetchall():
        v.setdefault(r["hladina_id"], {})[r["karta_id"]] = r["cena"]
    return v


def pevna_cena_uloz(conn, kdo, cid, hid, kid, cena):
    if hladina(conn, hid)["cenik_id"] != cid:
        raise HTTPException(status_code=404, detail="Hladina nepatří k ceníku.")
    pr.produkt(conn, kid)
    if cena is None:
        conn.execute("DELETE FROM cenik_pevna_cena WHERE hladina_id = %s AND karta_id = %s", (hid, kid))
    else:
        if cena < 0:
            raise HTTPException(status_code=400, detail="Cena nemůže být záporná.")
        conn.execute("INSERT INTO cenik_pevna_cena (hladina_id, karta_id, cena) VALUES (%s, %s, %s) "
                     "ON CONFLICT (hladina_id, karta_id) DO UPDATE SET cena = EXCLUDED.cena", (hid, kid, cena))
    audit.zapis(conn, kdo, "cenik_prodej", cid, "pevna_cena", None,
                {"hladina": hid, "karta": kid, "cena": float(cena) if cena is not None else None})


# --- výpočet

def zaokrouhli(x, krok):
    krok = _d(krok)
    return ((x / krok).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * krok).quantize(Decimal("0.01"))


def polozky(conn, c):
    """Produkty ceníku: aktivní prodejní v kategoriích ceníku (prázdné = všechny) + položky s pevnou cenou."""
    return conn.execute(
        "SELECT k.*, h.nazev AS kategorie, h.poradi AS kategorie_poradi, "
        "(SELECT extract(epoch FROM o.zmeneno)::bigint FROM karta_obrazek o WHERE o.karta_id = k.id) AS obrazek_verze "
        "FROM skladova_karta k LEFT JOIN ciselnik_hodnota h ON h.id = k.kategorie_id "
        "WHERE k.aktivni AND ((k.prodejni AND (cardinality(%(kat)s::int[]) = 0 OR k.kategorie_id = ANY(%(kat)s))) "
        "OR k.id IN (SELECT p.karta_id FROM cenik_pevna_cena p JOIN cenik_hladina hl ON hl.id = p.hladina_id "
        "WHERE hl.cenik_id = %(c)s)) ORDER BY h.poradi NULLS LAST, h.nazev, k.kod",
        {"kat": list(c["kategorie_ids"]), "c": c["id"]}).fetchall()


def vypocet(conn, cid, den=None):
    """Tabulka ceníku: {cenik, hladiny, radky: [{k, nakup, zaklad, ceny: {hid: {bez, s, zdroj}}}], dph}."""
    c = cenik(conn, cid)
    hl = hladiny(conn, cid)
    prav, pevne = pravidla(conn, cid), pevne_ceny(conn, cid)
    kurz = None
    radky = []
    for k in polozky(conn, c):
        nakup = pr.nakupni_zaklad(conn, k)
        if c["mena"] == "EUR":
            if (k["prodejni_cena_eur"] is None and k["prodejni_cena"] is not None) or nakup is not None:
                kurz = kurz or sk.kurz(conn, den or dt.date.today(), "EUR")
            zaklad = k["prodejni_cena_eur"] if k["prodejni_cena_eur"] is not None else \
                (k["prodejni_cena"] / kurz if k["prodejni_cena"] is not None else None)
            nakup_m = nakup / kurz if nakup is not None else None
        else:
            zaklad, nakup_m = k["prodejni_cena"], nakup
        dph = _d(k["dph_cz"] if c["zeme_dph"] == "CZ" else k["dph_sk"])
        ceny = {}
        for h in hl:
            zdroj, cena = None, None
            if k["id"] in pevne.get(h["id"], {}):
                cena, zdroj = _d(pevne[h["id"]][k["id"]]), "pevná cena"
            else:
                z, p = prav.get(h["id"], {}).get(k["kategorie_id"], (h["zaklad"], h["procento"]))
                zdroj = "kategorie" if k["kategorie_id"] in prav.get(h["id"], {}) else "hladina"
                baze = zaklad if z == "prodej" else nakup_m
                if baze is not None:
                    koef = (1 - _d(p) / 100) if z == "prodej" else (1 + _d(p) / 100)
                    cena = zaokrouhli(_d(baze) * koef, h["zaokrouhleni"])
            ceny[h["id"]] = {"bez": cena, "s": (cena * (1 + dph / 100)).quantize(Decimal("0.01"), ROUND_HALF_UP)
                             if cena is not None else None, "zdroj": zdroj}
        radky.append({"k": k, "nakup": nakup_m, "zaklad": zaklad, "dph": dph, "ceny": ceny})
    return {"cenik": c, "hladiny": hl, "radky": radky, "kurz": kurz, "pravidla": prav, "pevne": pevne}


def uplatni_slevu(t, hid, sleva):
    """Dodatečná sleva firmy (%) na ceny jedné hladiny (zaokrouhlení podle hladiny)."""
    if not sleva:
        return t
    h = next(x for x in t["hladiny"] if x["id"] == hid)
    koef = 1 - _d(sleva) / 100
    for r in t["radky"]:
        c = r["ceny"][hid]
        if c["bez"] is not None:
            bez = zaokrouhli(c["bez"] * koef, h["zaokrouhleni"])
            r["ceny"][hid] = {"bez": bez, "s": (bez * (1 + r["dph"] / 100)).quantize(Decimal("0.01"), ROUND_HALF_UP),
                              "zdroj": c["zdroj"] + f" − {sleva} %"}
    return t


def cena_pro_firmu(conn, fid, kid):
    """Cena produktu pro firmu podle její hladiny a dodatečné slevy (None, když firma hladinu nemá)."""
    z = conn.execute("SELECT cenik_hladina_id, sleva_procent FROM zakaznik WHERE id = %s", (fid,)).fetchone()
    if not z or not z["cenik_hladina_id"]:
        return None
    h = hladina(conn, z["cenik_hladina_id"])
    t = uplatni_slevu(vypocet(conn, h["cenik_id"]), h["id"], z["sleva_procent"])
    radek = next((r for r in t["radky"] if r["k"]["id"] == kid), None)
    return radek["ceny"][h["id"]] if radek else None


def hladiny_pro_vyber(conn):
    """Hladiny aktivních ceníků pro výběr u firmy."""
    return conn.execute("SELECT h.id, h.nazev, c.nazev AS cenik, c.mena, c.platnost_od, c.platnost_do FROM cenik_hladina h "
                        "JOIN cenik_prodej c ON c.id = h.cenik_id WHERE c.aktivni ORDER BY c.nazev, h.poradi").fetchall()
