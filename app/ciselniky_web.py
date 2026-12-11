"""Stránky číselníků: přehled, seznamy, detail s historií, úpravy, verze ceníku a import."""
import datetime as dt
from urllib.parse import urlencode
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse
from psycopg.types.json import Jsonb

from . import auth, cenik, db, import_cenik, prava

router = APIRouter(prefix="/cenik")

MODUL = {"material": "cenik", "prace": "cenik", "parametr": "parametry"}      # tabulka → modul práv
IMPORT = {"db": "cenik", "parametry": "parametry"}                            # druh importu → modul (zápis)
MAX_SOUBOR = 10 * 1024 * 1024
POPISKY_NAVIC = {"cena_mj": "Cena za MJ"}
KRATKE = {"cena_mj": "Kč / MJ", "mj": "MJ", "b2b_cena_mj": "B2B Kč / MJ", "hodnota": "Hodnota",
          "produkty": "Použití", "nazev": "Název"}
FILTRY = {"material": "kategorie", "prace": "skupina", "parametr": "produkt"}


def _stranka(request, sablona, u, **kontext):
    from .main import stranka
    return stranka(request, sablona, u, **kontext)


def _tab(jmeno):
    tab = cenik.TABULKY.get(jmeno)
    if tab is None:
        raise HTTPException(status_code=404, detail="Takový číselník neexistuje.")
    return tab


def odkaz_polozky(tab, p):
    return f"/cenik/{tab.jmeno}/polozka?" + urlencode([("k", p[k]) for k in tab.klic])


def muze_upravit(u, tab, akce="uprava"):
    return prava.smi(u, MODUL[tab.jmeno], akce)


def _cteni(u, tab):
    prava.over(u, MODUL[tab.jmeno], "cteni")


def _import(u, druh):
    if druh not in IMPORT:
        raise HTTPException(status_code=400, detail="Neznámý druh importu.")
    prava.over(u, IMPORT[druh], "zapis")


def vidi_b2b(u):
    return prava.zvlastni(u, "b2b")


def viditelna_pole(u, tab):
    return [p for p in tab.pole if not p.citlive or vidi_b2b(u)]


def popisek(tab, sloupec):
    return next((p.popis for p in tab.pole if p.nazev == sloupec), POPISKY_NAVIC.get(sloupec, sloupec))


def _klic(tab, k):
    if len(k) != len(tab.klic) or not all(k):
        raise HTTPException(status_code=400, detail="Chybí identifikace položky.")
    return tuple(k)


# --- přehled, verze

@router.get("")
def prehled(request: Request, zprava: str = "", u=Depends(auth.pravo("cenik", "cteni"))):
    with db.spojeni() as conn:
        pocty = {t: conn.execute(f"SELECT count(*) AS n FROM {t} WHERE do_verze IS NULL").fetchone()["n"]
                 for t in cenik.TABULKY}
        produkty = conn.execute("SELECT produkt, count(*) AS n FROM parametr WHERE do_verze IS NULL "
                                "GROUP BY produkt ORDER BY produkt").fetchall()
        verze = cenik.verze_seznam(conn, 15)
    return _stranka(request, "cenik_prehled.html", u, pocty=pocty, produkty=produkty, verze=verze,
                    muze_import_db=prava.smi(u, "cenik", "zapis"),
                    muze_import_par=prava.smi(u, "parametry", "zapis"), zprava=zprava)


@router.get("/verze/{cislo}")
def verze_detail(request: Request, cislo: int, u=Depends(auth.pravo("cenik", "cteni"))):
    with db.spojeni() as conn:
        v = conn.execute("SELECT * FROM cenik_verze WHERE cislo = %s", (cislo,)).fetchone()
        if v is None:
            raise HTTPException(status_code=404, detail="Verze ceníku neexistuje.")
        zmeny = cenik.zmeny_ve_verzi(conn, cislo)
    skryt = set() if vidi_b2b(u) else {p.nazev for t in cenik.TABULKY.values() for p in t.pole if p.citlive}
    return _stranka(request, "cenik_verze.html", u, v=v, zmeny=zmeny, skryt=skryt)


# --- import

@router.get("/import")
def import_formular(request: Request, u=Depends(auth.prihlaseny)):
    if not (prava.smi(u, "cenik", "zapis") or prava.smi(u, "parametry", "zapis")):
        prava.over(u, "cenik", "zapis")
    return _stranka(request, "cenik_import.html", u, muze_db=prava.smi(u, "cenik", "zapis"),
                    muze_par=prava.smi(u, "parametry", "zapis"))


