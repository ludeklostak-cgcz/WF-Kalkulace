"""Kalkulační engine – DVEŘE.

Přepis matice „WF_Sablona_Kalkulace_Dvere“ (šablona v1: listy Výpočet, Kalkulace, Nabídka, Výstup).
Komentáře u veličin odkazují na buňky listu Výpočet. Rozměry jsou na 1 dveře, řádky Kalkulace × počet kusů.

Rozdíly proti matici (pravidla aplikace): prázdná vzdálenost = doprava a ubytování se nepočítají (matice dosadí
výchozích 60 km) – důvod kontroly. Minimální zisk malé zakázky se řídí náklady vlastní výroby (Kalkulace M95).
"""
from .excel import fixed, n, roundup, round_half_up, text0
from .zaklad import Data, Radky, je, vypnute_radky
from . import zaklad

PRODUKT = "dvere"

SEKCE = [
    ("P", "Zaměření a dokumentace", "k_P", 1.0),
    ("A", "Křídla – dřevo a výplň", "k_A", 1.6),
    ("S", "Sklo křídel (subdodávka)", "k_S", 1.25),
    ("R", "Zárubně – dřevo a výroba", "k_R", 1.6),
    ("U", "Zárubně – subdodávka", "k_U", 1.25),
    ("W", "Světlíky", "k_W", 1.5),
    ("V", "Kování, zámky, práh, těsnění", "k_V", 1.35),
    ("B", "Montážní materiál", "k_B", 1.3),
    ("E", "Povrchová úprava", "k_E", 1.5),
    ("G", "Výroba křídel v dílně", "k_G", 1.6),
    ("H", "Montáž u zákazníka", "k_H", 1.35),
    ("X", "Demontáž starých dveří", "k_X", 1.3),
    ("I", "Doprava", "k_I", 1.0),
    ("L", "Stravné a ubytování", "k_L", 1.0),
    ("J", "Obaly", "k_J", 1.0),
    ("K", "Ostatní", "k_K", 1.0),
]
# Kalkulace M95: náklady vlastní výroby bez dokumentace, dopravy a subdodávek skla a zárubní
BEZ_NAVYSENI = {"P", "S", "U", "I", "L"}

NABIDKA = [
    (1, "Zaměření", ("radek", ["P01"]), False),
    (2, "Výrobní dokumentace", ("radek", ["P02"]), False),
    (3, "Dveře – křídla", ("sekce", ["A", "S", "G", "J", "K"]), {"A", "G", "J", "K"}),
    (4, "Zárubeň", ("sekce", ["R", "U"]), {"R"}),
    (5, "Světlíky", ("sekce", ["W"]), True),
    (6, "Kování a zámek", ("sekce", ["V"]), True),
    (7, "Povrchová úprava", ("sekce", ["E"]), True),
    (8, "Demontáž starých dveří", ("sekce", ["X"]), True),
    (9, "Doprava", ("sekce", ["I"]), False),
    (10, "Montáž", ("sekce", ["H", "B", "L"]), {"H", "B"}),
]

SKUPINY_NABIDKY = [
    ("Příprava a dokumentace", [1, 2]),
    ("Dveře", [3, 4, 5, 6, 7]),
    ("Montáž a doprava", [8, 10, 9]),
]

VELICINY = [("ks", "Počet dveří", "ks"), ("kridel", "Křídel na dveře", "ks"), ("W", "Šířka otvoru", "m"),
            ("Hh", "Výška otvoru", "m"), ("zed", "Síla zdi", "m"), ("Wk", "Šířka křídla", "m"), ("Hk", "Výška křídla", "m"),
            ("tl_kr", "Tloušťka křídla", "m"), ("A_kr", "Plocha křídel", "m²"), ("sklo_m2", "Sklo celkem", "m²"),
            ("m2_desky", "Desky celkem (ekv. 40 mm)", "m²"), ("povrch_m2", "Povrch k úpravě", "m²"),
            ("h_kridla", "Výroba křídel", "h"), ("h_zarubne", "Výroba zárubní", "h"), ("h_montaz", "Montáž", "h"),
            ("osob", "Montážníků", "os."), ("mont_dny", "Montáž", "dny"), ("km", "Vzdálenost", "km")]

TEXT_VYPNUTO = {"X01": ["demontaz"], "X02": ["demontaz"], "H01": ["montaz"]}

PROVEDENI = ("Kazetové klasické", "Moderní linie", "S bočním světlíkem", "S nadsvětlíkem", "Dvoukřídlé",
             "S proskleným pruhem", "Se skrytou zárubní", "Posuvné do pouzdra")
