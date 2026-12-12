"""Společné části enginů pergoly a carportu (a dalších výrobků se stejnou kalkulační maticí).

Matice pergoly a carportu mají stejný list Kalkulace (řádek = množství × (1 + prořez) × jedn. cena, mezisoučet
sekce × koeficient zisku, minimální zisk malých zakázek podle půdorysu) a stejný list Nabídka (položky = řádky
nebo sekce, zaokrouhlené nahoru). Liší se jen řádky, sekce a texty – ty dodává modul výrobku.
"""
from .excel import n, roundup
from .krov import Data  # noqa: F401  (stejné chování vyhledávání v ceníku a pracnosti jako v maticích)


def je(v):
    return v is not None and v != ""


def vypnute_radky(korekce):
    return {kod for kod, k in (korekce or {}).items() if k.get("vypnuto")}


class Radky:
    """Sestavení automatických řádků listu Kalkulace (kód, sekce, název, ceník ID, množství, MJ, prořez, cena)."""

    def __init__(self, d):
        self.d = d
        self.radky = []

    def cenik(self, kod, sekce, nazev, cid, mnozstvi, prorez=0.0):
        d = self.d
        self.radky.append((kod, sekce, nazev, cid, mnozstvi, d.mj(cid), prorez, d.cena(cid)))

    def volba(self, kod, sekce, nazev, klic, mnozstvi, prorez=0.0):
        """Materiál podle volby klienta (Ceník – sloupec Klíč volby); nenalezen = „chybí“ (jen když je množství)."""
        d = self.d
        cid = d.id_podle_volby(klic)
        if cid is None:
            self.radky.append((kod, sekce, nazev, "chybí" if mnozstvi != 0 else "–", mnozstvi, "", prorez, 0.0))
        else:
            self.radky.append((kod, sekce, nazev, cid, mnozstvi, d.mj(cid), prorez, d.cena(cid)))

    def prace(self, kod, sekce, nazev, mnozstvi, mj, cena):
        self.radky.append((kod, sekce, nazev, None, mnozstvi, mj, 0.0, cena))


def kalkulace(radky, d, sekce_def, bez_navyseni, plocha_mz, korekce=None, koeficienty=None):
    """List Kalkulace: řádky s ručními korekcemi, mezisoučty sekcí, souhrn a minimální zisk malé zakázky."""
    korekce = korekce or {}
    koeficienty = koeficienty or {}
    polozky = []
    zaporne = []
    for kod, sekce, nazev, cid, mnoz, mj, prorez, cena in radky:
        if isinstance(mnoz, (int, float)) and mnoz < -1e-9:    # nesmyslné vstupy → nikdy záporné množství
            zaporne.append(kod)
            mnoz = 0.0
        k = korekce.get(kod, {})
        cid_pouzite = k.get("cenik_id") if je(k.get("cenik_id")) else cid
        cena_auto, mj_auto = cena, mj
        if je(k.get("cenik_id")) and k["cenik_id"] != cid:
            cena_auto, mj_auto = d.cena(k["cenik_id"]), d.mj(k["cenik_id"])
        m_rucne = n(k["mnozstvi"]) if je(k.get("mnozstvi")) else None
        c_rucne = n(k["cena"]) if je(k.get("cena")) else None
        prorez_pouzity = n(k["prorez"]) if je(k.get("prorez")) else prorez
        mnozstvi = m_rucne if m_rucne is not None else mnoz
        jedn = c_rucne if c_rucne is not None else cena_auto
        zahrnout = not k.get("vypnuto")
        polozky.append({
            "kod": kod, "sekce": sekce, "nazev": k.get("nazev") or nazev, "nazev_auto": nazev,
            "cenik_id": cid_pouzite, "mj": k.get("mj") or mj_auto,
            "mnozstvi_auto": mnoz, "mnozstvi_rucne": m_rucne, "mnozstvi": mnozstvi,
            "prorez": prorez_pouzity, "prorez_auto": prorez,
            "cena_auto": cena_auto, "cena_rucne": c_rucne, "cena": jedn,
            "naklad": mnozstvi * (1 + prorez_pouzity) * jedn if zahrnout else 0.0, "zahrnout": zahrnout,
            "duvod": k.get("duvod", ""), "rucne": bool(k),
        })
    sekce = {}
    for pismeno, nazev, klic, vychozi in sekce_def:
        naklad = sum(r["naklad"] for r in polozky if r["sekce"] == pismeno)
        koef_auto = d.p(klic, vychozi)
        koef = n(koeficienty[pismeno]) if je(koeficienty.get(pismeno)) else koef_auto
        sekce[pismeno] = {"nazev": nazev, "naklad": naklad, "koef_auto": koef_auto, "koef": koef,
                          "cena": naklad * koef}
    naklady = sum(s["naklad"] for s in sekce.values())
    cena = sum(s["cena"] for s in sekce.values())

    p = d.p
    naklady_bez = sum(s["naklad"] for k, s in sekce.items() if k not in bez_navyseni)
    if plocha_mz is None:               # schodiště, dveře, nábytek: min. zisk podle nákladů vlastní výroby
        plocha_mz = naklady_bez
    if p("mz_zapnuto") != 1:
        min_zisk = 0.0
    elif plocha_mz <= p("mz_x1"):
        min_zisk = p("mz_y1")
    elif plocha_mz <= p("mz_x2"):
        min_zisk = p("mz_y1") + (plocha_mz - p("mz_x1")) * (p("mz_y2") - p("mz_y1")) / (p("mz_x2") - p("mz_x1"))
    elif plocha_mz <= p("mz_x3"):
        min_zisk = p("mz_y2") + (plocha_mz - p("mz_x2")) * (p("mz_y3") - p("mz_y2")) / (p("mz_x3") - p("mz_x2"))
    elif plocha_mz <= p("mz_x4"):
        min_zisk = p("mz_y3") + (plocha_mz - p("mz_x3")) * (p("mz_y4") - p("mz_y3")) / (p("mz_x4") - p("mz_x3"))
    else:
        min_zisk = p("mz_y4")
    cena_bez = sum(s["cena"] for k, s in sekce.items() if k not in bez_navyseni)
    cilova = max(cena_bez, naklady_bez * (1 + min_zisk))
    navyseni = cilova - cena_bez
    souhrn = {
        "naklady": naklady, "cena": cena, "zisk": cena - naklady,
        "zisk_pct": (cena - naklady) / cena if cena else 0.0, "prumerny_koef": cena / naklady if naklady else 0.0,
        "plocha_st": plocha_mz, "min_zisk": min_zisk, "naklady_bez": naklady_bez, "cena_bez": cena_bez,
        "zisk_bez": cena_bez / naklady_bez - 1 if naklady_bez else 0.0, "cilova_cena": cilova,
        "navyseni": navyseni, "koef_navyseni": 1 + navyseni / cena_bez if cena_bez > 0 else 1.0,
        "chybi_ceny": sum(1 for r in polozky if r["cenik_id"] == "chybí"),
        "zaporne": zaporne,
    }
    return polozky, sekce, souhrn


