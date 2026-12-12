"""Kalkulační engine – PERGOLA.

Přepis matice „WF_Sablona_Kalkulace_Pergola“ (šablona v11: listy Výpočet, Kalkulace, Nabídka, Výstup).
Komentáře u veličin odkazují na buňky matice. Průřezy jsou pevné z Parametrů (pergola nemá list Statika).

Pravidla aplikace (stejně jako u krovu a carportu):
- prázdný počet montážníků = bez práce na stavbě, prázdný celkový nájezd = doprava čety se nepočítá,
- krytina se počítá jen u konkrétního typu (prázdná = krytina, podklad, vruty, pokládka a její doprava nejsou
  v ceně).
"""
import math

from .excel import fixed, n, roundup, text0
from .zaklad import Data, Radky, dph_sazba, je, osob_navrh, vycet, vypnute_radky
from . import zaklad

PRODUKT = "pergola"

PLOCHA = "Plochá (min. sklon)"
NEURCENA = ("", "Zatím nevím")
PEVNA = "Pevná střecha"
TESAR = "Tesařské (čepy, plátování)"
TERASA = "Na stávající terasu (kotevní patky)"

SEKCE = [
    ("P", "Zaměření a projekt", "k_P", 1.0),
    ("A", "Dřevěná konstrukce pergoly", "k_A", 1.5),
    ("B", "Spojovací a kotevní materiál", "k_B", 1.2),
    ("C", "Zemní práce a betonové patky", "k_C", 1.5),
    ("D", "Střešní krytina a klempířské prvky", "k_D", 1.3),
    ("E", "Povrchová úprava dřeva", "k_E", 1.3),
    ("F", "Doplňky", "k_F", 1.3),
    ("G", "Výroba a příprava konstrukce", "k_G", 1.5),
    ("H", "Montáž pergoly na místě", "k_H", 1.35),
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
    (3, "Dřevěná konstrukce pergoly", ("sekce", ["A"]), True),
    (4, "Spojovací a kotevní materiál", ("sekce", ["B"]), True),
    (5, "Zemní práce a betonové patky", ("sekce", ["C"]), True),
    (6, "Střešní krytina a klempířské prvky", ("sekce", ["D"]), True),
    (7, "Povrchová úprava dřeva", ("sekce", ["E"]), True),
    (8, "Doplňky", ("sekce", ["F"]), True),
    (9, "Zpracování dřeva, výroba a balení", ("sekce", ["G", "J", "K"]), True),
    (10, "Montáž pergoly na místě", ("sekce", ["H"]), True),
    (11, "Vedlejší práce a zařízení staveniště", ("sekce", ["M"]), True),
    (12, "Doprava materiálu", ("sekce", ["I"]), False),
    (13, "Doprava pracovníků na montáž", ("sekce", ["L"]), False),
]

SKUPINY_NABIDKY = [
    ("Příprava a projekt", [1, 2]),
    ("Konstrukce pergoly", [3, 4, 5, 7, 9]),
    ("Zastřešení a doplňky", [6, 8]),
    ("Montáž a práce na stavbě", [10, 11]),
    ("Doprava", [12, 13]),
]

TEXT_VYPNUTO = {
    "D04": ["okapy"], "D05": ["okapy"], "D08": ["lem_bm"], "D01": ["krytina_urcena"],
    "F01": ["d_led"], "F02": ["d_stena"], "F03": ["d_zast"], "H06": ["ubytovani"],
    "M01": ["leseni"], "M02": ["demontaz"], "M03": ["demontaz"],
}


def _tab(d, tabulka, klic, vychozi):
    hodnota = d.param.get(f"{tabulka}|{klic}")
    return n(hodnota) if hodnota is not None else vychozi


VYCHOZI_MATERIAL = "KVH smrk"