ZARUBNE = ("Obložková", "Skrytá (bezfalcová)", "Bloková (vchodové)", "Stavební pouzdro pro posuvné",
           "Bez zárubně – jen křídlo")


def _tab(d, tabulka, sloupec, radek, vychozi=0.0):
    """VLOOKUP do tabulky Parametrů s IFERROR → výchozí hodnota."""
    hodnota = d.param.get(f"{tabulka}.{sloupec}|{radek}")
    if hodnota is None:
        return vychozi
    return hodnota if isinstance(hodnota, str) else n(hodnota)


def priprav_vstupy(vstupy, d):
    v = dict(vstupy)
    if not v.get("drevo_klic"):                                                   # Vstupy E25
        v["drevo_klic"] = f"{v.get('drevo') or 'Dub'}|{v.get('zpracovani') or 'Spárovka průběžná'}"
    return v


def vypocet(v, d):
    """List Výpočet. Vrací dict klíč → hodnota (klíče jako sloupec A)."""
    p, pr = d.p, d.pr
    x = {}
    zar_vstup = v.get("zarubne") or ""
    x["vchod"] = 1 if v.get("typ_dveri") == "Vchodové" else 0                                 # C6
    x["prov"] = v.get("provedeni") or "Moderní linie"                                         # C7
    x["kazety"] = 1 if (_tab(d, "provedeni_dveri", "kazety", x["prov"]) == 1
                        or v.get("vypln") == "Kazetové") else 0                              # C8
    x["posuv"] = 1 if (x["prov"] == "Posuvné do pouzdra" or v.get("otevirani") == "Posuvné"
                       or "pouzdro" in zar_vstup.lower()) else 0                             # C9
    bez = "Bez zárubně – jen křídlo"
    if x["prov"] == "Posuvné do pouzdra" and zar_vstup != bez:
        x["zar_txt"] = "Stavební pouzdro pro posuvné"
    elif x["prov"] == "Se skrytou zárubní" and zar_vstup != bez:
        x["zar_txt"] = "Skrytá (bezfalcová)"
    elif zar_vstup:
        x["zar_txt"] = zar_vstup
    else:
        x["zar_txt"] = ("Stavební pouzdro pro posuvné" if x["posuv"] == 1 else
                        "Bloková (vchodové)" if x["vchod"] == 1 else "Obložková")         # C10
    x["zar"] = _tab(d, "zarubne", "kod", x["zar_txt"], 0)                                     # C11
    x["kridel"] = 2 if v.get("kridla") == "Dvoukřídlé" or x["prov"] == "Dvoukřídlé" else 1    # C12
    x["ks"] = max(1.0, round_half_up(n(v.get("pocet_ks")), 0))                               # C13
    x["masiv"] = 1 if v.get("zpracovani") == "Masiv" else 0                                  # C14
    x["vypln"] = v.get("vypln") or ("Kazetové" if x["kazety"] == 1 else "Plné masivní")       # C15
    x["k_vypln"] = (p("k_vypln_kazet") if x["vypln"] == "Kazetové" else
                    p("k_vypln_jadro") if x["vypln"] == "S izolačním jádrem" else 1)        # C16
    # ROZMĚRY
    vchod = x["vchod"] == 1
    x["W"] = (n(v.get("sirka_mm")) / 1000 if n(v.get("sirka_mm")) > 0 else
              p("sirka_default_2k") if x["kridel"] == 2 else
              p("sirka_default_vchod") if vchod else p("sirka_default"))                    # C18
    x["Hh"] = (n(v.get("vyska_mm")) / 1000 if n(v.get("vyska_mm")) > 0 else
               p("vyska_default_vchod") if vchod else p("vyska_default"))                   # C19
    x["zed"] = (n(v.get("zed_mm")) / 1000 if n(v.get("zed_mm")) > 0 else
                p("zed_default_vchod") if vchod else p("zed_default"))                      # C20
    x["sv_b"] = ((n(v.get("svetlik_mm")) / 1000 if n(v.get("svetlik_mm")) > 0 else p("svetlik_default"))
                 if x["prov"] == "S bočním světlíkem" else 0.0)                              # C21
    x["sv_n"] = ((n(v.get("nadsvetlik_mm")) / 1000 if n(v.get("nadsvetlik_mm")) > 0 else p("svetlik_default"))
                 if x["prov"] == "S nadsvětlíkem" else 0.0)                                  # C22
    x["ods"] = _tab(d, "zarubne", "odpocet_sirky_otvor_kridlo", x["zar_txt"])                # C23
    x["odv"] = _tab(d, "zarubne", "odpocet_vysky_otvor_kridlo", x["zar_txt"])                # C24
    x["Wk"] = max(0.3, (x["W"] - x["sv_b"] - x["ods"]) / x["kridel"])                         # C25
    x["Hk"] = max(1.5, x["Hh"] - x["sv_n"] - x["odv"])                                        # C26
    tl_rucne = n(v.get("tl_kridla_mm"))
    jiny_typ = p("tl_kridlo_int") if vchod else p("tl_kridlo_vchod")
    x["tl_kr"] = (tl_rucne / 1000 if tl_rucne > 0 and tl_rucne / 1000 != jiny_typ else
                  p("tl_kridlo_vchod") if vchod else p("tl_kridlo_int"))                    # C27
    x["A_kr"] = x["Wk"] * x["Hk"] * x["kridel"]                                               # C28
    x["obvod"] = 2 * (x["Hh"] - x["sv_n"]) + (x["W"] - x["sv_b"])                             # C29
    # SKLO A VÝPLŇ
    sklo_volba = v.get("sklo_volba") or ""
    if sklo_volba and sklo_volba != "Bez skla":
        x["sklo"] = sklo_volba
    elif x["prov"] == "S proskleným pruhem":
        x["sklo"] = "Izolační dvojsklo" if vchod else "Satinované sklo"
    else:
        x["sklo"] = "Bez skla"                                                                # C31
    x["sklo_podil"] = 0.0 if x["sklo"] == "Bez skla" else _tab(d, "provedeni_dveri", "podil_skla_na_kridle",
                                                                 x["prov"])                 # C32
    x["sklo_kr_m2"] = x["A_kr"] * x["sklo_podil"]                                             # C33
    x["m2_kridla"] = (x["A_kr"] - x["sklo_kr_m2"]) * x["tl_kr"] / 0.04 * x["k_vypln"]          # C34
    x["jadro_m2"] = x["A_kr"] - x["sklo_kr_m2"] if x["vypln"] == "S izolačním jádrem" else 0.0   # C35
    # ZÁRUBEŇ A SVĚTLÍKY
    zar = x["zar"]
    if zar == "obl":
        x["m2_zarubne"] = x["obvod"] * (x["zed"] + 2 * p("lista")) * p("tl_oblozky") / 0.04
    elif zar == "blk":
        x["m2_zarubne"] = x["obvod"] * p("blok_sirka") * p("blok_tl") / 0.04
    elif zar == "pou":
        x["m2_zarubne"] = x["obvod"] * 2 * p("lista") * p("tl_oblozky") / 0.04
    else:
        x["m2_zarubne"] = 0.0                                                                 # C37
    x["zar_sub"] = x["kridel"] if zar == "pou" else 1 if zar == "skr" else 0                 # C38
    x["sv_ks"] = (1 if x["sv_b"] > 0 else 0) + (1 if x["sv_n"] > 0 else 0)                    # C39
    x["sv_m2"] = x["sv_b"] * (x["Hh"] - x["sv_n"]) + x["sv_n"] * x["W"]                       # C40
    x["sv_obvod"] = ((2 * (x["Hh"] - x["sv_n"]) + 2 * x["sv_b"] if x["sv_b"] > 0 else 0)
                     + (2 * x["W"] + 2 * x["sv_n"] if x["sv_n"] > 0 else 0))                  # C41
    x["m2_svetlik"] = x["sv_obvod"] * p("svetlik_ram") * x["tl_kr"] / 0.04                    # C42
    x["sklo_sv"] = x["sklo"] if x["sklo"] != "Bez skla" else ("Izolační dvojsklo" if vchod else "Čiré sklo")   # C43
    x["sv_sklo_m2"] = x["sv_m2"] * p("svetlik_sklo")                                          # C44
    # KOVÁNÍ
    x["panty_ks"] = 0 if zar == "pou" or x["posuv"] == 1 else x["kridel"] * p("panty_kridlo")   # C46
    x["zamek_k"] = ("Posuvné" if x["posuv"] == 1 else
                    (v.get("zamek") or "Standardní") if vchod else "Interiérový")           # C47
    x["klika_k"] = v.get("kovani") or "Nerez"                                                # C48
    x["klika_ks"] = 1 if x["vchod"] == 0 and x["posuv"] == 0 else 0                          # C49
    x["kovani_vchod"] = x["vchod"]                                                           # C50
    x["kovani_posuv"] = x["kridel"] if x["posuv"] == 1 else 0                                # C51
    x["prah_k"] = (v.get("prah") or "Hliníkový práh s přerušeným tepelným mostem") if vchod else ""   # C52
    x["prah_bm"] = x["W"] - x["sv_b"] if vchod and x["prah_k"] != "Bez prahu" else 0.0        # C53
    x["padaci"] = x["kridel"] if vchod and x["prah_k"] == "Bez prahu" else 0                  # C54
    x["tesneni_bm"] = (0.0 if zar in ("pou", "bez") or x["posuv"] == 1 else
                       x["obvod"] * (2 if vchod else 1))                                     # C55
    # SOUČTY NA ZAKÁZKU
    x["m2_desky"] = (x["m2_kridla"] + x["m2_zarubne"] + x["m2_svetlik"]) * x["ks"]           # C57
    x["sklo_m2"] = (x["sklo_kr_m2"] + x["sv_sklo_m2"]) * x["ks"]                              # C58
    x["prorez"] = p("prorez_masiv") if x["masiv"] == 1 else p("prorez_desky")                # C59
    x["povrch_k"] = v.get("povrch") or ("Olejový lak" if vchod else "Bezbarvý lak")          # C60
    x["povrch_ano"] = 0 if x["povrch_k"] == "Bez úpravy" else 1                              # C61
    zar_povrch = (x["obvod"] * (x["zed"] + 2 * p("lista")) if zar == "obl" else
                  x["obvod"] * p("blok_sirka") * 2 if zar == "blk" else
                  x["obvod"] * 2 * p("lista") if zar == "pou" else 0.0)
    x["povrch_m2"] = x["povrch_ano"] * x["ks"] * ((x["A_kr"] - x["sklo_kr_m2"]) * p("povrch_k_kridlo")
                                                  + zar_povrch * p("povrch_k_zarubne")
                                                  + x["sv_obvod"] * p("svetlik_ram") * 2.5)   # C62
    x["kridel_zak"] = x["kridel"] * x["ks"]                                                   # C63
    # VÝROBA, MONTÁŽ A DOPRAVA
    x["h_kridla"] = (x["kridel_zak"] * (pr("h_kridlo") + x["kazety"] * pr("h_kridlo_kazety")
                                        + (pr("h_kridlo_sklo") if x["sklo_podil"] > 0 else 0)
                                        + (pr("h_kridlo_jadro") if x["vypln"] == "S izolačním jádrem" else 0))
                     * (pr("k_vchod_prace") if vchod else 1) * (pr("k_masiv_prace") if x["masiv"] == 1 else 1))   # C65
    x["h_zarubne"] = x["ks"] * (pr("h_zarubne_obl") if zar == "obl" else pr("h_zarubne_blk") if zar == "blk"
                                else pr("h_zarubne_pou") if zar == "pou" else 0)         # C66
    x["h_svetlik"] = x["ks"] * x["sv_ks"] * pr("h_svetlik")                                  # C67
    x["h_povrch"] = x["povrch_m2"] * pr("h_m2_lak") * (p("k_povrch_ext_prace") if vchod else 1)   # C68
    x["h_kompletace"] = x["ks"] * pr("h_kompletace_dvere")                                   # C69
    x["montaz"] = 1 if v.get("montaz") == "S montáží" else 0                                 # C70
    x["h_mont_ks"] = ((pr("h_montaz_dvere_skr") if zar == "skr" else pr("h_montaz_dvere_pou") if zar == "pou"
                       else pr("h_montaz_dvere_blk") if zar == "blk" else pr("h_montaz_dvere_bez") if zar == "bez"
                       else pr("h_montaz_dvere_obl")) * (1.5 if x["kridel"] == 2 else 1))     # C71
    x["h_montaz"] = x["montaz"] * x["ks"] * (x["h_mont_ks"] + x["sv_ks"] * pr("h_montaz_svetlik"))   # C72
    x["demontaz"] = 1 if v.get("demontaz") == "Ano" else 0                                   # C73
    x["h_demontaz"] = x["demontaz"] * x["ks"] * (pr("h_demontaz_dvere_vchod") if vchod
                                                  else pr("h_demontaz_dvere_int"))          # C74
    x["osob"] = p("osob", 2.0)                                                               # C75
    hodin = x["h_montaz"] + x["h_demontaz"]
    x["mont_dny"] = roundup(hodin / (x["osob"] * pr("hod_den"))) if hodin > 0 else 0.0       # C76
    x["km_zadano"] = je(v.get("vzdalenost_km"))
    x["km"] = n(v.get("vzdalenost_km"))                                                      # C77
    # KONTROLA A DPH
    x["kontrola_duvod"] = _kontrola(v, x)                                                    # C79
    x["kontrola_auto"] = 1 if x["kontrola_duvod"] else 0                                     # C80
    x["zamereni"] = 1 if p("zamereni_auto") == 1 else 0                                      # C81
    x["dph"] = (p("dph_snizena") if x["montaz"] == 1 and v.get("typ_stavby") != "Komerční stavba"
                else p("dph_zakladni"))                                                      # C82
    return x


