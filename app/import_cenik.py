"""Import číselníků z Google Sheets (soubor stažený jako .xlsx).

- Společná DB „WF_Cenik_a_pracnost“: list Ceník (hlavička v řádku 4) a list Pracnost.
- Šablona kalkulace produktu (např. „WF_Sablona_Kalkulace_Krov“): list Parametry včetně koeficientů zisku
  a převodních tabulek (tvar střechy, materiál).

Import nejdřív připraví náhled (co přibude, co se změní, co v souboru chybí). Uloží se až po potvrzení
jako jedna nová verze ceníku. Položky, které v souboru chybí, se nemažou – jen se ukážou v náhledu.
"""
import datetime as dt
import io
import re
import unicodedata
from decimal import Decimal

from fastapi import HTTPException

from . import cenik

SLOUPCE_CENIKU = {          # hlavička listu Ceník → pole materiálu
    "ID": "id",
    "Kategorie": "kategorie",
    "Klíč volby (výběr z formuláře)": "klic_volby",
    "Název materiálu": "nazev",
    "Nákupní jednotka": "nakupni_jednotka",
    "Cena za nákupní jednotku (Kč bez DPH)": "cena_nj",
    "Množství v nákupní jednotce": "mnozstvi_nj",
    "Měrná jednotka (MJ)": "mj",
    "Cena za MJ (Kč bez DPH)": "_cena_mj_kontrola",
    "Dodavatel": "dodavatel",
    "URL dodavatele / produktu": "url",
    "Aktualizováno": "aktualizovano",
    "Stav ceny": "stav_ceny",
    "Použití (produkty)": "produkty",
    "Kontrola ceny": "kontrola_ceny",
    "Poslední kontrola": "posledni_kontrola",
    "Cena z webu": "cena_z_webu",
    "Pozn. ke kontrole": "poznamka",
    "B2B nákupní cena za MJ (Kč bez DPH) – NEPOUŽÍVÁ SE V MATICÍCH": "b2b_cena_mj",
    "B2B dodavatel / platnost nabídky": "b2b_dodavatel",
}
POVINNE_SLOUPCE_CENIKU = {"ID", "Název materiálu", "Cena za nákupní jednotku (Kč bez DPH)", "Měrná jednotka (MJ)"}


def _sesit(obsah):
    import openpyxl
    try:
        return openpyxl.load_workbook(io.BytesIO(obsah), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Soubor se nepodařilo otevřít. Nahrajte tabulku uloženou "
                                                    "jako .xlsx (Google Sheets: Soubor → Stáhnout → Microsoft Excel).")


def _list(wb, nazev):
    if nazev not in wb.sheetnames:
        raise HTTPException(status_code=400, detail=f"V souboru chybí list „{nazev}“.")
    return wb[nazev]


