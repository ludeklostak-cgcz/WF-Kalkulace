"""PDF „Ekonomické zhodnocení“ poptávky – interní souhrn financí, nákladů, práce a materiálu (není pro klienta).

Vstupem je uložená verze kalkulace (výsledek enginu) a ceník materiálu ve verzi, se kterou se počítalo.
Výpis materiálu je orientační podklad (množství z kalkulace vč. prořezu); závazný kusovník, objednávky
a zadání do výroby patří do etapy 3 (plánování výroby).
"""
import datetime as dt
import io
import math
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .formaty import cislo
from .nabidka_pdf import (DREVO, DREVO_SVETLE, LINKA, PODKLAD, SEDA, TEXT, _datum, _p, _pisma, _platne_canvas,
                          _styly, kc)

TYRKYS = colors.HexColor("#12a19b")
CERVENA = colors.HexColor("#c62828")
PRUH = 24 * mm

# skupiny nákladů (barva v grafu struktury)
SKUPINY = [
    ("material", "Materiál", DREVO),
    ("prace", "Vlastní práce (výroba a montáž)", TYRKYS),
    ("sluzby", "Služby a subdodávky (projekt, jeřáb, lešení, odpad)", colors.HexColor("#7fa7cc")),
    ("doprava", "Doprava materiálu a cestovné čety", colors.HexColor("#9d9d9b")),
    ("ostatni", "Ostatní a vlastní položky", colors.HexColor("#c9d3dd")),
]
SEKCE_DOPRAVA = {"I", "L"}
SLUZBY_CENIK = ("SL-", "LS-", "AK-M")   # zaměření, projekty, likvidace, lešení / jeřáb, pronájem plošiny
SEKCE_VYROBA = {"E", "G"}           # krov, pergola, carport: práce v dílně; ostatní hodiny = montáž na stavbě
SEKCE_STAVBA = {"H", "M", "X"}      # ostatní výrobky: montáž, vedlejší práce a demontáž; ostatní hodiny = dílna


def v_dilne(r, produkt):
    if produkt in ("krov", "pergola", "carport"):
        return r["sekce"] in SEKCE_VYROBA
    return r["sekce"] not in SEKCE_STAVBA


def skupina(r):
    """Do které skupiny nákladů patří řádek kalkulace."""
    if r["sekce"] in SEKCE_DOPRAVA:
        return "doprava"
    cid = r.get("cenik_id")
    if not cid or cid in ("chybí", "–"):
        if r.get("mj") == "h":
            return "prace"
        return "ostatni"
    if r["sekce"] == "P" or str(cid).startswith(SLUZBY_CENIK):
        return "sluzby"
    return "material"


def _mn(x, des=2):
    """Množství: celé číslo bez desetin, jinak nejvýš `des` desetinná místa."""
    x = float(x or 0)
    if abs(x - round(x)) < 1e-9:
        return cislo(round(x), 0)
    return cislo(round(x, des), des).rstrip("0").rstrip(",")


def _pct(x):
    return f"{cislo(round(100 * float(x), 1), 1)} %"


def _graf_struktury(podily, sirka):
    """Vodorovný skládaný pruh struktury nákladů."""
    vyska = 9 * mm
    d = Drawing(sirka, vyska)
    celkem = sum(h for _, _, _, h in podily) or 1
    x = 0
    for _, _, barva, hodnota in podily:
        w = sirka * hodnota / celkem
        if w <= 0:
            continue
        d.add(Rect(x, 0, w, vyska, fillColor=barva, strokeColor=colors.white, strokeWidth=1))
        if w > 16 * mm:
            d.add(String(x + w / 2, vyska / 2 - 3, _pct(hodnota / celkem), fontName="DejaVu-Bold", fontSize=7.5,
                         fillColor=colors.white, textAnchor="middle"))
        x += w
    return d


def _tabulka(radky, sirky, hlavicka=True, soucet=False, styl_navic=()):
    t = Table(radky, colWidths=sirky, repeatRows=1 if hlavicka else 0)
    styl = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LINEBELOW", (0, 0), (-1, -1), 0.3, LINKA)]
    if hlavicka:
        styl += [("BACKGROUND", (0, 0), (-1, 0), DREVO_SVETLE), ("LINEBELOW", (0, 0), (-1, 0), 0.8, DREVO)]
    if soucet:
        styl += [("LINEABOVE", (0, -1), (-1, -1), 0.8, DREVO), ("BACKGROUND", (0, -1), (-1, -1), PODKLAD)]
    t.setStyle(TableStyle(styl + list(styl_navic)))
    return t


