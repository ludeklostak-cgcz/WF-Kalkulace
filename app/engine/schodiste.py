"""Kalkulační engine – SCHODIŠTĚ.

Přepis matice „WF_Sablona_Kalkulace_Schodiste“ (šablona v1: listy Výpočet, Kalkulace, Nabídka, Výstup).
Komentáře u veličin odkazují na buňky listu Výpočet. Množství jsou na 1 schodiště, řádky Kalkulace × počet kusů.

Rozdíly proti matici (pravidla aplikace):
- prázdná vzdálenost = doprava a ubytování se nepočítají (matice dosadí výchozích 60 km) – důvod kontroly,
- prázdná tloušťka stupňů nebo „Navrhněte“ = výchozí z Parametrů (jak píše poznámka matice).
Minimální zisk malé zakázky se řídí náklady vlastní výroby (Kalkulace M98), ne plochou.
"""
import math

from .excel import fixed, n, roundup, round_half_up, text0
from .zaklad import Data, Radky, je, vycet, vypnute_radky  # noqa: F401
from . import zaklad

PRODUKT = "schodiste"

SEKCE = [
    ("P", "Zaměření a dokumentace", "k_P", 1.0),
    ("A", "Stupně, podstupnice, podesty – dřevo", "k_A", 1.6),
    ("S", "Bočnice, sloup – dřevo", "k_S", 1.6),
    ("C", "Ocelová konstrukce a kotvení (subdodávka)", "k_C", 1.25),
    ("Z", "Zábradlí – dřevo a kování", "k_Z", 1.6),
    ("N", "Zábradlí kov / sklo (subdodávka)", "k_N", 1.25),
    ("M", "Madlo na zeď", "k_M", 1.5),
    ("O", "LED osvětlení", "k_O", 1.3),
    ("B", "Spojovací materiál", "k_B", 1.3),
    ("E", "Povrchová úprava", "k_E", 1.5),
    ("G", "Výroba v dílně", "k_G", 1.6),
    ("H", "Montáž u zákazníka", "k_H", 1.35),
    ("X", "Demontáž původního schodiště", "k_X", 1.3),
    ("I", "Doprava", "k_I", 1.0),
    ("L", "Stravné a ubytování", "k_L", 1.0),
    ("J", "Obaly", "k_J", 1.0),
    ("K", "Ostatní", "k_K", 1.0),
]
# Kalkulace M98: náklady vlastní výroby bez dokumentace, dopravy a subdodávek kovu a skla
BEZ_NAVYSENI = {"P", "C", "N", "I", "L"}

NABIDKA = [
    (1, "Zaměření schodiště", ("radek", ["P01"]), False),
    (2, "Výrobní dokumentace", ("radek", ["P02"]), False),
    (3, "Schodiště – konstrukce", ("sekce", ["A", "S", "C", "B", "G", "J", "K"]), {"A", "S", "B", "G", "J", "K"}),
    (4, "Zábradlí", ("sekce", ["Z", "N"]), {"Z"}),
    (5, "Madlo na zeď", ("sekce", ["M"]), True),
    (6, "LED osvětlení schodiště", ("sekce", ["O"]), True),
    (7, "Povrchová úprava", ("sekce", ["E"]), True),
    (8, "Demontáž původního schodiště", ("sekce", ["X"]), True),
    (9, "Doprava", ("sekce", ["I"]), False),
    (10, "Montáž", ("sekce", ["H", "L"]), {"H"}),
]

SKUPINY_NABIDKY = [
    ("Příprava a dokumentace", [1, 2]),
    ("Schodiště", [3, 7]),
    ("Zábradlí, madlo a osvětlení", [4, 5, 6]),
    ("Montáž a doprava", [8, 10, 9]),
]

VELICINY = [("H", "Konstrukční výška", "m"), ("B", "Šířka ramene", "m"), ("n_vysek", "Počet výšek", "ks"),
            ("stupne", "Stupně na 1 schodiště", "ks"), ("h", "Výška stupně", "m"), ("b", "Hloubka stupně", "m"),
            ("zab", "Zabíhavé stupně", "ks"), ("podesty", "Podesty", "ks"), ("L_sikm", "Délka po šikmině", "m"),
            ("tl_st", "Tloušťka stupňů", "m"), ("m2_A", "Stupně, podstupnice, podesty", "m²"),
            ("m2_S", "Bočnice a sloup", "m²"), ("zabradli_bm", "Zábradlí", "bm"), ("madlo_bm", "Madlo na zeď", "bm"),
            ("m2_desky", "Desky celkem (ekv. 40 mm)", "m²"), ("povrch_m2", "Povrch k úpravě", "m²"),
            ("h_desky", "Výroba v dílně", "h"), ("h_montaz", "Montáž", "h"), ("osob", "Montážníků", "os."),
            ("mont_dny", "Montáž", "dny"), ("km", "Vzdálenost", "km")]

