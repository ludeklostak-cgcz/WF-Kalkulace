"""Napojení na aplikaci Statika (statika.comfort-group.cz) – statický posudek k poptávce / obchodnímu případu.

* Objednání: z poptávky a poslední kalkulace se složí zakázka pro Statiku (klient, místo, sněhová oblast;
  u carportu a pergoly s pultovou střechou celá sestava krokve → trám → sloupy → patky z rozměrů kalkulace,
  jinak prvky z předběžné statiky – krokve, vaznice, sloupky s rozpětím, sklonem a průřezem) a pošle se
  na POST {STATIKA_URL}/api/v1/projekty s klíčem API firmy (Secret Manager wfk-statika-api-key).
  Opakované objednání projekt jen aktualizuje (podle kódu OP), prvky se nezdvojí.
* Zpět: Statika posílá události na POST /api/statika/udalost s podpisem X-Statika-Podpis (HMAC-SHA256,
  tajemství wfk-statika-podpis). Po ověření posudku statikem se statický výpočet (Word) uloží k přílohám
  poptávky (druh „statika“ → podsložka 02 Projektová dokumentace na Disku).
Nic z toho nepřenáší Statice hesla ani přístupy – jen data zakázky.
"""
import hashlib
import hmac
import json
import os

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import poptavky as pp

PRODUKTY = ("carport", "pergola", "krov")
KRYTINY = {"pálená taška": "taska_palena", "betonová taška": "taska_betonova", "plechová tašková": "plech_tasky",
           "plechová falcovaná": "plech_falc", "plech falcovaný": "plech_falc", "břidlice": "bridlice",
           "polykarbonát": "polykarbonat"}
MATERIALY = {"KVH smrk": "C24", "BSH lepený": "GL24h"}


def url():
    return os.environ.get("STATIKA_URL", "https://statika.comfort-group.cz").rstrip("/")


def zapnuto():
    return bool(os.environ.get("STATIKA_API_KEY"))


def _krytina(nazev, typ="krokev"):
    n = (nazev or "").lower()
    for klic, kod in KRYTINY.items():
        if n.startswith(klic):
            if typ.startswith("pergola") and kod != "polykarbonat":
                return None
            return kod
    return None


def _cislo(h):
    try:
        return round(float(h), 3)
    except (TypeError, ValueError):
        return None


def _prurez(b, h):
    b, h = _cislo(b), _cislo(h)
    if not b or not h:
        return None
    return f"{round(b * 1000 if b < 1 else b)}x{round(h * 1000 if h < 1 else h)}"


def prvky_z_kalkulace(produkt, vstupy, vypocet):
    """Prvky pro Statiku z předběžné statiky kalkulace. Bere jen hodnoty, které kalkulace opravdu má."""
    v, x = vstupy or {}, vypocet or {}
    s = x.get("statika") or {}
    krytina = vstupy.get("krytina") if vstupy else None
    material = MATERIALY.get(v.get("material") or "")
    prvky = []

    def pridej(typ, pozice, vstupy_prvku, prurez=None, mat=None):
        d = {k: val for k, val in vstupy_prvku.items() if val not in (None, "", 0)}
        kr = _krytina(krytina, typ)
        if kr:
            d["krytina"] = kr
        if mat or material:
            d["material"] = mat or material
        zaznam = {"typ": typ, "pozice": pozice, "vstupy": d}
        if prurez:
            zaznam["pevny_prurez"] = prurez
        prvky.append(zaznam)

    if produkt == "carport" and s:
        sklon = _cislo(s.get("ssklon"))
        pridej("krokev", "K1", {"rozpeti_vodorovne": _cislo(s.get("span_k")), "sklon": sklon},
               _prurez(s.get("k_b"), s.get("k_h")), MATERIALY.get("BSH lepený") if s.get("k_mat") == "BSH lepený" else None)
        pridej("vaznice", "V1", {"rozpeti": _cislo(s.get("span_v")), "zatezovaci_sirka": _cislo(s.get("trib_v")),
                                 "sklon": sklon},
               _prurez(s.get("v_b"), s.get("v_h")), MATERIALY.get("BSH lepený") if s.get("v_mat") == "BSH lepený" else None)
    elif produkt == "pergola":
        sklon = _cislo(x.get("sklon"))
        sirka = _cislo(x.get("W"))
        pridej("pergola_krokev", "K1", {"rozpeti_vodorovne": sirka, "sklon": sklon})
        if _cislo(x.get("L")):
            pridej("pergola_tram", "T1", {"sklon": sklon})
    elif produkt == "krov":
        pridej("krokev", "K1", {"sklon": _cislo(x.get("sklon")), "osova_vzdalenost": _cislo(x.get("roztec"))},
               _prurez(x.get("krok_b"), x.get("krok_h")))
    return prvky