def _kontrola(v, x):
    """Výpočet C79 – automatické důvody kontroly technikem."""
    c = []
    vchod, zar = x["vchod"] == 1, x["zar"]
    if n(v.get("sirka_mm")) == 0:
        c.append("chybí šířka otvoru – počítáno s výchozí")
    if n(v.get("vyska_mm")) == 0:
        c.append("chybí výška otvoru – počítáno s výchozí")
    if n(v.get("zed_mm")) == 0 and zar in ("obl", "blk"):
        c.append(f"chybí síla zdi – počítáno s {text0(x['zed'] * 1000)} mm")
    if x["sv_b"] > 0 and n(v.get("svetlik_mm")) == 0:
        c.append("chybí šířka bočního světlíku")
    if x["sv_n"] > 0 and n(v.get("nadsvetlik_mm")) == 0:
        c.append("chybí výška nadsvětlíku")
    if x["sv_ks"] > 0:
        c.append("světlík – ověřit, zda je zahrnut v rozměru otvoru")
    if x["Wk"] < 0.55 or x["Wk"] > (1.2 if x["posuv"] == 1 else 1.1):
        c.append(f"šířka křídla {text0(x['Wk'] * 1000)} mm – mimo běžný rozsah")
    if x["Hk"] < 1.85 or x["Hk"] > 2.4:
        c.append(f"výška křídla {text0(x['Hk'] * 1000)} mm – atypická")
    if vchod and x["sklo_podil"] > 0 and x["sklo"] not in ("Izolační dvojsklo", "Izolační trojsklo"):
        c.append("vchodové dveře – doporučit izolační sklo")
    if vchod and zar != "blk":
        c.append("vchodové dveře bez blokové zárubně – ověřit")
    if not vchod and (v.get("zamek") == "Bezpečnostní vícebodový" or v.get("prah")):
        c.append("interiérové dveře – zámek a práh pro vchodové nepočítány")
    if zar == "bez":
        c.append("bez zárubně – ověřit stávající zárubeň a rozměr křídla")
    if zar == "skr":
        c.append("skrytá zárubeň – osazuje se před omítkou, koordinace se stavbou")
    if zar == "pou":
        c.append("stavební pouzdro – zazdění a omítky nejsou v ceně")
    if x["posuv"] == 1 and x["kridel"] == 2:
        c.append("dvoukřídlé posuvné – dvě pouzdra, ověřit")
    if x["posuv"] == 1 and zar != "pou":
        c.append("posuvné dveře bez pouzdra – ověřit (nástěnný pojezd)")
    if v.get("zarubne") and v.get("zarubne") != x["zar_txt"]:
        c.append(f"zvolená zárubeň neodpovídá provedení – počítáno: {x['zar_txt']}")
    if v.get("kovani") == "Jiná":
        c.append("barva kování – upřesnit s klientem")
    if v.get("povrch") == "Moření + lak" and not v.get("odstin"):
        c.append("odstín moření nezvolen")
    if not v.get("povrch"):
        c.append(f"povrchová úprava nezvolena – počítáno: {x['povrch_k'].lower()}")
    if x["ks"] > 1:
        c.append(f"{text0(x['ks'])} ks – ověřit rozměry jednotlivých dveří")
    if vchod and v.get("drevo") == "Buk":
        c.append("buk do exteriéru se nedoporučuje")
    if vchod and x["zed"] < 0.25:
        c.append("vchodové dveře – tenká zeď, ověřit")
    if not vchod and x["zed"] > 0.35:
        c.append("síla zdi nad 350 mm – atypická obložka")
    return "; ".join(c)[:600]