def priprav_vstupy(vstupy, d):
    v = dict(vstupy)
    if not v.get("oplechovani"):
        v["oplechovani"] = "Ano" if (v.get("typ_zastreseni") or PEVNA) == PEVNA else "Ne"   # Vstupy E23
    if not v.get("typ_zastreseni"):
        v["typ_zastreseni"] = PEVNA
    if not v.get("material"):                     # klient materiál nevybral → řezivo se ocení jako KVH smrk (kontrola)
        v["material"], v["_material_vychozi"] = VYCHOZI_MATERIAL, True
    return v


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    x = {}
    tvar = v.get("tvar_strechy") or ""
    zastr = v.get("typ_zastreseni") or ""
    x["L"] = n(v.get("delka_mm")) / 1000                                                  # C6
    x["W"] = n(v.get("sirka_mm")) / 1000                                                  # C7
    x["H"] = n(v.get("vyska_mm")) / 1000                                                  # C8
    x["p"] = p("presah")                                                                  # C9
    x["pudorys"] = x["L"] * x["W"]                                                        # C10
    x["sklon"] = p("sklon_plocha") if tvar == PLOCHA else (p("sklon_default") if n(v.get("sklon_st")) == 0
                                                          else n(v.get("sklon_st")))     # C11
    x["cos"] = math.cos(math.radians(x["sklon"]))                                         # C12
    x["pevna"] = 1 if zastr == PEVNA else 0                                               # C13
    x["montaz_poptana"] = 1 if v.get("dodavka") == "Dodávka s montáží" else 0
    x["ceta"] = 1 if n(v.get("montazniku")) > 0 else 0
    x["montaz"] = x["montaz_poptana"] * x["ceta"]                                         # C14
    x["prist"] = 1 if v.get("typ_pergoly") == "Přistavěná k domu" else 0                  # C16
    x["rady"] = 1 if x["prist"] == 1 else 2                                               # C17
    x["n_L"] = roundup(x["L"] / p("max_rozpeti")) + 1                                     # C18
    x["n_W"] = roundup(x["W"] / p("max_rozpeti")) + 1                                     # C19
    x["sloupy_auto"] = (x["n_L"] + 2 * max(0, x["n_W"] - 2) if x["prist"] == 1
                        else 2 * x["n_L"] + 2 * x["n_W"] - 4)                             # C20
    x["sloupy"] = n(v.get("pocet_sloupu")) if n(v.get("pocet_sloupu")) > 0 else x["sloupy_auto"]   # C21
    x["a"] = _tab(d, "profil_sloupu.strana_profilu", v.get("profil_sloupu") or "", 140) / 1000     # C22
    x["l_sloup"] = x["H"] + p("rezerva_sloup") + n(v.get("ai_svah_cm")) / 200              # C23
    x["m3_sloupy"] = x["sloupy"] * x["a"] * x["a"] * x["l_sloup"]                           # C24
    x["vaz_ks"] = x["rady"]                                                               # C26
    x["vaz_l"] = x["L"] + 2 * x["p"]                                                      # C27
    x["m3_vaz"] = x["vaz_ks"] * x["vaz_l"] * p("vaz_b") * p("vaz_h")                      # C28
    x["nvaz_ks"] = x["prist"]                                                             # C29
    x["m3_nvaz"] = x["nvaz_ks"] * x["vaz_l"] * p("nvaz_b") * p("nvaz_h")                  # C30
    x["krok_ks"] = roundup((x["L"] + 2 * x["p"]) / p("roztec_krokvi")) + 1                # C31
    x["krok_l"] = (x["W"] + 2 * x["p"]) / x["cos"] * (p("koef_valba") if tvar == "Valbová" else 1)   # C32
    x["m3_krok"] = x["krok_ks"] * x["krok_l"] * p("krok_b") * p("krok_h")                 # C33
    x["sedl"] = x["pevna"] if tvar in ("Sedlová", "Valbová") else 0                       # C34
    pul = x["W"] / 2 if x["sedl"] == 1 else x["W"]
    x["str_ks"] = roundup(pul / p("krok_max")) - 1                                        # C35
    x["str_ks2"] = 2 * max(0, x["str_ks"]) if x["sedl"] == 1 else max(0, x["str_ks"])      # C36
    x["pric_ks"] = (x["n_L"] if (x["sedl"] == 1 or x["str_ks2"] > 0)
                    else (2 if x["n_W"] > 2 else 0))                                      # C37
    x["m3_pric"] = x["pric_ks"] * x["W"] * p("pric_b") * p("pric_h")                      # C38
    x["m3_str"] = x["str_ks2"] * x["vaz_l"] * p("vaz_b") * p("vaz_h")                     # C39
    tan = math.tan(math.radians(x["sklon"]))
    x["sl_str_h"] = 0.5 * pul * tan + 0.1 if x["str_ks2"] > 0 else 0                      # C40
    x["m3_slstr"] = x["str_ks2"] * x["pric_ks"] * x["sl_str_h"] * p("sloupek_hreb") ** 2   # C41
    x["hreb_ks"] = x["sedl"]                                                              # C42
    x["m3_hreb"] = x["hreb_ks"] * x["vaz_l"] * p("hreb_b") * p("hreb_h")                  # C43
    x["sl_h"] = x["sedl"] * (x["W"] / 2 * tan + 0.1)                                      # C44
    x["m3_slh"] = x["sedl"] * x["pric_ks"] * x["sl_h"] * p("sloupek_hreb") ** 2           # C45
    x["rohy"] = 2 if x["prist"] == 1 else 4                                               # C46
    x["pasky_ks"] = (min(x["sloupy"], x["rohy"]) * p("pasky_roh")
                     + max(0, x["sloupy"] - x["rohy"]) * p("pasky_mezi"))                 # C47
    x["m3_pasky"] = x["pasky_ks"] * p("pasek_delka") * p("pasek_profil") ** 2              # C48
    x["lam_ks"] = roundup(x["L"] / p("roztec_lamel")) + 1 if zastr == "Lamelový strop" else 0   # C49
    x["m3_lam"] = x["lam_ks"] * x["W"] * p("lamela_b") * p("lamela_h")                    # C50
    x["m3_celkem"] = (x["m3_sloupy"] + x["m3_vaz"] + x["m3_nvaz"] + x["m3_krok"] + x["m3_pasky"] + x["m3_lam"]
                      + x["m3_pric"] + x["m3_hreb"] + x["m3_slh"] + x["m3_str"] + x["m3_slstr"])   # C51
    x["koef_tvar"] = _tab(d, "tvar_strechy.koef_plochy", tvar, 1.0)                       # C53
    x["plocha_st"] = (x["L"] + 2 * x["p"]) * (x["W"] + 2 * x["p"]) / x["cos"] * x["koef_tvar"]   # C54
    x["krytina_urcena"] = 0 if (v.get("krytina") or "") in NEURCENA else 1
    x["plocha_krytiny"] = x["plocha_st"] * x["pevna"] * x["krytina_urcena"]               # C55
    x["povrch_m2"] = (x["sloupy"] * x["l_sloup"] * 4 * x["a"]
                      + x["vaz_ks"] * x["vaz_l"] * 2 * (p("vaz_b") + p("vaz_h"))
                      + x["nvaz_ks"] * x["vaz_l"] * 2 * (p("nvaz_b") + p("nvaz_h"))
                      + x["krok_ks"] * x["krok_l"] * 2 * (p("krok_b") + p("krok_h"))
                      + x["pasky_ks"] * p("pasek_delka") * 4 * p("pasek_profil")
                      + x["lam_ks"] * x["W"] * 2 * (p("lamela_b") + p("lamela_h"))
                      + x["pric_ks"] * x["W"] * 2 * (p("pric_b") + p("pric_h"))
                      + x["hreb_ks"] * x["vaz_l"] * 2 * (p("hreb_b") + p("hreb_h"))
                      + x["sedl"] * x["pric_ks"] * x["sl_h"] * 4 * p("sloupek_hreb")
                      + x["str_ks2"] * x["vaz_l"] * 2 * (p("vaz_b") + p("vaz_h"))
                      + x["str_ks2"] * x["pric_ks"] * x["sl_str_h"] * 4 * p("sloupek_hreb"))   # C56
    x["ok_str_L"] = _tab(d, "tvar_strechy.okapove_strany_podel_delky", tvar, 1.0)          # C58
    x["ok_str_W"] = _tab(d, "tvar_strechy.okapove_strany_podel_sirky", tvar, 0.0)          # C59
    x["okapy"] = 1 if (v.get("okapy") == "Ano" and x["pevna"] == 1) else 0                 # C60
    okapove = x["ok_str_L"] * (x["L"] + 2 * x["p"]) + x["ok_str_W"] * (x["W"] + 2 * x["p"])
    x["zlab_bm"] = x["okapy"] * okapove                                                    # C61
    x["svody_ks"] = x["okapy"] * (x["ok_str_L"] + x["ok_str_W"])                           # C62
    x["svod_bm"] = x["svody_ks"] * (x["H"] + p("svod_navic"))                              # C63
    x["oplech"] = 1 if (v.get("oplechovani") == "Ano" and x["pevna"] == 1) else 0          # C64
    x["lem_stit"] = 0 if tvar == "Valbová" else 2 * (x["W"] + 2 * x["p"]) / x["cos"]       # C65
    x["lem_horni"] = (x["L"] + 2 * x["p"] if tvar in ("Pultová", PLOCHA, "Sedlová")
                      else max(0, x["L"] - x["W"]) + 2.1 * x["W"])                          # C66
    x["lem_okap"] = 0 if x["okapy"] == 1 else okapove                                      # C67
    x["lem_bm"] = x["oplech"] * (x["lem_stit"] + x["lem_horni"] + x["lem_okap"])           # C68
    x["haky_ks"] = (roundup(x["zlab_bm"] / p("roztec_haku")) + x["okapy"] * (x["ok_str_L"] + x["ok_str_W"])
                    if x["zlab_bm"] > 0 else 0)                                            # C69
    x["kotvy_ks"] = roundup(x["vaz_l"] / p("roztec_kotev")) + 1 if x["nvaz_ks"] > 0 else 0   # C70
    x["koef_spoj"] = p("koef_tesar") if v.get("spoje") == TESAR else 1                     # C71
    doplnky = str(v.get("doplnky") or "").lower()
    x["d_led"] = 1 if (p("nab_led") == 1 and "led" in doplnky) else 0                      # C73
    x["d_stena"] = 1 if (p("nab_stena") == 1 and "boční stěna" in doplnky) else 0         # C74
    x["d_zast"] = 1 if (p("nab_zastena") == 1 and "zástěna" in doplnky) else 0            # C75
    x["d_any"] = x["d_led"] + x["d_stena"] + x["d_zast"]                                   # C76
    kotveni = v.get("kotveni") or ""
    x["patky_nase"] = 1 if (kotveni == "Betonové patky – zajistíme my"
                            or (x["montaz_poptana"] == 1 and kotveni in ("Zemní vruty", TERASA))) else 0
    x["patky_h"] = x["patky_nase"] * x["ceta"] * x["sloupy"] * pr("h_patka")              # C77
    x["osob"] = max(2, n(v.get("montazniku")))                                            # C78
    x["k_rychl"] = (p("k_osob4") if x["osob"] >= 4 else p("k_osob3") if x["osob"] == 3 else p("k_osob2"))   # C79
    x["h_doplnky"] = pr("h_doplnky") if x["d_any"] > 0 else 0
    x["mont_h"] = (x["montaz"] * (x["pudorys"] * pr("h_m2_montaz") + x["plocha_krytiny"] * pr("h_m2_krytina")
                                  + x["lem_bm"] * p("h_bm_lem") + x["h_doplnky"]) * x["k_rychl"]
                   + x["patky_h"])                                                         # C80
    x["mont_dny"] = roundup(x["mont_h"] / (x["osob"] * pr("hod_den"))) if x["mont_h"] > 0 else 0   # C81
    x["leseni"] = 1 if n(v.get("ai_leseni")) == 1 else 0
    x["demontaz"] = (1 if n(v.get("ai_demontaz")) == 1 else 0) * x["ceta"]
    x["ubytovani"] = 1 if n(v.get("ubytovani")) == 1 else 0
    x["prace_na_stavbe"] = 1 if (x["montaz_poptana"] or x["patky_nase"] or n(v.get("ai_demontaz")) == 1) else 0
    x["osob_navrh"] = osob_navrh(x["pudorys"], d)
    x["najezd_navrh"] = x["mont_dny"] * n(d.prace.get("najezd_km_den", 120))
    x["dph"] = dph_sazba(x["montaz"], d)
    return x


