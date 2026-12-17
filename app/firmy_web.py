"""CRM: /firmy (seznam s filtrem vztahů), /firmy/{id} karta v záložkách, /osoby a karta osoby."""
import os
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response

from . import hromadne, auth, db, firmy, kategorie, pravidla, prava
from . import poptavky as pp
from .sklad_web import _form, _stranka, _zpet

from . import vlastnik  # noqa: E402

router = APIRouter()

ZALOZKY = [("zaklad", "Základ", "zakaznik"), ("osoby", "Osoby", "zakaznici"), ("adresy", "Adresy", "mapa"),
           ("obchod", "Obchod", "poptavky"), ("nakup", "Nákup", "nakup"), ("kredit", "Kredit a platby", "kredit"),
           ("cenik", "Ceník", "cenik"), ("prehled", "Vše u klienta", "historie"), ("komunikace", "Komunikace a úkoly", "email"), ("reklamace", "Reklamace", "reklamace"),
           ("servis", "Servis", "servis"), ("historie", "Historie", "historie"), ("dokumenty", "Dokumenty", "dokumenty")]
# hlavní záložky karty firmy a jejich podzáložky (Luděk 11. 12. 2026)
SKUPINY = [("zakladni", "Základ", "zakaznik", ("zaklad", "osoby", "adresy")),
           ("obchodni", "Obchod", "poptavky", ("obchod", "nakup", "kredit", "cenik")),
           ("komunikacni", "Komunikace", "email", ("prehled", "komunikace", "historie")),
           ("reklamace", "Reklamace", "reklamace", ("reklamace",)),
           ("servis", "Servis", "servis", ("servis",)),
           ("dokumenty", "Dokumenty", "dokumenty", ("dokumenty",))]


def _url(fid, tab="", zprava=""):
    u = f"/firmy/{fid}" + (f"?tab={tab}" if tab else "")
    if zprava:
        u += ("&" if "?" in u else "?") + "zprava=" + quote(zprava)
    return RedirectResponse(u, status_code=303)


def _muze_kredit(u):
    return prava.smi(u, "zakaznici", "uprava") and prava.zvlastni(u, "kredit")