def radky_kalkulace(v, x, d):
    """List Kalkulace – automatické řádky (množství na zakázku)."""
    r = Radky(d)
    ks, pr = x["ks"], d.pr
    deska = "Deska|" + v["drevo_klic"]
    sv, sm = pr("sazba_vyroba"), pr("sazba_montaz")
    r.cenik("P01", "P", "Zaměření dveří", "SL-011", x["zamereni"])
    r.cenik("P02", "P", "Výrobní dokumentace", "SL-012", d.p("projekt_ano"))
    r.volba("A01", "A", "Křídla – deska", deska, x["m2_kridla"] * ks, x["prorez"])
    r.cenik("A02", "A", "Izolační jádro křídel", "DV-V01", x["jadro_m2"] * ks)
    r.volba("S01", "S", "Prosklení křídel", "Sklo dveře|" + x["sklo"], x["sklo_kr_m2"] * ks)
    r.volba("R01", "R", "Zárubeň – obložky, lišty, blokový profil", deska, x["m2_zarubne"] * ks, x["prorez"])
    r.prace("R02", "R", "Výroba zárubní", x["h_zarubne"], "h", sv)
    r.volba("U01", "U", "Skrytá zárubeň / stavební pouzdro", f"Zárubeň sub|{x['zar']}", x["zar_sub"] * ks)
    r.volba("W01", "W", "Rám světlíků – deska", deska, x["m2_svetlik"] * ks, x["prorez"])
    r.volba("W02", "W", "Zasklení světlíků", "Sklo dveře|" + x["sklo_sv"], x["sv_sklo_m2"] * ks)
    r.prace("W03", "W", "Výroba světlíků", x["h_svetlik"], "h", sv)
    r.volba("V01", "V", "Panty", f"Panty|{x['zar']}", x["panty_ks"] * ks)
    r.volba("V02", "V", "Zámek", "Zámek|" + x["zamek_k"], 1 * ks)
    r.volba("V03", "V", "Klika s rozetou", "Klika|" + x["klika_k"], x["klika_ks"] * ks)
    r.cenik("V04", "V", "Bezpečnostní kování vchodových dveří", "DV-K24", x["kovani_vchod"] * ks)
    r.cenik("V05", "V", "Kování posuvných dveří", "DV-K25", x["kovani_posuv"] * ks)
    r.volba("V06", "V", "Práh", "Práh|" + x["prah_k"], x["prah_bm"] * ks)
    r.cenik("V07", "V", "Padací těsnicí lišta", "DV-K32", x["padaci"] * ks)
    r.cenik("V08", "V", "Těsnění", "DV-K40", x["tesneni_bm"] * ks)
    r.cenik("B01", "B", "Montážní materiál – interiérové dveře", "DV-M01", (x["montaz"] if x["vchod"] == 0 else 0) * ks)
    r.cenik("B02", "B", "Montážní materiál – vchodové dveře", "DV-M02", (x["montaz"] if x["vchod"] == 1 else 0) * ks)
    r.volba("E01", "E", "Povrchová úprava – materiál", "Povrch nábytek|" + x["povrch_k"],
            x["povrch_m2"] * (d.p("k_povrch_ext") if x["vchod"] == 1 else 1))
    r.prace("E02", "E", "Povrchová úprava – práce", x["h_povrch"], "h", sv)
    r.prace("G01", "G", "Výroba křídel (CNC, kazety, zasklení, broušení)", x["h_kridla"], "h", sv)
    r.prace("G02", "G", "Osazení kování, seřízení a balení", x["h_kompletace"], "h", sv)
    r.prace("G03", "G", "Příprava výroby, výkresy, CNC data", pr("h_priprava_dvere"), "h", sv)
    r.prace("H01", "H", "Montáž dveří, zárubní a světlíků", x["h_montaz"], "h", sm)
    r.prace("X01", "X", "Demontáž starých dveří a zárubní", x["h_demontaz"], "h", sm)
    r.cenik("X02", "X", "Odvoz a likvidace", "SL-013", x["demontaz"] * ks)
    r.prace("I01", "I", "Doprava dodávkou", x["km"] * 2, "km", pr("kc_km_dodavka"))
    r.prace("L01", "L", "Diety / stravné", x["mont_dny"] * x["osob"], "os.den", pr("dieta"))
    r.prace("L02", "L", "Ubytování",
            max(0.0, x["mont_dny"] - 1) * x["osob"] if x["km"] > pr("ubyt_km") else 0.0, "os.noc", pr("ubytovani"))
    r.cenik("J01", "J", "Obal dveří", "OB-004", ks)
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