def sestava_z_kalkulace(produkt, vstupy, vypocet):
    """Sestava pro Statiku (krokve → trám → sloupy → patky) z rozměrů kalkulace carportu nebo pergoly.

    Jen pultová / plochá střecha (krokve přes celou hloubku); sedlová a valbová jde jako jednotlivé prvky.
    Vrací {"druh", "parametry"} nebo None.
    """
    v, x = vstupy or {}, vypocet or {}
    if produkt not in ("carport", "pergola") or not _cislo(x.get("L")) or not _cislo(x.get("W")):
        return None
    if (v.get("tvar_strechy") or "") in ("Sedlová", "Valbová"):
        return None
    kryt = _krytina(v.get("krytina"), "krokev")
    kotveni = v.get("kotveni") or ""
    par = {"delka": _cislo(x.get("L")), "hloubka": _cislo(x.get("W")), "vyska": _cislo(x.get("H")) or 2.4,
           "pocet_sloupu": int(_cislo(x.get("n_L")) or 2), "sklon": _cislo(x.get("sklon")) or 5,
           "u_domu": bool(x.get("prist")), "ulozeni": "kloub" if (_cislo(x.get("pasky_ks")) or 0) > 0 else "vetknuti",
           "bez_zakladu": bool(kotveni) and not kotveni.startswith("Betonové patky"),
           "material": MATERIALY.get(v.get("material") or "") or "C24",
           "trida_provozu": "2"}
    if kryt:
        par["krytina"] = kryt
    return {"druh": produkt, "parametry": {k: val for k, val in par.items() if val is not None}}


def zadani(conn, p, kdo_email=None):
    """Tělo POST /api/v1/projekty pro Statiku."""
    z = pp.zakaznik(conn, p["zakaznik_id"])
    k = conn.execute("SELECT vstupy, vysledek FROM kalkulace WHERE poptavka_id = %s "
                     "ORDER BY (stav IN ('prijato', 'schvaleno', 'odeslano')) DESC, verze DESC LIMIT 1",
                     (p["id"],)).fetchone()
    vstupy = (k or {}).get("vstupy") or {}
    vypocet = ((k or {}).get("vysledek") or {}).get("vypocet") or {}
    kontakt = conn.execute("SELECT jmeno, email, telefon FROM kontakt WHERE zakaznik_id = %s ORDER BY id LIMIT 1",
                           (z["id"],)).fetchone()
    externi = p["kod_op"] or p["cislo"]
    lokalita = {k2: vstupy.get(k2) for k2 in ("snehova_oblast", "vetrna_oblast") if vstupy.get(k2)}
    produkt = pp.PRODUKTY.get(p["produkt"], p["produkt"])
    return {
        "externi_id": externi, "system": "WOOD FORTE ERP",
        "externi_url": f"{os.environ.get('VEREJNA_ADRESA', '').rstrip('/')}/poptavky/{p['cislo']}",
        "nazev": f"{produkt} – {z['nazev']}"[:200], "adresa_stavby": p["misto"] or z.get("adresa") or "",
        "typ_stavby": "drevostavba", "rozsah": "novostavba",
        "klient": {"jmeno": (kontakt or {}).get("jmeno") or (z["nazev"] if z["typ"] == "osoba" else ""),
                   "firma": z["nazev"] if z["typ"] == "firma" else "",
                   "email": (kontakt or {}).get("email") or z.get("email") or "",
                   "telefon": (kontakt or {}).get("telefon") or z.get("telefon") or ""},
        "lokalita": lokalita, "celky": ["krov"],
        "poznamka": f"Poptávka {p['cislo']} ({produkt}). " + (p["popis"] or "")[:1500],
        **_prvky_nebo_sestava(p["produkt"], vstupy, vypocet),
        **({"vlastnik": kdo_email} if kdo_email else {}),
    }


