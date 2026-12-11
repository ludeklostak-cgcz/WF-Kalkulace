"""Sklad: skladové karty, stavy po skladech, pohyby v kusech, kurz ČNB.

Pravidla (Luděk 10. 12. 2026):
- skladová jednotka je vždy kus; nákup a příjem bývá v paletách nebo balících → převod na kusy podle karty
  (kusy na nákupní jednotku zadává člověk ručně, při příjmu jdou přepsat),
- dva sklady: Rýmařov (Kč) a Snina (EUR); EUR se přepočítává na Kč kurzem ČNB ke dni nákupu,
- ocenění v nákupních cenách (vážený průměr ze všech pohybů skladu); prodejní cena kusu se neeviduje,
- karta může být navázaná na ceník, ale jde založit i bez něj; počáteční stav se zadává ručně.
Stav = součet pohybů, rezervováno = nevydaný zbytek aktivních rezervací, volné = stav − rezervováno.
"""
import datetime as dt
import logging
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import requests
from fastapi import HTTPException

from . import audit

log = logging.getLogger(__name__)
CNB = ("https://www.cnb.cz/cs/financni-trhy/devizovy-trh/kurzy-devizoveho-trhu/kurzy-devizoveho-trhu/"
       "denni_kurz.txt?date={datum}")
DRUHY_POHYBU = {"pocatek": "Počáteční stav", "prijem": "Příjem", "vydej": "Výdej", "prevod": "Převod",
                "inventura": "Inventura", "vraceni": "Vrácení"}
NULA = Decimal(0)


# --- pomocné převody

def cislo(v, nazev="Hodnota", povinne=False, kladne=False):
    t = str(v if v is not None else "").strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not t:
        if povinne:
            raise HTTPException(status_code=400, detail=f"{nazev}: vyplňte číslo.")
        return None
    try:
        x = Decimal(t)
    except InvalidOperation:
        raise HTTPException(status_code=400, detail=f"{nazev}: „{v}“ není číslo.")
    if kladne and x <= 0:
        raise HTTPException(status_code=400, detail=f"{nazev}: musí být větší než nula.")
    if x < 0:
        raise HTTPException(status_code=400, detail=f"{nazev}: nesmí být záporné.")
    return x


def datum(v, nazev="Datum"):
    t = str(v or "").strip()
    if not t:
        return dt.date.today()
    try:
        return dt.date.fromisoformat(t)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{nazev}: zadejte datum.")


def _zaokr(x, mista="0.0001"):
    return Decimal(x).quantize(Decimal(mista), rounding=ROUND_HALF_UP)


# --- sklady a kurzy

def sklady(conn, jen_aktivni=True):
    return conn.execute("SELECT s.*, st.nazev AS stredisko_nazev, st.zeme FROM sklad s "
                        "JOIN stredisko st ON st.id = s.stredisko_id" + (" WHERE s.aktivni" if jen_aktivni else "") +
                        " ORDER BY st.poradi, st.id, s.poradi, s.id").fetchall()


def sklad(conn, sid):
    s = conn.execute("SELECT * FROM sklad WHERE id = %s", (sid,)).fetchone()
    if s is None:
        raise HTTPException(status_code=404, detail="Sklad nenalezen.")
    return s


def _stahni_kurz(den, mena):
    """Kurz ČNB (Kč za 1 jednotku) platný ke dni; o víkendu a svátku ČNB vrací poslední vyhlášený."""
    r = requests.get(CNB.format(datum=den.strftime("%d.%m.%Y")), timeout=15)
    r.raise_for_status()
    for radek in r.text.splitlines():
        casti = radek.split("|")
        if len(casti) == 5 and casti[3] == mena:
            return Decimal(casti[4].replace(",", ".")) / Decimal(casti[2])
    raise ValueError(f"ČNB neuvádí kurz {mena}")


