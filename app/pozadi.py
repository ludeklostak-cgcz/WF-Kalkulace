"""Úlohy na pozadí: dlouhá akce (Claude čte e-mail nebo přílohy, píše nabídku, překládá…) běží ve vlákně,
uživatel pracuje dál. V liště jsou hodiny s počtem běžících úloh; po dokončení odkaz na výsledek.

Převzato ze Stavby-legal. Cloud Run musí mít CPU i mimo požadavky (--no-cpu-throttling), jinak vlákno po odpovědi
zamrzne. Úloha, která běží déle než PRERUSENO minut (instance skončila), se ukáže jako přerušená.
"""
import logging
import threading
from urllib.parse import quote

from fastapi.responses import RedirectResponse

from . import db

PRERUSENO = 20
SYNCHRONNE = False                                       # testy: úloha proběhne hned v požadavku
log = logging.getLogger(__name__)


def _dokonci(uid, stav, url=None, zprava=""):
    with db.spojeni() as conn:
        conn.execute("UPDATE uloha_pozadi SET stav = %s, url = coalesce(%s, url), zprava = %s, konec = now() WHERE id = %s",
                     (stav, url, str(zprava or "")[:1000], uid))


def spust(kdo, druh, popis, funkce, url_prubehu=None):
    """Založí úlohu a spustí funkce(uid) → (url výsledku, zpráva). Vrací id úlohy.
    Stejná úloha (druh + popis), která ještě běží, se nespouští podruhé (dvojklik, netrpělivé opakování)."""
    with db.spojeni() as conn:
        bezi = conn.execute("SELECT id FROM uloha_pozadi WHERE druh = %s AND popis = %s AND stav = 'bezi' "
                            f"AND zacatek > now() - interval '{PRERUSENO} minutes' ORDER BY id DESC LIMIT 1",
                            (druh, popis[:300])).fetchone()
        if bezi:
            return bezi["id"]
        uid = conn.execute("INSERT INTO uloha_pozadi (druh, popis, kdo, url) VALUES (%s, %s, %s, %s) RETURNING id",
                           (druh, popis[:300], kdo, url_prubehu)).fetchone()["id"]

    def beh():
        try:
            url, zprava = funkce(uid)
            _dokonci(uid, "hotovo", url, zprava)
        except Exception as e:                           # noqa: BLE001 – chybu ukážeme uživateli
            log.exception("Úloha na pozadí %s selhala", uid)
            _dokonci(uid, "chyba", None, getattr(e, "detail", None) or f"{e.__class__.__name__}: {str(e)[:300]}")

    if SYNCHRONNE:
        beh()
    else:
        threading.Thread(target=beh, name=f"uloha-{uid}", daemon=True).start()
    return uid


def presmeruj(uid, kdo, zpet, hlaska):
    """Odpověď po spuštění: hotová úloha (testy, rychlý doběh) rovnou na výsledek, jinak zpět s hláškou."""
    with db.spojeni() as conn:
        r = conn.execute("SELECT stav, url, zprava, zacatek, zacatek < now() - interval '5 seconds' AS starsi "
                         "FROM uloha_pozadi WHERE id = %s", (uid,)).fetchone()
        if r and r["stav"] == "hotovo" and r["url"]:
            videno(conn, kdo, uid)
            return RedirectResponse(r["url"], status_code=303)
    if r and r["stav"] == "chyba":
        hlaska = f"Nepovedlo se: {r['zprava']}"
    elif r and r["stav"] == "bezi" and r["starsi"]:            # stejná úloha už běží (dvojklik, opakování)
        from zoneinfo import ZoneInfo
        od = r["zacatek"].astimezone(ZoneInfo("Europe/Prague")).strftime("%H:%M")
        hlaska = (f"Stejná úloha už běží od {od} – výsledek ukážou hodiny nahoře. Pokud ji přerušil restart "
                  f"serveru, uvolní se do {PRERUSENO} minut od spuštění.")
    oddel = "&" if "?" in zpet else "?"
    return RedirectResponse(f"{zpet}{oddel}zprava={quote(hlaska)}", status_code=303)


def moje(conn, kdo):
    """Běžící a nepřečtené dokončené úlohy uživatele (posledních 24 h)."""
    return conn.execute(
        "SELECT id, druh, popis, url, zprava, zacatek, konec, "
        f"CASE WHEN stav = 'bezi' AND zacatek < now() - interval '{PRERUSENO} minutes' THEN 'preruseno' ELSE stav END AS stav "
        "FROM uloha_pozadi WHERE kdo = %s AND (stav = 'bezi' OR NOT videno) AND zacatek > now() - interval '1 day' "
        "ORDER BY zacatek DESC LIMIT 10", (kdo,)).fetchall()


def videno(conn, kdo, uid=None):
    conn.execute("UPDATE uloha_pozadi SET videno = true WHERE kdo = %s AND stav <> 'bezi'" + (" AND id = %s" if uid else ""),
                 (kdo, uid) if uid else (kdo,))


def pro_listu(u):
    """Úlohy uživatele pro hodiny v liště (chyba databáze nesmí shodit stránku)."""
    try:
        with db.spojeni() as conn:
            return moje(conn, u["email"])
    except Exception:                                    # noqa: BLE001
        return []
