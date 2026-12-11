"""Texty cenové nabídky podle výrobku – převzato 1 : 1 ze scénářů Make „Nabídka … – vygenerovat nabídku z OP“
(Luděk 11. 12. 2026: nabídky už jen v aplikaci, Raynet nabídky se vypínají).

Vstup je stejný jako v Make: `cf` = vlastní pole obchodního případu (pole_op.vlastni_pole – stejné interní názvy
KRO_…, PER_…), `polozky` = položky nabídky (pole_op.polozky) a `v` = list Výstup kalkulace. Výstup = pole nabídky
v Raynetu: parametry, v_cene, neni_v_cene, termin, platby, dph (+ podklady pro Clauda: polozky, nazev).
Oslovení, úvod a popis řešení píše Claude podle pravidel výrobku (Nastavení → Nabídka, převzato z listu AI_Nabídka).
"""
import datetime as dt
import re

PLATBY_MONTAZ = ("Platba probíhá ve třech krocích: 1. záloha 50 % z ceny výroby při objednávce, 2. po dokončení výroby "
                 "zbývajících 50 % z ceny výroby a 75 % z ceny montáže, 3. doplatek 25 % z ceny montáže platební kartou "
                 "při předání díla. Termín montáže sjednáme do 2–4 týdnů od potvrzení převzetí zásilky a vždy Vám nabídneme "
                 "alespoň dva termíny. Podrobný postup najdete v části Průběh realizace a plateb.")
PLATBY_STAVEBNICE = ("Záloha 50 % z ceny při objednávce, doplatek 50 % po dokončení výroby, před expedicí výrobků. "
                     "Podrobný postup najdete v části Průběh realizace a plateb.")
DPH_12 = ("Ceny jsou uvedeny se sníženou sazbou DPH 12 %, kterou lze uplatnit u stavebních a montážních prací na stavbě "
          "pro bydlení. Podmínkou je prohlášení objednatele o účelu stavby; pokud podmínky nebudou splněny, bude účtována "
          "základní sazba 21 %.")
TERMIN_UVOD = ("Přesný termín výroby a montáže potvrdíme při objednávce podle aktuální vytíženosti výroby. Výrobu zahajujeme "
               "po podpisu smlouvy o dílo, úhradě zálohy a odsouhlasení výrobní dokumentace, zpravidla do několika týdnů.")

VYROBEK_V_PROMPTU = {"krov": "dřevěný krov", "pergola": "dřevěnou pergolu", "carport": "dřevěný carport",
                     "schodiste": "dřevěné schodiště", "dvere": "dřevěné dveře", "stoly": "dřevěný stůl a lavice",
                     "postele": "dřevěnou postel", "akustika": "akustické stěny a obklady"}


# --- funkce jako v Make ----------------------------------------------------------------------------------------

def prazdne(x):
    return x is None or (isinstance(x, str) and x.strip() == "")


def ie(x, d):
    """ifempty"""
    return d if prazdne(x) else x


def cislo(x, desetin=0):
    """formatNumber(x; desetin; ","; " ")"""
    try:
        f = float(x if not prazdne(x) else 0)
    except (TypeError, ValueError):
        return str(x)
    s = f"{f:,.{desetin}f}".replace(",", "\u0001").replace(".", ",").replace("\u0001", " ")
    return s


def cele(x):
    try:
        return int(round(float(ie(x, 0))))
    except (TypeError, ValueError):
        return 0


def dny(n, tvar="dny"):
    """1 pracovní den / 2–4 pracovní dny / 5+ pracovních dní"""
    return " pracovní den" if n == 1 else (" pracovní dny" if n < 5 else " pracovních dní")


def odrazky(polozky_):
    """'- ' + join(…; '.\n- ') + '.'"""
    return "- " + ".\n- ".join(polozky_) + "."


def jmena(polozky_):
    return [p["name"] for p in polozky_]


def ma_polozku(polozky_, text):
    return text in "|".join(jmena(polozky_))


def datum_cz(iso):
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    return f"{d.day}. {d.month}. {d.year}"


def termin_klienta(cf, pole):
    t = cf.get(pole)
    return "" if prazdne(t) else f"\nVáš požadovaný termín: {datum_cz(t)}."


def _montaz_radek(v, nadpis):
    if cele(v.get("s_montazi")) != 1:
        return ""
    md = cele(v.get("montaz_dny"))
    return f"\n{nadpis}: {cele(v.get('montaznici'))}členná četa, předpoklad {md}{dny(md)}"


# --- krov -------------------------------------------------------------------------------------------------------

