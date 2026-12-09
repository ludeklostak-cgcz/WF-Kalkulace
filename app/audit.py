"""Auditní záznam: kdo, kdy, objekt, stará → nová hodnota. Zapisuje se ve stejné transakci jako změna."""
from psycopg.types.json import Jsonb


def zapis(conn, kdo, objekt, objekt_id, akce, stare=None, nove=None):
    conn.execute(
        "INSERT INTO audit (kdo, objekt, objekt_id, akce, stare, nove) VALUES (%s, %s, %s, %s, %s, %s)",
        (kdo, objekt, str(objekt_id), akce,
         Jsonb(stare) if stare is not None else None, Jsonb(nove) if nove is not None else None))


def posledni(conn, objekt=None, limit=200):
    if objekt:
        return conn.execute("SELECT * FROM audit WHERE objekt = %s ORDER BY kdy DESC, id DESC LIMIT %s",
                            (objekt, limit)).fetchall()
    return conn.execute("SELECT * FROM audit ORDER BY kdy DESC, id DESC LIMIT %s", (limit,)).fetchall()
