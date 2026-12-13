"""Popisky (nápověda) v oknech a formulářích – zapnutí za uživatele, s výjimkami pro konkrétní stránky.

uzivatel.napoveda = {"vse": bool, "stranky": {klíč stránky: bool}}. Klíč stránky = cesta bez čísel záznamů
(/poptavky/P-26-0017/kalkulace/2 → /poptavky/:id/kalkulace/:id), takže volba platí pro všechny stejné stránky.
Skrývají se jen prvky s třídou „pomoc“ (vysvětlivky); data, prázdné seznamy a varování zůstávají.
"""
import re

from psycopg.types.json import Jsonb


def klic_stranky(cesta):
    casti = [(":id" if re.search(r"\d", c) else c) for c in (cesta or "/").split("?")[0].strip("/").split("/") if c]
    return "/" + "/".join(casti)[:200]


def nastaveni(u):
    n = (u or {}).get("napoveda") or {}
    return {"vse": n.get("vse", True) is not False, "stranky": dict(n.get("stranky") or {})}


def zapnuta(u, cesta):
    n = nastaveni(u)
    return n["stranky"].get(klic_stranky(cesta), n["vse"])


def nastav(conn, u, rozsah, zapnuto, cesta=""):
    """rozsah = 'stranka' (výjimka pro tuto stránku) | 'vse' (všude; výjimky se smažou)."""
    n = nastaveni(u)
    if rozsah == "vse":
        n = {"vse": bool(zapnuto), "stranky": {}}
    else:
        k = klic_stranky(cesta)
        if bool(zapnuto) == n["vse"]:
            n["stranky"].pop(k, None)
        else:
            n["stranky"][k] = bool(zapnuto)
    conn.execute("UPDATE uzivatel SET napoveda = %s WHERE email = %s", (Jsonb(n), u["email"]))
    return n
