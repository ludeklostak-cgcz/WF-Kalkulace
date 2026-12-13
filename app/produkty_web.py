"""Prodej: /produkty (produkty a služby), /ceniky (prodejní ceníky s hladinami, PDF a Excel)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response

from . import hromadne, auth, ceniky, ceniky_export, db, kategorie, nastaveni_firmy, prava, pravidla
from . import produkty as pr
from . import sklad as sk
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


def _vidi_nakup(u):
    return prava.zvlastni(u, "ceny")


# --- produkty

@router.get("/produkty")
def produkty_seznam(request: Request, q: str = "", kategorie_id: str = "", typ: str = "", neaktivni: str = "",
                    kos: str = "", zprava: str = "", u=Depends(auth.pravo("produkty", "cteni"))):
    kos = bool(kos) and hromadne.je_admin(u)
    with db.spojeni() as conn:
        seznam = pr.seznam(conn, q.strip(), int(kategorie_id) if kategorie_id.isdigit() else None, typ,
                           jen_aktivni=not neaktivni, kos=kos)
        kat = kategorie.hodnoty(conn, "kategorie_sortimentu")
        v_kosi = conn.execute("SELECT count(*) AS n FROM skladova_karta WHERE smazano IS NOT NULL").fetchone()["n"]
    return _stranka(request, "produkty.html", u, seznam=seznam, q=q, kategorie_id=kategorie_id, typ=typ,
                    neaktivni=neaktivni, kategorie=kat, vidi_nakup=_vidi_nakup(u), kos=kos, v_kosi=v_kosi,
                    zprava=zprava, slozka="kos" if kos else ("vse" if neaktivni else ""),
                    muze_zapis=prava.smi(u, "produkty", "zapis"))


@router.get("/produkty/novy")
def produkt_novy(request: Request, sluzba: str = "", u=Depends(auth.pravo("produkty", "zapis"))):
    with db.spojeni() as conn:
        kat = kategorie.hodnoty(conn, "kategorie_sortimentu")
    return _stranka(request, "produkt.html", u, k=None, sluzba=bool(sluzba), kategorie=kat, DPH=pr.DPH,
                    PRODEJNI_MJ=pr.PRODEJNI_MJ, vidi_nakup=_vidi_nakup(u), muze_upravit=True,
                    muze_kategorie=kategorie.muze_pridat(u, "kategorie_sortimentu"))


@router.post("/produkty/novy")
async def produkt_zaloz(request: Request, u=Depends(auth.pravo("produkty", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        kid = pr.zaloz(conn, u["email"], f, _vidi_nakup(u))
    return _zpet(f"/produkty/{kid}", "Produkt založen")


@router.get("/produkty/{kid}")
def produkt_detail(request: Request, kid: int, zprava: str = "", tab: str = "prodej",
                   u=Depends(auth.pravo("produkty", "cteni"))):
    with db.spojeni() as conn:
        k = pr.produkt(conn, kid)
        kat = kategorie.hodnoty(conn, "kategorie_sortimentu", vcetne=k["kategorie_id"])
        fotky = pr.fotky(conn, kid)
        prumer = pr.prumerna_cena(conn, kid) if k["skladova"] else None
        v_cenicich = []
        for c in ceniky.seznam(conn, jen_aktivni=True):
            t = ceniky.vypocet(conn, c["id"])
            r = next((x for x in t["radky"] if x["k"]["id"] == kid), None)
            if r:
                v_cenicich.append({"c": c, "hladiny": t["hladiny"], "r": r, "stav": ceniky.stav(c)})
        obrazek_verze = sk.ma_obrazek(conn, kid)
    return _stranka(request, "produkt.html", u, k=k, kategorie=kat, fotky=fotky, prumer=prumer, v_cenicich=v_cenicich,
                    obrazek_verze=obrazek_verze, DPH=pr.DPH, PRODEJNI_MJ=pr.PRODEJNI_MJ, zprava=zprava, tab=tab,
                    STAVY_C=ceniky.STAVY, vidi_nakup=_vidi_nakup(u), muze_upravit=prava.smi(u, "produkty", "uprava"),
                    muze_mazat=prava.smi(u, "produkty", "mazani"), vidi_sklad=prava.smi(u, "sklad", "cteni"),
                    muze_kategorie=kategorie.muze_pridat(u, "kategorie_sortimentu"))


@router.post("/produkty/{kid}")
async def produkt_uloz(request: Request, kid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        if f.get("aktivni_pole") and not f.get("aktivni") and pr.produkt(conn, kid)["aktivni"]:
            prava.over(u, "produkty", "mazani")
        pr.uprav(conn, u["email"], kid, f, _vidi_nakup(u))
    return _zpet(f"/produkty/{kid}", "Uloženo")


@router.post("/produkty/{kid}/foto")
async def produkt_foto(request: Request, kid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    form = await request.form()
    soubory = [s for s in form.getlist("soubor") if getattr(s, "filename", "")]
    if not soubory:
        raise HTTPException(status_code=400, detail="Vyberte obrázek.")
    with db.spojeni() as conn:
        for s in soubory[:20]:
            obsah = await s.read()
            if not sk.ma_obrazek(conn, kid):                     # první obrázek = hlavní
                sk.uloz_obrazek(conn, u["email"], kid, obsah)
            else:
                pr.pridej_foto(conn, u["email"], kid, obsah, form.get("popis") or "")
    return _zpet(f"/produkty/{kid}?tab=obrazky", f"Nahráno obrázků: {len(soubory[:20])}")


@router.get("/produkty/{kid}/foto/{fid}")
def produkt_foto_zobraz(kid: int, fid: int, u=Depends(auth.pravo("produkty", "cteni"))):
    with db.spojeni() as conn:
        f = pr.foto(conn, kid, fid)
    return Response(bytes(f["data"]), media_type=f["mime"], headers={"Cache-Control": "private, max-age=86400"})


@router.get("/produkty/{kid}/obrazek")
def produkt_obrazek(kid: int, u=Depends(auth.pravo("produkty", "cteni"))):
    with db.spojeni() as conn:
        o = sk.obrazek(conn, kid)
    if o is None:
        raise HTTPException(status_code=404, detail="Produkt nemá obrázek.")
    return Response(bytes(o["data"]), media_type=o["mime"], headers={"Cache-Control": "private, max-age=86400"})


@router.post("/produkty/{kid}/foto/{fid}/smazat")
def produkt_foto_smaz(kid: int, fid: int, u=Depends(auth.pravo("produkty", "mazani"))):
    with db.spojeni() as conn:
        pr.smaz_foto(conn, u["email"], kid, fid)
    return _zpet(f"/produkty/{kid}?tab=obrazky", "Obrázek smazán")


@router.post("/produkty/{kid}/foto/{fid}/hlavni")
def produkt_foto_hlavni(kid: int, fid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    with db.spojeni() as conn:
        pr.nastav_hlavni(conn, u["email"], kid, fid)
    return _zpet(f"/produkty/{kid}?tab=obrazky", "Hlavní obrázek změněn")


@router.post("/produkty/{kid}/obrazek/smazat")
def produkt_obrazek_smaz(kid: int, u=Depends(auth.pravo("produkty", "mazani"))):
    with db.spojeni() as conn:
        sk.smaz_obrazek(conn, u["email"], kid)
        dalsi = pr.fotky(conn, kid)
        if dalsi:
            pr.nastav_hlavni(conn, u["email"], kid, dalsi[0]["id"])
    return _zpet(f"/produkty/{kid}?tab=obrazky", "Hlavní obrázek smazán")


# --- ceníky

def _ctx_ceniku(conn, u):
    return {"kategorie": kategorie.hodnoty(conn, "kategorie_sortimentu"), "ZAKLADY": ceniky.ZAKLADY,
            "ZAOKROUHLENI": ceniky.ZAOKROUHLENI, "STAVY_C": ceniky.STAVY,
            "muze_upravit": prava.smi(u, "produkty", "uprava"), "muze_zapis": prava.smi(u, "produkty", "zapis"),
            "muze_mazat": prava.smi(u, "produkty", "mazani"), "muze_tisk": prava.zvlastni(u, "tisk"),
            "muze_export": prava.zvlastni(u, "export"), "vidi_nakup": _vidi_nakup(u)}


def _predem():
    return pravidla.hodnota("cenik_expirace", "dni") if pravidla.plati("cenik_expirace") else -1


@router.get("/ceniky")
def ceniky_seznam(request: Request, u=Depends(auth.pravo("produkty", "cteni"))):
    with db.spojeni() as conn:
        seznam = [{**c, "stav": ceniky.stav(c, predem_dni=_predem())} for c in ceniky.seznam(conn)]
        ctx = _ctx_ceniku(conn, u)
    return _stranka(request, "ceniky.html", u, seznam=seznam, **ctx)


@router.get("/ceniky/novy")
def cenik_novy(request: Request, u=Depends(auth.pravo("produkty", "zapis"))):
    with db.spojeni() as conn:
        ctx = _ctx_ceniku(conn, u)
    return _stranka(request, "cenik.html", u, c=None, **ctx)


@router.post("/ceniky/novy")
async def cenik_zaloz(request: Request, u=Depends(auth.pravo("produkty", "zapis"))):
    f = await request.form()
    with db.spojeni() as conn:
        cid = ceniky.zaloz(conn, u["email"], ceniky.cenik_data(conn, f))
    return _zpet(f"/ceniky/{cid}", "Ceník založen – nastavte hladiny a pravidla")


@router.get("/ceniky/{cid}")
def cenik_detail(request: Request, cid: int, zprava: str = "", u=Depends(auth.pravo("produkty", "cteni"))):
    with db.spojeni() as conn:
        t = ceniky.vypocet(conn, cid)
        ctx = _ctx_ceniku(conn, u)
        firmy = conn.execute("SELECT z.id, z.nazev, h.nazev AS hladina FROM zakaznik z JOIN cenik_hladina h "
                             "ON h.id = z.cenik_hladina_id WHERE h.cenik_id = %s ORDER BY z.nazev", (cid,)).fetchall()
        nazvy_kat = {h["id"]: h["nazev"] for h in ctx["kategorie"]}
        produkty_pevne = {r["id"]: r for r in conn.execute(
            "SELECT k.id, k.kod, k.nazev FROM skladova_karta k WHERE k.id IN (SELECT p.karta_id FROM cenik_pevna_cena p "
            "JOIN cenik_hladina h ON h.id = p.hladina_id WHERE h.cenik_id = %s)", (cid,)).fetchall()}
    return _stranka(request, "cenik.html", u, c=t["cenik"], t=t, firmy=firmy, nazvy_kat=nazvy_kat,
                    produkty_pevne=produkty_pevne, stav=ceniky.stav(t["cenik"], predem_dni=_predem()), zprava=zprava, **ctx)


@router.post("/ceniky/{cid}")
async def cenik_uloz(request: Request, cid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    f = await request.form()
    aktivni = bool(f.get("aktivni"))
    with db.spojeni() as conn:
        if not aktivni and ceniky.cenik(conn, cid)["aktivni"]:
            prava.over(u, "produkty", "mazani")
        ceniky.uprav(conn, u["email"], cid, ceniky.cenik_data(conn, f), aktivni)
    return _zpet(f"/ceniky/{cid}", "Ceník uložen")


@router.post("/ceniky/{cid}/kopie")
async def cenik_kopie(request: Request, cid: int, u=Depends(auth.pravo("produkty", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        od = sk.datum(f.get("platnost_od"), "Platnost od") if (f.get("platnost_od") or "").strip() else None
        novy = ceniky.kopiruj(conn, u["email"], cid, od)
    return _zpet(f"/ceniky/{novy}", "Nová verze ceníku – původní platí do dne před ní")


@router.post("/ceniky/{cid}/hladina")
async def cenik_hladina(request: Request, cid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        ceniky.hladina_uloz(conn, u["email"], cid, f, int(f["hid"]) if (f.get("hid") or "").isdigit() else None)
    return _zpet(f"/ceniky/{cid}", "Hladina uložena")


@router.post("/ceniky/{cid}/hladina/{hid}/smazat")
def cenik_hladina_smaz(cid: int, hid: int, u=Depends(auth.pravo("produkty", "mazani"))):
    with db.spojeni() as conn:
        ceniky.hladina_smaz(conn, u["email"], cid, hid)
    return _zpet(f"/ceniky/{cid}", "Hladina smazána")


@router.post("/ceniky/{cid}/pravidlo")
async def cenik_pravidlo(request: Request, cid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        ceniky.pravidlo_uloz(conn, u["email"], cid, f)
    return _zpet(f"/ceniky/{cid}", "Pravidlo kategorie uloženo")


@router.post("/ceniky/{cid}/pravidlo/{hid}/{kat}/smazat")
def cenik_pravidlo_smaz(cid: int, hid: int, kat: int, u=Depends(auth.pravo("produkty", "uprava"))):
    with db.spojeni() as conn:
        ceniky.pravidlo_smaz(conn, u["email"], cid, hid, kat)
    return _zpet(f"/ceniky/{cid}", "Pravidlo odebráno")


@router.post("/ceniky/{cid}/pevna")
async def cenik_pevna(request: Request, cid: int, u=Depends(auth.pravo("produkty", "uprava"))):
    f = await _form(request)
    if not (f.get("karta_id") or "").isdigit() or not (f.get("hladina_id") or "").isdigit():
        raise HTTPException(status_code=400, detail="Vyberte produkt a hladinu.")
    with db.spojeni() as conn:
        ceniky.pevna_cena_uloz(conn, u["email"], cid, int(f["hladina_id"]), int(f["karta_id"]),
                               sk.cislo(f.get("cena"), "Cena"))
    return _zpet(f"/ceniky/{cid}", "Pevná cena uložena")


def _obrazky(conn, t):
    ids = [r["k"]["id"] for r in t["radky"]]
    return {r["karta_id"]: bytes(r["data"]) for r in conn.execute(
        "SELECT karta_id, data FROM karta_obrazek WHERE karta_id = ANY(%s)", (ids,)).fetchall()}


def _hladina_ceniku(t, hladina):
    if hladina.isdigit() and any(h["id"] == int(hladina) for h in t["hladiny"]):
        return int(hladina)
    return t["hladiny"][0]["id"]


@router.get("/ceniky/{cid}/pdf")
def cenik_pdf(cid: int, hladina: str = "", obrazky: str = "", popis: str = "", firma: str = "", jazyk: str = "",
              u=Depends(auth.pravo("produkty", "cteni"))):
    prava.over_zvlastni(u, "tisk")
    with db.spojeni() as conn:
        t = ceniky.vypocet(conn, cid)
        hid = _hladina_ceniku(t, hladina)
        odberatel = ""
        if firma.isdigit():
            r = conn.execute("SELECT nazev, sleva_procent FROM zakaznik WHERE id = %s", (int(firma),)).fetchone()
            if r:
                odberatel = r["nazev"]
                t = ceniky.uplatni_slevu(t, hid, r["sleva_procent"])
        from . import preklady_dok
        firma_n, logo, obr = nastaveni_firmy.nacti(conn, "firma"), nastaveni_firmy.obrazek(conn, "logo"), (_obrazky(conn, t) if obrazky else None)
        data = preklady_dok.vyrob(jazyk or u.get("jazyk") or "cs",
                                  lambda: ceniky_export.pdf(t, hid, firma_n, logo, obr, bool(popis), odberatel))
    h = next(x for x in t["hladiny"] if x["id"] == hid)
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(ceniky_export.nazev_souboru(t['cenik'], h, 'pdf'))}"})


@router.get("/ceniky/{cid}/xlsx")
def cenik_xlsx(cid: int, hladina: str = "", vse: str = "", nakup: str = "", jazyk: str = "",
               u=Depends(auth.pravo("produkty", "cteni"))):
    prava.over_zvlastni(u, "export")
    if nakup:
        prava.over_zvlastni(u, "ceny")
    with db.spojeni() as conn:
        t = ceniky.vypocet(conn, cid)
    hid = None if vse else _hladina_ceniku(t, hladina)
    from . import preklady_dok
    data = preklady_dok.vyrob(jazyk or u.get("jazyk") or "cs", lambda: ceniky_export.xlsx(t, hid, bool(nakup)))
    h = next((x for x in t["hladiny"] if x["id"] == hid), {"nazev": "vsechny hladiny"})
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(ceniky_export.nazev_souboru(t['cenik'], h, 'xlsx'))}"})
