"""Přenos poptávky do Raynetu a stav obchodního případu zpět.

Při schválení kalkulace (a tlačítkem „Přenést do Raynetu“) aplikace:
1. dohledá nebo založí klienta (podle Raynet ID, IČO, jinak e-mailu) a u firmy kontaktní osobu,
2. založí obchodní případ (typ podle výrobku) – nebo u další verze kalkulace aktualizuje ten stávající,
3. zapíše parametry poptávky do vlastních polí OP (app/raynet_pole.py) a cenu, verzi, kontrolu,
4. nahradí položky OP řádky nabídky schválené verze (DPH podle kalkulace: 12 % s montáží, jinak 21 %),
5. založí složku OP na Disku (rok / klient / OP) a nahraje do ní PDF nabídky a přílohy poptávky,
6. založí úkol obchodníkovi (odeslat nabídku klientovi).

Chyba přenosu nezastaví schválení: zapíše se k poptávce (raynet_chyba) a do historie, přenos jde zopakovat.
Synchronizace (volá Make každou hodinu) přenese výhru / prohru / storno OP zpět do aplikace.

Přístup: RAYNET_UZIVATEL (přihlašovací e-mail), RAYNET_KLIC (API klíč, Secret Manager wfk-raynet-klic),
RAYNET_INSTANCE (výchozí cgwf). Bez klíče je přenos vypnutý a kód OP se dál zadává ručně.
"""
import datetime as dt
import logging
import os
import re
import unicodedata

import requests
from fastapi import HTTPException

from . import db, disk
from . import kalkulace as kk
from . import poptavky as pp
from .formaty import cislo as fc
from .raynet_pole import POLE, SPOLECNE

log = logging.getLogger(__name__)
API = "https://app.raynet.cz/api/v2/"
WEB = "https://app.raynet.cz/{instance}/?view=DetailView&en=BusinessCase&ei={id}"
KDO = "raynet"
ZAMEK = 4711_0003

TYP_OP = {"pergola": 58, "carport": 138, "krov": 139, "schodiste": 140, "stoly": 141, "postele": 142, "dvere": 143,
          "akustika": 147}
ZDROJ_KONTAKTU = 73            # „webový formulář WOOD FORTE“
KATEGORIE_KLIENTA = 175
VLASTNIK_VYCHOZI = 2           # Luděk Lošťák
RESITEL_VYCHOZI = 4            # Petra Čejková
STAV_OP = {"E_WIN": "vyhrano", "F_LOST": "prohrano", "G_STORNO": "zruseno"}


class Chyba(Exception):
    pass


def zapnuto():
    return bool(os.environ.get("RAYNET_KLIC") and os.environ.get("RAYNET_UZIVATEL"))


def instance():
    return os.environ.get("RAYNET_INSTANCE") or "cgwf"


def odkaz_op(op_id):
    return WEB.format(instance=instance(), id=op_id) if op_id else ""


def _volej(metoda, cesta, telo=None, params=None):
    """Volání Raynet API. Vrací JSON odpovědi; chyba → Chyba s textem z Raynetu."""
    r = requests.request(metoda, API + cesta, json=telo, params=params, timeout=40,
                         auth=(os.environ["RAYNET_UZIVATEL"], os.environ["RAYNET_KLIC"]),
                         headers={"X-Instance-Name": instance(), "Content-Type": "application/json; charset=UTF-8"})
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or data.get("success") in (False, "false"):
        zprava = data.get("translatedMessage") or data.get("message") or r.text[:300]
        raise Chyba(f"Raynet {metoda} {cesta}: {r.status_code} {zprava}".strip())
    return data


# --- převod hodnot do vlastních polí

