"""Přihlášení e-mailem a heslem (pro uživatele bez Google účtu).

- Účet zakládá jen administrátor (Uživatelé); heslo si uživatel nastaví z pozvánky (odkaz platí 72 h) nebo přes
  „Zapomenuté heslo“ (odkaz 1 h). Odkazy jsou jednorázové, v DB je jen SHA-256 tokenu.
- Heslo: scrypt (n=2^14, r=8, p=1, 16B sůl), min. 10 znaků.
- Ochrana proti hádání: po 5 chybných pokusech zámek účtu na 15 minut; odpověď neprozradí, zda účet existuje.
"""
import base64
import datetime
import hashlib
import hmac
import secrets

from . import audit

MIN_DELKA = 10
POKUSU = 5
ZAMEK_MIN = 15
PLATNOST_H = {"pozvanka": 72, "obnova": 1}
_N, _R, _P = 2 ** 14, 8, 1


def _b64(b):
    return base64.b64encode(b).decode()


def zahashuj(heslo):
    sul = secrets.token_bytes(16)
    h = hashlib.scrypt(heslo.encode(), salt=sul, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64(sul)}${_b64(h)}"


def over(heslo, ulozene):
    try:
        druh, n, r, p, sul, h = (ulozene or "").split("$")
        if druh != "scrypt":
            return False
        x = hashlib.scrypt((heslo or "").encode(), salt=base64.b64decode(sul), n=int(n), r=int(r), p=int(p),
                           dklen=len(base64.b64decode(h)))
        return hmac.compare_digest(x, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


_FALESNY = zahashuj(secrets.token_hex(8))      # vyrovná čas odpovědi u neexistujícího účtu


def chyba_hesla(heslo, heslo2, email=""):
    """Kontrola nového hesla; vrací text chyby nebo None."""
    if len(heslo or "") < MIN_DELKA:
        return f"Heslo musí mít aspoň {MIN_DELKA} znaků."
    if heslo != heslo2:
        return "Hesla se neshodují."
    if email and heslo.strip().lower() in (email.lower(), email.split("@")[0].lower()):
        return "Heslo nesmí být stejné jako e-mail."
    if len(set(heslo)) < 4:
        return "Heslo je příliš jednoduché."
    return None


def prihlas(conn, email, heslo):
    """Ověří e-mail a heslo. Vrací (uživatel, None) nebo (None, text chyby)."""
    email = (email or "").strip().lower()
    obecna = "Nesprávný e-mail nebo heslo."
    u = conn.execute("SELECT * FROM uzivatel WHERE email = %s FOR UPDATE", (email,)).fetchone()
    if not u or not u["heslo_hash"]:
        over(heslo, _FALESNY)
        return None, obecna
    ted = datetime.datetime.now(datetime.timezone.utc)
    if u["zamceno_do"] and u["zamceno_do"] > ted:
        return None, "Příliš mnoho chybných pokusů – zkuste to znovu za 15 minut, nebo si nechte poslat nové heslo."
    if not over(heslo, u["heslo_hash"]):
        pokusy = u["neuspesne_pokusy"] + 1
        zamek = ted + datetime.timedelta(minutes=ZAMEK_MIN) if pokusy >= POKUSU else None
        conn.execute("UPDATE uzivatel SET neuspesne_pokusy = %s, zamceno_do = %s WHERE email = %s",
                     (0 if zamek else pokusy, zamek, email))
        if zamek:
            audit.zapis(conn, email, "uzivatel", email, "zmena", None, {"zamek_hesla": f"{POKUSU} chybných pokusů"})
        return None, obecna
    if not u["aktivni"]:
        return None, "Účet je zablokovaný. Obraťte se na administrátora."
    u = conn.execute("UPDATE uzivatel SET neuspesne_pokusy = 0, zamceno_do = NULL, posledni_prihlaseni = now() "
                     "WHERE email = %s RETURNING *", (email,)).fetchone()
    audit.zapis(conn, email, "uzivatel", email, "prihlaseni", None, {"zpusob": "e-mail a heslo"})
    return u, None


def nastav(conn, kdo, email, heslo):
    conn.execute("UPDATE uzivatel SET heslo_hash = %s, heslo_nastaveno = now(), neuspesne_pokusy = 0, zamceno_do = NULL "
                 "WHERE email = %s", (zahashuj(heslo), email))
    conn.execute("UPDATE heslo_token SET pouzito = now() WHERE email = %s AND pouzito IS NULL", (email,))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", None, {"heslo": "nastaveno"})


def zrus(conn, kdo, email):
    conn.execute("UPDATE uzivatel SET heslo_hash = NULL, heslo_nastaveno = NULL WHERE email = %s", (email,))
    conn.execute("UPDATE heslo_token SET pouzito = now() WHERE email = %s AND pouzito IS NULL", (email,))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", None, {"heslo": "zrušeno"})


def _hash_tokenu(token):
    return hashlib.sha256(token.encode()).hexdigest()


def vytvor_odkaz(conn, kdo, email, ucel, zaklad):
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO heslo_token (token_hash, email, ucel, plati_do, vytvoril) "
                 "VALUES (%s, %s, %s, now() + %s * interval '1 hour', %s)",
                 (_hash_tokenu(token), email, ucel, PLATNOST_H[ucel], kdo))
    return f"{zaklad.rstrip('/')}/heslo/nastavit?t={token}"


