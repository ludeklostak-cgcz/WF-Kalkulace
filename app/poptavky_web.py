"""Stránky zákazníků a poptávek."""
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import auth, db, prava
from . import poptavky as pp

from . import vlastnik  # noqa: E402

router = APIRouter()

def _stranka(request, sablona, u, **kontext):
    """muze_pracovat = úprava poptávek a zákazníků (podle stránky), muze_zapis = nová poptávka / zákazník,
    muze_mazat = koš (práva modulu poptávky; Správa → Role a práva)."""
    from .main import stranka
    modul = "zakaznici" if sablona.startswith("zakaznik") else "poptavky"
    kontext.setdefault("muze_pracovat", prava.smi(u, modul, "uprava"))
    return stranka(request, sablona, u, muze_zapis=prava.smi(u, modul, "zapis"),
                   muze_mazat=prava.smi(u, "poptavky", "mazani"), **kontext)


def _over_poptavky(conn, u, cisla, akce):
    """Hromadné a složkové akce: právo na akci a při rozsahu „jen moje“ vlastnictví každé poptávky."""
    prava.over(u, "poptavky", akce)
    if prava.rozsah(u, "poptavky", akce) == "moje":
        for c in cisla:
            p = conn.execute("SELECT obchodnik, technik, vytvoril FROM poptavka WHERE cislo = %s", (c,)).fetchone()
            if p is not None and not prava.je_moje(u, p):
                raise HTTPException(status_code=403, detail=f"Poptávka {c} nepatří vám.")


def _zpet(url, **param):
    param = {k: v for k, v in param.items() if v}
    return RedirectResponse(url + (("&" if "?" in url else "?") + urlencode(param) if param else ""), status_code=303)


# --- zákazníci

