"""Kalkulační engine – CARPORT.

Přepis matice „WF_Sablona_Kalkulace_Carport“ (listy Statika, Výpočet, Kalkulace, Nabídka, Výstup) ve verzi,
se kterou se počítaly nabídky OWF-26-0060 / 0061 (doprava od 8. 12. 2026: paušály za dodávky + celkový nájezd
čety, ubytování ručně), doplněné o blok AI ze šablony v3 (lešení, demontáž, svah, kotvy do zateplení – sekce M).
Komentáře u veličin odkazují na buňky matice.

Pravidla aplikace (stejně jako u krovu):
- prázdný počet montážníků = bez práce na stavbě (montáž, zemní práce, vedlejší práce, stravné, doprava čety),
- prázdný celkový nájezd = doprava čety se nepočítá,
- krytina se počítá jen u konkrétního typu (prázdná / „Zatím nevím“ = krytina, podklad, vruty, pokládka a její
  doprava nejsou v ceně; pro předběžnou statiku se bere tíha „Zatím nevím“).
"""
import math

from .excel import fixed, n, roundup, text0
from .zaklad import Data, Radky, dph_sazba, je, osob_navrh, vycet, vypnute_radky
from . import zaklad

PRODUKT = "carport"

PLOCHA = "Plochá (min. sklon)"
NEURCENA = ("", "Zatím nevím")
BSH = "BSH lepený"

SEKCE = [
    ("P", "Zaměření a projekt", "k_P", 1.0),
    ("A", "Dřevěná konstrukce carportu", "k_A", 1.5),
    ("B", "Spojovací a kotevní materiál", "k_B", 1.2),
    ("C", "Zemní práce a betonové patky", "k_C", 1.5),
    ("D", "Střešní krytina a klempířské prvky", "k_D", 1.3),
    ("E", "Povrchová úprava dřeva", "k_E", 1.3),
    ("F", "Doplňky", "k_F", 1.3),
    ("G", "Výroba a příprava konstrukce", "k_G", 1.5),
    ("H", "Montáž carportu na místě", "k_H", 1.35),
    ("M", "Vedlejší práce a zařízení staveniště", "k_M", 1.2),
    ("I", "Doprava materiálu na místo stavby", "k_I", 1.0),
    ("L", "Doprava pracovníků na montáž", "k_L", 1.0),
    ("J", "Balení a ochrana materiálu", "k_J", 1.0),
    ("K", "Ostatní služby", "k_K", 1.0),
]
BEZ_NAVYSENI = {"P", "I", "L"}

NABIDKA = [
    (1, "Zaměření stavby", ("radek", ["P01"]), False),
    (2, "Projekt na výrobu", ("radek", ["P02"]), False),
    (3, "Projekt pro stavební povolení", ("radek", ["P03"]), False),
    (4, "Dřevěná konstrukce carportu", ("sekce", ["A"]), True),
    (5, "Spojovací a kotevní materiál", ("sekce", ["B"]), True),
    (6, "Zemní práce a betonové patky", ("sekce", ["C"]), True),
    (7, "Střešní krytina a klempířské prvky", ("sekce", ["D"]), True),
    (8, "Povrchová úprava dřeva", ("sekce", ["E"]), True),
    (9, "Doplňky", ("sekce", ["F"]), True),
    (10, "Zpracování dřeva, výroba a balení", ("sekce", ["G", "J", "K"]), True),
    (11, "Montáž carportu na místě", ("sekce", ["H"]), True),
    (12, "Vedlejší práce a zařízení staveniště", ("sekce", ["M"]), True),
    (13, "Doprava materiálu", ("sekce", ["I"]), False),
    (14, "Doprava pracovníků na montáž", ("sekce", ["L"]), False),
]

SKUPINY_NABIDKY = [
    ("Příprava a projekt", [1, 2, 3]),
    ("Konstrukce carportu", [4, 5, 6, 8, 10]),
    ("Střecha a doplňky", [7, 9]),
    ("Montáž a práce na stavbě", [11, 12]),
    ("Doprava", [13, 14]),
]

# Vypnuté řádky kalkulace → které veličiny popisu nabídky se tím ruší
TEXT_VYPNUTO = {
    "A03": ["nvaz_ks"], "D04": ["okapy"], "D05": ["okapy"], "D08": ["lem_bm"], "D01": ["krytina_urcena"],
    "F01": ["d_zadni"], "F02": ["d_bocni"], "F03": ["sklad"], "F04": ["sklad"], "F05": ["podhled_m2"],
    "F06": ["fve_ano"], "H06": ["ubytovani"], "M01": ["leseni"], "M02": ["demontaz"], "M03": ["demontaz"],
}

# Tabulka kandidátů průřezů (list Statika A95:D129): typ (K = krokve, V = vaznice / příčle), materiál, b, h [mm]
KANDIDATI = [
    ("K", "masiv", 60, 160), ("K", "masiv", 80, 160), ("K", "masiv", 60, 200), ("K", "masiv", 80, 200),
    ("K", "masiv", 100, 200), ("K", "masiv", 80, 240), ("K", "masiv", 100, 240), ("K", "masiv", 120, 240),
    ("K", "BSH", 80, 240), ("K", "BSH", 100, 240), ("K", "BSH", 100, 280), ("K", "BSH", 120, 280),
    ("K", "BSH", 120, 320), ("K", "BSH", 140, 360),
    ("V", "masiv", 120, 200), ("V", "masiv", 140, 200), ("V", "masiv", 160, 200), ("V", "masiv", 120, 240),
    ("V", "masiv", 140, 240), ("V", "masiv", 160, 240), ("V", "masiv", 200, 240),
    ("V", "BSH", 120, 240), ("V", "BSH", 140, 240), ("V", "BSH", 120, 280), ("V", "BSH", 140, 280),
    ("V", "BSH", 160, 280), ("V", "BSH", 140, 320), ("V", "BSH", 160, 320), ("V", "BSH", 200, 320),
    ("V", "BSH", 160, 360), ("V", "BSH", 200, 360), ("V", "BSH", 200, 400), ("V", "BSH", 240, 400),
    ("V", "BSH", 200, 480), ("V", "BSH", 240, 480),
]


def _tab(d, tabulka, klic, vychozi):
    hodnota = d.param.get(f"{tabulka}|{klic}")
    return n(hodnota) if hodnota is not None else vychozi


