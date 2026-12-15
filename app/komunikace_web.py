"""SMS (/sms), marketingové kampaně (/marketing), veřejné odkazy příjemců (/m/…) a zpracování fronty
(/api/fronta/zpracuj – plánovač každou minutu, klíč x-wfk-token; ručně tlačítkem „Zpracovat frontu“)."""
import datetime as dt
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import aktivity, auth, brany, db, kategorie, marketing, newsletter, prava, pravidla
from . import sms as smsm
from .prijem_web import _over_klic, zaklad_url
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()
PIXEL = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
         b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


# --- zpracování fronty

def zpracuj_vse(conn):
    from . import montaze
    vysledek = {"montaze_lhuty": montaze.zpracuj_lhuty(conn)}      # další četa dostane SMS hned v tomto běhu
    vysledek["sms_odeslano"], vysledek["sms_chyb"], vysledek["sms_odlozeno"] = smsm.zpracuj_frontu(conn)
    vysledek["kampane_odeslano"], vysledek["kampane_chyb"] = marketing.zpracuj(conn)
    vysledek["sms_doruceno"], vysledek["sms_prijato"] = smsm.aktualizuj_stavy(conn)
    vysledek["pripominek"] = pripominky(conn)
    from . import cribis
    try:
        with conn.transaction():
            vysledek["cribis"] = cribis.automaticka_kontrola(conn)
    except Exception:                                    # noqa: BLE001 – lustrace nesmí shodit frontu
        import logging
        logging.exception("Automatická lustrace CRIBIS selhala")
        vysledek["cribis"] = 0
    return vysledek


def synchronizace_m365():
    """Pošta a kalendář z Microsoft 365 – po frontě, každá schránka ve vlastní transakci; chyba nic neshodí."""
    from . import m365
    try:
        return m365.synchronizuj()
    except Exception as e:                               # noqa: BLE001
        import logging
        logging.exception("Synchronizace Microsoft 365 selhala")
        return {"chyba": str(e)[:200]}


def pripominky(conn):
    """Připomínky úkolů a událostí: e-mail řešiteli (Microsoft 365), SMS na telefon uživatele."""
    n = 0
    for a in aktivity.k_pripomenuti(conn):
        kanaly = set(a["pripomenout_kanaly"] or [])
        cas = a["zacatek"].astimezone(pravidla.PRAHA).strftime("%-d. %-m. %Y %H:%M") if a["zacatek"] else ""
        text = f"{'Úkol' if a['druh'] == 'ukol' else 'Událost'}: {a['nazev']} – {cas}" + (f", {a['misto']}" if a["misto"] else "")
        hotovo = False
        if "email" in kanaly and brany.graph_zapnuto():
            try:
                brany.email_odesli(brany.sestav_email(a["resitel"], f"Připomínka: {a['nazev']}",
                                                      f"<p>{text}</p><p>{a['popis'] or ''}</p>", text, "WOOD FORTE ERP"))
                conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'pripominka')",
                             (a["resitel"], a["nazev"]))
                hotovo = True
            except brany.ChybaBrany as e:
                conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel, chyba) VALUES (%s, %s, 'pripominka', %s)",
                             (a["resitel"], a["nazev"], str(e)[:500]))
        if "sms" in kanaly:
            tel = conn.execute("SELECT telefon FROM uzivatel WHERE email = %s", (a["resitel"],)).fetchone()
            if tel and smsm.telefon(tel["telefon"]):
                smsm.zarad(conn, "pripominka", tel["telefon"], text[:300], ucel="pripominka")
                hotovo = True
        stara = a["zacatek"] and a["zacatek"] < dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
        if hotovo or not kanaly or stara:            # bez brány čeká, prošlé o den se už neposílají
            aktivity.oznac_pripomenuto(conn, a["id"])
            n += 1
    return n


@router.post("/api/fronta/zpracuj")
def api_zpracuj(request: Request):
    _over_klic(request)
    with db.spojeni() as conn:
        v = zpracuj_vse(conn)
    v["m365"] = synchronizace_m365()
    return v


