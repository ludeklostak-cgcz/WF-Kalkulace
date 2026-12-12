"""Kalkulační engine – STOLY A LAVICE.

Přepis matice „WF_Sablona_Kalkulace_Stoly“ (šablona v1: listy Výpočet, Kalkulace, Nabídka, Výstup).
Komentáře u veličin odkazují na buňky listu Výpočet. Rozměry na 1 stůl / 1 lavici, součty na zakázku.

Rozdíly proti matici (pravidla aplikace): prázdná vzdálenost = doprava a ubytování se nepočítají (matice dosadí
výchozích 60 km) – důvod kontroly. Minimální zisk malé zakázky se řídí náklady vlastní výroby (Kalkulace M87).
"""
import math

from .excel import fixed, n, roundup, round_half_up, text0
from .zaklad import Data, Radky, je, vypnute_radky
from . import zaklad

PRODUKT = "stoly"

SEKCE = [
    ("P", "Konzultace a dokumentace", "k_P", 1.0),
    ("A", "Desky stolů", "k_A", 1.6),
    ("B", "Dřevěné podnože stolů", "k_B", 1.6),
    ("C", "Kovové podnože (subdodávka)", "k_C", 1.3),
    ("N", "Kovové podnože lavic (subdodávka)", "k_C", 1.3),
    ("D", "Lavice", "k_D", 1.6),
    ("E", "Čalounění (subdodávka)", "k_E", 1.3),
    ("S", "Doplňky a spojovací materiál", "k_S", 1.35),
    ("F", "Povrchová úprava", "k_F", 1.5),
    ("G", "Příprava výroby a kompletace", "k_G", 1.6),
    ("H", "Montáž u zákazníka", "k_H", 1.35),
    ("I", "Doprava", "k_I", 1.0),
    ("L", "Stravné a ubytování", "k_L", 1.0),
    ("J", "Obaly", "k_J", 1.0),
    ("K", "Ostatní", "k_K", 1.0),
]
# Kalkulace M87: náklady vlastní výroby bez dokumentace, dopravy a subdodávek (kov, čalounění)
BEZ_NAVYSENI = {"P", "C", "N", "E", "I", "L"}


def nabidka_definice(stolu):
    """Příprava výroby a ostatní (G, K) jdou do položky stolů, bez stolu do položky lavic (Nabídka F7, F9)."""
    gk_stul, gk_lav = (["G", "K"], []) if stolu > 0 else ([], ["G", "K"])
    return [
        (1, "Konzultace a zaměření", ("radek", ["P01"]), False),
        (2, "Výrobní dokumentace", ("radek", ["P02"]), False),
        (3, "Stoly – desky", ("sekce", ["A"] + gk_stul), True),
        (4, "Podnože stolů", ("sekce", ["B", "C"]), {"B"}),
        (5, "Lavice", ("sekce", ["D", "N", "E"] + gk_lav), {"D", "G", "K"}),
        (6, "Doplňky", ("sekce", ["S"]), True),
        (7, "Povrchová úprava", ("sekce", ["F"]), True),
        (8, "Balení", ("sekce", ["J"]), True),
        (9, "Doprava", ("sekce", ["I"]), False),
        (10, "Montáž", ("sekce", ["H", "L"]), {"H"}),
    ]


NABIDKA = nabidka_definice(1)

SKUPINY_NABIDKY = [
    ("Příprava a dokumentace", [1, 2]),
    ("Stoly a lavice", [3, 4, 5, 6, 7]),
    ("Balení, doprava a montáž", [8, 9, 10]),
]

VELICINY = [("stolu", "Stolů", "ks"), ("lavic", "Lavic", "ks"), ("L", "Délka / průměr stolu", "m"),
            ("W", "Šířka stolu", "m"), ("tl", "Tloušťka desky", "m"), ("A_desky", "Plocha desky", "m²"),
            ("Ll", "Délka lavice", "m"), ("Dl", "Hloubka sedáku", "m"), ("m2_desky", "Desky celkem (ekv. 40 mm)", "m²"),
            ("povrch_m2", "Povrch k úpravě", "m²"), ("h_desky", "Výroba desek", "h"), ("h_lavice", "Výroba lavic", "h"),
            ("h_montaz", "Montáž", "h"), ("osob", "Montážníků", "os."), ("mont_dny", "Montáž", "dny"),
            ("km", "Vzdálenost", "km")]