def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def hodnota_pole(typ, povolene, v):
    """Hodnota parametru (text z aplikace) → hodnota pole Raynetu, nebo None (prázdná / nepovolená)."""
    if v is None or str(v).strip() in ("", "-"):
        return None
    t = str(v).strip()
    if typ == "BOOLEAN":
        return t.lower() in ("1", "true", "ano", "a")
    if typ in ("BIG_DECIMAL", "MONETARY", "INTEGER", "PERCENT"):
        try:
            x = float(t.replace(",", ".").replace(" ", "").replace(" ", ""))
        except ValueError:
            return None
        return int(x) if x.is_integer() else round(x, 4)
    if typ == "DATE":
        m = re.match(r"(\d{4}-\d{2}-\d{2})", t)
        return m.group(1) if m else None
    if typ == "ENUMERATION":
        if not povolene:
            return t
        if t in ("1", "0") and {"Ano", "Ne"} <= set(povolene):
            return "Ano" if t == "1" else "Ne"
        for p in povolene:
            if p.lower() == t.lower():
                return p
        n = _norm(t)
        shoda = [p for p in povolene if _norm(p) == n] or \
                [p for p in povolene if len(n) >= 6 and (_norm(p).startswith(n[:14]) or n.startswith(_norm(p)[:14]))]
        return shoda[0] if len(shoda) == 1 else None
    return t[:4000] if typ == "TEXT" else t[:250]


def _psc(text):
    m = re.search(r"\b(\d{3})\s?(\d{2})\b", text or "")
    return m.group(1) + m.group(2) if m else None


def vlastni_pole(p, k, parametry, prijem_odpoved=None, ai_poznamka="", zaklad_url=""):
    """customFields OP: parametry výrobku + společná pole (poptávka, kontakt, cena, verze, kontrola)."""
    produkt = p["produkt"]
    pole, preskoceno = {}, []
    for klic, (nazev, typ, povolene) in POLE.get(produkt, {}).items():
        v = parametry.get(klic)
        x = hodnota_pole(typ, povolene, v)
        if x is None:
            if v not in (None, "", "-"):
                preskoceno.append(f"{klic}={v}")
            continue
        pole[nazev] = x
    o = prijem_odpoved
    radky = [r for r in k["vysledek"]["nabidka"] if r.get("zahrnout") and r.get("cena")]
    def ma(text):
        return "Ano" if any(text in (r.get("nazev") or "").lower() for r in radky) else "Ne"
    spolecne = {
        "POPTAVKA_ID": p["cislo"],
        "DATUM_POPTAVKY": p["vytvoreno"].date().isoformat() if p.get("vytvoreno") else None,
        "ZNALOST_PARAMETRU": o.hodnota("Znáte technické parametry své poptávky?") if o else None,
        "ZPUSOB_KONTAKTU": (o.hodnota("Jak se máme spojit?") if o else None) or parametry.get("kontakt"),
        "TERMIN_KONTAKTU": o.hodnota("Preferovaný termín kontaktu / zaměření") if o else None,
        "DOBA_KONTAKTU": o.hodnota("Preferovaná doba") if o else None,
        "TERMIN_DODANI": o.hodnota("Předběžný termín dodání") if o else None,
        "PSC_REALIZACE": _psc(p.get("misto")),
        "POPIS_KLIENTA": p.get("popis"),
        "ZDROJ_UDAJU": "Poptávka",
        "PREPOCITAT": "Ne",
        "VERZE_KALKULACE": k["verze"],
        "KALKULACE_ODKAZ": f"{zaklad_url.rstrip('/')}/poptavky/{p['cislo']}/kalkulace/{k['verze']}" if zaklad_url else None,
        "CENA_BEZ_DPH": float(k["cena"]),
        "KONTROLA_NUTNA": "Ano" if (k.get("kontrola") or "").strip() else "Ne",
        "DUVOD_KONTROLY": k.get("kontrola") or None,
        "AI_POZNAMKA": ai_poznamka or None,
        "DOPRAVA_KM": parametry.get("vzdalenost_km") or p.get("vzdalenost_km"),
        "ZAMERENI": ma("zaměření"),
        "PROJEKT_VYROBA": ma("projekt"),
    }
    for vyznam, v in spolecne.items():
        definice = SPOLECNE.get(produkt, {}).get(vyznam)
        if not definice:
            continue
        nazev, typ, povolene = definice
        x = hodnota_pole(typ, povolene, v)
        if x is not None:
            pole[nazev] = x
    return pole, preskoceno