def kurz(conn, den, mena, rucne=None):
    """Kurz měny ke dni nákupu: ručně zadaný, uložený, nebo stažený z ČNB (a uložený)."""
    if mena == "CZK":
        return Decimal(1)
    if rucne is not None:
        if rucne <= 0:
            raise HTTPException(status_code=400, detail="Kurz musí být větší než nula.")
        return Decimal(rucne)
    r = conn.execute("SELECT kurz FROM kurz WHERE datum = %s AND mena = %s", (den, mena)).fetchone()
    if r:
        return r["kurz"]
    try:
        k = _zaokr(_stahni_kurz(den, mena), "0.0001")
    except Exception as e:  # noqa: BLE001
        log.warning("Kurz ČNB %s %s: %s", den, mena, e)
        raise HTTPException(status_code=502, detail=f"Kurz ČNB {mena} k {den:%d. %m. %Y} se nepodařilo načíst – "
                                                    "zadejte ho ručně.")
    conn.execute("INSERT INTO kurz (datum, mena, kurz) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (den, mena, k))
    return k


# --- skladové karty

KARTA_POLE = ("kod", "nazev", "druh", "delka_mm", "sirka_mm", "tloustka_mm", "nakupni_mj", "ks_na_mj", "dodavatel",
              "dodaci_lhuta_tydny", "material_id", "typy_vyrobku", "poznamka", "aktivni", "dodavatel_id",
              "kategorie_id", "vaha_ks_kg", "vaha_mj_kg", "url_produktu")
# výrobky, pro které může být materiál určený (ikony na kartě)
VYROBKY_KARTY = ("krov", "pergola", "carport", "schodiste", "dvere", "stoly", "postele", "akustika")
_VYROBKY_TEXT = {"krov": "krov", "krovy": "krov", "pergola": "pergola", "pergoly": "pergola", "carport": "carport",
                 "carporty": "carport", "schodiště": "schodiste", "schodiste": "schodiste", "dveře": "dvere",
                 "dvere": "dvere", "stoly": "stoly", "stůl": "stoly", "stoly a lavice": "stoly", "lavice": "stoly",
                 "postele": "postele", "postel": "postele", "akustika": "akustika", "akustické stěny": "akustika"}
OTEVRENE_OBJEDNAVKY = ("navrh", "odeslana", "potvrzena", "castecne")


def dodavatel_pro(conn, nazev):
    """Dodavatel podle názvu (bez ohledu na velikost písmen); neznámý se založí. Prázdný název = žádný."""
    nazev = (nazev or "").strip()
    if not nazev:
        return None
    r = conn.execute("SELECT id FROM dodavatel WHERE lower(nazev) = lower(%s)", (nazev,)).fetchone()
    if r:
        return r["id"]
    from . import firmy
    did = conn.execute("INSERT INTO dodavatel (nazev) VALUES (%s) RETURNING id", (nazev[:200],)).fetchone()["id"]
    firmy.firma_pro_dodavatele(conn, "sklad", did)
    return did


def karta(conn, kid):
    k = conn.execute("SELECT * FROM skladova_karta WHERE id = %s", (kid,)).fetchone()
    if k is None:
        raise HTTPException(status_code=404, detail="Skladová karta nenalezena.")
    return k


def _id(v, nazev):
    if v in (None, ""):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"Neplatný {nazev}.")


