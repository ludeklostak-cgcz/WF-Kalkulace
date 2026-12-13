"""Reklamace (/reklamace) a servis (/servis): přehled, nový záznam (z firmy nebo zakázky), detail se stavy,
přidělením čety, fotkami, náklady a potvrzením klientovi (tisk / e-mail). Obě části mají stejné trasy."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from . import auth, db, prava
from . import servis as sv
from .prijem_web import zaklad_url
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


def _kontext(u, druh):
    m = sv.MODUL[druh]
    return {"DRUH": druh, "DRUHY": sv.DRUHY, "STAVY": sv.STAVY, "STAVY_DRUHU": sv.STAVY_DRUHU[druh], "BARVY": sv.BARVY,
            "TYPY": sv.TYPY, "ZPUSOBY": sv.ZPUSOBY, "UPLATNENI": sv.UPLATNENI, "URL": sv.URL[druh],
            "ceny": prava.zvlastni(u, "ceny") or prava.smi(u, m, "uprava"),
            "muze_zapis": prava.smi(u, m, "zapis"), "muze_uprava": prava.smi(u, m, "uprava"),
            "muze_mazani": prava.smi(u, m, "mazani")}


def _firma_nazev(conn):
    from . import nastaveni_firmy
    return nastaveni_firmy.nacti(conn, "firma").get("nazev") or "WOOD FORTE"


def _over_druh(s, druh):
    if s["druh"] != druh:
        raise HTTPException(status_code=404, detail="Záznam nenalezen.")


def _trasy(druh):
    url = sv.URL[druh]
    modul = sv.MODUL[druh]

    @router.get(url, name=f"{druh}_seznam")
    def seznam(request: Request, stav: str = "", q: str = "", zprava: str = "", u=Depends(auth.pravo(modul, "cteni"))):
        with db.spojeni() as conn:
            s = sv.seznam(conn, druh, stav, q.strip())
            souhrn = sv.souhrn(conn, druh)
        return _stranka(request, "servis_seznam.html", u, seznam=s, souhrn=souhrn, stav=stav, q=q, zprava=zprava,
                        **_kontext(u, druh))

    @router.get(url + "/nova", name=f"{druh}_nova")
    def nova(request: Request, firma: str = "", zakazka: str = "", u=Depends(auth.pravo(modul, "zapis"))):
        with db.spojeni() as conn:
            v = sv.predvyplnit(conn, druh, int(firma) if firma.isdigit() else None, zakazka.strip().upper() or None)
            lide = _lide(conn, modul)
        return _stranka(request, "servis.html", u, s=None, v=v, udalosti=[], fotky=[], cety=[], lide=lide,
                        **_kontext(u, druh))

    @router.post(url + "/nova", name=f"{druh}_nova_uloz")
    async def nova_uloz(request: Request, u=Depends(auth.pravo(modul, "zapis"))):
        f = await _form(request)
        with db.spojeni() as conn:
            cislo = sv.zaloz(conn, u["email"], druh, f)
        return _zpet(f"{url}/{cislo}", f"{sv.DRUHY[druh]} založena")

    @router.get(url + "/{cislo}", name=f"{druh}_detail")
    def detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo(modul, "cteni"))):
        from . import montaze
        with db.spojeni() as conn:
            s = sv.pripad(conn, cislo)
            _over_druh(s, druh)
            return _stranka(request, "servis.html", u, s=s, v=dict(s, firma=s["firma"]), udalosti=sv.udalosti(conn, s["id"]),
                            fotky=sv.fotky(conn, s["id"]), cety=montaze.cety(conn), lide=_lide(conn, modul),
                            zprava=zprava, **_kontext(u, druh))

    @router.post(url + "/{cislo}", name=f"{druh}_uloz")
    async def uloz(request: Request, cislo: str, u=Depends(auth.pravo(modul, "uprava"))):
        f = await _form(request)
        with db.spojeni() as conn:
            _over_druh(sv.pripad(conn, cislo), druh)
            zmena = sv.uloz(conn, u["email"], cislo, f)
        return _zpet(f"{url}/{cislo}", "Uloženo" if zmena else "Beze změny")

    @router.post(url + "/{cislo}/stav", name=f"{druh}_stav")
    async def stav(request: Request, cislo: str, u=Depends(auth.pravo(modul, "uprava"))):
        f = await _form(request)
        if f.get("stav") == "zruseno":
            prava.over(u, modul, "mazani")
        with db.spojeni() as conn:
            _over_druh(sv.pripad(conn, cislo), druh)
            sv.zmen_stav(conn, u["email"], cislo, f.get("stav") or "", f)
        return _zpet(f"{url}/{cislo}", f"Stav: {sv.STAVY.get(f.get('stav'), '')}")

    @router.post(url + "/{cislo}/naklady", name=f"{druh}_naklady")
    async def naklady(request: Request, cislo: str, u=Depends(auth.pravo(modul, "uprava"))):
        f = await _form(request)
        with db.spojeni() as conn:
            _over_druh(sv.pripad(conn, cislo), druh)
            sv.uloz_naklady(conn, u["email"], cislo, f.get("naklady"))
        return _zpet(f"{url}/{cislo}", "Náklady uloženy")

    @router.post(url + "/{cislo}/ceta", name=f"{druh}_ceta")
    async def ceta(request: Request, cislo: str, u=Depends(auth.pravo(modul, "uprava"))):
        f = await _form(request)
        cid = int(f["ceta_id"]) if str(f.get("ceta_id") or "").isdigit() else None
        with db.spojeni() as conn:
            _over_druh(sv.pripad(conn, cislo), druh)
            kanaly = sv.prirad_cetu(conn, u["email"], cislo, cid, zaklad_url(request))
        return _zpet(f"{url}/{cislo}", ("Četa přidělena" + (f" – odesláno: {', '.join(kanaly)}" if kanaly else "")) if cid
                     else "Četa odebrána")

    @router.post(url + "/{cislo}/fotky", name=f"{druh}_fotky")
    async def fotky(request: Request, cislo: str, u=Depends(auth.pravo(modul, "uprava"))):
        form = await request.form()
        soubory = [(x.filename, x.content_type, await x.read()) for x in form.getlist("fotky") if hasattr(x, "read")]
        with db.spojeni() as conn:
            _over_druh(sv.pripad(conn, cislo), druh)
            n = sv.pridej_fotky(conn, u["email"], cislo, soubory)
        return _zpet(f"{url}/{cislo}#fotky", f"Nahráno fotek: {n}")

    @router.get(url + "/{cislo}/foto/{fid}", name=f"{druh}_foto")
    def foto(cislo: str, fid: int, u=Depends(auth.pravo(modul, "cteni"))):
        with db.spojeni() as conn:
            s = sv.pripad(conn, cislo)
            _over_druh(s, druh)
            r = sv.foto(conn, s["id"], fid)
        return Response(bytes(r["data"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=3600"})

    @router.post(url + "/{cislo}/foto/{fid}/smazat", name=f"{druh}_foto_smaz")
    def foto_smaz(cislo: str, fid: int, u=Depends(auth.pravo(modul, "uprava"))):
        with db.spojeni() as conn:
            _over_druh(sv.pripad(conn, cislo), druh)
            sv.smaz_fotku(conn, u["email"], cislo, fid)
        return _zpet(f"{url}/{cislo}#fotky", "Fotka smazána")

    if druh == "reklamace":
        @router.get(url + "/{cislo}/potvrzeni", name="reklamace_potvrzeni")
        def potvrzeni(request: Request, cislo: str, druh_p: str = "prijeti", u=Depends(auth.pravo(modul, "cteni"))):
            with db.spojeni() as conn:
                s = sv.pripad(conn, cislo)
                _over_druh(s, druh)
                firma = _firma_nazev(conn)
                from . import nastaveni_firmy
                udaje = nastaveni_firmy.nacti(conn, "firma")
            predmet, odst = sv.potvrzeni_text(s, "vyrizeni" if druh_p == "vyrizeni" else "prijeti", firma)
            return _stranka(request, "servis_potvrzeni.html", u, s=s, predmet=predmet, odstavce=odst, firma=firma,
                            udaje=udaje)

        @router.post(url + "/{cislo}/potvrzeni", name="reklamace_potvrzeni_poslat")
        async def potvrzeni_poslat(request: Request, cislo: str, u=Depends(auth.pravo(modul, "uprava"))):
            f = await _form(request)
            with db.spojeni() as conn:
                komu = sv.posli_potvrzeni(conn, u["email"], cislo, "vyrizeni" if f.get("druh_p") == "vyrizeni" else "prijeti",
                                          _firma_nazev(conn))
            return _zpet(f"{url}/{cislo}", f"Potvrzení odesláno na {komu}")


def _lide(conn, modul):
    from . import vlastnik
    return vlastnik.lide_s_pravem(conn, modul)


for _druh in sv.DRUHY:
    _trasy(_druh)