def _prvky_nebo_sestava(produkt, vstupy, vypocet):
    """Carport / pergola s pultovou střechou jako provázaná sestava, jinak jednotlivé prvky z předběžné statiky."""
    sestava = sestava_z_kalkulace(produkt, vstupy, vypocet)
    if sestava:
        return {"sestava": sestava, "prvky": []}
    return {"prvky": prvky_z_kalkulace(produkt, vstupy, vypocet) if produkt in PRODUKTY else []}


def _volej(metoda, cesta, telo=None):
    import requests
    klic = os.environ.get("STATIKA_API_KEY", "")
    if not klic:
        raise HTTPException(status_code=503, detail="Napojení na Statiku není nastavené (chybí wfk-statika-api-key).")
    try:
        r = requests.request(metoda, url() + "/api/v1" + cesta, json=telo, timeout=60,
                             headers={"X-Api-Key": klic, "Accept": "application/json"})
    except requests.RequestException as e:
        raise HTTPException(status_code=502, detail=f"Statika neodpovídá: {e}") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text[:300]
        raise HTTPException(status_code=502, detail=f"Statika odmítla požadavek ({r.status_code}): {detail}")
    return r


def _uloz_stav(conn, pid, d, kdo=None):
    conn.execute(
        "INSERT INTO statika_posudek (poptavka_id, projekt_id, externi_id, url, stav, stav_nazev, cena, overeno, data, "
        "objednal) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (poptavka_id) DO UPDATE SET "
        "projekt_id = EXCLUDED.projekt_id, url = EXCLUDED.url, stav = EXCLUDED.stav, stav_nazev = EXCLUDED.stav_nazev, "
        "cena = EXCLUDED.cena, overeno = EXCLUDED.overeno, data = EXCLUDED.data, zmeneno = now()",
        (pid, d["id"], d.get("externi_id") or "", d.get("url") or "", d.get("stav") or "", d.get("stav_nazev") or "",
         d.get("cena_bez_dph"), bool(d.get("overeno")), Jsonb(d), kdo or "statika"))


def objednej(conn, kdo, p):
    """Založí / aktualizuje projekt ve Statice; vrátí odpověď Statiky."""
    from . import audit
    if p["smazano"]:
        raise HTTPException(status_code=409, detail="Poptávka je v koši.")
    telo = zadani(conn, p, kdo if _je_clen(kdo) else None)
    d = _volej("POST", "/projekty", telo).json()
    _uloz_stav(conn, p["id"], d, kdo)
    novych = len(d.get("zalozene_prvky") or []) + len((d.get("sestava") or {}).get("prvky") or [])
    pp.udalost(conn, p["id"], kdo, "zmena", ("Objednán statický posudek ve Statice" if d.get("novy")
                                             else "Aktualizována zakázka ve Statice")
               + (f" ({novych} prvků z kalkulace)" if novych else ""))
    audit.zapis(conn, kdo, "poptavka", p["cislo"], "statika", None, {"projekt": d["id"], "prvku": novych})
    return d


def _je_clen(kdo):
    return bool(kdo) and "@" in kdo


def aktualizuj(conn, p):
    s = posudek(conn, p["id"])
    if s is None:
        raise HTTPException(status_code=404, detail="Statický posudek nebyl objednán.")
    d = _volej("GET", f"/projekty/{s['projekt_id']}").json()
    _uloz_stav(conn, p["id"], d, s["objednal"])
    return d


def posudek(conn, pid):
    return conn.execute("SELECT * FROM statika_posudek WHERE poptavka_id = %s", (pid,)).fetchone()