def karta_data(form):
    kod = str(form.get("kod") or "").strip()
    nazev = str(form.get("nazev") or "").strip()
    if not kod or not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte kód a název karty.")
    typy = [v for v in VYROBKY_KARTY if form.get(f"vyr_{v}")]
    for t in re.split(r"[,;]", str(form.get("typy_vyrobku") or "")):          # starší zápis textem (import)
        klic = _VYROBKY_TEXT.get(t.strip().lower())
        if klic and klic not in typy:
            typy.append(klic)
    typy = [v for v in VYROBKY_KARTY if v in typy]
    lhuta = cislo(form.get("dodaci_lhuta_tydny"), "Dodací lhůta")
    url = str(form.get("url_produktu") or "").strip()[:500]
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        kategorie_id = int(form["kategorie_id"]) if form.get("kategorie_id") else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatná kategorie sortimentu.")
    return {"kod": kod[:60], "nazev": nazev[:250], "druh": str(form.get("druh") or "").strip()[:120],
            "delka_mm": cislo(form.get("delka_mm"), "Délka"), "sirka_mm": cislo(form.get("sirka_mm"), "Šířka"),
            "tloustka_mm": cislo(form.get("tloustka_mm"), "Tloušťka"),
            "nakupni_mj": (str(form.get("nakupni_mj") or "").strip() or "ks")[:30],
            "ks_na_mj": cislo(form.get("ks_na_mj") or "1", "Kusů na nákupní jednotku", kladne=True),
            "dodavatel": str(form.get("dodavatel") or "").strip()[:200], "dodaci_lhuta_tydny": lhuta,
            "material_id": str(form.get("material_id") or "").strip() or None, "typy_vyrobku": typy,
            "poznamka": str(form.get("poznamka") or "").strip()[:2000],
            "aktivni": form.get("aktivni") == "1" if form.get("aktivni_pole") else True,
            "kategorie_id": kategorie_id, "url_produktu": url, "dodavatel_id": _id(form.get("dodavatel_id"), "dodavatel"),
            "vaha_ks_kg": cislo(form.get("vaha_ks_kg"), "Váha kusu"), "vaha_mj_kg": cislo(form.get("vaha_mj_kg"),
                                                                                          "Váha nákupní jednotky")}


def _bez_duplicity(conn, kod, kid=None):
    r = conn.execute("SELECT id FROM skladova_karta WHERE lower(kod) = lower(%s) AND id <> %s",
                     (kod, kid or 0)).fetchone()
    if r:
        raise HTTPException(status_code=409, detail=f"Karta s kódem {kod} už existuje.")


def _doplnit(conn, kdo, d):
    """Kategorie (název do „druh“, starý text → číselník), dodavatel, lhůta od dodavatele, váha nákupní jednotky."""
    from . import kategorie
    d = dict(d)
    if d.get("kategorie_id"):
        d["druh"] = kategorie.hodnota(conn, d["kategorie_id"], "kategorie_sortimentu")["nazev"]
    elif d.get("druh"):
        h, _ = kategorie.pridej(conn, kdo, "kategorie_sortimentu", d["druh"])
        d["kategorie_id"], d["druh"] = h["id"], h["nazev"]
    else:
        d["druh"] = ""
    if not d.get("dodavatel_id"):                        # výběr ze seznamu, jinak název (import, starší formuláře)
        d["dodavatel_id"] = dodavatel_pro(conn, d["dodavatel"])
    if d["dodavatel_id"]:
        dod = conn.execute("SELECT nazev, dodaci_lhuta_tydny FROM dodavatel WHERE id = %s", (d["dodavatel_id"],)).fetchone()
        if dod is None:
            raise HTTPException(status_code=400, detail="Vybraný dodavatel neexistuje.")
        d["dodavatel"] = dod["nazev"]
        if d["dodaci_lhuta_tydny"] is None:
            d["dodaci_lhuta_tydny"] = dod["dodaci_lhuta_tydny"]            # výchozí lhůta dodavatele se propíše
    if d.get("vaha_mj_kg") is None and d.get("vaha_ks_kg") is not None:
        d["vaha_mj_kg"] = _zaokr(d["vaha_ks_kg"] * d["ks_na_mj"], "0.001")   # bez obalu / palety; jde přepsat
    return d


