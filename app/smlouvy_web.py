"""Smlouvy (/smlouvy), vzory smluv (/smlouvy/vzory), předávací protokoly a dodací listy (/protokoly)."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response

from . import auth, db, pozadi, prava, pravni, protokoly as pk, smlouvy as sm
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
        prilohy = sm.prilohy_vzoru(conn, v["kod"]) if v else []
    vychozi = {p["kod"]: p for p in kn.pasaze_vzoru(v["druh"], v["koncept"])} if v else {}
    vychozi_pr = {p["kod"]: p for p in sm._prilohy_vzoru_vychozi(v)} if v else {}
    return _stranka(request, "smlouvy_vzory.html", u, vzory=vse, v=v, pasaze=pasaze, zal=zal, nahled=nahled,
                    prilohy=prilohy, vychozi_pr=vychozi_pr, ai_zapnuto=pravni.ai_zapnuto(),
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


@router.post("/smlouvy/vzory/{kod}/priloha")
async def vzor_priloha(request: Request, kod: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    akce = f.get("akce") or "ulozit"
    pk_ = f.get("kod") or ""
    with db.spojeni() as conn:
        if akce == "vychozi":
            v = sm.vzor(conn, kod)
            p = next((x for x in sm._prilohy_vzoru_vychozi(v) if x["kod"] == pk_), None)
            if not p:
                raise HTTPException(status_code=404, detail="Příloha nemá výchozí znění.")
            sm.uloz_prilohu_vzoru(conn, u["email"], kod, pk_, {**p, "aktivni": True})
            zprava = "Vrácen výchozí text přílohy"
        else:
            d = {"nazev": f.get("nazev"), "zadani": f.get("zadani"), "text": f.get("text"), "poradi": f.get("poradi"),
                 "vychozi": f.get("vychozi") == "1",
                 "aktivni": akce != "vyradit" and (akce == "vratit" or f.get("aktivni", "1") == "1")}
            ai = (f.get("pokyn") or "") if akce == "ai" or (not pk_ and f.get("ai") == "1") else None
            if ai is not None:                          # Claude píše text přílohy vzoru na pozadí
                return _priloha_vzoru_claudem(u["email"], kod, pk_, d, ai)
            pk_ = sm.uloz_prilohu_vzoru(conn, u["email"], kod, pk_, d)
            zprava = {"vyradit": "Příloha vyřazena", "vratit": "Příloha vrácena do vzoru"}.get(
                akce, "Claude napsal text přílohy – zkontrolujte ho" if ai is not None else "Příloha uložena")
    return RedirectResponse(f"/smlouvy/vzory?vzor={quote(kod)}&zal=prilohy&zprava={quote(zprava)}#pr-{pk_}", status_code=303)


def _priloha_vzoru_claudem(kdo, kod, pk_, d, pokyn):
    if not (d.get("nazev") or "").strip() and not pk_:
        raise HTTPException(status_code=400, detail="Doplňte název přílohy.")

    def uloha(_uid):
        with db.spojeni() as conn:
            k = sm.uloz_prilohu_vzoru(conn, kdo, kod, pk_, d, ai_pokyn=pokyn)
        return f"/smlouvy/vzory?vzor={quote(kod)}&zal=prilohy#pr-{k}", "text přílohy je napsaný – zkontrolujte ho"
    uid = pozadi.spust(kdo, "vzor_ai", f"Vzor {kod} – příloha „{(d.get('nazev') or '')[:50]}“ (Claude)", uloha)
    return pozadi.presmeruj(uid, kdo, f"/smlouvy/vzory?vzor={quote(kod)}&zal=prilohy",
                            "Claude píše text přílohy na pozadí – až bude hotovo, hodiny nahoře zezelenají.")


# ---------------- VOP a Zásady ochrany osobních údajů ----------------

@router.get("/smlouvy/dokumenty")
def dokumenty_stranka(request: Request, d: str = "vop", zal: str = "obsah", zprava: str = "",
                      u=Depends(auth.pravo("smlouvy", "cteni"))):
    from . import pravni_texty as pt
    with db.spojeni() as conn:
        vse = pravni.dokumenty(conn)
        dok = pravni.dokument(conn, d)
        clanky = pravni.vyplnene(conn, d, dok)
        verze = pravni.verze(conn, d)
        nahled = pravni.html_dokumentu(dok["nazev"], clanky, _podnadpis(dok)) if zal == "nahled" else ""
    vychozi = {c["kod"]: c for c in pt.DOKUMENTY.get(d, {}).get("clanky", [])}
    return _stranka(request, "pravni_dokumenty.html", u, dokumenty=vse, dok=dok, clanky=clanky, verze=verze, zal=zal,
                    nahled=nahled, vychozi=vychozi, popis=pt.DOKUMENTY.get(d, {}).get("popis", ""), PRO=pravni.PRO,
                    RIMSKE=pravni.RIMSKE, zprava=zprava, ai_zapnuto=pravni.ai_zapnuto(),
                    muze_uprava=prava.smi(u, "smlouvy", "uprava"))


def _podnadpis(dok, v=None):
    verze, od = (v["verze"], v["platnost_od"]) if v else (dok["verze"], dok["platnost_od"])
    return f"verze {verze}, účinné od {od.day}. {od.month}. {od.year}" if verze and od else "pracovní znění"


def _na_dok(d, zprava, zal="obsah", kotva=""):
    return RedirectResponse(f"/smlouvy/dokumenty?d={quote(d)}&zal={zal}&zprava={quote(zprava)}{kotva}", status_code=303)


_UDAJE_DOK = [("dod_nazev", "název firmy"), ("dod_sidlo", "sídlo"), ("dod_ico", "IČO"), ("dod_email", "e-mail"),
              ("vop_url", "adresa VOP"), ("gdpr_url", "adresa zásad GDPR")]


def _clanek_claudem(kdo, d, akce, ck, f):
    """Claude píše nový nebo upravuje článek dokumentu na pozadí; výsledek se uloží a hodiny odkážou na článek."""
    with db.spojeni() as conn:
        dok = pravni.dokument(conn, d)

    def uloha(_uid):
        spolecne = "Dokument je společný pro spotřebitele i podnikatele; články pro jednu skupinu to musí výslovně uvést."
        if akce == "novy":
            text = pravni.claude_text(pravni.zadani_textu(f"napiš nový článek „{f.get('nazev')}“ dokumentu {dok['nazev']}.",
                                                          spolecne, f.get("zadani") or "", "", _UDAJE_DOK))
            with db.spojeni() as conn:
                novy = pravni.pridej_clanek(conn, kdo, d, f.get("nazev"), text)
            return f"/smlouvy/dokumenty?d={quote(d)}&zal=obsah#c-{novy}", "nový článek je napsaný – zkontrolujte ho"
        text = pravni.claude_text(pravni.zadani_textu(
            f"uprav článek „{f.get('nazev')}“ dokumentu {dok['nazev']}.",
            spolecne + f" Článek je určen: {pravni.PRO.get(f.get('pro'), 'pro všechny')}.",
            f.get("pokyn") or "", f.get("text") or "", _UDAJE_DOK))
        with db.spojeni() as conn:
            pravni.uloz_clanek(conn, kdo, d, ck, f.get("nazev"), text, f.get("pro"))
        return f"/smlouvy/dokumenty?d={quote(d)}&zal=obsah#c-{ck}", "článek je upravený – zkontrolujte ho"
    uid = pozadi.spust(kdo, "smlouvy_ai", f"{dok['nazev']} – článek „{(f.get('nazev') or '')[:50]}“ (Claude)", uloha)
    return pozadi.presmeruj(uid, kdo, f"/smlouvy/dokumenty?d={quote(d)}&zal=obsah",
                            "Claude píše článek na pozadí – až bude hotovo, hodiny nahoře zezelenají a tlačítko Zobrazit "
                            "vás přenese na článek.")


@router.post("/smlouvy/dokumenty/{d}/clanek")
async def dokument_clanek(request: Request, d: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    akce, ck = f.get("akce") or "ulozit", f.get("clanek") or ""
    if akce == "ai" or (akce == "novy" and f.get("ai") == "1"):
        return _clanek_claudem(u["email"], d, akce, ck, dict(f))
    with db.spojeni() as conn:
        if akce == "novy":
            ck = pravni.pridej_clanek(conn, u["email"], d, f.get("nazev"), "")
            return _na_dok(d, "Článek přidán", kotva=f"#c-{ck}")
        if akce in ("nahoru", "dolu"):
            pravni.posun_clanek(conn, u["email"], d, ck, akce)
            return _na_dok(d, "Pořadí změněno", kotva=f"#c-{ck}")
        if akce == "smazat":
            pravni.smaz_clanek(conn, u["email"], d, ck)
            return _na_dok(d, "Článek odstraněn")
        if akce == "vychozi":
            c = pravni.vychozi_clanek(d, ck)
            if not c:
                raise HTTPException(status_code=404, detail="Článek nemá výchozí znění.")
            pravni.uloz_clanek(conn, u["email"], d, ck, c["nazev"], c["text"], c["pro"])
            return _na_dok(d, "Vrácen výchozí text", kotva=f"#c-{ck}")
        pravni.uloz_clanek(conn, u["email"], d, ck, f.get("nazev"), f.get("text") or "", f.get("pro"))
    return _na_dok(d, "Článek uložen", kotva=f"#c-{ck}")


@router.post("/smlouvy/dokumenty/{d}/nastaveni")
async def dokument_nastaveni(request: Request, d: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    f = await request.form()
    with db.spojeni() as conn:
        if f.get("akce") == "vydat":
            import datetime as dt
            od = (f.get("platnost_od") or "").strip()
            pravni.vydej(conn, u["email"], d, f.get("verze"), dt.date.fromisoformat(od) if od else None, f.get("url"))
            return _na_dok(d, "Verze vydána – nové smlouvy na ni budou odkazovat", "verze")
        pravni.nastav(conn, u["email"], d, f.get("url"))
    return _na_dok(d, "Uloženo", "verze")


@router.get("/smlouvy/dokumenty/{d}/soubor.{fmt}")
async def dokument_soubor(d: str, fmt: str, verze: int = 0, u=Depends(auth.pravo("smlouvy", "cteni"))):
    if fmt not in ("docx", "pdf", "html"):
        raise HTTPException(status_code=404)
    with db.spojeni() as conn:
        dok = pravni.dokument(conn, d)
        v = pravni.verze_detail(conn, verze) if verze else None
        if v and v["dokument"] != d:
            raise HTTPException(status_code=404)
        zdroj = dict(dok, clanky=v["clanky"], url=v["url"] or dok["url"]) if v else dok
        clanky = pravni.vyplnene(conn, d, zdroj)
    pod = _podnadpis(dok, v)
    jmeno = f"{dok['nazev']}{' ' + v['verze'].replace('/', '-') if v else ''}"
    if fmt == "html":
        return Response(pravni.html_dokumentu(dok["nazev"], clanky, pod, pro_web=True), media_type="text/html; charset=utf-8",
                        headers={"Content-Disposition": _disp(f"{jmeno}.html")})
    obsah = pravni.docx_dokumentu(dok["nazev"], clanky, pod)
    if fmt == "pdf":
        from .nabidky import na_pdf
        obsah = await run_in_threadpool(na_pdf, obsah)
    return Response(obsah, media_type="application/pdf" if fmt == "pdf" else DOCX,
                    headers={"Content-Disposition": _disp(f"{jmeno}.{fmt}")})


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
                    jine_vzory=jine_vzory, CLANKY_SML=[c for c in (s["clanky"] or []) if c[0] != "strany"],
                    ai_zapnuto=pravni.ai_zapnuto(), udaje_nahled=sm.udaje_vykresleni(s), **_kontext(u))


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
        prilohy = None
        if f.get("prilohy_formular"):
            prilohy = {"zapnuto": set(f.getlist("priloha_zap")),
                       "texty": {k[6:]: v for k, v in f.items() if k.startswith("ptext_")},
                       "nazvy": {k[7:]: v for k, v in f.items() if k.startswith("pnazev_")}}
        sm.uloz(conn, u["email"], cislo, zapnute, texty, udaje, prilohy)
        ai_nova = f.get("akce") == "priloha_nova" and f.get("nova_p_ai") == "1"
        if (f.get("akce") == "priloha_ai" and f.get("pkod")) or ai_nova:
            pass                                       # Claude píše na pozadí až po uložení formuláře (níže)
        elif f.get("akce") == "priloha_nova":
            sm.nova_priloha_smlouvy(conn, u["email"], cislo, f.get("nova_p_nazev"), f.get("nova_p_zadani"), s_ai=False)
            return _zpet(f"/smlouvy/{cislo}", "Příloha přidána – zkontrolujte ji v záložce Přílohy")
        if f.get("akce") == "obnovit" and f.get("kod"):
            sm.obnov_pasaz(conn, u["email"], cislo, f["kod"])
        if f.get("akce") == "pridat":
            sm.pridej_pasaz(conn, u["email"], cislo, f.get("nova_clanek") or "zaver", f.get("nova_nazev") or "",
                            f.get("nova_text") or "")
    if (f.get("akce") == "priloha_ai" and f.get("pkod")) or ai_nova:
        return _priloha_claudem(u["email"], cislo, f, ai_nova)
    return _zpet(f"/smlouvy/{cislo}", "Smlouva uložena")


def _priloha_claudem(kdo, cislo, f, nova):
    """Claude napíše novou nebo upraví přílohu smlouvy na pozadí (formulář je už uložený)."""
    if nova and not (f.get("nova_p_nazev") or "").strip():
        raise HTTPException(status_code=400, detail="Doplňte název přílohy.")
    nazev = (f.get("nova_p_nazev") or "") if nova else (f.get(f"pnazev_{f['pkod']}") or "příloha")

    def uloha(_uid):
        with db.spojeni() as conn:
            if nova:
                sm.nova_priloha_smlouvy(conn, kdo, cislo, f.get("nova_p_nazev"), f.get("nova_p_zadani"), s_ai=True)
            else:
                sm.ai_priloha_smlouvy(conn, kdo, cislo, f["pkod"], f.get(f"pokyn_{f['pkod']}") or "")
        return f"/smlouvy/{cislo}", "text přílohy je napsaný – zkontrolujte ho v záložce Přílohy"
    uid = pozadi.spust(kdo, "smlouva_ai", f"Smlouva {cislo} – příloha „{nazev[:50]}“ (Claude)", uloha)
    return pozadi.presmeruj(uid, kdo, f"/smlouvy/{cislo}", "Smlouva uložena. Claude píše text přílohy na pozadí – "
                            "až bude hotovo, hodiny nahoře zezelenají.")


def _s_nabidkou(pdf, nabidka_id, jazyk="cs"):
    """Do PDF smlouvy vloží PDF cenové nabídky (příloha). Když nabídku nejde vytvořit, vrátí smlouvu bez ní."""
    from . import nabidky
    try:
        with db.spojeni() as conn:
            n = conn.execute("SELECT * FROM nabidka WHERE id = %s", (nabidka_id,)).fetchone()
            pdf_nab = nabidky.soubor_nabidky(conn, n, "pdf", jazyk=jazyk)
        return sm.vloz_nabidku_do_pdf(pdf, pdf_nab)
    except Exception:                                            # noqa: BLE001 – smlouva se vydá i bez vložené nabídky
        return pdf


@router.get("/smlouvy/{cislo}/soubor.{fmt}")
async def smlouva_soubor(cislo: str, fmt: str, u=Depends(auth.pravo("smlouvy", "cteni"))):
    if fmt not in ("docx", "pdf", "podepsana"):
        raise HTTPException(status_code=404)
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
    if not s:
        raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
    if fmt == "podepsana":
        from .disk_zapis import nacti
        data = nacti(s["podepsany_soubor"], s.get("podepsany_disk_id"))
        if not data:
            raise HTTPException(status_code=404, detail="Podepsaná smlouva není nahraná.")
        return Response(data, media_type=s["podepsany_mime"] or "application/octet-stream",
                        headers={"Content-Disposition": _disp(s["podepsany_nazev"] or f"{cislo}_podepsana.pdf")})
    from . import preklady_dok
    obsah = await run_in_threadpool(preklady_dok.prelozit_docx, sm.docx(s), s.get("jazyk") or "cs")
    if fmt == "pdf":
        from .nabidky import na_pdf
        obsah = await run_in_threadpool(na_pdf, obsah)
        if s["nabidka_id"] and any(p["typ"] == "nabidka" for p in sm.prilohy_zapnute(s)):
            obsah = await run_in_threadpool(_s_nabidkou, obsah, s["nabidka_id"], s.get("jazyk") or "cs")
    return Response(obsah, media_type="application/pdf" if fmt == "pdf" else DOCX,
                    headers={"Content-Disposition": _disp(sm.soubor(s, fmt))})


@router.post("/smlouvy/{cislo}/jazyk")
async def smlouva_jazyk(request: Request, cislo: str, u=Depends(auth.pravo("smlouvy", "uprava"))):
    from . import preklady
    f = await request.form()
    j = str(f.get("jazyk") or "")
    if j not in preklady.JAZYKY:
        raise HTTPException(status_code=400, detail="Neznámý jazyk.")
    with db.spojeni() as conn:
        s = sm.detail(conn, cislo)
        if not s:
            raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
        if s["stav"] != "koncept":
            raise HTTPException(status_code=409, detail="Jazyk jde změnit jen u rozpracované smlouvy.")
        conn.execute("UPDATE smlouva SET jazyk = %s, zmeneno = now() WHERE id = %s", (j, s["id"]))
        from . import audit
        audit.zapis(conn, u["email"], "smlouva", cislo, "zmena", {"jazyk": s["jazyk"]}, {"jazyk": j})
    return _zpet(f"/smlouvy/{cislo}", "Jazyk dokumentu změněn")


@router.post("/protokoly/{cislo}/jazyk")
async def protokol_jazyk(request: Request, cislo: str, u=Depends(auth.pravo("protokoly", "uprava"))):
    from . import audit, preklady
    from . import protokoly as pk
    f = await request.form()
    j = str(f.get("jazyk") or "")
    if j not in preklady.JAZYKY:
        raise HTTPException(status_code=400, detail="Neznámý jazyk.")
    with db.spojeni() as conn:
        p = pk.protokol(conn, cislo, zamknout=True)
        if p["stav"] != "koncept":
            raise HTTPException(status_code=409, detail="Jazyk jde změnit jen u rozpracovaného protokolu.")
        conn.execute("UPDATE protokol SET jazyk = %s WHERE id = %s", (j, p["id"]))
        audit.zapis(conn, u["email"], "protokol", cislo, "zmena", {"jazyk": p["jazyk"]}, {"jazyk": j})
    return _zpet(f"/protokoly/{cislo}", "Jazyk dokumentu změněn")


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
        from .disk_zapis import nacti
        data = nacti(p["pdf"], p.get("pdf_disk_id")) or pk.pdf(conn, p)    # rozpracovaný = náhled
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