def polozky(k):
    """Řádky nabídky schválené verze → položky OP."""
    sazba = float(k["vysledek"]["vystup"].get("dph_sazba") or 21)
    return [{"name": (r.get("nazev") or "")[:250], "description": (r.get("popis") or "")[:4000],
             "count": float(r.get("mnozstvi") or 1), "unit": r.get("mj") or "kpl", "price": float(r["cena"]),
             "taxRate": sazba, "discountPercent": 0}
            for r in k["vysledek"]["nabidka"] if r.get("zahrnout") and float(r.get("cena") or 0) > 0]


# --- klient a kontaktní osoba

def _rozdel_adresu(adresa):
    """„Ulice 1, 123 45 Město“ → (ulice, psč, město)."""
    adresa = (adresa or "").strip()
    m = re.search(r"(\d{3})\s?(\d{2})\s+([^,]+)", adresa)
    if not m:
        return adresa, "", ""
    ulice = adresa[:m.start()].strip(" ,")
    return ulice, m.group(1) + " " + m.group(2), m.group(3).strip()


def _najdi_firmu(z):
    if z.get("raynet_id"):
        return z["raynet_id"]
    if z.get("ico"):
        d = _volej("GET", "company/", params={"regNumber": z["ico"], "limit": 1, "sortColumn": "id",
                                               "sortDirection": "ASC"})
        if d.get("data"):
            return d["data"][0]["id"]
    if z.get("email"):
        d = _volej("GET", "company/", params={"primaryAddress-contactInfo.email": z["email"], "limit": 1,
                                               "sortColumn": "id", "sortDirection": "ASC"})
        for x in d.get("data") or []:
            if ((x.get("primaryAddress") or {}).get("contactInfo") or {}).get("email", "").lower() == z["email"]:
                return x["id"]
    return None


def _zaloz_firmu(z, kontakt, produkt_nazev):
    osoba = z["typ"] == "osoba"
    ulice, psc, mesto = _rozdel_adresu(z.get("adresa"))
    telo = {"name": z["nazev"], "person": osoba, "role": "A_SUBSCRIBER", "state": "A_POTENTIAL", "rating": "C",
            "category": KATEGORIE_KLIENTA, "contactSource": ZDROJ_KONTAKTU,
            "notice": f"Klient z kalkulační aplikace WOOD FORTE ({produkt_nazev}).",
            "addresses": [{"address": {"name": "Adresa klienta" if osoba else "Sídlo klienta", "street": ulice,
                                       "city": mesto, "zipCode": psc, "country": "CZ"},
                           "contactInfo": {"email": z.get("email") or "" if osoba else "",
                                           "tel1": z.get("telefon") or "" if osoba else "", "tel1Type": "mobil"}}]}
    if osoba:
        casti = z["nazev"].split(" ", 1)
        telo.update({"lastName": casti[0], "firstName": casti[1] if len(casti) > 1 else ""})
    else:
        telo.update({"regNumber": z.get("ico") or "", "taxNumber": z.get("dic") or ""})
    return _volej("PUT", "company/", telo)["data"]["id"]


def _osoba(kontakt, firma_id):
    """Kontaktní osoba firmy: podle Raynet ID, e-mailu, jinak nová s vazbou na firmu."""
    if not kontakt:
        return None
    if kontakt.get("raynet_id"):
        return kontakt["raynet_id"]
    if kontakt.get("email"):
        d = _volej("GET", "person/", params={"contactInfo.email": kontakt["email"], "limit": 1, "sortColumn": "id",
                                              "sortDirection": "ASC"})
        if d.get("data"):
            return d["data"][0]["id"]
    casti = (kontakt.get("jmeno") or "").strip().split(" ", 1)
    jmeno, prijmeni = (casti[0], casti[1]) if len(casti) > 1 else ("", casti[0])
    info = {"email": kontakt.get("email") or "", "tel1": kontakt.get("telefon") or "", "tel1Type": "mobil"}
    return _volej("PUT", "person/", {"firstName": jmeno, "lastName": prijmeni, "contactInfo": info,
                                     "relationship": {"type": "Kontaktní osoba", "company": firma_id,
                                                      "contactInfo": info}})["data"]["id"]


