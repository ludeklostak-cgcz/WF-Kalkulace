"""Smlouvy (/smlouvy), knihovna pasáží (/smlouvy/pasaze), předávací protokoly a dodací listy (/protokoly)."""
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
    return {"DRUHY": kn.DRUHY, "STAVY": sm.STAVY, "KONCEPTY": sm.KONCEPTY, "CLANKY": kn.CLANKY,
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
                     koncept=f.get("koncept") or None)
    return _zpet(f"/smlouvy/{s['cislo']}", f"{kn.DRUHY[druh]} {s['cislo']} založena – zkontrolujte pasáže a údaje")


@router.get("/smlouvy/pasaze")
def pasaze(request: Request, druh: str = "sod", zprava: str = "", u=Depends(auth.pravo("smlouvy", "cteni"))):
    with db.spojeni() as conn:
        k = sm.knihovna(conn, druh if druh in kn.DRUHY else "sod")
    return _stranka(request, "smlouvy_pasaze.html", u, pasaze=k, druh=druh, zprava=zprava, **_kontext(u))


@router.post("/smlouvy/pasaze/uloz")
async def pasaz_uloz(request: Request, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        if f.get("akce") == "vychozi":
            p = sm.vychozi_text(f["kod"])
            if not p:
                raise HTTPException(status_code=404, detail="Pasáž nemá výchozí text.")
            kod = sm.uloz_pasaz(conn, u["email"], f["kod"], {**p, "aktivni": True})
        else:
            kod = sm.uloz_pasaz(conn, u["email"], f.get("kod") or f.get("novy_kod") or "", {
                "druhy": f.getlist("druhy"), "clanek": f.get("clanek"), "poradi": f.get("poradi"), "nazev": f.get("nazev"),
                "text": f.get("text"), "pro": f.get("pro"), "vychozi": f.get("vychozi") == "1",
                "povinna": f.get("povinna") == "1", "aktivni": f.get("aktivni") == "1"})
    return RedirectResponse(f"/smlouvy/pasaze?druh={quote(f.get('druh_zpet') or 'sod')}&zprava=Pasáž+uložena#p-{kod}",
                            status_code=303)


@router.get("/smlouvy/{cislo}")
def smlouva_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("smlouvy", "cteni"))):
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
        if not s:
            raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
        dodatky = conn.execute("SELECT cislo, stav, vytvoreno FROM smlouva WHERE nadrazena_id = %s ORDER BY id",
                               (s["id"],)).fetchall()
    nadpis, pod, clanky, role = sm.struktura(s)
    udaje_pole = [(k, popis) for k, popis, druhy in kn.UDAJE if druhy == "vse" or s["druh"] in druhy.split()]
    data_js = json.dumps({**(s["udaje"] or {}), "Role1": role[0], "Role2": role[1]}, ensure_ascii=False).replace("<", "\\u003c")
    return _stranka(request, "smlouva.html", u, s=s, clanky=clanky, nahled=sm.nahled_html(s), udaje_pole=udaje_pole,
                    dodatky=dodatky, data_js=data_js, zprava=zprava, upravitelna=s["stav"] == "koncept",
                    NAZVY_CLANKU=dict(kn.CLANKY[s["druh"]]), **_kontext(u))


@router.post("/smlouvy/{cislo}")
async def smlouva_uloz(request: Request, cislo: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    zapnute = set(f.getlist("zapnuto"))
    texty = {k[5:]: v for k, v in f.items() if k.startswith("text_")}
    udaje = {k[2:]: v for k, v in f.items() if k.startswith("d_")}
    with db.spojeni() as conn:
        sm.uloz(conn, u["email"], cislo, f.get("koncept"), zapnute, texty, udaje)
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
