"""Kalkulační engine – AKUSTICKÉ STĚNY A STROPY.

Přepis matice „WF_Sablona_Kalkulace_Akustika“ (šablona v1: listy Výpočet, Kalkulace, Nabídka, Výstup).
Komentáře u veličin odkazují na buňky listu Výpočet. Plochy z formuláře nebo výchozí hodnoty, součty na zakázku.
Položky nabídky „Akustická stěna / strop / zavěšené lamely“ dělí společné sekce podle podílu ploch (Výpočet C71–C78).

Rozdíly proti matici (pravidla aplikace): prázdná vzdálenost = doprava a ubytování se nepočítají (matice dosadí
výchozích 60 km) – důvod kontroly. Minimální zisk malé zakázky se řídí náklady vlastní výroby (Kalkulace M78).
"""
from .excel import fixed, n, roundup, round_half_up, text0
from .zaklad import Data, Radky, je, vypnute_radky
from . import zaklad

PRODUKT = "akustika"

SEKCE = [
    ("P", "Konzultace, návrh a dokumentace", "k_P", 1.0),
    ("A", "Lamely", "k_A", 1.6),
    ("R", "3D reliéf", "k_R", 1.6),
    ("Z", "Zavěšené lamely", "k_Z", 1.6),
    ("B", "Absorpce a podkonstrukce", "k_B", 1.35),
    ("F", "Povrchová úprava", "k_F", 1.5),
    ("G", "Příprava a kompletace", "k_G", 1.6),
    ("H", "Montáž u zákazníka", "k_H", 1.35),
    ("M", "Lešení / plošina", "k_M", 1.0),
    ("I", "Doprava", "k_I", 1.0),
    ("L", "Stravné a ubytování", "k_L", 1.0),
    ("J", "Obaly", "k_J", 1.0),
    ("K", "Ostatní", "k_K", 1.0),
]
# Kalkulace M78: náklady vlastní výroby bez konzultací, dopravy, lešení a stravného
BEZ_NAVYSENI = {"P", "M", "I", "L"}


def nabidka_definice(x):
    """Nabídka F8–F10: společné sekce (A, R, B, F, G, K) se dělí podle podílu stěn, stropu a zavěšených lamel."""
    def podil(pp, pf, pc):
        return [("A", pp, True), ("R", pp, True), ("B", pp, True), ("F", pf, True), ("G", pc, True), ("K", pc, True)]
    return [
        (1, "Konzultace a zaměření", ("radek", ["P01"]), False),
        (2, "Akustický návrh", ("radek", ["P02"]), False),
        (3, "Výrobní dokumentace", ("radek", ["P03"]), False),
        (4, "Akustická stěna", ("vazene", podil(x["pp_stena"], x["pf_stena"], x["pc_stena"])), None),
        (5, "Akustický strop", ("vazene", podil(x["pp_strop"], x["pf_strop"], x["pc_strop"])), None),
        (6, "Zavěšené lamely", ("vazene", [("Z", 1, True), ("F", x["pf_zaves"], True), ("G", x["pc_zaves"], True),
                                           ("K", x["pc_zaves"], True)]), None),
        (7, "Balení", ("sekce", ["J"]), True),
        (8, "Doprava", ("sekce", ["I"]), False),
        (9, "Montáž", ("sekce", ["H", "M", "L"]), {"H"}),
    ]


NABIDKA = nabidka_definice({k: 1 for k in ("pp_stena", "pf_stena", "pc_stena", "pp_strop", "pf_strop", "pc_strop",
                                           "pf_zaves", "pc_zaves")})

SKUPINY_NABIDKY = [
    ("Konzultace a dokumentace", [1, 2, 3]),
    ("Akustické prvky", [4, 5, 6]),
    ("Balení, doprava a montáž", [7, 8, 9]),
]