TEXT_VYPNUTO = {"H01": ["montaz"]}

TVARY = ("Obdélník", "Čtverec", "Kulatý", "Ovál", "Organický")


def _tloustka(hodnota):
    if isinstance(hodnota, (int, float)) and not isinstance(hodnota, bool):
        return float(hodnota) / 1000 if hodnota else None
    s = str(hodnota or "")[:2].strip()
    return float(s) / 1000 if s.isdigit() and int(s) > 0 else None


def priprav_vstupy(vstupy, d):
    v = dict(vstupy)
    if not v.get("drevo_klic"):                                                   # Vstupy E33
        sauna = v.get("druh_lavice") == "Saunová lavice" or v.get("pouziti") == "Sauna / wellness"
        drevo = v.get("drevo") or ("Smrk" if sauna else "Dub")
        v["drevo_klic"] = f"{drevo}|{'Spárovka průběžná' if v.get('konstrukce') == 'Lepené lamely' else 'Masiv'}"
    return v


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    x = {}
    typ = v.get("typ_poptavky") or ""
    set_ = typ == "Stůl s lavicemi (set)"
    x["ma_stul"] = 1 if (typ == "Stůl" or set_ or (typ == "" and (bool(v.get("druh_stolu"))
                                                               or n(v.get("pocet_lavic")) == 0
                                                               or not v.get("druh_lavice")))) else 0   # C6
    x["ma_lav"] = 1 if (typ == "Lavice" or set_ or (typ == "" and (bool(v.get("druh_lavice"))
                                                                 or n(v.get("pocet_lavic")) > 0))) else 0   # C7
    x["set"] = 1 if set_ else 0                                                               # C8
    x["sauna"] = 1 if (v.get("druh_lavice") == "Saunová lavice"
                       or (v.get("pouziti") == "Sauna / wellness" and x["ma_lav"] == 1)) else 0   # C9
    x["ext"] = 1 if v.get("pouziti") == "Exteriér" else 0                                     # C10
    druh = v.get("druh_stolu") or ""
    x["typ_stolu"] = "bar" if "barový" in druh.lower() else "konf" if "konferenční" in druh.lower() else "jid"   # C11
    x["stolu"] = x["ma_stul"] * max(1.0, round_half_up(n(v.get("pocet_stolu")), 0))          # C12
    x["lavic"] = x["ma_lav"] * max(1.0, round_half_up(n(v.get("pocet_lavic")) if n(v.get("pocet_lavic")) > 0 else
                                                      (2 * x["stolu"] if x["set"] == 1 else 1), 0))   # C13
    x["ks"] = x["stolu"] + x["lavic"]                                                         # C14
    # STŮL
    x["tvar"] = v.get("tvar") or ("Organický" if v.get("konstrukce") == "Organická deska" else "Obdélník")   # C16
    ts = x["typ_stolu"]
    x["L"] = (n(v.get("delka_mm")) / 1000 if n(v.get("delka_mm")) > 0 else
              p("stul_D_kul") if x["tvar"] == "Kulatý" else
              p("stul_L_konf") if ts == "konf" else p("stul_L_bar") if ts == "bar" else p("stul_L"))   # C17
    if x["tvar"] == "Kulatý":
        x["W"] = x["L"]
    elif n(v.get("sirka_mm")) > 0:
        x["W"] = n(v.get("sirka_mm")) / 1000
    elif x["tvar"] == "Čtverec":
        x["W"] = x["L"]
    else:
        x["W"] = p("stul_W_konf") if ts == "konf" else p("stul_W_bar") if ts == "bar" else p("stul_W")   # C18
    x["H"] = 1.1 if ts == "bar" else 0.45 if ts == "konf" else 0.75                           # C19
    x["A_desky"] = (math.pi * x["L"] ** 2 / 4 if x["tvar"] == "Kulatý" else
                    math.pi * x["L"] * x["W"] / 4 if x["tvar"] == "Ovál" else
                    x["L"] * x["W"] * p("k_organic_plocha") if x["tvar"] == "Organický" else
                    x["L"] * x["W"])                                                          # C20
    x["drevo_k"] = v.get("drevo") or "Dub"                                                    # C21
    x["organic"] = 1 if v.get("konstrukce") == "Organická deska" or x["tvar"] == "Organický" else 0   # C22
    x["masiv"] = 0 if v.get("konstrukce") == "Lepené lamely" else 1                           # C23
    tl = _tloustka(v.get("tl_desky"))
    x["tl"] = tl if tl is not None else (p("tl_organic") if x["organic"] == 1 else p("tl_default"))   # C24
    x["m2_deska"] = 0.0 if x["organic"] == 1 else x["L"] * x["W"] * x["tl"] / 0.04             # C25
    x["m2_organic"] = x["L"] * x["W"] * max(1, x["tl"] / p("tl_organic")) if x["organic"] == 1 else 0.0   # C26
    x["podnoz"] = v.get("podnoz") or ("Dřevěná trámová" if x["ext"] == 1 else "Kovová – tvar U")   # C27
    x["podnoz_drevo"] = (1 if x["podnoz"] == "Dřevěná trámová" else
                         0.5 if x["podnoz"] == "Kombinace dřevo + kov" else 0)               # C28
    x["podnoz_kov"] = 1 if "kov" in x["podnoz"].lower() else 0                                # C29
    x["m2_podnoz"] = x["podnoz_drevo"] * (4 * (x["H"] - x["tl"]) * p("noha_prurez") ** 2 / 0.04
                                          + 2 * (x["L"] + x["W"]) * p("lub_ekv"))             # C30
    x["k_kov"] = ((p("k_kov_bar") if ts == "bar" else p("k_kov_konf") if ts == "konf" else 1)
                  * (p("k_kov_nerez") if v.get("barva_kovu") == "Nerez" else 1)
                  * (p("k_kov_dlouhy") if x["L"] > 2.4 else 1))                             # C31
    x["sklo_m2"] = max(0.0, x["L"] - 0.4) * p("sklo_sirka") if v.get("sklo") == "Ano" else 0.0   # C32
    x["pruchodka"] = 1 if v.get("pruchodka") == "Ano" else 0                                  # C33
    # LAVICE
    x["Ll"] = (n(v.get("delka_lav_mm")) / 1000 if n(v.get("delka_lav_mm")) > 0 else
               max(0.8, x["L"] - 0.2) if x["ma_stul"] == 1 else p("lav_L"))                  # C35
    x["Dl"] = (n(v.get("hloubka_mm")) / 1000 if n(v.get("hloubka_mm")) > 0 else
               p("lav_D_sauna") if x["sauna"] == 1 else p("lav_D"))                         # C36
    x["operadlo"] = 1 if v.get("druh_lavice") == "Lavice s opěradlem" else 0                  # C37
    x["m2_lavice"] = (x["Ll"] * x["Dl"] * p("tl_lavice") / 0.04
                      + x["operadlo"] * x["Ll"] * p("operadlo_h") * p("tl_operadlo") / 0.04)   # C38
    pl = v.get("podnoz_lav") or ""
    if pl == "Stejná jako u stolu":
        x["podnoz_lav"] = "Kovová" if x["podnoz_kov"] == 1 else "Dřevěná"
    elif pl == "":
        x["podnoz_lav"] = "Dřevěná" if x["sauna"] == 1 else ("Kovová" if x["podnoz_kov"] == 1 else "Dřevěná")
    else:
        x["podnoz_lav"] = pl                                                                  # C39
    x["m2_podnoz_lav"] = p("podnoz_lav_drevo") * x["Dl"] / 0.35 if x["podnoz_lav"] == "Dřevěná" else 0.0   # C40
    x["calouneni_m2"] = x["Ll"] * x["Dl"] if v.get("calouneni") == "Ano" else 0.0             # C41
    # SOUČTY
    x["prorez"] = p("prorez_masiv") if x["masiv"] == 1 else p("prorez_desky")                # C43
    x["m2_desky"] = ((x["m2_deska"] + x["m2_podnoz"]) * x["stolu"]
                     + (x["m2_lavice"] + x["m2_podnoz_lav"]) * x["lavic"])                    # C44
    provoz = v.get("provoz") or ""
    x["povrch_k"] = (v.get("povrch") or ("Bez úpravy (sauna)" if x["sauna"] == 1 else
                                          "Venkovní olej s UV" if x["ext"] == 1 else
                                          "Tvrdý voskový olej (gastro)" if provoz in ("Restaurace / bar", "Hotel")
                                          else "Olej"))                                      # C45
    x["povrch_m2"] = (0.0 if x["povrch_k"] == "Bez úpravy (sauna)" else
                      p("povrch_k") * ((x["A_desky"] + x["m2_podnoz"] * 0.6) * x["stolu"]
                                       + (x["Ll"] * x["Dl"] * (1 + x["operadlo"] * 0.8) + x["m2_podnoz_lav"] * 0.6)
                                       * x["lavic"]))                                         # C46
    x["k_odstin"] = 1 if (v.get("odstin") or "Přírodní") == "Přírodní" else p("k_odstin")     # C47
    # VÝROBA, MONTÁŽ A DOPRAVA
    k_masiv = pr("k_masiv_prace") if x["masiv"] == 1 else 1
    x["h_desky"] = (x["stolu"] * (pr("h_deska") + x["A_desky"] * pr("h_m2_deska")
                                  + (pr("h_deska_tvar") if x["tvar"] in ("Kulatý", "Ovál", "Organický") else 0)
                                  + x["organic"] * pr("h_deska_organicka")) * k_masiv)        # C49
    x["h_podnoze"] = x["stolu"] * (pr("h_podnoz_drevo") if x["podnoz"] == "Dřevěná trámová" else
                                   pr("h_podnoz_komb") if x["podnoz"] == "Kombinace dřevo + kov" else 0)   # C50
    x["h_doplnky"] = x["stolu"] * (pr("h_doplnek_stul") if x["sklo_m2"] > 0 or x["pruchodka"] > 0 else 0)   # C51
    x["h_lavice"] = (x["lavic"] * (pr("h_lavice") + x["Ll"] * x["Dl"] * pr("h_m2_lavice")
                                   + x["operadlo"] * pr("h_operadlo")
                                   + (pr("h_podnoz_lavice") if x["podnoz_lav"] == "Dřevěná" else 0)
                                   + x["sauna"] * pr("h_sauna_lavice")) * k_masiv)            # C52
    x["h_povrch"] = x["povrch_m2"] * pr("h_m2_lak")                                           # C53
    x["h_kompletace"] = x["ks"] * pr("h_kompletace_stoly")                                    # C54
    x["montaz"] = 1 if v.get("montaz") == "S montáží" else 0                                  # C55
    x["h_montaz"] = x["montaz"] * (x["stolu"] * pr("h_montaz_stul") + x["lavic"] * pr("h_montaz_lavice"))   # C56
    x["osob"] = p("osob", 2.0)                                                                # C57
    x["mont_dny"] = roundup(x["h_montaz"] / (x["osob"] * pr("hod_den"))) if x["h_montaz"] > 0 else 0.0   # C58
    x["km_zadano"] = je(v.get("vzdalenost_km"))
    x["km"] = n(v.get("vzdalenost_km"))                                                       # C59
    # KONTROLA A DPH
    x["kontrola_duvod"] = _kontrola(v, x)                                                     # C61
    x["kontrola_auto"] = 1 if x["kontrola_duvod"] else 0                                      # C62
    x["zamereni"] = 1 if p("zamereni_auto") == 1 or v.get("kontakt") == "Přijeďte na zaměření" else 0   # C63
    x["dph"] = p("dph_zakladni")                                                              # C64
    return x