def radky_kalkulace(v, x, d):
    p, pr = d.p, d.pr
    r = Radky(d)
    rez = "Řezivo|" + (v.get("material") or "")
    drevo = p("prorez_drevo")
    kotveni = v.get("kotveni") or ""
    mont, k = x["montaz"], x["k_rychl"]
    r.cenik("P01", "P", "Zaměření stavby", "SL-001", p("zamereni_ano"))
    r.cenik("P02", "P", "Projekt na výrobu", "SL-002", p("projekt_ano"))
    r.volba("A01", "A", "Sloupy", rez, x["m3_sloupy"], drevo)
    r.volba("A02", "A", "Vaznice", rez, x["m3_vaz"], drevo)
    r.volba("A03", "A", "Nástěnná vaznice", rez, x["m3_nvaz"], drevo)
    r.volba("A04", "A", "Krokve", rez, x["m3_krok"], drevo)
    r.volba("A05", "A", "Zavětrování – šikmé pásky KVH", rez, x["m3_pasky"], drevo)
    r.volba("A06", "A", "Příčle (příčné trámy)", rez, x["m3_pric"], drevo)
    r.volba("A07", "A", "Hřebenová vaznice + sloupky", rez, x["m3_hreb"] + x["m3_slh"], drevo)
    r.volba("A09", "A", "Střední vaznice + sloupky", rez, x["m3_str"] + x["m3_slstr"], drevo)
    r.volba("A08", "A", "Lamely stropu", rez, x["m3_lam"], drevo)
    r.cenik("B01", "B", "Kotevní patky do betonu", "KO-001", x["sloupy"] if kotveni[:14] == "Betonové patky" else 0)
    r.cenik("B02", "B", "Kotevní patky na terasu / dlažbu", "KO-002", x["sloupy"] if kotveni == TERASA else 0)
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
    nazev_c02 = ("Zavrtání zemních vrutů" if kotveni == "Zemní vruty" else
                 "Osazení kotevních patek na terasu" if kotveni == TERASA else "Výkop, betonáž a osazení patek")
    r.prace("C02", "C", nazev_c02, x["patky_h"], "h", pr("sazba_montaz"))
    krytina = v.get("krytina") or ""
    if x["krytina_urcena"]:
        r.volba("D01", "D", "Krytina", "Krytina|" + krytina, x["plocha_krytiny"], p("prorez_krytina"))
        r.volba("D02", "D", "Podklad / nosné profily krytiny", "Podklad|" + krytina, x["plocha_krytiny"])
    else:
        r.prace("D01", "D", "Krytina (neurčena – nepočítá se)", 0, "m²", 0.0)
        r.prace("D02", "D", "Podklad / nosné profily krytiny", 0, "m²", 0.0)
    r.cenik("D03", "D", "Plachta / textilie", "KR-201",
            (x["L"] + 2 * x["p"]) * (x["W"] + 2 * x["p"]) if v.get("typ_zastreseni") == "Plachta / textilie" else 0)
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
    r.cenik("F01", "F", "LED osvětlení", "DO-001", x["d_led"] * x["vaz_ks"] * x["vaz_l"])
    r.cenik("F02", "F", "Boční stěna z lamel", "DO-003", x["d_stena"] * x["W"] * x["H"])
    r.cenik("F03", "F", "Zástěna / roleta", "DO-004", x["d_zast"] * x["L"] * x["H"])
    r.prace("G01", "G", "Přířez, opracování, spoje",
            x["m3_celkem"] * (pr("h_m3_tesar") if v.get("spoje") == TESAR else pr("h_m3_sroub")), "h",
            pr("sazba_vyroba"))
    r.prace("G02", "G", "Příprava výroby, CNC data, administrace", pr("h_priprava"), "h", pr("sazba_vyroba"))
    sazba = pr("sazba_montaz")
    r.prace("H01", "H", "Montáž konstrukce", mont * x["pudorys"] * pr("h_m2_montaz") * k, "h", sazba)
    r.prace("H02", "H", "Montáž krytiny", mont * x["plocha_krytiny"] * pr("h_m2_krytina") * k, "h", sazba)
    r.prace("H07", "H", "Montáž oplechování okrajů", mont * x["lem_bm"] * p("h_bm_lem") * k, "h", sazba)
    r.prace("H03", "H", "Montáž doplňků", mont * x["h_doplnky"] * k, "h", sazba)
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
    mnoz = {r["kod"]: r["mnozstvi"] for r in polozky}
    naklad = {r["kod"]: r["naklad"] for r in polozky}
    mm = lambda m: text0(m * 1000)                                              # noqa: E731
    konstr = f"Sloupy {mm(x['a'])} × {mm(x['a'])} mm ({text0(x['sloupy'])} ks), vaznice"
    if x["str_ks2"] > 0:
        konstr += f" vč. {text0(x['str_ks2'])} ks střední vaznice"
    konstr += ", krokve" + (", příčle" if x["pric_ks"] > 0 else "")
    konstr += (f" a šikmé zavětrování z materiálu {v.get('material') or ''}, celkem {fixed(x['m3_celkem'], 2)} m³ "
               f"řeziva. Půdorys {text0(n(v.get('delka_mm')))} × {text0(n(v.get('sirka_mm')))} mm, průchozí výška "
               f"{text0(n(v.get('vyska_mm')))} mm.")
    kotveni = v.get("kotveni") or ""
    sl = text0(x["sloupy"])
    if kotveni == "Zemní vruty":
        zemni = (f"Zavrtání a vyrovnání zemních vrutů pro {sl} sloupů (vruty jsou v položce Spojovací a kotevní "
                 "materiál), bez výkopu a betonu.")
    elif kotveni == TERASA:
        zemni = f"Vrtání a osazení kotevních patek na stávající terasu pro {sl} sloupů."
    else:
        zemni = f"Výkop, betonáž a osazení patek pro {sl} sloupů."
    if x["pevna"] == 1:
        strecha = f"{v.get('tvar_strechy') or ''} střecha, sklon {text0(x['sklon'])}°"
        if x["krytina_urcena"]:
            strecha += f", krytina {v.get('krytina')} {fixed(x['plocha_krytiny'], 1)} m²"
        if x["okapy"] == 1:
            strecha += ", okapy a svody"
        if x["lem_bm"] > 0:
            strecha += f", oplechování okrajů {fixed(x['lem_bm'], 1)} bm"
    else:
        strecha = v.get("typ_zastreseni") or ""
    strecha += "."
    povrch = f"{v.get('povrch') or ''} – {fixed(x['povrch_m2'], 1)} m² povrchu dřeva"
    if v.get("odstin"):
        povrch += f", odstín {v['odstin']}"
    povrch += "."
    dopl = vycet([", boční stěna z lamel" if x["d_stena"] == 1 else "",
                  ", zástěna / roleta" if x["d_zast"] == 1 else "",
                  ", LED osvětlení (bez elektroinstalace)" if x["d_led"] == 1 else ""])
    vyroba = ("Přířez, opracování a příprava všech prvků konstrukce v dílně, včetně balení a ochrany materiálu pro "
              "přepravu" + (" a statického posudku" if d.p("statika_ano") == 1 else "") + ".")
    montaz = (f"Kompletní montáž na místě, {text0(x['osob'])}členná montážní četa, předpoklad "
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
        3: konstr, 4: f"Kotvení sloupů ({kotveni}), svorníky, krokvové spojky a konstrukční vruty, spoje: "
                      f"{v.get('spoje') or ''}.",
        5: zemni, 6: strecha, 7: povrch, 8: (dopl + ".") if dopl else "Bez doplňků.", 9: vyroba, 10: montaz,
        11: (vedl + ".") if vedl else "Bez vedlejších prací.", 12: doprava, 13: ceta,
    }