TEXT_VYPNUTO = {
    "M01": ["madlo_bm"], "M02": ["madlo_bm"], "X01": ["demontaz"], "X02": ["demontaz"],
    "O01": ["led_ridici"], "O02": ["led_ridici"], "O03": ["led_ridici"], "H01": ["montaz"],
}

TVARY = ("Přímé", "Přímé s mezipodestou", "Do L s podestou", "Do L zabíhavé", "Do U s podestou", "Do U zabíhavé",
         "Točité", "Atypické")


def _tab(d, sloupec, tvar, vychozi=0.0):
    """VLOOKUP(tvar; Parametry!A78:H85; …) s IFERROR → výchozí hodnota."""
    hodnota = d.param.get(f"tvar_schodiste.{sloupec}|{tvar}")
    if hodnota is None:
        return vychozi
    return hodnota if isinstance(hodnota, str) else n(hodnota)


def _tloustka(hodnota):
    """VALUE(LEFT(„40 mm“; 2)) / 1000; nečíselné (Navrhněte, prázdné) = None."""
    if isinstance(hodnota, (int, float)) and not isinstance(hodnota, bool):
        return float(hodnota) / 1000 if hodnota else None
    s = str(hodnota or "")[:2].strip()
    return float(s) / 1000 if s.isdigit() and int(s) > 0 else None


