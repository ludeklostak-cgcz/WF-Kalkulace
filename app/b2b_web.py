"""Stránky Nabídky dodavatelů (B2B): /cenik/b2b – export poptávkové tabulky a import vyplněné."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from psycopg.types.json import Jsonb

from . import auth, b2b, db, prava

router = APIRouter(prefix="/cenik/b2b")
MAX_SOUBOR = 10 * 1024 * 1024


def _stranka(request, sablona, u, **kontext):
    from .main import stranka
    return stranka(request, sablona, u, **kontext)


@router.get("")
def b2b_stranka(request: Request, zprava: str = "", u=Depends(auth.pravo("cenik", "uprava"))):
    prava.over_zvlastni(u, "b2b")
    with db.spojeni() as conn:
        kat = b2b.kategorie(conn)
        historie = conn.execute("SELECT * FROM cenik_verze WHERE zdroj LIKE 'B2B nabídka%%' ORDER BY cislo DESC LIMIT 20"
                                ).fetchall()
    return _stranka(request, "cenik_b2b.html", u, kategorie=kat, historie=historie, zprava=zprava)


@router.post("/export")
async def b2b_export(request: Request, u=Depends(auth.pravo("cenik", "uprava"))):
    prava.over_zvlastni(u, "b2b")
    prava.over_zvlastni(u, "export")
    form = await request.form()
    ids = str(form.get("ids", "")).replace(",", "\n").replace(";", "\n").split("\n")
    with db.spojeni() as conn:
        polozky = b2b.vyber(conn, form.getlist("kategorie"), ids)
    if not polozky:
        raise HTTPException(status_code=400, detail="Vyberte aspoň jednu kategorii nebo zadejte ID položek.")
    dodavatel = str(form.get("dodavatel", "")).strip()
    nazev = "Poptavka_cen_WOOD_FORTE" + (f"_{dodavatel}" if dodavatel else "") + ".xlsx"
    return Response(b2b.export_xlsx(polozky, dodavatel),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nazev)}"})


@router.post("/import")
async def b2b_import(soubor: UploadFile = File(...), dodavatel: str = Form(...), platnost: str = Form(""),
                     u=Depends(auth.pravo("cenik", "uprava"))):
    prava.over_zvlastni(u, "b2b")
    if not dodavatel.strip():
        raise HTTPException(status_code=400, detail="Vyplňte dodavatele.")
    obsah = await soubor.read(MAX_SOUBOR + 1)
    if len(obsah) > MAX_SOUBOR:
        raise HTTPException(status_code=400, detail="Soubor je větší než 10 MB.")
    radky, varovani = b2b.nacti(obsah)
    with db.spojeni() as conn:
        nid = conn.execute(
            "INSERT INTO import_navrh (autor, druh, soubor, data) VALUES (%s, 'b2b', %s, %s) RETURNING id",
            (u["email"], soubor.filename or "", Jsonb({"radky": radky, "varovani": varovani,
                                                      "dodavatel": dodavatel.strip(), "platnost": platnost.strip()}))
        ).fetchone()["id"]
    return RedirectResponse(f"/cenik/b2b/{nid}", status_code=303)


def _navrh(conn, nid):
    import uuid
    try:
        uuid.UUID(nid)
    except ValueError:
        raise HTTPException(status_code=404, detail="Import nenalezen.")
    n = conn.execute("SELECT * FROM import_navrh WHERE id = %s AND druh = 'b2b'", (nid,)).fetchone()
    if n is None:
        raise HTTPException(status_code=404, detail="Import nenalezen.")
    return n


@router.get("/{nid}")
def b2b_nahled(request: Request, nid: str, u=Depends(auth.pravo("cenik", "uprava"))):
    prava.over_zvlastni(u, "b2b")
    with db.spojeni() as conn:
        n = _navrh(conn, nid)
        radky = b2b.nahled(conn, n["data"]["radky"])
    return _stranka(request, "cenik_b2b_nahled.html", u, n=n, radky=radky, varovani=n["data"]["varovani"])


@router.post("/{nid}/potvrdit")
async def b2b_potvrdit(request: Request, nid: str, u=Depends(auth.pravo("cenik", "uprava"))):
    prava.over_zvlastni(u, "b2b")
    form = await request.form()
    with db.spojeni() as conn:
        n = _navrh(conn, nid)
        if n["pouzito"]:
            raise HTTPException(status_code=409, detail=f"Tento import už byl uložen jako verze {n['pouzito']}.")
        d = n["data"]
        verze, pocet = b2b.proved(conn, u["email"], d["radky"], set(form.getlist("id")), d["dodavatel"], d["platnost"])
        if verze is None:
            return RedirectResponse("/cenik/b2b?zprava=" + quote("Žádná změna B2B cen – nic se neuložilo."),
                                    status_code=303)
        conn.execute("UPDATE import_navrh SET pouzito = %s WHERE id = %s", (verze, nid))
    return RedirectResponse(f"/cenik/verze/{verze}", status_code=303)