@router.get("/firmy")
def firmy_seznam(request: Request, q: str = "", vztah: str = "", neaktivni: str = "", kos: str = "", zprava: str = "",
                 nezajimavi: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    kos = bool(kos) and hromadne.je_admin(u)
    with db.spojeni() as conn:
        seznam = firmy.seznam(conn, q, vztah, jen_aktivni=not neaktivni, kos=kos, nezajimavi=bool(nezajimavi))
        vztahy = kategorie.hodnoty(conn, "vztah_firmy")
        v_kosi = conn.execute("SELECT count(*) AS n FROM zakaznik WHERE smazano IS NOT NULL").fetchone()["n"]
    nazev_vztahu = next((h["nazev"] for h in vztahy if h["kod"] == vztah or str(h["id"]) == vztah), "")
    return _stranka(request, "firmy.html", u, seznam=seznam, q=q, vztah=vztah, vztahy=vztahy, neaktivni=neaktivni,
                    nezajimavi=nezajimavi,
                    nazev_vztahu=nazev_vztahu, kos=kos, v_kosi=v_kosi, zprava=zprava,
                    slozka="kos" if kos else ("vse" if neaktivni else ""))


@router.get("/firmy/{fid}")
def firma_karta(request: Request, fid: int, tab: str = "zaklad", zprava: str = "",
                u=Depends(auth.pravo("zakaznici", "cteni"))):
    with db.spojeni() as conn:
        z = firmy.firma(conn, fid)
        ctx = {
            "z": z, "kontakty": firmy.kontakty_firmy(conn, fid), "adresy": firmy.adresy(conn, fid),
            "vztahy": kategorie.hodnoty(conn, "vztah_firmy"),
            "druhy_adres": kategorie.hodnoty(conn, "druh_adresy"),
            "pravni_formy": kategorie.hodnoty(conn, "pravni_forma", vcetne=z["pravni_forma_id"]),
            "formy_uhrady": kategorie.hodnoty(conn, "forma_uhrady", vcetne=z["forma_uhrady_id"]),
            "poptavky": pp.poptavky_seznam(conn, stav="", zakaznik_id=fid, slozka="vse")
            if prava.smi(u, "poptavky", "cteni") else [],
            "zakazky": firmy.zakazky_firmy(conn, fid) if prava.smi(u, "zakazky", "cteni") else [],
            "historie": firmy.historie(conn, fid),
            "obchodnici": vlastnik.lide_s_pravem(conn, "zakaznici"),
            "muze_vlastnika": vlastnik.muze_menit(u, "firma"),
        }
        ctx["dodavatel"], ctx["objednavky"], ctx["karet"] = firmy.nakup_firmy(conn, fid)
        ctx["material_cenik"] = conn.execute(
            "SELECT id, nazev, kategorie, cena_mj, mj, aktualizovano FROM material "
            "WHERE dodavatel_firma_id = %s AND do_verze IS NULL ORDER BY id", (fid,)).fetchall() \
            if prava.smi(u, "cenik", "cteni") else None
        ctx["dokumenty"], ctx["dokumenty_poptavek"] = firmy.dokumenty(conn, fid)
        from . import casova_osa
        ctx["osa"] = casova_osa.osa(conn, u, fid, limit=3000 if request.query_params.get("osa") == "vse" else 400)
        ctx["OSA_KAT"], ctx["OSA_IKONY"] = casova_osa.KATEGORIE, casova_osa.IKONY
        from . import aktivity
        ctx["aktivity"] = aktivity.seznam(conn, stav="", firma_id=fid, vlastnik=prava.jen_moje(u, "aktivity"),
                                          limit=200) if prava.smi(u, "aktivity", "cteni") else []
        from . import marketing
        from . import chat_z_webu, sms as smsm
        ctx["chaty"] = chat_z_webu.k_firme(conn, fid) if prava.smi(u, "zakaznici", "cteni") else []
        from . import m365
        ctx["emaily_f"] = m365.emaily(conn, firma_id=fid, limit=100) if prava.smi(u, "zakaznici", "cteni") else []
        ctx["sms"] = sorted(smsm.seznam(conn, "out", firma_id=fid, limit=50) + smsm.seznam(conn, "in", firma_id=fid, limit=50),
                            key=lambda x: x["vytvoreno"], reverse=True)[:60] if prava.smi(u, "sms", "cteni") else None
        adresy_mk = []
        zdroje = [("email", z["email"], "firma"), ("sms", z["telefon"], "firma")]
        for k_ in ctx["kontakty"]:
            zdroje += [("email", k_["email"] or k_["osoba_email"], k_["jmeno"]),
                       ("sms", k_["telefon"] or k_["osoba_telefon"], k_["jmeno"])]
        for kanal, a, kdo in zdroje:
            a2 = marketing.adresa(kanal, a) if a else None
            if a2 and not any(x["adresa"] == a2 for x in adresy_mk):
                adresy_mk.append({"kanal": kanal, "adresa": a2, "kdo": kdo, "souhlas": marketing.ma_souhlas(conn, kanal, a2),
                                  "odhlasen": marketing.je_odhlasen(conn, kanal, a2)})
        ctx["adresy_mk"] = adresy_mk if prava.smi(u, "marketing", "cteni") else None
        ctx["zakaznik_ma_poptavku"] = bool(conn.execute("SELECT 1 FROM poptavka WHERE zakaznik_id = %s LIMIT 1", (fid,)).fetchone())
        from . import ceniky
        ctx["hladiny_ceniku"] = ceniky.hladiny_pro_vyber(conn) if prava.smi(u, "produkty", "cteni") else []
        ctx["hladina_firmy"] = ceniky.hladina(conn, z["cenik_hladina_id"]) if z["cenik_hladina_id"] else None
        interval = pravidla.hodnota("cribis_kontrola", "interval_dni")
        ctx["kontrola"] = firmy.kontrola_cribis(z, interval) if pravidla.plati("cribis_kontrola") else None
        ctx["interval_kontroly"] = interval
        from . import cribis
        ctx["cribis_zapnuto"] = cribis.zapnuto()
        ctx["cribis_stupne"] = cribis.INDEX10
        ctx["dnes_iso"] = __import__("datetime").date.today().isoformat()
        ctx["cribis_semafor"] = cribis.SEMAFOR
        ctx["cribis_hloubky"] = cribis.HLOUBKY_VAZEB
        ctx["vazby_otevrit"] = bool(request.query_params.get("vazby"))
        ctx["vazby"], ctx["vazby_pokus"], ctx["vazby_rozvrh"] = None, None, None
        if _muze_kredit(u) or prava.smi(u, "zakaznici", "cteni"):
            ctx["vazby"], ctx["vazby_pokus"] = cribis.posledni_vazby(conn, fid)
            if ctx["vazby"]:
                ica = [s_["ico"] for s_ in ctx["vazby"]["vysledek"].get("subjekty", []) if s_.get("ico")]
                crm = {r["ico"]: r["id"] for r in conn.execute(
                    "SELECT DISTINCT ON (ico) ico, id FROM zakaznik WHERE ico = ANY(%s) AND smazano IS NULL "
                    "ORDER BY ico, id", (ica,)).fetchall()} if ica else {}
                ctx["vazby_rozvrh"] = cribis.rozvrh_vazeb(ctx["vazby"]["vysledek"], crm)
        ctx["cribis_financni"] = cribis.FINANCNI
        ctx["cribis_historie"] = cribis.historie(conn, fid) if _muze_kredit(u) or prava.smi(u, "zakaznici", "cteni") else []
        if prava.smi(u, "faktury", "cteni"):
            from . import faktury
            ctx["faktury_firmy"] = faktury.seznam(conn, firma_id=fid, limit=200)
            ctx["STAVY_F"], ctx["DRUHY_F"] = faktury.STAVY, faktury.DRUHY
        from . import servis as sv_
        ctx["SV_STAVY"], ctx["SV_BARVY"] = sv_.STAVY, sv_.BARVY
        for druh_ in ("reklamace", "servis"):
            ctx[f"{druh_}_f"] = sv_.seznam(conn, druh_, firma_id=fid, limit=100) if prava.smi(u, druh_, "cteni") else None
            ctx[f"muze_{druh_}"] = prava.smi(u, druh_, "zapis")
    if tab not in {t for t, _, _ in ZALOZKY}:
        tab = "zaklad"
    if prava.smi(u, "smlouvy", "cteni"):
        from . import smlouvy as sm_, smlouvy_knihovna as kn_
        with db.spojeni() as conn:
            ctx["smlouvy_f"] = sm_.seznam(conn, zakaznik_id=fid)
            ctx["vzory_ramcove"] = sm_.vzory(conn, "ramcova", jen_aktivni=True)
        ctx.update(SML_DRUHY=kn_.DRUHY, SML_STAVY=sm_.STAVY, muze_smlouvu=prava.smi(u, "smlouvy", "zapis"))
    else:
        ctx["smlouvy_f"] = None
    return _stranka(request, "firma.html", u, **ctx, tab=tab, zprava=zprava, ZALOZKY=ZALOZKY, SKUPINY=SKUPINY, ZEME=firmy.ZEME,
                    RIZIKO=firmy.RIZIKO, DRUHY_DOKUMENTU=firmy.DRUHY_DOKUMENTU,
                    muze_upravit=prava.smi(u, "zakaznici", "uprava"), muze_zapis=prava.smi(u, "zakaznici", "zapis"),
                    muze_mazat=prava.smi(u, "zakaznici", "mazani"), muze_kredit=_muze_kredit(u),
                    muze_ciselnik=kategorie.muze_pridat(u, "vztah_firmy"),
                    vidi_nakup=prava.smi(u, "dodavatele", "cteni"), muze_nakup=prava.smi(u, "dodavatele", "uprava"))


@router.post("/firmy/{fid}/zaklad")
async def firma_zaklad(request: Request, fid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    form = await request.form()
    with db.spojeni() as conn:
        d = firmy.zaklad_data(conn, form)
        if not d.get("vlastnik") or not vlastnik.muze_menit(u, "firma"):    # vlastník: jen s právem, nejde vymazat
            d.pop("vlastnik", None)
        firmy.uloz_zaklad(conn, u["email"], fid, d, form.getlist("vztah"))
    return _url(fid, "zaklad", "Uloženo")


@router.post("/firmy/{fid}/ares")
def firma_ares(fid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    with db.spojeni() as conn:
        a = firmy.doplnit_z_ares(conn, u["email"], fid)
    return _url(fid, "zaklad", "Doplněno z ARES" + (" – POZOR, subjekt je podle ARES zaniklý" if a["zanikla"] else ""))


@router.post("/firmy/{fid}/adresa")
async def firma_adresa(request: Request, fid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        firmy.adresa_uloz(conn, u["email"], fid, firmy.adresa_data(conn, f),
                          int(f["aid"]) if (f.get("aid") or "").isdigit() else None)
    return _url(fid, "adresy", "Adresa uložena")


@router.post("/firmy/{fid}/adresa/{aid}/smazat")
def firma_adresa_smazat(fid: int, aid: int, u=Depends(auth.pravo("zakaznici", "mazani"))):
    with db.spojeni() as conn:
        firmy.adresa_smaz(conn, u["email"], fid, aid)
    return _url(fid, "adresy", "Adresa odebrána")


@router.post("/firmy/{fid}/osoba")
async def firma_osoba_pridat(request: Request, fid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    """Osoba k firmě: vybraná existující (osoba_id), nebo nová (jméno, e-mail…)."""
    f = await _form(request)
    with db.spojeni() as conn:
        if (f.get("osoba_id") or "").isdigit():
            oid = int(f["osoba_id"])
        else:
            if not prava.smi(u, "zakaznici", "zapis"):
                raise HTTPException(status_code=403, detail="Novou osobu zakládat nemůžete.")
            d = firmy.osoba_data(f)
            if d["email"]:
                dup = conn.execute("SELECT id, jmeno FROM osoba WHERE email = %s", (d["email"],)).fetchone()
                if dup:
                    raise HTTPException(status_code=409, detail=f"Osoba s e-mailem {d['email']} už existuje "
                                                                f"({dup['jmeno']}) – vyberte ji tlačítkem „…“.")
            oid = firmy.osoba_zaloz(conn, u["email"], d)["id"]
        firmy.vazba_pridej(conn, u["email"], fid, oid, firmy.vazba_data(f))
    return _url(fid, "osoby", "Osoba přidána")


@router.post("/firmy/{fid}/osoba/{kid}")
async def firma_osoba_uprav(request: Request, fid: int, kid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        firmy.vazba_uprav(conn, u["email"], fid, kid, firmy.vazba_data(f))
    return _url(fid, "osoby", "Uloženo")


@router.post("/firmy/{fid}/osoba/{kid}/odebrat")
def firma_osoba_odebrat(fid: int, kid: int, u=Depends(auth.pravo("zakaznici", "mazani"))):
    with db.spojeni() as conn:
        pp.kontakt_smaz(conn, u["email"], fid, kid)
    return _url(fid, "osoby", "Osoba odebrána z firmy (karta osoby zůstává)")


@router.post("/firmy/{fid}/kredit")
async def firma_kredit(request: Request, fid: int, u=Depends(auth.prihlaseny)):
    if not _muze_kredit(u):
        raise HTTPException(status_code=403, detail="Kredit a platební podmínky mění jen uživatel se zvláštním právem.")
    f = await _form(request)
    with db.spojeni() as conn:
        firmy.uloz_pole(conn, u["email"], fid, firmy.kredit_data(conn, f), akce="kredit")
    return _url(fid, "kredit", "Kredit a platební podmínky uloženy")


@router.post("/firmy/{fid}/cribis")
def firma_cribis(fid: int, u=Depends(auth.prihlaseny)):
    """Lustrace firmy v CRIBIS (stojí kredit) – běží na pozadí, výsledek se zapíše do Kredit a platby."""
    from . import cribis, pozadi
    if not _muze_kredit(u):
        raise HTTPException(status_code=403, detail="Lustraci CRIBIS spouští jen uživatel se zvláštním právem kreditu.")
    if not cribis.zapnuto():
        raise HTTPException(status_code=503, detail="Napojení na CRIBIS není nastavené.")
    with db.spojeni() as conn:
        z = conn.execute("SELECT nazev, ico FROM zakaznik WHERE id = %s", (fid,)).fetchone()
    if not z:
        raise HTTPException(status_code=404, detail="Firma neexistuje.")
    if not "".join(c for c in (z["ico"] or "") if c.isdigit()):
        raise HTTPException(status_code=400, detail="Firma nemá IČO – CRIBIS hledá podle IČO.")

    def uloha(_uid):
        try:
            with db.spojeni() as conn:
                v = cribis.lustruj_firmu(conn, u["email"], fid)
        except Exception as e:                             # noqa: BLE001 – každá chyba do historie lustrací
            import logging
            logging.exception("Lustrace CRIBIS firmy %s selhala", fid)
            text = str(e) if isinstance(e, cribis.ChybaCribis) else f"{type(e).__name__}: {str(e)[:300]}"
            with db.spojeni() as conn:
                conn.execute("INSERT INTO cribis_lustrace (zakaznik_id, ico, kdo, stav, chyba, xml) VALUES (%s, %s, %s, "
                             "'chyba', %s, %s)", (fid, z["ico"] or "", u["email"], text,
                                                  getattr(e, "xml", "") or cribis.POSLEDNI_XML or None))
            raise HTTPException(status_code=502, detail=text)
        return f"/firmy/{fid}?tab=kredit", cribis.shrnuti(v).removeprefix("CRIBIS: ")
    uid = pozadi.spust(u["email"], "cribis", f"Lustrace CRIBIS – {z['nazev']}", uloha)
    return pozadi.presmeruj(uid, u["email"], f"/firmy/{fid}?tab=kredit",
                            "Lustrace v CRIBIS běží na pozadí – výsledek ukážou hodiny nahoře.")


@router.post("/firmy/{fid}/nezajimavy")
async def firma_nezajimavy(request: Request, fid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    """Ruční označení / zrušení „nezajímavý klient“ (štítek, firma neaktivní, upozornění u nové poptávky)."""
    from . import prohra
    f = await _form(request)
    with db.spojeni() as conn:
        if f.get("zrusit"):
            prohra.zrus_nezajimavy(conn, u["email"], fid)
            return _url(fid, "zaklad", "Označení „nezajímavý klient“ zrušeno – firma je zase aktivní")
        prohra.oznac_nezajimavy(conn, u["email"], fid, str(f.get("duvod") or "").strip() or "označeno ručně")
    return _url(fid, "zaklad", "Klient označen jako nezajímavý – firma je neaktivní")


@router.post("/firmy/{fid}/cribis/vazby")
async def firma_cribis_vazby(request: Request, fid: int, u=Depends(auth.prihlaseny)):
    """Diagram vazeb CRIBIS (vazby společností) – běží na pozadí, výsledek v Kredit a platby → Vazby společností."""
    from . import cribis, pozadi
    if not _muze_kredit(u):
        raise HTTPException(status_code=403, detail="Vazby z CRIBIS načítá jen uživatel se zvláštním právem kreditu.")
    if not cribis.zapnuto():
        raise HTTPException(status_code=503, detail="Napojení na CRIBIS není nastavené.")
    f = await _form(request)
    try:
        hloubka = int(f.get("hloubka") or 2)
    except ValueError:
        hloubka = 2
    with db.spojeni() as conn:
        z = conn.execute("SELECT nazev, ico FROM zakaznik WHERE id = %s", (fid,)).fetchone()
    if not z:
        raise HTTPException(status_code=404, detail="Firma neexistuje.")
    if not "".join(c for c in (z["ico"] or "") if c.isdigit()):
        raise HTTPException(status_code=400, detail="Firma nemá IČO – CRIBIS hledá vazby podle IČO.")
    cil = f"/firmy/{fid}?tab=kredit&vazby=1"

    def uloha(_uid):
        try:
            with db.spojeni() as conn:
                v = cribis.nacti_vazby(conn, u["email"], fid, hloubka)
        except Exception as e:                             # noqa: BLE001 – každá chyba do historie
            import logging
            logging.exception("Diagram vazeb CRIBIS firmy %s selhal", fid)
            text = str(e) if isinstance(e, cribis.ChybaCribis) else f"{type(e).__name__}: {str(e)[:300]}"
            with db.spojeni() as conn:
                conn.execute("INSERT INTO cribis_vazby (zakaznik_id, ico, kdo, hloubka, stav, chyba, xml) VALUES "
                             "(%s, %s, %s, %s, 'chyba', %s, %s)", (fid, z["ico"] or "", u["email"], hloubka, text,
                                                                  getattr(e, "xml", "") or cribis.POSLEDNI_XML or None))
            raise HTTPException(status_code=502, detail=text)
        if v["stav"] == "nenalezeno":
            return cil, "CRIBIS subjekt s tímto IČO nenašel."
        return cil, f"Vazby načteny: {len(v['subjekty'])} subjektů, {len(v['vazby'])} vazeb."
    uid = pozadi.spust(u["email"], "cribis", f"Vazby CRIBIS – {z['nazev']}", uloha)
    return pozadi.presmeruj(uid, u["email"], cil, "Vazby z CRIBIS se načítají na pozadí – výsledek ukážou hodiny nahoře.")


@router.post("/firmy/{fid}/cenik")
async def firma_cenik(request: Request, fid: int, u=Depends(auth.prihlaseny)):
    if not _muze_kredit(u):
        raise HTTPException(status_code=403, detail="Ceník firmy mění jen uživatel se zvláštním právem.")
    f = await _form(request)
    with db.spojeni() as conn:
        firmy.uloz_pole(conn, u["email"], fid, firmy.cenik_data(conn, f), akce="cenik")
    return _url(fid, "cenik", "Ceník uložen")


@router.post("/firmy/{fid}/dokument")
async def firma_dokument(fid: int, soubor: UploadFile = File(...), druh: str = Form("jine"), popis: str = Form(""),
                         u=Depends(auth.pravo("zakaznici", "zapis"))):
    obsah = await soubor.read()
    with db.spojeni() as conn:
        firmy.dokument_uloz(conn, u["email"], fid, soubor.filename, soubor.content_type, obsah, druh, popis)
    return _url(fid, "dokumenty", "Dokument nahrán")


@router.get("/firmy/{fid}/dokument/{did}")
def firma_dokument_stahni(fid: int, did: str, u=Depends(auth.pravo("zakaznici", "cteni"))):
    with db.spojeni() as conn:
        r = firmy.dokument(conn, fid, did)
    inline = r["mime"] in ("application/pdf", "image/jpeg", "image/png", "image/webp")
    return Response(bytes(r["obsah"]), media_type=r["mime"], headers={
        "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(r['nazev'])}",
        "X-Content-Type-Options": "nosniff"})


@router.post("/firmy/{fid}/dokument/{did}/smazat")
def firma_dokument_smazat(fid: int, did: str, u=Depends(auth.pravo("zakaznici", "mazani"))):
    with db.spojeni() as conn:
        firmy.dokument_smaz(conn, u["email"], fid, did)
    return _url(fid, "dokumenty", "Dokument smazán")


# --- osoby

@router.get("/osoby")
def osoby_seznam(request: Request, q: str = "", neaktivni: str = "", kos: str = "", zprava: str = "",
                 u=Depends(auth.pravo("zakaznici", "cteni"))):
    kos = bool(kos) and hromadne.je_admin(u)
    slozka = "kos" if kos else ("vse" if neaktivni else "")
    with db.spojeni() as conn:
        seznam = firmy.osoby_seznam(conn, q, slozka=slozka)
        v_kosi = conn.execute("SELECT count(*) AS n FROM osoba WHERE smazano IS NOT NULL").fetchone()["n"]
    return _stranka(request, "osoby.html", u, seznam=seznam, q=q, neaktivni=neaktivni, kos=kos, v_kosi=v_kosi,
                    zprava=zprava, slozka=slozka)


@router.get("/osoby/{oid}")
def osoba_karta(request: Request, oid: int, zprava: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    with db.spojeni() as conn:
        o = firmy.osoba(conn, oid)
        vazby = firmy.vazby_osoby(conn, oid)
        historie = conn.execute("SELECT * FROM audit WHERE objekt = 'osoba' AND objekt_id = %s ORDER BY kdy DESC "
                                "LIMIT 100", (str(oid),)).fetchall()
    return _stranka(request, "osoba.html", u, o=o, vazby=vazby, historie=historie, zprava=zprava,
                    muze_upravit=prava.smi(u, "zakaznici", "uprava"))


@router.post("/osoby/{oid}")
async def osoba_uloz(request: Request, oid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        firmy.osoba_uprav(conn, u["email"], oid, firmy.osoba_data(f))
    return _zpet(f"/osoby/{oid}", "Uloženo")


@router.post("/osoby/{oid}/firma")
async def osoba_k_firme(request: Request, oid: int, u=Depends(auth.pravo("zakaznici", "uprava"))):
    f = await _form(request)
    if not (f.get("firma_id") or "").isdigit():
        raise HTTPException(status_code=400, detail="Vyberte firmu.")
    with db.spojeni() as conn:
        firmy.vazba_pridej(conn, u["email"], int(f["firma_id"]), oid, firmy.vazba_data(f))
    return _zpet(f"/osoby/{oid}", "Osoba přidána k firmě")


@router.get("/chaty")
def chaty(request: Request, q: str = "", u=Depends(auth.pravo("zakaznici", "cteni"))):
    from . import chat_z_webu
    with db.spojeni() as conn:
        x = chat_z_webu.seznam(conn, q.strip())
    return _stranka(request, "chaty.html", u, chaty=x, q=q)


@router.get("/nastaveni/cribis")
def nastaveni_cribis(request: Request, overit: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    """Stav napojení CRIBIS, ověření spojení a zbývajícího kreditu, poslední lustrace."""
    from . import cribis
    stav, chyba = None, ""
    if overit and cribis.zapnuto():
        try:
            stav = cribis.over_uzivatele()
        except cribis.ChybaCribis as e:
            chyba = str(e)
    with db.spojeni() as conn:
        posledni = conn.execute("SELECT l.*, z.nazev FROM cribis_lustrace l JOIN zakaznik z ON z.id = l.zakaznik_id "
                                "ORDER BY l.id DESC LIMIT 30").fetchall()
        dnes = conn.execute("SELECT count(*) FILTER (WHERE stav <> 'chyba') AS n, count(*) FILTER (WHERE automaticky "
                            "AND stav <> 'chyba') AS a FROM cribis_lustrace WHERE kdy > now() - interval '30 days'").fetchone()
        interval = int(pravidla.hodnota("cribis_kontrola", "interval_dni") or 90)
        zahrnuto = conn.execute(
            "SELECT count(*) AS n, count(*) FILTER (WHERE cribis_overeno IS NULL OR cribis_overeno < now() - make_interval(days => %s)) AS po "
            "FROM zakaznik WHERE cribis_lustrovat AND smazano IS NULL AND aktivni AND anonymizovano IS NULL", (interval,)).fetchone()
    return _stranka(request, "nastaveni_cribis.html", u, zapnuto=cribis.zapnuto(), stav=stav, chyba=chyba,
                    posledni=posledni, za30=dnes, zahrnuto=zahrnuto, uzivatel=os.environ.get("CRIBIS_UZIVATEL", ""),
                    dnes=__import__("datetime").date.today().isoformat(),
                    automaticky=pravidla.plati("cribis_kontrola") and pravidla.hodnota("cribis_kontrola", "automaticky"))


@router.get("/nastaveni/cribis/{lid}/odpoved")
def nastaveni_cribis_odpoved(lid: int, u=Depends(auth.pravo("sprava", "cteni"))):
    """Surová odpověď CRIF k lustraci (k dohledání chyb; neobsahuje přihlašovací údaje)."""
    with db.spojeni() as conn:
        r = conn.execute("SELECT xml FROM cribis_lustrace WHERE id = %s", (lid,)).fetchone()
    if not r or not r["xml"]:
        raise HTTPException(status_code=404, detail="K této lustraci není uložená odpověď.")
    return Response(r["xml"], media_type="text/plain; charset=utf-8")