def _duvody(v, x):
    duvody = []
    if x["L"] == 0 or x["W"] == 0:
        duvody.append("chybí rozměry")
    if x["prace_na_stavbe"] and not x["ceta"]:
        duvody.append(f"počet montážníků nevyplněn – práce na stavbě nejsou v kalkulaci "
                      f"(návrh {text0(x['osob_navrh'])} os.)")
    elif x["ceta"] and x["mont_dny"] > 0 and not je(v.get("najezd_km")):
        duvody.append(f"nájezd čety nevyplněn – doprava čety není v kalkulaci (návrh {text0(x['najezd_navrh'])} km)")
    if x["pevna"] == 1 and not x["krytina_urcena"]:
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
    nazvy = {5: ("Osazení zemních vrutů" if kotveni == "Zemní vruty" else
                 "Osazení kotevních patek" if kotveni == TERASA else "Zemní práce a betonové patky")}
    popisy = _popisy(v, _pro_texty(x, vypnute), d, polozky)
    nab = zaklad.nabidka(NABIDKA, popisy, polozky, sekce, souhrn, d, nabidka_korekce, nazvy)
    celkem = sum(r["cena"] for r in nab if r["zahrnout"])
    duvody = _duvody(v, x)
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
        "cena_m2_bez_dph": celkem / x["pudorys"] if x["pudorys"] else 0.0,
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "porizovaci_naklady": souhrn["naklady"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "mala_zakazka_min_zisk": souhrn["min_zisk"], "mala_zakazka_navyseni": souhrn["navyseni"],
        "pudorys_m2": x["pudorys"], "plocha_krytiny_m2": x["plocha_krytiny"], "plocha_strechy_m2": x["plocha_st"],
        "reziva_m3": x["m3_celkem"], "pocet_sloupu": x["sloupy"],
        "montaznici": x["osob"] if x["ceta"] else 0, "montaz_dny": x["mont_dny"],
        "konstrukce_vypocet": f"{v.get('typ_pergoly') or 'Pergola'}, {v.get('typ_zastreseni') or ''}".strip(", "),
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Půdorys", "hodnota": f"{fixed(x['pudorys'], 1)} m²",
             "pod": f"{text0(x['sloupy'])} sloupů, řezivo {fixed(x['m3_celkem'], 2)} m³"},
            {"nadpis": "Montáž", "hodnota": f"{text0(x['mont_dny'])} dní",
             "pod": (f"{text0(x['osob'])}členná četa, {fixed(x['mont_h'], 0)} h" if x["ceta"]
                     else "bez montáže na stavbě")},
            {"nadpis": "Zastřešení", "hodnota": f"{fixed(x['plocha_st'], 1)} m²",
             "pod": f"{v.get('typ_zastreseni') or ''}, {v.get('tvar_strechy') or ''}".strip(", ")},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
