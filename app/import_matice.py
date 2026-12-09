"""Import vyplněné kalkulační matice (Google Sheets → .xlsx) do poptávky.

Z listu Vstupy načte parametry se zdrojem (ručně v matici → technik, formulář, přílohy AI). Z listu Kalkulace
převezme ruční korekce technika: ručně zadané množství a cenu (sloupce F, J) a rozdíly proti automatice enginu
(název řádku, jiná položka ceníku, prořez, koeficient sekce). Z listu Nabídka převezme ručně přepsané texty.
Výsledek matice (cena, náklady po sekcích) uloží k porovnání.
"""
import io

from fastapi import HTTPException

from .engine import produkty

INTERNI_CISLA = {"montazniku", "najezd_km"}      # automatika matice – převzít spočtenou hodnotu (zdroj matice)


def _sesity(obsah):
    import openpyxl
    try:
        return (openpyxl.load_workbook(io.BytesIO(obsah)), openpyxl.load_workbook(io.BytesIO(obsah), data_only=True))
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Soubor se nepodařilo otevřít – nahrajte matici uloženou jako .xlsx.")


def _prazdne(v):
    return v is None or (isinstance(v, str) and not v.strip())


def _je_vzorec(v):
    return hasattr(v, "text") or (isinstance(v, str) and v.startswith("="))