# --- přenos

def _raynet_id_uzivatele(conn, email):
    if not email:
        return None
    r = conn.execute("SELECT raynet_id FROM uzivatel WHERE email = %s", (email,)).fetchone()
    return r["raynet_id"] if r else None


def _nastaveni(conn):
    from . import nastaveni_firmy
    f = nastaveni_firmy.nacti(conn, "firma")
    def cele(k, vychozi):
        try:
            return int(str(f.get(k) or "").strip() or vychozi)
        except ValueError:
            return vychozi
    return cele("raynet_vlastnik", VLASTNIK_VYCHOZI), cele("raynet_resitel", RESITEL_VYCHOZI)


def _popis_op(p, k, z, url_poptavky, slozka_url):
    v = k["vysledek"]["vystup"]
    cena, naklady = float(k["cena"]), float(k["naklady"])
    zisk = cena - naklady
    radky = [f"Poptávka {p['cislo']} v kalkulační aplikaci: {url_poptavky}",
             f"Kalkulace V{k['verze']} schválena {k.get('schvalil') or ''}".strip()]
    if slozka_url:
        radky.append(f"Složka OP: {slozka_url}")
    radky += ["", f"EKONOMIKA ZAKÁZKY (kalkulace V{k['verze']}, bez DPH):",
              f"Nabídková cena: {fc(round(cena), 0)} Kč",
              f"Náklady (interní): {fc(round(naklady), 0)} Kč",
              f"Hrubý zisk: {fc(round(zisk), 0)} Kč ({fc(zisk / cena * 100 if cena else 0, 1)} % z ceny)",
              f"Sazba DPH položek: {fc(float(v.get('dph_sazba') or 21), 0)} %",
              f"Kontrola technikem: {('ANO – ' + k['kontrola']) if (k.get('kontrola') or '').strip() else 'ne'}"]
    if p.get("misto"):
        radky.append(f"Místo realizace: {p['misto']}" + (f" ({fc(float(p['vzdalenost_km']), 0)} km z provozovny "
                                                         f"{p.get('provozovna') or ''})".rstrip() if p.get('vzdalenost_km') else ""))
    if p.get("popis"):
        radky += ["", "Popis od klienta: " + p["popis"]]
    return "<br>".join(_html(r) for r in radky)


def _html(t):
    import html
    return html.escape(str(t), quote=False)


def _ai_poznamka(conn, pid):
    r = conn.execute("SELECT vysledek->>'poznamka' AS t FROM ai_navrh WHERE poptavka_id = %s "
                     "ORDER BY id DESC LIMIT 1", (pid,)).fetchone()
    return (r or {}).get("t") or ""


def _udalost(cislo, text, kdo=KDO, chyba=None, **sloupce):
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        if sloupce or chyba is not None:
            sl = dict(sloupce)
            sl["raynet_chyba"] = chyba or None
            nastav = ", ".join(f"{s} = %({s})s" for s in sl)
            conn.execute(f"UPDATE poptavka SET {nastav} WHERE id = %(id)s", {**sl, "id": p["id"]})
        if text:
            pp.udalost(conn, p["id"], kdo, "poznamka" if chyba else "zmena", text)


