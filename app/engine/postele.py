"""Kalkulační engine – POSTELE.

Přepis matice „WF_Sablona_Kalkulace_Postele“ (šablona v1: listy Výpočet, Kalkulace, Nabídka, Výstup).
Komentáře u veličin odkazují na buňky listu Výpočet. Množství na 1 sestavu, řádky Kalkulace × počet sestav.

Rozdíly proti matici (pravidla aplikace): prázdná vzdálenost = doprava a ubytování se nepočítají (matice dosadí
výchozích 60 km) – důvod kontroly. Minimální zisk malé zakázky se řídí náklady vlastní výroby (Kalkulace M93).
"""
from .excel import fixed, n, roundup, round_half_up, text0
from .zaklad import Data, Radky, je, vypnute_radky
from . import zaklad

PRODUKT = "postele"

SEKCE = [
    ("P", "Zaměření a dokumentace", "k_P", 1.0),
    ("A", "Konstrukce postele – dřevo", "k_A", 1.6),
    ("Z", "Záhlaví a čalounění", "k_Z", 1.5),
    ("U", "Úložný prostor a kování", "k_U", 1.4),
    ("D", "Doplňky", "k_D", 1.6),
    ("B", "Spojovací materiál a kování rámu", "k_B", 1.3),
    ("E", "Povrchová úprava", "k_E", 1.5),
    ("G", "Výroba v dílně", "k_G", 1.6),
    ("R", "Rošty (nákup)", "k_R", 1.25),
    ("T", "Matrace (nákup)", "k_T", 1.2),
    ("H", "Montáž u zákazníka", "k_H", 1.35),
    ("I", "Doprava", "k_I", 1.0),
    ("L", "Stravné a ubytování", "k_L", 1.0),
    ("J", "Obaly", "k_J", 1.0),
    ("K", "Ostatní", "k_K", 1.0),
]
# Kalkulace M93: náklady vlastní výroby bez dokumentace, dopravy, roštů a matrací
BEZ_NAVYSENI = {"P", "R", "T", "I", "L"}

NABIDKA = [
    (1, "Zaměření interiéru", ("radek", ["P01"]), False),
    (2, "Výrobní dokumentace", ("radek", ["P02"]), False),
    (3, "Postel – konstrukce", ("sekce", ["A", "B", "G", "J", "K"]), True),
    (4, "Záhlaví", ("sekce", ["Z"]), True),
    (5, "Úložný prostor", ("sekce", ["U"]), True),
    (6, "Doplňky", ("sekce", ["D"]), True),
    (7, "Povrchová úprava", ("sekce", ["E"]), True),
    (8, "Rošty", ("sekce", ["R"]), False),
    (9, "Matrace", ("sekce", ["T"]), False),
    (10, "Doprava", ("sekce", ["I"]), False),
    (11, "Montáž", ("sekce", ["H", "L"]), {"H"}),
]

SKUPINY_NABIDKY = [
    ("Příprava a dokumentace", [1, 2]),
    ("Postel", [3, 4, 5, 6, 7]),
    ("Rošty a matrace", [8, 9]),
    ("Doprava a montáž", [10, 11]),
]

VELICINY = [("ks", "Počet sestav", "ks"), ("W", "Šířka matrace", "m"), ("L", "Délka matrace", "m"),
            ("H", "Výška ložné plochy", "m"), ("luzka_celkem", "Ložné plochy na sestavu", "ks"),
            ("We", "Vnější šířka postele", "m"), ("Le", "Vnější délka postele", "m"),
            ("m2_konstr", "Konstrukce rámu", "m²"), ("m2_zahl", "Záhlaví – dřevo", "m²"), ("sup_ks", "Šuplíky", "ks"),
            ("stolky", "Noční stolky", "ks"), ("m2_desky", "Desky celkem (ekv. 40 mm)", "m²"),
            ("povrch_m2", "Povrch k úpravě", "m²"), ("h_desky", "Zpracování desek", "h"), ("h_montaz", "Montáž", "h"),
            ("osob", "Montážníků", "os."), ("mont_dny", "Montáž", "dny"), ("km", "Vzdálenost", "km")]

TEXT_VYPNUTO = {"H01": ["montaz"], "R01": ["rost_ano"], "T01": ["matrace_ano"]}

