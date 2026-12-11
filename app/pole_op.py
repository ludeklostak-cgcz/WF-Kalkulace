"""Pole obchodního případu podle výrobku (dříve vlastní pole OP v Raynetu – zachované interní názvy KRO_…, PER_…,
protože z nich vychází logika textů nabídek) a položky nabídky ze schválené kalkulace."""
import re
import unicodedata

from .pole_vyrobku import POLE, SPOLECNE


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def hodnota_pole(typ, povolene, v):
    """Hodnota parametru (text z aplikace) → hodnota pole Raynetu, nebo None (prázdná / nepovolená)."""
    if v is None or str(v).strip() in ("", "-"):
        return None
    t = str(v).strip()
    if typ == "BOOLEAN":
        return t.lower() in ("1", "true", "ano", "a")
    if typ in ("BIG_DECIMAL", "MONETARY", "INTEGER", "PERCENT"):
        try:
            x = float(t.replace(",", ".").replace(" ", "").replace(" ", ""))
        except ValueError:
            return None
        return int(x) if x.is_integer() else round(x, 4)
    if typ == "DATE":
        m = re.match(r"(\d{4}-\d{2}-\d{2})", t)
        return m.group(1) if m else None
    if typ == "ENUMERATION":
        if not povolene:
            return t
        if t in ("1", "0") and {"Ano", "Ne"} <= set(povolene):
            return "Ano" if t == "1" else "Ne"
        for p in povolene:
            if p.lower() == t.lower():
                return p
        n = _norm(t)
        shoda = [p for p in povolene if _norm(p) == n] or \
                [p for p in povolene if len(n) >= 6 and (_norm(p).startswith(n[:14]) or n.startswith(_norm(p)[:14]))]
        return shoda[0] if len(shoda) == 1 else None
    return t[:4000] if typ == "TEXT" else t[:250]


def _psc(text):
    m = re.search(r"\b(\d{3})\s?(\d{2})\b", text or "")
    return m.group(1) + m.group(2) if m else None


def vlastni_pole(p, k, parametry, prijem_odpoved=None, ai_poznamka="", zaklad_url=""):
    """customFields OP: parametry výrobku + společná pole (poptávka, kontakt, cena, verze, kontrola)."""
    produkt = p["produkt"]
    pole, preskoceno = {}, []
    for klic, (nazev, typ, povolene) in POLE.get(produkt, {}).items():
        v = parametry.get(klic)
        x = hodnota_pole(typ, povolene, v)
        if x is None:
            if v not in (None, "", "-"):
                preskoceno.append(f"{klic}={v}")
            continue
        pole[nazev] = x
    o = prijem_odpoved
    radky = [r for r in k["vysledek"]["nabidka"] if r.get("zahrnout") and r.get("cena")]
    def ma(text):
        return "Ano" if any(text in (r.get("nazev") or "").lower() for r in radky) else "Ne"
    spolecne = {
        "POPTAVKA_ID": p["cislo"],
        "DATUM_POPTAVKY": p["vytvoreno"].date().isoformat() if p.get("vytvoreno") else None,
        "ZNALOST_PARAMETRU": o.hodnota("Znáte technické parametry své poptávky?") if o else None,
        "ZPUSOB_KONTAKTU": (o.hodnota("Jak se máme spojit?") if o else None) or parametry.get("kontakt"),
        "TERMIN_KONTAKTU": o.hodnota("Preferovaný termín kontaktu / zaměření") if o else None,
        "DOBA_KONTAKTU": o.hodnota("Preferovaná doba") if o else None,
        "TERMIN_DODANI": o.hodnota("Předběžný termín dodání") if o else None,
        "PSC_REALIZACE": _psc(p.get("misto")),
        "POPIS_KLIENTA": p.get("popis"),
        "ZDROJ_UDAJU": "Poptávka",
        "PREPOCITAT": "Ne",
        "VERZE_KALKULACE": k["verze"],
        "KALKULACE_ODKAZ": f"{zaklad_url.rstrip('/')}/poptavky/{p['cislo']}/kalkulace/{k['verze']}" if zaklad_url else None,
        "CENA_BEZ_DPH": float(k["cena"]),
        "KONTROLA_NUTNA": "Ano" if (k.get("kontrola") or "").strip() else "Ne",
        "DUVOD_KONTROLY": k.get("kontrola") or None,
        "AI_POZNAMKA": ai_poznamka or None,
        "DOPRAVA_KM": parametry.get("vzdalenost_km") or p.get("vzdalenost_km"),
        "ZAMERENI": ma("zaměření"),
        "PROJEKT_VYROBA": ma("projekt"),
    }
    for vyznam, v in spolecne.items():
        definice = SPOLECNE.get(produkt, {}).get(vyznam)
        if not definice:
            continue
        nazev, typ, povolene = definice
        x = hodnota_pole(typ, povolene, v)
        if x is not None:
            pole[nazev] = x
    return pole, preskoceno


def polozky(k):
    """Řádky nabídky schválené verze → položky OP."""
    sazba = float(k["vysledek"]["vystup"].get("dph_sazba") or 21)
    return [{"name": (r.get("nazev") or "")[:250], "description": (r.get("popis") or "")[:4000],
             "count": float(r.get("mnozstvi") or 1), "unit": r.get("mj") or "kpl",
             "price": float(r["cena_jedn"] if r.get("cena_jedn") is not None else r["cena"]),
             "taxRate": sazba, "discountPercent": 0}
            for r in k["vysledek"]["nabidka"] if r.get("zahrnout") and float(r.get("cena") or 0) > 0]


def rozdel_adresu(adresa):
    """„Ulice 1, 123 45 Město“ → (ulice, psč, město)."""
    adresa = (adresa or "").strip()
    m = re.search(r"(\d{3})\s?(\d{2})\s+([^,]+)", adresa)
    if not m:
        return adresa, "", ""
    ulice = adresa[:m.start()].strip(" ,")
    return ulice, m.group(1) + " " + m.group(2), m.group(3).strip()


def vystup_sloupce(vystup):
    """Výstup kalkulace ve tvaru odpovědi Google Sheets values:batchGet (majorDimension COLUMNS):
    sloupec klíčů, popisů a hodnot – scénáře Nabídka ho čtou stejně jako dřív list Výstup matice."""
    klice, popisy, hodnoty = [], [], []
    for k, v in vystup.items():
        if isinstance(v, (dict, list)):
            continue
        if isinstance(v, bool):
            v = 1 if v else 0
        klice.append(k)
        popisy.append(k)
        hodnoty.append("" if v is None else v)
    return {"valueRanges": [{"range": "Výstup!A5:C", "majorDimension": "COLUMNS", "values": [klice, popisy, hodnoty]}]}