def priprav_vstupy(vstupy, d):
    v = dict(vstupy)
    if not v.get("drevo_klic"):                                                   # Vstupy E26
        v["drevo_klic"] = f"{v.get('drevo') or 'Dub'}|{v.get('zpracovani') or 'Spárovka průběžná'}"
    return v


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    x = {}
    x["tvar"] = v.get("tvar") or "Přímé"                                                     # C6
    x["nazev"] = _tab(d, "nazev_do_nabidky", x["tvar"], "Schodiště na míru")                # C7
    k = v.get("konstrukce") or ""
    x["konstr"] = ("obklad" if "bklad" in k else "stred" if "tředov" in k else "samo" if "amonosn" in k
                   else "dve")                                                               # C8
    x["ks"] = max(1.0, round_half_up(n(v.get("pocet_ks")), 0))                              # C9
    x["H"] = n(v.get("vyska_mm")) / 1000 if n(v.get("vyska_mm")) > 0 else p("vyska_default")   # C10
    x["B"] = n(v.get("sirka_mm")) / 1000 if n(v.get("sirka_mm")) > 0 else p("sirka_default")   # C11
    x["ramena"] = _tab(d, "ramena", x["tvar"])                                               # C12
    x["podesty"] = _tab(d, "podesty", x["tvar"])                                             # C13
    x["zab_tab"] = _tab(d, "zabihave_stupne", x["tvar"])                                     # C14
    x["podesta_typ"] = _tab(d, "typ_podesty", x["tvar"])                                     # C15
    x["sloup"] = _tab(d, "stredovy_sloup", x["tvar"])                                        # C16
    x["kontrola_tvar"] = _tab(d, "kontrola_technikem", x["tvar"])                            # C17
    x["obklad"] = 1 if x["konstr"] == "obklad" else 0                                        # C18
    x["masiv"] = 1 if v.get("zpracovani") == "Masiv" else 0                                  # C19
    # STUPNĚ
    x["n_vysek"] = roundup(x["H"] / p("h_cil"))                                              # C21
    x["h"] = x["H"] / x["n_vysek"]                                                           # C22
    x["stupne"] = max(1.0, x["n_vysek"] - 1 - x["podesty"])                                  # C23
    x["L1"] = n(v.get("delka_mm")) / 1000                                                    # C24
    x["L2"] = n(v.get("delka2_mm")) / 1000                                                   # C25
    L1, L2, B, tvar = x["L1"], x["L2"], x["B"], x["tvar"]
    if L1 == 0:
        beh = 0.0
    elif tvar == "Přímé":
        beh = L1
    elif tvar == "Přímé s mezipodestou":
        beh = L1 - B
    elif tvar == "Do L s podestou":
        beh = L1 + L2 - 2 * B if L2 > 0 else 0.0
    elif tvar == "Do L zabíhavé":
        beh = L1 + L2 - B if L2 > 0 else 0.0
    elif tvar == "Do U s podestou":
        beh = 2 * (L1 - B)
    elif tvar == "Do U zabíhavé":
        beh = 2 * L1 + (L2 if L2 > 0 else 2 * B) - 2 * B
    else:
        beh = 0.0
    x["beh_zad"] = max(0.0, beh) if L1 else 0.0                                              # C26
    x["b_zad"] = x["beh_zad"] / x["stupne"] if x["beh_zad"] > 0 else 0.0                     # C27
    x["b"] = x["b_zad"] if x["b_zad"] > 0 else min(p("b_max"), max(p("b_min"), p("krok") - 2 * x["h"]))   # C28
    x["zab"] = min(x["stupne"], x["zab_tab"])                                                # C29
    x["d"] = x["b"] + p("presah")                                                            # C30
    tl = _tloustka(v.get("tl_stupne"))
    tl = tl if tl is not None else p("tl_stupne")
    x["tl_st"] = max(p("tl_stupne_samo"), tl) if x["konstr"] == "samo" else tl               # C31
    x["tl_boc"] = (n(v.get("tl_bocnice_mm")) / 1000 if n(v.get("tl_bocnice_mm")) > 0 else
                   p("tl_bocnice") if x["konstr"] == "samo" else x["tl_st"])                 # C32
    x["tl_pod"] = (n(v.get("tl_podstupnice_mm")) / 1000 if n(v.get("tl_podstupnice_mm")) > 0
                   else p("tl_podstupnice"))                                                 # C33
    x["k_tl_stupne"] = x["tl_st"] / 0.04                                                     # C34
    x["beh"] = x["stupne"] * x["b"]                                                          # C35
    x["L_sikm"] = math.sqrt(x["beh"] ** 2 + x["H"] ** 2)                                      # C36
    x["m2_stupne"] = ((x["stupne"] + x["zab"] * (p("zab_koef") - 1)) * B * x["d"] * x["k_tl_stupne"])   # C37
    x["podstup_ano"] = 1 if v.get("podstupnice") == "Ano" else 0                             # C38
    x["podstup_ks"] = x["podstup_ano"] * x["n_vysek"]                                        # C39
    x["m2_podstup"] = x["podstup_ks"] * B * x["h"] * x["tl_pod"] / 0.04                      # C40
    x["podesta_m2"] = x["podesty"] * ((2 * B + 0.1) * B if x["podesta_typ"] == 2 else B * B)   # C41
    x["m2_podesta"] = x["podesta_m2"] * (1 + (0 if x["obklad"] == 1 else p("podesta_ram")))  # C42
    x["m2_A"] = x["m2_stupne"] + x["m2_podstup"] + x["m2_podesta"]                           # C43
    # BOČNICE A NOSNÁ KONSTRUKCE
    delka_ramen = x["L_sikm"] + x["podesty"] * B
    x["schodnic"] = 2 if x["konstr"] == "dve" else 0                                         # C45
    x["m2_schodnice"] = x["schodnic"] * delka_ramen * p("schodnice_h") * x["tl_boc"] / 0.04   # C46
    boc = v.get("bocnice") or ""
    x["bocnic"] = 0 if x["konstr"] == "dve" else 2 if boc == "Obě" else 1 if boc in ("Levá", "Pravá") else 0  # C47
    x["bocnice_bm"] = x["bocnic"] * delka_ramen                                              # C48
    x["m2_bocnice"] = x["bocnice_bm"] * p("bocnice_h") * x["tl_boc"] / 0.04                  # C49
    x["m2_sloup"] = x["sloup"] * p("sloup_tocite")                                           # C50
    x["m2_S"] = x["m2_schodnice"] + x["m2_bocnice"] + x["m2_sloup"]                          # C51
    x["ocel_bm"] = x["L_sikm"] if x["konstr"] == "stred" else 0.0                            # C52
    x["kotvy_samo"] = x["stupne"] if x["konstr"] == "samo" else 0.0                          # C53
    # ZÁBRADLÍ, MADLO, OSVĚTLENÍ
    zab = v.get("zabradli") or ""
    x["zab_stran"] = 2 if zab == "Obě" else 1 if zab in ("Levé", "Pravé") else 0             # C55
    x["typ_zab"] = v.get("typ_zabradli") or "Dřevěné"                                        # C56
    x["zabradli_bm"] = x["zab_stran"] * delka_ramen + n(v.get("zabradli_patro")) / 1000       # C57
    x["zab_dr_bm"] = x["zabradli_bm"] if x["typ_zab"] == "Dřevěné" else 0.0                  # C58
    x["zab_komb_bm"] = x["zabradli_bm"] if x["typ_zab"] == "Kombinované" else 0.0            # C59
    x["m2_zabradli"] = x["zab_dr_bm"] * p("zabradli_dr_m2") + x["zab_komb_bm"] * p("zabradli_komb_m2")   # C60
    x["madlo_bm"] = delka_ramen if v.get("madlo") == "Ano" and x["zab_stran"] < 2 else 0.0    # C61
    x["m2_madlo"] = x["madlo_bm"] * p("madlo_m2")                                            # C62
    led = v.get("led") or ""
    x["led_pasek_bm"] = x["stupne"] * B if led == "LED pásek pod stupni" else 0.0           # C63
    x["led_body"] = roundup(x["stupne"] / p("led_rozestup", 2.0)) if led == "Bodová světla ve zdi" else 0.0   # C64
    x["led_ridici"] = 1 if x["led_pasek_bm"] > 0 or x["led_body"] > 0 else 0                # C65
    x["led_mist"] = x["stupne"] if x["led_pasek_bm"] > 0 else x["led_body"]                  # C66
    # SOUČTY
    x["m2_desky_ks"] = x["m2_A"] + x["m2_S"] + x["m2_zabradli"] + x["m2_madlo"]              # C68
    x["m2_desky"] = x["m2_desky_ks"] * x["ks"]                                               # C69
    x["prorez"] = p("prorez_masiv") if x["masiv"] == 1 else p("prorez_desky")                # C70
    x["povrch_ano"] = 0 if (v.get("povrch") or "") in ("", "Bez úpravy") else 1             # C71
    x["povrch_m2"] = x["povrch_ano"] * x["m2_desky"] * (p("povrch_k_obklad") if x["obklad"] == 1
                                                         else p("povrch_k"))                 # C72
    x["stupne_zak"] = x["stupne"] * x["ks"]                                                  # C73
    # VÝROBA, MONTÁŽ A DOPRAVA
    x["h_desky"] = ((x["stupne"] * pr("h_stupen") + x["zab"] * pr("h_stupen_zab")
                     + x["podstup_ks"] * pr("h_podstupnice") + x["schodnic"] * x["L_sikm"] * pr("h_schodnice_bm")
                     + x["podesty"] * pr("h_podesta") + x["bocnice_bm"] * pr("h_bocnice_bm")
                     + x["zab_dr_bm"] * pr("h_zabradli_dr_bm") + x["zab_komb_bm"] * pr("h_zabradli_komb_bm")
                     + x["madlo_bm"] * pr("h_madlo_bm"))
                    * x["ks"] * (pr("k_masiv_prace") if x["masiv"] == 1 else 1))            # C75
    x["h_povrch"] = x["povrch_m2"] * pr("h_m2_lak_schody")                                   # C76
    x["h_kompletace"] = (0.5 if x["obklad"] == 1 else 1) * x["ks"] * pr("h_kompletace_schody")   # C77
    x["montaz"] = 1 if v.get("montaz") == "S montáží" else 0                                 # C78
    x["h_mont_stupen"] = (pr("h_montaz_stupen_samo") if x["konstr"] == "samo" else
                          pr("h_montaz_stupen_obklad") if x["konstr"] == "obklad" else pr("h_montaz_stupen"))  # C79
    x["h_montaz"] = x["montaz"] * x["ks"] * (
        pr("h_montaz_zaklad") + x["stupne"] * x["h_mont_stupen"] + x["podstup_ks"] * 0.3
        + x["podesty"] * pr("h_montaz_podesta") + x["zabradli_bm"] * pr("h_montaz_zabradli_bm")
        + x["madlo_bm"] * pr("h_montaz_madlo_bm") + x["led_mist"] * pr("h_montaz_led"))     # C80
    x["demontaz"] = 1 if v.get("demontaz") == "Ano" else 0                                   # C81
    x["h_demontaz"] = x["demontaz"] * x["ks"] * pr("h_demontaz_schody")                      # C82
    x["osob"] = p("osob", 2.0)                                                               # C83
    hodin = x["h_montaz"] + x["h_demontaz"]
    x["mont_dny"] = roundup(hodin / (x["osob"] * pr("hod_den"))) if hodin > 0 else 0.0       # C84
    x["km_zadano"] = je(v.get("vzdalenost_km"))
    x["km"] = n(v.get("vzdalenost_km"))                                                      # C85
    # KONTROLA A DPH
    x["otvor_min"] = (p("podchod") + p("tl_stropu")) * x["b"] / x["h"]                        # C87
    x["kontrola_duvod"] = _kontrola(v, x, d)                                                 # C88
    x["kontrola_auto"] = 1 if x["kontrola_duvod"] else 0                                     # C89
    x["zamereni"] = 1 if p("zamereni_auto") == 1 else 0                                      # C90
    x["dph"] = (p("dph_snizena") if x["montaz"] == 1 and v.get("typ_stavby") != "Komerční stavba"
                else p("dph_zakladni"))                                                      # C91
    return x


