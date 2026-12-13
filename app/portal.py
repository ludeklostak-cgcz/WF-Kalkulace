"""Portál montážních čet (/portal, Luděk 13. 12. 2026).

Četa se přihlásí bez hesla: zadá e-mail uvedený u čety (číselník zdrojů) a dostane jednorázový odkaz platný
30 minut. Odkaz ve výzvě k montáži (e-mail, SMS) četu přihlásí rovnou. Přihlášení platí 30 dní; zvýšení
„portal_verze“ u čety (Odhlásit všude) nebo vyřazení čety ho okamžitě ukončí.

Četa vidí jen svoje: výzvy, které dostala, montáže, které přijala nebo jí byly přiděleny, a servisní zásahy,
které jí byly přiděleny. Kontakt na klienta vidí až u přijaté montáže. Interní poznámky a ceny jiných čet nevidí.
"""
import datetime as dt
import hashlib
import secrets
from html import escape

from fastapi import HTTPException
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import db, nastaveni

COOKIE = "wfk_portal"
PLATNOST_S = 30 * 24 * 3600
PLATNOST_ODKAZU_MIN = 30
ODKAZU_ZA_HODINU = 5


def _serializer():
    return URLSafeTimedSerializer(nastaveni.session_key(), salt="wfk-portal")


def _hash(t):
    return hashlib.sha256(t.encode()).hexdigest()


def vydej_cookie(response, ceta):
    response.set_cookie(COOKIE, _serializer().dumps({"c": ceta["id"], "v": ceta["portal_verze"]}), max_age=PLATNOST_S,
                        httponly=True, secure=nastaveni.cookie_secure(), samesite="lax")


def zrus_cookie(response):
    response.delete_cookie(COOKIE)


def aktualni_ceta(request):
    c = request.cookies.get(COOKIE)
    if not c:
        return None
    try:
        d = _serializer().loads(c, max_age=PLATNOST_S)
    except (BadSignature, SignatureExpired):
        return None
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM zdroj WHERE id = %s AND druh = 'ceta' AND aktivni", (d.get("c"),)).fetchone()
        if z is None or z["portal_verze"] != d.get("v"):
            return None
        if not z["portal_naposledy"] or z["portal_naposledy"] < dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1):
            conn.execute("UPDATE zdroj SET portal_naposledy = now() WHERE id = %s", (z["id"],))
    return z


def odhlas_vsude(conn, kdo, ceta_id):
    from . import audit
    conn.execute("UPDATE zdroj SET portal_verze = portal_verze + 1 WHERE id = %s", (ceta_id,))
    audit.zapis(conn, kdo, "zdroj", ceta_id, "zmena", None, {"portal": "odhlášeno všude"})


def posli_odkaz(conn, email, zaklad):
    """Jednorázový přihlašovací odkaz na e-mail čety. Vrací True/False jen pro log – uživateli se vždy ukáže
    stejná hláška (nesmí se dát zjistit, které e-maily u čet jsou)."""
    from . import brany
    email = (email or "").strip().lower()
    if "@" not in email or len(email) > 200:
        return False
    c = conn.execute("SELECT * FROM zdroj WHERE druh = 'ceta' AND aktivni AND lower(email) = %s ORDER BY id LIMIT 1",
                     (email,)).fetchone()
    if c is None:
        return False
    posledni = conn.execute("SELECT count(*) AS n FROM portal_odkaz WHERE lower(email) = %s AND vytvoreno > now() - interval '1 hour'",
                            (email,)).fetchone()["n"]
    if posledni >= ODKAZU_ZA_HODINU or not brany.graph_zapnuto():
        return False
    token = secrets.token_urlsafe(24)
    conn.execute("INSERT INTO portal_odkaz (token, ceta_id, email, platnost) VALUES (%s, %s, %s, now() + %s * interval '1 minute')",
                 (_hash(token), c["id"], email, PLATNOST_ODKAZU_MIN))
    odkaz = f"{zaklad.rstrip('/')}/portal/vstup/{token}"
    sk = c["jazyk"] == "sk"
    t = {"predmet": "Prihlásenie do portálu montážnych partií WOOD FORTE", "uvod": "Dobrý deň,",
         "vyzva": f"pre prihlásenie do portálu montážnych partií kliknite na odkaz (platí {PLATNOST_ODKAZU_MIN} minút):",
         "tlacitko": "Prihlásiť sa", "pozn": "Ak ste o prihlásenie nežiadali, správu ignorujte."} if sk else \
        {"predmet": "Přihlášení do portálu čet WOOD FORTE", "uvod": "Dobrý den,",
         "vyzva": f"pro přihlášení do portálu čet klikněte na odkaz (platí {PLATNOST_ODKAZU_MIN} minut):",
         "tlacitko": "Přihlásit se", "pozn": "Pokud jste o přihlášení nežádali, zprávu ignorujte."}
    predmet = t["predmet"]
    text = f"{t['uvod']}\n\n{t['vyzva']}\n{odkaz}\n\n{t['pozn']}\n\nWOOD FORTE"
    html = (f"<p>{t['uvod']}</p><p>{t['vyzva']}</p><p><a href=\"{escape(odkaz)}\" style=\"display:inline-block;"
            f"padding:10px 18px;background:#1f5fa8;color:#fff;border-radius:6px;text-decoration:none\">{t['tlacitko']}</a></p>"
            f"<p>{t['pozn']}</p><p>WOOD FORTE</p>")
    try:
        brany.email_odesli(brany.sestav_email(c["email"], predmet, html, text, "WOOD FORTE – portál čet" if not sk else "WOOD FORTE – portál partií"))
        conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel) VALUES (%s, %s, 'portal')", (c["email"], predmet))
        return True
    except brany.ChybaBrany as e:
        conn.execute("INSERT INTO email_odeslany (komu, predmet, ucel, chyba) VALUES (%s, %s, 'portal', %s)",
                     (c["email"], predmet, str(e)[:500]))
        return False