VELICINY = [("A_stena", "Plocha stěn", "m²"), ("A_strop", "Plocha stropu", "m²"), ("A_celkem", "Plocha celkem", "m²"),
            ("H_mist", "Světlá výška", "m"), ("mezera", "Mezera mezi lamelami", "m"), ("bm_lam", "Lamely", "bm"),
            ("m2_lam", "Masiv na lamely (ekv. 40 mm)", "m²"), ("n_zav", "Zavěšené lamely", "ks"),
            ("filc_m2", "Akustická plsť", "m²"), ("lat_bm", "Podkladní latě", "bm"), ("povrch_m2", "Povrch k úpravě", "m²"),
            ("h_lamely", "Výroba lamel", "h"), ("h_montaz", "Montáž", "h"), ("osob", "Montážníků", "os."),
            ("mont_dny", "Montáž", "dny"), ("km", "Vzdálenost", "km")]

TEXT_VYPNUTO = {"H01": ["montaz"]}


def priprav_vstupy(vstupy, d):
    v = dict(vstupy)
    if not v.get("drevo_klic"):                                                   # Vstupy E29
        v["drevo_klic"] = f"{v.get('drevo') or 'Dub'}|Masiv"
    return v


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    x = {}
    co = v.get("co") or ""
    reseni = v.get("typ_reseni") or ""
    x["ma_stena"] = 1 if (co in ("Akustická stěna", "Stěna i strop")
                          or (co == "" and (n(v.get("sirka_steny_mm")) > 0
                                            or n(v.get("delka_stropu_mm")) == 0))) else 0          # C6
    x["ma_strop"] = 1 if (co in ("Akustický strop", "Stěna i strop", "Zavěšené lamely")
                          or (co == "" and n(v.get("delka_stropu_mm")) > 0)) else 0                  # C7
    x["strop_zaves"] = 1 if x["ma_strop"] == 1 and (co == "Zavěšené lamely" or reseni == "Zavěšené lamely") else 0   # C8
    x["typ_k"] = "3d" if reseni == "3D vlna / reliéf" else "komb" if reseni == "Kombinace" else "lam"       # C9
    x["podil_3d"] = 1 if x["typ_k"] == "3d" else p("komb_3d") if x["typ_k"] == "komb" else 0            # C10
    x["montaz"] = 0 if v.get("montaz") == "Bez montáže (jen dodávka)" else 1                              # C11
    # PLOCHY
    x["H_mist"] = n(v.get("svetla_vyska_mm")) / 1000 if n(v.get("svetla_vyska_mm")) > 0 else p("svetla_default")   # C13
    x["sten"] = x["ma_stena"] * max(1.0, round_half_up(n(v.get("pocet_sten")), 0))                       # C14
    x["W_st"] = n(v.get("sirka_steny_mm")) / 1000 if n(v.get("sirka_steny_mm")) > 0 else p("stena_W")    # C15
    x["H_st"] = (n(v.get("vyska_steny_mm")) / 1000 if n(v.get("vyska_steny_mm")) > 0
                 else min(p("stena_H"), x["H_mist"]))                                                     # C16
    x["A_stena"] = x["W_st"] * x["H_st"] * x["sten"]                                                      # C17
    x["L_str"] = n(v.get("delka_stropu_mm")) / 1000 if n(v.get("delka_stropu_mm")) > 0 else p("strop_L")  # C18
    x["W_str"] = n(v.get("sirka_stropu_mm")) / 1000 if n(v.get("sirka_stropu_mm")) > 0 else p("strop_W")  # C19
    x["A_strop"] = x["ma_strop"] * x["L_str"] * x["W_str"]                                               # C20
    x["A_strop_panel"] = x["A_strop"] * (1 - x["strop_zaves"])                                           # C21
    x["A_zaves"] = x["A_strop"] * x["strop_zaves"]                                                       # C22
    x["A_panel"] = x["A_stena"] + x["A_strop_panel"]                                                     # C23
    x["A_lam"] = x["A_panel"] * (1 - x["podil_3d"])                                                      # C24
    x["A_3d"] = x["A_panel"] * x["podil_3d"]                                                             # C25
    x["A_celkem"] = x["A_panel"] + x["A_zaves"]                                                          # C26
    # LAMELY
    roztec = v.get("roztec") or ""
    x["mezera"] = (0.01 if "hustá" in roztec.lower() else 0.02 if "střední" in roztec.lower() else
                   0.04 if "řídká" in roztec.lower() else p("mezera_default"))                           # C28
    x["n_m"] = 1 / (p("lam_w") + x["mezera"])                                                            # C29
    x["bm_lam"] = x["A_lam"] * x["n_m"]                                                                  # C30
    x["m2_lam"] = x["bm_lam"] * p("lam_w") * p("lam_t") / 0.04                                           # C31
    profil = v.get("profil") or ""
    x["profil_k"] = "prof" if profil in ("Zkosený", "Zaoblený") else "vlna" if profil == "Vlnitý" else "obd"   # C32
    x["deska3d_klic"] = f"{v.get('drevo') or 'Dub'}|Spárovka průběžná"                                  # C33
    x["m2_3d"] = x["A_3d"] * p("plocha_3d")                                                              # C34
    # ZAVĚŠENÉ LAMELY
    x["n_zav"] = roundup(x["W_str"] / p("zav_roztec")) if x["strop_zaves"] == 1 else 0.0                # C36
    x["bm_zav"] = x["n_zav"] * x["L_str"]                                                                # C37
    x["m2_zav"] = x["bm_zav"] * p("zav_w") * p("zav_h") / 0.04                                           # C38
    x["zavesy"] = x["n_zav"] * (roundup(x["L_str"] / p("zav_zaves_bm")) + 1) if x["n_zav"] > 0 else 0.0  # C39
    # ABSORPCE, PODKONSTRUKCE A KOTVENÍ
    filc = v.get("barva_filc") or ""
    x["filc_k"] = "Černá" if filc in ("", "Navrhněte") else filc                                          # C41
    x["filc_m2"] = x["A_lam"]                                                                            # C42
    x["vata_m2"] = x["A_panel"] * p("vata_ano")                                                          # C43
    x["lat_bm"] = x["A_panel"] * p("lat_bm_m2")                                                          # C44
    podklad = v.get("podklad") or ""
    x["podklad_k"] = (("Beton / strop" if x["ma_stena"] == 0 and x["ma_strop"] == 1 else "Zděná stěna")
                      if podklad in ("", "Nevím") else podklad)                                         # C45
    x["obvod"] = (2 * (x["W_st"] + x["H_st"]) * x["sten"]
                  + (2 * (x["L_str"] + x["W_str"]) if x["A_strop_panel"] > 0 else 0))                    # C46
    # POVRCHOVÁ ÚPRAVA
    x["povrch_k"] = ("Protipožární nátěr" if "je požadována" in str(v.get("pozar") or "").lower() else
                     v.get("povrch") or "Přírodní olej")                                                 # C48
    x["povrch_lam"] = x["bm_lam"] * (p("lam_w") + 2 * p("lam_t"))                                        # C49
    x["povrch_3d"] = x["A_3d"] * p("povrch_3d")                                                          # C50
    x["povrch_zav"] = x["bm_zav"] * (p("zav_w") + 2 * p("zav_h"))                                        # C51
    x["povrch_m2"] = x["povrch_lam"] + x["povrch_3d"] + x["povrch_zav"]                                  # C52
    # VÝROBA, MONTÁŽ A DOPRAVA
    x["h_lamely"] = (x["bm_lam"] * (pr("h_bm_lamela") + (pr("h_bm_profil") if x["profil_k"] == "prof" else
                                                         pr("h_bm_vlna") if x["profil_k"] == "vlna" else 0))
                     + x["A_lam"] * pr("h_m2_panel"))                                                    # C54
    x["h_3d"] = x["A_3d"] * pr("h_m2_3d")                                                                # C55
    x["h_zaves"] = x["bm_zav"] * pr("h_bm_zaves")                                                        # C56
    x["h_povrch"] = x["povrch_m2"] * pr("h_m2_lak")                                                      # C57
    x["h_kompletace"] = x["A_celkem"] * pr("h_m2_kompletace_ak")                                         # C58
    x["h_montaz"] = x["montaz"] * (x["A_stena"] * pr("h_m2_mont_stena") + x["A_strop_panel"] * pr("h_m2_mont_strop")
                                   + x["bm_zav"] * pr("h_bm_mont_zaves") + n(v.get("prostupy")) * pr("h_prostup"))   # C59
    x["osob"] = p("osob", 2.0)                                                                           # C60
    x["mont_dny"] = roundup(x["h_montaz"] / (x["osob"] * pr("hod_den"))) if x["h_montaz"] > 0 else 0.0    # C61
    x["leseni"] = 1 if x["montaz"] == 1 and ((x["ma_strop"] == 1 and x["H_mist"] > p("leseni_od"))
                                             or (x["ma_stena"] == 1 and x["H_st"] > p("leseni_od"))) else 0   # C62
    x["leseni_dny"] = x["leseni"] * max(1.0, x["mont_dny"])                                              # C63
    x["km_zadano"] = je(v.get("vzdalenost_km"))
    x["km"] = n(v.get("vzdalenost_km"))                                                                  # C64
    # KONTROLA, DPH A PODÍLY
    x["kontrola_duvod"] = _kontrola(v, x)                                                                # C66
    x["kontrola_auto"] = 1 if x["kontrola_duvod"] else 0                                                 # C67
    x["zamereni"] = 1 if p("zamereni_auto") == 1 or v.get("kontakt") == "Přijeďte na zaměření" else 0    # C68
    x["navrh"] = 1 if v.get("vypocet") == "Chci návrh s výpočtem dozvuku" else 0                         # C69
    x["dph"] = p("dph_snizena") if v.get("typ_stavby") == "Domácnost" and x["montaz"] == 1 else p("dph_zakladni")   # C70
    ap, ac, af = x["A_panel"], x["A_celkem"], x["povrch_m2"]
    x["pp_stena"] = x["A_stena"] / ap if ap > 0 else 0.0                                                 # C71
    x["pp_strop"] = x["A_strop_panel"] / ap if ap > 0 else 0.0                                           # C72
    x["pc_stena"] = x["A_stena"] / ac if ac > 0 else 0.0                                                 # C73
    x["pc_strop"] = x["A_strop_panel"] / ac if ac > 0 else 0.0                                           # C74
    x["pc_zaves"] = x["A_zaves"] / ac if ac > 0 else 0.0                                                 # C75
    x["pf_stena"] = (x["povrch_lam"] + x["povrch_3d"]) * x["pp_stena"] / af if af > 0 else 0.0          # C76
    x["pf_strop"] = (x["povrch_lam"] + x["povrch_3d"]) * x["pp_strop"] / af if af > 0 else 0.0          # C77
    x["pf_zaves"] = x["povrch_zav"] / af if af > 0 else 0.0                                             # C78
    lam = (f"masivní lamely {text0(p('lam_w') * 1000)} × {text0(p('lam_t') * 1000)} mm")
    x["reseni_popis"] = (("3D reliéf frézovaný na CNC z masivní spárovky" if x["typ_k"] == "3d" else
                          "kombinace masivních lamel a 3D reliéfu frézovaného na CNC" if x["typ_k"] == "komb" else lam)
                         + ("" if x["typ_k"] == "3d" else
                            f", profil {('obdélníkový' if profil in ('', 'Navrhněte') else profil).lower()}"
                            f", mezera {text0(x['mezera'] * 1000)} mm"))                                 # C79
    return x


