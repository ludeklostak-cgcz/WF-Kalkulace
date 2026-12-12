"""Smlouvy (/smlouvy), vzory smluv (/smlouvy/vzory), předávací protokoly a dodací listy (/protokoly)."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response

from . import auth, db, prava, protokoly as pk, smlouvy as sm
from . import smlouvy_knihovna as kn
from .sklad_web import _stranka, _zpet

router = APIRouter()
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _kontext(u):
    return {"DRUHY": kn.DRUHY, "STAVY": sm.STAVY, "KONCEPTY": sm.KONCEPTY, "RIMSKE": sm.RIMSKE, "KONCEPTY_POPIS": kn.KONCEPTY_POPIS,
            "muze_zapis": prava.smi(u, "smlouvy", "zapis"), "muze_uprava": prava.smi(u, "smlouvy", "uprava"),
            "muze_mazani": prava.smi(u, "smlouvy", "mazani")}


def _disp(nazev):
    return f"attachment; filename*=UTF-8''{quote(nazev)}"


# ---------------- smlouvy ----------------

@router.get("/smlouvy")
def smlouvy_seznam(request: Request, stav: str = "", druh: str = "", q: str = "", zprava: str = "",
                   u=Depends(auth.pravo("smlouvy", "cteni"))):
    with db.spojeni() as conn:
        s = sm.seznam(conn, stav, druh, q.strip())
    return _stranka(request, "smlouvy.html", u, seznam=s, stav=stav, druh=druh, q=q, zprava=zprava, **_kontext(u))


@router.post("/smlouvy/nova")
async def smlouva_nova(request: Request, u=Depends(auth.pravo("smlouvy", "zapis"))):
    f = await request.form()
    druh = f.get("druh") or "sod"
    with db.spojeni() as conn:
        if f.get("vzor"):
            druh = sm.vzor(conn, f["vzor"])["druh"]
        zakazka_id = zakaznik_id = None
        if f.get("zakazka"):
            z = conn.execute("SELECT z.id, p.zakaznik_id FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                             "WHERE z.cislo = %s", (f["zakazka"],)).fetchone()
            if not z:
                raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
            zakazka_id, zakaznik_id = z["id"], z["zakaznik_id"]
        elif f.get("zakaznik_id"):
            zakaznik_id = int(f["zakaznik_id"])
        if druh != "dodatek" and not zakaznik_id:
            raise HTTPException(status_code=400, detail="Smlouva potřebuje zakázku nebo firmu.")
        s = sm.zaloz(conn, u["email"], druh, zakaznik_id, zakazka_id, nadrazena_cislo=f.get("nadrazena"),
                     koncept=f.get("koncept") or None, vzor_kod=f.get("vzor") or None)
    return _zpet(f"/smlouvy/{s['cislo']}", f"{kn.DRUHY[s['druh']]} {s['cislo']} založena – zkontrolujte pasáže a údaje")


@router.get("/smlouvy/pasaze")
def pasaze_stare():
    return RedirectResponse("/smlouvy/vzory", status_code=303)


@router.get("/smlouvy/vzory")
def vzory_stranka(request: Request, vzor: str = "", zal: str = "obsah", zprava: str = "",
                  u=Depends(auth.pravo("smlouvy", "cteni"))):
    with db.spojeni() as conn:
        vse = sm.vzory(conn)
        v = sm.vzor(conn, vzor) if vzor else (vse[0] if vse else None)
        pasaze = sm.pasaze_vzoru(conn, v) if v else []
        nahled = sm.nahled_html(sm.vzor_jako_smlouva(conn, v), cisla=True) if v and zal == "nahled" else ""
    vychozi = {p["kod"]: p for p in kn.pasaze_vzoru(v["druh"], v["koncept"])} if v else {}
    return _stranka(request, "smlouvy_vzory.html", u, vzory=vse, v=v, pasaze=pasaze, zal=zal, nahled=nahled,
                    vychozi=vychozi, zprava=zprava, UDAJE=kn.UDAJE, **_kontext(u))


def _na_vzor(kod, zprava, kotva=""):
    return RedirectResponse(f"/smlouvy/vzory?vzor={quote(kod)}&zprava={quote(zprava)}{kotva}", status_code=303)


@router.post("/smlouvy/vzory/novy")
async def vzor_novy(request: Request, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        kod = sm.kopiruj_vzor(conn, u["email"], f.get("z_vzoru") or "", f.get("nazev") or "")
    return RedirectResponse(f"/smlouvy/vzory?vzor={quote(kod)}&zal=nastaveni&zprava=Vzor+založen+jako+kopie", status_code=303)


@router.post("/smlouvy/vzory/{kod}")
async def vzor_uloz(request: Request, kod: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        sm.uloz_vzor(conn, u["email"], kod, dict(f))
    return RedirectResponse(f"/smlouvy/vzory?vzor={quote(kod)}&zal=nastaveni&zprava=Vzor+uložen", status_code=303)


@router.post("/smlouvy/vzory/{kod}/pasaz")
async def vzor_pasaz(request: Request, kod: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        if f.get("akce") == "vychozi":
            sm.obnov_vychozi_pasaz(conn, u["email"], kod, f["kod"])
            return _na_vzor(kod, "Vrácen výchozí text", f"#p-{f['kod']}")
        pk_ = sm.uloz_pasaz(conn, u["email"], kod, f.get("kod") or "", {
            "nazev": f.get("nazev"), "text": f.get("text"), "clanek": f.get("clanek"), "poradi": f.get("poradi"),
            "vychozi": f.get("rezim") in ("povinna", "zapnuta"), "povinna": f.get("rezim") == "povinna",
            "aktivni": f.get("akce") != "vyradit" and (f.get("akce") == "vratit" or f.get("aktivni", "1") == "1")})
    zprava = {"vyradit": "Pasáž vyřazena", "vratit": "Pasáž vrácena do vzoru"}.get(f.get("akce"), "Pasáž uložena")
    return _na_vzor(kod, zprava, f"#p-{pk_}")


@router.post("/smlouvy/vzory/{kod}/clanek")
async def vzor_clanek(request: Request, kod: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        c = sm.uloz_clanek(conn, u["email"], kod, f.get("clanek") or "", f.get("nazev") or "")
    return _na_vzor(kod, "Článek uložen", f"#c-{c}")


@router.get("/smlouvy/{cislo}")
def smlouva_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("smlouvy", "cteni"))):
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
        if not s:
            raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
        dodatky = conn.execute("SELECT cislo, stav, vytvoreno FROM smlouva WHERE nadrazena_id = %s ORDER BY id",
                               (s["id"],)).fetchall()
        jine_vzory = [v for v in sm.vzory(conn, s["druh"], jen_aktivni=True) if v["kod"] != s["vzor"]]
    nadpis, pod, clanky, role = sm.struktura(s)
    udaje_pole = [(k, popis) for k, popis, druhy in kn.UDAJE if druhy == "vse" or s["druh"] in druhy.split()]
    data_js = json.dumps({**(s["udaje"] or {}), **sm.udaje_roli(s["druh"]), "cislo_smlouvy": s["cislo"]},
                         ensure_ascii=False).replace("<", "\\u003c")
    return _stranka(request, "smlouva.html", u, s=s, clanky=clanky, nahled=sm.nahled_html(s), udaje_pole=udaje_pole,
                    dodatky=dodatky, data_js=data_js, zprava=zprava, upravitelna=s["stav"] == "koncept",
                    jine_vzory=jine_vzory, CLANKY_SML=[c for c in (s["clanky"] or []) if c[0] != "strany"], **_kontext(u))


@router.post("/smlouvy/{cislo}")
async def smlouva_uloz(request: Request, cislo: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    zapnute = set(f.getlist("zapnuto"))
    texty = {k[5:]: v for k, v in f.items() if k.startswith("text_")}
    udaje = {k[2:]: v for k, v in f.items() if k.startswith("d_")}
    with db.spojeni() as conn:
        if f.get("akce") == "zmenit_vzor" and f.get("novy_vzor"):
            sm.zmen_vzor(conn, u["email"], cislo, f["novy_vzor"])
            return _zpet(f"/smlouvy/{cislo}", "Smlouva přestavěna podle nového vzoru")
        sm.uloz(conn, u["email"], cislo, zapnute, texty, udaje)
        if f.get("akce") == "obnovit" and f.get("kod"):
            sm.obnov_pasaz(conn, u["email"], cislo, f["kod"])
        if f.get("akce") == "pridat":
            sm.pridej_pasaz(conn, u["email"], cislo, f.get("nova_clanek") or "zaver", f.get("nova_nazev") or "",
                            f.get("nova_text") or "")
    return _zpet(f"/smlouvy/{cislo}", "Smlouva uložena")


@router.get("/smlouvy/{cislo}/soubor.{fmt}")
async def smlouva_soubor(cislo: str, fmt: str, u=Depends(auth.pravo("smlouvy", "cteni"))):
    if fmt not in ("docx", "pdf", "podepsana"):
        raise HTTPException(status_code=404)
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    if not s:
        raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
    if fmt == "podepsana":
        if not s["podepsany_soubor"]:
            raise HTTPException(status_code=404, detail="Podepsaná smlouva není nahraná.")
        return Response(bytes(s["podepsany_soubor"]), media_type=s["podepsany_mime"] or "application/octet-stream",
                        headers={"Content-Disposition": _disp(s["podepsany_nazev"] or f"{cislo}_podepsana.pdf")})
    obsah = sm.docx(s)
    if fmt == "pdf":
        from .nabidky import na_pdf
        obsah = await run_in_threadpool(na_pdf, obsah)
    return Response(obsah, media_type="application/pdf" if fmt == "pdf" else DOCX,
                    headers={"Content-Disposition": _disp(sm.soubor(s, fmt))})


@router.post("/smlouvy/{cislo}/stav")
async def smlouva_stav(request: Request, cislo: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    novy = f.get("stav")
    if novy == "zrusena" and not prava.smi(u, "smlouvy", "mazani"):
        raise HTTPException(status_code=403, detail="Nemáte právo rušit smlouvy.")
    soubor = None
    if novy == "podepsana":
        x = f.get("soubor")
        if x is None or not getattr(x, "filename", ""):
            raise HTTPException(status_code=400, detail="Vyberte soubor s podepsanou smlouvou.")
        data = await x.read()
        if len(data) > 25 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Soubor je větší než 25 MB.")
        soubor = (x.filename, x.content_type or "application/pdf", data)
    import datetime as dt
    podepsano = None
    if f.get("podepsano"):
        try:
            podepsano = dt.date.fromisoformat(f["podepsano"])
        except ValueError:
            raise HTTPException(status_code=400, detail="Neplatné datum podpisu.")
    with db.spojeni() as conn:
        sm.zmen_stav(conn, u["email"], cislo, novy, podepsano, soubor)
    return _zpet(f"/smlouvy/{cislo}", f"Stav: {sm.STAVY.get(novy, novy)}")


# ---------------- protokoly a dodací listy ----------------

def _kontext_p(u):
    return {"DRUHY_P": pk.DRUHY, "STAVY_P": pk.STAVY, "VYSLEDKY": pk.VYSLEDKY,
            "muze_zapis_p": prava.smi(u, "protokoly", "zapis"), "muze_uprava_p": prava.smi(u, "protokoly", "uprava"),
            "muze_mazani_p": prava.smi(u, "protokoly", "mazani")}


@router.get("/protokoly")
def protokoly_seznam(request: Request, druh: str = "", stav: str = "", q: str = "", zprava: str = "",
                     u=Depends(auth.pravo("protokoly", "cteni"))):
    with db.spojeni() as conn:
        s = pk.seznam(conn, druh, stav, q.strip())
    return _stranka(request, "protokoly.html", u, seznam=s, druh=druh, stav=stav, q=q, zprava=zprava, **_kontext_p(u))


@router.post("/protokoly/novy")
async def protokol_novy(request: Request, u=Depends(auth.pravo("protokoly", "zapis"))):
    f = await request.form()
    with db.spojeni() as conn:
        p = pk.zaloz(conn, u["email"], f.get("druh") or "predavaci", f.get("zakazka") or "")
    return _zpet(f"/protokoly/{p['cislo']}", f"{pk.DRUHY[p['druh']]} {p['cislo']} založen")


@router.get("/protokoly/{cislo}")
def protokol_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("protokoly", "cteni"))):
    with db.spojeni() as conn:
        p = pk.detail(conn, cislo)
        if not p:
            raise HTTPException(status_code=404, detail="Protokol nenalezen.")
        f = pk.fotky(conn, p["id"])
    import base64
    podpisy = {k: ("data:image/png;base64," + base64.b64encode(bytes(p[k])).decode()) if p[k] else ""
               for k in ("podpis_predal", "podpis_prevzal")}
    return _stranka(request, "protokol.html", u, p=p, fotky=f, podpisy=podpisy, zprava=zprava,
                    upravitelny=p["stav"] == "koncept" and prava.smi(u, "protokoly", "uprava"), **_kontext_p(u))


@router.post("/protokoly/{cislo}")
async def protokol_uloz(request: Request, cislo: str, u=Depends(auth.pravo("protokoly", "uprava"))):
    from .prijem_web import zaklad_url
    f = await request.form()
    with db.spojeni() as conn:
        pk.uloz(conn, u["email"], cislo, f)
        soubory = [(x.filename, x.content_type, await x.read()) for x in f.getlist("fotky") if getattr(x, "filename", "")]
        n = pk.pridej_fotky(conn, u["email"], cislo, soubory) if soubory else 0
        if f.get("akce") == "uzavrit":
            zprava = pk.uzavri(conn, u["email"], cislo, poslat=f.get("poslat") == "1", zaklad=zaklad_url(request))
        else:
            zprava = "Uloženo" + (f", přidáno fotek: {n}" if n else "")
    return _zpet(f"/protokoly/{cislo}", zprava)


@router.post("/protokoly/{cislo}/fotka/{fid}/smazat")
def protokol_foto_smaz(cislo: str, fid: int, u=Depends(auth.pravo("protokoly", "uprava"))):
    with db.spojeni() as conn:
        pk.smaz_fotku(conn, cislo, fid)
    return _zpet(f"/protokoly/{cislo}", "Fotka odebrána")


@router.get("/protokoly/{cislo}/fotka/{fid}")
def protokol_foto(cislo: str, fid: int, u=Depends(auth.pravo("protokoly", "cteni"))):
    with db.spojeni() as conn:
        x = pk.foto(conn, cislo, fid)
    return Response(bytes(x["data"]), media_type=x["mime"], headers={"Cache-Control": "private, max-age=3600"})


@router.get("/protokoly/{cislo}/pdf")
def protokol_pdf(cislo: str, u=Depends(auth.pravo("protokoly", "cteni"))):
    with db.spojeni() as conn:
        p = pk.detail(conn, cislo)
        if not p:
            raise HTTPException(status_code=404, detail="Protokol nenalezen.")
        data = bytes(p["pdf"]) if p["pdf"] else pk.pdf(conn, p)            # rozpracovaný = náhled
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(pk.DRUHY[p['druh']].replace(' ', '_') + '_' + cislo + '.pdf')}"})


@router.post("/protokoly/{cislo}/poslat")
def protokol_poslat(cislo: str, u=Depends(auth.pravo("protokoly", "uprava"))):
    with db.spojeni() as conn:
        ok = pk.posli(conn, u["email"], cislo)
    return _zpet(f"/protokoly/{cislo}", "PDF odesláno klientovi" if ok else "E-mail se nepodařilo odeslat (chybí adresa nebo Microsoft 365)")


@router.post("/protokoly/{cislo}/zrusit")
def protokol_zrusit(cislo: str, u=Depends(auth.pravo("protokoly", "mazani"))):
    with db.spojeni() as conn:
        pk.zrus(conn, u["email"], cislo)
    return _zpet(f"/protokoly/{cislo}", "Zrušeno")