def karta_zaloz(conn, kdo, d, minima=None):
    _bez_duplicity(conn, d["kod"])
    d = _doplnit(conn, kdo, d)
    k = conn.execute(f"INSERT INTO skladova_karta ({', '.join(KARTA_POLE)}, vytvoril) VALUES "
                     f"({', '.join(['%s'] * len(KARTA_POLE))}, %s) RETURNING *",
                     [d[p] for p in KARTA_POLE] + [kdo]).fetchone()
    _minima(conn, k["id"], minima or {})
    audit.zapis(conn, kdo, "skladova_karta", d["kod"], "zalozeni", None, _json(d))
    return k


def karta_uprav(conn, kdo, kid, d, minima=None):
    stara = karta(conn, kid)
    _bez_duplicity(conn, d["kod"], kid)
    d = _doplnit(conn, kdo, d)
    conn.execute(f"UPDATE skladova_karta SET {', '.join(p + ' = %s' for p in KARTA_POLE)}, zmeneno = now() "
                 "WHERE id = %s", [d[p] for p in KARTA_POLE] + [kid])
    if minima is not None:
        _minima(conn, kid, minima)
    zmeny = {p: (stara[p], d[p]) for p in KARTA_POLE if stara[p] != d[p]}
    if zmeny:
        audit.zapis(conn, kdo, "skladova_karta", d["kod"], "zmena", _json({p: z[0] for p, z in zmeny.items()}),
                    _json({p: z[1] for p, z in zmeny.items()}))


def _minima(conn, kid, minima):
    for sid, m in minima.items():
        conn.execute("INSERT INTO karta_sklad (karta_id, sklad_id, min_zasoba) VALUES (%s, %s, %s) "
                     "ON CONFLICT (karta_id, sklad_id) DO UPDATE SET min_zasoba = EXCLUDED.min_zasoba",
                     (kid, sid, m or 0))


def _json(d):
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in d.items()}


def druhy(conn):
    return [r["druh"] for r in conn.execute("SELECT DISTINCT druh FROM skladova_karta WHERE druh <> '' "
                                            "ORDER BY druh")]


_STAV_SQL = """
SELECT k.id AS karta_id, s.id AS sklad_id, s.kod AS sklad_kod, s.nazev AS sklad_nazev, s.mena,
       coalesce(p.kusy, 0) AS fyzicky, coalesce(r.kusy, 0) AS rezervovano,
       coalesce(p.kusy, 0) - coalesce(r.kusy, 0) AS volne,
       coalesce(ks.min_zasoba, 0) AS min_zasoba, ks.umisteni, coalesce(o.kusy, 0) AS objednano,
       CASE WHEN coalesce(p.kusy, 0) > 0 THEN p.hodnota / p.kusy END AS prumer,
       CASE WHEN coalesce(p.kusy, 0) > 0 THEN p.hodnota_czk / p.kusy END AS prumer_czk,
       coalesce(p.hodnota, 0) AS hodnota, coalesce(p.hodnota_czk, 0) AS hodnota_czk
FROM skladova_karta k CROSS JOIN sklad s
LEFT JOIN karta_sklad ks ON ks.karta_id = k.id AND ks.sklad_id = s.id
LEFT JOIN (SELECT karta_id, sklad_id, sum(kusy) AS kusy, sum(kusy * cena_ks) AS hodnota,
                  sum(kusy * cena_ks_czk) AS hodnota_czk FROM pohyb GROUP BY karta_id, sklad_id) p
       ON p.karta_id = k.id AND p.sklad_id = s.id
LEFT JOIN (SELECT karta_id, sklad_id, sum(kusy - vydano) AS kusy FROM rezervace WHERE stav = 'aktivni'
           GROUP BY karta_id, sklad_id) r ON r.karta_id = k.id AND r.sklad_id = s.id
LEFT JOIN (SELECT op.karta_id, o.sklad_id, sum(greatest(op.kusy - op.prijato_kusy, 0)) AS kusy
           FROM objednavka_polozka op JOIN objednavka o ON o.id = op.objednavka_id
           WHERE o.stav IN ('navrh', 'odeslana', 'potvrzena', 'castecne') GROUP BY op.karta_id, o.sklad_id) o
       ON o.karta_id = k.id AND o.sklad_id = s.id
WHERE s.aktivni
"""


