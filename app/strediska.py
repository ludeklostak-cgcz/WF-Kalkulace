"""Střediska: provozy (Rýmařov, Snina, …), pod nimi sklady, zdroje výroby, fronta, nákup a zakázky.

Uživatel vidí přiřazená střediska (administrátor všechna); kdo nemá přiřazené žádné, vidí všechna (přechodně,
v Uživatelích je to vidět). Zvolené středisko si pamatuje cookie a přepíná se v záhlaví; „všechna“ = souhrn
přístupných středisek. Společné pro všechna střediska: skladové karty, dodavatelé, obchod a číselníky kategorií.
"""
from fastapi import HTTPException

from . import audit

COOKIE = "wfk_stredisko"
ZEME = {"CZ": "Česko", "SK": "Slovensko"}
MENY = ("CZK", "EUR")


def strediska(conn, jen_aktivni=True):
    return conn.execute("SELECT * FROM stredisko" + (" WHERE aktivni" if jen_aktivni else "") +
                        " ORDER BY aktivni DESC, poradi, id").fetchall()


def stredisko(conn, sid):
    s = conn.execute("SELECT * FROM stredisko WHERE id = %s", (sid,)).fetchone()
    if s is None:
        raise HTTPException(status_code=404, detail="Středisko nenalezeno.")
    return s


def data(f):
    kod = (f.get("kod") or "").strip().upper()
    nazev = (f.get("nazev") or "").strip()
    if not kod or not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte kód a název střediska.")
    if f.get("zeme") not in ZEME or f.get("mena") not in MENY:
        raise HTTPException(status_code=400, detail="Vyberte zemi a měnu střediska.")
    try:
        poradi = int(f.get("poradi") or 0)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pořadí musí být celé číslo.")
    return {"kod": kod[:10], "nazev": nazev[:100], "zeme": f["zeme"], "mena": f["mena"],
            "adresa": (f.get("adresa") or "").strip()[:300], "poradi": poradi,
            "aktivni": bool(f.get("aktivni")) if f.get("aktivni_pole") else True}


def _duplicita(conn, tabulka, kod, krome=0):
    if conn.execute(f"SELECT 1 FROM {tabulka} WHERE lower(kod) = lower(%s) AND id <> %s", (kod, krome)).fetchone():
        raise HTTPException(status_code=409, detail=f"Kód {kod} už existuje.")


def zaloz(conn, kdo, d, sklad_nazev=None):
    """Nové středisko; rovnou mu založí sklad (stejný kód a měna), aby šlo hned skladovat."""
    _duplicita(conn, "stredisko", d["kod"])
    s = conn.execute(f"INSERT INTO stredisko ({', '.join(d)}) VALUES ({', '.join(['%s'] * len(d))}) RETURNING *",
                     list(d.values())).fetchone()
    if not conn.execute("SELECT 1 FROM sklad WHERE lower(kod) = lower(%s)", (d["kod"],)).fetchone():
        sklad_zaloz(conn, kdo, s["id"], d["kod"], sklad_nazev or d["nazev"], d["mena"])
    audit.zapis(conn, kdo, "stredisko", s["kod"], "zalozeni", None, {k: str(v) for k, v in d.items()})
    return s


def uprav(conn, kdo, sid, d):
    stare = stredisko(conn, sid)
    _duplicita(conn, "stredisko", d["kod"], sid)
    zmeny = {k: v for k, v in d.items() if stare[k] != v}
    if zmeny:
        conn.execute(f"UPDATE stredisko SET {', '.join(k + ' = %s' for k in zmeny)} WHERE id = %s",
                     list(zmeny.values()) + [sid])
        audit.zapis(conn, kdo, "stredisko", d["kod"], "zmena", {k: str(stare[k]) for k in zmeny},
                    {k: str(v) for k, v in zmeny.items()})


def sklady(conn, stredisko_ids=None, jen_aktivni=True):
    podminky, arg = [], []
    if jen_aktivni:
        podminky.append("s.aktivni")
    if stredisko_ids is not None:
        podminky.append("s.stredisko_id = ANY(%s)")
        arg.append(list(stredisko_ids))
    return conn.execute("SELECT s.*, st.nazev AS stredisko_nazev, st.kod AS stredisko_kod, st.zeme FROM sklad s "
                        "JOIN stredisko st ON st.id = s.stredisko_id" +
                        (" WHERE " + " AND ".join(podminky) if podminky else "") +
                        " ORDER BY st.poradi, st.id, s.poradi, s.id", arg).fetchall()


