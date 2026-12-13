"""Zavíratelná upozornění (.hlaska) – křížek v rohu, zavřené se uživateli na stejné stránce už neukáže.

Klíč = adresa stránky + otisk textu upozornění (počítá ho prohlížeč, base.html). Změní-li se text (nové zamítnutí,
jiný důvod kontroly), je to nové upozornění a ukáže se znovu. „Znovu zobrazit skrytá upozornění“ v menu Popisky.
"""
import re

from psycopg.types.json import Jsonb

MAX_STRANEK = 400          # nejstarší stránky vypadnou (dict drží pořadí vložení)
MAX_NA_STRANCE = 50


def _cesta(cesta):
    return (cesta or "/").split("?")[0].split("#")[0][:300] or "/"


def skryta(u, cesta):
    """Otisky skrytých upozornění pro stránku."""
    return list(((u or {}).get("skryta_upozorneni") or {}).get(_cesta(cesta), []))


def skryj(conn, u, cesta, otisk):
    otisk = str(otisk or "")
    if not re.fullmatch(r"[0-9a-z]{1,16}", otisk):
        raise ValueError("Neplatný otisk upozornění.")
    vse = dict((u or {}).get("skryta_upozorneni") or {})
    c = _cesta(cesta)
    seznam = [o for o in vse.pop(c, []) if o != otisk] + [otisk]
    vse[c] = seznam[-MAX_NA_STRANCE:]
    while len(vse) > MAX_STRANEK:
        vse.pop(next(iter(vse)))
    conn.execute("UPDATE uzivatel SET skryta_upozorneni = %s WHERE email = %s", (Jsonb(vse), u["email"]))
    return vse[c]


def obnov(conn, u, cesta):
    vse = dict((u or {}).get("skryta_upozorneni") or {})
    vse.pop(_cesta(cesta), None)
    conn.execute("UPDATE uzivatel SET skryta_upozorneni = %s WHERE email = %s", (Jsonb(vse), u["email"]))
