"""Montáže (/montaze): přehled, nová montáž ze zakázky, detail s poptávkou četám po řadě, přiřazení čety,
zahájení a dokončení, fotky. Čety = zdroje druhu „Montážní četa“ (/montaze/cety)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from . import auth, brany, db, mapy, prava, pravidla
from . import montaze as mo
from .prijem_web import zaklad_url
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


def _kontext(u):
    return {"STAVY": mo.STAVY, "STAVY_V": mo.STAVY_VYZVY, "BARVY": mo.BARVY, "MENY": mo.MENY,
            "ceny": prava.zvlastni(u, "ceny") or prava.smi(u, "montaze", "uprava"),
            "muze_zapis": prava.smi(u, "montaze", "zapis"), "muze_uprava": prava.smi(u, "montaze", "uprava"),
            "muze_mazani": prava.smi(u, "montaze", "mazani"),
            "lhuta_dni": pravidla.hodnota("ceta_odpoved", "pracovnich_dnu")}


@router.get("/montaze")
def seznam(request: Request, stav: str = "", q: str = "", zprava: str = "", u=Depends(auth.pravo("montaze", "cteni"))):
    with db.spojeni() as conn:
        s = mo.seznam(conn, stav, q.strip())
        souhrn = mo.souhrn(conn)
    return _stranka(request, "montaze.html", u, seznam=s, souhrn=souhrn, stav=stav, q=q, zprava=zprava, **_kontext(u))


@router.get("/montaze/cety")
def cety(request: Request, u=Depends(auth.pravo("montaze", "cteni"))):
    with db.spojeni() as conn:
        c = mo.cety(conn, jen_aktivni=False)
        stat = {r["ceta_id"]: r for r in conn.execute(
            "SELECT ceta_id, count(*) AS osloveno, count(*) FILTER (WHERE stav = 'prijato') AS prijato, "
            "count(*) FILTER (WHERE stav = 'odmitnuto') AS odmitnuto, count(*) FILTER (WHERE stav = 'vyprselo') AS vyprselo "
            "FROM montaz_vyzva WHERE stav <> 'ceka' AND stav <> 'zruseno' GROUP BY ceta_id").fetchall()}
        prace = {r["ceta_id"]: r for r in conn.execute(
            "SELECT ceta_id, count(*) FILTER (WHERE stav IN ('potvrzeno', 'probiha')) AS bezi, "
            "count(*) FILTER (WHERE stav = 'dokonceno') AS hotovo FROM montaz WHERE ceta_id IS NOT NULL GROUP BY ceta_id").fetchall()}
    return _stranka(request, "montaze_cety.html", u, cety=c, stat=stat, prace=prace,
                    muze_zdroje=prava.smi(u, "zdroje", "uprava"), muze_novy=prava.smi(u, "zdroje", "zapis"), **_kontext(u))


@router.get("/montaze/nova")
def nova(request: Request, zakazka: str = "", u=Depends(auth.pravo("montaze", "zapis"))):
    if not zakazka:
        raise HTTPException(status_code=400, detail="Montáž se zakládá u zakázky (tlačítko „Montáž“ v detailu zakázky).")
    with db.spojeni() as conn:
        v = mo.predvyplnit(conn, zakazka.strip().upper())
    return _stranka(request, "montaz.html", u, m=None, v=v, vyzvy=[], navrh=[], udalosti=[], fotky=[], cety_vse=[],
                    **_kontext(u))


@router.post("/montaze/nova")
async def nova_uloz(request: Request, u=Depends(auth.pravo("montaze", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        cislo = mo.zaloz(conn, u["email"], (f.get("zakazka") or "").strip().upper(), f)
    return _zpet(f"/montaze/{cislo}", "Montáž založena – vyberte četu, které ji poptáte, nebo ji přiřaďte napřímo")


@router.get("/montaze/{cislo}")
def detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("montaze", "cteni"))):
    with db.spojeni() as conn:
        m = mo.montaz(conn, cislo)
        navrh = mo.navrh_poradi(conn, m) if m["stav"] in ("koncept", "poptavka", "nikdo") and prava.smi(u, "montaze", "zapis") else []
        return _stranka(request, "montaz.html", u, m=m, v=m, vyzvy=mo.vyzvy(conn, m["id"]), navrh=navrh,
                        udalosti=mo.udalosti(conn, m["id"]), fotky=mo.fotky(conn, m["id"]), cety_vse=mo.cety(conn),
                        mapy_zapnuto=mapy.zapnuto(), graph=brany.graph_zapnuto(), zprava=zprava, **_kontext(u))


@router.post("/montaze/{cislo}")
async def uloz(request: Request, cislo: str, u=Depends(auth.pravo("montaze", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        zmena = mo.uloz(conn, u["email"], cislo, f)
    return _zpet(f"/montaze/{cislo}", "Uloženo" if zmena else "Beze změny")


@router.post("/montaze/{cislo}/poptat")
async def poptat(request: Request, cislo: str, u=Depends(auth.pravo("montaze", "zapis"))):
    form = await request.form()
    vybrane = [int(x) for x in form.getlist("ceta") if str(x).isdigit()]
    poradi = {}
    km = {}
    for cid in vybrane:
        try:
            poradi[cid] = float(str(form.get(f"poradi_{cid}") or "999").replace(",", "."))
        except ValueError:
            poradi[cid] = 999
        try:
            km[cid] = float(form.get(f"km_{cid}")) if form.get(f"km_{cid}") else None
        except ValueError:
            km[cid] = None
    vybrane.sort(key=lambda c: poradi[c])
    with db.spojeni() as conn:
        n = mo.spust(conn, u["email"], cislo, vybrane, km, zaklad_url(request))
    return _zpet(f"/montaze/{cislo}", f"Poptávka spuštěna: {n} čet v pořadí, první je oslovena e-mailem a SMS")


@router.post("/montaze/{cislo}/zastavit")
async def zastavit(request: Request, cislo: str, u=Depends(auth.pravo("montaze", "uprava"))):
    with db.spojeni() as conn:
        mo.zrus_poptavku(conn, u["email"], cislo)
    return _zpet(f"/montaze/{cislo}", "Poptávka zastavena, montáž je zpět v přípravě")


@router.post("/montaze/{cislo}/priradit")
async def priradit(request: Request, cislo: str, u=Depends(auth.pravo("montaze", "uprava"))):
    f = await _form(request)
    if not str(f.get("ceta_id") or "").isdigit():
        raise HTTPException(status_code=400, detail="Vyberte četu.")
    with db.spojeni() as conn:
        mo.prirad(conn, u["email"], cislo, int(f["ceta_id"]), f.get("nastup"))
    return _zpet(f"/montaze/{cislo}", "Četa přiřazena, montáž je potvrzená")


@router.post("/montaze/{cislo}/vyzva/{vid}")
async def odpoved_za_cetu(request: Request, cislo: str, vid: int, u=Depends(auth.pravo("montaze", "uprava"))):
    """Odpověď čety zapsaná ručně (četa zavolala)."""
    f = await _form(request)
    with db.spojeni() as conn:
        m = mo.montaz(conn, cislo)
        if not conn.execute("SELECT 1 FROM montaz_vyzva WHERE id = %s AND montaz_id = %s", (vid, m["id"])).fetchone():
            raise HTTPException(status_code=404, detail="Výzva nenalezena.")
        jmeno = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS j FROM uzivatel WHERE email = %s",
                             (u["email"],)).fetchone()["j"]
        v = mo.odpovez(conn, vid, f.get("odpoved") == "prijmout", f.get("nastup"),
                       ((f.get("duvod") or "").strip() + f" (zapsal {jmeno} podle telefonu)").strip(), u["email"],
                       zaklad_url(request))
    return _zpet(f"/montaze/{cislo}", "Zapsáno: četa montáž přijala" if v == "prijato"
                 else "Zapsáno: četa odmítla, výzva jde další četě v pořadí")


@router.post("/montaze/{cislo}/stav")
async def stav(request: Request, cislo: str, u=Depends(auth.pravo("montaze", "uprava"))):
    f = await _form(request)
    novy = f.get("stav") or ""
    if novy in ("zruseno", "koncept"):
        prava.over(u, "montaze", "mazani")
    with db.spojeni() as conn:
        mo.zmen_stav(conn, u["email"], cislo, novy, f)
    return _zpet(f"/montaze/{cislo}", f"Stav: {mo.STAVY.get(novy, '')}")


@router.post("/montaze/{cislo}/fotky")
async def fotky_nahraj(request: Request, cislo: str, u=Depends(auth.pravo("montaze", "uprava"))):
    form = await request.form()
    soubory = [(s.filename, s.content_type, await s.read()) for s in form.getlist("fotky") if hasattr(s, "read")]
    with db.spojeni() as conn:
        n = mo.pridej_fotky(conn, u["email"], cislo, soubory)
    return _zpet(f"/montaze/{cislo}#fotky", f"Nahráno fotek: {n}")


@router.get("/montaze/{cislo}/foto/{fid}")
def foto(cislo: str, fid: int, u=Depends(auth.pravo("montaze", "cteni"))):
    with db.spojeni() as conn:
        m = mo.montaz(conn, cislo)
        r = mo.foto(conn, m["id"], fid)
    return Response(bytes(r["data"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=3600"})


@router.post("/montaze/{cislo}/foto/{fid}/smazat")
async def foto_smaz(cislo: str, fid: int, u=Depends(auth.pravo("montaze", "uprava"))):
    with db.spojeni() as conn:
        mo.smaz_fotku(conn, u["email"], cislo, fid)
    return _zpet(f"/montaze/{cislo}#fotky", "Fotka smazána")
