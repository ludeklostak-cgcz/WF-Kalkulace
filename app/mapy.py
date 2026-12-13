"""Vzdálenost místa realizace od nejbližší provozovny (Google Maps Distance Matrix API).

Klíč je v proměnné GOOGLE_MAPS_KEY (Secret Manager wfk-maps-key). Bez klíče se vzdálenost nepočítá a vyplní ji
technik. Výsledek je jedna cesta po silnici v km z té provozovny, ze které je to nejblíž.
"""
import json
import os
import re
import urllib.parse
import urllib.error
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


def psc(text):
    """PSČ z textu adresy jako 5 číslic bez mezery („779 00“ i „77900“), jinak prázdný text."""
    m = re.search(r"(?<!\d)(\d{3})\s?(\d{2})(?!\d)", text or "")
    return m.group(1) + m.group(2) if m else ""


def psc_text(text):
    """PSČ k zobrazení „779 00“ (text bez PSČ vrátí beze změny)."""
    p = psc(text)
    return f"{p[:3]} {p[3:]}" if p else (text or "")


def _geokoduj_mapycz(misto):
    """Adresní body z Mapy.cz (přesné české adresy i s PSČ) → [{lat, lon, adresa, psc}]."""
    d = _json("https://api.mapy.cz/v1/geocode?" + urllib.parse.urlencode(
        {"query": misto, "lang": "cs", "limit": 8, "type": "regional.address", "locality": "cz,sk",
         "apikey": os.environ["MAPYCZ_KEY"]}))
    return [{"lat": i["position"]["lat"], "lon": i["position"]["lon"], "psc": psc(i.get("zip") or ""),
             "adresa": ", ".join(x for x in (i.get("name"), " ".join(x for x in (i.get("zip"), i.get("location"))
                                                                     if x)) if x)}
            for i in d.get("items", []) if i.get("position")]


def najdi_cil(misto):
    """Cíl pro výpočet trasy → (cíl, adresa z mapy | None).

    S klíčem Mapy.cz se adresa nejdřív najde v adresních bodech a přednost má bod se stejným PSČ, jaké zadal klient
    (Google podle samotného textu umí skončit u stejnojmenné ulice v jiné obci). Bez shody PSČ rozhodne Google."""
    cislo_psc = psc(misto)
    if os.environ.get("MAPYCZ_KEY"):
        try:
            kandidati = _geokoduj_mapycz(misto)
        except (ChybaMap, KeyError, ValueError):
            kandidati = []
        vyber = next((k for k in kandidati if k["psc"] == cislo_psc), None) if cislo_psc else \
            (kandidati[0] if kandidati else None)
        if vyber:
            return f"{vyber['lat']},{vyber['lon']}", vyber["adresa"]
    return (misto if "česk" in misto.lower() else f"{misto}, Česko"), None


def vzdalenost(misto, puvody):
    """→ {"km", "provozovna", "adresa", "varovani"} nebo None (bez klíče, bez místa, místo nenalezeno).

    „varovani“ = mapa našla adresu s jiným PSČ, než zadal klient (místo a vzdálenost je potřeba ověřit)."""
    if not zapnuto() or not misto or not puvody:
        return None
    cil, adresa_mapy = najdi_cil(misto)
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
                        "adresa": adresa_mapy or (data.get("destination_addresses") or [cil])[0], "varovani": ""}
    zadane, nalezene = psc(misto), psc(nejlepsi["adresa"]) if nejlepsi else ""
    if nejlepsi and zadane and nalezene and zadane != nalezene:
        nejlepsi["varovani"] = (f"Mapa našla adresu s jiným PSČ ({nejlepsi['adresa']}), než zadal klient "
                                f"({psc_text(zadane)}) – ověřte místo a vzdálenost.")
    return nejlepsi


def vzdalenosti(misto, puvody):
    """Vzdálenost po silnici z každého výchozího místa do místa stavby → [km | None] ve stejném pořadí.

    Bez klíče, bez místa nebo při chybě mapy vrátí samé None (pořadí čet pak určí ručně)."""
    puvody = [p for p in puvody]
    vysledek = [None] * len(puvody)
    platne = [(i, p) for i, p in enumerate(puvody) if (p or "").strip()]
    if not zapnuto() or not (misto or "").strip() or not platne:
        return vysledek
    try:
        cil, _ = najdi_cil(misto)
        for zacatek in range(0, len(platne), 25):            # Distance Matrix: nejvýš 25 výchozích míst v dotazu
            davka = platne[zacatek:zacatek + 25]
            data = _dotaz([p for _, p in davka], cil)
            if data.get("status") != "OK":
                return vysledek
            for (i, _), radek in zip(davka, data.get("rows", [])):
                prvek = (radek.get("elements") or [{}])[0]
                if prvek.get("status") == "OK":
                    vysledek[i] = round(prvek["distance"]["value"] / 1000, 1)
    except (ChybaMap, OSError, ValueError, KeyError):
        pass
    return vysledek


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
                                            f"{v['provozovna']} ({v['adresa']})"
               + (f"\nPOZOR: {v['varovani']}" if v.get("varovani") else ""))
    if "vzdalenost_km" in produkty.definice(p["produkt"]).PARAMETRY:
        stary = kk.parametry(conn, p["id"]).get("vzdalenost_km")
        if not stary or stary["zdroj"] != "technik":
            kk.uloz_parametry(conn, kdo, p, {"vzdalenost_km": f"{v['km']:g}"}, "mapy",
                              popis_zdroje="vzdálenost z mapy")
    return v