def _popisy(v, x, d):
    mm = lambda m: text0(m * 1000)                                              # noqa: E731
    vchod, zar, ks = x["vchod"] == 1, x["zar"], x["ks"]
    drevo = (v.get("drevo") or "dub").lower()
    kridla = (("Vchodové " if vchod else "Interiérové ")
              + _tab(d, "provedeni_dveri", "nazev_do_nabidky", x["prov"], "dveře")
              + (f" – {text0(ks)} ks" if ks > 1 else "")
              + (", dvoukřídlé" if x["kridel"] == 2 and x["prov"] != "Dvoukřídlé" else "")
              + (f", otevírání {v['otevirani'].lower()}" if v.get("otevirani") else "")
              + f", křídlo {mm(x['Wk'])} × {mm(x['Hk'])} mm, tl. {mm(x['tl_kr'])} mm"
              + f"; {drevo} – {(v.get('zpracovani') or 'spárovka průběžná').lower()}, výplň {x['vypln'].lower()}"
              + (f", prosklení {x['sklo'].lower()} ({fixed(x['sklo_kr_m2'] * ks, 2)} m²)" if x["sklo_podil"] > 0 else "")
              + ". Výroba na pětiosém CNC centru, osazení kování a seřízení v dílně.")
    if zar == "bez":
        zarubne = ""
    else:
        nazev = _tab(d, "zarubne", "nazev_do_nabidky", x["zar_txt"], "zárubeň")
        zarubne = (nazev[:1].upper() + nazev[1:200]
                   + (f" na sílu zdi {mm(x['zed'])} mm s lištami z obou stran, těsnění v drážce" if zar == "obl" else "")
                   + (f" z masivního profilu tl. {text0(d.p('blok_tl') * 1000)} mm, dvojité obvodové těsnění"
                      if zar == "blk" else "")
                   + (" k omítnutí – dveře v rovině stěny, skryté panty" if zar == "skr" else "")
                   + (" vč. pojezdu, obložky a lišty ze dřeva" if zar == "pou" else "")
                   + (f", {drevo}" if zar in ("obl", "blk", "pou") else "")
                   + (f" – {text0(ks)} ks" if ks > 1 else "") + ".")
    if x["sv_ks"] == 0:
        svetliky = ""
    else:
        svetliky = ((f"Boční světlík šířky {mm(x['sv_b'])} mm"
                     + (f" a nadsvětlík výšky {mm(x['sv_n'])} mm" if x["sv_n"] > 0 else "")
                     if x["sv_b"] > 0 else f"Nadsvětlík výšky {mm(x['sv_n'])} mm")
                    + f", dřevěný rám, zasklení {x['sklo_sv'].lower()} ({fixed(x['sv_sklo_m2'] * ks, 2)} m²).")
    panty = ""
    if x["panty_ks"] > 0:
        panty = (("Skryté 3D panty" if zar == "skr" else "Seřiditelné 3D panty" if vchod else "Seřiditelné panty")
                 + f" ({text0(x['panty_ks'])} ks), ")
    zk = x["zamek_k"]
    kovani = (panty
              + (("z" if x["panty_ks"] > 0 else "Z") + "adlabací zámek" if zk == "Interiérový" else
                 "zámek s cylindrickou vložkou tř. 3" if zk == "Standardní" else
                 "Zámek posuvných dveří" if zk == "Posuvné" else
                 "automatický vícebodový bezpečnostní zámek s vložkou tř. 4")
              + ((", klika s rozetou – " + ("barva dle výběru" if x["klika_k"] == "Jiná" else x["klika_k"].lower()))
                 if x["klika_ks"] > 0 else "")
              + (", bezpečnostní kování tř. 3" if vchod else "")
              + (", mušle a tlumený dojezd" if x["posuv"] == 1 else "")
              + (f", {x['prah_k'].lower()}" if x["prah_bm"] > 0 else "")
              + (", padací těsnicí lišta" if x["padaci"] > 0 else "")
              + (", obvodové těsnění" if x["tesneni_bm"] > 0 else "")
              + (" – na každé dveře" if ks > 1 else "") + ".")
    if x["povrch_ano"] == 0:
        povrch = ""
    else:
        povrch = (x["povrch_k"]
                  + (f" – odstín {v['odstin'].lower()}" if x["povrch_k"] == "Moření + lak" and v.get("odstin") else "")
                  + (", exteriérový systém s UV ochranou" if vchod else ", broušení mezivrstev")
                  + f", {fixed(x['povrch_m2'], 1)} m² povrchu křídel, zárubní a světlíků.")
    demontaz = ("" if x["demontaz"] == 0 else
                f"Demontáž stávajících dveří a zárubní ({text0(ks)} ks), odvoz a likvidace.")
    doprava = f"Doprava dodávkou na místo ({text0(x['km'])} km), vynesení a vybalení."
    if x["montaz"] == 0:
        montaz = ""
    else:
        montaz = ("Montáž dveří" + (" vč. zárubní" if zar != "bez" else "") + (" a světlíků" if x["sv_ks"] > 0 else "")
                  + f", seřízení a předání, montážní materiál, {text0(x['osob'])} montážníci, předpoklad "
                  + f"{text0(x['mont_dny'])} pracovní" + (" dny" if x["mont_dny"] > 1 else " den")
                  + ", odvoz obalů. Stavební úpravy otvorů nejsou v ceně.")
    return {
        1: "Zaměření stavebních otvorů a síly zdí, konzultace provedení technikem WOOD FORTE.",
        2: "Výkresy křídel a zárubní, data pro CNC výrobu.",
        3: kridla, 4: zarubne, 5: svetliky, 6: kovani, 7: povrch, 8: demontaz, 9: doprava, 10: montaz,
    }