def krov(cf, polozky_, v):
    plocha, rezivo = cislo(v.get("plocha_strechy_m2"), 1), cislo(v.get("reziva_m3"), 2)
    konstrukce, provedeni, krokve = v.get("konstrukce_vypocet"), v.get("provedeni_vypocet"), v.get("krokve_vypocet")
    vyuziti = "" if prazdne(cf.get("KRO_VYUZIT_c2e1f")) else ", " + str(cf["KRO_VYUZIT_c2e1f"]).lower()
    strecha = f"Střecha: {ie(cf.get('KRO_TVAR_S_dfcaa'), 'dle projektu')}"
    if not prazdne(cf.get("KRO_SKLON__003bc")):
        strecha += f", sklon {_txt(cf['KRO_SKLON__003bc'])}°"
    strecha += f", krytina {ie(cf.get('KRO_KRYTIN_d8341'), 'dle dohody')}"
    if float(ie(cf.get("KRO_POCET__62fe9"), 0) or 0) > 0:
        strecha += f", vikýře {_txt(cf['KRO_POCET__62fe9'])} ks"
    if float(ie(cf.get("KRO_POCET__b1c6c"), 0) or 0) > 0:
        strecha += f", střešní okna {_txt(cf['KRO_POCET__b1c6c'])} ks"
    kon = f"Konstrukce: {ie(konstrukce, 'dle návrhu')} z materiálu {ie(cf.get('KRO_MATERI_b121d'), 'dle návrhu')}"
    if not ("vazník" in str(ie(krokve, "")).lower() or prazdne(krokve)):
        kon += f", krokve {krokve}"
    kon += f", celkem {rezivo} m³ řeziva"
    zatepl = ie(cf.get("KRO_ZATEPL_ce3c0"), "Nevím")
    tech = [t for t, k in (("fotovoltaika", "KRO_T_FOTO_311b0"), ("solární ohřev", "KRO_T_SOLA_fcbbe"),
                           ("tepelné čerpadlo", "KRO_T_TEPE_a9629"), ("klimatizace", "KRO_T_KLIM_554c7")) if cf.get(k)]
    parametry = "\n".join([
        f"Stavba: {ie(cf.get('KRO_TYP_ST_3a9a2'), '–')}{vyuziti}", strecha,
        f"Rozměry objektu: {cislo(cf.get('KRO_DELKA__0c7d0'))} × {cislo(cf.get('KRO_SIRKA__355d6'))} mm, "
        f"plocha střechy {plocha} m²", kon,
        f"Provedení: {ie(provedeni, ie(cf.get('KRO_PROVED_f8ff0'), 'dle dohody'))}",
        "Zateplení: " + ("navrhneme po zaměření" if "Nevím" in str(zatepl) else str(zatepl))
        + (f"\nTechnologie na střeše: {', '.join(tech)} – zohledněno ve statice" if tech else ""),
        f"Podklady: {ie(cf.get('KRO_PROJEK_6d933'), '–')}",
        f"Rozsah dodávky: {', '.join(jmena(polozky_))}" + _montaz_radek(v, "Práce na stavbě")])
    typ = str(ie(cf.get("KRO_TYP_ST_3a9a2"), ""))
    neni = [
        "" if ma_polozku(polozky_, "Střešní plášť") else "Střešní krytina, laťování a pojistná hydroizolace",
        "" if ma_polozku(polozky_, "Klempíř") else "Klempířské prvky – oplechování, žlaby a svody",
        "" if ma_polozku(polozky_, "Tepelná izolace") else (
            "" if "Bez zateplení" in str(ie(cf.get("KRO_ZATEPL_ce3c0"), "")) else "Tepelná izolace a podhled"),
        "" if ma_polozku(polozky_, "Montáž krovu") else "Montáž krovu – dodáváme připravené a označené prvky k sestavení",
        "" if ma_polozku(polozky_, "Statick") else "Statický výpočet krovu – vycházíme z dodané projektové dokumentace",
        "Zaměření stavby – vycházíme z rozměrů a dokumentace objednatele" if cf.get("KRO_ZAMERE_7e490") == "Ne" else "",
        "" if ma_polozku(polozky_, "Vedlejší") else "Lešení a zařízení staveniště",
        ("" if ma_polozku(polozky_, "Vedlejší") else "Demontáž a likvidace stávajícího krovu a krytiny")
        if "Rekonstrukce" in typ else "",
        "Zednické a betonářské práce – věnec, štíty, komíny a jejich oplechování nad rámec nabídky",
        "Projektová dokumentace stavby a stavební povolení",
        "Dodávka a montáž technologií na střeše – konstrukci na ně připravíme" if tech else "",
        "Elektroinstalace a hromosvod"]
    pripravenost = (
        "\n\nSTAVEBNÍ PŘIPRAVENOST – zajišťuje objednatel:\n"
        "- Dokončené a vyzrálé zdivo, věnec a štíty s kotevní úrovní dle projektu; rozměry odpovídající projektové "
        "dokumentaci.\n"
        "- Volný a zpevněný příjezd pro nákladní vůz a autojeřáb, plocha pro jeho postavení a pro skládku materiálu "
        "přímo u objektu.\n"
        "- Obvodové lešení po celém obvodu střechy s pracovní podlahou cca 1 m pod okapem a se zábradlím po celou dobu "
        "montáže, pokud není výslovně uvedeno v rozsahu dodávky.\n"
        "- Přístup k elektřině 230/400 V a k vodě.\n"
        "- Přesun hmot a manipulace s břemeny: v ceně je vykládka a zdvih autojeřábem v rozsahu uvedeném v nabídce. "
        "Ruční přenášení materiálu na delší vzdálenost, přes překážky nebo do podlaží a jeřáb nad uvedený rozsah "
        "účtujeme dle skutečnosti.\n"
        "- Případné povolení záboru veřejného prostranství nebo omezení provozu.")
    return {"parametry": parametry, "neni_v_cene": odrazky([x for x in neni if x]) + pripravenost,
            **_termin(cf, polozky_, v, "KRO_TERMIN_ca248", " Samotné práce na stavbě zaberou přibližně ",
                      " Připravený krov expedujeme po dokončení výroby.")}


def _txt(x):
    """Číslo z pole bez zbytečné desetinné části (sklon 45.0 → 45)."""
    try:
        f = float(x)
        return str(int(f)) if f.is_integer() else str(f).replace(".", ",")
    except (TypeError, ValueError):
        return str(x)


def _termin(cf, polozky_, v, termin_pole, montaz_veta, stavebnice_veta, uvod=TERMIN_UVOD, dph12=None,
            platby_montaz=PLATBY_MONTAZ, platby_bez=PLATBY_STAVEBNICE):
    """v_cene, termin, platby, dph, polozky – dph12=None: celý text DPH_12, jinak věta přidaná za základní text."""
    s_montazi = cele(v.get("s_montazi")) == 1
    md = cele(v.get("montaz_dny"))
    sazba = polozky_[0]["taxRate"] if polozky_ else 21
    sazba = int(sazba) if float(sazba).is_integer() else sazba
    termin = uvod + (f"{montaz_veta}{md}{dny(md)}." if s_montazi else stavebnice_veta) + termin_klienta(cf, termin_pole)
    zaklad = f"Ceny jsou uvedeny se sazbou DPH {sazba} %."
    if dph12 is None:
        dph = DPH_12 if sazba == 12 else zaklad
    else:
        dph = zaklad + (dph12 if sazba == 12 else "")
    return {"v_cene": odrazky(jmena(polozky_)), "termin": termin,
            "platby": platby_montaz if s_montazi else platby_bez, "dph": dph,
            "polozky": ", ".join(jmena(polozky_)) + "\n" + "\n".join(p.get("description") or "" for p in polozky_)}


# --- pergola ----------------------------------------------------------------------------------------------------