VYCHOZI_MATERIAL = "KVH smrk"


def priprav_vstupy(vstupy, d):
    """Interní vstupy listu Vstupy: sněhová oblast, oplechování, materiál nosníků, typ zastřešení."""
    v = dict(vstupy)
    pudorys = n(v.get("delka_mm")) * n(v.get("sirka_mm")) / 1e6
    if not v.get("snehova_oblast"):                                                      # Vstupy E41
        v["snehova_oblast"] = d.p("snih_velke", "III") if pudorys > d.p("snih_prah_m2", 20) else d.p("snih_male", "II")
    v.setdefault("oplechovani", "Ano")                                                   # Vstupy E28
    if not v.get("oplechovani"):
        v["oplechovani"] = "Ano"
    if not v.get("nosniky_mat"):
        v["nosniky_mat"] = "Automaticky"                                                 # Vstupy E34
    v["typ_zastreseni"] = "Pevná střecha"                                                # Vstupy E21
    if not v.get("material"):                     # klient materiál nevybral → řezivo se ocení jako KVH smrk (kontrola)
        v["material"], v["_material_vychozi"] = VYCHOZI_MATERIAL, True
    return v


def _vyuziti(L, g, q, nb, Pg, Ps, b, h, mat, p):
    """Využití průřezu: max(ohyb MSÚ 1,35 g + 1,5 s; konečný průhyb ÷ L/w_lim) – list Statika, sloupce J/M/P/S."""
    if L <= 0:
        return 0.0
    W = b * h ** 2 / 6
    I = b * h ** 3 / 12
    fmd = p["fmd_b"] if mat == "BSH" else p["fmd_m"]
    E = p["E_bsh"] if mat == "BSH" else p["E_masiv"]
    gw = b * h / 1e6 * (p["rho_bsh"] if mat == "BSH" else p["rho_masiv"])
    nb = int(nb)
    k_m = (0, 0.25, 1 / 3, 0.5, nb / 8)[min(nb, 4)]
    k_w = (0, 1 / 48, 23 / 648, 19 / 384, 5 * nb / 384)[min(nb, 4)]
    ohyb = ((1.35 * (g + gw) + 1.5 * q) * L ** 2 / 8 + k_m * (1.35 * Pg + 1.5 * Ps) * 1000 * L) / W / fmd
    pruhyb = (5 * L ** 4 * ((g + gw) * (1 + p["kdef"]) + q) / (384 * E * I)
              + k_w * L ** 3 * 1000 * (Pg * (1 + p["kdef"]) + Ps) / (E * I)) / (L / p["w_lim"])
    return max(ohyb, pruhyb)


def statika(v, d):
    """List Statika – předběžný návrh průřezů krokví, vaznic a příčlí (nejmenší vyhovující, masiv → BSH)."""
    p = d.p
    s = {}
    s["sL"] = n(v.get("delka_mm")) / 1000                                                # C6
    s["sW"] = n(v.get("sirka_mm")) / 1000                                                # C7
    s["sp"] = p("presah")                                                                # C8
    tvar = v.get("tvar_strechy") or ""
    s["ssklon"] = p("sklon_plocha") if tvar == PLOCHA else (p("sklon_default") if n(v.get("sklon_st")) == 0
                                                             else n(v.get("sklon_st")))  # C9
    s["scos"] = math.cos(math.radians(s["ssklon"]))                                       # C10
    s["ssedl"] = 1 if tvar in ("Sedlová", "Valbová") else 0                               # C11
    s["snL"] = roundup(s["sL"] / p("max_rozpeti")) + 1                                    # C12
    s["snW"] = roundup(s["sW"] / p("sirka_bez_stojky")) + 1                               # C13
    pul = s["sW"] / 2 if s["ssedl"] == 1 else s["sW"]
    s["sstr"] = max(0, roundup(pul / p("krok_max")) - 1)                                  # C14
    s["snb"] = s["sstr"] * (1 + s["ssedl"]) + s["ssedl"]                                  # C15
    s["span_k"] = pul / (s["sstr"] + 1)                                                   # C16
    s["span_v"] = s["sL"] / (s["snL"] - 1) if s["snL"] > 1 else 0.0                       # C17
    s["span_p"] = s["sW"] / (s["snW"] - 1) if s["snW"] > 1 else 0.0                       # C18
    s["s_k"] = _tab(d, "snehova_oblast.s_k", v.get("snehova_oblast") or "", 1.0)          # C20
    s["s_roof"] = p("mu_snih") * s["s_k"]                                                 # C21
    s["g_kryt"] = _tab(d, "tiha_krytiny_vc_podkladu.g", v.get("krytina") or "", 0.4)      # C22
    s["g_roof"] = ((s["g_kryt"] + p("g_konstr") + (p("g_podhled") if v.get("podhled") == "Palubkový podhled" else 0)
                    + (p("g_fve") if str(v.get("fve") or "")[:3] == "Ano" else 0)) / s["scos"])   # C23
    s["sol"] = 0 if v.get("material") == BSH else 1                                       # C24
    s["solV"] = 0 if (v.get("material") == BSH or v.get("nosniky_mat") == BSH) else 1     # C25
    s["fmd_m"] = p("kmod") * p("fmk_masiv") / p("gM_masiv")                               # C26
    s["fmd_b"] = p("kmod") * p("fmk_bsh") / p("gM_bsh")                                   # C27
    roztec = p("roztec_krokvi")
    nosniky = {
        # klíč: (L mm, g, q, počet břemen, Pg, Ps)                                      C29–C53
        "k": (s["span_k"] * 1000, s["g_roof"] * roztec, s["s_roof"] * roztec, 0, 0.0, 0.0),
        "v": (s["span_v"] * 1000, s["g_roof"] * (s["span_k"] / 2 + s["sp"]), s["s_roof"] * (s["span_k"] / 2 + s["sp"]),
              0, 0.0, 0.0),
        "s": (s["span_v"] * 1000 if s["snb"] > 0 else 0.0, s["g_roof"] * s["span_k"], s["s_roof"] * s["span_k"],
              0, 0.0, 0.0),
    }
    pol = 1 if s["snL"] > 2 else 0.5
    nosniky["p"] = (s["span_p"] * 1000, 0.0, 0.0, s["snb"], nosniky["s"][1] * s["span_v"] * pol,
                    nosniky["s"][2] * s["span_v"] * pol)
    for klic, (L, g, q, nb, Pg, Ps) in nosniky.items():                                   # C29–C53 (pro kontrolu)
        s[f"L_{klic}"], s[f"g_{klic}"], s[f"q_{klic}"] = L, g, q
        s[f"n_{klic}"], s[f"Pg_{klic}"], s[f"Ps_{klic}"] = nb, Pg, Ps
    s["trib_v"] = s["span_k"] / 2 + s["sp"]
    pp = {"fmd_m": s["fmd_m"], "fmd_b": s["fmd_b"], "E_masiv": p("E_masiv"), "E_bsh": p("E_bsh"),
          "rho_masiv": p("rho_masiv"), "rho_bsh": p("rho_bsh"), "kdef": p("kdef"), "w_lim": p("w_lim")}
    limit = p("vyuziti_max")
    for klic, (typ, masiv_ok, vychozi) in {"k": ("K", s["sol"], 14), "v": ("V", s["solV"], 35),
                                           "s": ("V", s["solV"], 35), "p": ("V", s["solV"], 35)}.items():
        util = [_vyuziti(*nosniky[klic], b, h, mat, pp) for _, mat, b, h in KANDIDATI]
        radek = next((i for i, (t, mat, _, _) in enumerate(KANDIDATI)
                      if t == typ and mat == "masiv" and masiv_ok == 1 and util[i] <= limit), None)
        if radek is None:
            radek = next((i for i, (t, mat, _, _) in enumerate(KANDIDATI)
                          if t == typ and mat == "BSH" and util[i] <= limit), vychozi - 1)
        _, mat, b, h = KANDIDATI[radek]
        s[f"{klic}_row"] = radek + 1
        s[f"{klic}_b"] = b / 1000
        s[f"{klic}_h"] = h / 1000
        s[f"{klic}_mat"] = BSH if mat == "BSH" else (v.get("material") or "")
        s[f"{klic}_util"] = util[radek]
        s[f"{klic}_ok"] = 1 if util[radek] <= limit else 0
    s["stat_ok"] = 1 if all(s[f"{k}_ok"] == 1 for k in "kvsp") else 0                      # C80
    return s


