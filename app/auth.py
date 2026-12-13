"""Přihlášení firemním Google účtem, relace a role.

Tok: tlačítko „Přihlásit se přes Google“ (Google Identity Services) vrátí ID token, stránka ho pošle
na POST /auth/google. Server ověří podpis, audience (náš OAuth Client ID), ověřený e-mail a povolenou
doménu, založí nebo aktualizuje uživatele a vydá podepsanou cookie relace (jen e-mail, 12 h).
Role se při každém požadavku čtou z databáze, takže odebrání role nebo zablokování platí okamžitě.

Nový uživatel z povolené domény nemá žádnou roli a vidí stránku „čeká na přidělení role“.
E-maily z proměnné ADMINI dostanou roli administrátora automaticky. Když ADMINI není nastavená
a v databázi zatím žádný administrátor není, stane se jím první přihlášený uživatel.
"""
from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import audit, db, nastaveni

COOKIE = "wfk_relace"
PLATNOST_S = 12 * 3600


class Neprihlasen(Exception):
    pass


class BezRole(Exception):
    pass


def _serializer():
    return URLSafeTimedSerializer(nastaveni.session_key(), salt="wfk-relace")


def over_google_token(token):
    """Vrátí (email, jmeno) z ověřeného Google ID tokenu, jinak vyhodí HTTPException 401."""
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token
    if not nastaveni.google_client_id():
        raise HTTPException(status_code=503, detail="Přihlášení Googlem není nastavené (GOOGLE_CLIENT_ID).")
    try:
        info = id_token.verify_oauth2_token(token, g_requests.Request(), nastaveni.google_client_id())
    except ValueError:
        raise HTTPException(status_code=401, detail="Neplatné přihlášení Google.")
    if not info.get("email_verified"):
        raise HTTPException(status_code=401, detail="E-mail účtu Google není ověřený.")
    return info["email"].lower(), info.get("name") or info["email"]


def domena_povolena(email):
    return email.rsplit("@", 1)[-1] in nastaveni.povolene_domeny()


def prihlas(email, jmeno):
    """Najde nebo založí uživatele, zapíše přihlášení do auditu a vrátí záznam uživatele."""
    email = email.lower()
    if not domena_povolena(email):
        # mimo firemní domény jen účty, které předem založil administrátor
        with db.spojeni() as conn:
            if not conn.execute("SELECT 1 FROM uzivatel WHERE email = %s", (email,)).fetchone():
                raise HTTPException(status_code=403, detail="Přihlásit se lze firemním účtem ("
                                    + ", ".join(nastaveni.povolene_domeny()) + ") nebo účtem, který založil administrátor.")
    with db.spojeni() as conn:
        # zámek proti souběžnému přihlášení dvou prvních uživatelů (oba by se stali administrátory)
        conn.execute("SELECT pg_advisory_xact_lock(4711)")
        u = conn.execute("SELECT * FROM uzivatel WHERE email = %s FOR UPDATE", (email,)).fetchone()
        if u is not None and not u["aktivni"]:
            raise HTTPException(status_code=403, detail="Účet je zablokovaný. Obraťte se na administrátora.")
        role = list(u["role"]) if u else []
        chce_admina = email in nastaveni.admini()
        if not nastaveni.admini():
            existuje_admin = conn.execute(
                "SELECT 1 FROM uzivatel WHERE 'admin' = ANY(role) AND aktivni").fetchone() is not None
            chce_admina = not existuje_admin
        if chce_admina and "admin" not in role:
            role.append("admin")
        if u is None:
            u = conn.execute(
                "INSERT INTO uzivatel (email, jmeno, role, posledni_prihlaseni) VALUES (%s, %s, %s, now()) "
                "RETURNING *", (email, jmeno, role)).fetchone()
            audit.zapis(conn, email, "uzivatel", email, "zalozeni", None,
                        {"jmeno": jmeno, "role": role, "zdroj": "první přihlášení"})
        else:
            if role != list(u["role"]):
                audit.zapis(conn, email, "uzivatel", email, "zmena", {"role": list(u["role"])},
                            {"role": role, "zdroj": "ADMINI / první administrátor"})
            u = conn.execute(
                "UPDATE uzivatel SET jmeno = CASE WHEN jmeno = '' THEN %s ELSE jmeno END, role = %s, "
                "posledni_prihlaseni = now() WHERE email = %s RETURNING *", (jmeno, role, email)).fetchone()
        audit.zapis(conn, email, "uzivatel", email, "prihlaseni")
    return u


