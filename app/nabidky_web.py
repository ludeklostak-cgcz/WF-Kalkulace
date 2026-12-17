"""Nabídky ze šablon výrobků: příprava u kalkulace, úprava textů, PDF a Word, seznam, nastavení šablon a pravidel AI."""
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response

from . import ai, auth, db, nabidka_texty as nt, nabidky as nb, pozadi, prava
from . import kalkulace as kk
from . import poptavky as pp
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _over(u, n_or_cislo, conn=None):
    """Nabídku vidí ten, kdo vidí poptávku (rozsah práv kalkulace)."""
    from .kalkulace_web import _over_kalkulaci
    _over_kalkulaci(u, n_or_cislo)


@router.post("/poptavky/{cislo}/kalkulace/{verze}/nabidka-word")
async def priprav(cislo: str, verze: int, u=Depends(auth.pravo("kalkulace", "zapis"))):
    _over(u, cislo)

    def proved():
        with db.spojeni() as conn:
            p = pp.poptavka(conn, cislo)
            c = nb.priprav(conn, u, p, kk.kalkulace(conn, p, verze))
        nb.predgeneruj(c)                             # PDF se připraví hned, ne až po kliknutí
        return c
    if not ai.zapnuto():                              # bez Clauda je nabídka hned
        c = await run_in_threadpool(proved)
        return _zpet(f"/nabidky/{c}", "Nabídka připravena – zkontrolujte texty a stáhněte PDF")
    with db.spojeni() as conn:                        # podmínky hned, texty Claude píše na pozadí
        p = pp.poptavka(conn, cislo)
        nb.over_pripravu(conn, p, kk.kalkulace(conn, p, verze))
    uid = pozadi.spust(u["email"], "nabidka", f"Nabídka – {cislo} V{verze} (Claude píše texty)",
                       lambda _uid: (f"/nabidky/{proved()}", "nabídka připravena – zkontrolujte texty"))
    return pozadi.presmeruj(uid, u["email"], f"/poptavky/{cislo}/kalkulace/{verze}",
                            "Nabídku připravuje Claude na pozadí – až bude hotovo, hodiny nahoře zezelenají "
                            "a tlačítkem Zobrazit ji otevřete.")


@router.get("/nabidky")
def seznam(request: Request, stav: str = "", q: str = "", u=Depends(auth.pravo("kalkulace", "cteni"))):
    with db.spojeni() as conn:
        x = nb.seznam(conn, stav, q.strip())
    if prava.jen_moje(u, "kalkulace"):
        with db.spojeni() as conn:
            moje = {r["id"] for r in conn.execute("SELECT id FROM poptavka WHERE obchodnik = %s OR technik = %s OR "
                                                  "vytvoril = %s", (u["email"],) * 3).fetchall()}
        x = [n for n in x if n["poptavka_id"] in moje]
    import datetime as dt
    return _stranka(request, "nabidky.html", u, seznam=x, stav=stav, q=q, STAVY=nb.STAVY, PRODUKTY=pp.PRODUKTY,
                    dnes=dt.date.today(),
                    ceny=prava.zvlastni(u, "ceny"))


@router.get("/nabidky/{cislo}")
def detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("kalkulace", "cteni"))):
    with db.spojeni() as conn:
        n = nb.nabidka(conn, cislo)
        _over(u, n["poptavka_cislo"])
        jine = [x for x in nb.k_poptavce(conn, n["poptavka_id"]) if x["id"] != n["id"]]
        from . import prohra
        pz = conn.execute("SELECT zakaznik_id, stav FROM poptavka WHERE id = %s", (n["poptavka_id"],)).fetchone()
        jine_obchody, poptavka_stav = prohra.ma_jine_obchody(conn, pz["zakaznik_id"], n["poptavka_id"]), pz["stav"]
    from . import ai
    return _stranka(request, "nabidka.html", u, n=n, jine=jine, POLE=nb.POLE, ZALOZKY_NAB=nb.ZALOZKY, STAVY=nb.STAVY, PRODUKTY=pp.PRODUKTY, MENY=nb.MENY,
                    jine_obchody=jine_obchody, poptavka_stav=poptavka_stav,
                    zprava=zprava, muze=prava.smi(u, "kalkulace", "zapis"), muze_tisk=prava.zvlastni(u, "tisk"),
                    muze_odeslat=prava.zvlastni(u, "odeslani_nabidky"), ai_zapnuto=ai.zapnuto())


def _kalkulace_nabidky(u, cislo):
    with db.spojeni() as conn:
        n = nb.nabidka(conn, cislo)
    _over(u, n["poptavka_cislo"])
    if n["stav"] in ("zrusena", "odmitnuta"):
        raise HTTPException(status_code=409, detail="Zrušenou nebo odmítnutou nabídku už nejde posílat ani přijmout.")
    return n


