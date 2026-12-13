"""Portál montážních čet (/portal): přihlášení odkazem z e-mailu, odkaz z výzvy, přehled, detail montáže
s přijetím / odmítnutím, zahájením, dokončením a fotkami. Bez menu aplikace, v jazyce čety (cs / sk)."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import db, montaze as mo, portal as po
from .prijem_web import zaklad_url

router = APIRouter()


def _stranka(request, sablona, ceta=None, **kontext):
    from .main import sablony
    return sablony.TemplateResponse(request, sablona, {"u": None, "ceta": ceta, "JAZYK_DOKUMENTU": (ceta or {}).get("jazyk") or
                                                       kontext.pop("jazyk", None) or "cs", **kontext})


def _ceta(request):
    c = po.aktualni_ceta(request)
    if c is None:
        raise _Prihlasit()
    return c


class _Prihlasit(Exception):
    pass


def _zpet(url, zprava=""):
    from urllib.parse import quote
    return RedirectResponse(url + (("&" if "?" in url else "?") + "zprava=" + quote(zprava) if zprava else ""), status_code=303)


async def _form(request):
    return dict(await request.form())


@router.get("/portal/prihlaseni")
def prihlaseni(request: Request, odeslano: str = "", chyba: str = "", jazyk: str = ""):
    if po.aktualni_ceta(request):
        return RedirectResponse("/portal", status_code=303)
    return _stranka(request, "portal_prihlaseni.html", odeslano=odeslano, chyba=chyba, jazyk=jazyk if jazyk == "sk" else "cs")


@router.post("/portal/prihlaseni")
async def prihlaseni_odeslat(request: Request):
    f = await _form(request)
    with db.spojeni() as conn:
        po.posli_odkaz(conn, f.get("email"), zaklad_url(request))
    return RedirectResponse("/portal/prihlaseni?odeslano=1" + ("&jazyk=sk" if f.get("jazyk") == "sk" else ""), status_code=303)


@router.get("/portal/vstup/{token}")
def vstup(request: Request, token: str):
    with db.spojeni() as conn:
        c = po.prihlas_odkazem(conn, token)
    if c is None:
        return RedirectResponse("/portal/prihlaseni?chyba=1", status_code=303)
    odp = RedirectResponse("/portal", status_code=303)
    po.vydej_cookie(odp, c)
    return odp


@router.get("/portal/v/{token}")
def z_vyzvy(request: Request, token: str):
    """Odkaz z výzvy (e-mail / SMS): přihlásí četu a otevře montáž."""
    with db.spojeni() as conn:
        v = mo.vyzva_podle_tokenu(conn, token)
        if v is None:
            return RedirectResponse("/portal/prihlaseni?chyba=1", status_code=303)
        c = conn.execute("SELECT * FROM zdroj WHERE id = %s AND druh = 'ceta' AND aktivni", (v["ceta_id"],)).fetchone()
        m = conn.execute("SELECT cislo FROM montaz WHERE id = %s", (v["montaz_id"],)).fetchone()
    if c is None or m is None:
        return RedirectResponse("/portal/prihlaseni?chyba=1", status_code=303)
    odp = RedirectResponse(f"/portal/montaz/{m['cislo']}", status_code=303)
    po.vydej_cookie(odp, c)
    return odp


@router.post("/portal/odhlasit")
def odhlasit():
    odp = RedirectResponse("/portal/prihlaseni", status_code=303)
    po.zrus_cookie(odp)
    return odp


@router.get("/portal")
def prehled(request: Request, zprava: str = ""):
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    with db.spojeni() as conn:
        d = po.prehled(conn, c["id"])
        servis = _servis(conn, c["id"])
    return _stranka(request, "portal.html", c, zprava=zprava, servis=servis, STAVY=mo.STAVY, **d)


def _servis(conn, ceta_id):
    try:
        from . import servis
        return servis.pro_cetu(conn, ceta_id)
    except (ImportError, AttributeError):
        return []


@router.get("/portal/montaz/{cislo}")
def montaz(request: Request, cislo: str, zprava: str = ""):
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    with db.spojeni() as conn:
        m, v, moje = po.montaz(conn, c["id"], cislo)
        klient, obchodnik = po.kontakty(conn, m)
        fotky = mo.fotky(conn, m["id"]) if moje else []
    return _stranka(request, "portal_montaz.html", c, m=m, v=v, moje=moje, klient=klient if moje else None,
                    obchodnik=obchodnik, fotky=fotky, zprava=zprava, STAVY=mo.STAVY)


@router.post("/portal/montaz/{cislo}/odpoved")
async def odpoved(request: Request, cislo: str):
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    f = await _form(request)
    sk = c["jazyk"] == "sk"
    with db.spojeni() as conn:
        m, v, _ = po.montaz(conn, c["id"], cislo)
        if v is None:
            raise HTTPException(status_code=404, detail="Výzva nenalezena.")
        try:
            vysledek = mo.odpovez(conn, v["id"], f.get("odpoved") == "prijmout", f.get("nastup"), f.get("duvod"),
                                  zaklad=zaklad_url(request))
        except HTTPException as e:
            return _zpet(f"/portal/montaz/{cislo}", e.detail)
    if vysledek == "prijato":
        return _zpet(f"/portal/montaz/{cislo}", "Ďakujeme, montáž je vaša." if sk else "Děkujeme, montáž je vaše.")
    return _zpet("/portal", "Ďakujeme za odpoveď." if sk else "Děkujeme za odpověď.")


@router.post("/portal/montaz/{cislo}/stav")
async def stav(request: Request, cislo: str):
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    f = await _form(request)
    novy = f.get("stav")
    if novy not in ("probiha", "dokonceno"):
        raise HTTPException(status_code=400, detail="Neplatný stav.")
    with db.spojeni() as conn:
        m, _, moje = po.montaz(conn, c["id"], cislo)
        if not moje:
            raise HTTPException(status_code=403, detail="Montáž vám není přidělena.")
        mo.zmen_stav(conn, f"četa {c['nazev']}", cislo, novy, {"hlaseni": f.get("hlaseni") or ""})
    sk = c["jazyk"] == "sk"
    return _zpet(f"/portal/montaz/{cislo}", ("Montáž zahájená." if sk else "Montáž zahájena.") if novy == "probiha"
                 else ("Montáž dokončená, ďakujeme." if sk else "Montáž dokončena, děkujeme."))


@router.post("/portal/montaz/{cislo}/fotky")
async def fotky(request: Request, cislo: str):
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    form = await request.form()
    soubory = [(s.filename, s.content_type, await s.read()) for s in form.getlist("fotky") if hasattr(s, "read")]
    with db.spojeni() as conn:
        m, _, moje = po.montaz(conn, c["id"], cislo)
        if not moje:
            raise HTTPException(status_code=403, detail="Montáž vám není přidělena.")
        n = mo.pridej_fotky(conn, f"četa {c['nazev']}", cislo, soubory)
    return _zpet(f"/portal/montaz/{cislo}#fotky", (f"Nahrané fotky: {n}" if c["jazyk"] == "sk" else f"Nahráno fotek: {n}"))


@router.get("/portal/montaz/{cislo}/foto/{fid}")
def foto(request: Request, cislo: str, fid: int):
    c = po.aktualni_ceta(request)
    if c is None:
        raise HTTPException(status_code=404, detail="Fotka nenalezena.")
    with db.spojeni() as conn:
        m, _, moje = po.montaz(conn, c["id"], cislo)
        if not moje:
            raise HTTPException(status_code=404, detail="Fotka nenalezena.")
        r = mo.foto(conn, m["id"], fid)
    return Response(bytes(r["data"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=3600"})


# --- servisní zásahy a reklamace přidělené četě

def _servis_cety(conn, ceta, cislo):
    from . import servis as sv
    s = sv.pripad(conn, cislo)
    if s["ceta_id"] != ceta["id"]:
        raise HTTPException(status_code=404, detail="Zásah nenalezen.")
    return s


@router.get("/portal/servis/{cislo}")
def servis_detail(request: Request, cislo: str, zprava: str = ""):
    from . import servis as sv
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    with db.spojeni() as conn:
        s = _servis_cety(conn, c, cislo)
        fotky_ = sv.fotky(conn, s["id"])
        obchodnik = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS jmeno, telefon, email FROM uzivatel WHERE email = %s",
                                 (s["resitel"],)).fetchone() if s["resitel"] else None
    return _stranka(request, "portal_servis.html", c, s=s, fotky=fotky_, obchodnik=obchodnik, zprava=zprava,
                    STAVY=sv.STAVY, DRUHY=sv.DRUHY)


@router.post("/portal/servis/{cislo}/hlaseni")
async def servis_hlaseni(request: Request, cislo: str):
    from . import servis as sv
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    f = await _form(request)
    with db.spojeni() as conn:
        _servis_cety(conn, c, cislo)
        sv.hlaseni_cety(conn, c, cislo, f.get("hotovo") == "1", f.get("hlaseni"))
    sk = c["jazyk"] == "sk"
    return _zpet(f"/portal/servis/{cislo}", ("Ďakujeme, hlásenie sme dostali." if sk else "Děkujeme, hlášení jsme dostali."))


@router.post("/portal/servis/{cislo}/fotky")
async def servis_fotky(request: Request, cislo: str):
    from . import servis as sv
    try:
        c = _ceta(request)
    except _Prihlasit:
        return RedirectResponse("/portal/prihlaseni", status_code=303)
    form = await request.form()
    soubory = [(x.filename, x.content_type, await x.read()) for x in form.getlist("fotky") if hasattr(x, "read")]
    with db.spojeni() as conn:
        _servis_cety(conn, c, cislo)
        n = sv.pridej_fotky(conn, f"četa {c['nazev']}", cislo, soubory)
    return _zpet(f"/portal/servis/{cislo}#fotky", (f"Nahrané fotky: {n}" if c["jazyk"] == "sk" else f"Nahráno fotek: {n}"))


@router.get("/portal/servis/{cislo}/foto/{fid}")
def servis_foto(request: Request, cislo: str, fid: int):
    from . import servis as sv
    c = po.aktualni_ceta(request)
    if c is None:
        raise HTTPException(status_code=404, detail="Fotka nenalezena.")
    with db.spojeni() as conn:
        s = _servis_cety(conn, c, cislo)
        r = sv.foto(conn, s["id"], fid)
    return Response(bytes(r["data"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=3600"})