@router.get("/zakaznici")
def zakaznici(q: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    """Seznam zákazníků je od v0.31 seznam firem se vztahem Zákazník."""
    return RedirectResponse("/firmy?vztah=zakaznik" + (f"&q={quote(q)}" if q else ""), status_code=303)


@router.get("/zakaznici/ares")
def zakaznici_ares(ico: str, u=Depends(auth.pravo("zakaznici", "zapis"))):
    try:
        return pp.ares(ico)
    except ValueError as e:
        return JSONResponse({"detail": str(e)}, status_code=400)


def _novy_kontext(conn, u, vybrane):
    from . import kategorie
    return {"vztahy": kategorie.hodnoty(conn, "vztah_firmy"), "vybrane_vztahy": vybrane,
            "muze_ciselnik": kategorie.muze_pridat(u, "vztah_firmy")}


@router.get("/zakaznici/novy")
def zakaznik_novy(request: Request, pak: str = "", vztah: str = "", u=Depends(auth.pravo("zakaznici", "zapis"))):
    from . import firmy
    with db.spojeni() as conn:
        vid = firmy.kod_hodnoty(conn, "vztah_firmy", vztah or "zakaznik") or firmy.kod_hodnoty(conn, "vztah_firmy", "zakaznik")
        ctx = _novy_kontext(conn, u, {vid})
    return _stranka(request, "zakaznik_novy.html", u, z={"typ": "firma" if vztah and vztah != "zakaznik" else "osoba"},
                    pak=pak, duplicity=[], **ctx)


@router.post("/zakaznici/novy")
async def zakaznik_novy_ulozit(request: Request, u=Depends(auth.pravo("zakaznici", "zapis"))):
    form = await request.form()
    d = pp.zakaznik_data(form)
    pak = str(form.get("pak", ""))
    vztahy = [int(x) for x in form.getlist("vztah") if str(x).isdigit()] or ["zakaznik"]
    with db.spojeni() as conn:
        z, dup = pp.zakaznik_zaloz(conn, u["email"], d, prestoze_email=form.get("prestoze") == "1", vztahy=vztahy)
        ctx = _novy_kontext(conn, u, set(v for v in vztahy if isinstance(v, int)))
    if z is None:                                       # shoda e-mailu → ukázat a nechat rozhodnout
        return _stranka(request, "zakaznik_novy.html", u, z=d, pak=pak, duplicity=dup, **ctx)
    if pak == "poptavka":
        return _zpet("/poptavky/nova", zakaznik=z["id"])
    return _zpet(f"/zakaznici/{z['id']}", zprava="Firma založena")


@router.get("/zakaznici/{zid}")
def zakaznik_karta(zid: int, zprava: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    """Karta zákazníka je od v0.31 karta firmy (/firmy/{id})."""
    return RedirectResponse(f"/firmy/{zid}" + (f"?zprava={quote(zprava)}" if zprava else ""), status_code=303)


@router.post("/zakaznici/{zid}")
async def zakaznik_ulozit(request: Request, zid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        pp.zakaznik_uprav(conn, u["email"], zid, pp.zakaznik_data(form))
    return _zpet(f"/zakaznici/{zid}", zprava="Uloženo")


@router.post("/zakaznici/{zid}/kontakt")
async def kontakt_ulozit(request: Request, zid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    form = await request.form()
    kid = form.get("kid")
    with db.spojeni() as conn:
        pp.kontakt_uloz(conn, u["email"], zid, pp.kontakt_data(form), int(kid) if kid else None)
    return _zpet(f"/zakaznici/{zid}", zprava="Kontaktní osoba uložena")


@router.post("/zakaznici/{zid}/kontakt/{kid}/smazat")
def kontakt_smazat(zid: int, kid: int, u=Depends(auth.pravo("zakaznici", "mazani"))):
    with db.spojeni() as conn:
        pp.kontakt_smaz(conn, u["email"], zid, kid)
    return _zpet(f"/zakaznici/{zid}", zprava="Kontaktní osoba odebrána")


# --- poptávky

@router.get("/poptavky")
def poptavky(request: Request, q: str = "", stav: str = "otevrene", produkt: str = "", moje: str = "",
             slozka: str = "", zprava: str = "", u=Depends(auth.pravo("poptavky", "cteni"))):
    if slozka == "kos" and not prava.smi(u, "poptavky", "mazani"):
        slozka = ""
    if slozka in ("archiv", "kos") and stav == "otevrene":
        stav = ""                                       # v archivu a koši ukázat všechny stavy
    with db.spojeni() as conn:
        seznam = pp.poptavky_seznam(conn, q, stav, produkt, u["email"] if moje else "", slozka=slozka,
                                    vlastnik=prava.jen_moje(u, "poptavky"))
        pocty = pp.pocty_slozek(conn)
        obchodnici = vlastnik.lide_s_pravem(conn, "poptavky")
        technici = vlastnik.lide_s_pravem(conn, "kalkulace")
    from .kalkulace import STAVY as STAVY_K
    return _stranka(request, "poptavky.html", u, seznam=seznam, q=q, stav=stav, produkt=produkt, moje=moje,
                    slozka=slozka, pocty=pocty, SLOZKY=pp.SLOZKY, STAVY_K=STAVY_K, zprava=zprava,
                    obchodnici=obchodnici, technici=technici)


@router.post("/poptavky/hromadne")
async def poptavky_hromadne(request: Request, u=Depends(auth.prihlaseny)):
    """Hromadné akce v seznamu: archivovat / obnovit, stav, obchodník, technik; koš jen administrátor."""
    form = await request.form()
    cisla = [str(c) for c in form.getlist("cisla") if c]
    akce, hodnota = str(form.get("akce", "")), str(form.get("hodnota", ""))
    slozka = str(form.get("slozka", ""))
    if not cisla:
        return _zpet("/poptavky" + (f"?slozka={slozka}" if slozka else ""), zprava="Nevybrali jste žádnou poptávku")
    funkce = {"archivovat": lambda c, k: pp.archivuj(c, u["email"], k),
              "obnovit": lambda c, k: pp.obnov_z_archivu(c, u["email"], k),
              "smazat": lambda c, k: pp.smaz(c, u["email"], k),
              "obnovit_kos": lambda c, k: pp.obnov_z_kose(c, u["email"], k),
              "stav": lambda c, k: pp.poptavka_stav(c, u["email"], k, hodnota, "hromadná změna"),
              "obchodnik": lambda c, k: pp.prirad(c, u["email"], k, "obchodnik", hodnota),
              "technik": lambda c, k: pp.prirad(c, u["email"], k, "technik", hodnota)}
    if akce == "trvale":                                   # trvalé smazání z koše (jen admin)
        from . import kos
        with db.spojeni() as conn:
            ids = [r["id"] for r in conn.execute("SELECT id FROM poptavka WHERE cislo = ANY(%s)", (cisla,)).fetchall()]
            vysl = kos.vysypat(conn, u, "poptavka", ids or [0])
        return _zpet("/poptavky?slozka=kos", zprava=kos.zprava(*vysl))
    if akce not in funkce or (akce == "stav" and hodnota not in pp.STAVY):
        raise HTTPException(status_code=400, detail="Neznámá hromadná akce.")
    if akce in ("obchodnik", "technik") and not vlastnik.muze_menit(u, "poptavka"):
        raise HTTPException(status_code=403, detail="Přidělovat poptávky může jen ten, kdo smí upravovat všechny poptávky.")
    with db.spojeni() as conn:
        _over_poptavky(conn, u, cisla, "mazani" if akce in ("smazat", "obnovit_kos") else "uprava")
        zmeneno = sum(1 for c in cisla if funkce[akce](conn, c))
    popis = {"archivovat": "přesunuto do archivu", "obnovit": "obnoveno z archivu", "smazat": "přesunuto do koše",
             "obnovit_kos": "obnoveno z koše", "stav": "změněn stav", "obchodnik": "přiřazen obchodník",
             "technik": "přiřazen technik"}[akce]
    return _zpet("/poptavky" + (f"?slozka={slozka}" if slozka else ""), zprava=f"{popis}: {zmeneno} z {len(cisla)}")


@router.post("/poptavky/{cislo}/slozka")
def poptavka_slozka(cislo: str, akce: str = Form(...), u=Depends(auth.prihlaseny)):
    """Jednotlivá poptávka: archivovat / obnovit / smazat / obnovit z koše (tlačítka na detailu)."""
    akce_f = {"archivovat": pp.archivuj, "obnovit": pp.obnov_z_archivu, "smazat": pp.smaz,
              "obnovit_kos": pp.obnov_z_kose}.get(akce)
    if akce_f is None:
        raise HTTPException(status_code=400, detail="Neznámá akce.")
    with db.spojeni() as conn:
        _over_poptavky(conn, u, [cislo], "mazani" if akce in ("smazat", "obnovit_kos") else "uprava")
        akce_f(conn, u["email"], cislo)
    zprava = {"archivovat": "Poptávka je v archivu", "obnovit": "Poptávka obnovena z archivu",
              "smazat": "Poptávka přesunuta do koše", "obnovit_kos": "Poptávka obnovena z koše"}[akce]
    if akce == "smazat":
        return _zpet("/poptavky", zprava=zprava)
    return _zpet(f"/poptavky/{cislo}", zprava=zprava)


@router.get("/poptavky/nova")
def poptavka_nova(request: Request, zakaznik: int | None = None, q: str = "", novy: str = "", zprava: str = "",
                  u=Depends(auth.pravo("poptavky", "zapis"))):
    with db.spojeni() as conn:
        if zakaznik is None:
            nalezeni = pp.zakaznici_hledej(conn, q, limit=30) if q else []
            return _stranka(request, "poptavka_vyber.html", u, q=q, nalezeni=nalezeni)
        z = pp.zakaznik(conn, zakaznik)
        kontakty = pp.kontakty(conn, zakaznik)
        obchodnici = vlastnik.lide_s_pravem(conn, "poptavky")
        technici = vlastnik.lide_s_pravem(conn, "kalkulace")
    vychozi = {"obchodnik": u["email"] if "obchodnik" in u["role"] else None,
               "technik": u["email"] if "technik" in u["role"] else None, "zdroj": "email"}
    return _stranka(request, "poptavka_nova.html", u, z=z, kontakty=kontakty, p=vychozi,
                    obchodnici=obchodnici, technici=technici, novy=bool(novy), zprava=zprava,
                    doplnit=bool(novy) or pp.zakaznik_neuplny(z), z_form=_z_formular(z))


def _z_formular(z):
    """Údaje zákazníka do formuláře; zástupný název (e-mail, „doplňte“) se vyprázdní, ať ho uživatel vyplní."""
    z = dict(z)
    if pp.NAZEV_DOPLNIT in (z["nazev"] or "") or (z["email"] and z["nazev"] == z["email"]):
        z["nazev"] = ""
    return z


@router.post("/poptavky/nova/zakaznik")
def poptavka_nova_zakaznik(request: Request, klic: str = Form(""), u=Depends(auth.pravo("poptavky", "zapis"))):
    """Krok 1 nové poptávky: zákazník podle IČO nebo e-mailu (nenalezený se založí automaticky)."""
    from urllib.parse import urlencode
    with db.spojeni() as conn:
        z, novy, kandidati, zprava = pp.zakaznik_podle_klice(conn, u["email"], klic)
    if z is None:
        return _stranka(request, "poptavka_vyber.html", u, q="", nalezeni=kandidati, klic=klic, zprava=zprava)
    return RedirectResponse("/poptavky/nova?" + urlencode({"zakaznik": z["id"], "novy": "1" if novy else "",
                                                           "zprava": zprava}), status_code=303)


@router.post("/poptavky/nova")
async def poptavka_nova_ulozit(request: Request, u=Depends(auth.pravo("poptavky", "zapis"))):
    form = await request.form()
    try:
        zid = int(form.get("zakaznik_id", ""))
    except ValueError:
        raise HTTPException(status_code=400, detail="Chybí zákazník.")
    with db.spojeni() as conn:
        data = dict(form)
        if form.get("doplnit_zakaznika"):                   # doplnění údajů (automaticky) založeného zákazníka
            d = pp.zakaznik_data(form)
            if pp.NAZEV_DOPLNIT in d["nazev"] or (d["email"] and d["nazev"] == d["email"]):
                raise HTTPException(status_code=400, detail="Doplňte jméno zákazníka (Příjmení Jméno) nebo název firmy.")
            pp.zakaznik_uprav(conn, u["email"], zid, d)
            if pp._text(form.get("kontakt_jmeno")):
                data["kontakt_id"] = str(pp.kontakt_uloz(conn, u["email"], zid, pp.kontakt_data(
                    {"jmeno": form.get("kontakt_jmeno"), "email": form.get("kontakt_email") or None,
                     "telefon": form.get("kontakt_telefon") or ""})))
        p = pp.poptavka_zaloz(conn, u["email"], zid, pp.poptavka_data(conn, data, zid))
    return _zpet(f"/poptavky/{p['cislo']}", zprava=f"Poptávka {p['cislo']} založena")


@router.get("/poptavky/{cislo}")
def poptavka_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("poptavky", "cteni"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if p["smazano"] and not prava.smi(u, "poptavky", "mazani"):
            raise HTTPException(status_code=404, detail="Poptávka nenalezena.")
        z = pp.zakaznik(conn, p["zakaznik_id"])
        kontakty = pp.kontakty(conn, z["id"])
        historie = pp.historie(conn, p["id"])
        obchodnici = vlastnik.lide_s_pravem(conn, "poptavky")
        technici = vlastnik.lide_s_pravem(conn, "kalkulace")
        kalk_muze_vlastnika = vlastnik.muze_menit(u, "poptavka")
        jmena = {r["email"]: r["jmeno"] for r in conn.execute(
            "SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel")}
        from . import kalkulace_web
        kalk = kalkulace_web.kontext_poptavky(conn, p)
        from .chat_web import kontext_chatu
        kalk.update(kontext_chatu(conn, u, p))
        from . import prilohy
        kalk.update(prilohy_seznam=prilohy.seznam(conn, p["id"]), DRUHY_PRILOH=prilohy.DRUHY,
                    ZDROJE_PRILOH=prilohy.ZDROJE, PRO_CLAUDE=prilohy.PRO_CLAUDE, velikost_text=prilohy.velikost_text)
        kalk["zakazka"] = conn.execute("SELECT cislo, stav FROM zakazka WHERE poptavka_id = %s", (p["id"],)).fetchone()
        from . import statika
        kalk["statika_posudek"] = statika.posudek(conn, p["id"])
        kalk["statika_zapnuto"] = statika.zapnuto()
        kalk["statika_url"] = statika.url()
        from . import aktivity
        kalk["aktivity"] = aktivity.seznam(conn, stav="", poptavka_id=p["id"], vlastnik=prava.jen_moje(u, "aktivity"),
                                           limit=100) if prava.smi(u, "aktivity", "cteni") else None
    return _stranka(request, "poptavka.html", u, p=p, z=z, kontakty=kontakty, historie=historie, zprava=zprava,
                    obchodnici=obchodnici, technici=technici, jmena=jmena, muze_vlastnika=kalk_muze_vlastnika, **kalk)


@router.post("/poptavky/{cislo}")
async def poptavka_ulozit(request: Request, cislo: str, u=Depends(auth.pravo("poptavky", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        d = pp.poptavka_data(conn, form, p["zakaznik_id"])
        if not vlastnik.muze_menit(u, "poptavka"):        # přidělení mění jen ten, kdo smí upravovat všechny poptávky
            d["obchodnik"], d["technik"] = p["obchodnik"], p["technik"]
        d["obchodnik"] = d["obchodnik"] or p["obchodnik"]   # vlastník nesmí zůstat prázdný
        zmena = pp.poptavka_uprav(conn, u["email"], cislo, d)
    zprava = "Uloženo" if zmena else "Beze změny"
    from . import mapy
    if zmena and d["misto"] and d["misto"] != p["misto"] and mapy.zapnuto():    # nové místo → nová vzdálenost
        try:
            with db.spojeni() as conn:
                v = mapy.doplnit(conn, u["email"], pp.poptavka(conn, cislo))
            if v:
                zprava += f" · vzdálenost {str(v['km']).replace('.', ',')} km z {v['provozovna']}"
        except Exception as e:  # noqa: BLE001
            zprava += f" · vzdálenost se nepodařilo spočítat ({e})"
    return _zpet(f"/poptavky/{cislo}", zprava=zprava)


@router.post("/poptavky/{cislo}/stav")
def poptavka_stav(cislo: str, stav: str = Form(...), poznamka: str = Form(""), u=Depends(auth.pravo("poptavky", "uprava"))):
    with db.spojeni() as conn:
        pp.poptavka_stav(conn, u["email"], cislo, stav, poznamka)
    return _zpet(f"/poptavky/{cislo}", zprava=f"Stav: {pp.STAVY[stav]}")


@router.post("/poptavky/{cislo}/poznamka")
def poptavka_poznamka(cislo: str, text: str = Form(...), u=Depends(auth.pravo("poptavky", "uprava"))):
    with db.spojeni() as conn:
        pp.poptavka_poznamka(conn, u["email"], cislo, text)
    return _zpet(f"/poptavky/{cislo}")