# ---------------------------------------------------------------- události ze Statiky
def over_podpis(telo, podpis):
    tajemstvi = os.environ.get("STATIKA_PODPIS", "")
    if not tajemstvi:
        raise HTTPException(status_code=503, detail="Příjem událostí ze Statiky není nastavený (chybí wfk-statika-podpis).")
    cekany = "sha256=" + hmac.new(tajemstvi.encode(), telo, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(cekany.encode(), (podpis or "").encode()):
        raise HTTPException(status_code=401, detail="Neplatný podpis.")


def prijmi(conn, telo):
    """Zpracuje událost ze Statiky (podpis už ověřený). Vrátí krátký popis."""
    zprava = json.loads(telo)
    udalost = str(zprava.get("udalost") or "")
    projekt = (zprava.get("data") or {}).get("projekt") or {}
    ext = projekt.get("externi_id")
    s = conn.execute("SELECT * FROM statika_posudek WHERE externi_id = %s OR projekt_id = %s",
                     (ext or "", projekt.get("id") or "")).fetchone() if (ext or projekt.get("id")) else None
    pid = s["poptavka_id"] if s else None
    conn.execute("INSERT INTO statika_udalost (poptavka_id, udalost, data) VALUES (%s, %s, %s)",
                 (pid, udalost, Jsonb(zprava)))
    if s is None:
        return "neznámý projekt – jen zapsáno"
    if udalost == "projekt.stav" and projekt.get("prvky") is not None:
        _uloz_stav(conn, pid, projekt)
        pp.udalost(conn, pid, "statika", "zmena", f"Statika: {projekt.get('stav_nazev') or projekt.get('stav')}")
        if projekt.get("overeno"):
            _uloz_zpravu(conn, pid, projekt)
    elif udalost == "projekt.zprava":
        pp.udalost(conn, pid, "statika", "zmena", "Statika: odeslána celková zpráva statického výpočtu")
        if (projekt.get("overeno")):
            _uloz_zpravu(conn, pid, projekt)
    elif udalost in ("projekt.kos", "projekt.obnoven"):
        pp.udalost(conn, pid, "statika", "zmena", "Statika: projekt " + ("přesunut do koše" if udalost == "projekt.kos"
                                                                         else "obnoven z koše"))
        conn.execute("UPDATE statika_posudek SET stav = %s, zmeneno = now() WHERE poptavka_id = %s",
                     ("kos" if udalost == "projekt.kos" else s["stav"], pid))
    return udalost


def _url_zpravy(projekt):
    """Projekt tvořený jedinou sestavou (carport, pergola) → statický výpočet sestavy (popis, výkres, cesta
    zatížení, výpočty prvků); jinak celková zpráva projektu."""
    sestavy = projekt.get("sestavy") or []
    if len(sestavy) == 1 and sestavy[0].get("pocet") == len(projekt.get("prvky") or []):
        return f"/projekty/{projekt['id']}/sestavy/{sestavy[0]['skupina']}/vypocet.docx"
    return f"/projekty/{projekt['id']}/zprava.docx"


def _uloz_zpravu(conn, pid, projekt):
    """Ověřený posudek: statický výpočet (Word) k přílohám poptávky – druh statika (na Disku 02 Projektová dokumentace)."""
    from . import prilohy
    try:
        try:
            r = _volej("GET", _url_zpravy(projekt))
        except HTTPException:
            if _url_zpravy(projekt).endswith("/zprava.docx"):
                raise
            r = _volej("GET", f"/projekty/{projekt['id']}/zprava.docx")          # starší Statika bez výpočtu sestavy
    except HTTPException as e:
        pp.udalost(conn, pid, "statika", "zmena", f"Statický výpočet se nepodařilo stáhnout: {e.detail}")
        return None
    nazev = f"Staticky vypocet {projekt.get('externi_id') or projekt['id']}.docx"
    vysl = prilohy.uloz(conn, "statika", pid, nazev,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", r.content,
                        "statika", druh="statika", popis="Statický výpočet ověřený autorizovanou osobou (ze Statiky)")
    # výkresy sestav (DXF – schéma s pozicemi a průřezy pro výrobu)
    for s in projekt.get("sestavy") or []:
        try:
            r = _volej("GET", f"/projekty/{projekt['id']}/sestavy/{s['skupina']}.dxf")
        except HTTPException:
            continue
        prilohy.uloz(conn, "statika", pid, f"Sestava {s['skupina']} {projekt.get('externi_id') or ''}.dxf".replace(" .", "."),
                     "application/dxf", r.content, "statika", druh="statika",
                     popis="Schéma sestavy s pozicemi a průřezy ze Statiky (DXF)")
    return vysl
