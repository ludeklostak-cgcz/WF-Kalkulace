"""Parametry poptávky krovu (průvodce zadáním). Klíče odpovídají listu Vstupy matice a formuláři Tally."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Par:
    klic: str
    popis: str
    typ: str = "cislo"          # cislo | text | volba | anone
    jednotka: str = ""
    volby: tuple = ()
    napoveda: str = ""


TVARY = ("Sedlová", "Valbová", "Polovalbová", "Pultová", "Stanová", "Mansardová", "Sedlová s vikýři", "Plochá",
         "Atypická")
KRYTINY = ("Betonová taška", "Pálená taška", "Plechová tašková", "Plechová falcovaná", "Břidlice", "Asfaltový šindel",
           "EPDM / plochá fólie", "Vegetační střecha", "Zatím nevím")

SKUPINY = [
    ("Střecha a rozměry", [
        Par("tvar_strechy", "Tvar střechy", "volba", volby=TVARY),
        Par("delka_mm", "Délka objektu", jednotka="mm", napoveda="Vnější rozměr objektu podél hřebene"),
        Par("sirka_mm", "Šířka objektu", jednotka="mm", napoveda="Vnější rozměr objektu (rozpětí krovu)"),
        Par("sklon_st", "Sklon střechy", jednotka="°", napoveda="Prázdné = výchozí sklon z parametrů"),
        Par("presah_okap_mm", "Přesah u okapu", jednotka="mm", napoveda="Prázdné = výchozí z parametrů"),
        Par("presah_stit_mm", "Přesah u štítu", jednotka="mm", napoveda="Prázdné = výchozí z parametrů"),
        Par("zed_mm", "Síla obvodové zdi", jednotka="mm", napoveda="Informativní"),
        Par("nadezdivka_mm", "Výška nadezdívky", jednotka="mm", napoveda="Informativní"),
        Par("vikyre_ks", "Počet vikýřů", jednotka="ks"),
        Par("stresni_okna_ks", "Počet střešních oken", jednotka="ks", napoveda="Výměny v krovu; okna nejsou v ceně"),
        Par("komin_ks", "Počet komínů", jednotka="ks", napoveda="Výměny a lemování"),
    ]),
    ("Konstrukce a provedení", [
        Par("typ_konstrukce", "Typ konstrukce", "volba",
            volby=("Klasický krov", "Příhradové vazníky", "Kombinace v krovu", "Nevím – navrhněte")),
        Par("projektova_dok", "Projektová dokumentace", "volba",
            volby=("Mám PD včetně výkresu krovu", "Mám jen studii / půdorysy", "Nemám – potřebuji projekt a statiku")),
        Par("typ_stavby", "Typ stavby", "volba",
            volby=("Novostavba RD", "Rekonstrukce – výměna krovu", "Bytový dům", "Hospodářská / komerční stavba", "Srub")),
        Par("vyuziti", "Využití podkroví", "volba", volby=("Obytné podkroví", "Neobytná půda")),
        Par("material", "Materiál krovu", "volba",
            volby=("KVH hranoly", "BSH lepené hranoly", "Sušené řezivo SM", "Nevím – navrhněte")),
        Par("provedeni", "Provedení krovu", "volba",
            volby=("Nepohledový (zakrytý sádrokartonem / podhledem)", "Pohledový – hoblované prvky se sraženými hranami",
                   "Pohledový s podbitím (palubky na krokvích)", "Nevím")),
        Par("zatepleni", "Způsob zateplení", "volba",
            volby=("Mezi krokve (+ případně pod krokve)", "Nad krokve (nadkrokevní izolace)", "Na strop (neobytná půda)",
                   "Bez zateplení", "Nevím")),
        Par("profil_krokvi", "Profil krokví", "text", "mm", napoveda="Např. 120 × 200 – přepíše výchozí dimenzi"),
        Par("roztec_mm", "Rozteč krokví", jednotka="mm", napoveda="Osová vzdálenost; prázdné = výchozí"),
        Par("reziva_m3_pd", "Řezivo z výpisu v PD", jednotka="m³",
            napoveda="Má přednost před výpočtem (nadřazené pravidlo PD)"),
    ]),
    ("Krytina a rozsah dodávky", [
        Par("krytina", "Typ krytiny", "volba", volby=KRYTINY,
            napoveda="Počítá se jen konkrétní typ a jen se zaškrtnutou „Krytina vč. pokládky“; prázdné nebo "
                     "„Zatím nevím“ = krytina, podklad a pokládka se nepočítají"),
        Par("r_konstrukce", "Krov – konstrukční prvky", "anone"),
        Par("r_impregnace", "Ochranný nátěr / impregnace", "anone"),
        Par("r_montaz", "Montáž krovu", "anone"),
        Par("r_bedneni", "Bednění / palubky podhledu", "anone"),
        Par("r_latovani", "Kontralatě a laťování", "anone"),
        Par("r_folie", "Pojistná hydroizolace", "anone"),
        Par("r_izolace", "Tepelná izolace", "anone"),
        Par("r_krytina", "Krytina vč. pokládky", "anone"),
        Par("r_klempir", "Klempířské prvky", "anone"),
    ]),
    ("Technologie na střeše", [
        Par("t_fve", "Fotovoltaika", "anone"),
        Par("t_solar", "Solární ohřev", "anone"),
        Par("t_tc", "Tepelné čerpadlo", "anone"),
        Par("t_klima", "Klimatizace", "anone"),
    ]),
    ("Montáž a doprava", [
        Par("montazniku", "Počet montážníků", jednotka="os.",
            napoveda="Vyplňuje technik. Prázdné = bez montáže na stavbě (montáž, jeřáb, lešení, demontáž, četa)"),
        Par("vzdalenost_km", "Vzdálenost od provozovny", jednotka="km",
            napoveda="Jedna cesta z nejbližší provozovny – spočítá se z mapy, technik může přepsat"),
        Par("najezd_km", "Celkový nájezd čety", jednotka="km",
            napoveda="Vyplňuje technik. Prázdné = dopočítá se ze vzdálenosti (denně tam a zpět, s ubytováním "
                     "jednou týdně); bez vzdálenosti se doprava čety nepočítá"),
        Par("ubytovani", "Ubytování čety", "anone"),
        Par("ai_leseni", "Lešení zajišťujeme my", "anone"),
        Par("ai_demontaz", "Demontáž stávajícího krovu", "anone"),
    ]),
]

PARAMETRY = {p.klic: p for _, ps in SKUPINY for p in ps}
CASTI = True                    # krov umí střechu po částech
# Hodnoty, které určuje jen technik (Claude ani formulář je nevyplňují; prázdné = položka se nepočítá)
JEN_TECHNIK = ("montazniku", "najezd_km", "vzdalenost_km")

# Další části střechy (část 1 = hlavní střecha se všemi parametry). Část přebírá konstrukci, materiál, rozsah
# a montáž z hlavní střechy; vlastní má jen geometrii a krytinu.
CAST_KLICE = ("tvar_strechy", "delka_mm", "sirka_mm", "sklon_st", "presah_okap_mm", "presah_stit_mm", "vikyre_ks",
              "stresni_okna_ks", "komin_ks", "krytina")
CAST_PARAMETRY = [Par("nazev_casti", "Název části", "text", napoveda="Např. Garáž, Zádveří, Terasa")] + [
    PARAMETRY[k] for k in CAST_KLICE]
NAZEV_HLAVNI = "Hlavní střecha"

ZDROJE = {"technik": "ručně", "formular": "formulář", "email": "e-mail", "pd": "projektová dokumentace",
          "ai": "přílohy (AI)", "model": "odhad modelu", "matice": "import z matice", "mapy": "mapa"}


def na_vstupy(radky, povolene=None, parametry=None):
    """Uložené parametry (klíč → text) → vstupy enginu (čísla, 1/0, texty)."""
    parametry = PARAMETRY if parametry is None else parametry
    v = {}
    for klic, hodnota in radky.items():
        if povolene is not None and klic not in povolene:
            continue
        if klic == "nazev_casti" and hodnota:
            v[klic] = str(hodnota)
            continue
        p = parametry.get(klic)
        if p is None or hodnota in (None, ""):
            continue
        if p.typ == "cislo":
            try:
                v[klic] = float(str(hodnota).replace(",", ".").replace(" ", "").replace(" ", ""))
            except ValueError:
                continue
        elif p.typ == "anone":
            v[klic] = 1 if str(hodnota).lower() in ("1", "1.0", "ano", "true") else 0
        else:
            v[klic] = str(hodnota)
    return v


# Vzorová poptávka pro zkušební výpočet v Nastavení (kontrola, že číselníky výrobku stačí k výpočtu)
VZOR = {"tvar_strechy": "Sedlová", "delka_mm": 12000.0, "sirka_mm": 9000.0, "sklon_st": 40.0,
        "typ_konstrukce": "Klasický krov", "material": "KVH hranoly", "vyuziti": "Obytné podkroví",
        "r_konstrukce": 1, "r_impregnace": 1, "r_montaz": 1, "montazniku": 4.0, "najezd_km": 400.0}
VZOR_POPIS = "sedlový krov 12 × 9 m, sklon 40°, KVH, impregnace a montáž"
