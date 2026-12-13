"""Připojení k PostgreSQL (Cloud SQL) a spouštění migrací.

Migrace jsou soubory migrace/NNN_nazev.sql. Při startu se provedou ty, které v tabulce schema_migrace
ještě nejsou, každá ve vlastní transakci. Zámek pg_advisory_lock brání tomu, aby je při nasazení
spustily dvě instance najednou.
"""
from contextlib import contextmanager
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import nastaveni

MIGRACE = Path(__file__).resolve().parent.parent / "migrace"
ZAMEK_MIGRACI = 4711_2026

_pool = None


def otevri(url=None):
    global _pool
    if _pool is None:
        _pool = ConnectionPool(url or nastaveni.database_url(), min_size=1, max_size=5,
                               kwargs={"row_factory": dict_row}, open=True)
    return _pool


def zavri():
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def spojeni():
    """Spojení v transakci: na konci bloku commit, při výjimce rollback. Po commitu se spustí úlohy zaregistrované
    přes po_commitu(conn, …) – např. nahrání na Google Disk, které potřebuje už uložený záznam."""
    with otevri().connection() as conn:
        conn.po_commitu = []
        yield conn
        ulohy = list(conn.po_commitu)
        conn.po_commitu = []
    for funkce in ulohy:
        funkce()


def po_commitu(conn, funkce):
    """Spustí funkce() po úspěšném uložení transakce conn (bez spojení ze spojeni() hned)."""
    if conn is not None and isinstance(getattr(conn, "po_commitu", None), list):
        conn.po_commitu.append(funkce)
    else:
        funkce()


def migruj():
    """Provede chybějící migrace. Vrací seznam nově provedených."""
    provedene = []
    with otevri().connection() as conn:
        conn.autocommit = True
        conn.execute("SELECT pg_advisory_lock(%s)", (ZAMEK_MIGRACI,))
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrace ("
                         "verze text PRIMARY KEY, provedeno timestamptz NOT NULL DEFAULT now())")
            hotove = {r["verze"] for r in conn.execute("SELECT verze FROM schema_migrace")}
            for soubor in sorted(MIGRACE.glob("*.sql")):
                if soubor.stem in hotove:
                    continue
                with conn.transaction():
                    conn.execute(soubor.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrace (verze) VALUES (%s)", (soubor.stem,))
                provedene.append(soubor.stem)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (ZAMEK_MIGRACI,))
            conn.autocommit = False
    return provedene