def pergola(cf, polozky_, v):
    radky = [f"Typ: {ie(cf.get('PER_TYP_PE_3c2ac'), '–')}",
             f"Rozměry: {cislo(cf.get('PER_DELKA__1b5b2'))} × {cislo(cf.get('PER_SIRKA__ccc3e'))} mm, průchozí výška "
             f"{cislo(cf.get('PER_VYSKA__d31e6'))} mm (půdorys {cislo(v.get('pudorys_m2'), 1)} m²)"]
    profil = ie(cf.get("PER_PROFIL_44fa5"), "Navrhněte")
    kon = (f"Konstrukce: {ie(cf.get('PER_MATERI_6405f'), 'dle návrhu')}, sloupy "
           f"{'dle statického návrhu' if profil == 'Navrhněte' else profil} ({cele(v.get('pocet_sloupu'))} ks)")
    if not prazdne(cf.get("PER_SPOJE_26743")):
        kon += ", spoje " + str(cf["PER_SPOJE_26743"]).lower()
    radky.append(kon)
    zast = f"Zastřešení: {ie(cf.get('PER_TYP_ZA_6f5a5'), 'dle dohody')}"
    if cf.get("PER_TYP_ZA_6f5a5") == "Pevná střecha":
        zast += (f" – {str(ie(cf.get('PER_TVAR_S_0170d'), '')).lower()} střecha, sklon {_txt(ie(cf.get('PER_SKLON__79863'), '–'))}°, "
                 f"krytina {ie(cf.get('PER_KRYTIN_ff48d'), 'dle dohody')}")
    if cf.get("PER_OKAPY_196f3") == "Ano":
        zast += ", okapy a svody"
    radky.append(zast)
    pov = f"Povrchová úprava: {ie(cf.get('PER_POVRCH_3e5b7'), 'dle dohody')}"
    if not prazdne(cf.get("PER_ODSTIN_08847")):
        pov += ", odstín " + str(cf["PER_ODSTIN_08847"]).lower()
    radky.append(pov)
    kotv = f"Kotvení: {ie(cf.get('PER_KOTVEN_fca78'), 'dle zaměření')}"
    if cf.get("PER_DOPLNE_112f3") == "Ano":
        kotv += "\nDoplňky: boční stěna z lamel" + (", zástěna / roleta" if cf.get("PER_DOPLNE_a9626") == "Ano" else "")
    elif cf.get("PER_DOPLNE_a9626") == "Ano":
        kotv += "\nDoplňky: zástěna / roleta"
    radky.append(kotv)
    rozsah = f"Rozsah dodávky: {ie(cf.get('PER_DODAVK_69f86'), 'dle dohody')}"
    rozsah += ", zaměření na místě" if cf.get("PER_ZAMERE_b7abf") == "Ano" else ""
    rozsah += ", výrobní projekt" if cf.get("PER_PROJEK_93165") == "Ano" else ""
    radky.append(rozsah + _montaz_radek(v, "Montáž"))
    neni = [
        "Betonové patky – zajišťuje objednatel podle našeho výkresu"
        if cf.get("PER_KOTVEN_fca78") == "Betonové patky – zajistíte vy" else "",
        "Montáž – pergolu dodáváme jako stavebnici připravenou k sestavení"
        if "Stavebnice" in str(ie(cf.get("PER_DODAVK_69f86"), "")) else "",
        "Zaměření na místě – vycházíme z rozměrů zadaných objednatelem" if cf.get("PER_ZAMERE_b7abf") == "Ne" else "",
        "Stavební povolení nebo ohlášení stavby, pokud je úřad vyžaduje", "Elektroinstalace a osvětlení",
        "Terénní úpravy, dlažba a zpevněné plochy pod pergolou",
        "Napojení svodu na dešťovou kanalizaci nebo vsakování" if cf.get("PER_OKAPY_196f3") == "Ano" else "",
        "Úpravy fasády nad rámec kotvení pergoly" if "Přistavěná" in str(ie(cf.get("PER_TYP_PE_3c2ac"), "")) else ""]
    return {"parametry": "\n".join(radky), "neni_v_cene": odrazky([x for x in neni if x]),
            **_termin(cf, polozky_, v, "PER_TERMIN_6591d", " Samotná montáž na místě zabere přibližně ",
                      " Hotovou stavebnici expedujeme po dokončení výroby.")}


# --- carport ----------------------------------------------------------------------------------------------------

def carport(cf, polozky_, v):
    typ = str(ie(cf.get("CAR_TYP_CA_4c4f6"), ""))
    r = f"Typ: {ie(cf.get('CAR_TYP_CA_4c4f6'), '–')}"
    if "Přistavěný" in typ and not prazdne(cf.get("CAR_NAPOJE_38eb2")):
        r += ", napojení " + str(cf["CAR_NAPOJE_38eb2"]).lower()
    radky = [r, f"Počet stání: {ie(cf.get('CAR_POCET__c06fc'), 'dle dohody')}"]
    roz = (f"Rozměry: {cislo(cf.get('CAR_DELKA__139be'))} × {cislo(cf.get('CAR_SIRKA__2e681'))} mm "
           f"(půdorys {cislo(v.get('pudorys_m2'), 1)} m²), podjezdná výška {cislo(cf.get('CAR_PODJEZ_b7d33'))} mm")
    if not prazdne(cf.get("CAR_CELKOV_6e439")):
        roz += f", celková výška {cislo(cf.get('CAR_CELKOV_6e439'))} mm"
    if "sklad" in typ:
        roz += f"\nSklad: {cislo(cf.get('CAR_PLOCHA_cd321'), 1)} m²" + (", včetně dveří" if cf.get("CAR_DOPLNE_245c9") == "Ano" else "")
    radky.append(roz)
    profil = ie(cf.get("CAR_PROFIL_e382f"), "Navrhněte")
    kon = (f"Konstrukce: {ie(cf.get('CAR_MATERI_575b7'), 'dle návrhu')}, sloupy "
           f"{'dle statického návrhu' if profil == 'Navrhněte' else profil} ({cele(v.get('pocet_sloupu'))} ks)")
    for popis, x in ((", vaznice ", v.get("vaznice_profil")), (", krokve ", v.get("krokve_profil"))):
        if not prazdne(x):
            kon += popis + str(x)
    if not prazdne(cf.get("CAR_SPOJE_709e4")):
        kon += ", spoje " + str(cf["CAR_SPOJE_709e4"]).lower()
    if not prazdne(v.get("snehova_oblast")):
        kon += f", navrženo pro sněhovou oblast {v['snehova_oblast']}"
    radky.append(kon)
    zast = f"Zastřešení: {ie(cf.get('CAR_TVAR_S_0c237'), 'dle dohody')} střecha"
    if not prazdne(cf.get("CAR_SKLON__8530f")):
        zast += f", sklon {_txt(cf['CAR_SKLON__8530f'])}°"
    zast += f", krytina {ie(cf.get('CAR_KRYTIN_5853a'), 'dle dohody')}"
    zast += ", okapy a svody" if cf.get("CAR_OKAPY_6745e") == "Ano" else ""
    zast += ", palubkový podhled" if cf.get("CAR_PODHLE_bb533") == "Palubkový podhled" else ""
    steny = ie(cf.get("CAR_UZAVRE_b0f67"), "Bez stěn")
    if steny != "Bez stěn":
        zast += "\nStěny: " + str(steny).lower()
    if "Ano" in str(ie(cf.get("CAR_FVE_c992f"), "")):
        zast += ("\nFotovoltaika: konstrukce dimenzovaná pro FVE"
                 + ("" if prazdne(cf.get("CAR_VYKON__bb234")) else f" ({_txt(cf['CAR_VYKON__bb234'])} kWp)")
                 + ", panely zajistí jiná firma")
    radky.append(zast)
    radky.append(f"Povrchová úprava: {ie(cf.get('CAR_POVRCH_fecb2'), 'dle dohody')}")
    radky.append(f"Kotvení: {ie(cf.get('CAR_KOTVEN_1f433'), 'dle zaměření')}")
    rozsah = f"Rozsah dodávky: {ie(cf.get('CAR_DODAVK_9c1e6'), 'dle dohody')}"
    rozsah += ", zaměření na místě" if cf.get("CAR_ZAMERE_52c08") == "Ano" else ""
    rozsah += ", výrobní projekt" if cf.get("CAR_PROJEK_c4031") == "Ano" else ""
    rozsah += ", projekt pro stavební povolení" if cf.get("CAR_PROJEK_166a8") == "Potřebuji vyřídit" else ""
    radky.append(rozsah + _montaz_radek(v, "Montáž"))
    neni = [
        "Betonové patky – zajišťuje objednatel podle našeho výkresu"
        if cf.get("CAR_KOTVEN_1f433") == "Betonové patky – zajistíte vy" else "",
        "Montáž – carport dodáváme jako stavebnici připravenou k sestavení"
        if "Stavebnice" in str(ie(cf.get("CAR_DODAVK_9c1e6"), "")) else "",
        "Zaměření na místě – vycházíme z rozměrů zadaných objednatelem" if cf.get("CAR_ZAMERE_52c08") == "Ne" else "",
        "Správní poplatky a vyjádření dotčených orgánů a správců sítí ke stavebnímu povolení"
        if cf.get("CAR_PROJEK_166a8") == "Potřebuji vyřídit" else
        "Stavební povolení nebo ohlášení stavby, pokud je úřad vyžaduje",
        "Fotovoltaické panely, jejich montáž a elektroinstalace – zajišťuje jiná firma"
        if "Ano" in str(ie(cf.get("CAR_FVE_c992f"), "")) else "",
        "Elektroinstalace a osvětlení", "Terénní úpravy, příjezd, dlažba a zpevněné plochy pod carportem",
        "Napojení svodu na dešťovou kanalizaci nebo vsakování" if cf.get("CAR_OKAPY_6745e") == "Ano" else "",
        "Úpravy fasády nad rámec kotvení carportu" if "Přistavěný" in typ else ""]
    return {"parametry": "\n".join(radky), "neni_v_cene": odrazky([x for x in neni if x]),
            **_termin(cf, polozky_, v, "CAR_TERMIN_851b9", " Samotná montáž na místě zabere přibližně ",
                      " Hotovou stavebnici expedujeme po dokončení výroby.")}