def stav(conn, kid, sid=None):
    """Stav karty po skladech (nebo v jednom skladu)."""
    rows = conn.execute(_STAV_SQL + " AND k.id = %s" + (" AND s.id = %s" if sid else "") + " ORDER BY s.poradi",
                        (kid, sid) if sid else (kid,)).fetchall()
    return rows[0] if sid else rows


def seznam(conn, q="", druh="", sklad_id=None, pod_minimem=False, jen_aktivni=True, sklad_ids=None, kos=False):
    """Karty se stavem: jeden řádek na kartu, stavy skladů ve slovníku po id skladu."""
    podminky, arg = ["k.skladova", "k.smazano IS NOT NULL" if kos else "k.smazano IS NULL"], []
    if jen_aktivni and not kos:
        podminky.append("k.aktivni")
    if q:
        podminky.append("(k.kod ILIKE %s OR k.nazev ILIKE %s OR k.dodavatel ILIKE %s OR k.material_id ILIKE %s)")
        arg += [f"%{q}%"] * 4
    if druh:
        podminky.append("k.druh = %s")
        arg.append(druh)
    karty = conn.execute("SELECT * FROM skladova_karta k" + (" WHERE " + " AND ".join(podminky) if podminky else "")
                         + " ORDER BY k.druh, k.kod", arg).fetchall()
    if not karty:
        return []
    stavy = {}
    for r in conn.execute(_STAV_SQL + " AND k.id = ANY(%s)", ([k["id"] for k in karty],)):
        stavy.setdefault(r["karta_id"], {})[r["sklad_id"]] = r
    vysledek = []
    for k in karty:
        s = stavy.get(k["id"], {})
        if sklad_ids is not None:
            s = {sid: x for sid, x in s.items() if sid in sklad_ids}
        pod = [x for x in s.values() if x["min_zasoba"] and x["volne"] < x["min_zasoba"]]
        if sklad_id and pod_minimem:
            pod = [x for x in pod if x["sklad_id"] == sklad_id]
        if pod_minimem and not pod:
            continue
        vysledek.append({**k, "stavy": s, "pod_minimem": bool(pod)})
    return vysledek


# --- obrázek produktu

OBRAZEK_MAX = 10 * 1024 * 1024


def uloz_obrazek(conn, kdo, kid, obsah, mime=""):
    """Obrázek produktu ke kartě: zmenší se na nejvýš 1600 px (JPEG, s průhledností PNG)."""
    karta(conn, kid)
    if not obsah:
        return
    if len(obsah) > OBRAZEK_MAX:
        raise HTTPException(status_code=400, detail="Obrázek je větší než 10 MB.")
    import io

    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        img = Image.open(io.BytesIO(obsah))
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="Soubor není obrázek (JPEG, PNG, WebP).")
    img.thumbnail((1600, 1600))
    vystup = io.BytesIO()
    if img.mode in ("RGBA", "LA", "P") and "transparency" in img.info or img.mode in ("RGBA", "LA"):
        img.save(vystup, "PNG", optimize=False)
        mime = "image/png"
    else:
        img.convert("RGB").save(vystup, "JPEG", quality=85)
        mime = "image/jpeg"
    conn.execute("INSERT INTO karta_obrazek (karta_id, mime, data, kdo) VALUES (%s, %s, %s, %s) "
                 "ON CONFLICT (karta_id) DO UPDATE SET mime = EXCLUDED.mime, data = EXCLUDED.data, kdo = EXCLUDED.kdo, "
                 "zmeneno = now()", (kid, mime, vystup.getvalue(), kdo))
    audit.zapis(conn, kdo, "skladova_karta", karta(conn, kid)["kod"], "zmena", None, {"obrazek": mime})


