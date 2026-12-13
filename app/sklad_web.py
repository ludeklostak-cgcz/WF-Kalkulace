"""Stránky skladu (/sklad) a zakázek (/zakazky)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import auth, db, prava
from . import poptavky as pp
from . import sklad as sk
from . import strediska as st
from . import zakazky as zk

router = APIRouter()

def _stranka(request, sablona, u, **kontext):
    from .main import stranka
    return stranka(request, sablona, u, **kontext)


def vidi_ceny(u):
    return prava.zvlastni(u, "ceny")


def _doprava(conn, u, **kde):
    """Sekce Doprava (logistika) u zakázky / objednávky – None bez práva čtení logistiky."""
    if not prava.smi(u, "logistika", "cteni"):
        return None
    from . import logistika as lg
    return {"seznam": lg.seznam(conn, **kde), "naklady": lg.naklady(conn, **kde), "STAVY": lg.STAVY,
            "muze": prava.smi(u, "logistika", "zapis")}


async def _form(request):
    return dict(await request.form())


def _zpet(url, zprava=""):
    oddel = "&" if "?" in url else "?"
    return RedirectResponse(url + (f"{oddel}zprava={quote(zprava)}" if zprava else ""), status_code=303)


def _cele(v, nazev):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"Vyberte {nazev}.")


def _minima(form, sklady):
    return {s["id"]: sk.cislo(form.get(f"min_{s['id']}"), f"Minimální zásoba {s['nazev']}") or 0 for s in sklady}


def _ctx(conn, request, u, modul="sklad"):
    """Zvolené středisko (přepínač v záhlaví) a sklady v pohledu podle práva čtení modulu."""
    return st.z_requestu(conn, request, u, modul)


def _sklad_pristupny(conn, u, modul, akce, *sklad_ids):
    st.over_sklad(conn, u, modul, akce, *sklad_ids)


def _over_zakazku(conn, u, z, akce):
    """Středisko zakázky (hlavní nebo operace) musí být v rozsahu práva k akci."""
    if prava.rozsah(u, "zakazky", akce) != "vse":
        st.over_stredisko(conn, u, "zakazky", akce, zk.strediska_zakazky(conn, z))


def _dodavatele(conn):
    return conn.execute("SELECT id, nazev, dodaci_lhuta_tydny, zastupce, zastupce_telefon, zastupce_email, email, "
                        "telefon, web FROM dodavatel WHERE aktivni ORDER BY nazev").fetchall()


def _formular_karty(conn, u, k=None):
    """Kontext formuláře skladové karty (záložky, číselník kategorií, dodavatelé, výrobky)."""
    import json

    from . import kategorie
    dodavatele = _dodavatele(conn)
    dod_json = json.dumps([{**d, "dodaci_lhuta_tydny": float(d["dodaci_lhuta_tydny"])
                            if d["dodaci_lhuta_tydny"] is not None else None} for d in dodavatele],
                          ensure_ascii=False).replace("<", "\\u003c")
    dod = conn.execute("SELECT * FROM dodavatel WHERE id = %s", (k["dodavatel_id"],)).fetchone() \
        if k and k["dodavatel_id"] else None
    return {"dodavatele_json": dod_json, "dod": dod, "kategorie": kategorie.hodnoty(conn, "kategorie_sortimentu", vcetne=k["kategorie_id"] if k else None),
            "muze_kategorie": kategorie.muze_pridat(u, "kategorie_sortimentu"), "dodavatele": _dodavatele(conn),
            "VYROBKY": sk.VYROBKY_KARTY, "PRODUKTY": pp.PRODUKTY,
            "obrazek_verze": sk.ma_obrazek(conn, k["id"]) if k else None}


async def _obrazek_z_formulare(conn, kdo, kid, form):
    soubor = form.get("obrazek")
    if form.get("smazat_obrazek"):
        sk.smaz_obrazek(conn, kdo, kid)
    if soubor is not None and hasattr(soubor, "read") and getattr(soubor, "filename", ""):
        sk.uloz_obrazek(conn, kdo, kid, await soubor.read(), getattr(soubor, "content_type", ""))


# --- sklad

@router.get("/sklad")
def sklad_prehled(request: Request, q: str = "", druh: str = "", minimum: str = "", zprava: str = "",
                  neaktivni: str = "", kos: str = "", u=Depends(auth.pravo("sklad", "cteni"))):
    from . import hromadne
    kos = bool(kos) and hromadne.je_admin(u)
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u)
        karty = sk.seznam(conn, q.strip(), druh, pod_minimem=bool(minimum), sklad_ids=ctx["sklad_ids"],
                          jen_aktivni=not neaktivni, kos=kos)
        v_kosi = conn.execute("SELECT count(*) AS n FROM skladova_karta WHERE smazano IS NOT NULL AND skladova"
                              ).fetchone()["n"]
        return _stranka(request, "sklad.html", u, karty=karty, sklady=ctx["sklady"], druhy=sk.druhy(conn), STR=ctx,
                        q=q, druh=druh, minimum=minimum, zprava=zprava, muze_upravit=prava.smi(u, "sklad", "zapis"),
                        ceny=vidi_ceny(u), neaktivni=neaktivni, kos=kos, v_kosi=v_kosi,
                        slozka="kos" if kos else ("vse" if neaktivni else ""))


@router.get("/sklad/karta/nova")
def karta_nova(request: Request, u=Depends(auth.pravo("sklad", "zapis"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u)
        return _stranka(request, "sklad_karta_form.html", u, k=None, sklady=ctx["sklady_pristupne"], minima={}, STR=ctx,
                        **_formular_karty(conn, u))


@router.post("/sklad/karta/nova")
async def karta_zaloz(request: Request, u=Depends(auth.pravo("sklad", "zapis"))):
    form = await _form(request)
    with db.spojeni() as conn:
        k = sk.karta_zaloz(conn, u["email"], sk.karta_data(form),
                           _minima(form, _ctx(conn, request, u)["sklady_pristupne"]))
        await _obrazek_z_formulare(conn, u["email"], k["id"], form)
    return _zpet(f"/sklad/karta/{k['id']}", "Karta založena – zadejte počáteční stav")


@router.get("/sklad/karta/{kid}")
def karta_detail(request: Request, kid: int, zprava: str = "", upravit: str = "",
                 u=Depends(auth.pravo("sklad", "cteni"))):
    with db.spojeni() as conn:
        k = sk.karta(conn, kid)
        ctx = _ctx(conn, request, u)
        prist = {x["id"] for x in ctx["sklady_pristupne"]}
        stavy = [x for x in sk.stav(conn, kid) if x["sklad_id"] in prist]
        rez = conn.execute(
            "SELECT r.*, z.cislo, s.nazev AS sklad_nazev FROM rezervace r JOIN zakazka z ON z.id = r.zakazka_id "
            "JOIN sklad s ON s.id = r.sklad_id WHERE r.karta_id = %s AND r.stav = 'aktivni' AND r.sklad_id = ANY(%s) "
            "ORDER BY r.potreba_do NULLS LAST, r.id", (kid, list(prist))).fetchall()
        if upravit and prava.smi(u, "sklad", "uprava"):
            return _stranka(request, "sklad_karta_form.html", u, k=k, sklady=ctx["sklady_pristupne"], STR=ctx,
                            minima={s["sklad_id"]: s["min_zasoba"] for s in stavy}, **_formular_karty(conn, u, k))
        zakazky = zk.seznam(conn) if prava.zvlastni(u, "vydej_materialu") else []
        dod = conn.execute("SELECT * FROM dodavatel WHERE id = %s", (k["dodavatel_id"],)).fetchone() \
            if k["dodavatel_id"] else None
        return _stranka(request, "sklad_karta.html", u, k=k, stavy=stavy, rezervace=rez, dod=dod,
                        obrazek_verze=sk.ma_obrazek(conn, kid), PRODUKTY=pp.PRODUKTY,
                        pohyby=sk.pohyby(conn, kid=kid, limit=200, sklad_ids=list(prist)),
                        sklady=ctx["sklady_pristupne"], STR=ctx, zprava=zprava,
                        zakazky=zakazky, muze_upravit=prava.smi(u, "sklad", "uprava"),
                        muze_pohyby=prava.smi(u, "sklad", "zapis"),
                        muze_vydat=prava.zvlastni(u, "vydej_materialu"), ceny=vidi_ceny(u), DRUHY=sk.DRUHY_POHYBU)


@router.get("/sklad/karta/{kid}/obrazek")
def karta_obrazek(kid: int, u=Depends(auth.pravo("sklad", "cteni"))):
    with db.spojeni() as conn:
        o = sk.obrazek(conn, kid)
    if o is None:
        raise HTTPException(status_code=404, detail="Karta nemá obrázek.")
    return Response(bytes(o["data"]), media_type=o["mime"], headers={"Cache-Control": "private, max-age=86400"})


@router.post("/sklad/karta/{kid}")
async def karta_uloz(request: Request, kid: int, u=Depends(auth.pravo("sklad", "uprava"))):
    form = await _form(request)
    with db.spojeni() as conn:
        data = sk.karta_data(form)
        if not data["aktivni"] and sk.karta(conn, kid)["aktivni"]:
            prava.over(u, "sklad", "mazani")                    # vyřazení karty = právo mazání
        sk.karta_uprav(conn, u["email"], kid, data,
                       _minima(form, _ctx(conn, request, u)["sklady_pristupne"]))
        await _obrazek_z_formulare(conn, u["email"], kid, form)
    return _zpet(f"/sklad/karta/{kid}", "Karta uložena")


@router.post("/sklad/karta/{kid}/prijem")
async def karta_prijem(request: Request, kid: int, u=Depends(auth.pravo("sklad", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _sklad_pristupny(conn, u, "sklad", "zapis", _cele(f.get("sklad_id"), "sklad"))
        p = sk.prijem(conn, u["email"], kid, _cele(f.get("sklad_id"), "sklad"),
                      sk.cislo(f.get("mnozstvi"), "Množství", povinne=True, kladne=True),
                      jednotka=f.get("jednotka") or "mj", ks_na_mj=sk.cislo(f.get("ks_na_mj"), "Kusů na jednotku"),
                      cena=sk.cislo(f.get("cena"), "Cena"), cena_za=f.get("cena_za") or "mj",
                      den=sk.datum(f.get("datum")), dodavatel=(f.get("dodavatel") or "").strip(),
                      doklad=(f.get("doklad") or "").strip(), kurz_rucne=sk.cislo(f.get("kurz"), "Kurz"),
                      druh=f.get("druh") or "prijem", poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", f"{sk.DRUHY_POHYBU[p['druh']]}: +{sk._fmt(p['kusy'])} ks")


@router.post("/sklad/karta/{kid}/vydej")
async def karta_vydej(request: Request, kid: int, u=Depends(auth.zvlastni("vydej_materialu"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _sklad_pristupny(conn, u, "sklad", "cteni", _cele(f.get("sklad_id"), "sklad"))
        zid = None
        if f.get("zakazka"):
            z = zk.zakazka(conn, f["zakazka"])
            zk._over_branu(z)
            zid = z["id"]
        p = sk.vydej(conn, u["email"], kid, _cele(f.get("sklad_id"), "sklad"),
                     sk.cislo(f.get("kusy"), "Kusy", povinne=True, kladne=True), zakazka_id=zid,
                     den=sk.datum(f.get("datum")), poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", f"Výdej {sk._fmt(-p['kusy'])} ks" + (f" do {f['zakazka']}" if zid else ""))


@router.post("/sklad/karta/{kid}/prevod")
async def karta_prevod(request: Request, kid: int, u=Depends(auth.pravo("sklad", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _sklad_pristupny(conn, u, "sklad", "zapis", _cele(f.get("z_sklad"), "zdrojový sklad"),
                         _cele(f.get("do_sklad"), "cílový sklad"))
        sk.prevod(conn, u["email"], kid, _cele(f.get("z_sklad"), "zdrojový sklad"),
                  _cele(f.get("do_sklad"), "cílový sklad"), sk.cislo(f.get("kusy"), "Kusy", povinne=True, kladne=True),
                  den=sk.datum(f.get("datum")), kurz_rucne=sk.cislo(f.get("kurz"), "Kurz"),
                  poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", "Převod zapsán")


@router.post("/sklad/karta/{kid}/inventura")
async def karta_inventura(request: Request, kid: int, u=Depends(auth.pravo("sklad", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _sklad_pristupny(conn, u, "sklad", "zapis", _cele(f.get("sklad_id"), "sklad"))
        p = sk.inventura(conn, u["email"], kid, _cele(f.get("sklad_id"), "sklad"),
                         sk.cislo(f.get("skutecne"), "Skutečný stav", povinne=True),
                         cena_ks=sk.cislo(f.get("cena_ks"), "Cena za kus"), den=sk.datum(f.get("datum")),
                         poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/sklad/karta/{kid}", "Stav souhlasí, nic se nezměnilo" if p is None else
                 f"Inventura: rozdíl {sk._fmt(p['kusy'])} ks")


@router.get("/sklad/pohyby")
def sklad_pohyby(request: Request, sklad: int = 0, u=Depends(auth.pravo("sklad", "cteni"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u)
        return _stranka(request, "sklad_pohyby.html", u, STR=ctx,
                        pohyby=sk.pohyby(conn, sid=sklad or None, limit=500, sklad_ids=ctx["sklad_ids"]),
                        sklady=ctx["sklady"], vybrany=sklad, ceny=vidi_ceny(u), DRUHY=sk.DRUHY_POHYBU)


# --- zakázky

@router.get("/zakazky")
def zakazky_seznam(request: Request, stav: str = "otevrene", q: str = "", u=Depends(auth.pravo("zakazky", "cteni"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "zakazky")
        return _stranka(request, "zakazky.html", u, zakazky=zk.seznam(conn, stav, q.strip(), strediska=ctx["ids"],
                                                                     vlastnik=prava.jen_moje(u, "zakazky")),
                        stav=stav, q=q, STR=ctx,
                        STAVY=zk.STAVY, ceny=vidi_ceny(u))


@router.get("/zakazky/{cislo}")
def zakazka_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("zakazky", "cteni"))):
    with db.spojeni() as conn:
        z = zk.detail(conn, cislo)
        if z is None:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
        ctx = _ctx(conn, request, u, "zakazky")
        _over_zakazku(conn, u, z, "cteni")
        rez = zk.rezervace(conn, z["id"])
        stavy_rez = {(r["karta_id"], r["sklad_id"]): sk.stav(conn, r["karta_id"], r["sklad_id"])
                     for r in rez if r["stav"] == "aktivni"}
        karty = []                                   # karta se vybírá v okně s hledáním (/api/vyber/karta)
        from .vyroba_web import detail_zakazky
        vyr = detail_zakazky(conn, z, u)
        from . import aktivity
        vyr["aktivity"] = aktivity.seznam(conn, stav="", zakazka_id=z["id"], vlastnik=prava.jen_moje(u, "aktivity"),
                                          limit=100) if prava.smi(u, "aktivity", "cteni") else None
        if prava.smi(u, "faktury", "cteni"):
            from . import faktury, idoklad
            vyr["fakturace"] = faktury.fakturace_zakazky(conn, cislo)
            vyr["fakturace"]["muze"] = prava.smi(u, "faktury", "zapis") and idoklad.zapnuto()
            vyr["STAVY_F"], vyr["DRUHY_F"] = faktury.STAVY, faktury.DRUHY
        vyr["doprava"] = _doprava(conn, u, zakazka_id=z["id"])
        if prava.smi(u, "reklamace", "cteni") or prava.smi(u, "servis", "cteni"):
            from . import servis as sv_
            vyr["servis_z"] = {d_: (sv_.seznam(conn, d_, zakazka_id=z["id"]) if prava.smi(u, d_, "cteni") else None)
                               for d_ in ("reklamace", "servis")}
            vyr["servis_z"].update(STAVY=sv_.STAVY, BARVY=sv_.BARVY, muze_reklamace=prava.smi(u, "reklamace", "zapis"),
                                   muze_servis=prava.smi(u, "servis", "zapis"))
        if prava.zvlastni(u, "ceny"):
            from . import vyhodnoceni as vh_
            vyr["vyhodnoceni_z"] = vh_.zakazka(conn, cislo)
        if prava.smi(u, "montaze", "cteni"):
            from . import montaze as mo_
            vyr["montaze_z"] = {"seznam": mo_.seznam(conn, zakazka_id=z["id"]), "STAVY": mo_.STAVY, "BARVY": mo_.BARVY,
                                "muze": prava.smi(u, "montaze", "zapis") and z["stav"] not in ("uzavreno", "storno")}
        if prava.smi(u, "zakaznici", "cteni"):
            from . import m365 as m365_
            vyr["emaily_z"] = m365_.emaily(conn, zakazka_id=z["id"], limit=50)
        if prava.smi(u, "smlouvy", "cteni") or prava.smi(u, "protokoly", "cteni"):
            from . import protokoly as pk_, smlouvy as sm_, smlouvy_knihovna as kn_
            vyr["dokumenty_z"] = {
                "smlouvy": sm_.seznam(conn, zakazka_id=z["id"]) if prava.smi(u, "smlouvy", "cteni") else [],
                "protokoly": pk_.seznam(conn, zakazka_id=z["id"]) if prava.smi(u, "protokoly", "cteni") else [],
                "DRUHY": kn_.DRUHY, "STAVY": sm_.STAVY, "DRUHY_P": pk_.DRUHY, "STAVY_P": pk_.STAVY,
                "muze_smlouvu": prava.smi(u, "smlouvy", "zapis"), "muze_protokol": prava.smi(u, "protokoly", "zapis")}
            if vyr["dokumenty_z"]["muze_smlouvu"]:
                zid = conn.execute("SELECT zakaznik_id FROM poptavka WHERE id = %s", (z["poptavka_id"],)).fetchone()["zakaznik_id"]
                (vyr["dokumenty_z"]["vzory"], vyr["dokumenty_z"]["vzor_vychozi"],
                 vyr["dokumenty_z"]["koncept"]) = sm_.vzory_pro_klienta(conn, ["sod", "kupni"], zid)
        return _stranka(request, "zakazka.html", u, **vyr, z=z, rezervace=rez, stavy_rez=stavy_rez,
                        vydano=zk.vydany_material(conn, z["id"]), udalosti=zk.udalosti(conn, z["id"]),
                        sklady=ctx["sklady_pristupne"], karty=karty, STAVY=zk.STAVY, PORADI=zk.PORADI, STR=ctx,
                        strediska_vse=ctx["pristupna"],
                        brana=zk.brana_otevrena(z), zprava=zprava, ceny=vidi_ceny(u),
                        muze_pracovat=prava.smi(u, "zakazky", "uprava"), muze_rezervovat=prava.smi(u, "zakazky", "zapis"),
                        muze_zrusit_rezervaci=prava.smi(u, "zakazky", "mazani"),
                        muze_vydat=prava.zvlastni(u, "vydej_materialu"),
                        admin=prava.zvlastni(u, "vyjimka_zalohy"), PRODUKTY=pp.PRODUKTY)


@router.post("/zakazky/{cislo}/stav")
async def zakazka_stav(request: Request, cislo: str, u=Depends(auth.pravo("zakazky", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over_zakazku(conn, u, zk.zakazka(conn, cislo), "uprava")
        zk.zmen_stav(conn, u["email"], cislo, f.get("stav"), (f.get("poznamka") or "").strip())
    return _zpet(f"/zakazky/{cislo}", f"Stav: {zk.STAVY.get(f.get('stav'), '')}")


@router.post("/zakazky/{cislo}/nastaveni")
async def zakazka_nastaveni(request: Request, cislo: str, u=Depends(auth.pravo("zakazky", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over_zakazku(conn, u, zk.zakazka(conn, cislo), "uprava")
        zk.nastav(conn, u["email"], cislo, {
            "sklad_id": int(f["sklad_id"]) if f.get("sklad_id") else None,
            "termin_vyroby": sk.datum(f.get("termin_vyroby")) if f.get("termin_vyroby") else None,
            "termin_expedice": sk.datum(f.get("termin_expedice")) if f.get("termin_expedice") else None,
            "material_od": sk.datum(f.get("material_od")) if f.get("material_od") else None,
            "stredisko_id": int(f["stredisko_id"]) if f.get("stredisko_id") else None,
            "poznamka": f.get("poznamka")})
    return _zpet(f"/zakazky/{cislo}", "Uloženo")


@router.post("/zakazky/{cislo}/zaloha")
async def zakazka_zaloha(request: Request, cislo: str, u=Depends(auth.zvlastni("vyjimka_zalohy"))):
    """Ruční zápis uhrazené zálohy – jen administrátor (běžně ji hlásí iDoklad přes Make)."""
    f = await _form(request)
    with db.spojeni() as conn:
        zk.zapis_zalohu(conn, u["email"], cislo, sk.datum(f.get("datum")), (f.get("doklad") or "").strip(),
                        sk.cislo(f.get("castka"), "Částka"), "ručně")
    return _zpet(f"/zakazky/{cislo}", "Záloha zapsána, zakázka je v přípravě výroby")


@router.post("/zakazky/{cislo}/vyjimka")
async def zakazka_vyjimka(request: Request, cislo: str, u=Depends(auth.zvlastni("vyjimka_zalohy"))):
    f = await _form(request)
    with db.spojeni() as conn:
        zk.vyjimka(conn, u["email"], cislo, f.get("duvod"))
    return _zpet(f"/zakazky/{cislo}", "Výjimka zapsána")


@router.post("/zakazky/{cislo}/rezervace")
async def zakazka_rezervace(request: Request, cislo: str, u=Depends(auth.pravo("zakazky", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over_zakazku(conn, u, zk.zakazka(conn, cislo), "zapis")
        _, chybi = zk.rezervuj(conn, u["email"], cislo, _cele(f.get("karta_id"), "skladovou kartu"),
                               _cele(f.get("sklad_id"), "sklad"),
                               sk.cislo(f.get("kusy"), "Kusy", povinne=True, kladne=True),
                               sk.datum(f.get("potreba_do")) if f.get("potreba_do") else None)
    return _zpet(f"/zakazky/{cislo}", "Rezervováno" + (f" – chybí {sk._fmt(chybi)} ks, je potřeba objednat"
                                                        if chybi else ""))


@router.post("/zakazky/{cislo}/rezervace/{rid}/zrusit")
def zakazka_rezervace_zrus(cislo: str, rid: int, u=Depends(auth.pravo("zakazky", "mazani"))):
    with db.spojeni() as conn:
        _over_zakazku(conn, u, zk.zakazka(conn, cislo), "mazani")
        zk.zrus_rezervaci(conn, u["email"], cislo, rid)
    return _zpet(f"/zakazky/{cislo}", "Rezervace zrušena")


@router.post("/zakazky/{cislo}/rezervace/{rid}/vydej")
async def zakazka_rezervace_vydej(request: Request, cislo: str, rid: int, u=Depends(auth.zvlastni("vydej_materialu"))):
    f = await _form(request)
    with db.spojeni() as conn:
        z = zk.zakazka(conn, cislo)
        zk._over_branu(z)
        r = conn.execute("SELECT * FROM rezervace WHERE id = %s AND zakazka_id = %s AND stav = 'aktivni'",
                         (rid, z["id"])).fetchone()
        if r is None:
            raise HTTPException(status_code=404, detail="Aktivní rezervace nenalezena.")
        kusy = sk.cislo(f.get("kusy"), "Kusy", kladne=True) or (r["kusy"] - r["vydano"])
        sk.vydej(conn, u["email"], r["karta_id"], r["sklad_id"], kusy, zakazka_id=z["id"], rezervace_id=rid)
        zk.udalost(conn, z["id"], u["email"], "material", f"Vydáno {sk._fmt(kusy)} ks z rezervace")
    return _zpet(f"/zakazky/{cislo}", f"Vydáno {sk._fmt(kusy)} ks")