def _text(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def nacti_vstupy(mv, PARAMETRY):
    """Vstupy!A:key, C použitá, D ručně, E formulář, H přílohy → {klíč: (hodnota, zdroj)}."""
    if "Vstupy" not in mv.sheetnames or "Kalkulace" not in mv.sheetnames:
        raise HTTPException(status_code=400, detail="Soubor nevypadá jako kalkulační matice (chybí list Vstupy / Kalkulace).")
    ws = mv["Vstupy"]
    vysledek = {}
    for r in range(5, 120):
        klic = ws.cell(r, 1).value
        if klic not in PARAMETRY:
            continue
        c, d, e, h = (ws.cell(r, i).value for i in (3, 4, 5, 8))
        par = PARAMETRY[klic]
        if not _prazdne(d):
            zdroj = "technik"
        elif klic in INTERNI_CISLA:
            zdroj = "matice"                   # matice dopočítala automaticky; v aplikaci prázdné = bez montáže/dopravy
        elif not _prazdne(e) and not (par.typ == "cislo" and e in (0, "0")):
            zdroj = "formular"
        elif not _prazdne(h):
            zdroj = "ai"
        elif par.typ == "anone" and c in (0, 1):
            zdroj = "formular"
        else:
            continue
        if _prazdne(c) or (par.typ == "cislo" and c == 0 and zdroj != "technik"):
            continue
        vysledek[klic] = (_text(c), zdroj)
    return vysledek


def korekce_z_matice(mf, mv, auto, puvodni_nazvy=()):
    """Porovná řádky Kalkulace s automatikou enginu (auto = výsledek bez korekcí)."""
    radky = {r["kod"]: r for r in auto["polozky"]}
    kf, kv = mf["Kalkulace"], mv["Kalkulace"]
    korekce, koeficienty, porovnani_sekce = {}, {}, {}
    for r in range(5, 160):
        kod = kv.cell(r, 1).value
        nazev = kv.cell(r, 3).value
        if isinstance(nazev, str) and nazev.startswith("Mezisoučet "):
            pismeno = nazev.split()[1]
            koef = kv.cell(r, 12).value
            if pismeno in auto["sekce"]:
                porovnani_sekce[pismeno] = {"naklad": kv.cell(r, 11).value, "cena": kv.cell(r, 13).value}
                if isinstance(koef, (int, float)) and abs(koef - auto["sekce"][pismeno]["koef_auto"]) > 1e-9:
                    koeficienty[pismeno] = float(koef)
            continue
        if kod not in radky:
            continue
        a = radky[kod]
        k = {}
        f, j = kv.cell(r, 6).value, kv.cell(r, 10).value
        if isinstance(f, (int, float)):
            k["mnozstvi"] = float(f)
        if isinstance(j, (int, float)):
            k["cena"] = float(j)
        if isinstance(nazev, str) and nazev.strip() and nazev.strip() not in (a["nazev_auto"], *puvodni_nazvy):
            k["nazev"] = nazev.strip()
        d_vzorec, d = kf.cell(r, 4).value, kv.cell(r, 4).value
        if d and not _je_vzorec(d_vzorec) and d != a["cenik_id"]:
            k["cenik_id"] = d
            g = kv.cell(r, 7).value
            if g:
                k["mj"] = g
        h = kv.cell(r, 8).value
        h = float(h) if isinstance(h, (int, float)) else 0.0
        if abs(h - a["prorez_auto"]) > 1e-9:
            k["prorez"] = h
        if k:
            korekce[kod] = k
    return korekce, koeficienty, porovnani_sekce


def nabidka_z_matice(mv, auto):
    ws = mv["Nabídka"]
    popisy = {r["cislo"]: r for r in auto["nabidka"]}
    podle_nazvu = {r.get("nazev_auto") or r["nazev"]: r["cislo"] for r in auto["nabidka"]}
    korekce, ceny = {}, {}
    for r in range(5, 30):
        cislo = ws.cell(r, 1).value
        nazev_m = ws.cell(r, 2).value
        if not isinstance(cislo, (int, float)):
            continue
        # číslování položek se mezi verzemi matice může lišit (carport v aplikaci má navíc vedlejší práce)
        cislo = podle_nazvu.get(str(nazev_m).strip(), int(cislo))
        if cislo not in popisy:
            continue
        ceny[str(cislo)] = ws.cell(r, 6).value
        k = {}
        nazev, popis = ws.cell(r, 2).value, ws.cell(r, 3).value
        if isinstance(popis, str) and popis.strip() != popisy[cislo]["popis_auto"]:
            k["popis"] = popis.strip()
        if isinstance(nazev, str) and nazev.strip() != popisy[cislo]["nazev"]:
            k["nazev"] = nazev.strip()
        if k:
            korekce[str(cislo)] = k
    celkem = next((ws.cell(r, 6).value for r in range(15, 30) if ws.cell(r, 2).value == "CELKEM BEZ DPH"), None)
    return korekce, ceny, celkem


def ciselniky_matice(obsah, mv, param, material, prace, produkt="krov"):
    """Kopie Parametrů, Ceníku a Pracnosti uložená v matici (stav v době výpočtu matice).

    Korekce a ručně upravené texty se hledají proti automatice spočtené s těmito hodnotami – jinak by se
    za „ruční“ považovalo všechno, co se liší jen kvůli novějšímu ceníku. Chybí-li list, použije se aktuální.
    """
    from .import_cenik import nacti_parametry
    if "Parametry" in mv.sheetnames:
        try:
            param = {p["klic"]: float(p["hodnota"]) if p["hodnota"] is not None else p["hodnota_text"]
                     for p in nacti_parametry(obsah, produkt)[0]["parametr"]}
        except HTTPException:
            pass
    if "Ceník" in mv.sheetnames:
        m = {}
        for r in mv["Ceník"].iter_rows(min_row=5, values_only=True):
            if r and r[0] and len(r) > 8 and isinstance(r[8], (int, float)):
                m[str(r[0])] = {"klic_volby": r[2], "mj": r[7], "cena_mj": float(r[8])}
        material = m or material
    if "Pracnost" in mv.sheetnames:
        pr = {}
        for r in mv["Pracnost"].iter_rows(min_row=5, values_only=True):
            if r and r[0] and str(r[0]).startswith("PR-") and r[1] and isinstance(r[3], (int, float)):
                pr.setdefault(r[1], float(r[3]))
        prace = pr or prace
    return param, material, prace


def nacti(obsah, nazev_souboru, param, material, prace, produkt="krov"):
    """Vrací (parametry {klíč: (hodnota, zdroj)}, korekce, koeficienty, nabidka_korekce, porovnani)."""
    definice, eng = produkty.definice(produkt), produkty.engine(produkt)
    mf, mv = _sesity(obsah)
    produkt_matice = ""
    if "Vstupy" in mv.sheetnames:
        ws = mv["Vstupy"]
        produkt_matice = next((str(ws.cell(r, 3).value or "").strip().lower() for r in range(5, 15)
                               if ws.cell(r, 1).value == "produkt"), "")
    ocekavany = {"krov": "krov", "pergola": "pergol", "carport": "carport"}[produkt]
    if produkt_matice and not produkt_matice.startswith(ocekavany):
        raise HTTPException(status_code=400, detail=f"Matice je pro produkt „{produkt_matice}“, poptávka je "
                                                    f"{produkt}.")
    pars = nacti_vstupy(mv, definice.PARAMETRY)
    vstupy = definice.na_vstupy({k: h for k, (h, _) in pars.items()})
    param, material, prace = ciselniky_matice(obsah, mv, param, material, prace, produkt)
    auto = eng.spocitej(vstupy, param, material, prace)
    puvodni = tuple(x for x in (getattr(eng, "A03_PUVODNI", None),) if x)
    korekce, koeficienty, sekce = korekce_z_matice(mf, mv, auto, puvodni)
    s_korekcemi = eng.spocitej(vstupy, param, material, prace, korekce=korekce, koeficienty=koeficienty)
    nab_korekce, ceny, celkem = nabidka_z_matice(mv, s_korekcemi)
    kv = mv["Kalkulace"]
    naklady = next((kv.cell(r, 13).value for r in range(90, 160)
                    if str(kv.cell(r, 3).value or "").startswith("Pořizovací náklady celkem")), None)
    porovnani = {"soubor": nazev_souboru, "cena": celkem, "naklady": naklady, "sekce": sekce, "nabidka": ceny}
    return pars, korekce, koeficienty, nab_korekce, porovnani