def _kontrola(v, x):
    """Výpočet C66 – automatické důvody kontroly technikem."""
    c = []
    co = v.get("co") or ""
    if not co:
        c.append("typ poptávky (stěna / strop / lamely) neuveden")
    if x["ma_stena"] == 1 and n(v.get("sirka_steny_mm")) == 0:
        c.append("chybí šířka stěny – počítáno s výchozí")
    if x["ma_stena"] == 1 and n(v.get("vyska_steny_mm")) == 0:
        c.append("chybí výška stěny – počítáno s výchozí")
    if x["ma_strop"] == 1 and (n(v.get("delka_stropu_mm")) == 0 or n(v.get("sirka_stropu_mm")) == 0):
        c.append("chybí rozměr stropu – počítáno s výchozím")
    if co == "Akustická stěna" and v.get("typ_reseni") == "Zavěšené lamely":
        c.append("zavěšené lamely u stěny – upřesnit (počítány lamely rovné)")
    if x["montaz"] == 1 and (v.get("podklad") or "") in ("", "Nevím"):
        c.append("podklad neznámý – ověřit kotvení")
    if "je požadována" in str(v.get("pozar") or "").lower():
        c.append("požadovaná třída reakce na oheň – ověřit certifikaci systému")
    if v.get("pozar") == "Nevím":
        c.append("třída reakce na oheň neznámá – ověřit (veřejné prostory)")
    if x["podil_3d"] > 0:
        c.append("3D reliéf – navrhnout vzor a ověřit čas CNC")
    if v.get("profil") == "Navrhněte" or v.get("roztec") == "Navrhněte":
        c.append("profil / rozteč lamel navrhnout")
    if v.get("vypocet") == "Chci návrh s výpočtem dozvuku":
        c.append("akustický výpočet – připravit návrh")
    if x["ma_strop"] == 1 and x["H_mist"] > 4:
        c.append("výška nad 4 m – ověřit plošinu")
    if v.get("typ_prostoru") == "SPA / wellness":
        c.append("vlhké prostředí – ověřit dřevinu, plsť a povrch")
    if x["A_celkem"] > 60:
        c.append(f"větší zakázka ({fixed(x['A_celkem'], 0)} m²) – ověřit kapacitu a cenu")
    return "; ".join(c)[:600]