# --- schodiště ----------------------------------------------------------------------------------------------------

def schodiste(cf, polozky_, v):
    stupnu, zab_bm = cele(v.get("stupnu")), round(float(ie(v.get("zabradli_bm"), 0) or 0) * 10) / 10
    tvar = f"Tvar schodiště: {ie(cf.get('SCH_TVAR_8d40b'), v.get('tvar_vypocet'))}"
    if float(ie(cf.get("SCH_POCET__552ad"), 1) or 1) > 1:
        tvar += f" – {_txt(cf['SCH_POCET__552ad'])} ks"
    drevo = (f"Dřevo: {v.get('drevo_vypocet')}, povrchová úprava {str(ie(cf.get('SCH_POVRCH_58c4c'), 'dle dohody')).lower()}"
             + ("" if prazdne(cf.get("SCH_ODSTIN_6a234")) else " – odstín " + str(cf["SCH_ODSTIN_6a234"]).lower()))
    zab = ie(cf.get("SCH_ZABRAD_90e93"), "Bez zábradlí")
    zabr = "Zábradlí: " + ("bez zábradlí" if zab == "Bez zábradlí" else
                           f"{str(ie(cf.get('SCH_TYP_ZA_40105'), 'dřevěné')).lower()}, strana: {str(zab).lower()}")
    if float(ie(cf.get("SCH_ZABRAD_a96cf"), 0) or 0) > 0:
        zabr += f", v patře kolem otvoru {_txt(cf['SCH_ZABRAD_a96cf'])} mm"
    if zab_bm > 0:
        zabr += f" (celkem {_txt(zab_bm)} bm)"
    if ie(cf.get("SCH_MADLO_b240e"), "Ne") == "Ano":
        zabr += "\nMadlo na zeď: ano"
    led = ie(cf.get("SCH_LED_e1632"), "Bez osvětlení")
    if led != "Bez osvětlení":
        zabr += f"\nOsvětlení: {led}"
    radky = [tvar, f"Konstrukce: {v.get('konstrukce_vypocet') or ''}",
             f"Rozměry: {v.get('rozmery') or ''}" + (f", {stupnu} stupňů" if stupnu > 0 else ""), drevo,
             f"Tloušťky: {v.get('tloustky') or ''}",
             f"Podstupnice: {str(ie(cf.get('SCH_PODSTU_7c9ae'), 'ne')).lower()}, krycí bočnice podél zdi: "
             f"{str(ie(cf.get('SCH_BOCNIC_80b44'), 'bez bočnice')).lower()}", zabr,
             f"Rozsah dodávky: {', '.join(jmena(polozky_))}" + _montaz_radek(v, "Montáž")]
    s_montazi = cele(v.get("s_montazi")) == 1
    neni = ["" if ma_polozku(polozky_, "Zábradlí") else "Zábradlí",
            "" if s_montazi else "Montáž – schodiště dodáváme jako sadu připravených dílů k montáži",
            "" if ma_polozku(polozky_, "Demontáž") else "Demontáž a odvoz původního schodiště",
            "" if ma_polozku(polozky_, "Zaměření") else "Zaměření – vycházíme z rozměrů zadaných objednatelem",
            "Stavební úpravy otvoru ve stropě, omítky a malby", "Elektroinstalace a přívody pro osvětlení",
            "Úpravy podlah a nášlapných vrstev navazujících na schodiště"]
    t = _termin(cf, polozky_, v, "SCH_TERMIN_1f6ce", " Samotná montáž u Vás zabere přibližně ",
                " Hotové díly schodiště doručíme po dokončení výroby.",
                uvod="Přesný termín výroby potvrdíme při objednávce podle aktuální vytíženosti dílny. Výrobu zahajujeme po "
                     "potvrzení objednávky, úhradě zálohy a odsouhlasení výkresu schodiště, zpravidla do několika týdnů. "
                     "Před výrobou je vždy nutné zaměření na stavbě – podlahy v obou podlažích by v té době měly mít "
                     "finální výšku.",
                dph12=" Snížená sazba se uplatní u dodávky s montáží do stavby pro bydlení; konečnou sazbu potvrdíme "
                      "podle charakteru stavby.")
    return {"parametry": "\n".join(radky), "neni_v_cene": odrazky([x for x in neni if x]), **t}


# --- postele ------------------------------------------------------------------------------------------------------

