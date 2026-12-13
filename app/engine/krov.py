"""Kalkulační engine – KROV.

Přepis matice „WF_Sablona_Kalkulace_Krov (v2)“ (listy Výpočet, Kalkulace, Nabídka, Výstup) do kódu.
Každá veličina nese v komentáři buňku šablony, ze které pochází, aby šlo porovnat s maticí.

Vstupy funkce `spocitej`:
  vstupy   – použité hodnoty poptávky (klíče jako list Vstupy, sloupec C), např. tvar_strechy, delka_mm …
  param    – parametry produktu (klíč → hodnota), vč. tabulek „tvar_strechy.koef_plochy|Valbová“ apod.
  cenik    – materiál: ID → {"cena_mj", "mj", "klic_volby"}
  prace    – pracnost a sazby: klíč → hodnota (při stejném klíči platí první položka, jako MATCH v matici)
  korekce  – ruční korekce řádků kalkulace: kód → {mnozstvi, cena, prorez, nazev, cenik_id, mj, duvod}
  koeficienty – ruční koeficient zisku sekce: písmeno → hodnota
  nabidka_korekce – číslo položky nabídky → {nazev, popis, zahrnout}

Výsledek: dict s klíči vypocet, polozky, sekce, souhrn, nabidka, vystup, kontrola.
"""
import math

from .excel import fixed, mid_od_3, n, round_half_up, roundup, text0

PRODUKT = "krov"

# Sekce kalkulace: písmeno, název mezisoučtu, klíč koeficientu v Parametrech
SEKCE = [
    ("P", "Zaměření, projekt a statika", "k_P"),
    ("A", "Dřevěná konstrukce krovu", "k_A"),
    ("V", "Příhradové vazníky", "k_V"),
    ("B", "Spojovací a kotevní materiál", "k_B"),
    ("E", "Impregnace dřeva", "k_E"),
    ("G", "Výroba krovu", "k_G"),
    ("D", "Střešní plášť", "k_D"),
    ("N", "Izolace a podhled", "k_N"),
    ("O", "Klempířské prvky", "k_O"),
    ("H", "Montáž krovu", "k_H"),
    ("R", "Montáž střešního pláště", "k_R"),
    ("M", "Vedlejší práce a zařízení staveniště", "k_M"),
    ("I", "Doprava materiálu na stavbu", "k_I"),
    ("L", "Doprava, stravné a ubytování čety", "k_L"),
    ("J", "Balení a ochrana materiálu", "k_J"),
    ("K", "Ostatní", "k_K"),
]
# Sekce, kterých se netýká navýšení u malé zakázky (Kalkulace!M131)
BEZ_NAVYSENI = {"P", "I", "L"}


class Data:
    """Přístup k číselníkům se stejným chováním jako vyhledávání v matici."""

    def __init__(self, param, cenik, prace):
        self.param = param
        self.cenik = cenik
        self.prace = prace
        self._podle_volby = {}
        for cid, c in cenik.items():
            k = c.get("klic_volby")
            if k and k not in self._podle_volby:
                self._podle_volby[k] = cid

    def p(self, klic, vychozi=0.0):
        if vychozi == 0.0 and klic not in self.param and hasattr(self.param, "chybejici"):
            self.param.chybejici.add(klic)          # zkušební výpočet v Nastavení: parametr bez výchozí hodnoty chybí
        v = self.param.get(klic, vychozi)
        return v if isinstance(v, str) else n(v)

    def pr(self, klic):
        """INDEX(Pracnost!D; MATCH(klíč; Pracnost!B; 0))."""
        if klic not in self.prace:
            raise KeyError(f"V Pracnosti chybí klíč {klic}")
        return n(self.prace[klic])

    def id_podle_volby(self, klic_volby):
        return self._podle_volby.get(klic_volby)

    def cena(self, cid):
        c = self.cenik.get(cid) if cid else None
        return n(c["cena_mj"]) if c else 0.0

    def mj(self, cid):
        c = self.cenik.get(cid) if cid else None
        return c["mj"] if c else ""


def _profil(text):
    """„120 × 200“ → (0.12, 0.2); nezadáno → (0, 0). Výpočet!C46:C47."""
    if not text or not isinstance(text, str):
        return 0.0, 0.0
    t = text.replace("x", "×").replace("X", "×")
    if "×" not in t:
        return 0.0, 0.0
    a, b = t.split("×", 1)
    try:
        return float(a.strip().replace(",", ".")) / 1000, float(b.strip()[:10].replace(",", ".")) / 1000
    except ValueError:
        return 0.0, 0.0


PLOCHA = "Plochá"


NEURCENA = ("", "Zatím nevím")


def _krytina_klic(v, d):
    """Krytina se počítá jen při konkrétně zvoleném typu; prázdná nebo „Zatím nevím“ = krytina není v kalkulaci."""
    krytina = v.get("krytina") or ""
    return "" if krytina in NEURCENA else krytina


def priprav_vstupy(vstupy, d):
    """Dopočítá interní vstupy listu Vstupy (material_klic, krytina_klic, fve, rozsah …)."""
    v = dict(vstupy)
    # rozsah dodávky: když klient nezaškrtl nic, počítá se krov + impregnace + montáž (Vstupy!C30)
    rozsahy = ["r_konstrukce", "r_impregnace", "r_montaz", "r_bedneni", "r_latovani", "r_folie", "r_izolace",
               "r_krytina", "r_klempir"]
    if all(n(v.get(r)) == 0 for r in rozsahy):
        v["r_konstrukce"] = v["r_impregnace"] = v["r_montaz"] = 1
    for r in rozsahy:
        v[r] = n(v.get(r))
    material = v.get("material") or ""
    if not v.get("material_klic"):
        v["material_klic"] = d.param.get(f"material.klic_v_ceniku|{material}") or d.p("material_default", "")
    if not v.get("krytina_klic") or (v.get("krytina") or "") in NEURCENA:
        v["krytina_klic"] = _krytina_klic(v, d)
    techn = v.get("technologie") or ""
    v["fve"] = max(1 if "fotovoltaika" in techn.lower() else 0, n(v.get("t_fve")))
    return v


def osob_navrh(plocha, d):
    """Doporučená velikost čety podle plochy střechy (dřívější automatika Vstupy!E48) – jen jako návrh."""
    if plocha > d.pr("krov_osob_prah2"):
        return d.pr("krov_osob_xl")
    return d.p("osob_velke") if plocha > d.p("osob_prah") else d.p("osob_male")