def radky_kalkulace(v, x, d):
    """List Kalkulace – automatické řádky (množství na zakázku)."""
    r = Radky(d)
    pr, p = d.pr, d.p
    deska = "Deska|" + v["drevo_klic"]
    sv = pr("sazba_vyroba")
    r.cenik("P01", "P", "Konzultace a zaměření prostoru", "SL-016", x["zamereni"])
    r.cenik("P02", "P", "Akustický návrh s výpočtem doby dozvuku", "SL-017", x["navrh"])
    r.cenik("P03", "P", "Výrobní dokumentace a kladečský plán", "SL-018", p("projekt_ano"))
    r.volba("A01", "A", "Lamely – masivní dřevo", deska, x["m2_lam"], p("prorez_lamely"))
    r.prace("A02", "A", "Výroba lamel a sestavení panelů na plsť", x["h_lamely"], "h", sv)
    r.volba("R01", "R", "Deska pro 3D reliéf – spárovka 40 mm", "Deska|" + x["deska3d_klic"], x["m2_3d"], p("prorez_3d"))
    r.prace("R02", "R", "CNC frézování a broušení reliéfu", x["h_3d"], "h", sv)
    r.volba("Z01", "Z", "Zavěšené lamely – masivní dřevo", deska, x["m2_zav"], p("prorez_lamely"))
    r.prace("Z02", "Z", "Výroba zavěšených lamel", x["h_zaves"], "h", sv)
    r.cenik("Z03", "Z", "Závěsné sady (lanko, rychloupínač, kotva)", "AK-Z01", x["zavesy"])
    r.volba("B01", "B", "Akustická PET plsť 9 mm", "Filc akustika|" + x["filc_k"], x["filc_m2"])
    r.cenik("B02", "B", "Akustická minerální vata 40 mm", "AK-V01", x["vata_m2"])
    r.cenik("B03", "B", "Podkladní latě", "AK-B01", x["lat_bm"])
    r.volba("B04", "B", "Kotvení podkonstrukce", "Kotvení akustika|" + x["podklad_k"], x["A_panel"])
    r.cenik("B05", "B", "Ukončovací lišty", "AK-L01", x["obvod"])
    r.volba("F01", "F", "Povrchová úprava – materiál", "Povrch akustika|" + x["povrch_k"], x["povrch_m2"])
    r.prace("F02", "F", "Povrchová úprava – práce", x["h_povrch"], "h", sv)
    r.prace("G01", "G", "Příprava výroby, kladečský plán, CNC data", pr("h_priprava_akustika"), "h", sv)
    r.prace("G02", "G", "Kompletace, kontrola a balení panelů", x["h_kompletace"], "h", sv)
    r.prace("H01", "H", "Montáž obkladu, lamel a prostupů", x["h_montaz"], "h", pr("sazba_montaz"))
    r.cenik("M01", "M", "Pronájem pojízdného lešení / plošiny", "AK-M01", x["leseni_dny"])
    r.prace("I01", "I", "Doprava dodávkou", x["km"] * 2, "km", pr("kc_km_dodavka"))
    r.prace("L01", "L", "Diety / stravné", x["mont_dny"] * x["osob"], "os.den", pr("dieta"))
    r.prace("L02", "L", "Ubytování",
            max(0.0, x["mont_dny"] - 1) * x["osob"] if x["km"] > pr("ubyt_km") else 0.0, "os.noc", pr("ubytovani"))
    r.cenik("J01", "J", "Obal akustických panelů", "OB-006", x["A_celkem"])
    r.prace("K01", "K", "Jiná položka (ručně)", 0.0, "ks", 0.0)
    return r.radky