@router.post("/nabidky/{cislo}/odeslano")
def nabidka_odeslano(cislo: str, u=Depends(auth.zvlastni("odeslani_nabidky"))):
    """Nabídka předaná jinak než e-mailem z aplikace – stejné kroky jako u kalkulace (PDF k přílohám, uzamčení)."""
    from .kalkulace_web import kalkulace_odeslano
    n = _kalkulace_nabidky(u, cislo)
    kalkulace_odeslano(n["poptavka_cislo"], n["verze"], u)
    return _zpet(f"/nabidky/{cislo}", "Nabídka označena jako odeslaná klientovi, PDF uloženo k přílohám")


@router.post("/nabidky/{cislo}/prijato")
def nabidka_prijato(cislo: str, u=Depends(auth.zvlastni("odeslani_nabidky"))):
    """Klient přijal nabídku – poptávka vyhraná, vznikne zakázka."""
    from .kalkulace_web import kalkulace_prijato
    n = _kalkulace_nabidky(u, cislo)
    kalkulace_prijato(n["poptavka_cislo"], n["verze"], u)
    return _zpet(f"/nabidky/{cislo}", "Klient nabídku přijal – poptávka je vyhraná, vznikla zakázka")


@router.post("/poptavky/{cislo}/prohra")
async def poptavka_prohra(request: Request, cislo: str, u=Depends(auth.zvlastni("odeslani_nabidky"))):
    """Prohra – poptávka prohraná, nabídky odmítnuté, úkoly zrušené, volitelně klient nezajímavý."""
    from . import prohra
    _over(u, cislo)
    f = await _form(request)
    with db.spojeni() as conn:
        v = prohra.prohra(conn, u["email"], cislo, str(f.get("duvod") or ""), str(f.get("poznamka") or ""),
                          bool(f.get("nezajimavy")))
    zpet = str(f.get("zpet") or "")
    cil = zpet if re.fullmatch(r"/(nabidky|poptavky)/[A-Za-z0-9/-]+", zpet) else f"/poptavky/{cislo}"
    casti = [f"nabídky uzavřeny: {v['nabidky']}", f"zrušené úkoly: {v['ukoly']}"]
    if v["nezajimavy"]:
        casti.append("klient označen jako nezajímavý")
    if v["cribis_vypnuto"]:
        casti.append("lustrace CRIBIS vypnuta")
    return _zpet(cil, "Prohra zapsána – poptávka prohraná (" + ", ".join(casti) + ")")