def _duvody_cety(v, x):
    duvody = []
    if x["prace_na_stavbe"] and not x["ceta"]:
        duvody.append(f"počet montážníků nevyplněn – montáž na stavbě není v kalkulaci "
                      f"(návrh {text0(x['osob_navrh'])} os.)")
    elif x["ceta"] and x["mont_dny"] > 0 and v.get("najezd_km") in (None, ""):
        duvody.append(f"nájezd čety nevyplněn – doprava čety není v kalkulaci (návrh {text0(x['najezd_navrh'])} km)")
    return duvody


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A listu)."""
    p, pr = d.p, d.pr
    x = {}
    x["L"] = n(v.get("delka_mm")) / 1000                                       # C6
    x["W"] = n(v.get("sirka_mm")) / 1000                                       # C7
    x["tvar"] = v.get("tvar_strechy") or "Sedlová"                             # C8
    stit = d.param.get(f"tvar_strechy.ma_stit|{x['tvar']}")
    x["stit"] = n(stit) if stit is not None else 1.0                           # C9
    x["pult"] = 1 if x["tvar"] in ("Pultová", PLOCHA) else 0                   # C10 (plochá = pult s malým sklonem)
    x["plocha"] = 1 if x["tvar"] == PLOCHA else 0
    x["valba"] = 1 if x["tvar"] in ("Valbová", "Stanová") else 0               # C11
    x["polovalba"] = 1 if x["tvar"] == "Polovalbová" else 0                    # C12
    x["atyp"] = 1 if x["tvar"] == "Atypická" else 0                            # C13
    sklon_vstup = n(v.get("sklon_st"))
    x["sklon"] = sklon_vstup if sklon_vstup > 0 else (p("sklon_plocha", 3.0) if x["plocha"] == 1 else
                                                      p("sklon_pult") if x["pult"] == 1 else p("sklon_default"))
    x["cos"] = math.cos(math.radians(x["sklon"]))                              # C15
    x["tan"] = math.tan(math.radians(x["sklon"]))                              # C16
    x["po"] = n(v.get("presah_okap_mm")) / 1000 if n(v.get("presah_okap_mm")) > 0 else p("presah_okap")
    x["ps"] = n(v.get("presah_stit_mm")) / 1000 if n(v.get("presah_stit_mm")) > 0 else p("presah_stit")
    x["Lr"] = x["L"] + 2 * (x["ps"] if x["stit"] == 1 else x["po"])            # C19
    x["Wr"] = x["W"] + 2 * x["po"]                                             # C20
    x["pudorys_obj"] = x["L"] * x["W"]                                         # C21
    x["pudorys_st"] = x["Lr"] * x["Wr"]                                        # C22
    koef = d.param.get(f"tvar_strechy.koef_plochy|{x['tvar']}")
    x["koef_tvar"] = n(koef) if koef is not None else 1.0                      # C23
    x["obytne"] = 1 if v.get("vyuziti") == "Obytné podkroví" else 0            # C24
    x["s_krok"] = x["Wr"] if x["pult"] == 1 else x["Wr"] / 2                   # C25
    x["s_vol"] = x["W"] if x["pult"] == 1 else x["W"] / 2                      # C26
    x["vyska_hreb"] = x["s_vol"] * x["tan"]                                    # C27
    x["vikyre"] = n(v.get("vikyre_ks"))                                        # C28
    x["okna"] = n(v.get("stresni_okna_ks"))                                    # C29
    x["kominy"] = n(v.get("komin_ks"))                                         # C30

    # plochy a hrany
    x["plocha_st"] = x["pudorys_st"] / x["cos"] * x["koef_tvar"] + x["vikyre"] * p("plocha_vikyr")   # C32
    x["plocha_vnitrni"] = x["pudorys_obj"] / x["cos"] * x["koef_tvar"]                               # C33
    x["plocha_presahu"] = max(0, (x["pudorys_st"] - x["pudorys_obj"]) / x["cos"] * x["koef_tvar"])   # C34
    if x["pult"] == 1:
        x["okap_bm"] = x["Lr"]
    elif x["valba"] == 1 or x["atyp"] == 1:
        x["okap_bm"] = 2 * (x["Lr"] + x["Wr"])
    else:
        x["okap_bm"] = 2 * x["Lr"]                                                                   # C35
    if x["valba"] == 1:
        x["stit_bm"] = 0
    elif x["polovalba"] == 1 or x["atyp"] == 1:
        x["stit_bm"] = x["Wr"] / x["cos"]
    else:
        x["stit_bm"] = 2 * x["Wr"] / x["cos"]                                                        # C36
    x["horni_bm"] = x["pult"] * x["Lr"]                                                              # C37
    if x["pult"] == 1 or x["tvar"] == "Stanová":
        x["hreben_bm"] = 0
    elif x["tvar"] == "Valbová":
        x["hreben_bm"] = max(0, x["Lr"] - x["Wr"])
    elif x["polovalba"] == 1:
        x["hreben_bm"] = max(0, x["Lr"] - x["Wr"] / 2)
    elif x["atyp"] == 1:
        x["hreben_bm"] = 0.7 * x["Lr"]
    else:
        x["hreben_bm"] = x["Lr"]                                                                     # C38
    naroz_pocet = 4 if x["valba"] == 1 else (2 if (x["polovalba"] == 1 or x["atyp"] == 1) else 0)
    x["naroz_bm"] = naroz_pocet * x["Wr"] / 2 * math.sqrt(2 + x["tan"] ** 2)                         # C39
    x["uzlabi_bm"] = x["vikyre"] * p("uzlabi_vikyr") + x["atyp"] * p("uzlabi_atyp")                  # C40
    x["obvod"] = 2 * (x["L"] + x["W"])                                                               # C41

    # režim konstrukce
    tk = v.get("typ_konstrukce") or ""
    x["vazniky"] = 1 if tk == "Příhradové vazníky" else (
        1 if (tk == "Nevím – navrhněte" and x["obytne"] == 0 and p("nevim_vazniky") == 1) else 0)   # C43
    x["rk"] = n(v.get("r_konstrukce"))                                                               # C44

    # klasický krov – prvky
    x["profil_b"], x["profil_h"] = _profil(v.get("profil_krokvi"))                                   # C46, C47
    x["krok_b"] = x["profil_b"] if x["profil_b"] > 0 else p("krok_b")                                # C48
    x["krok_h"] = x["profil_h"] if x["profil_h"] > 0 else (p("krok_h_obyt") if x["obytne"] == 1 else p("krok_h_neobyt"))
    rozt = n(v.get("roztec_mm"))
    x["roztec"] = rozt / 1000 if p("roztec_min") * 1000 <= rozt <= p("roztec_max") * 1000 else p("roztec_krokvi")
    x["krok_l"] = x["s_krok"] / x["cos"]                                                             # C51
    x["krok_bm"] = (1 - x["vazniky"]) * x["plocha_st"] / x["roztec"]                                 # C52
    x["krok_ks"] = roundup(x["krok_bm"] / x["krok_l"]) if x["krok_bm"] > 0 else 0                    # C53
    x["m3_krok"] = x["krok_bm"] * x["krok_b"] * x["krok_h"]                                          # C54
    x["m3_naroz"] = (1 - x["vazniky"]) * x["naroz_bm"] * p("naroz_b") * p("naroz_h")                 # C55
    if x["pult"] == 1:
        x["pozed_bm"] = 2 * x["L"]
    elif x["valba"] == 1 or x["atyp"] == 1:
        x["pozed_bm"] = 2 * (x["L"] + x["W"])
    elif x["polovalba"] == 1:
        x["pozed_bm"] = 2 * x["L"] + x["W"]
    else:
        x["pozed_bm"] = 2 * x["L"]                                                                   # C56
    x["m3_pozed"] = x["pozed_bm"] * p("pozed_b") * p("pozed_h")                                      # C57
    x["nvaz_strana"] = max(0, roundup(x["s_vol"] / p("krok_max")) - 1)                               # C58
    x["nvaz"] = (1 - x["vazniky"]) * x["nvaz_strana"] * (1 if x["pult"] == 1 else 2)                 # C59
    x["m3_vaz"] = x["nvaz"] * x["L"] * p("vaz_b") * p("vaz_h")                                       # C60
    x["n_vazeb"] = roundup(x["L"] / p("rozpon_vazeb")) + 1 if x["nvaz"] > 0 else 0                   # C61
    x["sloupky_ks"] = x["n_vazeb"] * x["nvaz"]                                                       # C62
    x["sl_h"] = x["s_vol"] / (x["nvaz_strana"] + 1) * x["tan"] + 0.2 if x["nvaz"] > 0 else 0         # C63
    x["m3_sloupky"] = x["sloupky_ks"] * x["sl_h"] * p("sloupek") ** 2                                # C64
    x["klest_l"] = (x["W"] - 2 * x["s_vol"] / (x["nvaz_strana"] + 1) * (0.5 if x["pult"] == 1 else 1) + 0.6
                    if x["nvaz"] > 0 else 0)                                                         # C65
    x["m3_klest"] = x["n_vazeb"] * 2 * x["klest_l"] * p("klest_b") * p("klest_h")                    # C66
    x["pasky_ks"] = x["sloupky_ks"] * 2                                                              # C67
    x["m3_pasky"] = x["pasky_ks"] * p("pasek_delka") * p("pasek_profil") ** 2                        # C68
    x["hamb_ks"] = (roundup(x["krok_ks"] / 2)
                    if (x["obytne"] == 1 and x["pult"] == 0 and x["vazniky"] == 0) else 0)           # C69
    x["m3_hamb"] = x["hamb_ks"] * 2 * x["W"] * p("hamb_podil") * p("hamb_b") * p("hamb_h")           # C70
    x["m3_vikyre"] = x["vikyre"] * p("m3_vikyr")                                                     # C71
    x["m3_vymeny"] = x["okna"] * p("m3_vymena_okno") + x["kominy"] * p("m3_vymena_komin")            # C72
    x["m3_vypocet"] = (x["m3_krok"] + x["m3_naroz"] + x["m3_pozed"] + x["m3_vaz"] + x["m3_sloupky"]
                       + x["m3_klest"] + x["m3_pasky"] + x["m3_hamb"] + x["m3_vikyre"] + x["m3_vymeny"])  # C73
    techn = (v.get("technologie") or "").lower()
    x["fve"] = n(v.get("fve"))                                                                       # C74
    x["solar"] = max(1 if "solární" in techn else 0, n(v.get("t_solar")))                            # C75
    x["tc"] = max(1 if "tepelné čerpadlo" in techn else 0, n(v.get("t_tc")))                         # C76
    x["klima"] = max(1 if "klimatizace" in techn else 0, n(v.get("t_klima")))                        # C77
    x["k_zatizeni"] = 1 + (0 if x["profil_h"] > 0 else max(x["fve"] * p("fve_navyseni"),
                                                            x["solar"] * p("solar_navyseni")))       # C78
    x["m3_fve"] = x["m3_vypocet"] * x["k_zatizeni"]                                                  # C79
    x["m3_pd"] = n(v.get("reziva_m3_pd"))                                                            # C80
    x["m3_celkem"] = x["rk"] * (x["m3_pd"] if x["m3_pd"] > 0 else x["m3_fve"])                       # C81
    jm = x["rk"] * x["m3_vypocet"]
    x["sk"] = x["m3_celkem"] / jm if jm else 1.0                                                     # C82

    # provedení a zateplení
    prov = v.get("provedeni") or ""
    x["pohled"] = 1 if prov[:9] == "Pohledový" else 0                                                # C84
    x["podbiti"] = 1 if "podbitím" in prov.lower() else 0                                            # C85
    x["m3_pohled"] = x["pohled"] * x["m3_celkem"]                                                    # C86
    x["podbiti_m2"] = x["rk"] * x["podbiti"] * x["plocha_vnitrni"]                                   # C87
    zat = (v.get("zatepleni") or "").lower()
    if "nad krokve" in zat:
        x["zat"] = "nad"
    elif "mezi krokve" in zat:
        x["zat"] = "mezi"
    elif "na strop" in zat:
        x["zat"] = "strop"
    elif "bez zateplení" in zat:
        x["zat"] = "bez"
    else:
        x["zat"] = "mezi" if x["obytne"] == 1 else "strop"                                           # C88

    # příhradové vazníky
    x["vaz_ks"] = x["rk"] * x["vazniky"] * (roundup(x["Lr"] / p("vaznik_roztec")) + 1)               # C90
    x["vaz_m2"] = x["rk"] * x["vazniky"] * x["pudorys_st"]                                           # C91

    # povrch a střešní plášť
    x["impregnace"] = x["rk"] if (n(v.get("r_impregnace")) == 1 or p("impregnace_vzdy") == 1) else 0  # C93
    x["povrch_m2"] = x["impregnace"] * x["m3_celkem"] * p("m2_na_m3")                                # C94
    r_lat, r_fol, r_kry = n(v.get("r_latovani")), n(v.get("r_folie")), n(v.get("r_krytina"))
    r_izo, r_bed, r_kle = n(v.get("r_izolace")), n(v.get("r_bedneni")), n(v.get("r_klempir"))
    x["kontralate_bm"] = (1 - x["plocha"]) * r_lat * x["plocha_st"] / (p("vaznik_roztec") if x["vazniky"] == 1 else p("roztec_krokvi"))
    x["krytina_urcena"] = 1 if v.get("krytina_klic") else 0
    x["podklad_m2"] = r_lat * x["krytina_urcena"] * x["plocha_st"]                                                         # C96
    x["folie_m2"] = (1 - x["plocha"]) * r_fol * x["plocha_st"]                              # C97
    x["krytina_m2"] = r_kry * x["krytina_urcena"] * x["plocha_st"]                                                         # C98
    x["hreb_naroz_bm"] = r_kry * x["krytina_urcena"] * (x["hreben_bm"] + x["naroz_bm"])                                    # C99
    x["izol_m2"] = r_izo * (x["plocha_vnitrni"] if x["zat"] == "mezi" else 0)                        # C100
    x["izol_strop_m2"] = r_izo * (x["pudorys_obj"] if x["zat"] == "strop" else 0)                    # C101
    x["nadkrok_m2"] = r_izo * (x["plocha_vnitrni"] if x["zat"] == "nad" else 0)                      # C102
    x["zaklop_m2"] = x["nadkrok_m2"] * (1 - x["podbiti"]) * p("zaklop_nad")                          # C103
    x["parozab_m2"] = x["izol_m2"] + x["izol_strop_m2"] + x["nadkrok_m2"]                            # C104
    x["podhled_m2"] = r_bed * (x["plocha_st"] if p("bedneni_rozsah") == 2 else x["plocha_presahu"])  # C105
    x["plech"] = 1 if v.get("krytina_klic") in ("Plechová tašková", "Plechová falcovaná") else 0     # C106

    # klempířské prvky
    x["kl"] = r_kle                                                                                  # C108
    x["zlab_bm"] = x["kl"] * x["okap_bm"]                                                            # C109
    x["svody_ks"] = x["kl"] * (max(2, roundup(x["okap_bm"] / p("svod_na_bm"))) if x["okap_bm"] > 0 else 0)
    x["svod_bm"] = x["svody_ks"] * p("vyska_okapu")                                                  # C111
    x["haky_ks"] = x["kl"] * roundup(x["okap_bm"] / p("roztec_haku"))                                # C112
    x["zavetrna_bm"] = x["kl"] * (x["stit_bm"] + x["horni_bm"])                                      # C113
    x["okapnice_bm"] = x["kl"] * x["okap_bm"]                                                        # C114
    x["uzlabi_kl"] = x["kl"] * x["uzlabi_bm"]                                                        # C115
    x["komin_kl"] = x["kl"] * x["kominy"]                                                            # C116
    x["prostupy_ks"] = ((x["fve"] * p("prostupy_fve") + x["solar"] * p("prostupy_solar")
                         + x["tc"] * p("prostupy_tc") + x["klima"] * p("prostupy_klima"))
                        if r_kry + r_fol > 0 else 0)                                                 # C117
    x["vikyr_kl"] = x["kl"] * x["vikyre"]                                                            # C118

    # kotvení a spoje
    x["kotvy_ks"] = x["rk"] * roundup(x["pozed_bm"] / p("roztec_kotev"))                             # C120
    x["spojky_ks"] = x["rk"] * (x["krok_ks"] + x["vaz_ks"]) * p("spojky_krokev")                     # C121
    x["vruty_ks"] = x["rk"] * (x["krok_ks"] * p("vruty_krokev") + x["pasky_ks"] * p("vruty_pasek"))  # C122
    x["svorniky_ks"] = x["rk"] * (x["sloupky_ks"] * p("svorn_sloupek") + x["hamb_ks"] * p("svorn_hamb")
                                  + x["n_vazeb"] * 2)                                                # C123
    x["vruty_krytina"] = roundup(x["plech"] * x["krytina_m2"] * p("vruty_krytina_m2"))               # C124

    # montáž a vedlejší práce
    x["mk"] = n(v.get("r_montaz")) * x["rk"]                                                         # C126
    x["prace_na_stavbe"] = 1 if (x["mk"] + r_lat + r_fol + r_kry + r_izo + r_bed + r_kle) > 0 else 0
    # Počet montážníků vyplňuje technik; prázdný = bez montáže na stavbě (montáž, jeřáb, lešení, demontáž, četa).
    x["osob_navrh"] = osob_navrh(x["plocha_st"], d)                                                   # dřív Vstupy!E48
    x["ceta"] = 1 if n(v.get("montazniku")) > 0 else 0
    x["na_stavbe"] = x["prace_na_stavbe"] * x["ceta"]                                                # C127
    x["osob"] = max(2, n(v.get("montazniku"))) if x["ceta"] else 0                                   # C128
    x["k_rychl"] = p("k_osob4") if x["osob"] >= 4 else (p("k_osob3") if x["osob"] == 3 else p("k_osob2"))
    kr = x["k_rychl"] * x["ceta"]
    x["h_krov"] = (x["mk"] * x["plocha_st"] * (pr("h_m2_vaznik") if x["vazniky"] == 1 else pr("h_m2_krov"))
                   * (p("k_pohled_montaz") if x["pohled"] == 1 else 1) * kr)                         # C130
    x["h_podbiti"] = x["mk"] * x["podbiti_m2"] * pr("h_m2_podbiti") * kr                             # C131
    x["h_vikyre"] = x["mk"] * x["vikyre"] * pr("h_vikyr") * kr                                       # C132
    x["h_vymeny"] = x["mk"] * (x["okna"] + x["kominy"]) * pr("h_vymena") * kr                        # C133
    x["h_latovani"] = r_lat * x["plocha_st"] * pr("h_m2_latovani") * kr                                     # C134
    x["h_folie"] = x["folie_m2"] * pr("h_m2_folie") * kr                                             # C135
    x["h_krytina"] = x["krytina_m2"] * pr("h_m2_krytina_krov") * kr                                  # C136
    x["h_izolace"] = (x["izol_m2"] + x["izol_strop_m2"]) * pr("h_m2_izolace") * kr                   # C137
    x["h_nadkrok"] = x["nadkrok_m2"] * pr("h_m2_nadkrokev") * kr                                     # C138
    x["h_prostupy"] = x["prostupy_ks"] * pr("h_prostup") * kr                                        # C139
    x["h_podhled"] = x["podhled_m2"] * pr("h_m2_podhled") * kr                                       # C140
    x["h_klempir"] = ((x["zlab_bm"] + x["svod_bm"] + x["zavetrna_bm"] + x["okapnice_bm"] + x["uzlabi_kl"])
                      * pr("h_bm_klempir") + (x["komin_kl"] + x["vikyr_kl"]) * p("h_klemp_kus")) * kr  # C141
    x["demontaz"] = (1 if (v.get("typ_stavby") == "Rekonstrukce – výměna krovu"
                          or n(v.get("ai_demontaz")) == 1) else 0) * x["ceta"]                      # C142
    x["h_demontaz"] = x["demontaz"] * x["pudorys_st"] * pr("h_m2_demontaz_krov") * kr                # C143
    x["jerab_dny"] = x["mk"] * x["ceta"] * p("jerab_dny")                                                        # C144
    x["leseni"] = x["na_stavbe"] if (p("leseni_nase") == 1 or n(v.get("ai_leseni")) == 1) else 0     # C145
    x["mont_h"] = (x["h_krov"] + x["h_podbiti"] + x["h_vikyre"] + x["h_vymeny"] + x["h_latovani"]
                   + x["h_folie"] + x["h_krytina"] + x["h_izolace"] + x["h_nadkrok"] + x["h_podhled"]
                   + x["h_klempir"] + x["h_prostupy"] + x["h_demontaz"])                             # C146
    den = max(1, x["osob"]) * pr("hod_den")

    def dny(h):
        return roundup(h / den) if h > 0 else 0
    x["dny_krov"] = dny(x["h_krov"] + x["h_podbiti"] + x["h_vikyre"] + x["h_vymeny"] + x["h_demontaz"])  # C155
    x["dny_zatepleni"] = dny(x["h_izolace"] + x["h_nadkrok"] + x["h_podhled"])                       # C156
    x["dny_krytina"] = dny(x["h_latovani"] + x["h_folie"] + x["h_krytina"] + x["h_prostupy"] + x["h_klempir"])
    x["mont_dny"] = x["dny_krov"] + x["dny_zatepleni"] + x["dny_krytina"]                            # C147
    x["jizdy"] = (max(1, roundup((x["m3_celkem"] + x["vaz_m2"] * 0.03) / p("m3_na_jizdu")))
                  if x["m3_celkem"] + x["vaz_m2"] + x["krytina_m2"] > 0 else 0)                      # C148
    x["najezd_navrh"] = x["mont_dny"] * pr("najezd_km_den")              # prázdný nájezd = doprava čety se nepočítá

    # kontrola a DPH
    x["pd_odchylka"] = abs(x["m3_fve"] - x["m3_pd"]) / x["m3_pd"] if x["m3_pd"] > 0 else 0           # C150
    duvody = []
    if x["L"] == 0 or x["W"] == 0:
        duvody.append("chybí rozměry objektu")
    if x["atyp"] == 1:
        duvody.append("atypická střecha")
    if tk in ("Kombinace v krovu", "Nevím – navrhněte", ""):
        duvody.append("konstrukci navrhne technik")
    if r_kry == 1 and not x["krytina_urcena"]:
        duvody.append("krytina neurčena – krytina, podklad, hřebenáče a pokládka nejsou v kalkulaci")
    duvody += _duvody_cety(v, x)
    if x["fve"] + x["solar"] > 0:
        duvody.append("fotovoltaika / solární ohřev – ověřit statiku")
    if x["pohled"] == 1 and x["zat"] == "mezi" and r_izo == 1:
        duvody.append("pohledový krov se zateplením mezi krokve – ověřit skladbu")
    if x["pohled"] == 1 and x["vazniky"] == 1:
        duvody.append("pohledové provedení u příhradových vazníků – ověřit")
    if r_izo == 0 and (x["zat"] == "nad" or "krokve" in zat or "strop" in zat):
        duvody.append("zateplení zvoleno, ale izolace není v rozsahu dodávky")
    if x["pd_odchylka"] > 0.25:
        duvody.append("výpočet řeziva se liší od PD o více než 25 %")
    if r_kry == 1 and r_lat == 0:
        duvody.append("krytina bez laťování / bednění v rozsahu")
    if x["demontaz"] == 1:
        duvody.append("demontáž stávajícího krovu")
    if x["vazniky"] == 1 and x["valba"] + x["polovalba"] > 0:
        duvody.append("vazníky u valbové střechy")
    x["kontrola_duvod"] = "; ".join(duvody)                                                          # C151
    x["kontrola_auto"] = 1 if duvody else 0                                                          # C152
    x["dph"] = (p("dph_snizena") if (x["na_stavbe"] == 1 and v.get("typ_stavby") != "Hospodářská / komerční stavba")
                else p("dph_zakladni"))                                                              # C153
    return x


# --- střecha po částech

# veličiny, které se přes části sčítají (plochy, délky, kubatury, kusy, hodiny)
SOUCET = (
    "pudorys_obj", "pudorys_st", "plocha_st", "plocha_vnitrni", "plocha_presahu", "okap_bm", "stit_bm", "horni_bm",
    "hreben_bm", "naroz_bm", "uzlabi_bm", "obvod", "vikyre", "okna", "kominy", "krok_bm", "krok_ks", "m3_krok",
    "m3_naroz", "pozed_bm", "m3_pozed", "nvaz", "m3_vaz", "n_vazeb", "sloupky_ks", "m3_sloupky", "m3_klest",
    "pasky_ks", "m3_pasky", "hamb_ks", "m3_hamb", "m3_vikyre", "m3_vymeny", "m3_vypocet", "m3_fve", "podbiti_m2",
    "vaz_ks", "vaz_m2", "kontralate_bm", "podklad_m2", "folie_m2", "krytina_m2", "hreb_naroz_bm", "izol_m2",
    "izol_strop_m2", "nadkrok_m2", "zaklop_m2", "parozab_m2", "podhled_m2", "zlab_bm", "svody_ks", "svod_bm",
    "haky_ks", "zavetrna_bm", "okapnice_bm", "uzlabi_kl", "komin_kl", "vikyr_kl", "kotvy_ks", "spojky_ks",
    "vruty_ks", "svorniky_ks", "vruty_krytina", "h_krov", "h_podbiti", "h_vikyre", "h_vymeny", "h_latovani",
    "h_folie", "h_krytina", "h_izolace", "h_nadkrok", "h_podhled", "h_klempir", "h_demontaz",
)
MAXIMUM = ("jerab_dny", "leseni", "demontaz", "na_stavbe", "prace_na_stavbe", "rk", "mk", "ceta", "krytina_urcena")
# Ostatní veličiny se berou z hlavní střechy – mimo jiné prostupy pro technologie (FVE, TČ…), které patří k objektu.


def vstupy_casti(v, cast, d):
    """Vstupy jedné další části: vše z hlavní střechy kromě geometrie a krytiny, které má část vlastní."""
    from .krov_parametry import CAST_KLICE
    vc = {k: h for k, h in v.items() if k not in CAST_KLICE and k != "krytina_klic"}
    vc.update({k: cast[k] for k in CAST_KLICE if k in cast})
    if not cast.get("krytina") and vc.get("tvar_strechy") != PLOCHA:    # bez volby = krytina hlavní (plochá: žádná)
        vc["krytina"] = v.get("krytina")
        vc["krytina_klic"] = v.get("krytina_klic") or _krytina_klic(vc, d)
    else:
        vc["krytina_klic"] = _krytina_klic(vc, d)
    return vc


def vypocet_casti(v, casti, d):
    """Výpočet střechy z více částí: každá část zvlášť, pak součet; četa, dny, doprava a PD za celou střechu."""
    from .krov_parametry import NAZEV_HLAVNI
    p, pr = d.p, d.pr
    vs = [dict(v)] + [vstupy_casti(v, c, d) for c in casti]
    nazvy = [v.get("nazev_casti") or NAZEV_HLAVNI] + [c.get("nazev_casti") or f"Část {i + 2}" for i, c in enumerate(casti)]
    for vc in vs:
        vc["reziva_m3_pd"] = 0
        vc["najezd_km"] = 0
        vc["montazniku"] = v.get("montazniku")
    xs = [vypocet(vc, d) for vc in vs]

    x = dict(xs[0])
    for k in SOUCET:
        x[k] = sum(xi[k] for xi in xs)
    for k in MAXIMUM:
        x[k] = max(xi[k] for xi in xs)
    x["osob_navrh"] = osob_navrh(x["plocha_st"], d)
    x["k_zatizeni"] = x["m3_fve"] / x["m3_vypocet"] if x["m3_vypocet"] else xs[0]["k_zatizeni"]
    x["m3_pd"] = n(v.get("reziva_m3_pd"))
    x["m3_celkem"] = x["rk"] * (x["m3_pd"] if x["m3_pd"] > 0 else x["m3_fve"])
    jm = x["rk"] * x["m3_vypocet"]
    x["sk"] = x["m3_celkem"] / jm if jm else 1.0
    x["m3_pohled"] = x["pohled"] * x["m3_celkem"]
    x["povrch_m2"] = x["impregnace"] * x["m3_celkem"] * p("m2_na_m3")
    x["plech"] = max(xi["plech"] for xi in xs)
    x["mont_h"] = (x["h_krov"] + x["h_podbiti"] + x["h_vikyre"] + x["h_vymeny"] + x["h_latovani"] + x["h_folie"]
                   + x["h_krytina"] + x["h_izolace"] + x["h_nadkrok"] + x["h_podhled"] + x["h_klempir"]
                   + x["h_prostupy"] + x["h_demontaz"])
    den = max(1, x["osob"]) * pr("hod_den")

    def dny(h):
        return roundup(h / den) if h > 0 else 0
    x["dny_krov"] = dny(x["h_krov"] + x["h_podbiti"] + x["h_vikyre"] + x["h_vymeny"] + x["h_demontaz"])
    x["dny_zatepleni"] = dny(x["h_izolace"] + x["h_nadkrok"] + x["h_podhled"])
    x["dny_krytina"] = dny(x["h_latovani"] + x["h_folie"] + x["h_krytina"] + x["h_prostupy"] + x["h_klempir"])
    x["mont_dny"] = x["dny_krov"] + x["dny_zatepleni"] + x["dny_krytina"]
    x["jizdy"] = (max(1, roundup((x["m3_celkem"] + x["vaz_m2"] * 0.03) / p("m3_na_jizdu")))
                  if x["m3_celkem"] + x["vaz_m2"] + x["krytina_m2"] > 0 else 0)
    x["najezd_navrh"] = x["mont_dny"] * pr("najezd_km_den")
    x["pd_odchylka"] = abs(x["m3_fve"] - x["m3_pd"]) / x["m3_pd"] if x["m3_pd"] > 0 else 0

    duvody = []
    for i, xi in enumerate(xs):
        for duvod in filter(None, xi["kontrola_duvod"].split("; ")):
            if duvod.startswith(("počet montážníků nevyplněn", "nájezd čety nevyplněn")):
                continue                                   # za celou střechu níže
            if duvod == "chybí rozměry objektu" and i > 0:
                duvod = f"chybí rozměry části {nazvy[i]}"
            if duvod not in duvody:
                duvody.append(duvod)
    if x["pd_odchylka"] > 0.25:
        duvody.append("výpočet řeziva se liší od PD o více než 25 %")
    duvody += _duvody_cety(v, x)
    x["kontrola_duvod"] = "; ".join(duvody)
    x["kontrola_auto"] = 1 if duvody else 0

    x["casti"] = [{"cast": i + 1, "nazev": nazvy[i], "tvar": xi["tvar"], "sklon": xi["sklon"],
                   "delka_mm": n(vc.get("delka_mm")), "sirka_mm": n(vc.get("sirka_mm")), "plocha_st": xi["plocha_st"],
                   "krytina": (vc.get("krytina_klic") or "") if n(vc.get("r_krytina")) else "",
                   "krytina_v_dodavce": bool(n(vc.get("r_krytina"))), "krytina_m2": xi["krytina_m2"], "m3": xi["m3_fve"] * xi["rk"],
                   "h_montaz": xi["mont_h"]}
                  for i, (vc, xi) in enumerate(zip(vs, xs))]
    skupiny = {}
    for c, vc, xi in zip(x["casti"], vs, xs):
        # skupina podle druhu krytiny i když krytina není v dodávce: podklad (laťování / bednění) se řídí krytinou
        klic = vc.get("krytina_klic") or ""
        g = skupiny.setdefault(klic, {"klic": klic, "casti": [], "nazvy": [], "podklad_m2": 0.0, "krytina_m2": 0.0})
        g["casti"].append(c["cast"])
        g["nazvy"].append(c["nazev"])
        g["podklad_m2"] += xi["podklad_m2"]
        g["krytina_m2"] += xi["krytina_m2"]
    x["krytiny"] = list(skupiny.values())
    return x


def _radky(v, x, d):
    """List Kalkulace – automatické řádky: (kód, sekce, název, ceník ID, množství, MJ, prořez, jedn. cena)."""
    p, pr = d.p, d.pr
    rez = "Řezivo|" + str(v.get("material_klic") or "")

    def cenik(cid, e, prorez=0.0):
        return cid, e, d.mj(cid), prorez, d.cena(cid)

    def volba(klic, e, prorez=0.0):
        cid = d.id_podle_volby(klic)
        if cid is None:
            return ("chybí" if e != 0 else "–"), e, "", prorez, 0.0
        return cid, e, d.mj(cid), prorez, d.cena(cid)

    def prace_h(e, sazba="sazba_montaz"):
        return None, e, "h", 0.0, pr(sazba)

    def prace_j(e, mj, klic_ceny):
        return None, e, mj, 0.0, pr(klic_ceny)

    rk, k_z, sk = x["rk"], x["k_zatizeni"], x["sk"]
    drevo = p("prorez_drevo")
    pz, pf, pi, pp = p("prorez_krytina"), p("prorez_folie"), p("prorez_izolace"), p("prorez_palubky")
    izol_max = max(x["izol_m2"] + x["izol_strop_m2"], x["nadkrok_m2"])
    dop_izol = (pr("dop_izol_1") if izol_max <= pr("dop_izol_m2_1") else
                pr("dop_izol_2") if izol_max <= pr("dop_izol_m2_2") else pr("dop_izol_3"))
    radky = [
        ("P01", "P", "Zaměření stavby", *cenik("SL-001", p("zamereni_ano"))),
        ("P02", "P", "Projekt na výrobu", *cenik("SL-002", p("projekt_ano") * (1 if rk + x["na_stavbe"] > 0 else 0))),
        ("P03", "P", "Statický výpočet krovu", *cenik("SL-006", 1 if (p("statika_auto") == 1 and rk == 1 and
                                                                      v.get("projektova_dok") != "Mám PD včetně výkresu krovu") else 0)),
        ("A01", "A", "Krokve a nárožní krokve", *volba(rez, (x["m3_krok"] + x["m3_naroz"]) * k_z * sk * rk, drevo)),
        ("A02", "A", "Pozednice", *volba(rez, x["m3_pozed"] * k_z * sk * rk, drevo)),
        ("A03", "A", "Střední vaznice", *volba(rez, x["m3_vaz"] * k_z * sk * rk, drevo)),
        ("A08", "A", "Sloupky", *volba(rez, x["m3_sloupky"] * k_z * sk * rk, drevo)),
        ("A09", "A", "Kleštiny", *volba(rez, x["m3_klest"] * k_z * sk * rk, drevo)),
        ("A10", "A", "Pásky", *volba(rez, x["m3_pasky"] * k_z * sk * rk, drevo)),
        ("A04", "A", "Hambalky", *volba(rez, x["m3_hamb"] * k_z * sk * rk, drevo)),
        ("A05", "A", "Konstrukce vikýřů", *volba(rez, x["m3_vikyre"] * k_z * sk * rk, drevo)),
        ("A06", "A", "Výměny pro okna a komíny", *volba(rez, x["m3_vymeny"] * k_z * sk * rk, drevo)),
        ("A07", "A", "Příplatek – pohledová kvalita prvků", *cenik("DR-006", x["m3_pohled"])),
        ("V01", "V", "Příhradové vazníky – dodávka", *cenik("VZ-001", x["vaz_m2"])),
        ("B01", "B", "Kotvení pozednice (chemická kotva + závitová tyč)", *cenik("KO-004", x["kotvy_ks"])),
        ("B02", "B", "Krokvové spojky / úhelníky", *cenik("SP-003", x["spojky_ks"])),
        ("B03", "B", "Konstrukční vruty", *cenik("SP-001", x["vruty_ks"])),
        ("B04", "B", "Svorníky M12", *cenik("SP-002", x["svorniky_ks"])),
        ("B05", "B", "Vruty do plechové krytiny", *cenik("SP-004", x["vruty_krytina"])),
        ("E01", "E", "Impregnace – materiál", *volba("Povrch|Impregnace", x["povrch_m2"])),
        ("E02", "E", "Impregnace v dílně – práce", *prace_h(x["povrch_m2"] * pr("h_m2_impregnace"), "sazba_vyroba")),
        ("G01", "G", "Výroba prvků na CNC (Hundegger), opracování",
         *prace_h(x["m3_celkem"] * pr("h_m3_krov"), "sazba_vyroba")),
        ("G02", "G", "Příprava výroby, CNC data, administrace",
         *prace_h(pr("h_priprava") if rk + x["na_stavbe"] > 0 else 0, "sazba_vyroba")),
        ("G03", "G", "Pohledová úprava prvků (sražení hran, broušení)",
         *prace_h(x["m3_pohled"] * pr("h_m3_pohled"), "sazba_vyroba")),
        ("D01", "D", "Kontralatě", *cenik("LT-001", x["kontralate_bm"], drevo)),
        ("D02", "D", "Laťování / bednění pod krytinu", *volba("Podklad|" + str(v.get("krytina_klic") or ""), x["podklad_m2"], pz)),
        ("D03", "D", "Pojistná hydroizolace (difuzní fólie)", *cenik("FO-001", x["folie_m2"], pf)),
        ("D04", "D", "Krytina", *volba("Krytina|" + str(v.get("krytina_klic") or ""), x["krytina_m2"], pz)),
        ("D05", "D", "Hřebenáče a nárožáky vč. větracího pásu", *cenik("KR-301", x["hreb_naroz_bm"])),
        ("N01", "N", "Tepelná izolace mezi krokve", *cenik("IZ-001", x["izol_m2"], pi)),
        ("N02", "N", "Parotěsná zábrana", *cenik("IZ-002", x["parozab_m2"], pf)),
        ("N03", "N", "Palubky podhledu", *cenik("PO-001", x["podhled_m2"], pp)),
        ("N04", "N", "Podbití – pohledové palubky na krokve", *cenik("PO-002", x["podbiti_m2"], pp)),
        ("N05", "N", "Tepelná izolace na strop", *cenik("IZ-005", x["izol_strop_m2"], pi)),
        ("N06", "N", "Nadkrokevní izolace PIR vč. kotvení", *cenik("IZ-003", x["nadkrok_m2"], pi)),
        ("N07", "N", "Záklop pod nadkrokevní izolaci (OSB)", *cenik("IZ-004", x["zaklop_m2"], pp)),
        ("O01", "O", "Okapový žlab", *cenik("KL-001", x["zlab_bm"])),
        ("O02", "O", "Svody", *cenik("KL-002", x["svod_bm"])),
        ("O03", "O", "Háky žlabu", *cenik("KL-003", x["haky_ks"])),
        ("O04", "O", "Kotlíky, kolena, objímky", *cenik("KL-004", x["svody_ks"])),
        ("O05", "O", "Závětrné lišty", *cenik("KL-005", x["zavetrna_bm"], pz)),
        ("O06", "O", "Okapnice", *cenik("KL-009", x["okapnice_bm"], pz)),
        ("O07", "O", "Úžlabí", *cenik("KL-006", x["uzlabi_kl"], pz)),
        ("O08", "O", "Lemování komínů", *cenik("KL-007", x["komin_kl"])),
        ("O09", "O", "Oplechování vikýřů", *cenik("KL-008", x["vikyr_kl"])),
        ("O10", "O", "Prostupy střechou pro technologie", *cenik("KL-010", x["prostupy_ks"])),
        ("H01", "H", "Montáž krovu / vazníků", *prace_h(x["h_krov"])),
        ("H02", "H", "Montáž vikýřů", *prace_h(x["h_vikyre"])),
        ("H03", "H", "Výměny pro okna a komíny", *prace_h(x["h_vymeny"])),
        ("H04", "H", "Montáž podbití (palubky na krokve)", *prace_h(x["h_podbiti"])),
        ("R01", "R", "Kontralatě a laťování / bednění", *prace_h(x["h_latovani"])),
        ("R02", "R", "Pojistná hydroizolace", *prace_h(x["h_folie"])),
        ("R03", "R", "Pokládka krytiny", *prace_h(x["h_krytina"])),
        ("R04", "R", "Tepelná izolace a parozábrana", *prace_h(x["h_izolace"])),
        ("R05", "R", "Podhled z palubek", *prace_h(x["h_podhled"])),
        ("R06", "R", "Klempířské práce", *prace_h(x["h_klempir"])),
        ("R07", "R", "Nadkrokevní izolace vč. záklopu a parozábrany", *prace_h(x["h_nadkrok"])),
        ("R08", "R", "Prostupy střechou pro technologie", *prace_h(x["h_prostupy"])),
        ("M01", "M", "Autojeřáb", *cenik("LS-002", x["jerab_dny"])),
        ("M02", "M", "Obvodové lešení", *cenik("LS-003", x["leseni"] * x["obvod"])),
        ("M03", "M", "Demontáž stávajícího krovu a krytiny", *prace_h(x["h_demontaz"])),
        ("M04", "M", "Odvoz a likvidace odpadu", *cenik("SL-005", x["demontaz"] * x["pudorys_st"])),
        ("I01", "I", "Doprava řeziva / konstrukce krovu (paušál za dodávku)",
         *prace_j(max(1, roundup(x["m3_celkem"] / p("m3_na_jizdu"))) if x["m3_celkem"] + x["vaz_m2"] > 0 else 0,
                  "dodávka", "dop_konstrukce")),
        ("I02", "I", "Doprava izolace (paušál dle plochy)",
         None, 1 if x["izol_m2"] + x["izol_strop_m2"] + x["nadkrok_m2"] > 0 else 0, "dodávka", 0.0, dop_izol),
        ("I03", "I", "Doprava střešní krytiny (paušál)",
         *prace_j(1 if x["krytina_m2"] > 0 else 0, "dodávka", "dop_krytina")),
        ("L01", "L", "Doprava montážní čety", *prace_j(n(v.get("najezd_km")) if x["mont_dny"] > 0 else 0, "km",
                                                      "kc_km_osobni")),
        ("L02", "L", "Diety / stravné", *prace_j(x["mont_dny"] * x["osob"], "os.den", "dieta")),
        ("L03", "L", "Ubytování", *prace_j(max(0, x["mont_dny"] - 1) * x["osob"] if n(v.get("ubytovani")) == 1 else 0,
                                          "os.noc", "ubytovani")),
        ("J01", "J", "Obal dle objemu řeziva", *cenik("OB-001", x["m3_celkem"])),
        ("J02", "J", "Obal – paušál", *cenik("OB-002", 1 if x["m3_celkem"] > 0 else 0)),
        ("K01", "K", "Jiná položka (ručně)", None, 0.0, "ks", 0.0, 0.0),
    ]
    skupiny = [g for i, g in enumerate(x.get("krytiny") or []) if i == 0 or g["klic"]]
    if len(skupiny) > 1:                     # části s různou krytinou → podklad a krytina zvlášť pro každou
        rozdelene = []
        for r in radky:
            if r[0] not in ("D02", "D04"):
                rozdelene.append(r)
                continue
            pfx, pole = ("Podklad|", "podklad_m2") if r[0] == "D02" else ("Krytina|", "krytina_m2")
            for i, g in enumerate(skupiny):
                kod = r[0] if i == 0 else f"{r[0]}.{g['casti'][0]}"
                rozdelene.append((kod, "D", f"{r[2]} – {g['klic']} ({', '.join(g['nazvy'])})",
                                  *volba(pfx + g["klic"], g[pole], pz)))
        radky = rozdelene
    return radky


# Vypnuté řádky (korekce „vypnuto“): které veličiny popisu nabídky se tím ruší
TEXT_VYPNUTO = {
    "A04": ["hamb_ks"], "A05": ["vikyre"], "A06": ["okna", "kominy"], "V01": ["vaz_ks"],
    "B03": ["vruty_ks"], "B04": ["svorniky_ks"], "B05": ["vruty_krytina"],
    "D01": ["kontralate_bm"], "D02": ["podklad_m2"], "D03": ["folie_m2"], "D04": ["krytina_m2"], "D05": ["hreb_naroz_bm"],
    "N01": ["izol_m2"], "N02": ["parozab_m2"], "N03": ["podhled_m2"], "N04": ["podbiti_m2"], "N05": ["izol_strop_m2"],
    "N06": ["nadkrok_m2", "zaklop_m2"], "N07": ["zaklop_m2"],
    "O01": ["zlab_bm"], "O05": ["zavetrna_bm"], "O06": ["okapnice_bm"], "O07": ["uzlabi_kl"], "O08": ["komin_kl"],
    "O09": ["vikyr_kl"], "O10": ["prostupy_ks"],
    "H04": ["h_podbiti"], "R01": ["h_latovani"], "R02": ["h_folie"], "R03": ["h_krytina"], "R04": ["h_izolace"],
    "R05": ["h_podhled"], "R06": ["h_klempir"], "R07": ["h_nadkrok"], "R08": ["h_prostupy"],
    "M01": ["jerab_dny"], "M02": ["leseni"],
}


# Řádek A03 „Střední vaznice, sloupky, kleštiny, pásky“ byl rozdělen (v0.12.0) na A03 vaznice, A08 sloupky,
# A09 kleštiny, A10 pásky. Starší korekce A03 se převedou tak, aby výsledek zůstal stejný.
A03_PUVODNI = "Střední vaznice, sloupky, kleštiny, pásky"
A03_DELENI = ("A08", "A09", "A10")


def prevod_korekci(korekce):
    korekce = dict(korekce or {})
    a03 = korekce.get("A03")
    if not a03 or any(k in korekce for k in A03_DELENI):
        return korekce
    a03 = dict(a03)
    for kod in A03_DELENI:
        nova = {}
        if a03.get("vypnuto"):
            nova["vypnuto"] = True
        if _je(a03.get("mnozstvi")):
            nova["mnozstvi"] = 0.0                 # ruční množství A03 už obsahuje i tyto prvky
        elif _je(a03.get("cena")):
            nova["cena"] = a03["cena"]
        if nova:
            nova["duvod"] = a03.get("duvod") or "převzato z dřívějšího společného řádku A03"
            korekce[kod] = nova
    if _je(a03.get("mnozstvi")) and not a03.get("nazev"):
        a03["nazev"] = A03_PUVODNI                 # ruční množství platí pro celý původní řádek
    korekce["A03"] = a03
    return korekce


def vypnute_radky(korekce):
    return {kod for kod, k in (korekce or {}).items() if k.get("vypnuto")}


def bez_vypnutych(v, x, d, vypnute):
    """Veličiny po vypnutí řádků: vypnuté řezivo (A01–A06) se odečte z objemu krovu, takže klesne i CNC výroba,
    pohledová úprava, impregnace, doprava a obal; vypnuté hambalky ruší i své svorníky."""
    if not vypnute:
        return x
    x = dict(x)
    m3_vyp = sum(r[4] for r in _radky(v, x, d) if r[0] in vypnute and r[1] == "A" and r[0] != "A07")
    if m3_vyp:
        x["m3_celkem"] = max(0.0, x["m3_celkem"] - m3_vyp)
        x["m3_pohled"] = x["pohled"] * x["m3_celkem"]
        x["povrch_m2"] = x["impregnace"] * x["m3_celkem"] * d.p("m2_na_m3")
    if "A04" in vypnute:
        x["svorniky_ks"] = max(0.0, x["svorniky_ks"] - x["rk"] * x["hamb_ks"] * d.p("svorn_hamb"))
    return x


def _x_pro_texty(x, vypnute):
    if not vypnute:
        return x
    x = dict(x)
    for kod in vypnute:
        for klic in TEXT_VYPNUTO.get(kod, []):
            x[klic] = 0
    return x


def _prvky_vaznic(x, vyp):
    """Text střední vaznice se sloupky, kleštinami a pásky – jen ze zahrnutých řádků A03, A08, A09, A10."""
    doplnky = [(kod, sedmy, prvni) for kod, sedmy, prvni in (("A08", "sloupky", "sloupky"),
                                                            ("A09", "kleštinami", "kleštiny"),
                                                            ("A10", "pásky", "pásky")) if kod not in vyp]
    if "A03" in vyp:
        return [prvni for _, _, prvni in doplnky]
    text = f"{text0(x['nvaz'])} ks střední vaznice"
    if doplnky:
        slova = [sedmy for _, sedmy, _ in doplnky]
        text += " se " + (", ".join(slova[:-1]) + " a " + slova[-1] if len(slova) > 1 else slova[0])
    return [text]


def _je(v):
    return v is not None and v != ""


def kalkulace(v, x, d, korekce=None, koeficienty=None):
    """List Kalkulace: řádky s automatikou a ručními korekcemi, mezisoučty sekcí a souhrn."""
    korekce = korekce or {}
    koeficienty = koeficienty or {}
    polozky = []
    zaporne = []
    for kod, sekce, nazev, cid, mnoz, mj, prorez, cena in _radky(v, x, d):
        if isinstance(mnoz, (int, float)) and mnoz < -1e-9:    # nesmyslné vstupy → nikdy záporné množství
            zaporne.append(kod)
            mnoz = 0.0
        k = korekce.get(kod, {})
        cid_pouzite = k.get("cenik_id") if _je(k.get("cenik_id")) else cid
        cena_auto = cena
        mj_auto = mj
        if _je(k.get("cenik_id")) and k["cenik_id"] != cid:               # ručně zvolená jiná položka ceníku
            cena_auto, mj_auto = d.cena(k["cenik_id"]), d.mj(k["cenik_id"])
        m_rucne = n(k["mnozstvi"]) if _je(k.get("mnozstvi")) else None
        c_rucne = n(k["cena"]) if _je(k.get("cena")) else None
        prorez_pouzity = n(k["prorez"]) if _je(k.get("prorez")) else prorez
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
    for pismeno, nazev, klic in SEKCE:
        naklad = sum(r["naklad"] for r in polozky if r["sekce"] == pismeno)
        koef_auto = d.p(klic, 1.0)
        koef = n(koeficienty[pismeno]) if _je(koeficienty.get(pismeno)) else koef_auto
        sekce[pismeno] = {"nazev": nazev, "naklad": naklad, "koef_auto": koef_auto, "koef": koef,
                          "cena": naklad * koef}
    naklady = sum(s["naklad"] for s in sekce.values())
    cena = sum(s["cena"] for s in sekce.values())

    # minimální zisk u malých zakázek (Kalkulace!M128:M136)
    p = d.p
    plocha = x["plocha_st"]
    if p("mz_zapnuto") != 1:
        min_zisk = 0.0
    elif plocha <= p("mz_x1"):
        min_zisk = p("mz_y1")
    elif plocha <= p("mz_x2"):
        min_zisk = p("mz_y1") + (plocha - p("mz_x1")) * (p("mz_y2") - p("mz_y1")) / (p("mz_x2") - p("mz_x1"))
    elif plocha <= p("mz_x3"):
        min_zisk = p("mz_y2") + (plocha - p("mz_x2")) * (p("mz_y3") - p("mz_y2")) / (p("mz_x3") - p("mz_x2"))
    elif plocha <= p("mz_x4"):
        min_zisk = p("mz_y3") + (plocha - p("mz_x3")) * (p("mz_y4") - p("mz_y3")) / (p("mz_x4") - p("mz_x3"))
    else:
        min_zisk = p("mz_y4")
    naklady_bez = sum(s["naklad"] for k, s in sekce.items() if k not in BEZ_NAVYSENI)
    cena_bez = sum(s["cena"] for k, s in sekce.items() if k not in BEZ_NAVYSENI)
    cilova = max(cena_bez, naklady_bez * (1 + min_zisk))
    navyseni = cilova - cena_bez
    koef_navyseni = 1 + navyseni / cena_bez if cena_bez > 0 else 1.0
    souhrn = {
        "naklady": naklady, "cena": cena, "zisk": cena - naklady,
        "zisk_pct": (cena - naklady) / cena if cena else 0.0, "prumerny_koef": cena / naklady if naklady else 0.0,
        "plocha_st": plocha, "min_zisk": min_zisk, "naklady_bez": naklady_bez, "cena_bez": cena_bez,
        "zisk_bez": cena_bez / naklady_bez - 1 if naklady_bez else 0.0, "cilova_cena": cilova,
        "navyseni": navyseni, "koef_navyseni": koef_navyseni,
        "chybi_ceny": sum(1 for r in polozky if r["cenik_id"] == "chybí"),
        "zaporne": zaporne,
    }
    return polozky, sekce, souhrn


def _popisy(v, x, d, polozky):
    """Popisy položek nabídky pro klienta (Nabídka!C5:C19) – jen z toho, co kalkulace skutečně obsahuje
    (vypnuté řádky se do textu nedostanou)."""
    p = d.p
    vyp = {r["kod"] for r in polozky if r.get("zahrnout") is False}
    mat = str(v.get("material_klic") or "")
    if x["vazniky"] == 1:
        casti_k = ([f"Příhradové vazníky ({text0(x['vaz_ks'])} ks, rozteč {fixed(p('vaznik_roztec'), 2)} m)"]
                   if "V01" not in vyp else []) + ([f"pozednice z materiálu {mat}"] if "A02" not in vyp else [])
        konstrukce = (" a ".join(casti_k) + ".") if casti_k else ""
        konstrukce = konstrukce[:1].upper() + konstrukce[1:]
    else:
        prvky = []                                  # jen prvky, jejichž řádek kalkulace je zahrnutý
        if "A01" not in vyp:
            prvky += ["krokve"] + (["nárožní krokve"] if x["naroz_bm"] > 0 else [])
        if "A02" not in vyp:
            prvky.append("pozednice")
        if x["nvaz"] > 0:
            prvky += _prvky_vaznic(x, vyp)
        if x["hamb_ks"] > 0:
            prvky.append("hambalky")
        if x["vikyre"] > 0:
            prvky.append(f"konstrukce {text0(x['vikyre'])} vikýřů")
        if x["okna"] > 0 and x["kominy"] > 0:
            prvky.append("výměny pro střešní okna a komíny")
        elif x["okna"] > 0:
            prvky.append("výměny pro střešní okna")
        elif x["kominy"] > 0:
            prvky.append("výměny pro komíny")
        uvod = "" if x.get("casti") else f"{x['tvar']} střecha, sklon {text0(x['sklon'])}°, "
        konstrukce = f"{uvod}{'k' if uvod else 'K'}lasický krov z materiálu {mat}: {', '.join(prvky)}. "
        if "A01" not in vyp:
            konstrukce += (f"Krokve {text0(x['krok_b'] * 1000)} × {text0(x['krok_h'] * 1000)} mm, rozteč "
                           f"{text0(x['roztec'] * 1000)} mm, celkem {fixed(x['m3_celkem'], 2)} m³ řeziva.")
        else:
            konstrukce += f"Celkem {fixed(x['m3_celkem'], 2)} m³ řeziva."
    if x["pohled"] == 1 and "A07" not in vyp:
        konstrukce += (" Pohledové provedení – hoblované prvky se sraženými hranami"
                       + (", podbití z pohledových palubek" if x["podbiti"] == 1 and "N04" not in vyp else "") + ".")
    if x.get("casti"):
        konstrukce += (f" Střecha z {len(x['casti'])} částí – " + "; ".join(
            f"{c['nazev']}: {c['tvar'].lower()}, sklon {text0(c['sklon'])}°, {text0(c['delka_mm'])} × "
            f"{text0(c['sirka_mm'])} mm, {fixed(c['plocha_st'], 1)} m²" for c in x["casti"])
                       + f". Celková plocha střechy {fixed(x['plocha_st'], 1)} m².")
    else:
        konstrukce += (f" Objekt {text0(n(v.get('delka_mm')))} × {text0(n(v.get('sirka_mm')))} mm, plocha střechy "
                       f"{fixed(x['plocha_st'], 1)} m².")

    spoj = (f"Kotvení pozednice chemickými kotvami ({text0(x['kotvy_ks'])} ks), krokvové spojky a úhelníky"
            + (", svorníky" if x["svorniky_ks"] > 0 else "") + (", konstrukční vruty" if x["vruty_ks"] > 0 else "")
            + (", vruty do krytiny" if x["vruty_krytina"] > 0 else "") + ".")
    impreg = f"Impregnace prvků krovu proti dřevokaznému hmyzu a houbám, {fixed(x['povrch_m2'], 0)} m² povrchu."
    vyroba = ("Přířez a opracování prvků na CNC lince Hundegger"
              + (", pohledová úprava (sražení hran, broušení)" if x["pohled"] == 1 else "")
              + ", příprava výroby, balení a ochrana materiálu pro přepravu.")
    kr = str(v.get("krytina_klic") or "")
    bedneni = ("Plechová falcovaná", "Břidlice", "Asfaltový šindel", "Vegetační střecha", "EPDM / plochá fólie")
    skupiny = [g for i, g in enumerate(x.get("krytiny") or [])
               if g["podklad_m2"] + g["krytina_m2"] > 0 and ("D04" if i == 0 else f"D04.{g['casti'][0]}") not in vyp]
    plast = ""
    if x["kontralate_bm"] > 0:
        plast += ", kontralatě"
    if x["podklad_m2"] > 0 and len(skupiny) > 1:
        druhy = {g["klic"] in bedneni for g in skupiny if g["podklad_m2"] > 0}
        plast += (", laťování a celoplošné bednění" if len(druhy) > 1 else
                  ", celoplošné bednění" if True in druhy else ", laťování")
    elif x["podklad_m2"] > 0:
        plast += ", celoplošné bednění" if kr in bedneni else ", laťování"
    if x["folie_m2"] > 0:
        plast += ", pojistná hydroizolace"
    if x["krytina_m2"] > 0 and len(skupiny) > 1:
        plast += (", krytina " + ", ".join(f"{g['klic']} {fixed(g['krytina_m2'], 1)} m²"
                                           for g in skupiny if g["krytina_m2"] > 0)
                  + (" vč. hřebenáčů" if x["hreb_naroz_bm"] > 0 else ""))
    elif x["krytina_m2"] > 0:
        plast += f", krytina {kr} {fixed(x['krytina_m2'], 1)} m² vč. hřebenáčů"
    plast = "Dodávka: " + mid_od_3(plast + ".")
    if x["izol_m2"] + x["izol_strop_m2"] + x["nadkrok_m2"] + x["podhled_m2"] + x["podbiti_m2"] == 0:
        izol = ""
    else:
        s = ""
        if x["izol_m2"] > 0:
            s += f", tepelná izolace mezi krokve {fixed(x['izol_m2'], 1)} m²"
        if x["izol_strop_m2"] > 0:
            s += f", tepelná izolace na strop {fixed(x['izol_strop_m2'], 1)} m²"
        if x["nadkrok_m2"] > 0:
            s += f", nadkrokevní izolace PIR {fixed(x['nadkrok_m2'], 1)} m²" + (" se záklopem OSB" if x["zaklop_m2"] > 0 else "")
        if x["parozab_m2"] > 0:
            s += ", parotěsná zábrana"
        if x["podbiti_m2"] > 0:
            s += f", podbití z pohledových palubek {fixed(x['podbiti_m2'], 1)} m²"
        if x["podhled_m2"] > 0:
            s += f", palubkový podhled přesahů {fixed(x['podhled_m2'], 1)} m²"
        izol = "Dodávka: " + mid_od_3(s) + "."
    kl = ""
    if x["zlab_bm"] > 0:
        kl += f", žlaby {fixed(x['zlab_bm'], 1)} bm, {text0(x['svody_ks'])} svody"
    if x["zavetrna_bm"] > 0:
        kl += ", závětrné lišty"
    if x["okapnice_bm"] > 0:
        kl += ", okapnice"
    if x["uzlabi_kl"] > 0:
        kl += ", úžlabí"
    if x["komin_kl"] > 0:
        kl += ", lemování komínů"
    if x["vikyr_kl"] > 0:
        kl += ", oplechování vikýřů"
    if x["prostupy_ks"] > 0:
        kl += f", prostupy pro technologie na střeše ({text0(x['prostupy_ks'])} ks)"
    klemp = "Dodávka: " + mid_od_3(kl + ".")
    mont = ("Montáž krovu na stavbě" + (" vč. vikýřů" if x["vikyre"] > 0 else "")
            + (" a podbití z palubek" if x["h_podbiti"] > 0 else "")
            + f", {text0(x['osob'])}členná četa, předpoklad {text0(x['dny_krov'])} pracovních dní")
    if x["mont_dny"] > x["dny_krov"]:
        mont += (" (celá střecha vč. " + ("zateplení a " if x["dny_zatepleni"] > 0 else "")
                 + f"krytiny cca {text0(x['mont_dny'])} pracovních dní)")
    mont += "."
    m = ""
    for h, t in (("h_latovani", ", kontralatě a laťování"), ("h_folie", ", fólie"), ("h_krytina", ", pokládka krytiny"),
                 ("h_izolace", ", izolace"), ("h_nadkrok", ", nadkrokevní izolace"), ("h_podhled", ", podhled"),
                 ("h_klempir", ", klempířské práce"), ("h_prostupy", ", prostupy pro technologie")):
        if x[h] > 0:
            m += t
    plast_mont = "Montáž: " + mid_od_3(m) + "."
    if x["dny_krytina"] > 0:
        plast_mont += (" Předpoklad: " + (f"zateplení cca {text0(x['dny_zatepleni'])} prac. dní, "
                                          if x["dny_zatepleni"] > 0 else "")
                       + f"krytina a klempířské práce cca {text0(x['dny_krytina'])} prac. dní.")
    if x["jerab_dny"] + x["leseni"] + x["demontaz"] == 0:
        vedl = "Bez vedlejších prací."
    else:
        s = ""
        if x["jerab_dny"] > 0:
            s += ", autojeřáb pro montáž"
        if x["leseni"] > 0:
            s += ", obvodové lešení"
        if x["demontaz"] > 0:
            s += ", demontáž stávajícího krovu a krytiny, odvoz a likvidace odpadu"
        vedl = "Zajištění: " + mid_od_3(s) + "."
    naklad = {r["kod"]: r["naklad"] for r in polozky}
    dop = ""
    if naklad["I01"] > 0:
        dop += ", konstrukce krovu"
    if naklad["I02"] > 0:
        dop += ", izolace"
    if naklad["I03"] > 0:
        dop += ", střešní krytina"
    doprava = f"Doprava materiálu na stavbu – paušál za dodávky ({mid_od_3(dop)}), vč. nakládky a vykládky."
    km = next(r["mnozstvi"] for r in polozky if r["kod"] == "L01")
    ceta = (f"Doprava montážní čety – celkový nájezd {text0(round_half_up(km, 0))} km, stravné"
            + (" a ubytování" if n(v.get("ubytovani")) == 1 else "") + ".")
    return {
        1: "Zaměření objektu a stávajícího stavu technikem WOOD FORTE.",
        2: "Výrobní projekt krovu (výkresy, kusovník, data pro CNC).",
        3: "Statické posouzení a návrh dimenzí prvků krovu.",
        4: konstrukce, 5: spoj, 6: impreg, 7: vyroba, 8: plast, 9: izol, 10: klemp, 11: mont, 12: plast_mont,
        13: vedl, 14: doprava, 15: ceta,
    }


# Položky nabídky: číslo, název, zdroj ceny (řádek nebo sekce kalkulace), násobí se navýšením malé zakázky
NABIDKA = [
    (1, "Zaměření stavby", ("radek", ["P01"]), False),
    (2, "Projekt na výrobu", ("radek", ["P02"]), False),
    (3, "Statický výpočet krovu", ("radek", ["P03"]), False),
    (4, "Dřevěná konstrukce krovu", ("sekce", ["A", "V"]), True),
    (5, "Spojovací a kotevní materiál", ("sekce", ["B"]), True),
    (6, "Ochranná impregnace dřeva", ("sekce", ["E"]), True),
    (7, "Výroba krovu a balení", ("sekce", ["G", "J", "K"]), True),
    (8, "Střešní plášť – materiál", ("sekce", ["D"]), True),
    (9, "Tepelná izolace a podhled", ("sekce", ["N"]), True),
    (10, "Klempířské prvky", ("sekce", ["O"]), True),
    (11, "Montáž krovu", ("sekce", ["H"]), True),
    (12, "Montáž střešního pláště", ("sekce", ["R"]), True),
    (13, "Vedlejší práce a zařízení staveniště", ("sekce", ["M"]), True),
    (14, "Doprava materiálu", ("sekce", ["I"]), False),
    (15, "Doprava, stravné a ubytování čety", ("sekce", ["L"]), False),
]


# Bloky nabídky pro klienta (PDF): název bloku a čísla položek NABIDKA
SKUPINY_NABIDKY = [
    ("Příprava a projekt", [1, 2, 3]),
    ("Dřevěná konstrukce krovu", [4, 5, 6, 7]),
    ("Střešní plášť, izolace a klempířské prvky", [8, 9, 10]),
    ("Montáž a práce na stavbě", [11, 12, 13]),
    ("Doprava", [14, 15]),
]


def nabidka(v, x, d, polozky, sekce, souhrn, korekce=None, vypnute=None):
    korekce = korekce or {}
    zaokr = d.p("zaokrouhleni") or 1
    popisy = _popisy(v, _x_pro_texty(x, vypnute), d, polozky)
    radek_cena = {r["kod"]: r["naklad"] * sekce[r["sekce"]]["koef"] for r in polozky}
    vysledek = []
    for cislo, nazev, (druh, zdroj), navysit in NABIDKA:
        if druh == "radek":
            zaklad = sum(radek_cena[k] for k in zdroj)
        else:
            zaklad = sum(sekce[s]["cena"] for s in zdroj)
        if navysit:
            zaklad *= souhrn["koef_navyseni"]
        cena = roundup(zaklad / zaokr) * zaokr
        k = korekce.get(cislo, {})
        zahrnout = cena > 0 if k.get("zahrnout") in (None, "") else bool(k["zahrnout"])
        # Ručně upravený text platí, dokud se nezmění obsah položky. Změní-li se automatický text (vypnutý řádek,
        # jiné množství, parametry), ruční text by klientovi sliboval něco jiného → použije se nový automatický
        # a ruční úprava se ukáže technikovi ke kontrole.
        popis, zastaraly = popisy[cislo], None
        if k.get("popis"):
            if k.get("popis_zaklad") is not None and k["popis_zaklad"] != popisy[cislo]:
                zastaraly = k["popis"]
            else:
                popis = k["popis"]
        vysledek.append({"cislo": cislo, "nazev": k.get("nazev") or nazev, "popis": popis,
                         "popis_auto": popisy[cislo], "popis_zastaraly": zastaraly, "mnozstvi": 1, "mj": "kpl",
                         "cena": cena, "zahrnout": zahrnout, "zdroj": "+".join(zdroj), "rucne": bool(k)})
    return vysledek


def spocitej(vstupy, param, cenik, prace, korekce=None, koeficienty=None, nabidka_korekce=None,
             ai_doplneno=0, ai_rozpory=0):
    d = Data(param, cenik, prace)
    korekce = prevod_korekci(korekce)
    casti = [c for c in (vstupy.get("casti") or []) if c]
    v = priprav_vstupy({k: h for k, h in vstupy.items() if k != "casti"}, d)
    x = vypocet_casti(v, casti, d) if casti else vypocet(v, d)
    vypnute = vypnute_radky(korekce)
    x = bez_vypnutych(v, x, d, vypnute)
    polozky, sekce, souhrn = kalkulace(v, x, d, korekce, koeficienty)
    nab = nabidka(v, x, d, polozky, sekce, souhrn, nabidka_korekce, vypnute)
    celkem = sum(r["cena"] for r in nab if r["zahrnout"])
    duvody = []
    if x["kontrola_auto"] == 1:
        duvody.append(x["kontrola_duvod"])
    if ai_doplneno:
        duvody.append("hodnoty doplněné z příloh")
    if ai_rozpory:
        duvody.append("rozpor formulář × přílohy")
    if souhrn.get("zaporne"):
        duvody.append("nesmyslné vstupy – záporné množství u řádků " + ", ".join(souhrn["zaporne"])
                      + " (počítáno jako 0) – ověřit rozměry, sklon a počty")
    if souhrn["chybi_ceny"]:
        duvody.append("chybí ceny v Ceníku")
    vystup = {
        "cena_bez_dph": celkem,
        "cena_m2_bez_dph": celkem / x["plocha_st"] if x["plocha_st"] else 0.0,
        "s_montazi": x["na_stavbe"], "dph_sazba": x["dph"],
        "porizovaci_naklady": souhrn["naklady"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "pudorys_strechy_m2": x["pudorys_st"], "plocha_strechy_m2": x["plocha_st"], "reziva_m3": x["m3_celkem"],
        "konstrukce_vypocet": ("Bez konstrukce" if x["rk"] == 0 else
                               "Příhradové vazníky" if x["vazniky"] == 1 else "Klasický krov"),
        "montaznici": x["osob"], "montaz_dny": x["mont_dny"],
        "provedeni_vypocet": ("Nepohledový" if x["pohled"] == 0 else
                              "Pohledový s podbitím" if x["podbiti"] == 1 else "Pohledový"),
        "zatepleni_vypocet": "Není v dodávce" if n(v.get("r_izolace")) == 0 else x["zat"],
        "krokve_vypocet": ("vazníky" if x["vazniky"] == 1 else
                           f"{text0(x['krok_b'] * 1000)} × {text0(x['krok_h'] * 1000)} mm à {text0(x['roztec'] * 1000)} mm"),
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0,
        "casti_strechy": len(x.get("casti") or []) or 1,
    }
    if casti:
        v["casti"] = casti
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