def prenes(cislo, verze, kdo, zaklad_url=""):
    """Přenese schválenou verzi kalkulace do Raynetu. Vrací {op_id, kod, nova, polozek, …}; chyba → Chyba."""
    if not zapnuto():
        raise Chyba("Přenos do Raynetu není zapnutý (chybí klíč API).")
    zaklad_url = (zaklad_url or os.environ.get("VEREJNA_ADRESA") or "").rstrip("/")
    with db.spojeni() as zamek:
        zamek.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (ZAMEK, cislo))
        with db.spojeni() as conn:
            p = pp.poptavka(conn, cislo)
            k = kk.kalkulace(conn, p, verze)
            if k["stav"] not in ("schvaleno", "odeslano", "prijato"):
                raise Chyba("Do Raynetu se přenáší jen schválená kalkulace.")
            if p["produkt"] not in TYP_OP:
                raise Chyba(f"Výrobek {p['produkt']} nemá v Raynetu typ obchodního případu.")
            z = pp.zakaznik(conn, p["zakaznik_id"])
            kontakt = next((x for x in pp.kontakty(conn, z["id"]) if x["id"] == p["kontakt_id"]), None) \
                if p.get("kontakt_id") else None
            if kontakt is None and z["typ"] == "firma":
                kontakt = next(iter(pp.kontakty(conn, z["id"])), None)
            parametry = {kl: r["hodnota"] for kl, r in kk.parametry(conn, p["id"]).items()}
            vlastnik_vych, resitel_vych = _nastaveni(conn)
            vlastnik = _raynet_id_uzivatele(conn, p["obchodnik"]) or vlastnik_vych
            resitel = _raynet_id_uzivatele(conn, p["obchodnik"]) or resitel_vych
            ai_pozn = _ai_poznamka(conn, p["id"])
        o = None
        if p.get("prijem"):
            from .prijem import Odpoved
            o = Odpoved(p["prijem"])
        produkt_nazev = pp.PRODUKTY[p["produkt"]]
        url_poptavky = f"{zaklad_url}/poptavky/{cislo}" if zaklad_url else f"/poptavky/{cislo}"

        # 1) klient a kontaktní osoba
        firma_id = _najdi_firmu(z)
        if not firma_id:
            firma_id = _zaloz_firmu(z, kontakt, produkt_nazev)
        if z.get("raynet_id") != firma_id:
            with db.spojeni() as conn:
                if not conn.execute("SELECT 1 FROM zakaznik WHERE raynet_id = %s AND id <> %s",
                                    (firma_id, z["id"])).fetchone():
                    conn.execute("UPDATE zakaznik SET raynet_id = %s WHERE id = %s", (firma_id, z["id"]))
        osoba_id = _osoba(kontakt, firma_id) if z["typ"] == "firma" else None
        if kontakt and osoba_id and kontakt.get("raynet_id") != osoba_id:
            with db.spojeni() as conn:
                conn.execute("UPDATE kontakt SET raynet_id = %s WHERE id = %s", (osoba_id, kontakt["id"]))

        # 2) obchodní případ
        pole, preskoceno = vlastni_pole(p, k, parametry, o, ai_pozn, zaklad_url)
        op_id, nova = p.get("raynet_op_id"), False
        nova_verze = p.get("raynet_verze") != k["verze"]   # opakovaný přenos stejné verze nezakládá další úkol
        if not op_id and p.get("kod_op"):            # OP založený dřív ručně nebo starým scénářem v Make
            d = _volej("GET", "businessCase/", params={"code": p["kod_op"], "limit": 1})
            op_id = (d.get("data") or [{}])[0].get("id")
        slozka_url = p.get("slozka_url")
        popis = _popis_op(p, k, z, url_poptavky, slozka_url)
        if op_id:
            _volej("POST", f"businessCase/{op_id}/", {"customFields": pole, "description": popis})
        else:
            nazev = f"{produkt_nazev} – {z['nazev']}"
            telo = {"name": nazev[:250], "company": firma_id, "owner": vlastnik, "businessCaseType": TYP_OP[p["produkt"]],
                    "source": ZDROJ_KONTAKTU, "validFrom": dt.date.today().isoformat(), "description": popis,
                    "customFields": pole}
            if osoba_id:
                telo["person"] = osoba_id
            op_id, nova = _volej("PUT", "businessCase/", telo)["data"]["id"], True
            with db.spojeni() as conn:                # ID hned uložit, ať se OP při chybě dál nezaloží dvakrát
                conn.execute("UPDATE poptavka SET raynet_op_id = %s WHERE cislo = %s", (op_id, cislo))
        detail = _volej("GET", f"businessCase/{op_id}/")["data"]
        kod = detail.get("code")

        # 3) položky: nahradit řádky nabídky schválené verze
        for x in detail.get("items") or []:
            _volej("DELETE", f"businessCase/{op_id}/item/{x['id']}/")
        nove_polozky = polozky(k)
        for x in nove_polozky:
            _volej("PUT", f"businessCase/{op_id}/item/", x)

        with db.spojeni() as conn:
            kod_volny = not conn.execute("SELECT 1 FROM poptavka WHERE kod_op = %s AND cislo <> %s",
                                         (kod, cislo)).fetchone() if kod else False
            conn.execute("UPDATE poptavka SET raynet_op_id = %s, kod_op = coalesce(%s, kod_op), raynet_verze = %s, "
                         "raynet_prenos = now(), raynet_chyba = NULL, raynet_stav = %s, zmeneno = now() "
                         "WHERE cislo = %s", (op_id, kod if kod_volny else None, k["verze"],
                                              detail.get("status"), cislo))
            p = pp.poptavka(conn, cislo)

        # 4) složka na Disku (chyba zde přenos nezastaví)
        vysledek = {"op_id": op_id, "kod": kod, "nova": nova, "polozek": len(nove_polozky), "preskoceno": preskoceno,
                    "odkaz": odkaz_op(op_id)}
        if disk.zapnuto():
            try:
                vysledek["slozka"] = _disk(cislo, k["verze"], z["nazev"], kod or cislo, produkt_nazev)
                if vysledek["slozka"] and vysledek["slozka"] != slozka_url:
                    _volej("POST", f"businessCase/{op_id}/",
                           {"description": _popis_op(p, k, z, url_poptavky, vysledek["slozka"])})
            except Exception as e:  # noqa: BLE001
                vysledek["chyba_disk"] = str(getattr(e, "detail", None) or e)
                log.warning("Disk %s: %s", cislo, vysledek["chyba_disk"])

        # 5) úkol obchodníkovi (jen nový OP nebo nová verze)
        if nova or nova_verze:
            try:
                _ukol(op_id, firma_id, kod, k, p, z, produkt_nazev, url_poptavky, resitel, vlastnik, nova)
            except Chyba as e:
                vysledek["chyba_ukol"] = str(e)

    text = (f"{'Založen' if nova else 'Aktualizován'} obchodní případ {kod} v Raynetu z kalkulace V{k['verze']}: "
            f"{len(nove_polozky)} položek, {fc(round(float(k['cena'])), 0)} Kč bez DPH.")
    if preskoceno:
        text += " Hodnoty, které Raynet nezná (nepřeneseny): " + ", ".join(preskoceno)
    for klic, popisek in (("chyba_disk", "Složku na Disku se nepodařilo založit"),
                          ("chyba_ukol", "Úkol v Raynetu se nepodařilo založit")):
        if vysledek.get(klic):
            text += f" {popisek}: {vysledek[klic]}"
    _udalost(cislo, text, kdo)
    return vysledek