def postele(cf, polozky_, v):
    luzek = cele(ie(v.get("luzek"), 1))
    typ = f"Typ postele: {ie(cf.get('POS_TYP_PO_8e1db'), v.get('typ_vypocet'))}"
    if float(ie(cf.get("POS_POCET__235db"), 1) or 1) > 1:
        typ += f" – {_txt(cf['POS_POCET__235db'])} ks"
    kon = f"Konstrukce: {ie(cf.get('POS_KONSTR_bbc07'), 'na nohách')}"
    if not prazdne(cf.get("POS_VYSKA__d7b55")):
        kon += f", výška ložné plochy {_txt(cf['POS_VYSKA__d7b55'])} mm"
    drevo = (f"Dřevo: {v.get('drevo_vypocet')}, povrchová úprava {str(ie(cf.get('POS_POVRCH_8fab4'), 'dle dohody')).lower()}"
             + ("" if prazdne(cf.get("POS_ODSTIN_c7af7")) else " – odstín " + str(cf["POS_ODSTIN_c7af7"]).lower()))
    zahl = f"Záhlaví: {ie(cf.get('POS_ZAHLAV_36a20'), 'bez záhlaví')}"
    if not prazdne(cf.get("POS_POTAH_03f0f")) and "Čalouněné" in str(ie(cf.get("POS_ZAHLAV_36a20"), "")):
        zahl += ", potah " + str(cf["POS_POTAH_03f0f"]).lower()
    rost = f"Rošt: {ie(cf.get('POS_ROST_a58f9'), 'bez roštu')}, matrace: {ie(cf.get('POS_MATRAC_3fa0c'), 'bez matrace')}"
    if not prazdne(cf.get("POS_TVRDOS_e9f40")) and "Bez" not in str(ie(cf.get("POS_MATRAC_3fa0c"), "Bez")):
        rost += f", tvrdost {cf['POS_TVRDOS_e9f40']}"
    dopl = [t for t, k in (("noční stolky", "POS_D_NOCN_94a43"), ("bezpečnostní zábrany", "POS_D_ZABR_778c5"),
                           ("schůdky s úložným prostorem", "POS_D_SCHU_d4403"), ("gravírování motivu", "POS_D_GRAV_e92c9"))
            if cf.get(k)]
    if dopl:
        rost += "\nDoplňky: " + ", ".join(dopl)
    radky = [typ, f"Ložná plocha (matrace): {v.get('rozmer_matrace') or ''}"
             + (f", celkem {luzek} ložné plochy" if luzek > 1 else ""), kon, drevo, zahl,
             f"Úložný prostor: {ie(cf.get('POS_ULOZNY_87d00'), 'bez úložného prostoru')}", rost,
             f"Rozsah dodávky: {', '.join(jmena(polozky_))}" + _montaz_radek(v, "Montáž")]
    s_montazi = cele(v.get("s_montazi")) == 1
    neni = ["" if ma_polozku(polozky_, "Rošty") else "Rošty – postel připravíme pro rošty standardních rozměrů",
            "" if ma_polozku(polozky_, "Matrace") else "Matrace",
            "" if s_montazi else "Montáž – postel dodáváme rozebíratelnou, připravenou k sestavení",
            "" if ma_polozku(polozky_, "Zaměření") else "Zaměření místa – vycházíme z rozměrů zadaných objednatelem",
            "Ložní prádlo, přehozy a dekorační textil", "Demontáž a odvoz stávající postele a nábytku",
            "Úpravy stěn, podlah a elektroinstalace v místnosti"]
    t = _termin(cf, polozky_, v, "POS_TERMIN_1144d", " Samotná montáž u Vás zabere přibližně ",
                " Hotovou postel doručíme po dokončení výroby.",
                uvod="Přesný termín výroby potvrdíme při objednávce podle aktuální vytíženosti dílny. Výrobu zahajujeme po "
                     "potvrzení objednávky, úhradě zálohy a odsouhlasení výkresu postele, zpravidla do několika týdnů.",
                dph12="")
    return {"parametry": "\n".join(radky), "neni_v_cene": odrazky([x for x in neni if x]), **t}


# --- dveře --------------------------------------------------------------------------------------------------------

def dvere(cf, polozky_, v):
    pocet = cele(ie(v.get("pocet_dveri"), 1))
    radky = [f"Dveře: {v.get('typ_vypocet') or ''} – {str(v.get('provedeni_vypocet') or '').lower()}"
             + (f" – {pocet} ks" if pocet > 1 else ""),
             f"Rozměry: {v.get('rozmery') or ''}, křídlo tl. {_txt(v.get('tl_kridla_mm') or '')} mm",
             f"Otevírání: {str(ie(cf.get('DVE_OTEVIR_bbb28'), 'dle dohody')).lower()}",
             f"Dřevo: {v.get('drevo_vypocet')}, povrchová úprava {str(ie(cf.get('DVE_POVRCH_62306'), 'dle dohody')).lower()}"
             + ("" if prazdne(cf.get("DVE_ODSTIN_2732a")) else " – odstín " + str(cf["DVE_ODSTIN_2732a"]).lower()),
             f"Výplň a prosklení: {v.get('vypln_sklo') or ''}",
             f"Zárubeň: {str(v.get('zarubne_vypocet') or '').lower()}",
             f"Kování: {str(ie(cf.get('DVE_KOVANI_9d271'), 'nerez')).lower()}"
             + ("" if prazdne(cf.get("DVE_ZAMEK_52b15")) else ", zámek " + str(cf["DVE_ZAMEK_52b15"]).lower()),
             f"Rozsah dodávky: {', '.join(jmena(polozky_))}" + _montaz_radek(v, "Montáž")]
    s_montazi = cele(v.get("s_montazi")) == 1
    neni = ["" if s_montazi else "Montáž – dveře dodáváme seřízené a připravené k osazení",
            "" if ma_polozku(polozky_, "Demontáž") else "Demontáž a odvoz původních dveří a zárubní",
            "" if ma_polozku(polozky_, "Zaměření") else "Zaměření – vycházíme z rozměrů zadaných objednatelem",
            "Stavební úpravy otvorů, zazdění stavebních pouzder a skrytých zárubní, omítky a malby",
            "Elektroinstalace (elektrický zámek, čtečka, zvonek)", "Úpravy podlah a nášlapných vrstev u práhů"]
    t = _termin(cf, polozky_, v, "DVE_TERMIN_563ab", " Samotná montáž u Vás zabere přibližně ",
                " Hotové dveře doručíme po dokončení výroby.",
                uvod="Přesný termín výroby potvrdíme při objednávce podle aktuální vytíženosti dílny. Výrobu zahajujeme po "
                     "potvrzení objednávky, úhradě zálohy a odsouhlasení výkresu dveří, zpravidla do několika týdnů. Před "
                     "výrobou je vždy nutné zaměření stavebních otvorů – v té době by měly být hotové omítky a známá "
                     "výška podlah.",
                dph12=" Snížená sazba se uplatní u dodávky s montáží do stavby pro bydlení; konečnou sazbu potvrdíme "
                      "podle charakteru stavby.")
    return {"parametry": "\n".join(radky), "neni_v_cene": odrazky([x for x in neni if x]), **t}