def _datum(v):
    """Datum z buňky: datetime, text ISO nebo číslo (sériové datum tabulky)."""
    if v in (None, ""):
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, (int, float)):
        return (dt.datetime(1899, 12, 30) + dt.timedelta(days=float(v))).date()
    try:
        return dt.date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _slug(text):
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def nacti_db(obsah):
    """Vrátí ({'material': [...], 'prace': [...]}, varování)."""
    wb = _sesit(obsah)
    varovani = []

    # --- Ceník
    radky = list(_list(wb, "Ceník").iter_rows(values_only=True))
    hlavicka_i = next((i for i, r in enumerate(radky[:10]) if r and _text(r[0]) == "ID"), None)
    if hlavicka_i is None:
        raise HTTPException(status_code=400, detail="List Ceník: nenašel jsem řádek hlavičky se sloupcem „ID“.")
    hlavicka = [_text(h) for h in radky[hlavicka_i]]
    chybi = POVINNE_SLOUPCE_CENIKU - set(hlavicka)
    if chybi:
        raise HTTPException(status_code=400, detail="List Ceník: chybí sloupce " + ", ".join(sorted(chybi)))
    material, videne = [], set()
    for cislo_radku, r in enumerate(radky[hlavicka_i + 1:], start=hlavicka_i + 2):
        bunky = dict(zip(hlavicka, r))
        mid = _text(bunky.get("ID"))
        if not mid:
            continue
        if mid in videne:
            varovani.append(f"Ceník ř. {cislo_radku}: ID {mid} je v souboru dvakrát – použit první výskyt.")
            continue
        videne.add(mid)
        z = {}
        for sloupec, pole in SLOUPCE_CENIKU.items():
            z[pole] = bunky.get(sloupec)
        for pole in ("aktualizovano", "posledni_kontrola"):
            z[pole] = _datum(z[pole])
        for pole in ("kategorie", "klic_volby", "nazev", "nakupni_jednotka", "mj", "dodavatel", "url", "stav_ceny",
                     "produkty", "kontrola_ceny", "poznamka", "b2b_dodavatel", "id"):
            z[pole] = _text(z[pole])
        if z["kontrola_ceny"] not in ("ruční", "automatická"):
            z["kontrola_ceny"] = "ruční"
        for pole in ("cena_nj", "mnozstvi_nj", "cena_z_webu", "b2b_cena_mj"):
            v = z[pole]
            z[pole] = Decimal(str(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        if z["cena_nj"] is None:
            varovani.append(f"Ceník ř. {cislo_radku}: {mid} nemá cenu – přeskočeno.")
            continue
        if not z["mnozstvi_nj"]:
            z["mnozstvi_nj"] = Decimal(1)
        kontrola = z.pop("_cena_mj_kontrola")
        if isinstance(kontrola, (int, float)) and abs(float(z["cena_nj"] / z["mnozstvi_nj"]) - kontrola) > 0.01:
            varovani.append(f"Ceník ř. {cislo_radku}: {mid} – cena za MJ v tabulce ({kontrola}) neodpovídá "
                            f"ceně ÷ množství ({float(z['cena_nj'] / z['mnozstvi_nj']):.2f}). Použije se výpočet.")
        if not z["nazev"]:
            varovani.append(f"Ceník ř. {cislo_radku}: {mid} nemá název – přeskočeno.")
            continue
        material.append(cenik.normalizuj(cenik.MATERIAL, z))

    # --- Pracnost
    radky = list(_list(wb, "Pracnost").iter_rows(values_only=True))
    prace, videne, skupina, klice = [], set(), "", {}
    for cislo_radku, r in enumerate(radky, start=1):
        r = list(r) + [None] * 8
        a = _text(r[0])
        if not a or a == "ID" or cislo_radku <= 3:
            continue
        if not a.startswith("PR-"):
            if all(x in (None, "") for x in r[1:8]):
                skupina = a
            continue
        if a in videne:
            varovani.append(f"Pracnost ř. {cislo_radku}: ID {a} je v souboru dvakrát – použit první výskyt.")
            continue
        if not isinstance(r[3], (int, float)):
            varovani.append(f"Pracnost ř. {cislo_radku}: {a} nemá číselnou hodnotu – přeskočeno.")
            continue
        videne.add(a)
        klic = _text(r[1])
        if klic in klice:
            varovani.append(f"Pracnost: klíč „{klic}“ mají {klice[klic]} i {a} – kalkulace je musí rozlišit "
                            "podle produktu.")
        klice.setdefault(klic, a)
        prace.append(cenik.normalizuj(cenik.PRACE, {
            "id": a, "klic": klic, "skupina": skupina, "nazev": _text(r[2]), "hodnota": r[3],
            "jednotka": _text(r[4]), "produkty": _text(r[5]), "poznamka": _text(r[6]), "aktualizovano": _datum(r[7]),
        }))
    if not material and not prace:
        raise HTTPException(status_code=400, detail="V souboru jsem nenašel žádné položky ceníku ani pracnosti.")
    return {"material": material, "prace": prace}, varovani


KLIC_PARAMETRU = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def nacti_parametry(obsah, produkt):
    """List Parametry šablony → ({'parametr': [...]}, varování)."""
    produkt = produkt.strip().lower()
    if not produkt:
        raise HTTPException(status_code=400, detail="Vyberte produkt, ke kterému parametry patří.")
    wb = _sesit(obsah)
    radky = list(_list(wb, "Parametry").iter_rows(values_only=True))
    varovani, parametry, videne = [], [], set()
    skupina, tabulka, sloupce_tabulky = "", None, []

    def pridej(klic, nazev, hodnota, jednotka, poznamka, cislo_radku):
        if klic in videne:
            varovani.append(f"Parametry ř. {cislo_radku}: klíč {klic} je dvakrát – použit první výskyt.")
            return
        videne.add(klic)
        cislo = isinstance(hodnota, (int, float)) and not isinstance(hodnota, bool)
        parametry.append(cenik.normalizuj(cenik.PARAMETR, {
            "produkt": produkt, "klic": klic, "skupina": skupina, "nazev": nazev,
            "hodnota": hodnota if cislo else None, "hodnota_text": None if cislo else _text(hodnota),
            "jednotka": jednotka, "poznamka": poznamka}))

    for cislo_radku, r in enumerate(radky, start=1):
        r = list(r) + [None] * 14
        a = _text(r[0])
        if not a or cislo_radku <= 3 or a == "Klíč":
            continue
        ostatni_prazdne = all(x in (None, "") for x in r[1:5])
        if ostatni_prazdne:                                   # nadpis skupiny
            skupina = a
            tabulka = _slug(a.replace("TABULKA", "", 1)) if a.upper().startswith("TABULKA") else None
            sloupce_tabulky = []
            continue
        if tabulka is not None:
            if not sloupce_tabulky:                           # první řádek tabulky = hlavička
                sloupce_tabulky = [(i, _slug(_text(h))) for i, h in enumerate(r[1:13], start=1) if _text(h)]
                continue
            for i, sloupec in sloupce_tabulky:
                if r[i] not in (None, ""):
                    pridej(f"{tabulka}.{sloupec}|{a}", f"{a} – {sloupec.replace('_', ' ')}", r[i], "",
                           _text(r[4]) if len(sloupce_tabulky) <= 3 else "", cislo_radku)
            continue
        if not KLIC_PARAMETRU.match(a):
            varovani.append(f"Parametry ř. {cislo_radku}: „{a}“ nevypadá jako klíč – přeskočeno.")
            continue
        if r[2] in (None, ""):
            varovani.append(f"Parametry ř. {cislo_radku}: {a} nemá hodnotu – přeskočeno.")
            continue
        pridej(a, _text(r[1]), r[2], _text(r[3]), _text(r[4]), cislo_radku)
    if not parametry:
        raise HTTPException(status_code=400, detail="V listu Parametry jsem nenašel žádné parametry.")
    return {"parametr": parametry}, varovani


# --- náhled a uložení

def _do_json(zaznam):
    return {k: cenik._json(v) for k, v in zaznam.items()}


def priprav_navrh(data):
    """Data pro uložení do import_navrh (JSON)."""
    return {t: [_do_json(z) for z in zaznamy] for t, zaznamy in data.items()}


def z_navrhu(tab, zaznam):
    return cenik.normalizuj(tab, zaznam)


def nahled(conn, data, produkt=None):
    """Porovná import s aktuálním stavem. Vrací {tabulka: {nove, zmenene, beze_zmeny, chybejici}}."""
    vysledek = {}
    for jmeno in [t for t in cenik.TABULKY if t in data]:
        zaznamy = data[jmeno]
        tab = cenik.TABULKY[jmeno]
        filtr = {"produkt": produkt} if jmeno == "parametr" and produkt else None
        aktualni = {tuple(r[k] for k in tab.klic): r for r in cenik.seznam(conn, tab, filtr=filtr)}
        nove, zmenene, beze = [], [], 0
        klice = set()
        for z in zaznamy:
            z = z_navrhu(tab, z)
            k = tuple(z[x] for x in tab.klic)
            klice.add(k)
            stary = aktualni.get(k)
            if tab is cenik.MATERIAL:                 # dodavatel jako při uložení (propojení s firmou podle názvu)
                z = dict(z)
                cenik.dodavatel_materialu(conn, z, stary, zapis=False)
            if stary is None:
                nove.append(z)
            else:
                d = cenik.rozdil(tab, stary, z)
                if d:
                    zmenene.append((z, d))
                else:
                    beze += 1
        chybejici = [r for k, r in aktualni.items() if k not in klice]
        vysledek[jmeno] = {"nove": nove, "zmenene": zmenene, "beze_zmeny": beze, "chybejici": chybejici}
    return vysledek


def proved(conn, autor, data, zdroj, poznamka):
    zmeny = []
    for jmeno, zaznamy in data.items():
        tab = cenik.TABULKY[jmeno]
        for z in zaznamy:
            z = z_navrhu(tab, z)
            zmeny.append(cenik.Zmena(tab, tuple(z[x] for x in tab.klic), z))
    return cenik.uloz(conn, autor, zmeny, zdroj=zdroj, poznamka=poznamka)
