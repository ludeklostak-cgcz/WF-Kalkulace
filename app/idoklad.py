"""Klient iDoklad API v3 (https://api.idoklad.cz/v3).

Přihlášení: OAuth2 client credentials – Client ID a Client secret z iDokladu (Nastavení → Aplikace → API) a ID aplikace
s tokem ClientCredentials z developer.idoklad.cz. Proměnné IDOKLAD_CLIENT_ID, IDOKLAD_APPLICATION_ID (proměnné
repozitáře) a IDOKLAD_CLIENT_SECRET (Secret Manager wfk-idoklad-secret1), zapíná IDOKLAD_ZAPNUTO=1.
Limit API: 200 požadavků za minutu.
"""
import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("IDOKLAD_API") or "https://api.idoklad.cz/v3"
TOKEN_URL = os.environ.get("IDOKLAD_TOKEN_URL") or "https://identity.idoklad.cz/server/v2/connect/token"
_TOKEN = {"hodnota": None, "plati_do": 0.0}

# typy dokladů: druh v aplikaci → cesta API
DOKLADY = {"zalohova": "ProformaInvoices", "vydana": "IssuedInvoices", "dobropis": "CreditNotes"}
STAVY_UHRADY = {0: "neuhrazeno", 1: "uhrazeno", 2: "castecne", 3: "preplaceno"}
DPH_TYP = {21: 1, 12: 0, 0: 2}                       # sazba % → VatRateType (základní, snížená 1, nulová)


class ChybaIdokladu(Exception):
    pass


def zapnuto():
    return all(os.environ.get(k) for k in ("IDOKLAD_CLIENT_ID", "IDOKLAD_CLIENT_SECRET", "IDOKLAD_APPLICATION_ID"))