@router.post("/nabidky/{cislo}/jazyk")
async def nabidka_jazyk(request: Request, cislo: str, u=Depends(auth.pravo("kalkulace", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        n = nb.nabidka(conn, cislo)
        _over(u, n["poptavka_cislo"])
        if n["stav"] != "koncept":
            raise HTTPException(status_code=409, detail="Odeslanou nabídku už nejde měnit.")
        nb.nastav_jazyk(conn, u["email"], cislo, str(f.get("jazyk") or ""))
    nb.predgeneruj(cislo)
    return _zpet(f"/nabidky/{cislo}", "Jazyk dokumentu změněn")


@router.post("/nabidky/{cislo}/mena")
async def nabidka_mena(request: Request, cislo: str, u=Depends(auth.pravo("kalkulace", "zapis"))):
    """Ruční měna a kurz konceptu nabídky (CZK s českou DPH / EUR se slovenskou DPH)."""
    f = await _form(request)
    with db.spojeni() as conn:
        n = nb.nabidka(conn, cislo)
        _over(u, n["poptavka_cislo"])
        m = nb.zmen_menu(conn, u["email"], cislo, str(f.get("mena") or "CZK"), f.get("kurz"))
    nb.predgeneruj(cislo)
    if m["mena"] == "EUR":
        return _zpet(f"/nabidky/{cislo}", f"Ceny přepočteny na eura kurzem {str(m['kurz']).replace('.', ',')} Kč/€")
    return _zpet(f"/nabidky/{cislo}", "Ceny vráceny do korun s českou DPH")


@router.post("/nabidky/{cislo}")
async def uloz(request: Request, cislo: str, u=Depends(auth.pravo("kalkulace", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over(u, nb.nabidka(conn, cislo)["poptavka_cislo"])
        nb.uloz(conn, u["email"], cislo, f)
    if f.get("akce") == "pdf":                        # PDF se vytvoří v požadavku, který prohlížeč hned otevře
        return RedirectResponse(f"/nabidky/{cislo}/soubor.pdf", status_code=303)
    nb.predgeneruj(cislo)
    return _zpet(f"/nabidky/{cislo}", "Texty uloženy")


@router.post("/nabidky/{cislo}/ai")
async def prepis_ai(cislo: str, u=Depends(auth.pravo("kalkulace", "zapis"))):
    with db.spojeni() as conn:
        n = nb.nabidka(conn, cislo)
        _over(u, n["poptavka_cislo"])
        if n["stav"] != "koncept":
            raise HTTPException(status_code=409, detail="Odeslanou nabídku nelze měnit.")

    def uloha(_uid):
        with db.spojeni() as conn:
            stav = nb.prepis_ai(conn, u["email"], cislo)
        nb.predgeneruj(cislo)
        if stav != "hotovo":
            raise HTTPException(status_code=502, detail=f"Claude texty nenapsal ({stav})")
        return f"/nabidky/{cislo}", "oslovení, úvod a řešení jsou napsané znovu"
    uid = pozadi.spust(u["email"], "nabidka_ai", f"Texty nabídky {cislo} (Claude)", uloha)
    return pozadi.presmeruj(uid, u["email"], f"/nabidky/{cislo}",
                            "Claude píše texty na pozadí – až bude hotovo, hodiny nahoře zezelenají.")


@router.post("/nabidky/{cislo}/zrusit")
async def zrusit(cislo: str, u=Depends(auth.pravo("kalkulace", "zapis"))):
    with db.spojeni() as conn:
        n = nb.nabidka(conn, cislo)
        _over(u, n["poptavka_cislo"])
        nb.zrus(conn, u["email"], cislo)
    return _zpet(f"/poptavky/{n['poptavka_cislo']}/kalkulace/{n['verze']}", f"Nabídka {cislo} zrušena")


@router.get("/nabidky/{cislo}/soubor.{fmt}")
async def soubor(cislo: str, fmt: str, u=Depends(auth.zvlastni("tisk"))):
    if fmt not in ("pdf", "docx"):
        raise HTTPException(status_code=404, detail="Neznámý formát.")

    def proved():
        with db.spojeni() as conn:
            n = nb.nabidka(conn, cislo)
            _over(u, n["poptavka_cislo"])
            obsah = nb.soubor_nabidky(conn, n, fmt)
        return n, obsah
    n, obsah = await run_in_threadpool(proved)
    jmeno = nb.soubor(n, fmt)
    return Response(obsah, media_type="application/pdf" if fmt == "pdf" else DOCX,
                    headers={"Content-Disposition": f"{'inline' if fmt == 'pdf' else 'attachment'}; "
                                                    f"filename*=UTF-8''{quote(jmeno)}"})


# --- Nastavení → Šablony nabídek ---------------------------------------------------------------------------------

@router.get("/nastaveni/nabidky")
def nastaveni(request: Request, produkt: str = "", zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    produkt = produkt if produkt in nt.GENERATORY else "krov"
    with db.spojeni() as conn:
        prehled = nb.sablony_prehled(conn)
        pravidla = nb.pravidla(conn, produkt)
        s = nb.sablona(conn, produkt)
        znacky = nb.docx_sablona.znacky_sablony(s) if s else []
    return _stranka(request, "nastaveni_nabidky.html", u, prehled=prehled, produkt=produkt, pravidla=pravidla,
                    vychozi_pravidla=nt.PRAVIDLA_VYCHOZI.get(produkt, ""), znacky=znacky, PRODUKTY=pp.PRODUKTY,
                    zprava=zprava, muze=prava.smi(u, "sprava", "uprava"))


@router.post("/nastaveni/nabidky/{produkt}/sablona")
async def nahraj_sablonu(produkt: str, soubor_: UploadFile = File(..., alias="soubor"),
                         u=Depends(auth.pravo("sprava", "uprava"))):
    obsah = await soubor_.read()
    if len(obsah) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Šablona je větší než 25 MB.")
    with db.spojeni() as conn:
        znacky = nb.uloz_sablonu(conn, u["email"], produkt, soubor_.filename or f"{produkt}.docx", obsah)
    return _zpet(f"/nastaveni/nabidky?produkt={produkt}", f"Šablona nahrána ({len(znacky)} značek)")


@router.post("/nastaveni/nabidky/{produkt}/vychozi")
async def vychozi_sablona(produkt: str, u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        nb.smaz_sablonu(conn, u["email"], produkt)
    return _zpet(f"/nastaveni/nabidky?produkt={produkt}", "Vrácena výchozí šablona")


@router.get("/nastaveni/nabidky/{produkt}/sablona.docx")
def stahni_sablonu(produkt: str, u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        obsah = nb.sablona(conn, produkt)
    if not obsah:
        raise HTTPException(status_code=404, detail="Šablona neexistuje.")
    return Response(obsah, media_type=DOCX,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'Sablona nabidky {produkt}.docx')}"})


@router.post("/nastaveni/nabidky/{produkt}/pravidla")
async def uloz_pravidla(request: Request, produkt: str, u=Depends(auth.pravo("sprava", "uprava"))):
    if produkt not in nt.GENERATORY:
        raise HTTPException(status_code=404, detail="Neznámý výrobek.")
    f = await _form(request)
    with db.spojeni() as conn:
        nb.uloz_pravidla(conn, u["email"], produkt, "" if f.get("vychozi") else f.get("pravidla", ""))
    return _zpet(f"/nastaveni/nabidky?produkt={produkt}", "Pravidla pro Clauda uložena")