def _ukol(op_id, firma_id, kod, k, p, z, produkt_nazev, url_poptavky, resitel, vlastnik, nova):
    zitra = dt.date.today() + dt.timedelta(days=1)
    while zitra.weekday() >= 5:
        zitra += dt.timedelta(days=1)
    cena = fc(round(float(k["cena"])), 0)
    titul = (f"Poptávka {produkt_nazev.lower()} – {kod} – odeslat nabídku V{k['verze']} klientovi" if nova
             else f"{kod} – nová verze nabídky V{k['verze']} ({cena} Kč) – odeslat klientovi")
    popis = "<br>".join(_html(r) for r in [
        f"Kalkulace V{k['verze']} je schválená: {cena} Kč bez DPH.",
        f"Klient: {z['nazev']}, {z.get('email') or ''} {z.get('telefon') or ''}".strip(),
        f"Poptávka v aplikaci: {url_poptavky}",
        "Nabídku (PDF) odešlete klientovi z aplikace a označte ji tam jako odeslanou."])
    _volej("PUT", "task/", {"title": titul[:250], "owner": vlastnik, "resolver": resitel, "company": firma_id,
                            "businessCase": op_id, "priority": "DEFAULT", "status": "SCHEDULED",
                            "deadline": f"{zitra.isoformat()} 09:00", "scheduledFrom": f"{zitra.isoformat()} 09:00",
                            "scheduledTill": f"{zitra.isoformat()} 09:30", "description": popis})