def vydej_cookie(response, email):
    response.set_cookie(COOKIE, _serializer().dumps(email), max_age=PLATNOST_S, httponly=True,
                        secure=nastaveni.cookie_secure(), samesite="lax")


def zrus_cookie(response):
    response.delete_cookie(COOKIE)


def aktualni_uzivatel(request: Request):
    """Aktivní uživatel z cookie relace, nebo None."""
    c = request.cookies.get(COOKIE)
    if not c:
        return None
    try:
        email = _serializer().loads(c, max_age=PLATNOST_S)
    except (BadSignature, SignatureExpired):
        return None
    with db.spojeni() as conn:
        u = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email,)).fetchone()
        if u is None or not u["aktivni"]:
            return None
        from . import prava
        u["prava"] = prava.efektivni(conn, u)          # výsledná práva (role + výjimky), čtou se při každém požadavku
        from . import vlastnik                          # vlastník záznamu z adresy dostane práva ke správě
        cesta = request.url.path
        if cesta == "/api/panel":
            cesta = request.query_params.get("cesta") or ""
        vlastnik.povys(conn, u, cesta)
    return u


def prihlaseny(request: Request):
    """Závislost: přihlášený uživatel s alespoň jednou rolí."""
    u = aktualni_uzivatel(request)
    if u is None:
        raise Neprihlasen()
    if not u["role"]:
        raise BezRole()
    return u


def ma_roli(u, *role):
    """Má uživatel některou z rolí (administrátor vždy). Pro oprávnění používat pravo() / prava.smi()."""
    mam = set(u["role"])
    return "admin" in mam or any(r in mam for r in role)


def pravo(modul, akce="cteni"):
    """Závislost: uživatel musí mít právo na akci v modulu (matice práv, Správa → Role a práva).

    Při rozsahu „jen moje“ se u adres s číslem poptávky (/poptavky/{cislo}…) nebo zakázky (/zakazky/{cislo}…)
    rovnou ověří, že záznam patří uživateli."""
    from . import prava

    def zavislost(request: Request, u=Depends(prihlaseny)):
        prava.over(u, modul, akce)
        if prava.rozsah(u, modul, akce) == "moje":
            _over_vlastnika(request, u, modul)
        return u
    return zavislost


def zvlastni(klic):
    """Závislost: zvláštní právo (schválení kalkulace, výjimka zálohy, export…)."""
    from . import prava

    def zavislost(u=Depends(prihlaseny)):
        prava.over_zvlastni(u, klic)
        return u
    return zavislost


def _over_vlastnika(request, u, modul):
    from . import prava
    cislo = request.path_params.get("cislo")
    if not cislo:
        return
    cesta = request.url.path
    with db.spojeni() as conn:
        if cesta.startswith("/poptavky/"):
            p = conn.execute("SELECT obchodnik, technik, vytvoril FROM poptavka WHERE cislo = %s", (cislo,)).fetchone()
        elif cesta.startswith("/zakazky/"):
            p = conn.execute("SELECT p.obchodnik, p.technik, p.vytvoril FROM zakazka z JOIN poptavka p "
                             "ON p.id = z.poptavka_id WHERE z.cislo = %s", (cislo,)).fetchone()
        else:
            return
    if p is not None and not prava.je_moje(u, p):
        raise HTTPException(status_code=403, detail="Tento záznam nepatří vám (máte právo jen na svoje záznamy).")


def vyzaduje(*role):
    """Závislost: uživatel musí mít některou z rolí (administrátor smí vše)."""
    def zavislost(u=Depends(prihlaseny)):
        if not ma_roli(u, *role):
            raise HTTPException(status_code=403, detail="K této části nemáte oprávnění.")
        return u
    return zavislost