@router.post("/sms/zpracovat")
async def sms_zpracovat_rucne(request: Request, u=Depends(auth.pravo("sms", "zapis"))):
    f = await _form(request)
    zpet = f.get("zpet") if (f.get("zpet") or "").startswith("/") and not (f.get("zpet") or "").startswith("//") else "/sms"
    try:
        with db.spojeni() as conn:
            v = zpracuj_vse(conn)
    except Exception as e:                               # noqa: BLE001 – ukázat důvod místo „Internal Server Error“
        import logging
        logging.exception("Zpracování fronty selhalo")
        return _zpet(zpet, f"Zpracování fronty selhalo: {type(e).__name__}: {str(e)[:300]}")
    return _zpet(zpet, f"Fronta zpracována: SMS odesláno {v['sms_odeslano']}, e-mailů z kampaní {v['kampane_odeslano']}"
                 + (f", chyb {v['sms_chyb'] + v['kampane_chyb']}" if v['sms_chyb'] + v['kampane_chyb'] else ""))


# --- SMS

@router.get("/sms")
def sms_stranka(request: Request, smer: str = "out", stav: str = "", q: str = "", telefon: str = "", firma: str = "",
                zprava: str = "", u=Depends(auth.pravo("sms", "cteni"))):
    with db.spojeni() as conn:
        seznam = smsm.seznam(conn, "in" if smer == "in" else "out", stav, q.strip())
        sablony = smsm.sablony(conn, jen_aktivni=False)
        neprectene = smsm.neprectene(conn)
        fronta = conn.execute("SELECT count(*) AS n FROM sms_zprava WHERE stav = 'fronta'").fetchone()["n"]
        predvyplneno = {"telefon": telefon, "firma_id": firma}
        if firma.isdigit():
            r = conn.execute("SELECT id, nazev, telefon FROM zakaznik WHERE id = %s", (int(firma),)).fetchone()
            if r:
                predvyplneno.update(firma_nazev=r["nazev"], telefon=telefon or r["telefon"])
        autor = smsm.autor_sms(conn, u["email"])
    smi, kdy = pravidla.sms_okno()
    podpisy = {"firma": smsm.podpis(), "osobni": smsm.podpis(autor),
               "predvybrat": pravidla.plati("sms_podpis") and pravidla.hodnota("sms_podpis", "osobni_vychozi"),
               "bez_telefonu": not autor["telefon"]}
    return _stranka(request, "sms.html", u, podpisy=podpisy, seznam=seznam, sablony=sablony, smer=smer, stav=stav, q=q, zprava=zprava,
                    neprectene=neprectene, fronta=fronta, STAVY_S=smsm.STAVY, UCELY=smsm.UCELY, sms_smi=smi, sms_kdy=kdy,
                    predvyplneno=predvyplneno, brana=brany.gosms_zapnuto(), muze_zapis=prava.smi(u, "sms", "zapis"),
                    muze_uprava=prava.smi(u, "sms", "uprava"), muze_mazat=prava.smi(u, "sms", "mazani"))


@router.post("/sms/odeslat")
async def sms_odeslat(request: Request, u=Depends(auth.pravo("sms", "zapis"))):
    f = await _form(request)
    zpet = f.get("zpet") if (f.get("zpet") or "").startswith("/") and not (f.get("zpet") or "").startswith("//") else "/sms"
    with db.spojeni() as conn:
        firma_id = int(f["firma_id"]) if (f.get("firma_id") or "").isdigit() else None
        osoba_id = int(f["osoba_id"]) if (f.get("osoba_id") or "").isdigit() else None
        if not firma_id:
            firma_id, osoba_id2 = smsm.firma_dle_telefonu(conn, f.get("telefon") or "")
            osoba_id = osoba_id or osoba_id2
        autor = smsm.autor_sms(conn, u["email"]) if f.get("osobni_podpis") == "1" else None
        sid = smsm.zarad(conn, u["email"], f.get("telefon"), f.get("text"), "obchodni", firma_id, osoba_id, autor=autor)
        z = smsm.zprava(conn, sid)
    kdy = z["naplanovano"].astimezone(pravidla.PRAHA)
    hned = kdy <= dt.datetime.now(pravidla.PRAHA) + dt.timedelta(minutes=1)
    return _zpet(zpet, "SMS zařazena – odejde " + ("hned při zpracování fronty" if hned else
                                                   f"{kdy.strftime('%-d. %-m. v %H:%M')} (pravidlo času odesílání)"))