def spocitej(vstupy, param, cenik, prace, korekce=None, koeficienty=None, nabidka_korekce=None,
             ai_doplneno=0, ai_rozpory=0):
    d = Data(param, cenik, prace)
    v = priprav_vstupy(vstupy, d)
    x = vypocet(v, d)
    vypnute = vypnute_radky(korekce)
    radky = radky_kalkulace(v, x, d)
    polozky, sekce, souhrn = zaklad.kalkulace(radky, d, SEKCE, BEZ_NAVYSENI, None, korekce, koeficienty)
    popisy = _popisy(v, _pro_texty(x, vypnute), d)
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
    vyroba_h = (x["h_kridla"] + x["h_zarubne"] + x["h_svetlik"] + x["h_povrch"] + x["h_kompletace"]
                + d.pr("h_priprava_dvere"))
    rozmer_kridla = f"{text0(x['Wk'] * 1000)} × {text0(x['Hk'] * 1000)} mm" + (" (2 křídla)" if x["kridel"] == 2 else "")
    vystup = {
        "cena_bez_dph": celkem, "cena_ks_bez_dph": celkem / x["ks"] if x["ks"] else 0.0,
        "cena_na": {"hodnota": celkem / x["ks"] if x["ks"] else 0.0, "jednotka": "dveře"},
        "s_montazi": x["montaz"], "dph_sazba": x["dph"],
        "cena_kridla_bez_dph": ceny[3], "cena_zarubne_bez_dph": ceny[4], "cena_kovani_bez_dph": ceny[6],
        "cena_doprava_bez_dph": ceny[9], "cena_montaz_bez_dph": ceny[10],
        "porizovaci_naklady": souhrn["naklady"], "mala_zakazka_min_zisk": souhrn["min_zisk"],
        "mala_zakazka_navyseni": souhrn["navyseni"], "hruby_zisk": celkem - souhrn["naklady"],
        "hruby_zisk_pct": (celkem - souhrn["naklady"]) / celkem if celkem else 0.0,
        "typ_vypocet": "vchodové" if x["vchod"] == 1 else "interiérové", "provedeni_vypocet": x["prov"],
        "zarubne_vypocet": x["zar_txt"], "pocet_dveri": x["ks"], "kridel": x["kridel"],
        "rozmery": (f"otvor {text0(x['W'] * 1000)} × {text0(x['Hh'] * 1000)} mm, křídlo {text0(x['Wk'] * 1000)} × "
                    f"{text0(x['Hk'] * 1000)} mm, zeď {text0(x['zed'] * 1000)} mm"),
        "vypln_sklo": (f"{x['vypln'].lower()}, {x['sklo'].lower()}"
                       + (f", světlík {x['sklo_sv'].lower()}" if x["sv_ks"] > 0 else "")),
        "sklo_m2": x["sklo_m2"], "desky_m2": x["m2_desky"], "drevo_vypocet": v["drevo_klic"].replace("|", ", "),
        "rozmer_kridla": rozmer_kridla, "tl_kridla_mm": round_half_up(x["tl_kr"] * 1000),
        "montaznici": x["osob"], "montaz_dny": x["mont_dny"], "vyroba_h": vyroba_h,
        "ai_doplneno": ai_doplneno, "ai_rozpory": ai_rozpory,
        "kontrola_duvod": "; ".join(duvody), "kontrola_nutna": 1 if duvody else 0, "chybi_ceny": souhrn["chybi_ceny"],
        "karty": [
            {"nadpis": "Dveře", "hodnota": f"{text0(x['ks'])} ks",
             "pod": f"{'vchodové' if x['vchod'] == 1 else 'interiérové'}, {x['prov'].lower()}"},
            {"nadpis": "Křídlo", "hodnota": rozmer_kridla, "pod": f"tl. {text0(x['tl_kr'] * 1000)} mm, {x['zar_txt'].lower()}"},
            {"nadpis": "Desky a sklo", "hodnota": f"{fixed(x['m2_desky'], 1)} m²",
             "pod": f"sklo {fixed(x['sklo_m2'], 2)} m², {v['drevo_klic'].replace('|', ', ').lower()}"},
            {"nadpis": "Výroba a montáž", "hodnota": f"{fixed(vyroba_h, 0)} h",
             "pod": (f"montáž {text0(x['mont_dny'])} dní, {text0(x['osob'])} os." if x["montaz"] else "bez montáže")},
        ],
    }
    return {"produkt": PRODUKT, "vstupy": v, "vypocet": x, "polozky": polozky, "sekce": sekce, "souhrn": souhrn,
            "nabidka": nab, "vystup": vystup}