def prihlas_odkazem(conn, token):
    r = conn.execute("SELECT * FROM portal_odkaz WHERE token = %s FOR UPDATE", (_hash(token or ""),)).fetchone()
    if r is None or r["pouzito"] or r["platnost"] < dt.datetime.now(dt.timezone.utc):
        return None
    conn.execute("UPDATE portal_odkaz SET pouzito = now() WHERE id = %s", (r["id"],))
    return conn.execute("SELECT * FROM zdroj WHERE id = %s AND druh = 'ceta' AND aktivni", (r["ceta_id"],)).fetchone()


# --- data pro četu ----------------------------------------------------------------------------------------------

_MONTAZ = ("SELECT m.id, m.cislo, m.stav, m.misto, m.termin_od, m.termin_do, m.dni, m.osob, m.rozsah, m.pokyny, m.mena, "
           "m.cena_sjednana, m.ceta_id, m.potvrzeno_od, m.zahajeno, m.dokonceno, m.hlaseni, z.cislo AS zakazka_cislo, "
           "p.produkt, zk.nazev AS zakaznik, p.kontakt_id, zk.telefon AS zakaznik_telefon, p.obchodnik "
           "FROM montaz m JOIN zakazka z ON z.id = m.zakazka_id JOIN poptavka p ON p.id = z.poptavka_id "
           "JOIN zakaznik zk ON zk.id = p.zakaznik_id ")


def prehled(conn, ceta_id):
    vyzvy = conn.execute(
        _MONTAZ.replace("SELECT ", "SELECT v.id AS vyzva_id, v.lhuta, v.odeslano, ", 1) +
        "JOIN montaz_vyzva v ON v.montaz_id = m.id WHERE v.ceta_id = %s AND v.stav = 'oslovena' AND m.stav = 'poptavka' "
        "ORDER BY v.lhuta", (ceta_id,)).fetchall()
    moje = conn.execute(_MONTAZ + "WHERE m.ceta_id = %s AND m.stav IN ('potvrzeno', 'probiha') "
                        "ORDER BY coalesce(m.potvrzeno_od, m.termin_od) NULLS LAST", (ceta_id,)).fetchall()
    hotove = conn.execute(_MONTAZ + "WHERE m.ceta_id = %s AND m.stav = 'dokonceno' ORDER BY m.dokonceno DESC LIMIT 20",
                          (ceta_id,)).fetchall()
    return {"vyzvy": vyzvy, "moje": moje, "hotove": hotove}


def montaz(conn, ceta_id, cislo):
    """Montáž pro četu: jen když ji má přidělenou nebo dostala výzvu. → (montáž, výzva | None, je_moje)."""
    m = conn.execute(_MONTAZ + "WHERE m.cislo = %s", (cislo,)).fetchone()
    if m is None:
        raise HTTPException(status_code=404, detail="Montáž nenalezena.")
    v = conn.execute("SELECT * FROM montaz_vyzva WHERE montaz_id = %s AND ceta_id = %s AND stav <> 'ceka' ",
                     (m["id"], ceta_id)).fetchone()
    moje = m["ceta_id"] == ceta_id
    if not moje and v is None:
        raise HTTPException(status_code=404, detail="Montáž nenalezena.")
    return m, v, moje


def kontakty(conn, m):
    """Kontakt na klienta (jen pro přidělenou četu) a na obchodníka WOOD FORTE."""
    klient = None
    if m["kontakt_id"]:
        klient = conn.execute("SELECT jmeno, telefon FROM kontakt WHERE id = %s", (m["kontakt_id"],)).fetchone()
    klient = {"jmeno": (klient or {}).get("jmeno") or m["zakaznik"],
              "telefon": (klient or {}).get("telefon") or m["zakaznik_telefon"] or ""}
    obchodnik = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS jmeno, telefon, email FROM uzivatel WHERE email = %s",
                             (m["obchodnik"],)).fetchone() if m["obchodnik"] else None
    return klient, obchodnik
