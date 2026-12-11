"""Správa uživatelů administrátorem: předem pozvat, přidělit role, zablokovat. Vše jde do auditu."""
from fastapi import HTTPException

from . import audit


def seznam(conn):
    return conn.execute("SELECT * FROM uzivatel ORDER BY aktivni DESC, jmeno, email").fetchall()


def _kontrola_roli(conn, role):
    """Role musí existovat v tabulce role (výchozí i nové ze Správa → Role a práva)."""
    platne = [r["kod"] for r in conn.execute("SELECT kod FROM role ORDER BY poradi, kod").fetchall()]
    nezname = [r for r in role if r not in platne]
    if nezname:
        raise HTTPException(status_code=400, detail="Neznámá role: " + ", ".join(nezname))
    return [r for r in platne if r in role]          # pevné pořadí, bez duplicit


def pozvi(conn, kdo, email, jmeno, role):
    """Založí uživatele předem, aby měl role připravené už při prvním přihlášení."""
    email = email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Neplatný e-mail.")
    role = _kontrola_roli(conn, role)
    if conn.execute("SELECT 1 FROM uzivatel WHERE email = %s", (email,)).fetchone():
        raise HTTPException(status_code=409, detail="Uživatel s tímto e-mailem už existuje.")
    conn.execute("INSERT INTO uzivatel (email, jmeno, role) VALUES (%s, %s, %s)", (email, jmeno.strip(), role))
    audit.zapis(conn, kdo, "uzivatel", email, "zalozeni", None, {"jmeno": jmeno.strip(), "role": role})


def uprav(conn, kdo, email, role, aktivni):
    role = _kontrola_roli(conn, role)
    u = conn.execute("SELECT * FROM uzivatel WHERE email = %s FOR UPDATE", (email,)).fetchone()
    if u is None:
        raise HTTPException(status_code=404, detail="Uživatel nenalezen.")
    stare = {"role": list(u["role"]), "aktivni": u["aktivni"]}
    nove = {"role": role, "aktivni": aktivni}
    if stare == nove:
        return
    if "admin" in stare["role"] and stare["aktivni"] and ("admin" not in role or not aktivni):
        # zámek: dva souběžní administrátoři si nesmí navzájem odebrat práva
        conn.execute("SELECT pg_advisory_xact_lock(4711)")
        zbyvajici = conn.execute("SELECT count(*) AS n FROM uzivatel WHERE 'admin' = ANY(role) AND aktivni "
                                 "AND email <> %s", (email,)).fetchone()["n"]
        if zbyvajici == 0:
            raise HTTPException(status_code=400, detail="Musí zůstat alespoň jeden aktivní administrátor.")
    conn.execute("UPDATE uzivatel SET role = %s, aktivni = %s WHERE email = %s", (role, aktivni, email))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", stare, nove)


def raynet_id(conn, kdo, email, hodnota):
    """ID osoby uživatele v Raynetu (vlastník OP a řešitel úkolů při přenosu poptávky)."""
    hodnota = str(hodnota or "").strip()
    if hodnota and not hodnota.isdigit():
        raise HTTPException(status_code=400, detail="Raynet ID musí být číslo.")
    nove = int(hodnota) if hodnota else None
    u = conn.execute("SELECT raynet_id FROM uzivatel WHERE email = %s", (email,)).fetchone()
    if u is None or u["raynet_id"] == nove:
        return
    conn.execute("UPDATE uzivatel SET raynet_id = %s WHERE email = %s", (nove, email))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", {"raynet_id": u["raynet_id"]}, {"raynet_id": nove})


def telefon(conn, kdo, email, hodnota):
    """Mobil uživatele pro SMS připomínky úkolů (+420… / +421…, prázdné = bez SMS)."""
    from . import sms
    hodnota = (hodnota or "").strip()
    nove = sms.telefon(hodnota) if hodnota else ""
    if hodnota and not nove:
        raise HTTPException(status_code=400, detail=f"Telefon {hodnota} není platné číslo.")
    u = conn.execute("SELECT telefon FROM uzivatel WHERE email = %s", (email,)).fetchone()
    if u is None or u["telefon"] == nove:
        return
    conn.execute("UPDATE uzivatel SET telefon = %s WHERE email = %s", (nove, email))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", {"telefon": u["telefon"]}, {"telefon": nove})