def _kontrola(v, x):
    """Výpočet C61 – automatické důvody kontroly technikem."""
    c = []
    stul, lav = x["ma_stul"] == 1, x["ma_lav"] == 1
    drevo = v.get("drevo") or ""
    if stul and n(v.get("delka_mm")) == 0:
        c.append("chybí rozměr stolu – počítáno s výchozím")
    if stul and n(v.get("sirka_mm")) == 0 and x["tvar"] not in ("Kulatý", "Čtverec"):
        c.append("chybí šířka stolu")
    if lav and n(v.get("delka_lav_mm")) == 0:
        c.append("délka lavice odvozena")
    if stul and n(v.get("pocet_stolu")) == 0:
        c.append("počet stolů neuveden")
    if lav and n(v.get("pocet_lavic")) == 0:
        c.append("počet lavic neuveden")
    if not v.get("typ_poptavky"):
        c.append("typ poptávky (stůl / set / lavice) neuveden")
    if stul and not v.get("druh_stolu"):
        c.append("typ stolu neuveden – počítán jídelní")
    if lav and not v.get("druh_lavice"):
        c.append("typ lavice neuveden – počítána bez opěradla")
    if stul and (x["L"] > 3 or min(x["L"], x["W"]) > 1.4):
        c.append("nadrozměrná deska – ověřit výrobu a dopravu")
    if x["L"] > 2.4 and x["podnoz_kov"] == 1 and stul:
        c.append("stůl nad 2,4 m – třetí díl podnože")
    if v.get("barva_kovu") == "Jiná RAL":
        c.append("barva kovu RAL – upřesnit")
    if x["ext"] == 1 and drevo in ("Buk", "Jasan", "Smrk"):
        c.append("dřevina do exteriéru se nedoporučuje")
    if x["sauna"] == 1 and x["povrch_k"] != "Bez úpravy (sauna)":
        c.append("saunová lavice s povrchovou úpravou – ověřit")
    if x["sauna"] == 1 and drevo in ("Dub", "Buk", "Modřín", "Borovice"):
        c.append("dřevina do sauny – doporučit smrk / osiku")
    if x["ext"] == 1 and v.get("calouneni") == "Ano":
        c.append("čalounění v exteriéru – ověřit materiál")
    if x["organic"] == 1:
        c.append("organická deska – výběr fošny s klientem")
    if x["ks"] > 10:
        c.append(f"větší zakázka ({text0(x['ks'])} ks) – ověřit kapacitu a cenu")
    return "; ".join(c)[:600]


