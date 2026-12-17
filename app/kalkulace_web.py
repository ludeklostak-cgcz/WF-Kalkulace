"""Stránky parametrů poptávky a kalkulací."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse

from . import auth, cenik, db, import_matice, prava
from . import kalkulace as kk
from . import poptavky as pp
from .engine import produkty

router = APIRouter()



def _over_kalkulaci(u, cislo, akce="cteni"):
    """Zvláštní práva (tisk, schválení, korekce…) + čtení kalkulace včetně rozsahu „jen moje“."""
    prava.over(u, "kalkulace", akce)
    if prava.rozsah(u, "kalkulace", akce) == "moje":
        with db.spojeni() as conn:
            p = pp.poptavka(conn, cislo)
        if not prava.je_moje(u, p):
            raise HTTPException(status_code=403, detail="Tato poptávka nepatří vám.")
MAX_SOUBOR = 15 * 1024 * 1024


def _zpet(cislo, verze=None, zprava="", kotva="kalkulace"):
    from urllib.parse import urlencode
    url = f"/poptavky/{cislo}" + (f"/kalkulace/{verze}" if verze else "")
    return RedirectResponse(url + ("?" + urlencode({"zprava": zprava}) if zprava else "")
                            + ("" if verze else f"#{kotva}"), status_code=303)


def _hodnoty_z_formulare(form, pole):
    hodnoty = {}
    for klic, par in pole.items():
        if par.typ == "anone":
            hodnoty[klic] = "1" if form.get(klic) == "1" else ("0" if form.get(f"{klic}__zobrazeno") else "")
        else:
            v = str(form.get(klic, "")).strip()
            if v and par.typ == "cislo":
                cenik.precti_cislo(v, par.popis)          # kontrola čísla
                v = v.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
            hodnoty[klic] = v
    return hodnoty


def _cislo_nebo_prazdno(text, popis):
    v = cenik.precti_cislo(text, popis)
    return None if v is None else float(v)


# --- parametry

@router.post("/poptavky/{cislo}/parametry")
async def parametry_ulozit(request: Request, cislo: str, u=Depends(auth.pravo("kalkulace", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        hodnoty = _hodnoty_z_formulare(form, produkty.definice(p["produkt"]).PARAMETRY)
        zmeny = kk.uloz_parametry(conn, u["email"], p, hodnoty, "technik")
    return _zpet(cislo, zprava=f"Uloženo {len(zmeny)} změn parametrů" if zmeny else "Parametry beze změny")


@router.post("/poptavky/{cislo}/vzdalenost")
def vzdalenost_spocitat(cislo: str, u=Depends(auth.pravo("kalkulace", "uprava"))):
    from . import mapy
    if not mapy.zapnuto():
        raise HTTPException(status_code=503, detail="Výpočet vzdálenosti není nastavený (chybí klíč Google Maps).")
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if not p["misto"]:
            raise HTTPException(status_code=400, detail="Vyplňte místo realizace (adresu nebo PSČ a obec).")
        try:
            v = mapy.doplnit(conn, u["email"], p)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"Vzdálenost se nepodařilo spočítat: {e}")
    if not v:
        return _zpet(cislo, zprava="Místo se na mapě nenašlo – upřesněte adresu")
    return _zpet(cislo, zprava=f"Vzdálenost {str(v['km']).replace('.', ',')} km z provozovny {v['provozovna']}")


# --- další části střechy

@router.post("/poptavky/{cislo}/casti")
def cast_pridat(cislo: str, nazev: str = Form(""), u=Depends(auth.pravo("kalkulace", "uprava"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if not produkty.definice(p["produkt"]).CASTI or p["produkt"] not in kk.ENGINY:
            raise HTTPException(status_code=400, detail="Části střechy jsou jen u krovů.")
        n = kk.pridej_cast(conn, u["email"], p, nazev.strip())
    return _zpet(cislo, zprava=f"Přidána část střechy č. {n} – vyplňte rozměry", kotva=f"cast-{n}")


@router.post("/poptavky/{cislo}/casti/{n}")
async def cast_ulozit(request: Request, cislo: str, n: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    if n <= 1:
        raise HTTPException(status_code=400, detail="Hlavní střecha se ukládá ve formuláři parametrů.")
    form = await request.form()
    hodnoty = _hodnoty_z_formulare(form, kk.POLE_CASTI)
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if not kk.parametry(conn, p["id"], n):
            raise HTTPException(status_code=404, detail="Část střechy nenalezena.")
        if not hodnoty.get("nazev_casti"):
            hodnoty["nazev_casti"] = f"Část {n}"
        zmeny = kk.uloz_parametry(conn, u["email"], p, hodnoty, "technik", cast=n)
    return _zpet(cislo, zprava=f"Část střechy uložena ({len(zmeny)} změn)" if zmeny else "Část beze změny",
                 kotva=f"cast-{n}")


@router.post("/poptavky/{cislo}/casti/{n}/smazat")
def cast_smazat(cislo: str, n: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        kk.smaz_cast(conn, u["email"], p, n)
    return _zpet(cislo, zprava="Část střechy smazána", kotva="casti")


@router.post("/poptavky/{cislo}/matice")
async def matice_import(cislo: str, soubor: UploadFile = File(...), u=Depends(auth.pravo("kalkulace", "zapis"))):
    obsah = await soubor.read(MAX_SOUBOR + 1)
    if len(obsah) > MAX_SOUBOR:
        raise HTTPException(status_code=400, detail="Soubor je větší než 15 MB.")
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if p["produkt"] not in kk.ENGINY:
            raise HTTPException(status_code=400, detail="Pro tento produkt zatím kalkulace v aplikaci není.")
        param, material, prace, _ = kk.ciselniky(conn, p["produkt"])
        pars, korekce, koef, nab, porovnani = import_matice.nacti(obsah, soubor.filename or "", param, material, prace,
                                                                  p["produkt"])
        kk.uloz_parametry(conn, u["email"], p, {k: h for k, (h, _) in pars.items()},
                          {k: z for k, (_, z) in pars.items()}, popis_zdroje=f"import matice {soubor.filename}")
        k = kk.zaloz_verzi(conn, u["email"], pp.poptavka(conn, cislo), korekce, koef, nab, porovnani,
                           poznamka=f"import z matice {soubor.filename}")
    return _zpet(cislo, k["verze"], f"Načteno {len(pars)} parametrů a {len(korekce)} ručních korekcí z matice")


# --- kalkulace

@router.post("/poptavky/{cislo}/kalkulace")
def kalkulace_nova(cislo: str, u=Depends(auth.pravo("kalkulace", "zapis"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        posledni = conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s ORDER BY verze DESC LIMIT 1",
                                (p["id"],)).fetchone()
        k = kk.nova_verze(conn, u["email"], p, posledni) if posledni else kk.zaloz_verzi(conn, u["email"], p)
    return _zpet(cislo, k["verze"], "Kalkulace spočítána")


@router.get("/poptavky/{cislo}/kalkulace/{verze}")
def kalkulace_detail(request: Request, cislo: str, verze: int, zprava: str = "", u=Depends(auth.pravo("kalkulace", "cteni"))):
    from .main import stranka
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        z = pp.zakaznik(conn, p["zakaznik_id"])
        k = kk.kalkulace(conn, p, verze)
        verze_vse = kk.seznam(conn, p["id"])
        jmena = {r["email"]: r["jmeno"] for r in conn.execute(
            "SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel")}
        texty = {**_vychozi_texty(conn, p["produkt"]), **(k["nabidka_texty"] or {})}
        from .chat_web import kontext_chatu
        chat_k = kontext_chatu(conn, u, p, verze)
        from . import nabidka_texty, nabidky as nb
        nabidka_w = nb.posledni_k_verzi(conn, k["id"])
        ma_sablonu = p["produkt"] in nabidka_texty.GENERATORY and bool(nb.sablona(conn, p["produkt"]))
        upravitelna = k["stav"] in kk.UPRAVITELNE
        zmenene = _popisy_parametru(p["produkt"], kk.parametry_zmeneny(conn, p, k)) if upravitelna else []
        from . import prohra
        jine_obchody = prohra.ma_jine_obchody(conn, p["zakaznik_id"], p["id"])
    v = k["vysledek"]
    return stranka(request, "kalkulace.html", u, p=p, z=z, k=k, v=v, verze_vse=verze_vse, jmena=jmena, zprava=zprava,
                   jine_obchody=jine_obchody,
                   **chat_k, veliciny=produkty.veliciny(p["produkt"]),
                   poradi_sekci=produkty.poradi_sekci(p["produkt"]),
                   texty=texty, nabidka_w=nabidka_w, ma_sablonu=ma_sablonu, zmenene_parametry=zmenene,
                   STAVY_K=kk.STAVY, upravitelna=upravitelna,
                   muze_pracovat=prava.smi(u, "kalkulace", "uprava") and upravitelna,
                   muze_korigovat=prava.zvlastni(u, "korekce_kalkulace") and upravitelna,
                   muze_schvalit=prava.zvlastni(u, "schvaleni_kalkulace") and upravitelna,
                   muze_novou=prava.smi(u, "kalkulace", "zapis"),
                   muze_zamitnout=prava.smi(u, "kalkulace", "uprava"),
                   muze_odeslat=prava.zvlastni(u, "odeslani_nabidky"), muze_tisk=prava.zvlastni(u, "tisk"),
                   vidi_ceny=prava.zvlastni(u, "ceny"))


def _popisy_parametru(produkt, klice):
    par = produkty.definice(produkt).PARAMETRY
    return [("části střechy" if x == "casti" else par[x].popis) for x in klice if x == "casti" or x in par]


def _korekce_z_formulare(form, k):
    radky = {r["kod"]: r for r in k["vysledek"]["polozky"]}
    korekce = {}
    for kod, r in radky.items():
        puvodni = dict(k["korekce"].get(kod, {}))
        if not any(f"{pfx}_{kod}" in form for pfx in ("m", "c", "p", "n", "d", "x", "z")):
            if puvodni:                                # řádek ve formuláři není → korekce beze změny
                korekce[kod] = puvodni
            continue
        if form.get(f"x_{kod}") == "1":
            continue
        nova = {key: puvodni[key] for key in ("cenik_id", "mj") if key in puvodni}
        m = _cislo_nebo_prazdno(form.get(f"m_{kod}"), f"{kod} množství")
        c = _cislo_nebo_prazdno(form.get(f"c_{kod}"), f"{kod} cena")
        pr = _cislo_nebo_prazdno(form.get(f"p_{kod}"), f"{kod} prořez")
        nazev = str(form.get(f"n_{kod}", "")).strip()
        duvod = str(form.get(f"d_{kod}", "")).strip()
        if m is not None:
            nova["mnozstvi"] = m
        if c is not None:
            nova["cena"] = c
        if pr is not None and abs(pr / 100 - r["prorez_auto"]) > 1e-9:
            nova["prorez"] = pr / 100
        if nazev and nazev != r["nazev_auto"]:
            nova["nazev"] = nazev
        zahrnout = form.get(f"z_{kod}")
        if zahrnout == "0" or (zahrnout is None and puvodni.get("vypnuto")):
            nova["vypnuto"] = True
        if nova and duvod:
            nova["duvod"] = duvod
        if nova:
            korekce[kod] = nova
    koeficienty = {}
    for pismeno, s in k["vysledek"]["sekce"].items():
        if f"koef_{pismeno}" not in form:
            if pismeno in k["koeficienty"]:
                koeficienty[pismeno] = k["koeficienty"][pismeno]
            continue
        hodnota = _cislo_nebo_prazdno(form.get(f"koef_{pismeno}"), f"koeficient {pismeno}")
        if hodnota is not None and abs(hodnota - s["koef_auto"]) > 1e-9:
            koeficienty[pismeno] = hodnota
    return korekce, koeficienty


@router.post("/poptavky/{cislo}/kalkulace/{verze}/korekce")
async def kalkulace_korekce(request: Request, cislo: str, verze: int, u=Depends(auth.zvlastni("korekce_kalkulace"))):
    _over_kalkulaci(u, cislo)
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        korekce, koeficienty = _korekce_z_formulare(form, k)
        v = kk.prepocitej(conn, u["email"], p, k, korekce, koeficienty, duvod=str(form.get("duvod", "")))
    return _zpet(cislo, verze, f"Přepočteno: {round(v['vystup']['cena_bez_dph']):,} Kč bez DPH".replace(",", " "))


@router.post("/poptavky/{cislo}/kalkulace/{verze}/volne")
async def kalkulace_volne(request: Request, cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    """Vlastní položky kalkulace (mimo matici) – uloží celý seznam a přepočítá."""
    from .volne_polozky import z_formulare
    form = await request.form()
    volne, chyby = z_formulare(form)
    if chyby:
        raise HTTPException(status_code=400, detail="Vlastní položky: " + "; ".join(chyby))
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        kk.prepocitej(conn, u["email"], p, k, volne=volne, duvod="vlastní položky")
    return _zpet(cislo, verze, f"Vlastní položky uloženy ({len(volne)})")


@router.post("/poptavky/{cislo}/kalkulace/{verze}/nabidka")
async def kalkulace_nabidka(request: Request, cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        nab = {}
        for r in k["vysledek"]["nabidka"]:
            if r.get("volna"):
                continue
            c = r["cislo"]
            puvodni_nazev = r.get("nazev_auto") or next(
                n for (cc, n, _, _) in kk.engine_pro(p["produkt"]).NABIDKA if cc == c)
            nazev = str(form.get(f"nn_{c}", "")).strip()
            popis = str(form.get(f"np_{c}", "")).strip().replace("\r\n", "\n")
            zahrnout = str(form.get(f"nz_{c}", ""))
            kor = {}
            if nazev and nazev != puvodni_nazev:
                kor["nazev"] = nazev
            if popis and popis != r["popis_auto"]:
                kor["popis"] = popis
                kor["popis_zaklad"] = r["popis_auto"]          # z jakého automatického textu úprava vznikla
            if zahrnout in ("ano", "ne"):
                kor["zahrnout"] = zahrnout == "ano"
            if kor:
                nab[str(c)] = kor
        kk.prepocitej(conn, u["email"], p, k, nabidka_korekce=nab)
    return _zpet(cislo, verze, "Texty nabídky uloženy")


@router.post("/poptavky/{cislo}/kalkulace/{verze}/prepocitat")
def kalkulace_prepocitat(cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        v = kk.prepocitej(conn, u["email"], p, kk.kalkulace(conn, p, verze), aktualni_parametry=True)
    return _zpet(cislo, verze, f"Přepočteno s aktuálními parametry a ceníkem: "
                               f"{round(v['vystup']['cena_bez_dph']):,} Kč".replace(",", " "))


@router.post("/poptavky/{cislo}/kalkulace/{verze}/schvalit")
def kalkulace_schvalit(request: Request, cislo: str, verze: int, u=Depends(auth.zvlastni("schvaleni_kalkulace"))):
    _over_kalkulaci(u, cislo)
    from . import obchodni_pripad
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        kk.schval(conn, u["email"], p, kk.kalkulace(conn, p, verze))
    zprava = obchodni_pripad.po_schvaleni(cislo, verze, u["email"])       # po commitu schválení
    return _zpet(cislo, verze, "Kalkulace schválena" + (f" – {zprava}" if zprava else ""))


@router.post("/poptavky/{cislo}/kalkulace/{verze}/zamitnout")
def kalkulace_zamitnout(request: Request, cislo: str, verze: int, duvod: str = Form(""),
                        u=Depends(auth.pravo("kalkulace", "uprava"))):
    _over_kalkulaci(u, cislo, "uprava")
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        kk.zamitni(conn, u["email"], p, kk.kalkulace(conn, p, verze), duvod)
    return _zpet(cislo, verze, "Varianta zamítnuta")


@router.post("/poptavky/{cislo}/kalkulace/{verze}/vratit-zamitnuti")
def kalkulace_vratit_zamitnuti(request: Request, cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    _over_kalkulaci(u, cislo, "uprava")
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        kk.vrat_zamitnutou(conn, u["email"], p, kk.kalkulace(conn, p, verze))
    return _zpet(cislo, verze, "Zamítnutí zrušeno")


@router.post("/poptavky/{cislo}/kalkulace/{verze}/nova")
async def kalkulace_nova_verze(request: Request, cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "zapis"))):
    form = await request.form()
    varianta = str(form.get("varianta", "")).strip()[:60]
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        zdroj = kk.kalkulace(conn, p, verze)
        k = kk.nova_verze(conn, u["email"], p, zdroj, poznamka=f"z verze V{verze}" + (f", varianta {varianta}" if varianta else ""),
                          varianta=varianta or None)
    zprava = f"Založena varianta „{varianta}“ (V{k['verze']})" if varianta else f"Založena verze V{k['verze']}"
    return _zpet(cislo, k["verze"], zprava)


@router.post("/poptavky/{cislo}/kalkulace/{verze}/varianta")
def kalkulace_varianta(cislo: str, verze: int, varianta: str = Form(""), u=Depends(auth.pravo("kalkulace", "zapis"))):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        conn.execute("UPDATE kalkulace SET varianta = %s WHERE id = %s", (varianta.strip()[:60], k["id"]))
    return _zpet(cislo, verze, "Název varianty uložen")


@router.get("/poptavky/{cislo}/porovnani")
def porovnani(request: Request, cislo: str, a: int, b: int, vse: str = "", u=Depends(auth.pravo("kalkulace", "cteni"))):
    from .main import stranka
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        z = pp.zakaznik(conn, p["zakaznik_id"])
        ka, kb = kk.kalkulace(conn, p, a), kk.kalkulace(conn, p, b)
        verze_vse = kk.seznam(conn, p["id"])
    return stranka(request, "porovnani.html", u, p=p, z=z, ka=ka, kb=kb, r=kk.porovnej(ka, kb), verze_vse=verze_vse,
                   STAVY_K=kk.STAVY)


def _navrh_hodnot(conn, p):
    """Návrhy pro pole, která vyplňuje technik (z poslední kalkulace): počet montážníků a nájezd km."""
    r = conn.execute("SELECT vysledek->'vypocet'->>'osob_navrh' AS osob, vysledek->'vypocet'->>'najezd_navrh' AS km, "
                     "vysledek->'vypocet'->>'ceta' AS ceta FROM kalkulace WHERE poptavka_id = %s "
                     "ORDER BY verze DESC LIMIT 1", (p["id"],)).fetchone()
    if not r or r["osob"] is None:
        return {}
    from .formaty import cislo
    navrh = {"montazniku": f"návrh {cislo(round(float(r['osob'])), 0)}"}
    if r["ceta"] not in (None, "0") and r["km"] is not None:
        navrh["najezd_km"] = f"návrh {cislo(round(float(r['km'])), 0)}"
    return navrh


def kontext_poptavky(conn, p):
    """Data pro sekci Kalkulace na detailu poptávky."""
    definice = produkty.definice(p["produkt"])
    return {"parametry": kk.parametry(conn, p["id"]), "SKUPINY_PAR": definice.SKUPINY,
            "ma_casti": definice.CASTI, "kalkulace_seznam": kk.seznam(conn, p["id"]),
            "casti": kk.casti(conn, p["id"]), "POLE_CASTI": list(kk.POLE_CASTI.values()),
            "navrh_hodnot": _navrh_hodnot(conn, p),
            "STAVY_K": kk.STAVY, "ma_engine": p["produkt"] in kk.ENGINY, "zdroj_popis": kk.zdroj_popis}


# --- nabídka pro klienta (dopis a PDF)

def _vychozi_texty(conn, produkt):
    from . import nastaveni_firmy
    n = nastaveni_firmy.nacti(conn, "nabidka")
    return {"osloveni": n["osloveni"], "uvod": n.get(f"uvod_{produkt}") or n["uvod"], "zaver": n.get(f"zaver_{produkt}", ""),
            "platnost_dni": n["platnost_dni"], "podekovani": n["podekovani"]}


@router.post("/poptavky/{cislo}/kalkulace/{verze}/dopis")
async def kalkulace_dopis(request: Request, cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "uprava"))):
    from psycopg.types.json import Jsonb
    form = await request.form()
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        if k["stav"] not in kk.UPRAVITELNE:
            raise HTTPException(status_code=409, detail="Schválenou kalkulaci nelze měnit – založte novou verzi.")
        vychozi = _vychozi_texty(conn, p["produkt"])
        texty = {}
        for pole in ("osloveni", "uvod", "zaver"):
            hodnota = str(form.get(pole, "")).replace("\r\n", "\n").strip()
            if hodnota and hodnota != vychozi[pole].strip():
                texty[pole] = hodnota
        conn.execute("UPDATE kalkulace SET nabidka_texty = %s WHERE id = %s", (Jsonb(texty), k["id"]))
    return _zpet(cislo, verze, "Dopis nabídky uložen")


def pdf_nabidky(conn, p, k, sablona=None):
    """PDF nabídky pro klienta z verze kalkulace. Vrací (obsah, název souboru).
    sablona: jednoducha | graficka | None = výchozí z Nastavení."""
    from . import nabidka_pdf, nastaveni_firmy
    z = pp.zakaznik(conn, p["zakaznik_id"])
    kontakt = next((x for x in pp.kontakty(conn, z["id"]) if x["id"] == p["kontakt_id"]), None)
    firma = nastaveni_firmy.nacti(conn, "firma")
    vychozi = _vychozi_texty(conn, p["produkt"])
    ob = conn.execute("SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel WHERE email = %s",
                      (p["obchodnik"] or k["vytvoril"],)).fetchone()
    if sablona not in nastaveni_firmy.SABLONY:
        sablona = nastaveni_firmy.nacti(conn, "nabidka").get("sablona") or "jednoducha"
    graficka = sablona == "graficka"
    pdf = nabidka_pdf.vytvor(p, z, kontakt, k, firma, vychozi, ob["jmeno"] if ob else "", ob["email"] if ob else "",
                             f"{pp.PRODUKTY[p['produkt']]} – {z['nazev']}", graficka=graficka,
                             logo=nastaveni_firmy.obrazek(conn, "logo") if graficka else None,
                             foto=nastaveni_firmy.foto_nabidky(conn, p["produkt"]) if graficka else None)
    return pdf, f"Nabidka_{nabidka_pdf.cislo_nabidky(p, k)}.pdf".replace("/", "-")


@router.get("/poptavky/{cislo}/kalkulace/{verze}/nabidka.pdf")
def kalkulace_pdf(cislo: str, verze: int, sablona: str = "", jazyk: str = "", u=Depends(auth.zvlastni("tisk"))):
    _over_kalkulaci(u, cislo)
    from fastapi.responses import Response

    from . import preklady_dok
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        pdf, nazev = preklady_dok.vyrob(jazyk or u.get("jazyk") or "cs", lambda: pdf_nabidky(conn, p, k, sablona or None))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nazev}"'})


def pdf_zhodnoceni(conn, p, k, u):
    """Interní PDF Ekonomické zhodnocení poptávky (finance, náklady, práce, materiál, verze)."""
    from . import cenik, nastaveni_firmy, zhodnoceni_pdf
    from .ciselniky_web import vidi_b2b
    z = pp.zakaznik(conn, p["zakaznik_id"])
    material = {r["id"]: dict(r) for r in cenik.seznam(conn, cenik.MATERIAL, verze=k["cenik_verze"])}
    jmena = {r["email"]: r["jmeno"] for r in conn.execute(
        "SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel")}
    pdf = zhodnoceni_pdf.vytvor(p, z, k, kk.seznam(conn, p["id"]), material, nastaveni_firmy.nacti(conn, "firma"),
                                f"{pp.PRODUKTY[p['produkt']]} – {z['nazev']}", jmena,
                                logo=nastaveni_firmy.obrazek(conn, "logo"), vidi_b2b=vidi_b2b(u))
    return pdf, f"Ekonomicke_zhodnoceni_{p['kod_op'] or p['cislo']}-V{k['verze']}.pdf".replace("/", "-")


@router.get("/poptavky/{cislo}/kalkulace/{verze}/zhodnoceni.pdf")
def kalkulace_zhodnoceni_pdf(cislo: str, verze: int, jazyk: str = "", u=Depends(auth.zvlastni("tisk"))):
    _over_kalkulaci(u, cislo)
    prava.over_zvlastni(u, "ceny")
    from fastapi.responses import Response

    from . import preklady_dok
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        pdf, nazev = preklady_dok.vyrob(jazyk or u.get("jazyk") or "cs", lambda: pdf_zhodnoceni(conn, p, k, u))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nazev}"'})


@router.get("/nastaveni")
def nastaveni_stranka(request: Request, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    from . import nastaveni_firmy
    from .main import stranka
    with db.spojeni() as conn:
        firma, nab = nastaveni_firmy.nacti(conn, "firma"), nastaveni_firmy.nacti(conn, "nabidka")
        obrazky = {k: nastaveni_firmy.obrazek(conn, k) is not None for k in nastaveni_firmy.OBRAZKY}
        kontrola = {pr: kk.zkusebni_vypocet(conn, pr) for pr in nastaveni_firmy.PRODUKTY_NASTAVENI}
    return stranka(request, "nastaveni.html", u, firma=firma, nab=nab, FIRMA_POLE=nastaveni_firmy.FIRMA_POLE, FIRMA_NAPOVEDA=nastaveni_firmy.FIRMA_NAPOVEDA,
                   NABIDKA_POLE=nastaveni_firmy.NABIDKA_POLE, zprava=zprava, OBRAZKY=nastaveni_firmy.OBRAZKY,
                   obrazky=obrazky, SABLONY=nastaveni_firmy.SABLONY, kontrola=kontrola,
                   PRODUKTY_NASTAVENI=nastaveni_firmy.PRODUKTY_NASTAVENI, vychozi_nab=nastaveni_firmy.nacti_vychozi())


@router.post("/nastaveni/obrazek/{klic}")
async def nastaveni_obrazek(klic: str, soubor: UploadFile = File(...), zalozka: str = Form("obecne"),
                            u=Depends(auth.pravo("sprava", "uprava"))):
    from . import nastaveni_firmy
    obsah = await soubor.read(9 * 1024 * 1024)
    with db.spojeni() as conn:
        nastaveni_firmy.uloz_obrazek(conn, u["email"], klic, obsah)
    return RedirectResponse(f"/nastaveni?zprava=Obr%C3%A1zek%20ulo%C5%BEen#{_zalozka(zalozka)}", status_code=303)


def _zalozka(z):
    from . import nastaveni_firmy
    return z if z in ("firma", "obecne", *nastaveni_firmy.PRODUKTY_NASTAVENI) else "obecne"


@router.post("/nastaveni/obrazek/{klic}/smazat")
def nastaveni_obrazek_smazat(klic: str, zalozka: str = Form("obecne"), u=Depends(auth.pravo("sprava", "uprava"))):
    from . import nastaveni_firmy
    with db.spojeni() as conn:
        nastaveni_firmy.smaz_obrazek(conn, u["email"], klic)
    return RedirectResponse(f"/nastaveni?zprava=Obr%C3%A1zek%20smaz%C3%A1n#{_zalozka(zalozka)}", status_code=303)


@router.get("/nastaveni/obrazek/{klic}")
def nastaveni_obrazek_nahled(klic: str, u=Depends(auth.pravo("sprava", "cteni"))):
    from fastapi.responses import Response

    from . import nastaveni_firmy
    with db.spojeni() as conn:
        data = nastaveni_firmy.obrazek(conn, klic)
    if data is None:
        raise HTTPException(status_code=404, detail="Obrázek není nahraný.")
    return Response(data, media_type="image/png" if klic in ("logo", "logo_dokument") else "image/jpeg")


@router.post("/nastaveni")
async def nastaveni_ulozit(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    from . import nastaveni_firmy
    form = await request.form()
    # Každá záložka má vlastní formulář – ukládají se jen pole, která formulář poslal, ostatní zůstanou.
    with db.spojeni() as conn:
        firma = nastaveni_firmy.nacti(conn, "firma")
        nab = nastaveni_firmy.nacti(conn, "nabidka")
        firma_zmena = any(f"firma_{k}" in form for k, _, _ in nastaveni_firmy.FIRMA_POLE)
        for k, _, _ in nastaveni_firmy.FIRMA_POLE:
            if f"firma_{k}" in form:
                firma[k] = str(form.get(f"firma_{k}", "")).strip()
        for k, _, _ in nastaveni_firmy.NABIDKA_POLE:
            if f"nab_{k}" in form:
                nab[k] = str(form.get(f"nab_{k}", "")).replace("\r\n", "\n").strip()
        if nab.get("sablona") not in nastaveni_firmy.SABLONY:
            nab["sablona"] = "jednoducha"
        if not str(nab["platnost_dni"]).isdigit():
            raise HTTPException(status_code=400, detail="Platnost nabídky musí být počet dní.")
        if firma_zmena:
            nastaveni_firmy.uloz(conn, u["email"], "firma", firma)
        nastaveni_firmy.uloz(conn, u["email"], "nabidka", nab)
    return RedirectResponse(f"/nastaveni?zprava=Ulo%C5%BEeno#{_zalozka(str(form.get('zalozka', '')))}",
                            status_code=303)


# --- odeslání a přijetí nabídky

@router.post("/poptavky/{cislo}/kalkulace/{verze}/odeslano")
def kalkulace_odeslano(cislo: str, verze: int, u=Depends(auth.zvlastni("odeslani_nabidky"))):
    _over_kalkulaci(u, cislo)
    from . import prilohy
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        kk.oznac_odeslanou(conn, u["email"], p, k)
        from . import nabidky as nb
        n = nb.posledni_k_verzi(conn, k["id"])
        if n:                                            # nabídka ze šablony výrobku (Word → PDF)
            pdf, nazev = nb.soubor_nabidky(conn, n, "pdf"), nb.soubor(n, "pdf")
            nb.zmen_stav(conn, u["email"], k["id"], "odeslana")
        else:
            pdf, nazev = pdf_nabidky(conn, p, k)          # přesně to, co klient dostal
        prilohy.uloz(conn, u["email"], p["id"], nazev, "application/pdf", pdf, "nabidka", "nabidka",
                     popis=f"Odeslaná nabídka V{verze}")
    return _zpet(cislo, verze, "Nabídka označena jako odeslaná klientovi, PDF uloženo k přílohám")


@router.post("/poptavky/{cislo}/kalkulace/{verze}/prijato")
def kalkulace_prijato(cislo: str, verze: int, u=Depends(auth.zvlastni("odeslani_nabidky"))):
    _over_kalkulaci(u, cislo)
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        kk.oznac_prijatou(conn, u["email"], p, k)
        from . import nabidky as nb
        nb.zmen_stav(conn, u["email"], k["id"], "prijata")
    return _zpet(cislo, verze, "Klient nabídku přijal – poptávka je vyhraná")


# --- modul Kalkulace a fronta Kontrola a schválení

@router.get("/kalkulace")
def kalkulace_prehled(request: Request, stav: str = "", produkt: str = "", q: str = "", vse: str = "",
                      moje: str = "", u=Depends(auth.pravo("kalkulace", "cteni"))):
    from .main import stranka
    with db.spojeni() as conn:
        seznam = kk.prehled(conn, stav, produkt, q, bool(vse),
                            u["email"] if (moje or prava.jen_moje(u, "kalkulace")) else "")
    return stranka(request, "kalkulace_prehled.html", u, seznam=seznam, stav=stav, produkt=produkt, q=q, vse=vse,
                   moje=moje, STAVY_K=kk.STAVY)


@router.get("/kontrola")
def kontrola_fronta(request: Request, u=Depends(auth.pravo("kalkulace", "cteni"))):
    from .main import stranka
    with db.spojeni() as conn:
        fronta = kk.fronta(conn)
    return stranka(request, "kontrola.html", u, fronta=fronta, STAVY_K=kk.STAVY,
                   muze_schvalit=prava.zvlastni(u, "schvaleni_kalkulace"),
                   muze_odeslat=prava.zvlastni(u, "odeslani_nabidky"))