def _token():
    if _TOKEN["hodnota"] and time.time() < _TOKEN["plati_do"]:
        return _TOKEN["hodnota"]
    telo = urllib.parse.urlencode({
        "grant_type": "client_credentials", "client_id": os.environ["IDOKLAD_CLIENT_ID"].strip(),
        "client_secret": os.environ["IDOKLAD_CLIENT_SECRET"].strip(),     # secret vložený s koncem řádku
        "application_id": os.environ["IDOKLAD_APPLICATION_ID"].strip(),
        "scope": "idoklad_api"}).encode()
    req = urllib.request.Request(TOKEN_URL, data=telo, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        odpoved = e.read().decode()[:300]
        rada = (" Client ID a Client secret musí být ze stejného (posledního) vygenerování v iDokladu Nastavení → "
                "Aplikace → API; nové vygenerování staré klíče zneplatní." if "invalid_client" in odpoved else "")
        raise ChybaIdokladu(f"Přihlášení do iDokladu selhalo (HTTP {e.code}): {odpoved} – "
                            f"zkontrolujte Client ID, Client secret a ID aplikace.{rada}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise ChybaIdokladu(f"iDoklad neodpovídá ({e}).")
    _TOKEN.update(hodnota=d["access_token"], plati_do=time.time() + max(60, int(d.get("expires_in", 3600)) - 60))
    return _TOKEN["hodnota"]


def volej(metoda, cesta, telo=None, dotaz=None, pokusu=3):
    """Volání API → Data z odpovědi {Data, IsSuccess, Message}."""
    url = API.rstrip("/") + "/" + cesta.lstrip("/")
    if dotaz:
        url += "?" + urllib.parse.urlencode({k: v for k, v in dotaz.items() if v not in (None, "")})
    for pokus in range(pokusu + 1):
        req = urllib.request.Request(url, method=metoda, data=json.dumps(telo).encode() if telo is not None else None,
                                     headers={"Authorization": f"Bearer {_token()}", "Accept": "application/json",
                                              **({"Content-Type": "application/json"} if telo is not None else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode()
            d = json.loads(text) if text else {}
        except urllib.error.HTTPError as e:
            text = e.read().decode()[:500]
            if e.code == 401 and pokus == 0:
                _TOKEN["hodnota"] = None
                continue
            if e.code in (429, 500, 502, 503, 504) and pokus < pokusu:
                time.sleep(min(8, 2 ** pokus))
                continue
            napoveda = {402: " – tarif iDokladu nezahrnuje API (Oblíbený nebo Prémiový)."}.get(e.code, "")
            try:
                text = json.loads(text).get("Message") or text
            except ValueError:
                pass
            raise ChybaIdokladu(f"iDoklad {metoda} {cesta}: HTTP {e.code}{napoveda} {text}".strip())
        except (urllib.error.URLError, TimeoutError) as e:
            if pokus < pokusu:
                time.sleep(2)
                continue
            raise ChybaIdokladu(f"iDoklad neodpovídá ({e}).")
        if isinstance(d, dict) and d.get("IsSuccess") is False:
            raise ChybaIdokladu(f"iDoklad {cesta}: {d.get('Message') or 'chyba'}")
        return d.get("Data", d) if isinstance(d, dict) else d
    raise ChybaIdokladu("iDoklad: opakovaná chyba přihlášení.")


def filtr(**podminky):
    """filter=(Pole~op~hodnota~and~…); podminky: {"DateLastChange__gt": "2026-12-01"} apod."""
    casti = []
    for klic, v in podminky.items():
        pole, _, op = klic.partition("__")
        op = op or "eq"
        if isinstance(v, str) and not v.replace("-", "").replace(":", "").replace(".", "").replace("T", "").isalnum():
            casti.append(f"{pole}~{op}:base64~{base64.b64encode(v.encode()).decode()}")
        else:
            casti.append(f"{pole}~{op}~{str(v).lower() if isinstance(v, bool) else v}")
    return "(" + "~and~".join(casti) + ")" if casti else None


def seznam(druh, zmeneno_od=None, vystaveno_od=None, stranka_max=50):
    """Všechny doklady daného druhu změněné od data (stránkuje po 200)."""
    cesta = DOKLADY[druh]
    f = filtr(**({"DateLastChange__gt": zmeneno_od} if zmeneno_od else {}),
              **({"DateOfIssue__gte": vystaveno_od} if vystaveno_od else {}))
    vysledek, stranka = [], 1
    while stranka <= stranka_max:
        d = volej("GET", cesta, dotaz={"filter": f, "page": stranka, "pagesize": 200, "sort": "Id~asc"})
        vysledek += d.get("Items", [])
        if stranka >= int(d.get("TotalPages") or 1):
            break
        stranka += 1
    return vysledek


def kontakt(firma):
    """Id kontaktu v iDokladu podle IČO, e-mailu nebo názvu; když není, založí ho z údajů firmy."""
    for pole, hodnota in (("IdentificationNumber", firma.get("ico")), ("Email", firma.get("email")),
                          ("CompanyName", firma.get("nazev"))):
        if hodnota:
            d = volej("GET", "Contacts", dotaz={"filter": filtr(**{pole: hodnota}), "pagesize": 2})
            if d.get("Items"):
                return d["Items"][0]["Id"]
    novy = volej("GET", "Contacts/Default")
    ulice, mesto, psc = _adresa(firma.get("adresa") or "")
    novy.update({"CompanyName": firma["nazev"][:200], "IdentificationNumber": firma.get("ico") or "",
                 "VatIdentificationNumber": firma.get("dic") or "", "Email": firma.get("email") or "",
                 "Phone": firma.get("telefon") or "", "Street": ulice, "City": mesto, "PostalCode": psc})
    return volej("POST", "Contacts", novy)["Id"]


def _adresa(text):
    """„Lipová 12, 405 02 Děčín“ → (ulice, město, PSČ) – hrubé rozdělení pro kontakt v iDokladu."""
    import re
    casti = [c.strip() for c in text.split(",") if c.strip()]
    ulice = casti[0] if len(casti) > 1 else ""
    zbytek = casti[-1] if casti else ""
    m = re.match(r"(\d{3}\s?\d{2})\s+(.*)", zbytek)
    return (ulice[:100], (m.group(2) if m else zbytek)[:100], (m.group(1).replace(" ", "") if m else "")[:20])


def vystav(druh, partner_id, polozky, cislo_objednavky="", popis="", poznamka="", splatnost_dni=None):
    """Nová zálohová (druh=zalohova) nebo vydaná faktura z výchozího konceptu iDokladu.
    polozky: [{nazev, cena_bez_dph, mnozstvi, mj, sazba_dph}]."""
    import datetime as dt
    cesta = DOKLADY[druh]
    k = volej("GET", f"{cesta}/Default")
    vzor = {"DiscountPercentage": 0, "IsTaxMovement": False, **((k.get("Items") or [{}])[0])}
    dnes = dt.date.today()
    k.update({"PartnerId": partner_id, "DateOfIssue": dnes.isoformat(), "DateOfTaxing": dnes.isoformat(),
              "OrderNumber": (cislo_objednavky or "")[:25], "Description": (popis or "")[:200],
              "Note": poznamka or k.get("Note") or ""})
    if splatnost_dni is not None:
        k["DateOfMaturity"] = (dnes + dt.timedelta(days=int(splatnost_dni))).isoformat()
    radky = []
    for p in polozky:
        r = {**vzor, "Name": p["nazev"][:200], "UnitPrice": round(float(p["cena_bez_dph"]), 2),
             "Amount": float(p.get("mnozstvi") or 1), "Unit": p.get("mj") or "", "ItemType": 0, "PriceType": 1}
        typ = DPH_TYP.get(int(round(float(p.get("sazba_dph") or 21))))
        if typ is not None and typ != vzor.get("VatRateType"):
            r["VatRateType"] = typ
            r.pop("VatRate", None)
            r.pop("VatCodeId", None)
        r.pop("Id", None)
        radky.append(r)
    k["Items"] = radky
    return volej("POST", cesta, k)


def vyuctuj_zalohu(idoklad_id):
    """Daňový doklad k uhrazené zálohové faktuře (vydaná faktura, která zálohu vyúčtuje)."""
    return volej("PUT", f"ProformaInvoices/{idoklad_id}/Account")


def pdf(druh, idoklad_id):
    """PDF dokladu (bytes)."""
    report = {"zalohova": "ProformaInvoice", "vydana": "IssuedInvoice", "dobropis": "CreditNote"}[druh]
    d = volej("GET", f"Reports/{report}/{idoklad_id}/Pdf")
    if isinstance(d, str):
        return base64.b64decode(d)
    raise ChybaIdokladu("iDoklad nevrátil PDF.")