def radky_kalkulace(v, x, d):
    """List Kalkulace – automatické řádky (množství na zakázku)."""
    r = Radky(d)
    pr = d.pr
    deska = "Deska|" + v["drevo_klic"]
    sv = pr("sazba_vyroba")
    stolu, lavic = x["stolu"], x["lavic"]
    r.cenik("P01", "P", "Konzultace a zaměření na místě", "SL-014", x["zamereni"])
    r.cenik("P02", "P", "Výrobní dokumentace", "SL-015", d.p("projekt_ano"))
    r.volba("A01", "A", "Deska – lepené lamely / masivní fošny", deska, x["m2_deska"] * stolu, x["prorez"])
    r.volba("A02", "A", "Organická deska s přírodní hranou", "Organická deska|" + x["drevo_k"], x["m2_organic"] * stolu)
    r.prace("A03", "A", "Výroba desek (CNC, broušení, tvar)", x["h_desky"], "h", sv)
    r.volba("B01", "B", "Podnož – nohy a luby", deska, x["m2_podnoz"] * stolu, x["prorez"])
    r.prace("B02", "B", "Výroba dřevěných podnoží", x["h_podnoze"], "h", sv)
    r.volba("C01", "C", "Kovová podnož stolu", "Podnož kov|" + x["podnoz"], x["podnoz_kov"] * x["k_kov"] * stolu)
    r.cenik("C03", "C", "Příplatek za odstín RAL", "ST-K06",
            1 if v.get("barva_kovu") == "Jiná RAL" and (x["podnoz_kov"] == 1 or x["podnoz_lav"] == "Kovová") else 0)
    r.cenik("N01", "N", "Kovová podnož lavice", "ST-K05", (1 if x["podnoz_lav"] == "Kovová" else 0) * lavic)
    r.volba("D01", "D", "Lavice – sedák a opěradlo", deska, x["m2_lavice"] * lavic, x["prorez"])
    r.volba("D02", "D", "Dřevěná podnož lavice", deska, x["m2_podnoz_lav"] * lavic, x["prorez"])
    r.prace("D03", "D", "Výroba lavic", x["h_lavice"], "h", sv)
    r.cenik("E01", "E", "Čalouněný sedák", "ST-C01", x["calouneni_m2"] * lavic)
    r.cenik("S01", "S", "Skleněná vložka", "ST-S01", x["sklo_m2"] * stolu)
    r.cenik("S02", "S", "Kabelová průchodka", "ST-S02", x["pruchodka"] * stolu)
    r.prace("S03", "S", "Montáž doplňků v dílně", x["h_doplnky"], "h", sv)
    r.cenik("S04", "S", "Spojovací materiál stolů", "ST-S03", stolu)
    r.cenik("S05", "S", "Spojovací materiál lavic", "ST-S04", lavic)
    r.volba("F01", "F", "Povrchová úprava – materiál", "Povrch stoly|" + x["povrch_k"], x["povrch_m2"] * x["k_odstin"])
    r.prace("F02", "F", "Povrchová úprava – práce", x["h_povrch"], "h", sv)
    r.prace("G01", "G", "Příprava výroby, výkresy, CNC data", pr("h_priprava_stoly"), "h", sv)
    r.prace("G02", "G", "Kompletace, kontrola a balení", x["h_kompletace"], "h", sv)
    r.prace("H01", "H", "Montáž stolů a lavic", x["h_montaz"], "h", pr("sazba_montaz"))
    r.prace("I01", "I", "Doprava dodávkou", x["km"] * 2, "km", pr("kc_km_dodavka"))
    r.prace("L01", "L", "Diety / stravné", x["mont_dny"] * x["osob"], "os.den", pr("dieta"))
    r.prace("L02", "L", "Ubytování",
            max(0.0, x["mont_dny"] - 1) * x["osob"] if x["km"] > pr("ubyt_km") else 0.0, "os.noc", pr("ubytovani"))
    r.cenik("J01", "J", "Obal nábytku", "OB-005", x["ks"])
    r.prace("K01", "K", "Jiná položka (ručně)", 0.0, "ks", 0.0)
    return r.radky