def _kontrola(v, x, d):
    """Výpočet C88 – automatické důvody kontroly technikem."""
    p = d.p
    c = []
    if n(v.get("vyska_mm")) == 0:
        c.append("chybí konstrukční výška – počítáno s výchozí")
    if n(v.get("sirka_mm")) == 0:
        c.append("chybí šířka schodiště – počítáno s výchozí")
    if x["kontrola_tvar"] == 1:
        c.append(f"tvar {x['tvar']} – konstrukci navrhne technik")
    if "navrhněte" in str(v.get("konstrukce") or "").lower():
        c.append("konstrukci navrhne technik (počítáno jako bočnicové)")
    if x["konstr"] == "samo":
        c.append("samonosné stupně – ověřit nosnost zdi")
    if x["h"] > p("h_max"):
        c.append(f"výška stupně nad {text0(p('h_max') * 1000)} mm")
    if x["B"] < p("sirka_min"):
        c.append(f"šířka ramene pod {text0(p('sirka_min') * 1000)} mm")
    if n(v.get("otvor_sirka")) > 0 and n(v.get("otvor_sirka")) / 1000 < x["B"]:
        c.append("otvor ve stropě užší než schodiště")
    if (x["tvar"] == "Přímé" and x["obklad"] == 0 and n(v.get("otvor_delka")) > 0
            and n(v.get("otvor_delka")) / 1000 < x["otvor_min"]):
        c.append(f"krátký otvor ve stropě – ověřit podchodnou výšku (min. {fixed(x['otvor_min'], 1)} m)")
    if x["b_zad"] > 0 and (x["b_zad"] < p("b_min") - p("b_tol") or x["b_zad"] > p("b_max") + p("b_tol")):
        c.append(f"z půdorysné délky vychází hloubka stupně {text0(x['b_zad'] * 1000)} mm – ověřit délku nebo tvar")
    if x["L1"] > 0 and x["beh_zad"] == 0 and x["tvar"] in ("Do L s podestou", "Do L zabíhavé"):
        c.append("u schodiště do L chybí délka druhého ramene")
    if v.get("madlo") == "Ano" and x["zab_stran"] == 2:
        c.append("madlo na zeď nepočítáno – zábradlí je po obou stranách")
    if x["ramena"] == 1 and x["zab"] == 0 and x["H"] > p("vyska_max_rameno"):
        c.append("vysoké podlaží – zvážit podestu")
    if v.get("povrch") == "Moření + lak" and not v.get("odstin"):
        c.append("odstín moření nezvolen")
    if x["led_ridici"] == 1 and x["montaz"] == 1:
        c.append("LED – připojení elektrikářem (není v ceně)")
    if x["ks"] > 2:
        c.append("více schodišť – ověřit kapacitu")
    if x["zabradli_bm"] == 0:
        c.append("bez zábradlí – ověřit požadavky na bezpečnost")
    return "; ".join(c)[:500]