# --- stoly a lavice -----------------------------------------------------------------------------------------------

def stoly(cf, polozky_, v):
    stolu, lavic = cele(v.get("pocet_stolu")), cele(v.get("pocet_lavic"))
    r = f"Sortiment: {v.get('sortiment_vypocet') or ''}\n"
    r += f"Stůl: {v.get('rozmery_stolu') or ''}\n" if stolu > 0 else ""
    r += f"Lavice: {v.get('rozmery_lavic') or ''}\n" if lavic > 0 else ""
    r += (f"Dřevo: {str(v.get('drevo_vypocet') or '').lower()}, povrchová úprava {str(v.get('povrch_vypocet') or '').lower()}"
          + ("" if prazdne(cf.get("STO_ODSTIN_76525")) else " – odstín " + str(cf["STO_ODSTIN_76525"]).lower()))
    r += (f"\nPoužití: {str(ie(cf.get('STO_POUZIT_a467e'), 'interiér')).lower()}"
          + ("" if prazdne(cf.get("STO_PROVOZ_2db54")) else ", provoz " + str(cf["STO_PROVOZ_2db54"]).lower()))
    r += f"\nRozsah dodávky: {', '.join(jmena(polozky_))}" + _montaz_radek(v, "Montáž")
    s_montazi = cele(v.get("s_montazi")) == 1
    neni = ["" if s_montazi else "Montáž – nábytek dodáváme zkompletovaný, případně s připravenými podnožemi k přišroubování",
            "" if ma_polozku(polozky_, "Zaměření") else
            "Zaměření a konzultace na místě – vycházíme z rozměrů zadaných objednatelem",
            "Židle, čalounění a textilie, pokud nejsou uvedeny v položkách nabídky",
            "Kotvení do podlahy nebo stěny a úpravy podkladu",
            "Vynesení nad 2. nadzemní podlaží bez výtahu a manipulace s jeřábem"]
    t = _termin(cf, polozky_, v, "STO_TERMIN_f3003", " Samotná montáž u Vás zabere přibližně ",
                " Hotový nábytek doručíme po dokončení výroby.",
                uvod="Přesný termín výroby potvrdíme při objednávce podle aktuální vytíženosti dílny. Výrobu zahajujeme po "
                     "potvrzení objednávky, úhradě zálohy a odsouhlasení výkresu, zpravidla do několika týdnů. U organických "
                     "desek s přírodní hranou vybíráme fošnu společně s Vámi – termín se pak odvíjí od výběru materiálu.",
                dph12=" Snížená sazba se uplatní u dodávky s montáží do stavby pro bydlení; konečnou sazbu potvrdíme "
                      "podle charakteru stavby.")
    return {"parametry": r, "neni_v_cene": odrazky([x for x in neni if x]), **t}


# --- akustika -----------------------------------------------------------------------------------------------------

def akustika(cf, polozky_, v):
    absorpce = v.get("filc_vypocet") or ""
    r = (f"Rozsah: {v.get('sortiment_vypocet') or ''} – celkem {cislo(v.get('plocha_celkem_m2'), 1)} m²\n"
         f"Rozměry: {v.get('rozmery_souhrn') or ''}\nŘešení: {v.get('reseni_vypocet') or ''}\n"
         f"Dřevo: {str(v.get('drevo_vypocet') or '').lower()}, povrchová úprava {str(v.get('povrch_vypocet') or '').lower()}"
         + (f", {absorpce}" if absorpce != "" else "")
         + f"\nProstor: {str(ie(cf.get('AKU_TYP_PR_a2459'), 'neuveden')).lower()}"
         + ("" if prazdne(cf.get("AKU_CIL_78d20")) else ", cíl: " + str(cf["AKU_CIL_78d20"]).lower())
         + f"\nRozsah dodávky: {', '.join(jmena(polozky_))}" + _montaz_radek(v, "Montáž"))
    s_montazi = cele(v.get("s_montazi")) == 1
    neni = ["" if s_montazi else "Montáž – panely a lamely dodáváme připravené k montáži s kladečským plánem",
            "" if ma_polozku(polozky_, "Zaměření") else "Zaměření prostoru – vycházíme z rozměrů zadaných objednatelem",
            "" if ma_polozku(polozky_, "Akustický návrh") else "Akustický výpočet doby dozvuku a měření akustiky prostoru",
            "Elektroinstalace a přesuny zásuvek, vypínačů a svítidel – v obkladu provedeme jen výřezy",
            "Úpravy podkladu (vyrovnání, opravy omítek, malby) a demontáž stávajících obkladů",
            "Certifikace třídy reakce na oheň, pokud není výslovně uvedena v položkách"]
    t = _termin(cf, polozky_, v, "AKU_TERMIN_241f1", " Samotná montáž u Vás zabere přibližně ",
                " Hotové panely doručíme po dokončení výroby.",
                uvod="Přesný termín výroby potvrdíme při objednávce podle aktuální vytíženosti dílny. Výrobu zahajujeme po "
                     "potvrzení objednávky, úhradě zálohy a odsouhlasení kladečského plánu, zpravidla do několika týdnů. "
                     "Před výrobou ověříme rozměry ploch a polohu prostupů na místě.",
                dph12=" Snížená sazba se uplatní u dodávky s montáží do stavby pro bydlení; konečnou sazbu potvrdíme "
                      "podle charakteru stavby.")
    return {"parametry": r, "neni_v_cene": odrazky([x for x in neni if x]), **t}


GENERATORY = {"krov": krov, "pergola": pergola, "carport": carport, "schodiste": schodiste, "postele": postele,
              "dvere": dvere, "stoly": stoly, "akustika": akustika}

