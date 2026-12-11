"""Správa → Role a práva: matice rolí (moduly × akce s rozsahem, zvláštní práva) a výjimky u uživatele."""
from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, db, prava
from .sklad_web import _form, _stranka, _zpet

router = APIRouter()


def _kontext():
    return {"MODULY": prava.MODULY, "AKCE": prava.AKCE, "ROZSAHY": prava.ROZSAHY, "ZVLASTNI": prava.ZVLASTNI}


@router.get("/role")
def role_seznam(request: Request, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        role = prava.role_seznam(conn)
        matice = {r["kod"]: prava.matice_role(conn, r["kod"]) for r in role}
    return _stranka(request, "role.html", u, role=role, matice=matice, zprava=zprava,
                    muze_upravit=prava.smi(u, "sprava", "uprava"), **_kontext())


@router.post("/role/nova")
async def role_nova(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        kod = prava.zaloz_roli(conn, u["email"], f.get("kod") or f.get("nazev"), f.get("nazev"), f.get("podle") or None)
    return _zpet(f"/role/{kod}", "Role založena – nastavte práva")


@router.get("/role/uzivatel")
def uzivatel_prava(request: Request, email: str, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        x = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email.lower(),)).fetchone()
        if x is None:
            raise HTTPException(status_code=404, detail="Uživatel nenalezen.")
        x = dict(x)
        vyjimky = prava.vyjimky(conn, x["email"])
        efektivni = prava.efektivni(conn, x)
        bez_vyjimek = prava.efektivni(conn, {**x, "email": ""})          # jen z rolí
        nazvy = {r["kod"]: r["nazev"] for r in prava.role_seznam(conn)}
    return _stranka(request, "prava_uzivatele.html", u, x=x, vyjimky=vyjimky, efektivni=efektivni,
                    z_roli=bez_vyjimek, nazvy_roli=nazvy, zprava=zprava, ZADNE=prava.ZADNE,
                    muze_upravit=prava.smi(u, "sprava", "uprava"), **_kontext())


@router.post("/role/uzivatel")
async def uzivatel_prava_uloz(request: Request, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    email = (f.get("email") or "").lower()
    with db.spojeni() as conn:
        x = conn.execute("SELECT role FROM uzivatel WHERE email = %s", (email,)).fetchone()
        if x is None:
            raise HTTPException(status_code=404, detail="Uživatel nenalezen.")
        prava.uloz_vyjimky(conn, u["email"], email, prava.matice_z_formulare(f, vyjimky=True))
    return _zpet(f"/role/uzivatel?email={email}", "Výjimky uloženy")


@router.get("/role/{kod}")
def role_detail(request: Request, kod: str, zprava: str = "", u=Depends(auth.pravo("sprava", "cteni"))):
    with db.spojeni() as conn:
        r = prava.role(conn, kod)
        matice = prava._plna_matice() if kod == "admin" else prava.matice_role(conn, kod)
        lide = conn.execute("SELECT email, jmeno FROM uzivatel WHERE %s = ANY(role) ORDER BY jmeno, email",
                            (kod,)).fetchall()
    return _stranka(request, "role_detail.html", u, r=r, matice=matice, lide=lide, zprava=zprava,
                    muze_upravit=prava.smi(u, "sprava", "uprava") and kod != "admin", **_kontext())


@router.post("/role/{kod}")
async def role_uloz(request: Request, kod: str, u=Depends(auth.pravo("sprava", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        prava.uloz_roli(conn, u["email"], kod, f.get("nazev"), f.get("popis"), prava.matice_z_formulare(f))
    return _zpet(f"/role/{kod}", "Práva role uložena – platí hned pro všechny uživatele s touto rolí")


@router.post("/role/{kod}/smazat")
def role_smaz(kod: str, u=Depends(auth.pravo("sprava", "uprava"))):
    with db.spojeni() as conn:
        prava.smaz_roli(conn, u["email"], kod)
    return _zpet("/role", "Role smazána")