def smaz_obrazek(conn, kdo, kid):
    if conn.execute("DELETE FROM karta_obrazek WHERE karta_id = %s", (kid,)).rowcount:
        audit.zapis(conn, kdo, "skladova_karta", karta(conn, kid)["kod"], "zmena", {"obrazek": True}, {"obrazek": None})


def obrazek(conn, kid):
    return conn.execute("SELECT mime, data, zmeneno FROM karta_obrazek WHERE karta_id = %s", (kid,)).fetchone()


def ma_obrazek(conn, kid):
    r = conn.execute("SELECT extract(epoch FROM zmeneno)::bigint AS v FROM karta_obrazek WHERE karta_id = %s",
                     (kid,)).fetchone()
    return r["v"] if r else None


# --- pohyby

def _vloz(conn, kdo, kid, sid, druh, kusy, cena_ks, mena, kurz_, den, **dalsi):
    cena_ks = _zaokr(cena_ks)
    sloupce = {"karta_id": kid, "sklad_id": sid, "druh": druh, "kusy": _zaokr(kusy, "0.001"), "cena_ks": cena_ks,
               "mena": mena, "kurz": kurz_, "cena_ks_czk": _zaokr(cena_ks * kurz_), "datum": den, "kdo": kdo,
               **{k: v for k, v in dalsi.items() if v is not None}}
    return conn.execute(f"INSERT INTO pohyb ({', '.join(sloupce)}) VALUES ({', '.join(['%s'] * len(sloupce))}) "
                        "RETURNING *", list(sloupce.values())).fetchone()


def _zamek(conn, kid, sid):
    """Pohyby jedné karty v jednom skladu jdou za sebou (souběžný výdej nesmí jít pod nulu)."""
    if not karta(conn, kid)["skladova"]:
        raise HTTPException(status_code=409, detail="Neskladová položka (služba) nemá skladové pohyby.")
    conn.execute("SELECT pg_advisory_xact_lock(4711_0004, %s)", (kid * 100 + sid,))


def prijem(conn, kdo, kid, sid, mnozstvi, jednotka="mj", ks_na_mj=None, cena=None, cena_za="mj", den=None,
           dodavatel="", doklad="", kurz_rucne=None, druh="prijem", poznamka="", objednavka_polozka_id=None):
    """Příjem (nebo počáteční stav): množství v nákupních jednotkách nebo v kusech → kusy, cena → cena za kus."""
    k, s = karta(conn, kid), sklad(conn, sid)
    if druh not in ("prijem", "pocatek"):
        raise HTTPException(status_code=400, detail="Neplatný druh příjmu.")
    if mnozstvi is None or mnozstvi <= 0:
        raise HTTPException(status_code=400, detail="Zadejte přijaté množství.")
    prevod = ks_na_mj if ks_na_mj else k["ks_na_mj"]
    if jednotka == "mj":
        kusy, nakup = mnozstvi * prevod, mnozstvi
    else:
        kusy, nakup = mnozstvi, None
    cena = cena or NULA
    cena_ks = cena / prevod if cena_za == "mj" else cena
    den = den or dt.date.today()
    _zamek(conn, kid, sid)
    kz = kurz(conn, den, s["mena"], kurz_rucne)
    p = _vloz(conn, kdo, kid, sid, druh, kusy, cena_ks, s["mena"], kz, den, nakupni_mnozstvi=nakup,
              nakupni_mj=k["nakupni_mj"] if nakup is not None else None, ks_na_mj=prevod if nakup is not None else None,
              dodavatel=dodavatel or k["dodavatel"], doklad=doklad, poznamka=poznamka,
              objednavka_polozka_id=objednavka_polozka_id)
    audit.zapis(conn, kdo, "pohyb", p["id"], "zalozeni", None,
                {"karta": k["kod"], "sklad": s["kod"], "druh": druh, "kusy": float(p["kusy"]),
                 "cena_ks": float(p["cena_ks"]), "mena": s["mena"], "kurz": float(kz)})
    return p