@router.post("/import")
async def import_nahrat(soubor: UploadFile = File(...), druh: str = Form(...), produkt: str = Form("krov"),
                        u=Depends(auth.prihlaseny)):
    _import(u, druh)
    obsah = await soubor.read(MAX_SOUBOR + 1)
    if len(obsah) > MAX_SOUBOR:
        raise HTTPException(status_code=400, detail="Soubor je větší než 10 MB.")
    if druh == "db":
        data, varovani = import_cenik.nacti_db(obsah)
        produkt = None
    else:
        data, varovani = import_cenik.nacti_parametry(obsah, produkt)
        produkt = produkt.strip().lower()
    with db.spojeni() as conn:
        nid = conn.execute(
            "INSERT INTO import_navrh (autor, druh, soubor, data) VALUES (%s, %s, %s, %s) RETURNING id",
            (u["email"], druh, soubor.filename or "",
             Jsonb({"data": import_cenik.priprav_navrh(data), "varovani": varovani, "produkt": produkt}))
        ).fetchone()["id"]
    return RedirectResponse(f"/cenik/import/{nid}", status_code=303)


def _navrh(conn, nid, u):
    n = conn.execute("SELECT * FROM import_navrh WHERE id = %s", (nid,)).fetchone()
    if n is None:
        raise HTTPException(status_code=404, detail="Import nenalezen.")
    _import(u, n["druh"])
    return n