def _disk(cislo, verze, klient, kod, produkt_nazev):
    """Složka OP (rok / klient / „kód – výrobek“ / 01–03), PDF nabídky do 01 a přílohy poptávky do 02."""
    from .kalkulace_web import pdf_nabidky
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        slozky = p.get("slozky") or {}
    if not slozky.get("op"):
        slozky = disk.slozky_op(klient, f"{kod} – {produkt_nazev}", (p.get("vytvoreno") or dt.datetime.now()).year)
        with db.spojeni() as conn:
            from psycopg.types.json import Jsonb
            conn.execute("UPDATE poptavka SET slozky = %s, slozka_url = %s WHERE cislo = %s",
                         (Jsonb(slozky), disk.url_slozky(slozky["op"]), cislo))
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        pdf, nazev = pdf_nabidky(conn, p, k)
        nahrat = conn.execute("SELECT id, nazev, mime, obsah FROM priloha WHERE poptavka_id = %s AND smazano IS NULL "
                              "AND disk_id IS NULL AND druh <> 'nabidka' ORDER BY id", (p["id"],)).fetchall()
    disk.nahraj(slozky["nabidka"], nazev.replace(".pdf", f" (V{verze}).pdf") if f"V{verze}" not in nazev else nazev,
                "application/pdf", pdf)
    for r in nahrat:
        fid = disk.nahraj(slozky["podklady"], r["nazev"], r["mime"], bytes(r["obsah"]))
        with db.spojeni() as conn:
            conn.execute("UPDATE priloha SET disk_id = %s WHERE id = %s", (fid, r["id"]))
    return disk.url_slozky(slozky["op"])


def prenes_bezpecne(cislo, verze, kdo, zaklad_url=""):
    """Přenos po schválení: chyba se zapíše k poptávce a do historie, výjimku nevyhodí. Vrací (ok, zpráva)."""
    if not zapnuto():
        return None, ""
    try:
        v = prenes(cislo, verze, kdo, zaklad_url)
        return True, (f"{'Založen' if v['nova'] else 'Aktualizován'} obchodní případ {v['kod']} v Raynetu "
                      f"({v['polozek']} položek)")
    except Exception as e:  # noqa: BLE001
        detail = str(getattr(e, "detail", None) or e)
        log.warning("Raynet %s V%s: %s", cislo, verze, detail)
        try:
            _udalost(cislo, f"Přenos do Raynetu se nepodařil: {detail}", kdo, chyba=detail[:1000])
        except Exception:  # noqa: BLE001
            log.exception("Raynet – zápis chyby %s", cislo)
        return False, f"Přenos do Raynetu se nepodařil: {detail}"


# --- stav OP zpět do aplikace

