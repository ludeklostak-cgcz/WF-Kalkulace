"""Vzdálenost místa realizace od nejbližší provozovny (Google Maps Distance Matrix API).

Klíč je v proměnné GOOGLE_MAPS_KEY (Secret Manager wfk-maps-key). Bez klíče se vzdálenost nepočítá a vyplní ji
technik. Výsledek je jedna cesta po silnici v km z té provozovny, ze které je to nejblíž.
"""
import json
import os
import urllib.parse
import urllib.request

API = "https://maps.googleapis.com/maps/api/distancematrix/json"


def zapnuto():
    return bool(os.environ.get("GOOGLE_MAPS_KEY"))


def provozovny(conn):
    from . import nastaveni_firmy
    text = nastaveni_firmy.nacti(conn, "firma").get("provozovny") or ""
    return [x.strip() for x in text.replace("\n", ";").split(";") if x.strip()]


def _dotaz(puvody, cil):
    url = API + "?" + urllib.parse.urlencode({"origins": "|".join(puvody), "destinations": cil, "mode": "driving",
                                             "units": "metric", "language": "cs", "region": "cz",
                                             "key": os.environ["GOOGLE_MAPS_KEY"]})
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def vzdalenost(misto, puvody):
    """→ {"km", "provozovna", "adresa"} nebo None (bez klíče, bez místa, místo nenalezeno)."""
    if not zapnuto() or not misto or not puvody:
        return None
    cil = misto if "česk" in misto.lower() else f"{misto}, Česko"
    data = _dotaz(puvody, cil)
    if data.get("status") != "OK":
        raise ValueError(f"Mapy: {data.get('status')} {data.get('error_message', '')}".strip())
    nejlepsi = None
    for puvod, radek in zip(puvody, data.get("rows", [])):
        prvek = (radek.get("elements") or [{}])[0]
        if prvek.get("status") != "OK":
            continue
        km = prvek["distance"]["value"] / 1000
        if nejlepsi is None or km < nejlepsi["km"]:
            nejlepsi = {"km": round(km, 1), "provozovna": puvod,
                        "adresa": (data.get("destination_addresses") or [cil])[0]}
    return nejlepsi


def najezd_ceta(km, mont_dny, ubytovani):
    """Celkový nájezd čety: denně tam a zpět, s ubytováním jedna cesta tam a zpět za každý začatý týden (5 dní)."""
    if not km or not mont_dny:
        return 0.0
    cest = -(-int(mont_dny) // 5) if ubytovani else mont_dny
    return round(2 * km * cest)


def doplnit(conn, kdo, p):
    """Spočítá vzdálenost poptávky, uloží ji a vyplní parametr vzdalenost_km (ruční hodnotu technika nepřepíše)."""
    from . import kalkulace as kk
    from . import poptavky as pp
    from .engine import produkty
    v = vzdalenost(p["misto"], provozovny(conn))
    if v is None:
        return None
    conn.execute("UPDATE poptavka SET vzdalenost_km = %s, provozovna = %s WHERE id = %s",
                 (v["km"], v["provozovna"], p["id"]))
    pp.udalost(conn, p["id"], kdo, "zmena", f"Vzdálenost z mapy: {str(v['km']).replace('.', ',')} km z provozovny "
                                            f"{v['provozovna']} ({v['adresa']})")
    if "vzdalenost_km" in produkty.definice(p["produkt"]).PARAMETRY:
        stary = kk.parametry(conn, p["id"]).get("vzdalenost_km")
        if not stary or stary["zdroj"] != "technik":
            kk.uloz_parametry(conn, kdo, p, {"vzdalenost_km": f"{v['km']:g}"}, "mapy",
                              popis_zdroje="vzdálenost z mapy")
    return v
