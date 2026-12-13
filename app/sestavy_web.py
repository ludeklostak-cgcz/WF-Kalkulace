"""Šablony sestav: Správa → Šablony sestav (/nastaveni/sestavy) a generování /sestavy/<kód>.<formát>?id=…"""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from . import auth, db, prava, sestavy
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


@router.get("/nastaveni/sestavy")
def sestavy_seznam(request: Request, kontext: str = "", zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        nast = sestavy.nastaveni(conn)
    radky = [(k, d) for k, d in sestavy.SESTAVY.items() if not kontext or d["kontext"] == kontext]
    pocty = {}
    for d in sestavy.SESTAVY.values():
        pocty[d["kontext"]] = pocty.get(d["kontext"], 0) + 1
    return _stranka(request, "sestavy.html", u, radky=radky, nast=nast, kontext=kontext, pocty=pocty,
                    KONTEXTY=sestavy.KONTEXTY, zprava=zprava)


@router.get("/nastaveni/sestavy/{kod}")
def sestava_detail(request: Request, kod: str, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    d = sestavy.SESTAVY.get(kod)
    if not d:
        raise HTTPException(status_code=404, detail="Sestava neexistuje.")
    with db.spojeni() as conn:
        n = sestavy.nastaveni(conn)[kod]
        ukazka = None
        if d["druh"] == "dokument":                       # odkaz na ukázku s posledním záznamem kontextu
            sql = {"zakazka": "SELECT cislo AS id FROM zakazka ORDER BY id DESC LIMIT 1",
                   "produkt": "SELECT id::text AS id FROM skladova_karta WHERE prodejni AND smazano IS NULL ORDER BY id DESC LIMIT 1",
                   "karta": "SELECT id::text AS id FROM skladova_karta WHERE skladova AND smazano IS NULL ORDER BY id DESC LIMIT 1"
                   }.get(d["kontext"])
            r = conn.execute(sql).fetchone() if sql else {"id": ""}
            ukazka = r["id"] if r else None
    return _stranka(request, "sestava.html", u, kod=kod, d=d, n=n, ukazka=ukazka, KONTEXTY=sestavy.KONTEXTY,
                    BARVY=sestavy.BARVY, zprava=zprava, muze_upravit=prava.smi(u, "sprava", "uprava"))


@router.post("/nastaveni/sestavy/{kod}")
async def sestava_uloz(request: Request, kod: str, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        sestavy.uloz(conn, u["email"], kod, f)
    return _zpet(f"/nastaveni/sestavy/{kod}", "Sestava uložena")


@router.get("/sestavy/{kod}.{fmt}")
def sestava_vytvor(kod: str, fmt: str, id: str = "", jazyk: str = "", u=Depends(auth.prihlaseny)):
    if fmt not in ("pdf", "xlsx"):
        raise HTTPException(status_code=404, detail="Neznámý formát.")
    from . import preklady_dok
    with db.spojeni() as conn:
        obsah, mime, jmeno = preklady_dok.vyrob(jazyk or u.get("jazyk") or "cs", lambda: sestavy.vytvor(conn, u, kod, fmt, id))
    return Response(obsah, media_type=mime, headers={
        "Content-Disposition": f"{'inline' if fmt == 'pdf' else 'attachment'}; filename*=UTF-8''{quote(jmeno)}"})