def _rezervovano_jinym(conn, kid, sid, zakazka_id):
    r = conn.execute("SELECT coalesce(sum(kusy - vydano), 0) AS n FROM rezervace WHERE karta_id = %s AND "
                     "sklad_id = %s AND stav = 'aktivni' AND zakazka_id IS DISTINCT FROM %s",
                     (kid, sid, zakazka_id)).fetchone()
    return r["n"]


def vydej(conn, kdo, kid, sid, kusy, zakazka_id=None, rezervace_id=None, den=None, poznamka=""):
    """Výdej kusů (do zakázky) v průměrné nákupní ceně. Nesmí sáhnout na rezervace jiných zakázek."""
    k, s = karta(conn, kid), sklad(conn, sid)
    if kusy is None or kusy <= 0:
        raise HTTPException(status_code=400, detail="Zadejte vydávané kusy.")
    _zamek(conn, kid, sid)
    st = stav(conn, kid, sid)
    k_dispozici = st["fyzicky"] - _rezervovano_jinym(conn, kid, sid, zakazka_id)
    if kusy > k_dispozici:
        raise HTTPException(status_code=409, detail=f"{k['kod']} ve skladu {s['nazev']}: k výdeji je jen "
                                                    f"{_fmt(k_dispozici)} ks (stav {_fmt(st['fyzicky'])}, "
                                                    "zbytek je rezervovaný pro jiné zakázky).")
    cena = st["prumer"] or NULA
    kz = (st["prumer_czk"] / st["prumer"]) if st["prumer"] else Decimal(1)
    p = _vloz(conn, kdo, kid, sid, "vydej", -kusy, cena, s["mena"], _zaokr(kz), den or dt.date.today(),
              zakazka_id=zakazka_id, rezervace_id=rezervace_id, poznamka=poznamka)
    if zakazka_id:
        _cerpej_rezervace(conn, zakazka_id, kid, sid, kusy, rezervace_id)
    audit.zapis(conn, kdo, "pohyb", p["id"], "zalozeni", None,
                {"karta": k["kod"], "sklad": s["kod"], "druh": "vydej", "kusy": float(p["kusy"]),
                 "zakazka_id": zakazka_id})
    return p


def _cerpej_rezervace(conn, zakazka_id, kid, sid, kusy, rezervace_id=None):
    """Vydané kusy odečte z rezervací zakázky (nejdřív z určené, pak od nejstarší)."""
    zbyva = kusy
    rez = conn.execute("SELECT * FROM rezervace WHERE zakazka_id = %s AND karta_id = %s AND sklad_id = %s AND "
                       "stav = 'aktivni' ORDER BY (id = %s) DESC, id FOR UPDATE",
                       (zakazka_id, kid, sid, rezervace_id or 0)).fetchall()
    for r in rez:
        if zbyva <= 0:
            break
        cast = min(zbyva, r["kusy"] - r["vydano"])
        vydano = r["vydano"] + cast
        conn.execute("UPDATE rezervace SET vydano = %s, stav = %s WHERE id = %s",
                     (vydano, "vydano" if vydano >= r["kusy"] else "aktivni", r["id"]))
        zbyva -= cast