def _pro_texty(x, vypnute):
    if not vypnute:
        return x
    x = dict(x)
    for kod in vypnute:
        for klic in TEXT_VYPNUTO.get(kod, []):
            x[klic] = 0
    return x


def _popisy(v, x):
    mm = lambda m: text0(m * 1000)                                              # noqa: E731
    ts = x["typ_stolu"]
    if x["stolu"] == 0:
        stoly = ""
    else:
        stoly = (("Barový stůl" if ts == "bar" else "Konferenční stolek" if ts == "konf" else "Stůl")
                 + (f" – {text0(x['stolu'])} ks" if x["stolu"] > 1 else "")
                 + f": deska {x['tvar'].lower()} "
                 + (f"ø {mm(x['L'])} mm" if x["tvar"] == "Kulatý" else f"{mm(x['L'])} × {mm(x['W'])} mm")
                 + f", tl. {mm(x['tl'])} mm, výška {text0(x['H'] * 1000)} mm"
                 + f"; {(v.get('drevo') or 'dub').lower()} – "
                 + ("organická deska s přírodní hranou" if x["organic"] == 1 else
                    "masivní fošny" if x["masiv"] == 1 else "lepené lamely")
                 + ". Výroba na pětiosém CNC centru, broušení a zaoblení hran.")
    if x["stolu"] == 0:
        podnoze = ""
    else:
        kov = v.get("barva_kovu") or ""
        podnoze = (x["podnoz"]
                   + ((", broušená nerez" if kov == "Nerez" else f", {(kov or 'černá matná').lower()} prášková barva")
                      if x["podnoz_kov"] == 1 else "")
                   + (", masivní nohy a luby ze stejného dřeva jako deska" if x["podnoz_drevo"] == 1 else "")
                   + (f" – {text0(x['stolu'])} ks" if x["stolu"] > 1 else "") + ", rektifikační stavítka.")
    if x["lavic"] == 0:
        lavice = ""
    else:
        lavice = (("Saunová lavice" if x["sauna"] == 1 else "Lavice")
                  + (" s opěradlem" if x["operadlo"] == 1 else " bez opěradla")
                  + (f" – {text0(x['lavic'])} ks" if x["lavic"] > 1 else "")
                  + f": {mm(x['Ll'])} × {mm(x['Dl'])} mm, {x['podnoz_lav'].lower()} podnož"
                  + (", čalouněný sedák" if v.get("calouneni") == "Ano" else "") + ".")
    if x["sklo_m2"] == 0 and x["pruchodka"] == 0:
        doplnky = "Spojovací materiál a rektifikační stavítka."
    else:
        doplnky = (("Skleněná vložka ESG 10 mm" if x["sklo_m2"] > 0 else "")
                   + (", " if x["sklo_m2"] > 0 and x["pruchodka"] > 0 else "")
                   + ("kabelová průchodka" if x["pruchodka"] > 0 else "") + ", spojovací materiál.")
    odstin = v.get("odstin") or ""
    povrch = ("" if x["povrch_m2"] == 0 else
              x["povrch_k"] + (f" – odstín {odstin.lower()}" if odstin and odstin != "Přírodní" else "")
              + f", ruční nanesení ve více vrstvách s mezibroušením, {fixed(x['povrch_m2'], 1)} m².")
    montaz = ("" if x["montaz"] == 0 else
              f"Montáž a vyrovnání na místě, {text0(x['osob'])} montážníci, předpoklad {text0(x['mont_dny'])} pracovní"
              + (" dny" if x["mont_dny"] > 1 else " den") + ", odvoz obalů.")
    return {
        1: "Konzultace provedení a zaměření prostoru na místě technikem WOOD FORTE.",
        2: "Výkresy stolů a lavic ke schválení, data pro CNC výrobu.",
        3: stoly, 4: podnoze, 5: lavice, 6: doplnky, 7: povrch,
        8: f"Ochranné balení pro přepravu ({text0(x['ks'])} ks).",
        9: f"Doprava dodávkou na místo ({text0(x['km'])} km), vynesení a vybalení.", 10: montaz,
    }