# Zadání pro Clauda (modul 7 scénářů): úvodní věta, pole klienta (zdroj, PSČ, popis) a další řádky údajů zakázky.
# Řádek AI_Nabídka!F<n> = výchozí pravidla výrobku (převzatá do Nastavení → Nabídka).
_WF = "Jsi obchodník firmy WOOD FORTE (výrobní divize společnosti Comfort group, s.r.o., "
PROMPTY = {
    "krov": {"uvod": _WF + "vlastní výroba dřevěných konstrukcí v Rýmařově). Připravuješ texty do cenové nabídky na dřevěný krov.",
             "zdroj": "KRO_ZDROJ__72756", "psc": "KRO_PSC_RE_a249b", "popis": "KRO_POPIS__f9d35", "dalsi": [], "radek": 7},
    "pergola": {"uvod": _WF + "vlastní výroba dřevěných konstrukcí v Rýmařově). Připravuješ texty do cenové nabídky na dřevěnou pergolu.",
                "zdroj": "PER_ZDROJ__7f80a", "psc": "PER_PSC_RE_213b2", "popis": "PER_POPIS__7e82c", "dalsi": [], "radek": 5},
    "carport": {"uvod": _WF + "vlastní výroba dřevěných konstrukcí v Rýmařově). Připravuješ texty do cenové nabídky na dřevěný carport.",
                "zdroj": "CAR_ZDROJ__d8ddb", "psc": "CAR_PSC_RE_fdd2d", "popis": "CAR_POPIS__e9ccb", "dalsi": [], "radek": 6},
    "schodiste": {"uvod": _WF + "vlastní výroba schodišť, nábytku a dřevěných konstrukcí v Rýmařově na pětiosém CNC centru SCM). "
                         "Připravuješ texty do cenové nabídky na dřevěné schodiště vyrobené na míru.",
                  "zdroj": "SCH_ZDROJ__38f03", "psc": "SCH_PSC_RE_03015", "popis": "SCH_POPIS__b2808",
                  "dalsi": [("Typ stavby", "SCH_TYP_ST_384c2", "neuvedeno")], "radek": 9},
    "postele": {"uvod": _WF + "vlastní výroba nábytku a dřevěných konstrukcí v Rýmařově). Připravuješ texty do cenové nabídky na "
                       "postel z masivu vyrobenou na míru.",
                "zdroj": "POS_ZDROJ__f92ee", "psc": "POS_PSC_RE_4e306", "popis": "POS_POPIS__18ccb", "dalsi": [], "radek": 8},
    "dvere": {"uvod": _WF + "vlastní výroba dveří, schodišť, nábytku a dřevěných konstrukcí v Rýmařově na pětiosém CNC centru "
                     "SCM). Připravuješ texty do cenové nabídky na dřevěné dveře vyrobené na míru.",
              "zdroj": "DVE_ZDROJ__7bd9e", "psc": "DVE_PSC_RE_6fe44", "popis": "DVE_POPIS__ed90c",
              "dalsi": [("Typ stavby", "DVE_TYP_ST_5faa2", "neuvedeno")], "radek": 10},
    "stoly": {"uvod": _WF + "vlastní výroba masivního nábytku, stolů, schodišť a dřevěných konstrukcí v Rýmařově na pětiosém "
                     "CNC centru SCM). Připravuješ texty do cenové nabídky na masivní stoly a lavice vyrobené na míru.",
              "zdroj": "STO_ZDROJ__e26ce", "psc": "STO_PSC_RE_38269", "popis": "STO_POPIS__c39b4",
              "dalsi": [("Provoz", "STO_PROVOZ_2db54", "neuvedeno")], "radek": 11},
    "akustika": {"uvod": _WF + "vlastní výroba dřevěných akustických obkladů, nábytku, schodišť a dřevěných konstrukcí v "
                        "Rýmařově na pětiosém CNC centru SCM). Připravuješ texty do cenové nabídky na dřevěný akustický "
                        "obklad (akustické stěny, stropy, zavěšené lamely) vyrobený na míru.",
                 "zdroj": "AKU_ZDROJ__748a8", "psc": "AKU_PSC_RE_feda4", "popis": "AKU_POPIS__fe6e2",
                 "dalsi": [("Typ stavby", "AKU_TYP_ST_18c60", "neuvedeno"),
                           ("Požadovaná třída reakce na oheň", "AKU_POZAR_3e57c", "neuvedena")], "radek": 12},
}


def zadani_claude(produkt, pravidla, cf, texty, klient, osoba, platnost_do):
    """Prompt pro oslovení, úvod a popis řešení – stejný jako v Make (modul 7)."""
    d = PROMPTY[produkt]
    radky = [d["uvod"], "", "Napiš TŘI texty: oslovení, úvod dopisu a popis navrženého řešení. Řiď se těmito pravidly:", "",
             pravidla or "", "", "FORMÁT ODPOVĚDI – odpověz přesně v tomto tvaru a nic dalšího:", "<oslovení>", "=====",
             "<úvod dopisu>", "=====", "<popis navrženého řešení>", "", "ÚDAJE ZAKÁZKY", f"Klient: {klient}",
             f"Kontaktní osoba: {ie(osoba, 'neuvedena')}", f"Zdroj údajů: {ie(cf.get(d['zdroj']), 'Poptávka')}"]
    radky += [f"{popis}: {ie(cf.get(pole), vychozi)}" for popis, pole, vychozi in d["dalsi"]]
    radky += [f"Platnost nabídky do: {platnost_do}", f"PSČ místa realizace: {ie(cf.get(d['psc']), 'neuvedeno')}",
              texty["parametry"], f"Popis od klienta: {ie(cf.get(d['popis']), '(nevyplněno)')}",
              f"Položky nabídky: {texty['polozky']}"]
    return "\n".join(radky)


def rozdel_odpoved(text):
    """Odpověď Clauda → (oslovení, úvod, řešení) podle oddělovače ====="""
    casti = [c.strip() for c in (text or "").split("=====")]
    casti += [""] * (3 - len(casti))
    return casti[0], casti[1], casti[2]