def sklad_zaloz(conn, kdo, stredisko_id, kod, nazev, mena=None):
    st = stredisko(conn, stredisko_id)
    kod = (kod or "").strip().upper()
    nazev = (nazev or "").strip()
    if not kod or not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte kód a název skladu.")
    mena = mena or st["mena"]
    if mena not in MENY:
        raise HTTPException(status_code=400, detail="Neplatná měna skladu.")
    _duplicita(conn, "sklad", kod)
    poradi = conn.execute("SELECT coalesce(max(poradi), 0) + 1 AS n FROM sklad").fetchone()["n"]
    s = conn.execute("INSERT INTO sklad (kod, nazev, mena, poradi, stredisko_id, zeme) VALUES (%s, %s, %s, %s, %s, %s) "
                     "RETURNING *", (kod[:10], nazev[:100], mena, poradi, stredisko_id, st["zeme"])).fetchone()
    audit.zapis(conn, kdo, "sklad", s["kod"], "zalozeni", None, {"stredisko": st["kod"], "nazev": nazev, "mena": mena})
    return s


def sklad_uprav(conn, kdo, skid, nazev, aktivni):
    s = conn.execute("SELECT * FROM sklad WHERE id = %s", (skid,)).fetchone()
    if s is None:
        raise HTTPException(status_code=404, detail="Sklad nenalezen.")
    nazev = (nazev or "").strip()[:100] or s["nazev"]
    if (nazev, aktivni) != (s["nazev"], s["aktivni"]):
        conn.execute("UPDATE sklad SET nazev = %s, aktivni = %s WHERE id = %s", (nazev, aktivni, skid))
        audit.zapis(conn, kdo, "sklad", s["kod"], "zmena", {"nazev": s["nazev"], "aktivni": s["aktivni"]},
                    {"nazev": nazev, "aktivni": aktivni})


# --- přístup uživatelů

def prirazena(conn, email):
    return [r["stredisko_id"] for r in conn.execute(
        "SELECT stredisko_id FROM uzivatel_stredisko WHERE email = %s", (email,)).fetchall()]


def prirazeni_vsech(conn):
    vysledek = {}
    for r in conn.execute("SELECT * FROM uzivatel_stredisko").fetchall():
        vysledek.setdefault(r["email"], []).append(r["stredisko_id"])
    return vysledek


def nastav_prirazeni(conn, kdo, email, ids):
    stare = sorted(prirazena(conn, email))
    nove = sorted({int(i) for i in ids})
    if stare == nove:
        return
    conn.execute("DELETE FROM uzivatel_stredisko WHERE email = %s", (email,))
    for i in nove:
        stredisko(conn, i)
        conn.execute("INSERT INTO uzivatel_stredisko (email, stredisko_id) VALUES (%s, %s)", (email, i))
    audit.zapis(conn, kdo, "uzivatel", email, "zmena", {"strediska": stare}, {"strediska": nove})


def pristupna(conn, u):
    """Střediska, která uživatel smí vidět."""
    vse = strediska(conn)
    if "admin" in u["role"]:
        return vse
    moje = set(prirazena(conn, u["email"]))
    return [s for s in vse if s["id"] in moje] if moje else vse


def kontext(conn, u, cookie=None):
    """Zvolené středisko a rozsah pohledu: {"vybrane": středisko | None (= všechna přístupná),
    "pristupna": [...], "ids": [id středisek v pohledu], "sklady": [sklady v pohledu],
    "sklady_pristupne": [...], "sklad_ids": [...]}."""
    prist = pristupna(conn, u)
    vybrane = None
    if cookie and cookie != "vse":
        vybrane = next((s for s in prist if str(s["id"]) == str(cookie)), None)
    elif not cookie and len(prist) == 1:
        vybrane = prist[0]
    ids = [vybrane["id"]] if vybrane else [s["id"] for s in prist]
    sklady_prist = sklady(conn, [s["id"] for s in prist])
    vsklady = [s for s in sklady_prist if s["stredisko_id"] in ids]
    return {"vybrane": vybrane, "pristupna": prist, "ids": ids, "sklady": vsklady, "sklad_ids": [s["id"] for s in vsklady],
            "sklady_pristupne": sklady_prist, "omezeny": "admin" not in u["role"] and bool(prirazena(conn, u["email"]))}


def z_requestu(conn, request, u):
    return kontext(conn, u, request.cookies.get(COOKIE))


def over_pristup(ctx, stredisko_ids):
    """403, pokud žádné ze středisek není uživateli přístupné."""
    prist = {s["id"] for s in ctx["pristupna"]}
    if stredisko_ids and not prist & set(stredisko_ids):
        raise HTTPException(status_code=403, detail="K tomuto středisku nemáte přístup.")