def vypocet(v, d):
    """List Výpočet (s listem Statika). Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    s = statika(v, d)
    x = {"statika": s}
    tvar = v.get("tvar_strechy") or ""
    x["L"] = n(v.get("delka_mm")) / 1000                                                  # C6
    x["W"] = n(v.get("sirka_mm")) / 1000                                                  # C7
    if n(v.get("vyska_mm")) > 0:                                                          # C8
        x["H"] = n(v.get("vyska_mm")) / 1000
    elif n(v.get("vyska_celkova_mm")) > 0:
        uhel = math.radians(p("sklon_default") if n(v.get("sklon_st")) == 0 else n(v.get("sklon_st")))
        sirka = n(v.get("sirka_mm")) / (2000 if tvar in ("Sedlová", "Valbová") else 1000)
        x["H"] = (n(v.get("vyska_celkova_mm")) / 1000 - s["v_h"] - sirka * math.tan(uhel)
                  - s["k_h"] / math.cos(uhel))
    else:
        x["H"] = 2.4
    x["p"] = p("presah")                                                                  # C9
    x["pudorys"] = x["L"] * x["W"]                                                        # C10
    x["sklon"] = p("sklon_plocha") if tvar == PLOCHA else (p("sklon_default") if n(v.get("sklon_st")) == 0
                                                          else n(v.get("sklon_st")))     # C11
    x["cos"] = math.cos(math.radians(x["sklon"]))                                         # C12
    x["pevna"] = 1                                                                        # C13
    x["montaz_poptana"] = 1 if v.get("dodavka") == "Dodávka s montáží" else 0
    x["ceta"] = 1 if n(v.get("montazniku")) > 0 else 0
    x["montaz"] = x["montaz_poptana"] * x["ceta"]                                         # C14
    typ = v.get("typ_carportu") or ""
    napojeni = str(v.get("napojeni") or "")
    x["prist"] = 1 if (typ == "Přistavěný k domu" and napojeni[:5] != "Čelem") else 0      # C16
    x["prist_c"] = 1 if (typ == "Přistavěný k domu" and napojeni[:5] == "Čelem") else 0    # C17
    x["rady"] = 1 if x["prist"] == 1 else 2                                               # C18
    x["n_L"] = roundup(x["L"] / p("max_rozpeti")) + 1                                     # C19
    x["n_W"] = roundup(x["W"] / p("sirka_bez_stojky")) + 1                                # C20
    x["sloupy_auto"] = (x["n_L"] + 2 * max(0, x["n_W"] - 2) if x["prist"] == 1
                        else 2 * x["n_L"] + 2 * x["n_W"] - 4)                             # C21
    x["sloupy"] = n(v.get("pocet_sloupu")) if n(v.get("pocet_sloupu")) > 0 else x["sloupy_auto"]   # C22
    x["a"] = _tab(d, "profil_sloupu.strana_profilu", v.get("profil_sloupu") or "", 140) / 1000     # C23
    x["l_sloup"] = x["H"] + p("rezerva_sloup") + n(v.get("ai_svah_cm")) / 200              # C24
    x["m3_sloupy"] = x["sloupy"] * x["a"] * x["a"] * x["l_sloup"]                           # C25
    x["vaz_ks"] = x["rady"]                                                               # C27
    x["vaz_l"] = x["L"] + 2 * x["p"]                                                      # C28
    x["m3_vaz"] = x["vaz_ks"] * x["vaz_l"] * s["v_b"] * s["v_h"]                          # C29
    x["nvaz_ks"] = 1 if x["prist"] + x["prist_c"] > 0 else 0                              # C30
    x["nvaz_l"] = x["W"] + 2 * x["p"] if x["prist_c"] == 1 else x["L"] + 2 * x["p"]       # C31
    x["m3_nvaz"] = x["nvaz_ks"] * x["nvaz_l"] * p("nvaz_b") * p("nvaz_h")                 # C32
    x["krok_ks"] = roundup((x["L"] + 2 * x["p"]) / p("roztec_krokvi")) + 1                # C33
    x["krok_l"] = (x["W"] + 2 * x["p"]) / x["cos"] * (p("koef_valba") if tvar == "Valbová" else 1)   # C34
    x["m3_krok"] = x["krok_ks"] * x["krok_l"] * s["k_b"] * s["k_h"]                       # C35
    x["sedl"] = x["pevna"] if tvar in ("Sedlová", "Valbová") else 0                       # C36
    pul = x["W"] / 2 if x["sedl"] == 1 else x["W"]
    x["str_ks"] = roundup(pul / p("krok_max")) - 1                                        # C37
    x["str_ks2"] = 2 * max(0, x["str_ks"]) if x["sedl"] == 1 else max(0, x["str_ks"])      # C38
    x["pric_ks"] = x["n_L"] - x["prist_c"]                                                # C39
    x["m3_pric"] = x["pric_ks"] * x["W"] * s["p_b"] * s["p_h"]                            # C40
    x["m3_str"] = x["str_ks2"] * x["vaz_l"] * s["s_b"] * s["s_h"]                         # C41
    tan = math.tan(math.radians(x["sklon"]))
    x["sl_str_h"] = 0.5 * pul * tan + 0.1 if x["str_ks2"] > 0 else 0                      # C42
    x["m3_slstr"] = x["str_ks2"] * x["pric_ks"] * x["sl_str_h"] * p("sloupek_hreb") ** 2   # C43
    x["hreb_ks"] = x["sedl"]                                                              # C44
    x["m3_hreb"] = x["hreb_ks"] * x["vaz_l"] * s["s_b"] * s["s_h"]                        # C45
    x["sl_h"] = x["sedl"] * (x["W"] / 2 * tan + 0.1)                                      # C46
    x["m3_slh"] = x["sedl"] * x["pric_ks"] * x["sl_h"] * p("sloupek_hreb") ** 2           # C47
    x["rohy"] = 2 if x["prist"] == 1 else 4                                               # C48
    x["pasky_ks"] = (min(x["sloupy"], x["rohy"]) * p("pasky_roh")
                     + max(0, x["sloupy"] - x["rohy"]) * p("pasky_mezi"))                 # C49
    x["m3_pasky"] = x["pasky_ks"] * p("pasek_delka") * p("pasek_profil") ** 2              # C50
    x["lam_ks"] = 0                                                                       # C51
    x["m3_lam"] = 0.0                                                                     # C52
    x["m3_celkem"] = (x["m3_sloupy"] + x["m3_vaz"] + x["m3_nvaz"] + x["m3_krok"] + x["m3_pasky"] + x["m3_lam"]
                      + x["m3_pric"] + x["m3_hreb"] + x["m3_slh"] + x["m3_str"] + x["m3_slstr"])   # C53
    x["koef_tvar"] = _tab(d, "tvar_strechy.koef_plochy", tvar, 1.0)                       # C55
    x["plocha_st"] = (x["L"] + 2 * x["p"]) * (x["W"] + 2 * x["p"]) / x["cos"] * x["koef_tvar"]   # C56
    x["krytina_urcena"] = 0 if (v.get("krytina") or "") in NEURCENA else 1
    x["plocha_krytiny"] = x["plocha_st"] * x["pevna"] * x["krytina_urcena"]               # C57
    x["povrch_m2"] = (x["sloupy"] * x["l_sloup"] * 4 * x["a"]
                      + x["vaz_ks"] * x["vaz_l"] * 2 * (s["v_b"] + s["v_h"])
                      + x["nvaz_ks"] * x["nvaz_l"] * 2 * (p("nvaz_b") + p("nvaz_h"))
                      + x["krok_ks"] * x["krok_l"] * 2 * (s["k_b"] + s["k_h"])
                      + x["pasky_ks"] * p("pasek_delka") * 4 * p("pasek_profil")
                      + x["pric_ks"] * x["W"] * 2 * (s["p_b"] + s["p_h"])
                      + x["hreb_ks"] * x["vaz_l"] * 2 * (s["s_b"] + s["s_h"])
                      + x["sedl"] * x["pric_ks"] * x["sl_h"] * 4 * p("sloupek_hreb")
                      + x["str_ks2"] * x["vaz_l"] * 2 * (s["s_b"] + s["s_h"])
                      + x["str_ks2"] * x["pric_ks"] * x["sl_str_h"] * 4 * p("sloupek_hreb"))   # C58
    x["ok_str_L"] = _tab(d, "tvar_strechy.okapove_strany_podel_delky", tvar, 1.0)          # C60
    x["ok_str_W"] = _tab(d, "tvar_strechy.okapove_strany_podel_sirky", tvar, 0.0)          # C61
    x["okapy"] = 1 if (v.get("okapy") == "Ano" and x["pevna"] == 1) else 0                 # C62
    okapove = x["ok_str_L"] * (x["L"] + 2 * x["p"]) + x["ok_str_W"] * (x["W"] + 2 * x["p"])
    x["zlab_bm"] = x["okapy"] * okapove                                                    # C63
    x["svody_ks"] = x["okapy"] * (x["ok_str_L"] + x["ok_str_W"])                           # C64
    x["svod_bm"] = x["svody_ks"] * (x["H"] + p("svod_navic"))                              # C65
    x["oplech"] = 1 if (v.get("oplechovani") == "Ano" and x["pevna"] == 1) else 0          # C66
    x["lem_stit"] = 0 if tvar == "Valbová" else 2 * (x["W"] + 2 * x["p"]) / x["cos"]       # C67
    x["lem_horni"] = (x["L"] + 2 * x["p"] if tvar in ("Pultová", PLOCHA, "Sedlová")
                      else max(0, x["L"] - x["W"]) + 2.1 * x["W"])                          # C68
    x["lem_okap"] = 0 if x["okapy"] == 1 else okapove                                      # C69
    x["lem_bm"] = x["oplech"] * (x["lem_stit"] + x["lem_horni"] + x["lem_okap"])           # C70
    x["haky_ks"] = (roundup(x["zlab_bm"] / p("roztec_haku")) + x["okapy"] * (x["ok_str_L"] + x["ok_str_W"])
                    if x["zlab_bm"] > 0 else 0)                                            # C71
    x["kotvy_ks"] = roundup(x["nvaz_l"] / p("roztec_kotev")) + 1 if x["nvaz_ks"] > 0 else 0    # C72
    x["koef_spoj"] = p("koef_tesar") if v.get("spoje") == "Tesařské" else 1                # C73
    x["sklad"] = 1 if typ == "Se skladem / kůlnou" else 0                                  # C75
    x["sklad_d"] = max(p("sklad_hloubka_min"), n(v.get("sklad_m2")) / x["W"]) if x["sklad"] and x["W"] else 0   # C76
    steny = v.get("steny") or ""
    x["d_zadni"] = 1 if steny in ("Zadní stěna", "Zadní + boční") else 0                  # C77
    x["d_bocni"] = 1 if steny in ("Boční stěna", "Zadní + boční") else 0                  # C78
    x["stena_zadni_m2"] = x["d_zadni"] * x["W"] * x["H"]                                   # C79
    x["stena_bocni_m2"] = x["d_bocni"] * x["L"] * x["H"]                                   # C80
    x["sklad_sten_m2"] = x["sklad"] * ((x["W"] + 2 * x["sklad_d"] + (0 if x["d_zadni"] == 1 else x["W"])) * x["H"]
                                       - (x["sklad_d"] * x["H"] if x["d_bocni"] == 1 else 0))   # C81
    x["dvere"] = x["sklad"]                                                               # C82
    x["podhled_m2"] = ((x["L"] + 2 * x["p"]) * (x["W"] + 2 * x["p"])
                       if v.get("podhled") == "Palubkový podhled" else 0)                  # C83
    x["fve_ano"] = 1 if str(v.get("fve") or "")[:3] == "Ano" else 0                       # C84
    x["d_any"] = x["d_zadni"] + x["d_bocni"] + x["sklad"] + (1 if x["podhled_m2"] > 0 else 0) + x["fve_ano"]  # C85
    x["dopl_h"] = ((x["stena_zadni_m2"] + x["stena_bocni_m2"] + x["sklad_sten_m2"]) * p("h_m2_stena")
                   + x["podhled_m2"] * p("h_m2_podhled") + x["dvere"] * p("h_dvere") + x["fve_ano"] * p("h_fve"))  # C86
    x["bsh_ks"] = ((x["vaz_ks"] if s["v_mat"] == BSH else 0) + (x["pric_ks"] if s["p_mat"] == BSH else 0)
                   + (x["str_ks2"] + x["hreb_ks"] if s["s_mat"] == BSH else 0))            # C87
    kotveni = v.get("kotveni") or ""
    x["patky_nase"] = 1 if (kotveni == "Betonové patky – zajistíme my"
                            or (x["montaz_poptana"] == 1 and kotveni == "Na stávající zpevněnou plochu")) else 0
    x["patky_h"] = x["patky_nase"] * x["ceta"] * x["sloupy"] * pr("h_patka")              # C88
    x["osob"] = max(2, n(v.get("montazniku")))                                            # C89
    x["k_rychl"] = (p("k_osob4") if x["osob"] >= 4 else p("k_osob3") if x["osob"] == 3 else p("k_osob2"))   # C90
    x["mont_h"] = (x["montaz"] * (x["pudorys"] * pr("h_m2_montaz") + x["plocha_krytiny"] * pr("h_m2_krytina")
                                  + x["lem_bm"] * p("h_bm_lem") + x["dopl_h"] + x["bsh_ks"] * p("h_nosnik_bsh"))
                   * x["k_rychl"] + x["patky_h"])                                          # C91
    x["mont_dny"] = roundup(x["mont_h"] / (x["osob"] * pr("hod_den"))) if x["mont_h"] > 0 else 0   # C92
    x["leseni"] = 1 if n(v.get("ai_leseni")) == 1 else 0
    x["demontaz"] = (1 if n(v.get("ai_demontaz")) == 1 else 0) * x["ceta"]
    x["ubytovani"] = 1 if n(v.get("ubytovani")) == 1 else 0
    # návrhy pro technika (prázdná pole se nepočítají)
    x["prace_na_stavbe"] = 1 if (x["montaz_poptana"] or x["patky_nase"] or n(v.get("ai_demontaz")) == 1) else 0
    x["osob_navrh"] = osob_navrh(x["pudorys"], d)
    x["najezd_navrh"] = x["mont_dny"] * n(d.prace.get("najezd_km_den", 120))
    x["dph"] = dph_sazba(x["montaz"], d)
    return x


def radky_kalkulace(v, x, d):
    s, p, pr = x["statika"], d.p, d.pr
    r = Radky(d)
    rez = "Řezivo|"
    mat = v.get("material") or ""
    drevo = p("prorez_drevo")
    kotveni = v.get("kotveni") or ""
    mont, k = x["montaz"], x["k_rychl"]
    r.cenik("P01", "P", "Zaměření stavby", "SL-001", p("zamereni_ano"))
    r.cenik("P02", "P", "Projekt na výrobu", "SL-002", p("projekt_ano"))
    r.cenik("P03", "P", "Projekt pro stavební povolení / ohlášení", "SL-003",
            1 if v.get("projekt_povoleni") == "Potřebuji vyřídit" else 0)
    r.volba("A01", "A", "Sloupy", rez + mat, x["m3_sloupy"], drevo)
    r.volba("A02", "A", "Podélné vaznice", rez + s["v_mat"], x["m3_vaz"], drevo)
    r.volba("A03", "A", "Nástěnná vaznice", rez + mat, x["m3_nvaz"], drevo)
    r.volba("A04", "A", "Krokve", rez + s["k_mat"], x["m3_krok"], drevo)
    r.volba("A05", "A", "Zavětrování – šikmé pásky", rez + mat, x["m3_pasky"], drevo)
    r.volba("A06", "A", "Příčle přes vjezd", rez + s["p_mat"], x["m3_pric"], drevo)
    r.volba("A07", "A", "Hřebenová vaznice + sloupky", rez + s["s_mat"], x["m3_hreb"] + x["m3_slh"], drevo)
    r.volba("A09", "A", "Střední vaznice + sloupky", rez + s["s_mat"], x["m3_str"] + x["m3_slstr"], drevo)
    r.volba("A08", "A", "Lamely stropu", rez + mat, x["m3_lam"], drevo)
    r.cenik("B01", "B", "Kotevní patky do betonu", "KO-001", x["sloupy"] if kotveni[:14] == "Betonové patky" else 0)
    r.cenik("B02", "B", "Kotevní patky na zpevněnou plochu", "KO-002",
            x["sloupy"] if kotveni == "Na stávající zpevněnou plochu" else 0)
    r.cenik("B03", "B", "Zemní vruty", "KO-003", x["sloupy"] if kotveni == "Zemní vruty" else 0)
    zatepl = 1 if n(v.get("ai_zatepleni")) == 1 else 0
    r.cenik("B04", "B", "Chemické kotvy nástěnné vaznice", "KO-004", x["kotvy_ks"] * (1 - zatepl))
    r.cenik("B10", "B", "Kotvy do zateplené fasády", "KO-005", x["kotvy_ks"] * zatepl)
    r.cenik("B05", "B", "Svorníky M12", "SP-002",
            roundup((x["sloupy"] * p("svorn_sloup") + x["pasky_ks"] * p("svorn_pasek")) * x["koef_spoj"]))
    r.cenik("B06", "B", "Krokvové spojky / úhelníky", "SP-003",
            roundup(x["krok_ks"] * (p("spojky_krokev") + x["str_ks2"] + x["hreb_ks"]) * x["koef_spoj"]))
    r.cenik("B07", "B", "Konstrukční vruty", "SP-001",
            x["krok_ks"] * p("vruty_krokev") + x["pasky_ks"] * p("vruty_pasek"))
    r.cenik("B08", "B", "Vruty do krytiny", "SP-004", roundup(x["plocha_krytiny"] * p("vruty_krytina_m2")))
    r.cenik("C01", "C", "Beton do patek", "BE-001",
            x["sloupy"] * p("beton_patka") * x["ceta"] if kotveni == "Betonové patky – zajistíme my" else 0)
    r.prace("C02", "C", ("Osazení kotevních patek na zpevněnou plochu" if kotveni == "Na stávající zpevněnou plochu"
                         else "Výkop, betonáž a osazení patek"), x["patky_h"], "h", pr("sazba_montaz"))
    krytina = v.get("krytina") or ""
    if x["krytina_urcena"]:
        r.volba("D01", "D", "Krytina", "Krytina|" + krytina, x["plocha_krytiny"], p("prorez_krytina"))
        r.volba("D02", "D", "Podklad / nosné profily krytiny", "Podklad|" + krytina, x["plocha_krytiny"])
    else:
        r.prace("D01", "D", "Krytina (neurčena – nepočítá se)", 0, "m²", 0.0)
        r.prace("D02", "D", "Podklad / nosné profily krytiny", 0, "m²", 0.0)
    r.cenik("D03", "D", "Plachta / textilie", "KR-201", 0)
    r.cenik("D04", "D", "Okapový žlab", "KL-001", x["zlab_bm"])
    r.cenik("D05", "D", "Svody", "KL-002", x["svod_bm"])
    r.cenik("D06", "D", "Háky žlabu", "KL-003", x["haky_ks"])
    r.cenik("D07", "D", "Kotlíky, kolena, objímky", "KL-004", x["svody_ks"])
    r.cenik("D08", "D", "Oplechování / lemování okrajů střechy", "KL-005", x["lem_bm"], p("prorez_krytina"))
    if v.get("povrch"):
        r.volba("E01", "E", "Nátěr – materiál", "Povrch|" + v["povrch"], x["povrch_m2"])
        r.prace("E02", "E", "Nátěr v dílně – práce",
                0 if v.get("povrch") == "Bez úpravy" else x["povrch_m2"] * pr("h_natĕr"), "h", pr("sazba_vyroba"))
    else:                                         # povrchová úprava neurčena → nátěr se nepočítá (jako krytina)
        r.prace("E01", "E", "Nátěr – materiál (neurčen – nepočítá se)", 0, "m²", 0.0)
        r.prace("E02", "E", "Nátěr v dílně – práce", 0, "h", pr("sazba_vyroba"))
    r.cenik("F01", "F", "Zadní stěna z lamel", "DO-003", x["stena_zadni_m2"])
    r.cenik("F02", "F", "Boční stěna z lamel", "DO-003", x["stena_bocni_m2"])
    r.cenik("F03", "F", "Sklad / kůlna – opláštění stěn", "DO-003", x["sklad_sten_m2"])
    r.cenik("F04", "F", "Dveře do skladu", "DO-005", x["dvere"])
    r.cenik("F05", "F", "Palubkový podhled", "PO-001", x["podhled_m2"], drevo)
    r.cenik("F06", "F", "Příprava konstrukce pro FVE", "FV-001", x["fve_ano"])
    r.prace("G01", "G", "Přířez, opracování, spoje",
            x["m3_celkem"] * (pr("h_m3_tesar") if v.get("spoje") == "Tesařské" else pr("h_m3_sroub")), "h",
            pr("sazba_vyroba"))
    r.prace("G02", "G", "Příprava výroby, CNC data, administrace", pr("h_priprava"), "h", pr("sazba_vyroba"))
    sazba = pr("sazba_montaz")
    r.prace("H01", "H", "Montáž konstrukce", mont * x["pudorys"] * pr("h_m2_montaz") * k, "h", sazba)
    r.prace("H02", "H", "Montáž krytiny", mont * x["plocha_krytiny"] * pr("h_m2_krytina") * k, "h", sazba)
    r.prace("H07", "H", "Montáž oplechování okrajů", mont * x["lem_bm"] * p("h_bm_lem") * k, "h", sazba)
    r.prace("H03", "H", "Montáž doplňků (stěny, sklad, podhled, dveře, FVE)", mont * x["dopl_h"] * k, "h", sazba)
    r.prace("H08", "H", "Manipulace s těžkými nosníky BSH", mont * x["bsh_ks"] * p("h_nosnik_bsh") * k, "h", sazba)
    r.prace("H05", "H", "Diety / stravné", x["mont_dny"] * x["osob"], "os.den", pr("dieta"))
    r.prace("H06", "H", "Ubytování", max(0, x["mont_dny"] - 1) * x["osob"] if x["ubytovani"] else 0, "os.noc",
            pr("ubytovani"))
    r.cenik("M01", "M", "Pojízdné lešení – pronájem", "LS-001", x["leseni"] * mont * max(1, x["mont_dny"]))
    r.prace("M02", "M", "Demontáž stávající konstrukce", x["demontaz"] * x["pudorys"] * p("h_demontaz_m2", 0.6),
            "h", sazba)
    r.cenik("M03", "M", "Odvoz a likvidace odpadu", "SL-004", x["demontaz"])
    r.prace("I01", "I", "Doprava konstrukce (paušál za dodávku)", 1 if x["m3_celkem"] > 0 else 0, "dodávka",
            pr("dop_konstrukce"))
    pk = x["plocha_krytiny"]
    cena_kryt = (pr("dop_krytina_pc_1") if pk <= pr("dop_krytina_pc_m2_1") else
                 pr("dop_krytina_pc_2") if pk <= pr("dop_krytina_pc_m2_2") else pr("dop_krytina_pc_3"))
    r.prace("I02", "I", "Doprava krytiny (paušál dle plochy)", 1 if (x["pevna"] == 1 and pk > 0) else 0, "dodávka",
            cena_kryt)
    r.prace("L01", "L", "Doprava montážní čety", n(v.get("najezd_km")) if x["mont_dny"] > 0 else 0, "km",
            pr("kc_km_osobni"))
    r.cenik("J01", "J", "Obal dle objemu řeziva", "OB-001", x["m3_celkem"])
    r.cenik("J02", "J", "Obal – paušál", "OB-002", 1)
    r.prace("K01", "K", "Statický posudek", p("statika_ano"), "ks", p("statika_cena"))
    r.prace("K02", "K", "Jiná položka (ručně)", 0.0, "ks", 0.0)
    return r.radky


def bez_vypnutych(v, x, d, vypnute):
    """Vypnuté řezivo (řádky A) se odečte z objemu konstrukce – klesne opracování, obal a doprava."""
    if not vypnute:
        return x
    x = dict(x)
    m3 = sum(r[4] for r in radky_kalkulace(v, x, d) if r[0] in vypnute and r[1] == "A")
    if m3:
        x["m3_celkem"] = max(0.0, x["m3_celkem"] - m3)
    return x


def _pro_texty(x, vypnute):
    if not vypnute:
        return x
    x = dict(x)
    for kod in vypnute:
        for klic in TEXT_VYPNUTO.get(kod, []):
            x[klic] = 0
    return x


def _popisy(v, x, d, polozky):
    s = x["statika"]
    mnoz = {r["kod"]: r["mnozstvi"] for r in polozky}
    naklad = {r["kod"]: r["naklad"] for r in polozky}
    mm = lambda m: text0(m * 1000)                                              # noqa: E731
    konstr = (f"Sloupy {mm(x['a'])} × {mm(x['a'])} mm ({text0(x['sloupy'])} ks, vjezd bez sloupu), "
              f"podélné vaznice {mm(s['v_b'])} × {mm(s['v_h'])} mm ({s['v_mat']})")
    if x["str_ks2"] + x["hreb_ks"] > 0:
        konstr += (f", {'hřebenová' if x['hreb_ks'] > 0 else 'střední'} vaznice {mm(s['s_b'])} × {mm(s['s_h'])} mm "
                   f"({s['s_mat']}) na příčlích {mm(s['p_b'])} × {mm(s['p_h'])} mm ({s['p_mat']})")
    else:
        konstr += f", příčle {mm(s['p_b'])} × {mm(s['p_h'])} mm"
    konstr += f", krokve {mm(s['k_b'])} × {mm(s['k_h'])} mm ({s['k_mat']})"
    if x["nvaz_ks"] > 0:
        konstr += ", nástěnná vaznice kotvená do zdi domu chemickými kotvami"
    konstr += (f" a šikmé zavětrování, celkem {fixed(x['m3_celkem'], 2)} m³ řeziva. Půdorys "
               f"{text0(n(v.get('delka_mm')))} × {text0(n(v.get('sirka_mm')))} mm, podjezdná výška {mm(x['H'])} mm.")
    kotveni = v.get("kotveni") or ""
    if kotveni == "Na stávající zpevněnou plochu":
        zemni = f"Vrtání a osazení kotevních patek na stávající zpevněnou plochu pro {text0(x['sloupy'])} sloupů."
    else:
        zemni = f"Výkop, betonáž a osazení patek pro {text0(x['sloupy'])} sloupů."
    strecha = f"{v.get('tvar_strechy') or ''} střecha, sklon {text0(x['sklon'])}°"
    if x["krytina_urcena"]:
        strecha += f", krytina {v.get('krytina')} {fixed(x['plocha_krytiny'], 1)} m²"
    if x["okapy"] == 1:
        strecha += ", okapy a svody"
    if x["lem_bm"] > 0:
        strecha += f", oplechování okrajů {fixed(x['lem_bm'], 1)} bm"
    strecha += "."
    povrch = f"{v.get('povrch') or ''} – {fixed(x['povrch_m2'], 1)} m² povrchu dřeva"
    if v.get("odstin"):
        povrch += f", odstín {v['odstin']}"
    povrch += "."
    dopl = vycet([", zadní stěna z lamel" if x["d_zadni"] == 1 else "",
                  ", boční stěna z lamel" if x["d_bocni"] == 1 else "",
                  f", sklad / kůlna {fixed(x['sklad_d'] * x['W'], 1)} m² s dveřmi" if x["sklad"] == 1 else "",
                  ", palubkový podhled" if x["podhled_m2"] > 0 else "",
                  ", příprava konstrukce pro fotovoltaiku (bez dodávky FVE)" if x["fve_ano"] == 1 else ""])
    vyroba = ("Přířez, opracování a příprava všech prvků konstrukce v dílně, včetně balení a ochrany materiálu pro "
              "přepravu" + (" a statického posudku" if d.p("statika_ano") == 1 else "") + ".")
    montaz = (f"Kompletní montáž carportu na místě, {text0(x['osob'])}členná montážní četa, předpoklad "
              f"{text0(x['mont_dny'])} pracovní dny")
    if x["mont_dny"] > 0:
        montaz += ", vč. stravného" + (" a ubytování" if x["ubytovani"] == 1 else "")
    montaz += "."
    vedl = vycet([", pojízdné lešení po dobu montáže" if x["leseni"] == 1 else "",
                  ", demontáž stávající konstrukce, odvoz a likvidace odpadu" if x["demontaz"] == 1 else ""])
    doprava = ("Doprava materiálu na místo stavby – paušál za dodávku "
               + ("konstrukce a krytiny" if naklad.get("I02", 0) > 0 else "konstrukce") + ", vč. nakládky a vykládky.")
    ceta = f"Doprava montážní čety – celkový nájezd {text0(mnoz.get('L01', 0))} km."
    return {
        1: "Zaměření místa stavby technikem WOOD FORTE.",
        2: "Výrobní projekt konstrukce (výkresy, kusovník, data pro výrobu).",
        3: "Projektová dokumentace pro stavební povolení / ohlášení stavby.",
        4: konstr, 5: f"Kotvení sloupů ({kotveni}), svorníky, krokvové spojky a konstrukční vruty, spoje: "
                      f"{v.get('spoje') or ''}.",
        6: zemni, 7: strecha, 8: povrch, 9: (dopl + ".") if dopl else "Bez doplňků.", 10: vyroba, 11: montaz,
        12: (vedl + ".") if vedl else "Bez vedlejších prací.", 13: doprava, 14: ceta,
    }


def _duvody(v, x, souhrn):
    duvody = []
    if x["L"] == 0 or x["W"] == 0:
        duvody.append("chybí rozměry")
    if x["statika"]["stat_ok"] == 0:
        duvody.append("předběžná statika nevyhovuje – ověřit průřezy")
    if x["prace_na_stavbe"] and not x["ceta"]:
        duvody.append(f"počet montážníků nevyplněn – práce na stavbě nejsou v kalkulaci "
                      f"(návrh {text0(x['osob_navrh'])} os.)")
    elif x["ceta"] and x["mont_dny"] > 0 and not je(v.get("najezd_km")):
        duvody.append(f"nájezd čety nevyplněn – doprava čety není v kalkulaci (návrh {text0(x['najezd_navrh'])} km)")
    if not x["krytina_urcena"]:
        duvody.append("krytina neurčena – není v ceně")
    if v.get("_material_vychozi"):
        duvody.append(f"materiál neurčen – řezivo počítáno jako {VYCHOZI_MATERIAL}, ověřit s klientem")
    if not v.get("povrch"):
        duvody.append("povrchová úprava neurčena – nátěr není v ceně")
    return duvody


def spocitej(vstupy, param, cenik, prace, korekce=None, koeficienty=None, nabidka_korekce=None,
             ai_doplneno=0, ai_rozpory=0):
    d = Data(param, cenik, prace)
    v = priprav_vstupy(vstupy, d)
    x = vypocet(v, d)
    vypnute = vypnute_radky(korekce)
    x = bez_vypnutych(v, x, d, vypnute)
    radky = radky_kalkulace(v, x, d)
    polozky, sekce, souhrn = zaklad.kalkulace(radky, d, SEKCE, BEZ_NAVYSENI, x["pudorys"], korekce, koeficienty)
    kotveni = v.get("kotveni") or ""
    nazvy = {6: "Osazení kotevních patek" if kotveni == "Na stávající zpevněnou plochu"
             else "Zemní práce a betonové patky"}
    popisy = _popisy(v, _pro_texty(x, vypnute), d, polozky)
    nab = zaklad.nabidka(NABIDKA, popisy, polozky, sekce, souhrn, d, nabidka_korekce, nazvy)
    celkem = sum(r["cena"] for r in nab if r["zahrnout"])
    duvody = _duvody(v, x, souhrn)
    if ai_doplneno:
        duvody.append("hodnoty doplněné z příloh")
    if ai_rozpory:
        duvody.append("rozpor formulář × přílohy")
    if souhrn.get("zaporne"):
        duvody.append("nesmyslné vstupy – záporné množství u řádků " + ", ".join(souhrn["zaporne"])
                      + " (počítáno jako 0) – ověřit rozměry, sklon a počty")
    if souhrn["chybi_ceny"]:
        duvody.append("chybí ceny v Ceníku")
    s = x["statika"]
    vystup = {
        "cena_bez_dph": celkem,
        "cena_m2_bez_dph": celkem / x["pudorys"] if x["pudorys"] else 0.0,
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "porizovaci_naklady": souhrn["naklady"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "mala_zakazka_min_zisk": souhrn["min_zisk"], "mala_zakazka_navyseni": souhrn["navyseni"],
        "pudorys_m2": x["pudorys"], "plocha_krytiny_m2": x["plocha_krytiny"], "plocha_strechy_m2": x["plocha_st"],
        "reziva_m3": x["m3_celkem"], "pocet_sloupu": x["sloupy"],
        "montaznici": x["osob"] if x["ceta"] else 0, "montaz_dny": x["mont_dny"],
        "vaznice_profil": f"{text0(s['v_b'] * 1000)} × {text0(s['v_h'] * 1000)} mm {s['v_mat']}",
        "krokve_profil": f"{text0(s['k_b'] * 1000)} × {text0(s['k_h'] * 1000)} mm {s['k_mat']}",
        "statika_ok": s["stat_ok"], "snehova_oblast": v.get("snehova_oblast"),
        "konstrukce_vypocet": f"{v.get('typ_carportu') or 'Carport'}, {v.get('tvar_strechy') or ''}".strip(", "),
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Půdorys", "hodnota": f"{fixed(x['pudorys'], 1)} m²",
             "pod": f"{text0(x['sloupy'])} sloupů, řezivo {fixed(x['m3_celkem'], 2)} m³, sníh {v.get('snehova_oblast')}"},
            {"nadpis": "Montáž", "hodnota": f"{text0(x['mont_dny'])} dní",
             "pod": (f"{text0(x['osob'])}členná četa, {fixed(x['mont_h'], 0)} h" if x["ceta"]
                     else "bez montáže na stavbě")},
            {"nadpis": "Předběžná statika", "hodnota": "vyhovuje" if s["stat_ok"] else "NEVYHOVUJE",
             "pod": f"vaznice {text0(s['v_b'] * 1000)} × {text0(s['v_h'] * 1000)} ({s['v_mat']}), krokve "
                    f"{text0(s['k_b'] * 1000)} × {text0(s['k_h'] * 1000)}"},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