def token(conn, token):
    """Platný nepoužitý odkaz → řádek (s uživatelem), jinak None."""
    if not token:
        return None
    return conn.execute(
        "SELECT t.*, u.jmeno, u.aktivni FROM heslo_token t JOIN uzivatel u ON u.email = t.email "
        "WHERE t.token_hash = %s AND t.pouzito IS NULL AND t.plati_do > now()", (_hash_tokenu(token),)).fetchone()


def posli_odkaz(conn, kdo, email, ucel, zaklad):
    """Vytvoří odkaz a pošle ho e-mailem (Microsoft 365). Vrací (odeslano, url)."""
    from . import brany
    u = conn.execute("SELECT * FROM uzivatel WHERE email = %s", (email,)).fetchone()
    url = vytvor_odkaz(conn, kdo, email, ucel, zaklad)
    osloveni = f"Dobrý den{', ' + u['jmeno'] if u and u['jmeno'] else ''},"
    if ucel == "pozvanka":
        predmet = "Přístup do WOOD FORTE ERP – nastavte si heslo"
        uvod = "administrátor vám založil účet v ERP systému WOOD FORTE. Heslo si nastavíte na tomto odkazu:"
        platnost = "Odkaz platí 72 hodin a jde použít jen jednou."
    else:
        predmet = "WOOD FORTE ERP – obnova hesla"
        uvod = "požádali jste o nové heslo do ERP systému WOOD FORTE. Nastavíte ho na tomto odkazu:"
        platnost = "Odkaz platí 1 hodinu a jde použít jen jednou. Pokud jste o obnovu nežádali, zprávu ignorujte."
    text = f"{osloveni}\n\n{uvod}\n{url}\n\n{platnost}\nPřihlašovací jméno je váš e-mail: {email}\n\nWOOD FORTE"
    html = (f"<div style='font-family:Arial,sans-serif;font-size:15px;color:#1d2733'><p>{osloveni}</p><p>{uvod}</p>"
            f"<p><a href='{url}' style='display:inline-block;background:#1f9461;color:#fff;padding:11px 20px;"
            f"border-radius:8px;text-decoration:none;font-weight:bold'>Nastavit heslo</a></p>"
            f"<p style='color:#5b6b7b;font-size:13px'>{platnost}<br>Přihlašovací jméno je váš e-mail: {email}</p>"
            f"<p>WOOD FORTE</p></div>")
    try:
        brany.email_odesli(brany.sestav_email(email, predmet, html, text, odesilatel="WOOD FORTE ERP"))
        return True, url
    except brany.ChybaBrany:
        return False, url