@router.post("/sms/{sid}/zrusit")
def sms_zrusit(sid: int, u=Depends(auth.pravo("sms", "mazani"))):
    with db.spojeni() as conn:
        smsm.zrus(conn, u["email"], sid)
    return _zpet("/sms", "SMS zrušena")


@router.post("/sms/{sid}/znovu")
def sms_znovu(sid: int, u=Depends(auth.pravo("sms", "zapis"))):
    with db.spojeni() as conn:
        smsm.znovu(conn, u["email"], sid)
    return _zpet("/sms", "SMS znovu ve frontě")


@router.post("/sms/{sid}/precteno")
def sms_precteno(sid: int, u=Depends(auth.pravo("sms", "cteni"))):
    with db.spojeni() as conn:
        smsm.precteno(conn, sid)
    return _zpet("/sms?smer=in")


@router.post("/sms/sablona")
async def sms_sablona(request: Request, u=Depends(auth.pravo("sms", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        smsm.sablona_uloz(conn, u["email"], f, int(f["sid"]) if (f.get("sid") or "").isdigit() else None)
    return _zpet("/sms?smer=sablony", "Šablona uložena")


# --- marketing

def _ctx(conn, u):
    from . import ceniky
    return {"STAVY_K": marketing.STAVY, "KOMU": marketing.KOMU, "TYPY": newsletter.TYPY,
            "vztahy": kategorie.hodnoty(conn, "vztah_firmy"), "skupiny": marketing.skupiny(conn),
            "hladiny": ceniky.hladiny_pro_vyber(conn), "graph": brany.graph_zapnuto(), "gosms": brany.gosms_zapnuto(),
            "schranka": brany.schranka(), "muze_zapis": prava.smi(u, "marketing", "zapis"),
            "muze_uprava": prava.smi(u, "marketing", "uprava"), "muze_mazat": prava.smi(u, "marketing", "mazani")}


@router.get("/marketing")
def kampane(request: Request, zprava: str = "", u=Depends(auth.pravo("marketing", "cteni"))):
    with db.spojeni() as conn:
        seznam = marketing.kampane(conn)
        ctx = _ctx(conn, u)
    return _stranka(request, "kampane.html", u, seznam=seznam, zprava=zprava, **ctx)


@router.post("/marketing/nova")
async def kampan_nova(request: Request, u=Depends(auth.pravo("marketing", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        cid = marketing.zaloz(conn, u["email"], f.get("nazev"), f.get("kanal") or "email")
    return _zpet(f"/marketing/{cid}", "Kampaň založena – vyberte příjemce a připravte obsah")


@router.get("/marketing/skupiny")
def skupiny(request: Request, sid: str = "", zprava: str = "", u=Depends(auth.pravo("marketing", "cteni"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, u)
        vybrana = next((s for s in ctx["skupiny"] if str(s["id"]) == sid), None)
        clenove = marketing.clenove(conn, vybrana["id"]) if vybrana else []
    return _stranka(request, "marketing_skupiny.html", u, vybrana=vybrana, clenove=clenove, zprava=zprava, **ctx)


@router.post("/marketing/skupiny")
async def skupina_uloz(request: Request, u=Depends(auth.pravo("marketing", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        sid = marketing.skupina_uloz(conn, u["email"], f, int(f["sid"]) if (f.get("sid") or "").isdigit() else None)
    return _zpet(f"/marketing/skupiny?sid={sid}", "Skupina uložena")


@router.post("/marketing/skupiny/{sid}/clen")
async def skupina_clen(request: Request, sid: int, u=Depends(auth.pravo("marketing", "zapis"))):
    f = await _form(request)
    if not (f.get("firma_id") or "").isdigit():
        raise HTTPException(status_code=400, detail="Vyberte firmu.")
    with db.spojeni() as conn:
        marketing.clen(conn, u["email"], sid, int(f["firma_id"]), pridat=f.get("akce") != "odebrat")
    return _zpet(f"/marketing/skupiny?sid={sid}", "Uloženo")


@router.get("/marketing/odhlaseni")
def odhlaseni(request: Request, q: str = "", zprava: str = "", u=Depends(auth.pravo("marketing", "cteni"))):
    with db.spojeni() as conn:
        seznam, souhlasy = marketing.odhlaseni(conn, q.strip()), marketing.souhlasy(conn, q.strip())
        ctx = _ctx(conn, u)
    return _stranka(request, "marketing_odhlaseni.html", u, seznam=seznam, souhlasy=souhlasy, q=q, zprava=zprava, **ctx)


@router.post("/marketing/souhlas")
async def souhlas(request: Request, u=Depends(auth.pravo("marketing", "zapis"))):
    f = await _form(request)
    zpet = f.get("zpet") if (f.get("zpet") or "").startswith("/") and not (f.get("zpet") or "").startswith("//") \
        else "/marketing/odhlaseni"
    with db.spojeni() as conn:
        if f.get("akce") == "odhlasit":
            marketing.odhlas(conn, f.get("kanal") or "email", f.get("adresa"), "ručně", kdo=u["email"])
        elif f.get("akce") == "zrusit_odhlaseni":
            prava.over(u, "marketing", "mazani")
            marketing.zrus_odhlaseni(conn, u["email"], f.get("kanal") or "email", f.get("adresa") or "")
        else:
            marketing.souhlas(conn, u["email"], f.get("kanal") or "email", f.get("adresa"), f.get("zdroj") or "",
                              udelen=f.get("akce") != "odebrat")
    return _zpet(zpet, "Uloženo")


@router.get("/marketing/{cid}")
def kampan_detail(request: Request, cid: int, tab: str = "", zprava: str = "", u=Depends(auth.pravo("marketing", "cteni"))):
    with db.spojeni() as conn:
        k = marketing.kampan(conn, cid)
        ctx = _ctx(conn, u)
        upravitelna = k["stav"] in ("koncept", "naplanovano")
        kand = marketing.kandidati(conn, k) if upravitelna else []
        prij = [] if upravitelna else marketing.prijemci(conn, cid)
        stat = marketing.statistiky(conn, cid)
        firmy_seg = conn.execute("SELECT id, nazev FROM zakaznik WHERE id = ANY(%s) ORDER BY nazev",
                                 ((k["segment"] or {}).get("firmy") or [],)).fetchall()
        produkty_vyber = [dict(r) for r in conn.execute(
            "SELECT id, kod, nazev FROM skladova_karta WHERE aktivni AND prodejni ORDER BY kod").fetchall()]
    tab = tab or ("vysledky" if not upravitelna else "prijemci")
    return _stranka(request, "kampan.html", u, k=k, kand=kand, prij=prij, stat=stat, tab=tab, zprava=zprava,
                    upravitelna=upravitelna, firmy_seg=firmy_seg, produkty_vyber=produkty_vyber,
                    bloky_json=json.dumps(k["bloky"], ensure_ascii=False), pocet_sms=smsm.pocet_sms(marketing.sms_text(k)),
                    **ctx)


@router.post("/marketing/{cid}/prijemci")
async def kampan_prijemci(request: Request, cid: int, u=Depends(auth.pravo("marketing", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        marketing.uloz_segment(conn, u["email"], cid, f)
    return _zpet(f"/marketing/{cid}?tab=prijemci", "Příjemci uloženi")


@router.post("/marketing/{cid}/obsah")
async def kampan_obsah(request: Request, cid: int, u=Depends(auth.pravo("marketing", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        marketing.uloz_obsah(conn, u["email"], cid, f)
    return _zpet(f"/marketing/{cid}?tab={'nahled' if f.get('a_nahled') else 'obsah'}", "Obsah uložen")


@router.get("/marketing/{cid}/nahled")
def kampan_nahled(request: Request, cid: int, u=Depends(auth.pravo("marketing", "cteni"))):
    with db.spojeni() as conn:
        k = marketing.kampan(conn, cid)
        h, _ = marketing.vykresli(conn, k, zaklad_url(request), {"jmeno": "Jan Novák", "firma": "Stavby Novák s.r.o.",
                                                                 "token": "nahled", "duvod": "zakaznik"})
    return HTMLResponse(h, headers={"X-Frame-Options": "SAMEORIGIN",
                                    "Content-Security-Policy": "script-src 'none'; frame-ancestors 'self'"})


@router.post("/marketing/{cid}/test")
async def kampan_test(request: Request, cid: int, u=Depends(auth.pravo("marketing", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        marketing.test(conn, u["email"], cid, f.get("komu") or u["email"], zaklad_url(request))
    return _zpet(f"/marketing/{cid}?tab=nahled", f"Test odeslán na {f.get('komu') or u['email']}")


@router.post("/marketing/{cid}/spustit")
async def kampan_spustit(request: Request, cid: int, u=Depends(auth.pravo("marketing", "uprava"))):
    f = await _form(request)
    kdy = None
    if (f.get("kdy") or "").strip():
        try:
            kdy = dt.datetime.fromisoformat(f["kdy"]).replace(tzinfo=pravidla.PRAHA)
        except ValueError:
            raise HTTPException(status_code=400, detail="Neplatný čas odeslání.")
    if not f.get("potvrzeno"):
        raise HTTPException(status_code=400, detail="Potvrďte odeslání zaškrtnutím.")
    with db.spojeni() as conn:
        marketing.spust(conn, u["email"], cid, zaklad_url(request), kdy)
    return _zpet(f"/marketing/{cid}?tab=vysledky", "Kampaň naplánována" if kdy else
                 "Kampaň spuštěna – odesílá se po dávkách při zpracování fronty")


@router.post("/marketing/{cid}/zrusit")
def kampan_zrusit(cid: int, u=Depends(auth.pravo("marketing", "mazani"))):
    with db.spojeni() as conn:
        marketing.zrus(conn, u["email"], cid)
    return _zpet(f"/marketing/{cid}", "Kampaň zrušena")


@router.post("/marketing/{cid}/kopie")
def kampan_kopie(cid: int, u=Depends(auth.pravo("marketing", "zapis"))):
    with db.spojeni() as conn:
        nid = marketing.kopie(conn, u["email"], cid)
    return _zpet(f"/marketing/{nid}", "Kopie kampaně – upravte a odešlete")


# --- veřejné odkazy příjemců (bez přihlášení)

def _verejna(nadpis, text, formular=""):
    return HTMLResponse(f"""<!DOCTYPE html><html lang="cs"><head><meta charset="utf-8"><meta name="viewport"
content="width=device-width,initial-scale=1"><title>{nadpis}</title><meta name="robots" content="noindex"></head>
<body style="margin:0;background:#eef3f8;font-family:Arial,Helvetica,sans-serif;color:#1d2733">
<div style="max-width:520px;margin:48px auto;background:#fff;border-radius:12px;overflow:hidden">
<div style="background:#0f70b7;color:#fff;padding:18px 26px;font-weight:bold;font-size:18px">WOOD FORTE</div>
<div style="padding:26px"><h1 style="font-size:22px;margin:0 0 12px">{nadpis}</h1><p style="line-height:1.5">{text}</p>{formular}</div>
</div></body></html>""")


@router.get("/m/o/{token}")
def verejne_odhlaseni(token: str):
    with db.spojeni() as conn:
        p = marketing.prijemce_tokenu(conn, token)
    if p is None:
        return _verejna("Odkaz neplatí", "Odkaz pro odhlášení je neplatný nebo vypršel.")
    if p["odhlaseno"]:
        return _verejna("Jste odhlášeni", "Další obchodní sdělení od nás už nedostanete.")
    import html as H
    return _verejna("Odhlášení odběru", f"Opravdu nechcete dostávat obchodní sdělení na adresu <b>{H.escape(p['adresa'])}</b>?",
                    f'<form method="post"><button style="background:#0f70b7;color:#fff;border:0;border-radius:8px;'
                    f'padding:12px 22px;font-size:15px;cursor:pointer">Ano, odhlásit</button></form>')


@router.post("/m/o/{token}")
async def verejne_odhlaseni_potvrdit(request: Request, token: str):
    """Potvrzení z formuláře i odhlášení jedním klikem (RFC 8058: POST List-Unsubscribe=One-Click)."""
    telo = (await request.body()).decode("utf-8", "ignore")
    zdroj = "jedním klikem" if "List-Unsubscribe=One-Click" in telo else "odkaz v e-mailu"
    with db.spojeni() as conn:
        p = marketing.odhlas_token(conn, token, zdroj)
    if p is None:
        return _verejna("Odkaz neplatí", "Odkaz pro odhlášení je neplatný nebo vypršel.")
    return _verejna("Odhlášení proběhlo", "Děkujeme, další obchodní sdělení od nás už nedostanete.")


@router.get("/m/p/{token}.gif")
def verejne_otevreni(token: str):
    with db.spojeni() as conn:
        marketing.otevreni(conn, token)
    return Response(PIXEL, media_type="image/gif", headers={"Cache-Control": "no-store"})


@router.get("/m/k/{token}")
def verejny_klik(token: str, u: str = "", s: str = ""):
    import hmac
    if not u.startswith(("http://", "https://")) or not hmac.compare_digest(s, newsletter.podpis(token, u)):
        raise HTTPException(status_code=404, detail="Odkaz neplatí.")
    with db.spojeni() as conn:
        marketing.klik(conn, token, u)
    return RedirectResponse(u, status_code=302)


@router.get("/m/v/{token}")
def verejne_v_prohlizeci(request: Request, token: str):
    with db.spojeni() as conn:
        p = marketing.prijemce_tokenu(conn, token)
        if p is None:
            raise HTTPException(status_code=404, detail="Odkaz neplatí.")
        k = marketing.kampan(conn, p["kampan_id"])
        h, _ = marketing.vykresli(conn, k, p["verejna_adresa"] or zaklad_url(request),
                                  {"jmeno": p["jmeno"], "firma": "", "token": token, "duvod": p["duvod"]})
    return HTMLResponse(h, headers={"Content-Security-Policy": "script-src 'none'"})


@router.get("/m/logo")
def verejne_logo():
    from . import nastaveni_firmy
    with db.spojeni() as conn:
        data = nastaveni_firmy.obrazek(conn, "logo")
    if not data:
        raise HTTPException(status_code=404, detail="Logo není nahrané.")
    mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    return Response(data, media_type=mime, headers={"Cache-Control": "public, max-age=86400"})


@router.get("/m/produkt/{kid}")
def verejny_obrazek_produktu(kid: int):
    """Hlavní obrázek prodejního produktu pro e-maily (jen aktivní prodejní produkty)."""
    with db.spojeni() as conn:
        o = conn.execute("SELECT o.mime, o.data FROM karta_obrazek o JOIN skladova_karta k ON k.id = o.karta_id "
                         "WHERE o.karta_id = %s AND k.aktivni AND k.prodejni", (kid,)).fetchone()
    if o is None:
        raise HTTPException(status_code=404, detail="Obrázek není.")
    return Response(bytes(o["data"]), media_type=o["mime"], headers={"Cache-Control": "public, max-age=86400"})