# --- místo konání (návrhy a ověření adresy) – Google Maps nebo Mapy.cz podle pravidla „Mapy pro místa“

class ChybaMap(Exception):
    pass


_TYPY_GOOGLE = [("street_address", "adresa"), ("premise", "adresa"), ("subpremise", "adresa"), ("route", "ulice"),
                ("locality", "obec"), ("sublocality", "část obce"), ("postal_code", "PSČ"),
                ("administrative_area_level_2", "okres"), ("administrative_area_level_1", "kraj"),
                ("country", "stát"), ("establishment", "firma / bod zájmu"), ("point_of_interest", "bod zájmu")]


def poskytovatel():
    from . import pravidla
    try:
        return pravidla.hodnota("mapy", "poskytovatel") or "google"
    except Exception:                                    # noqa: BLE001 – bez databáze / pravidla
        return "google"


def odkaz(lat, lon, kdo=None, text=""):
    """Odkaz „Otevřít v mapě“ pro uložené souřadnice (nebo hledání textu)."""
    kdo = kdo or poskytovatel()
    if lat is None or lon is None:
        if not text:
            return ""
        return ("https://mapy.cz/zakladni?q=" if kdo == "mapycz" else
                "https://www.google.com/maps/search/?api=1&query=") + urllib.parse.quote(text)
    if kdo == "mapycz":
        return f"https://mapy.cz/zakladni?x={lon}&y={lat}&z=17&source=coor&id={lon}%2C{lat}"
    return f"https://www.google.com/maps/search/?api=1&query={lat}%2C{lon}"


def _json(req):
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read().decode("utf-8"))
            zprava = (d.get("error") or {}).get("message") or d.get("message") or str(d)[:200]
        except Exception:                                # noqa: BLE001
            zprava = str(e)
        raise ChybaMap(f"{e.code}: {zprava}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise ChybaMap(f"mapa neodpovídá ({e})")


def _google(q):
    klic = os.environ.get("GOOGLE_MAPS_KEY")
    if not klic:
        raise ChybaMap("Google Maps nemá klíč (wfk-maps-key).")
    telo = json.dumps({"textQuery": q, "languageCode": "cs", "regionCode": "CZ", "maxResultCount": 6}).encode()
    req = urllib.request.Request(
        "https://places.googleapis.com/v1/places:searchText", data=telo, method="POST",
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": klic,
                 "X-Goog-FieldMask": "places.displayName,places.formattedAddress,places.location,places.types,"
                                     "places.primaryTypeDisplayName"})
    try:
        d = _json(req)
    except ChybaMap as e:                                # Places API není povolené → zkusit Geocoding API
        if "403" not in str(e) and "PERMISSION" not in str(e).upper():
            raise
        g = _json(GEOCODE + "?" + urllib.parse.urlencode({"address": q, "language": "cs", "region": "cz", "key": klic}))
        if g.get("status") not in ("OK", "ZERO_RESULTS"):
            raise ChybaMap(f"Google: {g.get('status')} {g.get('error_message', '')} – v Google Cloud zapněte "
                           "Places API (New) nebo Geocoding API pro klíč map.")
        return [{"nazev": r["formatted_address"].split(",")[0], "adresa": r["formatted_address"],
                 "typ": next((n for k, n in _TYPY_GOOGLE if k in r.get("types", [])), "místo"),
                 "lat": r["geometry"]["location"]["lat"], "lon": r["geometry"]["location"]["lng"]}
                for r in g.get("results", [])[:6]]
    vysledek = []
    for p in d.get("places", []):
        typy = p.get("types", [])
        typ = (p.get("primaryTypeDisplayName") or {}).get("text") or \
            next((n for k, n in _TYPY_GOOGLE if k in typy), "místo")
        vysledek.append({"nazev": (p.get("displayName") or {}).get("text") or p.get("formattedAddress", ""),
                         "adresa": p.get("formattedAddress", ""), "typ": typ.lower() if typ else "místo",
                         "lat": p["location"]["latitude"], "lon": p["location"]["longitude"]})
    return vysledek


GEOCODE = "https://maps.googleapis.com/maps/api/geocode/json"


def _mapycz(q):
    klic = os.environ.get("MAPYCZ_KEY")
    if not klic:
        raise ChybaMap("Mapy.cz nemají klíč – vytvořte ho na developer.mapy.com a uložte jako wfk-mapycz-key.")
    d = _json("https://api.mapy.cz/v1/suggest?" + urllib.parse.urlencode(
        {"query": q, "lang": "cs", "limit": 6, "locality": "cz,sk", "apikey": klic}))
    return [{"nazev": i.get("name", ""), "adresa": ", ".join(x for x in (i.get("name"), i.get("location")) if x),
             "typ": (i.get("label") or "místo").lower(), "lat": i["position"]["lat"], "lon": i["position"]["lon"]}
            for i in d.get("items", []) if i.get("position")]


def hledej_misto(q, kdo=None):
    return _mapycz(q) if (kdo or poskytovatel()) == "mapycz" else _google(q)