def _popisy(v, x, d):
    p = d.p
    drevo = (v.get("drevo") or "dub").lower()
    podkl = ", podkonstrukce z latí s akustickou vatou" if p("vata_ano") == 1 else ", podkonstrukce z latí"
    plst = f" na akustické plsti ({x['filc_k'].lower()})" if x["typ_k"] != "3d" else ""
    stena = ("" if x["A_stena"] == 0 else
             "Akustický obklad stěn" + (f" ({text0(x['sten'])}×)" if x["sten"] > 1 else "")
             + f" – {fixed(x['A_stena'], 1)} m²: {x['reseni_popis']}{plst}; {drevo}, {x['povrch_k'].lower()}{podkl}"
             + ", ukončovací lišty.")
    strop = ("" if x["A_strop_panel"] == 0 else
             f"Akustický podhled stropu – {fixed(x['A_strop_panel'], 1)} m²: {x['reseni_popis']}{plst}; {drevo}, "
             f"{x['povrch_k'].lower()}{podkl}, ukončovací lišty.")
    zaves = ("" if x["n_zav"] == 0 else
             f"Zavěšené akustické lamely – {text0(x['n_zav'])} ks {text0(p('zav_w') * 1000)} × "
             f"{text0(p('zav_h') * 1000)} mm, délka {fixed(x['L_str'], 2)} m, osová vzdálenost "
             f"{text0(p('zav_roztec') * 1000)} mm; {drevo}, {x['povrch_k'].lower()}, závěs na ocelových lankách "
             "s rychloupínači.")
    prostupy = n(v.get("prostupy"))
    montaz = ("" if x["montaz"] == 0 else
              ("Montáž podkonstrukce, absorpční vrstvy a obkladu" + (", zavěšených lamel" if x["n_zav"] > 0 else "")
               if x["A_panel"] > 0 else "Montáž zavěšených lamel na ocelová lanka a stropní kotvy")
              + (f", {text0(prostupy)} prostupů (zásuvky, světla)" if prostupy > 0 else "")
              + (", pojízdné lešení / plošina" if x["leseni"] == 1 else "")
              + f", {text0(x['osob'])} montážníci, předpoklad {text0(x['mont_dny'])} pracovní"
              + (" dny" if x["mont_dny"] > 1 else " den") + ", úklid a odvoz obalů.")
    return {
        1: "Konzultace řešení a zaměření prostoru na místě technikem WOOD FORTE.",
        2: "Posouzení prostoru a návrh akustického řešení s výpočtem doby dozvuku, protokol s doporučením.",
        3: "Kladečský plán obkladu, výkresy a data pro CNC výrobu.",
        4: stena, 5: strop, 6: zaves,
        7: f"Ochranné balení panelů a lamel pro přepravu ({fixed(x['A_celkem'], 1)} m²).",
        8: f"Doprava dodávkou na místo ({text0(x['km'])} km), vynesení a vybalení.", 9: montaz,
    }