def spocitej(vstupy, param, cenik, prace, korekce=None, koeficienty=None, nabidka_korekce=None,
             ai_doplneno=0, ai_rozpory=0):
    d = Data(param, cenik, prace)
    v = priprav_vstupy(vstupy, d)
    x = vypocet(v, d)
    vypnute = vypnute_radky(korekce)
    radky = radky_kalkulace(v, x, d)
    polozky, sekce, souhrn = zaklad.kalkulace(radky, d, SEKCE, BEZ_NAVYSENI, None, korekce, koeficienty)
    popisy = _popisy(v, _pro_texty(x, vypnute))
    nab = zaklad.nabidka(nabidka_definice(x["stolu"]), popisy, polozky, sekce, souhrn, d, nabidka_korekce)
    celkem = sum(r["cena"] for r in nab if r["zahrnout"])
    ceny = {r["cislo"]: r["cena"] for r in nab}
    duvody = [x["kontrola_duvod"]] if x["kontrola_duvod"] else []
    if not x["km_zadano"]:
        duvody.append("vzdálenost nevyplněna – doprava není v kalkulaci")
    if ai_doplneno:
        duvody.append("hodnoty doplněné z příloh")
    if ai_rozpory:
        duvody.append("rozpor formulář × přílohy")
    if souhrn.get("zaporne"):
        duvody.append("nesmyslné vstupy – záporné množství u řádků " + ", ".join(souhrn["zaporne"])
                      + " (počítáno jako 0) – ověřit rozměry, sklon a počty")
    if souhrn["chybi_ceny"]:
        duvody.append("chybí ceny v Ceníku")
    ts = x["typ_stolu"]
    sortiment = ", ".join(
        ([f"{text0(x['stolu'])}× " + ("barový stůl" if ts == "bar" else "konferenční stolek" if ts == "konf"
                                      else "stůl")] if x["stolu"] > 0 else [])
        + ([f"{text0(x['lavic'])}× " + ("saunová lavice" if x["sauna"] == 1 else "lavice")
            + (" s opěradlem" if x["operadlo"] == 1 else "")] if x["lavic"] > 0 else []))
    rozmer_stolu = text0(x["L"] * 1000) + ("" if x["tvar"] == "Kulatý" else f" × {text0(x['W'] * 1000)}")
    rozmery = "; ".join(([f"stůl {rozmer_stolu} mm"] if x["stolu"] > 0 else [])
                        + ([f"lavice {text0(x['Ll'] * 1000)} × {text0(x['Dl'] * 1000)} mm"] if x["lavic"] > 0 else []))
    vyroba_h = (x["h_desky"] + x["h_podnoze"] + x["h_doplnky"] + x["h_lavice"] + x["h_povrch"] + x["h_kompletace"]
                + d.pr("h_priprava_stoly"))
    vystup = {
        "cena_bez_dph": celkem, "cena_ks_bez_dph": celkem / x["ks"] if x["ks"] else 0.0,
        "cena_na": {"hodnota": celkem / x["ks"] if x["ks"] else 0.0, "jednotka": "kus"},
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "cena_stoly_bez_dph": ceny[3], "cena_podnoze_bez_dph": ceny[4], "cena_lavice_bez_dph": ceny[5],
        "cena_doprava_bez_dph": ceny[9], "cena_montaz_bez_dph": ceny[10],
        "porizovaci_naklady": souhrn["naklady"], "mala_zakazka_min_zisk": souhrn["min_zisk"],
        "mala_zakazka_navyseni": souhrn["navyseni"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "sortiment_vypocet": sortiment, "pocet_stolu": x["stolu"], "pocet_lavic": x["lavic"],
        "rozmery_stolu": ("" if x["stolu"] == 0 else
                          f"{x['tvar'].lower()} {rozmer_stolu} mm, výška {text0(x['H'] * 1000)} mm, deska "
                          f"{text0(x['tl'] * 1000)} mm, podnož "
                          + x["podnoz"].lower().replace(" u", " U").replace(" x", " X")),
        "rozmery_lavic": ("" if x["lavic"] == 0 else
                          f"{text0(x['Ll'] * 1000)} × {text0(x['Dl'] * 1000)} mm"
                          + (", s opěradlem" if x["operadlo"] == 1 else "") + f", podnož {x['podnoz_lav'].lower()}"),
        "rozmery_souhrn": rozmery, "desky_m2": x["m2_desky"], "drevo_vypocet": v["drevo_klic"].replace("|", ", "),
        "povrch_vypocet": x["povrch_k"], "montaznici": x["osob"], "montaz_dny": x["mont_dny"], "vyroba_h": vyroba_h,
        "ai_doplneno": ai_doplneno, "ai_rozpory": ai_rozpory,
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Sortiment", "hodnota": f"{text0(x['ks'])} ks", "pod": sortiment},
            {"nadpis": "Rozměry", "hodnota": rozmery.split("; ")[0] if rozmery else "–",
             "pod": rozmery.split("; ")[1] if "; " in rozmery else ""},
            {"nadpis": "Desky", "hodnota": f"{fixed(x['m2_desky'], 1)} m²",
             "pod": f"ekv. tl. 40 mm, {v['drevo_klic'].replace('|', ', ').lower()}"},
            {"nadpis": "Výroba a montáž", "hodnota": f"{fixed(vyroba_h, 0)} h",
             "pod": (f"montáž {text0(x['mont_dny'])} dní, {text0(x['osob'])} os." if x["montaz"] else "bez montáže")},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