def prevod(conn, kdo, kid, z_sid, do_sid, kusy, den=None, kurz_rucne=None, poznamka=""):
    """Převod mezi sklady v průměrné nákupní ceně; mezi Kč a EUR přes kurz ČNB ke dni převodu."""
    if z_sid == do_sid:
        raise HTTPException(status_code=400, detail="Vyberte jiný cílový sklad.")
    k, zs, ds = karta(conn, kid), sklad(conn, z_sid), sklad(conn, do_sid)
    if kusy is None or kusy <= 0:
        raise HTTPException(status_code=400, detail="Zadejte převáděné kusy.")
    den = den or dt.date.today()
    _zamek(conn, kid, z_sid)
    _zamek(conn, kid, do_sid)
    st = stav(conn, kid, z_sid)
    if kusy > st["volne"]:
        raise HTTPException(status_code=409, detail=f"Ve skladu {zs['nazev']} je volných jen {_fmt(st['volne'])} ks.")
    cena_czk = st["prumer_czk"] or NULA
    ven = _vloz(conn, kdo, kid, z_sid, "prevod", -kusy, st["prumer"] or NULA, zs["mena"],
                _zaokr(cena_czk / st["prumer"]) if st["prumer"] else Decimal(1), den, poznamka=poznamka)
    kz = kurz(conn, den, ds["mena"], kurz_rucne if ds["mena"] != "CZK" else None)
    dovnitr = _vloz(conn, kdo, kid, do_sid, "prevod", kusy, cena_czk / kz, ds["mena"], kz, den, prevod_id=ven["id"],
                    poznamka=poznamka)
    conn.execute("UPDATE pohyb SET prevod_id = %s WHERE id = %s", (dovnitr["id"], ven["id"]))
    audit.zapis(conn, kdo, "pohyb", ven["id"], "zalozeni", None,
                {"karta": k["kod"], "z": zs["kod"], "do": ds["kod"], "kusy": float(kusy)})
    return ven, dovnitr


def inventura(conn, kdo, kid, sid, skutecne, cena_ks=None, den=None, poznamka=""):
    """Inventura: zapíše rozdíl mezi stavem v aplikaci a skutečností."""
    k, s = karta(conn, kid), sklad(conn, sid)
    if skutecne is None:
        raise HTTPException(status_code=400, detail="Zadejte skutečný počet kusů.")
    _zamek(conn, kid, sid)
    st = stav(conn, kid, sid)
    rozdil = skutecne - st["fyzicky"]
    if rozdil == 0:
        return None
    den = den or dt.date.today()
    cena = st["prumer"] if st["prumer"] else (cena_ks or NULA)
    kz = (st["prumer_czk"] / st["prumer"]) if st["prumer"] else kurz(conn, den, s["mena"])
    p = _vloz(conn, kdo, kid, sid, "inventura", rozdil, cena, s["mena"], _zaokr(kz), den,
              poznamka=poznamka or f"inventura: {_fmt(st['fyzicky'])} → {_fmt(skutecne)} ks")
    audit.zapis(conn, kdo, "pohyb", p["id"], "zalozeni", None,
                {"karta": k["kod"], "sklad": s["kod"], "druh": "inventura", "rozdil": float(rozdil)})
    return p


def pohyby(conn, kid=None, sid=None, zakazka_id=None, limit=300, sklad_ids=None):
    podminky, arg = [], []
    if sklad_ids is not None:
        podminky.append("p.sklad_id = ANY(%s)")
        arg.append(list(sklad_ids))
    for sloupec, hodnota in (("p.karta_id", kid), ("p.sklad_id", sid), ("p.zakazka_id", zakazka_id)):
        if hodnota:
            podminky.append(f"{sloupec} = %s")
            arg.append(hodnota)
    return conn.execute(
        "SELECT p.*, k.kod, k.nazev, s.nazev AS sklad_nazev, s.kod AS sklad_kod, z.cislo AS zakazka_cislo, "
        "coalesce(nullif(u.jmeno, ''), p.kdo) AS kdo_jmeno FROM pohyb p JOIN skladova_karta k ON k.id = p.karta_id "
        "JOIN sklad s ON s.id = p.sklad_id LEFT JOIN zakazka z ON z.id = p.zakazka_id "
        "LEFT JOIN uzivatel u ON u.email = p.kdo" + (" WHERE " + " AND ".join(podminky) if podminky else "") +
        " ORDER BY p.datum DESC, p.id DESC LIMIT %s", arg + [limit]).fetchall()


def _fmt(x):
    x = Decimal(x)
    return f"{x.normalize():f}".replace(".", ",") if x != x.to_integral() else f"{int(x)}"