@router.get("/import/{nid}")
def import_nahled(request: Request, nid: str, u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        n = _navrh(conn, nid, u)
        nahled = import_cenik.nahled(conn, n["data"]["data"], n["data"].get("produkt"))
    return _stranka(request, "cenik_import_nahled.html", u, n=n, nahled=nahled, varovani=n["data"]["varovani"],
                    vidi_b2b=vidi_b2b(u))


@router.post("/import/{nid}/potvrdit")
def import_potvrdit(nid: str, poznamka: str = Form(""), u=Depends(auth.prihlaseny)):
    with db.spojeni() as conn:
        n = _navrh(conn, nid, u)
        if n["pouzito"]:
            raise HTTPException(status_code=409, detail=f"Tento import už byl uložen jako verze {n['pouzito']}.")
        zdroj = "import DB" if n["druh"] == "db" else "import parametrů"
        poznamka = poznamka.strip() or f"{zdroj}: {n['soubor']}"
        verze, _ = import_cenik.proved(conn, u["email"], n["data"]["data"], zdroj, poznamka)
        if verze is None:
            return RedirectResponse("/cenik?" + urlencode({"zprava": "Import neobsahoval žádné změny."}),
                                    status_code=303)
        conn.execute("UPDATE import_navrh SET pouzito = %s WHERE id = %s", (verze, nid))
    return RedirectResponse(f"/cenik/verze/{verze}", status_code=303)


# --- seznamy a položky (obecně pro material / prace / parametr)

@router.get("/{jmeno}")
def seznam(request: Request, jmeno: str, q: str = "", f: str = "", zprava: str = "", u=Depends(auth.prihlaseny)):
    tab = _tab(jmeno)
    _cteni(u, tab)
    filtr_sloupec = FILTRY[jmeno]
    with db.spojeni() as conn:
        polozky = cenik.seznam(conn, tab, q.strip(), {filtr_sloupec: f})
        volby = cenik.hodnoty_sloupce(conn, tab, filtr_sloupec)
    sloupce = [s for s in tab.sloupce_seznamu if vidi_b2b(u) or s not in ("b2b_cena_mj",)]
    return _stranka(request, "cenik_seznam.html", u, tab=tab, polozky=polozky, q=q, f=f, volby=volby,
                    filtr_popis=popisek(tab, filtr_sloupec), sloupce=sloupce,
                    popisky={s: KRATKE.get(s, popisek(tab, s)) for s in sloupce}, muze_upravit=muze_upravit(u, tab), zprava=zprava)


@router.get("/{jmeno}/novy")
def novy_formular(request: Request, jmeno: str, u=Depends(auth.prihlaseny)):
    tab = _tab(jmeno)
    if not muze_upravit(u, tab, "zapis"):
        raise HTTPException(status_code=403, detail="Položky tohoto číselníku nemůžete zakládat.")
    vychozi = {"mnozstvi_nj": Decimal(1), "kontrola_ceny": "ruční", "aktualizovano": dt.date.today()}
    return _stranka(request, "cenik_polozka.html", u, tab=tab, p=vychozi, novy=True, historie=[],
                    pole=viditelna_pole(u, tab), muze_upravit=True, k=[])


def _z_formulare(tab, form):
    return {p.nazev: form.get(p.nazev) for p in tab.pole}


@router.post("/{jmeno}/novy")
async def novy_ulozit(request: Request, jmeno: str, u=Depends(auth.prihlaseny)):
    tab = _tab(jmeno)
    if not muze_upravit(u, tab, "zapis"):
        raise HTTPException(status_code=403, detail="Položky tohoto číselníku nemůžete zakládat.")
    form = await request.form()
    z = cenik.normalizuj(tab, _z_formulare(tab, form))
    k = tuple(z[x] for x in tab.klic)
    with db.spojeni() as conn:
        if cenik.polozka(conn, tab, k):
            raise HTTPException(status_code=409, detail="Položka s tímto ID / klíčem už existuje.")
        cenik.uloz(conn, u["email"], [cenik.Zmena(tab, k, z)], poznamka=str(form.get("duvod", "")).strip())
    return RedirectResponse(f"/cenik/{jmeno}/polozka?" + urlencode([("k", x) for x in k]), status_code=303)


def _historie_s_rozdily(tab, radky):
    """Řádky historie (nejnovější první) doplněné o rozdíl proti předchozí verzi."""
    vysledek = []
    for i, r in enumerate(radky):
        predchozi = radky[i + 1] if i + 1 < len(radky) else None
        vysledek.append({"r": r, "rozdil": cenik.rozdil(tab, predchozi, r) if predchozi else None})
    return vysledek


@router.get("/{jmeno}/polozka")
def polozka(request: Request, jmeno: str, k: list[str] = Query(default=[]), zprava: str = "", u=Depends(auth.prihlaseny)):
    tab = _tab(jmeno)
    _cteni(u, tab)
    klic = _klic(tab, k)
    with db.spojeni() as conn:
        p = cenik.polozka(conn, tab, klic)
        hist = cenik.historie(conn, tab, klic)
    if p is None and not hist:
        raise HTTPException(status_code=404, detail="Položka nenalezena.")
    return _stranka(request, "cenik_polozka.html", u, tab=tab, p=p or hist[0], vyrazena=p is None, novy=False,
                    historie=_historie_s_rozdily(tab, hist), pole=viditelna_pole(u, tab),
                    muze_upravit=muze_upravit(u, tab) and p is not None, k=list(klic),
                    skryt=set() if vidi_b2b(u) else {x.nazev for x in tab.pole if x.citlive}, zprava=zprava)


@router.post("/{jmeno}/polozka")
async def polozka_ulozit(request: Request, jmeno: str, u=Depends(auth.prihlaseny)):
    tab = _tab(jmeno)
    if not muze_upravit(u, tab):
        raise HTTPException(status_code=403, detail="Položky tohoto číselníku nemůžete upravovat.")
    form = await request.form()
    klic = _klic(tab, form.getlist("k"))
    with db.spojeni() as conn:
        stary = cenik.polozka(conn, tab, klic)
        if stary is None:
            raise HTTPException(status_code=404, detail="Položka nenalezena nebo je vyřazená.")
        surove = _z_formulare(tab, form)
        for i, sloupec in enumerate(tab.klic):          # identifikace položky se úpravou nemění
            surove[sloupec] = klic[i]
        z = cenik.normalizuj(tab, surove)
        if tab is cenik.MATERIAL and (z["cena_nj"] != stary["cena_nj"] or z["mnozstvi_nj"] != stary["mnozstvi_nj"]) \
                and z["aktualizovano"] == stary["aktualizovano"]:
            z["aktualizovano"] = dt.date.today()
        verze, _ = cenik.uloz(conn, u["email"], [cenik.Zmena(tab, klic, z)],
                              poznamka=str(form.get("duvod", "")).strip())
    zprava = f"Uloženo jako verze {verze}" if verze else "Beze změny"
    return RedirectResponse(f"/cenik/{jmeno}/polozka?" + urlencode([("k", x) for x in klic] + [("zprava", zprava)]),
                            status_code=303)


@router.post("/{jmeno}/vyradit")
async def polozka_vyradit(request: Request, jmeno: str, u=Depends(auth.prihlaseny)):
    tab = _tab(jmeno)
    if not muze_upravit(u, tab, "mazani"):
        raise HTTPException(status_code=403, detail="Položky tohoto číselníku nemůžete vyřazovat.")
    form = await request.form()
    klic = _klic(tab, form.getlist("k"))
    with db.spojeni() as conn:
        verze, _ = cenik.uloz(conn, u["email"], [cenik.Zmena(tab, klic, None)],
                              poznamka=str(form.get("duvod", "")).strip() or "vyřazení položky")
    return RedirectResponse(f"/cenik/{jmeno}?" + urlencode({"zprava": f"Položka vyřazena (verze {verze})"}),
                            status_code=303)
