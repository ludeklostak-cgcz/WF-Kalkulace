"""Obecné číselníky „filtrovacích“ hodnot (kategorie sortimentu apod.), společné pro všechna střediska.

Hodnotu jde přidat přímo z formuláře tlačítkem + vedle pole (bez odchodu do správy číselníků); přejmenování,
pořadí a vyřazení dělá administrátor v Správa → Číselníky kategorií. Nový číselník = jeden řádek v CISELNIKY.
"""
from fastapi import HTTPException

from . import audit

CISELNIKY = {
    "kategorie_sortimentu": {"nazev": "Kategorie sortimentu (skladové karty)"},
    "vztah_firmy": {"nazev": "Vztahy firem (zákazník, dodavatel, B2B partner…)"},
    "druh_adresy": {"nazev": "Druhy adres firem"},
    "pravni_forma": {"nazev": "Typ společnosti (právní forma)"},
    "forma_uhrady": {"nazev": "Forma úhrady"},
    "typ_udalosti": {"nazev": "Typy událostí v kalendáři"},
}


def _over(ciselnik):
    if ciselnik not in CISELNIKY:
        raise HTTPException(status_code=404, detail="Neznámý číselník.")


def muze_pridat(u, ciselnik):
    from . import prava
    return ciselnik in CISELNIKY and prava.smi(u, "kategorie", "zapis")


def hodnoty(conn, ciselnik, jen_aktivni=True, vcetne=None):
    """Hodnoty číselníku; vcetne = id, které se ukáže, i když je vyřazená (stávající hodnota záznamu)."""
    _over(ciselnik)
    return conn.execute("SELECT * FROM ciselnik_hodnota WHERE ciselnik = %s" +
                        (" AND (aktivni OR id = %s)" if jen_aktivni else "") + " ORDER BY poradi, nazev",
                        (ciselnik, vcetne or 0) if jen_aktivni else (ciselnik,)).fetchall()


def hodnota(conn, hid, ciselnik=None):
    h = conn.execute("SELECT * FROM ciselnik_hodnota WHERE id = %s", (hid,)).fetchone()
    if h is None or (ciselnik and h["ciselnik"] != ciselnik):
        raise HTTPException(status_code=400, detail="Neplatná hodnota číselníku.")
    return h


def pridej(conn, kdo, ciselnik, nazev):
    """Nová hodnota; existující (bez ohledu na velikost písmen) se jen vrátí, vyřazená se znovu zapne."""
    _over(ciselnik)
    nazev = " ".join((nazev or "").split())[:100]
    if len(nazev) < 2:
        raise HTTPException(status_code=400, detail="Zadejte název hodnoty.")
    h = conn.execute("SELECT * FROM ciselnik_hodnota WHERE ciselnik = %s AND lower(nazev) = lower(%s)",
                     (ciselnik, nazev)).fetchone()
    if h:
        if not h["aktivni"]:
            conn.execute("UPDATE ciselnik_hodnota SET aktivni = true WHERE id = %s", (h["id"],))
        return h, False
    poradi = conn.execute("SELECT coalesce(max(poradi), 0) + 1 AS n FROM ciselnik_hodnota WHERE ciselnik = %s",
                          (ciselnik,)).fetchone()["n"]
    h = conn.execute("INSERT INTO ciselnik_hodnota (ciselnik, nazev, poradi, vytvoril) VALUES (%s, %s, %s, %s) "
                     "RETURNING *", (ciselnik, nazev, poradi, kdo)).fetchone()
    audit.zapis(conn, kdo, "ciselnik", f"{ciselnik}:{h['id']}", "zalozeni", None, {"nazev": nazev})
    return h, True


def uprav(conn, kdo, hid, nazev, poradi, aktivni):
    h = hodnota(conn, hid)
    nazev = " ".join((nazev or "").split())[:100] or h["nazev"]
    if conn.execute("SELECT 1 FROM ciselnik_hodnota WHERE ciselnik = %s AND lower(nazev) = lower(%s) AND id <> %s",
                    (h["ciselnik"], nazev, hid)).fetchone():
        raise HTTPException(status_code=409, detail=f"Hodnota {nazev} už v číselníku je.")
    nove = {"nazev": nazev, "poradi": poradi, "aktivni": aktivni}
    zmeny = {k: v for k, v in nove.items() if h[k] != v}
    if not zmeny:
        return
    conn.execute(f"UPDATE ciselnik_hodnota SET {', '.join(k + ' = %s' for k in zmeny)} WHERE id = %s",
                 list(zmeny.values()) + [hid])
    if "nazev" in zmeny and h["ciselnik"] == "kategorie_sortimentu":
        conn.execute("UPDATE skladova_karta SET druh = %s WHERE kategorie_id = %s", (nazev, hid))
    audit.zapis(conn, kdo, "ciselnik", f"{h['ciselnik']}:{hid}", "zmena", {k: h[k] for k in zmeny}, zmeny)