def spocitej(vstupy, param, cenik, prace, korekce=None, koeficienty=None, nabidka_korekce=None,
             ai_doplneno=0, ai_rozpory=0):
    d = Data(param, cenik, prace)
    v = priprav_vstupy(vstupy, d)
    x = vypocet(v, d)
    vypnute = vypnute_radky(korekce)
    radky = radky_kalkulace(v, x, d)
    polozky, sekce, souhrn = zaklad.kalkulace(radky, d, SEKCE, BEZ_NAVYSENI, None, korekce, koeficienty)
    xt = dict(x, montaz=0) if "H01" in vypnute else x
    popisy = _popisy(v, xt, d)
    nab = zaklad.nabidka(nabidka_definice(x), popisy, polozky, sekce, souhrn, d, nabidka_korekce)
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
    p = d.p
    sortiment = ", ".join(([f"stěny {fixed(x['A_stena'], 1)} m²"] if x["A_stena"] > 0 else [])
                          + ([f"strop {fixed(x['A_strop_panel'], 1)} m²"] if x["A_strop_panel"] > 0 else [])
                          + ([f"zavěšené lamely {text0(x['n_zav'])} ks ({fixed(x['bm_zav'], 1)} bm)"]
                             if x["n_zav"] > 0 else []))
    rozmery = "; ".join(([f"stěna {text0(x['W_st'] * 1000)} × {text0(x['H_st'] * 1000)} mm"
                          + (f" ({text0(x['sten'])}×)" if x["sten"] > 1 else "")] if x["A_stena"] > 0 else [])
                        + ([f"strop {text0(x['L_str'] * 1000)} × {text0(x['W_str'] * 1000)} mm"]
                           if x["A_strop"] > 0 else []))
    reseni = ((x["reseni_popis"] if x["A_panel"] > 0 else "") + ("; " if x["A_panel"] > 0 and x["n_zav"] > 0 else "")
              + (f"zavěšené lamely {text0(p('zav_w') * 1000)} × {text0(p('zav_h') * 1000)} mm" if x["n_zav"] > 0 else ""))
    filc = ((f"PET plsť 9 mm {x['filc_k'].lower()}" if x["filc_m2"] > 0 else "")
            + (", " if x["filc_m2"] > 0 and x["vata_m2"] > 0 else "")
            + ("minerální vata 40 mm" if x["vata_m2"] > 0 else ""))
    vyroba_h = (x["h_lamely"] + x["h_3d"] + x["h_zaves"] + x["h_povrch"] + x["h_kompletace"]
                + d.pr("h_priprava_akustika"))
    vystup = {
        "cena_bez_dph": celkem, "cena_m2_bez_dph": celkem / x["A_celkem"] if x["A_celkem"] else 0.0,
        "cena_na": {"hodnota": celkem / x["A_celkem"] if x["A_celkem"] else 0.0, "jednotka": "m²"},
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "cena_navrh_bez_dph": ceny[1] + ceny[2] + ceny[3], "cena_stena_bez_dph": ceny[4],
        "cena_strop_bez_dph": ceny[5], "cena_zaves_bez_dph": ceny[6], "cena_doprava_bez_dph": ceny[8],
        "cena_montaz_bez_dph": ceny[9],
        "porizovaci_naklady": souhrn["naklady"], "mala_zakazka_min_zisk": souhrn["min_zisk"],
        "mala_zakazka_navyseni": souhrn["navyseni"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "sortiment_vypocet": sortiment, "plocha_stena_m2": x["A_stena"], "plocha_strop_m2": x["A_strop"],
        "plocha_celkem_m2": x["A_celkem"], "rozmery_souhrn": rozmery, "reseni_vypocet": reseni,
        "drevo_vypocet": v.get("drevo") or "Dub", "povrch_vypocet": x["povrch_k"], "filc_vypocet": filc,
        "montaznici": x["osob"], "montaz_dny": x["mont_dny"], "vyroba_h": vyroba_h,
        "ai_doplneno": ai_doplneno, "ai_rozpory": ai_rozpory,
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Plocha", "hodnota": f"{fixed(x['A_celkem'], 1)} m²", "pod": sortiment},
            {"nadpis": "Řešení", "hodnota": {"3d": "3D reliéf", "komb": "Kombinace"}.get(x["typ_k"], "Lamely"),
             "pod": f"{(v.get('drevo') or 'dub').lower()}, {x['povrch_k'].lower()}"},
            {"nadpis": "Lamely", "hodnota": f"{fixed(x['bm_lam'] + x['bm_zav'], 0)} bm",
             "pod": f"masiv {fixed(x['m2_lam'] + x['m2_zav'], 1)} m² ekv. tl. 40 mm"},
            {"nadpis": "Výroba a montáž", "hodnota": f"{fixed(vyroba_h, 0)} h",
             "pod": (f"montáž {text0(x['mont_dny'])} dní, {text0(x['osob'])} os." if x["montaz"] else "bez montáže")},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