def synchronizuj(limit=200):
    """Projde otevřené poptávky s OP a přenese výhru / prohru / storno z Raynetu. Vrací souhrn."""
    if not zapnuto():
        return {"ok": False, "duvod": "Raynet není zapnutý"}
    with db.spojeni() as conn:
        seznam = conn.execute(
            "SELECT cislo, raynet_op_id, raynet_verze, stav, raynet_stav FROM poptavka WHERE raynet_op_id IS NOT NULL "
            "AND smazano IS NULL AND stav NOT IN ('vyhrano', 'prohrano', 'zruseno') ORDER BY raynet_prenos NULLS FIRST "
            "LIMIT %s", (limit,)).fetchall()
    zmeny, chyby = [], []
    for r in seznam:
        try:
            d = _volej("GET", f"businessCase/{r['raynet_op_id']}/")["data"]
        except Chyba as e:
            chyby.append(f"{r['cislo']}: {e}")
            continue
        status = d.get("status")
        with db.spojeni() as conn:
            if status != r["raynet_stav"]:
                conn.execute("UPDATE poptavka SET raynet_stav = %s WHERE cislo = %s", (status, r["cislo"]))
            novy = STAV_OP.get(status)
            if not novy:
                continue
            p = pp.poptavka(conn, r["cislo"])
            duvod = ((d.get("losingReason") or {}).get("value") if isinstance(d.get("losingReason"), dict)
                     else d.get("losingReason")) or ""
            if novy == "vyhrano" and r["raynet_verze"]:
                k = conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s AND verze = %s",
                                 (p["id"], r["raynet_verze"])).fetchone()
                if k and k["stav"] in ("schvaleno", "odeslano"):
                    kk.oznac_prijatou(conn, KDO, p, k)
                    zmeny.append(f"{r['cislo']}: vyhráno (V{r['raynet_verze']})")
                    continue
            pp.poptavka_stav(conn, KDO, r["cislo"], novy,
                             f"podle obchodního případu {d.get('code')} v Raynetu" + (f" – {duvod}" if duvod else ""))
            zmeny.append(f"{r['cislo']}: {novy}")
    return {"ok": True, "zkontrolovano": len(seznam), "zmeny": zmeny, "chyby": chyby}


def overit_pristup():
    """Pro stránku Nastavení: ověří klíč a vrátí jméno přihlášeného uživatele Raynetu."""
    if not zapnuto():
        raise HTTPException(status_code=409, detail="Raynet není zapnutý.")
    return _volej("GET", "company/", params={"limit": 1})


# --- hodnoty listu Výstup pro scénáře „Nabídka … – vygenerovat nabídku z OP“ v Make

def vystup_sloupce(vystup):
    """Výstup kalkulace ve tvaru odpovědi Google Sheets values:batchGet (majorDimension COLUMNS):
    sloupec klíčů, popisů a hodnot – scénáře Nabídka ho čtou stejně jako dřív list Výstup matice."""
    klice, popisy, hodnoty = [], [], []
    for k, v in vystup.items():
        if isinstance(v, (dict, list)):
            continue
        if isinstance(v, bool):
            v = 1 if v else 0
        klice.append(k)
        popisy.append(k)
        hodnoty.append("" if v is None else v)
    return {"valueRanges": [{"range": "Výstup!A5:C", "majorDimension": "COLUMNS", "values": [klice, popisy, hodnoty]}]}


def vystup_op(op_id):
    """Výstup kalkulace přenesené do obchodního případu (verze raynet_verze)."""
    with db.spojeni() as conn:
        p = conn.execute("SELECT * FROM poptavka WHERE raynet_op_id = %s AND smazano IS NULL", (op_id,)).fetchone()
        if not p:
            raise HTTPException(status_code=404, detail="Obchodní případ není z kalkulační aplikace.")
        k = conn.execute("SELECT verze, vysledek FROM kalkulace WHERE poptavka_id = %s AND verze = %s",
                         (p["id"], p["raynet_verze"])).fetchone() if p["raynet_verze"] else None
        if not k:
            raise HTTPException(status_code=404, detail="Obchodní případ zatím nemá přenesenou kalkulaci.")
    sloupce = vystup_sloupce(k["vysledek"]["vystup"])
    klice, _, hodnoty = sloupce["valueRanges"][0]["values"]
    return {**sloupce, "vystup": dict(zip(klice, hodnoty)), "poptavka": p["cislo"], "verze": k["verze"]}