TYPY = ("Manželská", "Jednolůžko", "Dětská patrová", "Patrová se schůdky", "Postele vedle sebe",
        "Rohová patrová (do L)", "Zvýšená s prac. míst.", "S výsuvnou přistýlkou", "Domeček", "Hotelová", "Atypická",
        "Jiná")


def _tab(d, sloupec, typ, vychozi=0.0):
    hodnota = d.param.get(f"typ_postele.{sloupec}|{typ}")
    if hodnota is None:
        return vychozi
    return hodnota if isinstance(hodnota, str) else n(hodnota)


def _value(s):
    """IFERROR(VALUE(volba); 0) – „1800“ → 1800, „Jiná“ → 0."""
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s)
    try:
        return float(str(s or "").replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0


def priprav_vstupy(vstupy, d):
    """Interní řádky listu Vstupy (C20, C21, C24, C31) – technik je může přepsat."""
    v = dict(vstupy)
    # „Jiná“ / „Vlastní“ hodnota platí jen při té volbě (nebo bez volby) – vybraná standardní šířka má přednost
    # před zapomenutou hodnotou v poli Jiná (matice brala vždy pole Jiná)
    def jina(volba, pole):
        return n(v.get(pole)) > 0 and str(v.get(volba) or "") in ("", "Jiná", "Vlastní")
    if not n(v.get("sirka_mm")):
        v["sirka_mm"] = n(v.get("sirka_jina")) if jina("sirka_volba", "sirka_jina") else _value(v.get("sirka_volba"))
    if not n(v.get("delka_mm")):
        v["delka_mm"] = n(v.get("delka_jina")) if jina("delka_volba", "delka_jina") else _value(v.get("delka_volba"))
    if not n(v.get("vyska_mm")):
        volba = str(v.get("vyska_volba") or "")
        v["vyska_mm"] = (n(v.get("vyska_vlastni")) if jina("vyska_volba", "vyska_vlastni") else
                         300.0 if volba[:5] == "Nízká" else 550.0 if volba[:8] == "Zvýšená" else 450.0)
    if not v.get("drevo_klic"):
        v["drevo_klic"] = f"{v.get('drevo') or 'Buk'}|{v.get('zpracovani') or 'Spárovka průběžná'}"
    return v


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    x = {}
    W = n(v.get("sirka_mm")) / 1000 if n(v.get("sirka_mm")) > 0 else p("sirka_default")
    x["typ"] = v.get("typ_postele") or ("Manželská" if W >= p("stred_od") else "Jednolůžko")   # C6
    x["ks"] = max(1.0, round_half_up(n(v.get("pocet_ks")), 0))                                # C7
    x["W"] = W                                                                                # C8
    x["L"] = n(v.get("delka_mm")) / 1000 if n(v.get("delka_mm")) > 0 else p("delka_default")   # C9
    x["H"] = n(v.get("vyska_mm")) / 1000 if n(v.get("vyska_mm")) > 0 else p("vyska_default")   # C10
    x["t"] = p("tl_desky")                                                                    # C11
    x["Wi"] = x["W"] + p("vule")                                                              # C12
    x["Li"] = x["L"] + p("vule")                                                              # C13
    x["We"] = x["Wi"] + 2 * x["t"]                                                            # C14
    x["Le"] = x["Li"] + 2 * x["t"]                                                            # C15
    typ = x["typ"]
    x["luzka"] = _tab(d, "lozne_plochy", typ)                                                 # C16
    x["vyvys"] = _tab(d, "sloupova_konstrukce", typ)                                          # C17
    x["sloupy"] = _tab(d, "sloupy", typ)                                                      # C18
    x["zebrik"] = _tab(d, "zebrik", typ)                                                      # C19
    x["schudky_typ"] = _tab(d, "schudky", typ)                                                # C20
    x["zabrana_typ"] = _tab(d, "zabrana_horniho_luzka", typ)                                  # C21
    x["stul"] = _tab(d, "pracovni_misto", typ)                                                # C22
    x["domecek"] = _tab(d, "domecek", typ)                                                    # C23
    x["pristylka"] = _tab(d, "pristylka", typ)                                                # C24
    x["kontrola_typ"] = _tab(d, "kontrola_technikem", typ)                                    # C25
    x["nazev"] = _tab(d, "nazev_do_nabidky", typ, "Postel na míru")                           # C26
    x["luzka_celkem"] = x["luzka"] + x["pristylka"]                                           # C27
    k = v.get("konstrukce") or ""
    x["konstr"] = ("sloupy" if x["vyvys"] == 1 else "sokl" if "soklová" in k.lower() else
                   "lev" if "levitující" in k.lower() else "noh")                             # C28
    x["masiv"] = 1 if v.get("zpracovani") == "Masiv" else 0                                   # C29
    hm = v.get("hmotnost") or ""
    x["k_nosnost"] = p("k_nosnost_160") if hm == "nad 160 kg" else p("k_nosnost_130") if hm == "130–160 kg" else 1   # C30
    # RÁM, NOHY A SLOUPY
    ulozny = v.get("ulozny") or ""
    x["sup"] = 0 if x["vyvys"] == 1 else 2 if ulozny == "2 šuplíky" else 4 if ulozny == "4 šuplíky" else 0   # C32
    x["vyklop"] = 1 if x["vyvys"] == 0 and ulozny == "Výklopný rošt" else 0                   # C33
    x["h_ram"] = p("h_ram_vyklop") if x["vyklop"] == 1 else p("h_ram_supliky") if x["sup"] > 0 else p("h_ram")   # C34
    obvod = 2 * (x["Le"] + x["We"])
    x["m2_ram"] = obvod * x["h_ram"] * x["luzka"]                                             # C35
    x["m2_sokl"] = obvod * max(0.0, x["H"] + 0.03 - x["h_ram"]) * x["luzka"] if x["konstr"] == "sokl" else 0.0   # C36
    x["m2_lev"] = (2 * (max(0.0, x["Le"] - 2 * p("lev_odsazeni")) + max(0.0, x["We"] - 2 * p("lev_odsazeni")))
                   * max(0.0, x["H"] - 0.12) * x["luzka"] if x["konstr"] == "lev" else 0.0)  # C37
    x["nohy_ks"] = ((p("nohy_ks") + (p("nohy_stred") if x["W"] >= p("stred_od") else 0)) * x["luzka"]
                    if x["konstr"] == "noh" else 0.0)                                        # C38
    x["m2_nohy"] = x["nohy_ks"] * p("noha_profil") ** 2 * (x["H"] + 0.03) / x["t"]            # C39
    x["sloup_h"] = x["H"] + 1.3 if x["domecek"] == 1 else p("zvysena_sloup_h") if x["stul"] == 1 else p("patro_sloup_h")   # C40
    x["m2_sloupy"] = x["sloupy"] * p("sloup_profil") ** 2 * x["sloup_h"] / x["t"]             # C41
    x["stred"] = 1 if x["W"] >= p("stred_od") else 0                                          # C42
    x["m2_stred"] = x["stred"] * x["Li"] * p("h_stred") * x["luzka"]                          # C43
    x["m2_konstr"] = (x["m2_ram"] + x["m2_sokl"] + x["m2_lev"] + x["m2_nohy"] + x["m2_sloupy"]
                      + x["m2_stred"]) * x["k_nosnost"]                                       # C44
    x["listy_bm"] = (2 * x["Li"] + x["stred"] * x["Li"]) * x["luzka"]                         # C45
    x["m2_pristylka"] = x["pristylka"] * 2 * ((x["Li"] - 0.1) + (x["Wi"] - 0.1)) * 0.18       # C46
    # PATROVÉ A ZVÝŠENÉ PRVKY
    x["zabrana_bm"] = (x["zabrana_typ"] * (2 * x["Le"] + x["We"] - p("zabrana_vstup"))
                       + (x["L"] * p("zabrana_podil") * x["luzka"]
                          if x["zabrana_typ"] == 0 and n(v.get("d_zabrany")) == 1 else 0))  # C48
    x["m2_zabrana"] = x["zabrana_bm"] * p("zabrana_plocha")                                   # C49
    x["schudky"] = max(x["schudky_typ"], n(v.get("d_schudky")))                               # C50
    x["m2_zebrik"] = x["zebrik"] * p("zebrik_m2")                                             # C51
    x["m2_schudky"] = x["schudky"] * p("schudky_m2")                                          # C52
    x["m2_stul"] = x["stul"] * p("stul_m2")                                                   # C53
    x["m2_domecek"] = x["domecek"] * p("domecek_m2")                                          # C54
    x["m2_patro"] = x["m2_zabrana"] + x["m2_zebrik"] + x["m2_schudky"] + x["m2_stul"] + x["m2_domecek"]   # C55
    # ZÁHLAVÍ
    zahl = v.get("zahlavi") or ""
    x["zahl_ks"] = 0 if zahl in ("", "Bez záhlaví") or x["vyvys"] == 1 else x["luzka"]        # C57
    x["zahl_plocha"] = x["zahl_ks"] * x["We"] * p("zahlavi_h")                                # C58
    x["calouneni"] = 1 if zahl == "Čalouněné" else 0                                          # C59
    x["m2_zahl"] = ((p("lamel_podil") if zahl == "Lamelové" else p("cal_ram_podil") if x["calouneni"] == 1 else 1)
                    * x["zahl_plocha"]
                    + (x["zahl_ks"] * (x["We"] * p("police_hl") + 2 * p("police_hl") * p("zahlavi_h"))
                       if zahl == "S poličkami" else 0))                                      # C60
    x["m2_mdf"] = x["calouneni"] * x["zahl_plocha"]                                           # C61
    x["m2_potah"] = x["calouneni"] * x["zahl_plocha"] * p("cal_navyseni")                     # C62
    x["potah_klic"] = v.get("potah") or "Standardní potahová látka"                           # C63
    # ÚLOŽNÝ PROSTOR A DOPLŇKY
    x["sup_ks"] = x["sup"] * x["luzka"]                                                       # C65
    x["sup_hl"] = min(p("suplik_hl"), x["Wi"] / 2 - 0.05 if x["sup"] == 4 else x["Wi"] - 0.1)   # C66
    x["sup_sir"] = x["Li"] / 2 - 0.06 if x["sup"] > 0 else 0.0                                # C67
    x["m2_sup_cela"] = x["sup_ks"] * x["sup_sir"] * (x["h_ram"] - 0.04)                       # C68
    x["m2_sup_korpus"] = x["sup_ks"] * (2 * x["sup_hl"] + 2 * x["sup_sir"]) * p("suplik_h")   # C69
    x["m2_sup_dno"] = x["sup_ks"] * x["sup_sir"] * x["sup_hl"]                                # C70
    x["m2_vyklop_dno"] = x["vyklop"] * x["Wi"] * x["Li"] * x["luzka"]                         # C71
    x["pisty_par"] = x["vyklop"] * (2 if x["W"] > 1 else 1) * x["luzka"]                      # C72
    x["stolky"] = ((p("stolky_dvoj") if x["W"] >= p("stred_od") else 1) * (1 if x["vyvys"] == 1 else x["luzka"])
                   if n(v.get("d_stolky")) == 1 else 0.0)                                    # C73
    x["m2_stolky"] = x["stolky"] * p("stolek_m2")                                             # C74
    x["supliky_vse"] = x["sup_ks"] + x["schudky"] * p("schudky_supliky") + x["stolky"]        # C75
    x["gravir"] = n(v.get("d_gravir"))                                                        # C76
    # SOUČTY
    x["m2_desky_sestava"] = (x["m2_konstr"] + x["m2_pristylka"] + x["m2_patro"] + x["m2_zahl"] + x["m2_sup_cela"]
                             + x["m2_stolky"])                                                # C78
    x["m2_desky"] = x["m2_desky_sestava"] * x["ks"]                                           # C79
    x["prorez"] = p("prorez_masiv") if x["masiv"] == 1 else p("prorez_desky")                 # C80
    x["povrch_ano"] = 0 if (v.get("povrch") or "") in ("", "Bez úpravy") else 1              # C81
    x["povrch_m2"] = x["povrch_ano"] * x["m2_desky"] * p("povrch_k")                          # C82
    x["luzek_zakazka"] = x["luzka_celkem"] * x["ks"]                                          # C83
    rost = v.get("rost") or ""
    x["rost_ano"] = 0 if rost == "" or rost[:3] == "Bez" else 1                               # C84
    x["rost_m2"] = x["rost_ano"] * x["luzek_zakazka"] * x["W"] * x["L"]                       # C85
    x["rost_ks"] = x["rost_ano"] * x["luzek_zakazka"] * (2 if x["W"] > 1 else 1)              # C86
    matrace = v.get("matrace") or ""
    x["matrace_ano"] = 0 if matrace == "" or matrace[:3] == "Bez" else 1                      # C87
    x["matrace_m2"] = x["matrace_ano"] * x["luzek_zakazka"] * x["W"] * x["L"]                 # C88
    x["matrace_ks"] = x["matrace_ano"] * x["luzek_zakazka"] * (2 if x["W"] >= 1.6 else 1)     # C89
    # VÝROBA, MONTÁŽ A DOPRAVA
    x["h_desky"] = x["m2_desky"] * pr("h_m2_postel") * (pr("k_masiv_prace") if x["masiv"] == 1 else 1)   # C91
    x["h_povrch"] = x["povrch_m2"] * pr("h_m2_lak")                                           # C92
    x["h_supliky"] = x["supliky_vse"] * x["ks"] * pr("h_suplik")                              # C93
    x["h_kompletace"] = x["luzka"] * x["ks"] * pr("h_kompletace_luzko")                       # C94
    x["h_gravir"] = x["gravir"] * pr("h_gravir")                                              # C95
    x["montaz"] = 1 if v.get("montaz") == "S montáží" else 0                                  # C96
    x["h_montaz"] = x["montaz"] * x["ks"] * (x["luzka_celkem"] * pr("h_montaz_luzko")
                                             + x["vyvys"] * pr("h_montaz_vyvys") + x["stolky"] * 0.3)   # C97
    x["osob"] = p("osob", 2.0)                                                                # C98
    x["mont_dny"] = roundup(x["h_montaz"] / (x["osob"] * pr("hod_den"))) if x["h_montaz"] > 0 else 0.0   # C99
    x["km_zadano"] = je(v.get("vzdalenost_km"))
    x["km"] = n(v.get("vzdalenost_km"))                                                       # C100
    # KONTROLA A DPH
    x["kontrola_duvod"] = _kontrola(v, x, d)                                                  # C102
    x["kontrola_auto"] = 1 if x["kontrola_duvod"] else 0                                      # C103
    x["zamereni"] = (0 if p("zamereni_auto") != 1 else
                     1 if ("zaměření" in str(v.get("kontakt") or "").lower()
                           or v.get("umisteni") == "Pod šikmou střechou" or x["kontrola_typ"] == 1) else 0)   # C104
    x["dph"] = p("dph_nabytek")                                                               # C105
    return x


def _kontrola(v, x, d):
    """Výpočet C102 – automatické důvody kontroly technikem."""
    c = []
    if n(v.get("sirka_mm")) == 0 or n(v.get("delka_mm")) == 0:
        c.append("chybí rozměr matrace – počítáno s výchozím")
    if x["kontrola_typ"] == 1:
        c.append(f"typ {x['typ']} – konstrukci navrhne technik")
    if v.get("hmotnost") == "nad 160 kg":
        c.append("uživatel nad 160 kg – ověřit dimenze")
    if x["vyvys"] == 1 and (n(v.get("strop_mm")) == 0 or n(v.get("strop_mm")) < d.p("strop_min") * 1000):
        c.append("patrová / zvýšená postel – ověřit výšku stropu")
    if x["calouneni"] == 1 and not v.get("potah"):
        c.append("potah záhlaví nezvolen")
    if v.get("povrch") == "Moření + lak" and not v.get("odstin"):
        c.append("odstín moření nezvolen")
    if x["W"] > 2 or x["L"] > 2.2 or x["W"] < 0.7:
        c.append("atypický rozměr matrace")
    if v.get("umisteni") == "Pod šikmou střechou":
        c.append("pod šikmou střechou – zaměřit")
    if x["ks"] > 5:
        c.append("větší série – ověřit výrobní kapacitu")
    if x["vyvys"] == 1 and v.get("ulozny") and v.get("ulozny") != "Bez":
        c.append("úložný prostor u patrové postele – řešit individuálně")
    return "; ".join(c)[:500]


def radky_kalkulace(v, x, d):
    """List Kalkulace – automatické řádky (množství na zakázku)."""
    r = Radky(d)
    ks, pr, p = x["ks"], d.pr, d.p
    deska = "Deska|" + v["drevo_klic"]
    sv = pr("sazba_vyroba")
    r.cenik("P01", "P", "Zaměření interiéru", "SL-007", x["zamereni"])
    r.cenik("P02", "P", "Výrobní dokumentace", "SL-008", p("projekt_ano"))
    r.volba("A01", "A", "Bočnice, čela, sokl, nohy / sloupy, středový nosník", deska, x["m2_konstr"] * ks, x["prorez"])
    r.volba("A02", "A", "Rám výsuvné přistýlky", deska, x["m2_pristylka"] * ks, x["prorez"])
    r.volba("A03", "A", "Zábrany, žebřík, schůdky, pracovní místo, domeček", deska, x["m2_patro"] * ks, x["prorez"])
    r.volba("Z01", "Z", "Záhlaví – dřevo", deska, x["m2_zahl"] * ks, x["prorez"])
    r.cenik("Z02", "Z", "Záhlaví – MDF podklad čalounění", "DE-023", x["m2_mdf"] * ks, p("prorez_desky"))
    r.volba("Z03", "Z", "Čalounění záhlaví (subdodávka)", "Čalounění|" + x["potah_klic"], x["m2_potah"] * ks)
    r.volba("U01", "U", "Čela šuplíků", deska, x["m2_sup_cela"] * ks, x["prorez"])
    r.cenik("U02", "U", "Korpusy a dna šuplíků – překližka", "DE-021", (x["m2_sup_korpus"] + x["m2_sup_dno"]) * ks,
            p("prorez_desky"))
    r.cenik("U03", "U", "Dno výklopného úložného prostoru – DTD", "DE-022", x["m2_vyklop_dno"] * ks, p("prorez_desky"))
    r.cenik("U04", "U", "Pojezdy šuplíků (plnovýsuv s tlumením)", "KV-001", x["supliky_vse"] * ks)
    r.cenik("U05", "U", "Úchytky", "KV-002", x["supliky_vse"] * ks)
    r.cenik("U06", "U", "Výklopné kování s plynovými písty", "KV-003", x["pisty_par"] * ks)
    r.volba("D01", "D", "Noční stolky – dřevo", deska, x["m2_stolky"] * ks, x["prorez"])
    r.prace("D02", "D", "Gravírování na CNC", x["h_gravir"], "h", sv)
    r.cenik("B01", "B", "Postelové kování rozebíratelné (sada 4 ks)", "KV-004", (x["luzka"] + x["pristylka"]) * ks)
    r.cenik("B02", "B", "Nosné lišty roštu", "LI-001", x["listy_bm"] * ks, p("prorez_desky"))
    r.cenik("B03", "B", "Spojovací materiál (konfirmáty, vruty, lepidlo)", "KV-005", x["luzka_celkem"] * ks)
    r.cenik("B04", "B", "Kolečka přistýlky (sada)", "KV-006", x["pristylka"] * ks)
    r.cenik("B05", "B", "Svorníky a spojky patrové konstrukce", "KV-007", x["vyvys"] * ks)
    r.volba("E01", "E", "Povrchová úprava – materiál", "Povrch nábytek|" + (v.get("povrch") or ""), x["povrch_m2"])
    r.prace("E02", "E", "Povrchová úprava – práce", x["h_povrch"], "h", sv)
    r.prace("G01", "G", "Zpracování desek (formátování, CNC, broušení, lepení)", x["h_desky"], "h", sv)
    r.prace("G02", "G", "Výroba šuplíků", x["h_supliky"], "h", sv)
    r.prace("G03", "G", "Kompletace, zkušební montáž, balení", x["h_kompletace"], "h", sv)
    r.prace("G04", "G", "Příprava výroby, CNC data, administrace", pr("h_priprava"), "h", sv)
    r.volba("R01", "R", "Rošty", "Rošt|" + (v.get("rost") or ""), x["rost_m2"])
    r.volba("T01", "T", "Matrace", "Matrace|" + (v.get("matrace") or ""), x["matrace_m2"])
    r.prace("H01", "H", "Montáž postele", x["h_montaz"], "h", pr("sazba_montaz"))
    r.prace("I01", "I", "Doprava dodávkou", x["km"] * 2, "km", pr("kc_km_dodavka"))
    r.prace("L01", "L", "Diety / stravné", x["mont_dny"] * x["osob"], "os.den", pr("dieta"))
    r.prace("L02", "L", "Ubytování",
            max(0.0, x["mont_dny"] - 1) * x["osob"] if x["km"] > pr("ubyt_km") else 0.0, "os.noc", pr("ubytovani"))
    r.cenik("J01", "J", "Obal nábytku", "OB-003", x["luzka_celkem"] * ks)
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
    konstr = (x["nazev"] + (f" – {text0(x['ks'])} ks" if x["ks"] > 1 else "")
              + f", matrace {mm(x['W'])} × {mm(x['L'])} mm"
              + (f" ({text0(x['luzka'])} ložné plochy)" if x["luzka"] > 1 else "")
              + (", přistýlka na kolečkách" if x["pristylka"] == 1 else "")
              + f", {(v.get('drevo') or 'buk').lower()} – {(v.get('zpracovani') or 'spárovka průběžná').lower()}"
              + f", desky tl. {text0(x['t'] * 1000)} mm"
              + (", soklová konstrukce" if k == "sokl" else
                 ", levitující konstrukce se skrytým soklem" if k == "lev" else
                 ", sloupová konstrukce" + (f" ({text0(x['sloupy'])} sloupy)" if x["sloupy"] > 0 else "")
                 if k == "sloupy" else f", na {text0(x['nohy_ks'])} nohách")
              + (f", výška konstrukce {mm(x['sloup_h'])} mm" if x["vyvys"] == 1 else
                 f", výška ložné plochy {mm(x['H'])} mm")
              + (", středový nosník" if x["stred"] == 1 else "")
              + (f", zábrany {fixed(x['zabrana_bm'], 1)} bm" if x["zabrana_bm"] > 0 else "")
              + (", žebřík" if x["zebrik"] > 0 else "")
              + (", schůdky s úložným prostorem" if x["schudky"] > 0 else "")
              + (", pracovní místo" if x["stul"] == 1 else "")
              + (", konstrukce domečku" if x["domecek"] == 1 else "")
              + ". Rozebíratelné kování, nosné lišty pro rošt, výroba na CNC, kompletace a zkušební montáž v dílně, "
                "balení.")
    zahl = ("" if x["zahl_ks"] == 0 else
            f"Záhlaví – {(v.get('zahlavi') or '').lower()}"
            + (f", potah: {x['potah_klic'].lower()}" if x["calouneni"] == 1 else "")
            + f", šířka {mm(x['We'])} mm"
            + (f", {text0(x['zahl_ks'] * x['ks'])} ks" if x["zahl_ks"] > 1 else "") + ".")
    kde = (("schůdků" if x["schudky"] > 0 else "") + (" a " if x["schudky"] * x["stolky"] > 0 else "")
           + ("nočních stolků" if x["stolky"] > 0 else ""))
    if x["sup_ks"] + x["vyklop"] == 0:
        ulozny = (f"Kování šuplíků {kde} – plnovýsuv s tlumeným dovřením."
                  if x["schudky"] + x["stolky"] > 0 else "")
    else:
        ulozny = (("Výklopný úložný prostor s plynovými písty a dnem z DTD." if x["vyklop"] == 1 else
                   f"{text0(x['sup_ks'])} šuplíky pod postelí s plnovýsuvem a tlumeným dovřením.")
                  + (f" Kování i pro šuplíky {kde}." if x["schudky"] + x["stolky"] > 0 else ""))
    dopl = ("" if x["stolky"] + x["gravir"] == 0 else
            "Doplňky: " + ", ".join(([f"noční stolky {text0(x['stolky'] * x['ks'])} ks se šuplíkem"]
                                     if x["stolky"] > 0 else [])
                                    + (["gravírování motivu na CNC"] if x["gravir"] == 1 else [])) + ".")
    povrch = ("" if x["povrch_ano"] == 0 else
              (v.get("povrch") or "")
              + (f" – odstín {v['odstin'].lower()}" if v.get("povrch") == "Moření + lak" and v.get("odstin") else "")
              + f", {fixed(x['povrch_m2'], 1)} m² povrchu, broušení mezivrstev.")
    rost = ("" if x["rost_ano"] == 0 else
            f"{v.get('rost') or ''} rošt, {text0(x['rost_ks'])} ks pro ložnou plochu {mm(x['W'])} × {mm(x['L'])} mm"
            + (", s výklopným kováním" if x["vyklop"] == 1 else "") + ".")
    matrace = ("" if x["matrace_ano"] == 0 else
               f"Matrace {(v.get('matrace') or '').lower()}"
               + (f", tvrdost {v['tvrdost']}" if v.get("tvrdost") else "")
               + f", {text0(x['matrace_ks'])} ks" + (" (dělená)" if x["W"] >= 1.6 else "") + ".")
    montaz = ("" if x["montaz"] == 0 else
              "Montáž " + ("postelí" if x["ks"] > 1 else "postele")
              + f" u zákazníka, {text0(x['osob'])} montážníci, předpoklad {text0(x['mont_dny'])} pracovní den"
              + ("y" if x["mont_dny"] > 1 else "") + ", odvoz obalů.")
    return {
        1: "Zaměření místa a konzultace technikem WOOD FORTE.", 2: "Výkresy postele a data pro CNC výrobu.",
        3: konstr, 4: zahl, 5: ulozny, 6: dopl, 7: povrch, 8: rost, 9: matrace,
        10: f"Doprava dodávkou na místo ({text0(x['km'])} km), vynesení a vybalení.", 11: montaz,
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
    vyroba_h = (x["h_desky"] + x["h_povrch"] + x["h_supliky"] + x["h_kompletace"] + x["h_gravir"]
                + d.pr("h_priprava"))
    rozmer = f"{text0(x['W'] * 1000)} × {text0(x['L'] * 1000)} mm"
    vystup = {
        "cena_bez_dph": celkem,
        "cena_luzko_bez_dph": celkem / x["luzek_zakazka"] if x["luzek_zakazka"] else 0.0,
        "cena_na": {"hodnota": celkem / x["luzek_zakazka"] if x["luzek_zakazka"] else 0.0, "jednotka": "ložnou plochu"},
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "cena_konstrukce_bez_dph": ceny[3], "cena_rosty_bez_dph": ceny[8], "cena_matrace_bez_dph": ceny[9],
        "cena_doprava_bez_dph": ceny[10], "cena_montaz_bez_dph": ceny[11],
        "porizovaci_naklady": souhrn["naklady"], "mala_zakazka_min_zisk": souhrn["min_zisk"],
        "mala_zakazka_navyseni": souhrn["navyseni"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "typ_vypocet": x["typ"], "rozmer_matrace": rozmer, "pocet_sestav": x["ks"], "luzek": x["luzek_zakazka"],
        "desky_m2": x["m2_desky"], "drevo_vypocet": v["drevo_klic"].replace("|", ", "),
        "montaznici": x["osob"], "montaz_dny": x["mont_dny"], "vyroba_h": vyroba_h,
        "ai_doplneno": ai_doplneno, "ai_rozpory": ai_rozpory,
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Postel", "hodnota": x["typ"],
             "pod": f"{text0(x['ks'])} sestava, {text0(x['luzek_zakazka'])} ložné plochy" if x["ks"] == 1 else
             f"{text0(x['ks'])} sestavy, {text0(x['luzek_zakazka'])} ložných ploch"},
            {"nadpis": "Matrace", "hodnota": rozmer, "pod": f"výška ložné plochy {text0(x['H'] * 1000)} mm"},
            {"nadpis": "Desky", "hodnota": f"{fixed(x['m2_desky'], 1)} m²",
             "pod": f"ekv. tl. 40 mm, {v['drevo_klic'].replace('|', ', ').lower()}"},
            {"nadpis": "Výroba a montáž", "hodnota": f"{fixed(vyroba_h, 0)} h",
             "pod": (f"montáž {text0(x['mont_dny'])} dní, {text0(x['osob'])} os." if x["montaz"] else "bez montáže")},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