def vytvor(p, z, k, verze_vse, material, firma, produkt_nazev, jmena, logo=None, vidi_b2b=False, sekce_nazvy=None):
    """Vrátí bajty PDF. material = {ID: řádek ceníku ve verzi kalkulace}; verze_vse = seznam verzí poptávky."""
    _pisma()
    s = _styly()
    s["h"] = ParagraphStyle("h", parent=s["popisek"], fontName="DejaVu-Bold", textColor=SEDA)
    s["hv"] = ParagraphStyle("hv", parent=s["h"], alignment=TA_RIGHT)
    s["b"] = ParagraphStyle("b", parent=s["maly"], textColor=TEXT)
    s["bv"] = ParagraphStyle("bv", parent=s["b"], alignment=TA_RIGHT)
    s["bt"] = ParagraphStyle("bt", parent=s["b"], fontName="DejaVu-Bold")
    s["btv"] = ParagraphStyle("btv", parent=s["bt"], alignment=TA_RIGHT)
    s["kpi"] = ParagraphStyle("kpi", parent=s["tucny"], fontSize=13, leading=16, textColor=DREVO)
    s["kpi_cerv"] = ParagraphStyle("kpi_cerv", parent=s["kpi"], textColor=CERVENA)
    s["oddil"] = ParagraphStyle("oddil", parent=s["nadpis"], fontSize=11, spaceBefore=2, spaceAfter=4)
    s["upoz"] = ParagraphStyle("upoz", parent=s["maly"], textColor=CERVENA)

    v = k["vysledek"]
    vy, souhrn = v["vystup"], v["souhrn"]
    polozky = v.get("polozky") or []
    sekce = v.get("sekce") or {}
    from .engine import produkty
    poradi = [x for x in produkty.poradi_sekci(p["produkt"]) if x in sekce]
    sekce = {x: sekce[x] for x in poradi + [x for x in sekce if x not in poradi]}   # pořadí listu Kalkulace
    sirka = A4[0] - 30 * mm
    cena = float(vy["cena_bez_dph"])
    naklady = float(vy["porizovaci_naklady"])
    zisk = cena - naklady
    zisk_pct = zisk / cena if cena else 0.0
    dnes = dt.date.today()
    oznaceni = f"{p['kod_op'] or p['cislo']}-V{k['verze']}"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=PRUH + 6 * mm,
                            bottomMargin=18 * mm, title=f"Ekonomické zhodnocení {oznaceni}",
                            author=firma.get("nazev", ""))
    obsah = []

    # --- zakázka a kalkulace
    def bunka(popisek, hodnota):
        return [_p(popisek.upper(), s["popisek"]), _p(hodnota or "—", s["b"])]

    stav = {"koncept": "Koncept", "ke_kontrole": "Ke kontrole", "schvaleno": "Schváleno", "odeslano": "Odesláno",
            "prijato": "Přijato", "zamitnuto": "Zamítnuto"}.get(k["stav"], k["stav"])
    levy = [_p("ZAKÁZKA", s["popisek"]), Spacer(1, 1 * mm), _p(z["nazev"], s["tucny"]), _p(produkt_nazev, s["b"])]
    if p.get("misto"):
        levy.append(_p(f"Místo: {p['misto']}", s["b"]))
    if p.get("termin"):
        levy.append(_p(f"Termín: {p['termin']}", s["b"]))
    levy.append(_p(f"Obchodník: {jmena.get(p.get('obchodnik'), p.get('obchodnik') or '—')} · technik: "
                   f"{jmena.get(p.get('technik'), p.get('technik') or '—')}", s["maly"]))
    spocital = jmena.get(k["vytvoril"], k["vytvoril"])
    pravy = [_p("KALKULACE", s["popisek"]), Spacer(1, 1 * mm),
             _p(f"Verze V{k['verze']}" + (f" – {k['varianta']}" if k.get("varianta") else "") + f" · {stav}",
                s["tucny"]),
             _p(f"Ceník verze {k['cenik_verze'] or '—'} · přepočteno {_datum(k['prepocteno'])} ({spocital})", s["b"])]
    if k.get("schvalil"):
        pravy.append(_p(f"Schválil {jmena.get(k['schvalil'], k['schvalil'])} {_datum(k['schvaleno'])}", s["b"]))
    else:
        pravy.append(_p("Zatím neschváleno technikem", s["upoz"]))
    if p.get("kod_op"):
        pravy.append(_p(f"Obchodní případ {p['kod_op']}", s["maly"]))
    t = Table([[levy, "", pravy]], colWidths=[sirka * 0.49, sirka * 0.02, sirka * 0.49])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (0, 0), PODKLAD),
                           ("BACKGROUND", (2, 0), (2, 0), PODKLAD), ("LINEABOVE", (0, 0), (0, 0), 1.2, DREVO),
                           ("LINEABOVE", (2, 0), (2, 0), 1.2, DREVO), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 7),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 7)]))
    obsah += [t, Spacer(1, 5 * mm)]

    if vy.get("kontrola_nutna") and k["stav"] in ("koncept", "ke_kontrole"):
        obsah += [_p(f"Kontrola technikem: {vy.get('kontrola_duvod') or ''}", s["upoz"]), Spacer(1, 3 * mm)]

    # --- hlavní čísla
    def dlazdice(popisek, hodnota, pod, styl="kpi"):
        return [_p(popisek.upper(), s["popisek"]), _p(hodnota, s[styl]), _p(pod, s["maly"])]

    pudorys_vyrobku = vy.get("pudorys_m2")                     # pergola, carport: ceny na m² půdorysu
    karty = vy.get("karty") or []
    bez_plochy = pudorys_vyrobku is None and vy.get("plocha_strechy_m2") is None   # schodiště, dveře, nábytek …
    plocha = float((pudorys_vyrobku if pudorys_vyrobku is not None else vy.get("plocha_strechy_m2")) or 0)
    jednotka = "půdorysu" if pudorys_vyrobku is not None else "střechy"
    if bez_plochy:
        k0 = karty[0] if karty else {"nadpis": "Rozsah", "hodnota": "–", "pod": ""}
        dlazdice_plochy = dlazdice(k0["nadpis"], k0["hodnota"], k0.get("pod") or "")
    elif pudorys_vyrobku is not None:
        dlazdice_plochy = dlazdice("Půdorys", f"{_mn(plocha, 1)} m²",
                                   f"střecha {_mn(vy.get('plocha_strechy_m2'), 1)} m²"
                                   + (f" · {_mn(vy.get('pocet_sloupu'))} sloupů" if vy.get("pocet_sloupu") else ""))
    else:
        dlazdice_plochy = dlazdice("Střecha", f"{_mn(plocha, 1)} m²",
                                   f"půdorys {_mn(vy.get('pudorys_strechy_m2'), 1)} m²"
                                   + (f" · {vy['casti_strechy']} části" if (vy.get("casti_strechy") or 1) > 1 else ""))
    kpi = [[dlazdice("Cena bez DPH", kc(cena), f"{kc(cena / plocha)}/m² {jednotka}" if plocha else ""),
            dlazdice("Pořizovací náklady", kc(naklady), f"{kc(naklady / plocha)}/m²" if plocha else ""),
            dlazdice("Hrubý zisk", kc(zisk), f"marže {_pct(zisk_pct)} · přirážka "
                     f"{_pct(zisk / naklady) if naklady else '—'}", "kpi_cerv" if zisk_pct < 0.15 else "kpi"),
            dlazdice("Cena s DPH", kc(cena * (1 + float(vy.get('dph_sazba') or 21) / 100)),
                     f"DPH {cislo(float(vy.get('dph_sazba') or 21))} %")],
           [dlazdice_plochy,
            (dlazdice(karty[2]["nadpis"], karty[2]["hodnota"], karty[2].get("pod") or "") if bez_plochy and len(karty) > 2
             else dlazdice("Řezivo", f"{_mn(vy.get('reziva_m3'), 2)} m³", vy.get("konstrukce_vypocet") or "")),
            dlazdice("Montáž", f"{_mn(vy.get('montaz_dny'), 1)} dní",
                     f"{_mn(vy.get('montaznici'))}členná četa" if vy.get("montaznici") else "bez montáže na stavbě"),
            dlazdice("Průměrný koeficient", cislo(round(float(souhrn.get("prumerny_koef") or 0), 3), 3),
                     f"min. zisk malé zakázky {_pct(souhrn.get('min_zisk') or 0)}")]]
    t = Table(kpi, colWidths=[sirka / 4] * 4)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, LINKA),
                           ("INNERGRID", (0, 0), (-1, -1), 0.5, LINKA), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 7)]))
    obsah += [t, Spacer(1, 6 * mm)]

    # --- struktura nákladů
    soucty = {kl: 0.0 for kl, _, _ in SKUPINY}
    for r in polozky:
        soucty[skupina(r)] += float(r["naklad"] or 0)
    soucty["ostatni"] += float(souhrn.get("volne_naklad") or 0)        # vlastní položky mimo matici
    podily = [(kl, nazev, barva, soucty[kl]) for kl, nazev, barva in SKUPINY]
    radky = [[_p("Skupina nákladů", s["h"]), _p("Náklad", s["hv"]), _p("Podíl", s["hv"])]]
    for kl, nazev, barva, hodnota in podily:
        if hodnota <= 0:
            continue
        radky.append([Paragraph(f'<font color="{barva.hexval().replace("0x", "#")}">■</font> {escape(nazev)}',
                                s["b"]), _p(kc(hodnota), s["bv"]), _p(_pct(hodnota / naklady) if naklady else "—",
                                                                       s["bv"])])
    radky.append([_p("Pořizovací náklady celkem", s["bt"]), _p(kc(naklady), s["btv"]), _p("100 %", s["btv"])])
    blok = [_p("Struktura nákladů", s["oddil"]), _graf_struktury(podily, sirka), Spacer(1, 2.5 * mm),
            _tabulka(radky, [sirka - 60 * mm, 35 * mm, 25 * mm], soucet=True)]
    obsah += [KeepTogether(blok), Spacer(1, 6 * mm)]

    # --- sekce kalkulace: náklad × koeficient = cena
    radky = [[_p("Sekce kalkulace", s["h"]), _p("Náklad", s["hv"]), _p("Koef.", s["hv"]), _p("Cena", s["hv"]),
              _p("Zisk", s["hv"]), _p("Marže", s["hv"])]]
    for pismeno, sk in sekce.items():
        n_, c_ = float(sk["naklad"] or 0), float(sk["cena"] or 0)
        if n_ == 0 and c_ == 0:
            continue
        radky.append([_p(f"{pismeno} · {sk['nazev']}", s["b"]), _p(kc(n_), s["bv"]),
                      _p(cislo(round(float(sk['koef']), 3), 3), s["bv"]), _p(kc(c_), s["bv"]), _p(kc(c_ - n_), s["bv"]),
                      _p(_pct((c_ - n_) / c_) if c_ else "—", s["bv"])])
    vc, vn = float(souhrn.get("volne_cena") or 0), float(souhrn.get("volne_naklad") or 0)
    if vc or vn:
        radky.append([_p("Vlastní položky (mimo matici)", s["b"]), _p(kc(vn), s["bv"]),
                      _p(cislo(round(vc / vn, 3), 3) if vn else "—", s["bv"]), _p(kc(vc), s["bv"]), _p(kc(vc - vn), s["bv"]),
                      _p(_pct((vc - vn) / vc) if vc else "—", s["bv"])])
    rozdil = cena - float(souhrn.get("cena") or 0) - vc
    if abs(rozdil) >= 1:
        radky.append([_p("Navýšení malé zakázky, zaokrouhlení a ruční ceny v nabídce", s["b"]), _p("", s["bv"]),
                      _p("", s["bv"]), _p(kc(rozdil), s["bv"]), _p(kc(rozdil), s["bv"]), _p("", s["bv"])])
    radky.append([_p("Celkem", s["bt"]), _p(kc(naklady), s["btv"]),
                  _p(cislo(round(cena / naklady, 3), 3) if naklady else "—", s["btv"]), _p(kc(cena), s["btv"]),
                  _p(kc(zisk), s["btv"]), _p(_pct(zisk_pct), s["btv"])])
    obsah += [_p("Náklady a cena po sekcích", s["oddil"]),
              _tabulka(radky, [sirka - 120 * mm, 26 * mm, 16 * mm, 26 * mm, 26 * mm, 26 * mm], soucet=True),
              Spacer(1, 6 * mm)]

    # --- vlastní práce
    prace = [r for r in polozky if skupina(r) == "prace" and float(r["naklad"] or 0) > 0]
    if prace:
        radky = [[_p("Kód", s["h"]), _p("Práce", s["h"]), _p("Hodin", s["hv"]), _p("Sazba", s["hv"]),
                  _p("Náklad", s["hv"])]]
        h_vyroba = sum(float(r["mnozstvi"]) for r in prace if v_dilne(r, p["produkt"]))
        h_stavba = sum(float(r["mnozstvi"]) for r in prace if not v_dilne(r, p["produkt"]))
        for r in prace:
            radky.append([_p(r["kod"], s["b"]), _p(r["nazev"] + (" (dílna)" if v_dilne(r, p["produkt"]) else ""),
                                                   s["b"]),
                          _p(_mn(r["mnozstvi"], 1), s["bv"]), _p(kc(r["cena"]), s["bv"]), _p(kc(r["naklad"]), s["bv"])])
        radky.append([_p("", s["bt"]), _p("Celkem", s["bt"]), _p(_mn(h_vyroba + h_stavba, 1), s["btv"]),
                      _p("", s["btv"]), _p(kc(sum(float(r["naklad"]) for r in prace)), s["btv"])])
        poznamka = f"Výroba v dílně {_mn(h_vyroba, 1)} h · montáž na stavbě {_mn(h_stavba, 1)} h"
        if vy.get("montaznici") and vy.get("montaz_dny"):
            poznamka += f" ({_mn(vy['montaznici'])} montážníci × {_mn(vy['montaz_dny'], 1)} dní)"
        obsah += [_p("Vlastní práce", s["oddil"]),
                  _tabulka(radky, [14 * mm, sirka - 14 * mm - 78 * mm, 22 * mm, 26 * mm, 30 * mm], soucet=True),
                  Spacer(1, 1.5 * mm), _p(poznamka, s["maly"]), Spacer(1, 6 * mm)]

    # --- materiál – podklad pro objednávku
    mat = [r for r in polozky if skupina(r) == "material" and float(r["naklad"] or 0) > 0]
    if mat:
        radky = [[_p("Kód", s["h"]), _p("Materiál (ceník)", s["h"]), _p("Množství vč. prořezu", s["hv"]),
                  _p("Nákupní jednotky", s["hv"]), _p("Dodavatel", s["h"]), _p("Náklad", s["hv"])]]
        styl_navic = []
        b2b_nakup, b2b_puvodne = 0.0, 0.0
        for pismeno, sk in sekce.items():
            radky_sekce = [r for r in mat if r["sekce"] == pismeno]
            if not radky_sekce:
                continue
            i = len(radky)
            radky.append([_p((sekce_nazvy or {}).get(pismeno, sk["nazev"]).upper(), s["blok"]), "", "", "", "",
                          _p(kc(sum(float(r["naklad"]) for r in radky_sekce)), s["btv"])])
            styl_navic += [("SPAN", (0, i), (4, i)), ("BACKGROUND", (0, i), (-1, i), PODKLAD),
                           ("NOSPLIT", (0, i), (-1, i + 1))]
            for r in radky_sekce:
                c = material.get(r["cenik_id"]) or {}
                q = float(r["mnozstvi"]) * (1 + float(r.get("prorez") or 0))
                nazev = c.get("nazev") or r["nazev"]
                popis = f"{r['cenik_id']} · {r['nazev']}" if c.get("nazev") else r["cenik_id"]
                prorez = f" (prořez {_pct(r['prorez'])})" if float(r.get("prorez") or 0) else ""
                nj = ""
                try:
                    v_nj = float(c.get("mnozstvi_nj") or 0)
                    if c.get("nakupni_jednotka") and v_nj > 0 and c.get("nakupni_jednotka") != r["mj"]:
                        nj = f"{_mn(math.ceil(q / v_nj - 1e-9))} {c['nakupni_jednotka']}"
                except (TypeError, ValueError):
                    pass
                if vidi_b2b and c.get("b2b_cena_mj") is not None:
                    b2b_nakup += q * float(c["b2b_cena_mj"])
                    b2b_puvodne += float(r["naklad"])
                radky.append([_p(r["kod"], s["b"]), [_p(nazev, s["bt"]), _p(popis, s["popisek"])],
                              [_p(f"{_mn(q, 2)} {r['mj']}", s["bv"]), _p(prorez.strip(), ParagraphStyle(
                                  "pr", parent=s["popisek"], alignment=TA_RIGHT))] if prorez else
                              _p(f"{_mn(q, 2)} {r['mj']}", s["bv"]),
                              _p(nj, s["bv"]), _p(c.get("dodavatel") or "", s["popisek"]),
                              _p(kc(r["naklad"]), s["bv"])])
        celkem_mat = sum(float(r["naklad"]) for r in mat)
        radky.append([_p("", s["bt"]), _p("Materiál celkem", s["bt"]), "", "", "", _p(kc(celkem_mat), s["btv"])])
        obsah += [_p("Materiál – podklad pro objednávku", s["oddil"]),
                  _tabulka(radky, [13 * mm, sirka - 13 * mm - 112 * mm, 30 * mm, 24 * mm, 32 * mm, 26 * mm],
                           soucet=True, styl_navic=styl_navic),
                  Spacer(1, 1.5 * mm),
                  _p("Orientační výpis: množství z kalkulace včetně prořezu, nákupní jednotky zaokrouhlené nahoru. "
                     "Závazný kusovník dá výrobní projekt; objednávky a zadání do výroby budou v plánování výroby "
                     "(etapa 3).", s["maly"])]
        if vidi_b2b and b2b_puvodne:
            obsah.append(_p(f"B2B nákupní ceny (interní): u položek s B2B cenou náklad v kalkulaci "
                            f"{kc(b2b_puvodne)}, nákup za B2B {kc(b2b_nakup)} – rozdíl {kc(b2b_puvodne - b2b_nakup)}.",
                            s["maly"]))
        obsah.append(Spacer(1, 6 * mm))

    # --- služby, doprava, ostatní
    dalsi = [r for r in polozky if skupina(r) in ("sluzby", "doprava", "ostatni") and float(r["naklad"] or 0) > 0]
    if dalsi:
        radky = [[_p("Kód", s["h"]), _p("Položka", s["h"]), _p("Množství", s["hv"]), _p("Náklad", s["hv"])]]
        for r in dalsi:
            c = material.get(r.get("cenik_id")) or {}
            radky.append([_p(r["kod"], s["b"]), [_p(r["nazev"], s["b"])] + (
                [_p(f"{r['cenik_id']} · {c['nazev']}" + (f" · {c['dodavatel']}" if c.get("dodavatel") else ""),
                    s["popisek"])] if c.get("nazev") else []),
                _p(f"{_mn(r['mnozstvi'], 2)} {r['mj']}", s["bv"]), _p(kc(r["naklad"]), s["bv"])])
        radky.append([_p("", s["bt"]), _p("Celkem", s["bt"]), "", _p(kc(sum(float(r["naklad"]) for r in dalsi)),
                                                                   s["btv"])])
        obsah += [_p("Služby, subdodávky a doprava", s["oddil"]),
                  _tabulka(radky, [13 * mm, sirka - 13 * mm - 66 * mm, 36 * mm, 30 * mm], soucet=True),
                  Spacer(1, 6 * mm)]

    # --- ruční zásahy
    zasahy = [r for r in polozky if r.get("rucne")]
    koef_rucne = {kl: hod for kl, hod in (k.get("koeficienty") or {}).items() if hod not in (None, "")}
    if zasahy or koef_rucne:
        radky = [[_p("Kód", s["h"]), _p("Položka", s["h"]), _p("Změna", s["h"]), _p("Důvod", s["h"])]]
        for r in zasahy:
            zmeny = []
            if not r.get("zahrnout", True):
                zmeny.append("vypnuto (není v ceně)")
            if r.get("mnozstvi_rucne") is not None:
                zmeny.append(f"množství {_mn(r['mnozstvi_auto'])} → {_mn(r['mnozstvi_rucne'])} {r['mj']}")
            if r.get("cena_rucne") is not None:
                zmeny.append(f"cena {kc(r['cena_auto'])} → {kc(r['cena_rucne'])}")
            if r.get("cenik_id") and r.get("nazev") != r.get("nazev_auto"):
                zmeny.append("jiný název / položka ceníku")
            if float(r.get("prorez") or 0) != float(r.get("prorez_auto") or 0):
                zmeny.append(f"prořez {_pct(r['prorez_auto'])} → {_pct(r['prorez'])}")
            radky.append([_p(r["kod"], s["b"]), _p(r["nazev"], s["b"]), _p(", ".join(zmeny) or "upraveno", s["b"]),
                          _p(r.get("duvod") or "—", s["maly"])])
        for kl, hod in koef_rucne.items():
            sk = sekce.get(kl) or {}
            radky.append([_p(kl, s["b"]), _p(f"Koeficient sekce {sk.get('nazev', '')}", s["b"]),
                          _p(f"{cislo(round(float(sk.get('koef_auto') or 0), 3), 3)} → {hod}", s["b"]),
                          _p("—", s["maly"])])
        obsah += [_p("Ruční zásahy do kalkulace", s["oddil"]),
                  _tabulka(radky, [13 * mm, 55 * mm, 55 * mm, sirka - 123 * mm]), Spacer(1, 6 * mm)]

    # --- všechny verze a varianty poptávky
    if verze_vse:
        radky = [[_p("Verze", s["h"]), _p("Stav", s["h"]), _p("Cena bez DPH", s["hv"]), _p("Náklady", s["hv"]),
                  _p("Zisk", s["hv"]), _p("Marže", s["hv"]), _p("Spočítáno", s["h"])]]
        styl_navic = []
        for kv in verze_vse:
            c_, n_ = float(kv["cena"]), float(kv["naklady"])
            if kv["verze"] == k["verze"]:
                styl_navic.append(("BACKGROUND", (0, len(radky)), (-1, len(radky)), DREVO_SVETLE))
            radky.append([_p(f"V{kv['verze']}" + (f" – {kv['varianta']}" if kv.get("varianta") else ""), s["b"]),
                          _p({"koncept": "Koncept", "ke_kontrole": "Ke kontrole", "schvaleno": "Schváleno",
                              "odeslano": "Odesláno", "prijato": "Přijato", "zamitnuto": "Zamítnuto"}.get(kv["stav"], kv["stav"]), s["b"]),
                          _p(kc(c_), s["bv"]), _p(kc(n_), s["bv"]), _p(kc(c_ - n_), s["bv"]),
                          _p(_pct((c_ - n_) / c_) if c_ else "—", s["bv"]),
                          _p(_datum(kv["vytvoreno"]), s["maly"])])
        obsah += [KeepTogether([_p("Verze a varianty poptávky", s["oddil"]),
                                _tabulka(radky, [sirka - 136 * mm, 22 * mm, 26 * mm, 26 * mm, 24 * mm, 16 * mm,
                                                 22 * mm], styl_navic=styl_navic)])]

    zapati = (f"{firma.get('nazev', '')} · Ekonomické zhodnocení {oznaceni} · INTERNÍ – nepředávat klientovi · "
              f"vytištěno {_datum(dnes)}")

    def hlavicka(canvas, _doc):
        from reportlab.lib.utils import ImageReader
        canvas.saveState()
        canvas.setFillColor(DREVO)
        canvas.rect(0, A4[1] - PRUH, A4[0], PRUH, stroke=0, fill=1)
        stred = A4[1] - PRUH / 2
        if logo:
            obr = ImageReader(io.BytesIO(logo))
            w, h = obr.getSize()
            meritko = min(50 * mm / w, 14 * mm / h)
            canvas.drawImage(obr, 15 * mm, stred - h * meritko / 2, w * meritko, h * meritko, mask="auto")
        else:
            canvas.setFillColor(colors.white)
            canvas.setFont("DejaVu-Bold", 14)
            canvas.drawString(15 * mm, stred - 5, firma.get("nazev", "") or "WOOD FORTE")
        canvas.setFillColor(colors.white)
        canvas.setFont("DejaVu-Bold", 13)
        canvas.drawRightString(A4[0] - 15 * mm, stred + 4, "EKONOMICKÉ ZHODNOCENÍ")
        canvas.setFont("DejaVu", 8)
        canvas.setFillColor(colors.HexColor("#d6e7f5"))
        canvas.drawRightString(A4[0] - 15 * mm, stred - 8, f"{p['cislo']} · {oznaceni} · interní dokument")
        canvas.restoreState()

    doc.build(obsah, onFirstPage=hlavicka, onLaterPages=hlavicka,
              canvasmaker=_platne_canvas(zapati, k["stav"] in ("koncept", "ke_kontrole"), DREVO, pruh=False,
                                         navrh_text="NESCHVÁLENÁ KALKULACE"))
    return buf.getvalue()