def nabidka(definice, popisy, polozky, sekce, souhrn, d, korekce=None, nazvy=None):
    """List Nabídka. definice = [(číslo, název, (druh, zdroj), násobit navýšením)]."""
    korekce = korekce or {}
    nazvy = nazvy or {}
    zaokr = d.p("zaokrouhleni") or 1
    radek_cena = {r["kod"]: r["naklad"] * sekce[r["sekce"]]["koef"] for r in polozky}
    vysledek = []
    for cislo, nazev, (druh, zdroj), navysit in definice:
        if druh == "radek":
            zaklad = sum(radek_cena.get(k, 0.0) for k in zdroj)
        elif druh == "vazene":           # podíly sekcí (akustika: stěna / strop / zavěšené lamely)
            zaklad = sum(sekce[s]["cena"] * vaha * (souhrn["koef_navyseni"] if nav else 1)
                         for s, vaha, nav in zdroj if s in sekce)
            zdroj = list(dict.fromkeys(s for s, vaha, nav in zdroj if vaha))
        else:
            zaklad = sum(sekce[s]["cena"] for s in zdroj if s in sekce)
        if druh == "vazene":
            pass
        elif navysit is True:
            zaklad *= souhrn["koef_navyseni"]
        elif navysit:                    # jen vybrané sekce se násobí navýšením (např. subdodávky ne)
            zaklad = sum(sekce[s]["cena"] * (souhrn["koef_navyseni"] if s in navysit else 1)
                         for s in zdroj if s in sekce)
        cena = roundup(zaklad / zaokr) * zaokr
        k = korekce.get(cislo, {})
        zahrnout = cena > 0 if k.get("zahrnout") in (None, "") else bool(k["zahrnout"])
        popis, zastaraly = popisy[cislo], None
        if k.get("popis"):
            if k.get("popis_zaklad") is not None and k["popis_zaklad"] != popisy[cislo]:
                zastaraly = k["popis"]           # obsah položky se změnil → platí nový automatický text
            else:
                popis = k["popis"]
        nazev_auto = nazvy.get(cislo) or nazev
        vysledek.append({"cislo": cislo, "nazev": k.get("nazev") or nazev_auto, "nazev_auto": nazev_auto, "popis": popis,
                         "popis_auto": popisy[cislo], "popis_zastaraly": zastaraly, "mnozstvi": 1, "mj": "kpl",
                         "cena": cena, "zahrnout": zahrnout, "zdroj": "+".join(zdroj), "rucne": bool(k)})
    return vysledek


def vycet(casti):
    """Skládaný výčet „, a, b“ → „A, b“ (UPPER(LEFT(MID(s;3;…);1)) & MID(MID(s;3;…);2;…))."""
    s = "".join(casti)
    if len(s) < 3:
        return ""
    t = s[2:]
    return t[:1].upper() + t[1:]


def osob_navrh(pudorys, d):
    """Doporučená četa podle půdorysu (dřívější automatika ve Vstupech) – jen jako návrh pro technika."""
    return d.p("osob_velke", 3) if pudorys > d.p("osob_prah", 20) else d.p("osob_male", 2)


def dph_sazba(montaz, d):
    return d.p("dph_snizena", 12) if montaz else d.p("dph_zakladni", 21)