def radky_kalkulace(v, x, d):
    """List Kalkulace – automatické řádky (množství na zakázku)."""
    r = Radky(d)
    ks, pr = x["ks"], d.pr
    deska = "Deska|" + v["drevo_klic"]
    sv, sm = pr("sazba_vyroba"), pr("sazba_montaz")
    r.cenik("P01", "P", "Zaměření schodiště", "SL-009", x["zamereni"])
    r.cenik("P02", "P", "Výrobní dokumentace", "SL-010", d.p("projekt_ano"))
    r.volba("A01", "A", "Stupně", deska, x["m2_stupne"] * ks, x["prorez"])
    r.volba("A02", "A", "Podstupnice", deska, x["m2_podstup"] * ks, x["prorez"])
    r.volba("A03", "A", "Podesty vč. nosného rámu", deska, x["m2_podesta"] * ks, x["prorez"])
    r.volba("S01", "S", "Nosné bočnice (bočnicové schodiště)", deska, x["m2_schodnice"] * ks, x["prorez"])
    r.volba("S02", "S", "Krycí bočnice podél zdi", deska, x["m2_bocnice"] * ks, x["prorez"])
    r.volba("S03", "S", "Středový sloup točitého schodiště", deska, x["m2_sloup"] * ks, x["prorez"])
    r.cenik("C01", "C", "Ocelový středový nosník", "SC-001", x["ocel_bm"] * ks)
    r.cenik("C02", "C", "Skryté kotvení samonosných stupňů", "SC-002", x["kotvy_samo"] * ks)
    r.cenik("C03", "C", "Kotvení bočnic / nosníku a podesty", "SC-003", (0 if x["obklad"] == 1 else 1) * ks)
    r.volba("Z01", "Z", "Zábradlí – dřevo (madlo, sloupky, výplň)", deska, x["m2_zabradli"] * ks, x["prorez"])
    r.cenik("Z02", "Z", "Dřevěné zábradlí – kování a kotvení", "ZA-000", x["zab_dr_bm"] * ks)
    r.volba("N01", "N", "Zábradlí – subdodávka dle typu", "Zábradlí|" + x["typ_zab"],
            (0 if x["typ_zab"] == "Dřevěné" else x["zabradli_bm"]) * ks)
    r.volba("M01", "M", "Madlo – dřevo", deska, x["m2_madlo"] * ks, x["prorez"])
    r.cenik("M02", "M", "Madlo – konzoly a kotvení", "MD-001", x["madlo_bm"] * ks)
    r.cenik("O01", "O", "LED pásek v profilu pod stupni", "LE-001", x["led_pasek_bm"] * ks)
    r.cenik("O02", "O", "Bodová LED světla do zdi", "LE-002", x["led_body"] * ks)
    r.cenik("O03", "O", "Zdroj a řídicí jednotka s čidly", "LE-003", x["led_ridici"] * ks)
    stupne_podesty = x["stupne"] + x["podesty"]
    r.cenik("B01", "B", "Spojovací materiál, protihlukové podložky", "SC-004",
            (0 if x["obklad"] == 1 else stupne_podesty) * ks)
    r.cenik("B02", "B", "Lepidlo a vyrovnání pro obklad betonu", "SC-005",
            (stupne_podesty if x["obklad"] == 1 else 0) * ks)
    r.volba("E01", "E", "Povrchová úprava – materiál", "Povrch schody|" + (v.get("povrch") or ""), x["povrch_m2"])
    r.prace("E02", "E", "Povrchová úprava – práce", x["h_povrch"], "h", sv)
    r.prace("G01", "G", "Výroba stupňů, bočnic, podest, zábradlí (CNC, broušení)", x["h_desky"], "h", sv)
    r.prace("G02", "G", "Zkušební sestavení a balení", x["h_kompletace"], "h", sv)
    r.prace("G03", "G", "Příprava výroby, 3D model, CNC data", pr("h_priprava_schody"), "h", sv)
    r.prace("H01", "H", "Montáž schodiště, zábradlí, madla a osvětlení", x["h_montaz"], "h", sm)
    r.prace("X01", "X", "Demontáž původního schodiště", x["h_demontaz"], "h", sm)
    r.cenik("X02", "X", "Odvoz a likvidace odpadu", "SL-004", x["demontaz"])
    r.prace("I01", "I", "Doprava dodávkou", x["km"] * 2, "km", pr("kc_km_dodavka"))
    r.prace("L01", "L", "Diety / stravné", x["mont_dny"] * x["osob"], "os.den", pr("dieta"))
    r.prace("L02", "L", "Ubytování",
            max(0.0, x["mont_dny"] - 1) * x["osob"] if x["km"] > pr("ubyt_km") else 0.0, "os.noc", pr("ubytovani"))
    r.cenik("J01", "J", "Obal – paušál na zakázku", "OB-002", ks)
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
    k = x["konstr"]
    konstr = (f"{x['nazev']}" + (f" – {text0(x['ks'])} ks" if x["ks"] > 1 else "")
              + f", konstrukční výška {mm(x['H'])} mm, šířka ramene {mm(x['B'])} mm"
              + f", {text0(x['stupne'])} stupňů (výška {mm(x['h'])} mm, hloubka {mm(x['b'])} mm)"
              + (f", z toho {text0(x['zab'])} zabíhavých" if x["zab"] > 0 else "")
              + (", podesta" if x["podesty"] > 0 else "")
              + ("; obklad stávajícího betonového schodiště" if k == "obklad" else
                 "; ocelový středový nosník s práškovým lakem" if k == "stred" else
                 "; samonosné stupně kotvené do nosné zdi" if k == "samo" else
                 f"; bočnicové – stupně zapuštěné mezi dvě bočnice tl. {mm(x['tl_boc'])} mm")
              + (", středový sloup" if x["sloup"] == 1 else "")
              + f"; {(v.get('drevo') or 'dub').lower()} – {(v.get('zpracovani') or 'spárovka průběžná').lower()}"
              + f", stupně tl. {mm(x['tl_st'])} mm"
              + (f", podstupnice tl. {mm(x['tl_pod'])} mm" if x["podstup_ano"] == 1 else "")
              + (f", krycí bočnice tl. {mm(x['tl_boc'])} mm "
                 + ("z obou stran" if x["bocnic"] == 2 else f"{(v.get('bocnice') or '').lower()} strana")
                 if x["bocnic"] > 0 else "")
              + ". " + ("Přesné opracování na CNC, lepení na vyrovnaný podklad." if x["obklad"] == 1 else
                        "Výroba na pětiosém CNC centru, zkušební sestavení v dílně, balení."))
    if x["zabradli_bm"] == 0:
        zabradli = ""
    else:
        patro = n(v.get("zabradli_patro"))
        zabradli = (f"{x['typ_zab']} zábradlí"
                    + ((" po obou stranách schodiště" if x["zab_stran"] == 2 else
                        f" – {(v.get('zabradli') or '').lower().replace('é', 'á')} strana schodiště")
                       if x["zab_stran"] > 0 else "")
                    + (((" a" if x["zab_stran"] > 0 else "") + f" v patře kolem otvoru ({fixed(patro / 1000, 1)} m)")
                       if patro > 0 else "")
                    + f", celkem {fixed(x['zabradli_bm'], 1)} bm"
                    + (", bezpečnostní sklo VSG" if x["typ_zab"] == "Skleněné" else
                       ", ocel s práškovým lakem" if x["typ_zab"] == "Kovové" else
                       ", dřevěné madlo a sloupky s kovovou výplní" if x["typ_zab"] == "Kombinované" else
                       ", madlo, sloupky a výplň ze dřeva") + ".")
    madlo = "" if x["madlo_bm"] == 0 else f"Dřevěné madlo na zeď {fixed(x['madlo_bm'], 1)} bm na kovových konzolách."
    if x["led_ridici"] == 0:
        led = ""
    else:
        led = ((f"LED pásek v hliníkovém profilu pod každým stupněm ({fixed(x['led_pasek_bm'], 1)} bm)"
                if x["led_pasek_bm"] > 0 else f"{text0(x['led_body'])} bodových LED světel ve zdi")
               + ", zdroj a řídicí jednotka s pohybovými čidly. Připojení na elektroinstalaci zajistí elektrikář.")
    if x["povrch_ano"] == 0:
        povrch = ""
    else:
        povrch = ((v.get("povrch") or "")
                  + (f" – odstín {v['odstin'].lower()}" if v.get("povrch") == "Moření + lak" and v.get("odstin")
                     else "")
                  + f" s odolností pro pochozí plochy, {fixed(x['povrch_m2'], 1)} m² povrchu, broušení mezivrstev.")
    demontaz = "" if x["demontaz"] == 0 else "Demontáž původního schodiště, odvoz a likvidace odpadu."
    doprava = f"Doprava dodávkou na místo ({text0(x['km'])} km), vynesení a vybalení."
    if x["montaz"] == 0:
        montaz = ""
    else:
        montaz = ("Montáž " + ("schodišť" if x["ks"] > 1 else "schodiště")
                  + (", zábradlí" if x["zabradli_bm"] > 0 else "") + (", madla" if x["madlo_bm"] > 0 else "")
                  + (" a osvětlení" if x["led_ridici"] == 1 else "")
                  + f" u zákazníka, {text0(x['osob'])} montážníci, předpoklad {text0(x['mont_dny'])} pracovní"
                  + (" dny" if x["mont_dny"] > 1 else " den") + ", odvoz obalů.")
    return {
        1: "Zaměření prostoru schodiště a konzultace technikem WOOD FORTE.",
        2: "3D model schodiště, výkresy a data pro CNC výrobu.",
        3: konstr, 4: zabradli, 5: madlo, 6: led, 7: povrch, 8: demontaz, 9: doprava, 10: montaz,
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
    nab = zaklad.nabidka(NABIDKA, popisy, polozky, sekce, souhrn, d, nabidka_korekce)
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
    vyroba_h = x["h_desky"] + x["h_povrch"] + x["h_kompletace"] + d.pr("h_priprava_schody")
    konstrukce = {"obklad": "obklad betonu", "stred": "na středovém ocelovém nosníku",
                  "samo": "samonosné do zdi"}.get(x["konstr"], "bočnicové")
    vystup = {
        "cena_bez_dph": celkem,
        "cena_stupen_bez_dph": celkem / x["stupne_zak"] if x["stupne_zak"] else 0.0,
        "cena_na": {"hodnota": celkem / x["stupne_zak"] if x["stupne_zak"] else 0.0, "jednotka": "stupeň"},
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "cena_konstrukce_bez_dph": ceny[3], "cena_zabradli_bez_dph": ceny[4], "cena_doprava_bez_dph": ceny[9],
        "cena_montaz_bez_dph": ceny[10],
        "porizovaci_naklady": souhrn["naklady"], "mala_zakazka_min_zisk": souhrn["min_zisk"],
        "mala_zakazka_navyseni": souhrn["navyseni"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "tvar_vypocet": x["tvar"], "konstrukce_vypocet": konstrukce, "pocet_schodist": x["ks"],
        "stupnu": x["stupne"],
        "rozmery": (f"H {text0(x['H'] * 1000)} mm, šířka {text0(x['B'] * 1000)} mm, stupeň "
                    f"{text0(x['h'] * 1000)} × {text0(x['b'] * 1000)} mm"),
        "zabradli_bm": x["zabradli_bm"] * x["ks"], "desky_m2": x["m2_desky"],
        "drevo_vypocet": v["drevo_klic"].replace("|", ", "),
        "tloustky": (f"stupně {text0(x['tl_st'] * 1000)} mm, bočnice {text0(x['tl_boc'] * 1000)} mm, "
                     f"podstupnice {text0(x['tl_pod'] * 1000)} mm"),
        "hloubka_stupne": round_half_up(x["b"] * 1000), "tl_stupne_mm": round_half_up(x["tl_st"] * 1000),
        "tl_bocnice_mm": round_half_up(x["tl_boc"] * 1000), "tl_podstupnice_mm": round_half_up(x["tl_pod"] * 1000),
        "montaznici": x["osob"], "montaz_dny": x["mont_dny"], "vyroba_h": vyroba_h,
        "ai_doplneno": ai_doplneno, "ai_rozpory": ai_rozpory,
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Schodiště", "hodnota": f"{text0(x['stupne'])} stupňů",
             "pod": f"{x['tvar']}, {konstrukce}" + (f", {text0(x['ks'])} ks" if x["ks"] > 1 else "")},
            {"nadpis": "Stupeň", "hodnota": f"{text0(x['h'] * 1000)} × {text0(x['b'] * 1000)} mm",
             "pod": f"výška {text0(x['H'] * 1000)} mm, šířka ramene {text0(x['B'] * 1000)} mm"},
            {"nadpis": "Desky", "hodnota": f"{fixed(x['m2_desky'], 1)} m²",
             "pod": f"ekv. tl. 40 mm, {v['drevo_klic'].replace('|', ', ').lower()}"},
            {"nadpis": "Výroba a montáž", "hodnota": f"{fixed(vyroba_h, 0)} h",
             "pod": (f"montáž {text0(x['mont_dny'])} dní, {text0(x['osob'])} os." if x["montaz"]
                     else "bez montáže")},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