# Pravidla pro Clauda – výchozí text z listu AI_Nabídka (sloupec F) ke dni převzetí 11. 12. 2026;
# upravují se v Nastavení → Nabídka u výrobku (nastaveni „nabidka_ai“).
_PRAVIDLA_SPOLECNE = 'OBECNÁ PRAVIDLA:\n- Piš česky, spisovně, věcně a vlídně, bez reklamních frází a superlativů.\n- Klientovi vykej; zájmena Vy, Vám, Váš, Vaše piš s velkým V.\n- Za firmu mluv v 1. osobě množného čísla (připravili jsme, dodáme, zajistíme).\n- Nic si nevymýšlej – používej jen údaje zakázky. Neuváděj ceny ani čísla, která v údajích nejsou.\n- Rozměry stavby piš v metrech s desetinnou čárkou (např. 5,0 × 4,5 m), průřezy prvků v milimetrech (např. 120 × 120 mm).\n- Nepoužívej nadpisy, odrážky ani markdown.\nOSLOVENÍ:\n- Je-li uvedena kontaktní osoba, oslov ji podle pohlaví příjmením v 5. pádě: „Vážený pane Vonásku,“ nebo „Vážená paní Vonásková,“.\n- Pohlaví urči podle křestního jména a tvaru příjmení. Když ho nelze spolehlivě určit, použij „Dobrý den,“.\n- Není-li uvedena kontaktní osoba a klient je fyzická osoba (název klienta je jméno a příjmení), oslov podle názvu klienta. U firmy bez kontaktní osoby použij „Dobrý den,“.\n- Akademické tituly do oslovení nepiš.\n- Oslovení je jeden řádek a končí čárkou.\nÚVOD DOPISU:\n- Úvod navazuje na oslovení, proto začíná malým písmenem. Má 3 až 5 vět.\n- Poděkuj za poptávku a za zájem o naše řešení.\n- Uveď, že nabídka je zpracována na základě údajů z Vaší poptávky a odpovídá Vašemu zadání.\n- Pokud zdroj údajů NENÍ „Zaměření (ručně)“, uveď, že jde o předběžnou nabídku: před realizací doporučujeme ověřit rozměry a podmínky přímo na Vaší nemovitosti zaměřením naším technikem a podle výsledku nabídku upřesníme. Pokud zdroj údajů JE „Zaměření (ručně)“, uveď, že nabídka vychází ze zaměření provedeného naším technikem.\n- Upozorni, že nabídka platí do uvedeného data platnosti, protože se ceny materiálů a dopravy průběžně mění. Po tomto datu ji rádi aktualizujeme.\n- Pokud popis od klienta obsahuje konkrétní přání nebo otázku, krátce na ně reaguj.\nPOPIS NAVRŽENÉHO ŘEŠENÍ:\n- Popis navrženého řešení má 3 až 5 vět souvislého textu.\n- Popiš konstrukci, materiál, zastřešení, kotvení, povrchovou úpravu a rozsah dodávky srozumitelně i pro laika.\n- Neopakuj doslova technické parametry – vysvětli, co navržené řešení klientovi přinese.'
PRAVIDLA_VYCHOZI = {
    'krov': _PRAVIDLA_SPOLECNE + "\n" + '- Zmiň provedení krovu (pohledový / nepohledový) a způsob zateplení, jsou-li uvedeny.',
    'pergola': _PRAVIDLA_SPOLECNE + "\n" + '- Zmiň odvod dešťové vody (okapy a svody), jsou-li součástí dodávky.',
    'carport': _PRAVIDLA_SPOLECNE + "\n" + '- Zmiň podjezdnou výšku a počet stání, jsou-li uvedeny.',
    'schodiste': _PRAVIDLA_SPOLECNE + "\n" + '- U schodiště nepiš o zastřešení ani kotvení do terénu – popiš tvar schodiště, nosnou konstrukci (bočnicové schodiště se stupni zapuštěnými mezi dvě bočnice, ocelový středový nosník, samonosné stupně kotvené do zdi nebo obklad betonového schodiště), dřevo a jeho zpracování, zábradlí a povrchovou úpravu. Slovo schodnice nepoužívej – nosné desky po stranách jsou bočnice, nášlapné desky jsou stupně.\n- Konstrukční výšku a šířku ramene uváděj v milimetrech, počet stupňů jen tak, jak je uveden v údajích zakázky.\n- Zmiň, že povrchovou úpravu volíme s odolností pro pochozí plochy; je-li součástí LED osvětlení, uveď, že připojení na elektroinstalaci zajistí elektrikář.\n- Jsou-li v údajích uvedeny tloušťky stupňů, bočnic nebo podstupnic, uveď je v milimetrech a krátce vysvětli, co volba tloušťky přináší (pevnost, vzhled, tuhost stupně).',
    'postele': _PRAVIDLA_SPOLECNE + "\n" + '- U postelí nepiš o zastřešení ani kotvení – místo toho popiš konstrukci postele (nohy, sokl nebo levitující provedení), dřevo a jeho zpracování, záhlaví, úložný prostor a povrchovou úpravu.\n- Rozměr postele uváděj jako rozměr ložné plochy (matrace) v centimetrech, např. 180 × 200 cm.\n- Jsou-li součástí dodávky rošty nebo matrace, uveď, že je dodáváme od prověřených výrobců a vybíráme je tak, aby rozměrem i nosností přesně odpovídaly posteli.',
    'dvere': _PRAVIDLA_SPOLECNE + "\n" + '- U dveří nepiš o zastřešení ani kotvení do terénu – popiš typ dveří (vchodové / interiérové), provedení křídla, výplň a prosklení, dřevo, zárubeň a kování srozumitelně i pro laika.\n- Rozměry křídel a stavebních otvorů uváděj v milimetrech (např. 800 × 1970 mm), počet dveří jen tak, jak je uveden v údajích zakázky.\n- U vchodových dveří zmiň tepelnou izolaci (izolační jádro, izolační sklo, práh s přerušeným tepelným mostem) a zabezpečení zámkem, jsou-li v údajích; u interiérových zmiň tichý chod a seřízení kování.\n- Je-li součástí skrytá zárubeň nebo stavební pouzdro, uveď, že se osazují do zdi před omítkami a je potřeba koordinace se stavbou.',
    'stoly': _PRAVIDLA_SPOLECNE + "\n" + '- U stolů a lavic popiš sortiment (stůl, lavice, set), rozměry desky v milimetrech, tvar, tloušťku a konstrukci desky (lepené lamely, masivní fošny, organická deska), podnož a povrchovou úpravu srozumitelně i pro laika.\n- U gastro provozu (restaurace, hotel) zdůrazni odolnost povrchu (tvrdý voskový olej) a snadnou údržbu; u exteriéru vhodnou dřevinu a venkovní olej s UV ochranou; u saunových lavic dřevo bez povrchové úpravy.\n- Organickou desku popiš jako unikátní kus s přírodní hranou, který vybíráme společně s klientem; nezaručuj konkrétní kresbu dřeva.\n- Počty stolů a lavic uváděj jen tak, jak jsou v údajích zakázky; nepiš o zastřešení, kotvení ani stavebních pracích.',
    'akustika': _PRAVIDLA_SPOLECNE + "\n" + '- U akustických obkladů nepiš o zastřešení ani kotvení do terénu – popiš, jaký problém prostoru řešíme (dozvuk, hluk, srozumitelnost řeči, design), typ řešení (lamely na akustické plsti, 3D reliéf, zavěšené lamely), dřevo a povrchovou úpravu.\n- Plochy obkladu uváděj v m² s desetinnou čárkou (např. 18,0 m²), rozměry lamel v milimetrech (např. 30 × 20 mm).\n- Vysvětli princip jednoduše: dřevěné lamely s mezerami a absorpční vrstva za nimi pohlcují odražený zvuk a zkracují dozvuk; neslibuj konkrétní hodnoty dozvuku, pokud nejsou v údajích.\n- Je-li součástí akustický návrh s výpočtem, uveď, že finální rozsah obkladu potvrdíme podle výpočtu. Je-li požadována třída reakce na oheň, uveď, že použijeme protipožární nátěr a třídu ověříme podle certifikace systému.',
}
