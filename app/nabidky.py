"""Cenové nabídky ze šablon výrobků (Word) – náhrada nabídek v Raynetu (Luděk 11. 12. 2026).

„Připravit nabídku“ u schválené kalkulace: číslo NWF-RR-NNNN (řada od 1), texty podle výrobku stejně jako scénáře
Make (app/nabidka_texty.py) a Claude napíše oslovení, úvod a popis řešení podle pravidel výrobku. Texty jdou upravit,
pak se z Word šablony výrobku (app/sablony_nabidek/<výrobek>.docx, nebo nahraná v Nastavení) vyplní Word a PDF
(LibreOffice). Značky šablon jsou stejné jako v Raynetu ({code}, {NAB_…}, {#items}…).
"""
import datetime as dt
import os
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit, docx_sablona, nabidka_texty as nt

PRAHA = ZoneInfo("Europe/Prague")
ADRESAR = Path(__file__).parent / "sablony_nabidek"
STAVY = {"koncept": "Nová", "odeslana": "Odeslaná", "prijata": "Přijatá", "odmitnuta": "Odmítnutá",
         "zrusena": "Zrušená"}
# pole nabídky: klíč textu → (značka v šabloně, popis pro formulář, řádků)
POLE = {
    "osloveni": ("NAB_OSLOVE_b359f", "Oslovení", 1),
    "uvod": ("NAB_UVOD_21dfe", "Úvod dopisu", 5),
    "reseni": ("NAB_RESENI_15d65", "Navržené řešení", 6),
    "parametry": ("NAB_PARAME_9e353", "Technické parametry", 9),
    "v_cene": ("NAB_V_CENE_ca65c", "V ceně nabídky", 6),
    "neni_v_cene": ("NAB_NENI_V_da51d", "Není součástí nabídky", 9),
    "termin": ("NAB_TERMIN_f983b", "Termín realizace", 4),
    "platby": ("NAB_PLATBY_674ed", "Platební podmínky", 4),
    "dph": ("NAB_DPH_500e4", "Sazba DPH", 3),
    "informace": ("description", "Informace k nabídce (nepovinné)", 3),
}
# záložky formuláře nabídky: (klíč, název, ikona, pole, výška textových polí v řádcích)
ZALOZKY = [("dopis", "Dopis klientovi", "email", (("osloveni", 1), ("uvod", 7), ("reseni", 11))),
           ("parametry", "Technické parametry", "parametry", (("parametry", 18),)),
           ("rozsah", "Rozsah dodávky", "produkt", (("v_cene", 10), ("neni_v_cene", 14))),
           ("podminky", "Termín a podmínky", "historie", (("termin", 6), ("platby", 6), ("dph", 3), ("informace", 4)))]
PLATNOST_DNI = 14


# --- šablony a pravidla ------------------------------------------------------------------------------------------

def vychozi_sablona(produkt):
    f = ADRESAR / f"{produkt}.docx"
    return f.read_bytes() if f.exists() else None


def sablona(conn, produkt):
    r = conn.execute("SELECT obsah FROM nabidka_sablona WHERE produkt = %s", (produkt,)).fetchone()
    return bytes(r["obsah"]) if r else vychozi_sablona(produkt)


def sablony_prehled(conn):
    vlastni = {r["produkt"]: r for r in conn.execute(
        "SELECT produkt, nazev, nahral, nahrano, length(obsah) AS velikost FROM nabidka_sablona").fetchall()}
    return {p: {"vlastni": vlastni.get(p), "vychozi": (ADRESAR / f"{p}.docx").exists()} for p in nt.GENERATORY}


def uloz_sablonu(conn, kdo, produkt, nazev, obsah):
    if produkt not in nt.GENERATORY:
        raise HTTPException(status_code=404, detail="Neznámý výrobek.")
    if not obsah.startswith(b"PK"):
        raise HTTPException(status_code=400, detail="Soubor není dokument Word (.docx).")
    znacky = docx_sablona.znacky_sablony(obsah)
    if "{#items}" not in znacky:
        raise HTTPException(status_code=400, detail="Šablona nemá tabulku položek {#items}…{/items}.")
    conn.execute("INSERT INTO nabidka_sablona (produkt, nazev, obsah, nahral) VALUES (%s, %s, %s, %s) "
                 "ON CONFLICT (produkt) DO UPDATE SET nazev = EXCLUDED.nazev, obsah = EXCLUDED.obsah, "
                 "nahral = EXCLUDED.nahral, nahrano = now()", (produkt, nazev[:200], obsah, kdo))
    audit.zapis(conn, kdo, "nabidka_sablona", produkt, "zmena", None, {"nazev": nazev, "znacek": len(znacky)})
    return znacky


def smaz_sablonu(conn, kdo, produkt):
    conn.execute("DELETE FROM nabidka_sablona WHERE produkt = %s", (produkt,))
    audit.zapis(conn, kdo, "nabidka_sablona", produkt, "vychozi", None, None)


def pravidla(conn, produkt):
    r = conn.execute("SELECT hodnota FROM nastaveni WHERE klic = 'nabidka_ai'").fetchone()
    vlastni = ((r["hodnota"] if r else {}) or {}).get(produkt)
    return vlastni or nt.PRAVIDLA_VYCHOZI.get(produkt, "")


def uloz_pravidla(conn, kdo, produkt, text):
    r = conn.execute("SELECT hodnota FROM nastaveni WHERE klic = 'nabidka_ai'").fetchone()
    h = dict((r["hodnota"] if r else {}) or {})
    text = (text or "").strip()
    if not text or text == nt.PRAVIDLA_VYCHOZI.get(produkt, "").strip():
        h.pop(produkt, None)
    else:
        h[produkt] = text[:20000]
    conn.execute("INSERT INTO nastaveni (klic, hodnota, zmenil) VALUES ('nabidka_ai', %s, %s) ON CONFLICT (klic) "
                 "DO UPDATE SET hodnota = EXCLUDED.hodnota, zmenil = EXCLUDED.zmenil, zmeneno = now()", (Jsonb(h), kdo))
    audit.zapis(conn, kdo, "nastaveni", "nabidka_ai", "zmena", None, {"produkt": produkt})


# --- podklady z kalkulace ----------------------------------------------------------------------------------------

def _cislo(conn):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO nabidka_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = nabidka_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"NWF-{rok % 100:02d}-{n['posledni']:04d}"


def _podklady(conn, p, k):
    """cf (pole OP jako v Raynetu), položky, výstup kalkulace, klient a kontaktní osoba."""
    from . import kalkulace as kk, pole_op, poptavky as pp
    parametry = {kl: r["hodnota"] for kl, r in kk.parametry(conn, p["id"]).items()}
    o = None
    if p.get("prijem"):
        from .prijem import Odpoved
        o = Odpoved(p["prijem"])
    cf, _ = pole_op.vlastni_pole(p, k, parametry, o)
    _doplnit_pole(p["produkt"], cf, parametry)
    vystup = dict(zip(*[pole_op.vystup_sloupce(k["vysledek"]["vystup"])["valueRanges"][0]["values"][i] for i in (0, 2)]))
    z = pp.zakaznik(conn, p["zakaznik_id"])
    kontakt = None
    if p.get("kontakt_id"):
        kontakt = next((x for x in pp.kontakty(conn, z["id"]) if x["id"] == p["kontakt_id"]), None)
    if kontakt is None and z["typ"] == "firma":
        kontakt = next(iter(pp.kontakty(conn, z["id"])), None)
    return cf, pole_op.polozky(k), vystup, z, kontakt


def _doplnit_pole(produkt, cf, parametry):
    """Pole, která Raynet měl z formuláře a aplikace je drží jinak (doplňky pergoly, výška postele)."""
    if produkt == "pergola":
        dopl = str(parametry.get("doplnky") or "").lower()
        cf.setdefault("PER_DOPLNE_112f3", "Ano" if "boční stěna" in dopl else "Ne")
        cf.setdefault("PER_DOPLNE_a9626", "Ano" if "zástěna" in dopl else "Ne")
    if produkt == "postele":
        try:
            vyska = float(parametry.get("vyska_vlastni") or 0)
        except (TypeError, ValueError):
            vyska = 0
        if vyska > 0:
            cf.setdefault("POS_VYSKA__d7b55", vyska)


def _claude(prompt):
    """Odpověď Clauda na zadání nabídky → (oslovení, úvod, řešení)."""
    import anthropic

    from . import ai
    klient = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=180, max_retries=1)
    odp = klient.messages.create(model=ai.MODEL, max_tokens=6000, messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in odp.content if getattr(b, "type", "") == "text")
    return nt.rozdel_odpoved(text)


def _texty(conn, p, k, platnost_do, s_ai=True):
    from . import ai
    cf, polozky, vystup, z, kontakt = _podklady(conn, p, k)
    texty = nt.GENERATORY[p["produkt"]](cf, polozky, vystup)
    texty = {kl: texty.get(kl, "") for kl in ("parametry", "v_cene", "neni_v_cene", "termin", "platby", "dph", "polozky")}
    texty.update(osloveni="", uvod="", reseni="", informace="")
    ai_stav = ""
    if s_ai and ai.zapnuto():
        prompt = nt.zadani_claude(p["produkt"], pravidla(conn, p["produkt"]), cf, texty, z["nazev"],
                                  (kontakt or {}).get("jmeno"), f"{platnost_do.day}. {platnost_do.month}. {platnost_do.year}")
        try:
            texty["osloveni"], texty["uvod"], texty["reseni"] = _claude(prompt)
            ai_stav = "hotovo"
        except Exception as e:                           # noqa: BLE001 – nabídka vznikne i bez textů Clauda
            ai_stav = f"chyba: {str(e)[:300]}"
    if not texty["osloveni"]:
        texty["osloveni"] = "Dobrý den,"
    return texty, polozky, ai_stav


def _soucty(polozky):
    bez = sum(Decimal(str(x["price"])) * Decimal(str(x["count"])) for x in polozky)
    s = sum(Decimal(str(x["price"])) * Decimal(str(x["count"])) * (1 + Decimal(str(x["taxRate"])) / 100) for x in polozky)
    return bez.quantize(Decimal("0.01")), s.quantize(Decimal("0.01"))


# --- měna a DPH (Slovensko v EUR) ---------------------------------------------------------------------------------

MENY = {"CZK": "Kč", "EUR": "€"}
_SK_SLOVA = ("slovensk", "slovakia", "slovak republic")


def _zeme_adresy(text):
    """'SK' / 'CZ' / None podle textu adresy: slovo Slovensko, jinak PSČ (CZ 1xx–7xx, SK 0xx, 8xx, 9xx)."""
    import re
    t = (text or "").lower()
    if not t.strip():
        return None
    if any(x in t for x in _SK_SLOVA) or re.search(r"(^|[\s,])sk[-\s]?\d{3}\s?\d{2}\b", t):
        return "SK"
    if "česk" in t or "czech" in t:
        return "CZ"
    psc = re.findall(r"(?<!\d)(\d{3})\s?(\d{2})(?!\d)", t)
    if psc:                                                # PSČ bývá za ulicí – rozhoduje poslední
        return "SK" if psc[-1][0][0] in "089" else "CZ"
    return None


def zeme_poptavky(p, z):
    """Země realizace: místo stavby rozhoduje, bez něj sídlo klienta (adresa, DIČ SK)."""
    zeme = _zeme_adresy(p.get("misto"))
    if zeme:
        return zeme
    zeme = _zeme_adresy(z.get("adresa"))
    if zeme:
        return zeme
    return "SK" if (z.get("dic") or "").upper().startswith("SK") else "CZ"


def kurz_eur(conn, den=None, prirazka=None):
    """(kurz pro nabídku, kurz ČNB, přirážka %) – ČNB ke dni přípravy navýšený o přirážku z pravidla."""
    from . import pravidla, sklad
    den = den or dt.date.today()
    cnb = Decimal(str(sklad.kurz(conn, den, "EUR")))
    if prirazka is None:
        prirazka = Decimal(str(pravidla.hodnota("nabidky_sk", "prirazka_kurzu") or 0))
    return (cnb * (1 + Decimal(str(prirazka)) / 100)).quantize(Decimal("0.0001")), cnb, Decimal(str(prirazka))


def na_eur(polozky, kurz, sazba):
    """Položky v Kč → EUR: cena / kurz zaokrouhlená na celá eura (pod 100 € na centy), DPH slovenská sazba."""
    from decimal import ROUND_HALF_UP
    out = []
    for x in polozky:
        c = Decimal(str(x["price"])) / Decimal(str(kurz))
        c = c.quantize(Decimal("1") if abs(c) >= 100 else Decimal("0.01"), ROUND_HALF_UP)
        out.append(dict(x, price=float(c), taxRate=sazba))
    return out


def _dph_text_sk(sazba):
    return (f"Ceny jsou uvedeny v eurech (EUR) se sazbou DPH {sazba} % platnou na Slovensku. Konečnou sazbu DPH "
            "potvrdíme podle charakteru plnění a místa stavby.")


def _mena_nabidky(conn, p, z, polozky, texty, stary=None, vynutit=None):
    """Měna, kurz a země DPH nabídky; vrací (polozky, texty, údaje do sloupců nabídky).
    vynutit = {"mena": …, "kurz": … | None} – ruční volba u konceptu (drží se i při novém připravení nabídky);
    jinak podle pravidla nabidky_sk a země stavby, kurz ČNB ke dni přípravy + přirážka."""
    from . import pravidla
    if vynutit is None and stary is not None and stary.get("kurz_rucne"):
        vynutit = {"mena": stary.get("mena") or "CZK", "kurz": stary.get("kurz")}
    if vynutit is not None:
        mena = vynutit["mena"]
    else:
        mena = "EUR" if pravidla.plati("nabidky_sk") and zeme_poptavky(p, z) == "SK" else "CZK"
    rucne = vynutit is not None
    if mena != "EUR":
        return polozky, texty, {"mena": "CZK", "zeme_dph": "CZ", "kurz": None, "kurz_cnb": None, "kurz_den": None,
                                "kurz_prirazka": None, "kurz_rucne": rucne}
    sazba = int(pravidla.hodnota("nabidky_sk", "sazba_dph") or 23)
    if rucne and vynutit.get("kurz"):
        kurz, cnb, prir, den = Decimal(str(vynutit["kurz"])), None, None, None
    else:
        kurz, cnb, prir = kurz_eur(conn)
        den = dt.date.today()
    texty = dict(texty, dph=_dph_text_sk(sazba))
    return na_eur(polozky, kurz, sazba), texty, {"mena": "EUR", "zeme_dph": "SK", "kurz": kurz, "kurz_cnb": cnb,
                                                  "kurz_den": den, "kurz_prirazka": prir, "kurz_rucne": rucne}


def zmen_menu(conn, kdo, cislo, mena, kurz=None):
    """Ruční přepnutí měny / kurzu konceptu nabídky – položky se přepočtou znovu z kalkulace."""
    from . import kalkulace as kk, poptavky as pp
    if mena not in MENY:
        raise HTTPException(status_code=400, detail="Neznámá měna.")
    n = nabidka(conn, cislo)
    if n["stav"] != "koncept":
        raise HTTPException(status_code=409, detail="Odeslanou nabídku už nejde měnit – připravte novou.")
    if kurz not in (None, ""):
        try:
            kurz = Decimal(str(kurz).replace(",", ".").replace(" ", ""))
        except Exception:                                  # noqa: BLE001
            raise HTTPException(status_code=400, detail="Kurz zadejte jako číslo (Kč za 1 €), např. 25,40.")
        if not Decimal("10") <= kurz <= Decimal("50"):
            raise HTTPException(status_code=400, detail="Kurz musí být mezi 10 a 50 Kč za 1 €.")
    else:
        kurz = None
    p = pp.poptavka(conn, n["poptavka_cislo"])
    k = kk.kalkulace(conn, p, n["verze"])
    cf, polozky, vystup, z, _ = _podklady(conn, p, k)
    texty = dict(n["texty"])
    if mena == "CZK":                                      # zpět česká DPH a její text podle výrobku
        texty["dph"] = nt.GENERATORY[p["produkt"]](cf, polozky, vystup).get("dph", texty.get("dph", ""))
    polozky, texty, m = _mena_nabidky(conn, p, z, polozky, texty, vynutit={"mena": mena, "kurz": kurz})
    bez, s = _soucty(polozky)
    conn.execute("UPDATE nabidka SET polozky = %s, texty = %s, bez_dph = %s, s_dph = %s, mena = %s, zeme_dph = %s, "
                 "kurz = %s, kurz_cnb = %s, kurz_den = %s, kurz_prirazka = %s, kurz_rucne = %s, zmeneno = now() "
                 "WHERE id = %s", (Jsonb(polozky), Jsonb(texty), bez, s, m["mena"], m["zeme_dph"], m["kurz"],
                                   m["kurz_cnb"], m["kurz_den"], m["kurz_prirazka"], m["kurz_rucne"], n["id"]))
    audit.zapis(conn, kdo, "nabidka", cislo, "zmena", {"mena": n.get("mena"), "kurz": str(n.get("kurz") or "")},
                {"mena": m["mena"], "kurz": str(m["kurz"] or "")})
    return m


# --- nabídka -----------------------------------------------------------------------------------------------------

def priprav(conn, u, p, k, s_ai=True):
    """Nová nabídka ke schválené verzi kalkulace (koncept téže verze se přepíše novými texty, číslo zůstane)."""
    over_pripravu(conn, p, k)
    platnost_do = dt.date.today() + dt.timedelta(days=PLATNOST_DNI)
    texty, polozky, ai_stav = _texty(conn, p, k, platnost_do, s_ai)
    return _uloz_pripravu(conn, u, p, k, platnost_do, texty, polozky, ai_stav)


def over_pripravu(conn, p, k):
    """Podmínky přípravy nabídky (kontroluje se hned v požadavku, i když se nabídka píše na pozadí)."""
    if k["stav"] not in ("schvaleno", "odeslano", "prijato"):
        raise HTTPException(status_code=409, detail="Nabídka se připravuje ze schválené kalkulace.")
    if p["produkt"] not in nt.GENERATORY:
        raise HTTPException(status_code=409, detail="Pro tento výrobek není šablona nabídky.")
    if not sablona(conn, p["produkt"]):
        raise HTTPException(status_code=409, detail="Výrobek nemá Word šablonu nabídky (Nastavení → Šablony nabídek).")


def _uloz_pripravu(conn, u, p, k, platnost_do, texty, polozky, ai_stav):
    from . import poptavky as pp
    z = pp.zakaznik(conn, p["zakaznik_id"])
    nazev = f"{pp.PRODUKTY.get(p['produkt'], p['produkt'])} – {z['nazev']}"
    zpracoval = p.get("obchodnik") or u["email"]
    stary = conn.execute("SELECT * FROM nabidka WHERE kalkulace_id = %s AND stav = 'koncept' ORDER BY id DESC LIMIT 1",
                         (k["id"],)).fetchone()
    polozky, texty, m = _mena_nabidky(conn, p, z, polozky, texty, stary)
    bez, s = _soucty(polozky)
    mena_sql = ("mena = %s, zeme_dph = %s, kurz = %s, kurz_cnb = %s, kurz_den = %s, kurz_prirazka = %s, kurz_rucne = %s",
                (m["mena"], m["zeme_dph"], m["kurz"], m["kurz_cnb"], m["kurz_den"], m["kurz_prirazka"], m["kurz_rucne"]))
    if stary:
        conn.execute("UPDATE nabidka SET texty = %s, polozky = %s, bez_dph = %s, s_dph = %s, platnost_od = current_date, "
                     "platnost_do = %s, ai_stav = %s, zpracoval = %s, nazev = %s, zmeneno = now(), " + mena_sql[0]
                     + " WHERE id = %s", (Jsonb(texty), Jsonb(polozky), bez, s, platnost_do, ai_stav, zpracoval, nazev,
                                          *mena_sql[1], stary["id"]))
        audit.zapis(conn, u["email"], "nabidka", stary["cislo"], "pregenerovani", None, {"ai": ai_stav})
        return stary["cislo"]
    cislo = _cislo(conn)
    jazyk = "sk" if m["mena"] == "EUR" else (u.get("jazyk") or "cs")
    conn.execute("INSERT INTO nabidka (cislo, poptavka_id, kalkulace_id, verze, produkt, nazev, platnost_do, texty, "
                 "polozky, bez_dph, s_dph, zpracoval, ai_stav, vytvoril, jazyk, mena, zeme_dph, kurz, kurz_cnb, kurz_den, "
                 "kurz_prirazka, kurz_rucne) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                 "%s, %s, %s, %s, %s)", (cislo, p["id"], k["id"], k["verze"], p["produkt"], nazev, platnost_do,
                                         Jsonb(texty), Jsonb(polozky), bez, s, zpracoval, ai_stav, u["email"], jazyk,
                                         *mena_sql[1]))
    audit.zapis(conn, u["email"], "nabidka", cislo, "zalozeni", None, {"poptavka": p["cislo"], "verze": k["verze"]})
    return cislo


def nabidka(conn, cislo):
    n = conn.execute("SELECT n.*, p.cislo AS poptavka_cislo, p.produkt AS poptavka_produkt, z.nazev AS klient "
                     "FROM nabidka n JOIN poptavka p ON p.id = n.poptavka_id JOIN zakaznik z ON z.id = p.zakaznik_id "
                     "WHERE n.cislo = %s", (cislo,)).fetchone()
    if n is None:
        raise HTTPException(status_code=404, detail="Nabídka nenalezena.")
    return n


def posledni_k_verzi(conn, kalkulace_id):
    return conn.execute("SELECT * FROM nabidka WHERE kalkulace_id = %s AND stav <> 'zrusena' ORDER BY id DESC LIMIT 1",
                        (kalkulace_id,)).fetchone()


def k_poptavce(conn, poptavka_id):
    return conn.execute("SELECT * FROM nabidka WHERE poptavka_id = %s ORDER BY id DESC", (poptavka_id,)).fetchall()


def seznam(conn, stav="", q="", limit=500):
    podm, arg = [], []
    if stav in STAVY:
        podm.append("n.stav = %s")
        arg.append(stav)
    if q:
        podm.append("(n.cislo ILIKE %s OR n.nazev ILIKE %s OR p.cislo ILIKE %s OR z.nazev ILIKE %s)")
        arg += [f"%{q}%"] * 4
    return conn.execute(
        "SELECT n.*, p.cislo AS poptavka_cislo, z.nazev AS klient FROM nabidka n JOIN poptavka p ON p.id = n.poptavka_id "
        "JOIN zakaznik z ON z.id = p.zakaznik_id" + (" WHERE " + " AND ".join(podm) if podm else "")
        + " ORDER BY n.id DESC LIMIT %s", (*arg, limit)).fetchall()


def uloz(conn, kdo, cislo, f):
    n = nabidka(conn, cislo)
    if n["stav"] != "koncept":
        raise HTTPException(status_code=409, detail="Odeslanou nabídku nelze měnit – připravte novou.")
    texty = dict(n["texty"])
    for kl in POLE:
        if kl in f:
            texty[kl] = str(f[kl]).replace("\r\n", "\n").strip()[:20000]
    try:
        platnost = dt.date.fromisoformat(str(f.get("platnost_do") or n["platnost_do"]))
    except ValueError:
        raise HTTPException(status_code=400, detail="Neplatné datum platnosti.")
    conn.execute("UPDATE nabidka SET texty = %s, platnost_do = %s, zmeneno = now() WHERE id = %s",
                 (Jsonb(texty), platnost, n["id"]))
    audit.zapis(conn, kdo, "nabidka", cislo, "zmena", None, {"platnost_do": str(platnost)})


def prepis_ai(conn, kdo, cislo):
    """Znovu nechá Clauda napsat oslovení, úvod a řešení (ostatní texty zůstanou)."""
    from . import ai, kalkulace as kk, poptavky as pp
    n = nabidka(conn, cislo)
    if n["stav"] != "koncept":
        raise HTTPException(status_code=409, detail="Odeslanou nabídku nelze měnit.")
    if not ai.zapnuto():
        raise HTTPException(status_code=409, detail="Claude není zapnutý.")
    p = pp.poptavka(conn, n["poptavka_cislo"])
    k = kk.kalkulace(conn, p, n["verze"])
    cf, _, _, z, kontakt = _podklady(conn, p, k)
    texty = dict(n["texty"])
    prompt = nt.zadani_claude(p["produkt"], pravidla(conn, p["produkt"]), cf, texty, z["nazev"],
                              (kontakt or {}).get("jmeno"), f"{n['platnost_do'].day}. {n['platnost_do'].month}. {n['platnost_do'].year}")
    try:
        texty["osloveni"], texty["uvod"], texty["reseni"] = _claude(prompt)
        stav = "hotovo"
    except Exception as e:                               # noqa: BLE001
        stav = f"chyba: {str(e)[:300]}"
    conn.execute("UPDATE nabidka SET texty = %s, ai_stav = %s, zmeneno = now() WHERE id = %s", (Jsonb(texty), stav, n["id"]))
    audit.zapis(conn, kdo, "nabidka", cislo, "ai", None, {"stav": stav})
    return stav


def zmen_stav(conn, kdo, kalkulace_id, stav):
    """Odesláno / přijato / odmítnuto u kalkulace → poslední nabídka verze."""
    n = posledni_k_verzi(conn, kalkulace_id)
    if not n:
        return None
    conn.execute("UPDATE nabidka SET stav = %s, odeslano = CASE WHEN %s = 'odeslana' THEN now() ELSE odeslano END, "
                 "zmeneno = now() WHERE id = %s", (stav, stav, n["id"]))
    audit.zapis(conn, kdo, "nabidka", n["cislo"], "stav", {"stav": n["stav"]}, {"stav": stav})
    return n["cislo"]


def zrus(conn, kdo, cislo):
    n = nabidka(conn, cislo)
    conn.execute("UPDATE nabidka SET stav = 'zrusena', zmeneno = now() WHERE id = %s", (n["id"],))
    audit.zapis(conn, kdo, "nabidka", cislo, "zruseni", {"stav": n["stav"]}, None)


# --- vyplnění šablony ----------------------------------------------------------------------------------------------

def _kc(v, des=2):
    return nt.cislo(v, des)


def _d(d):
    return f"{d.day}. {d.month}. {d.year}" if d else ""


def data_sablony(conn, n):
    from . import pole_op, poptavky as pp
    p = conn.execute("SELECT * FROM poptavka WHERE id = %s", (n["poptavka_id"],)).fetchone()
    z = pp.zakaznik(conn, p["zakaznik_id"])
    kontakt = None
    if p.get("kontakt_id"):
        kontakt = next((x for x in pp.kontakty(conn, z["id"]) if x["id"] == p["kontakt_id"]), None)
    if kontakt is None and z["typ"] == "firma":
        kontakt = next(iter(pp.kontakty(conn, z["id"])), None)
    ulice, psc, mesto = pole_op.rozdel_adresu(z.get("adresa"))
    ob = conn.execute("SELECT jmeno, email, telefon, funkce FROM uzivatel WHERE email = %s",
                      (n["zpracoval"],)).fetchone() or {}
    from . import nastaveni_firmy, odeslani
    f = nastaveni_firmy.firma_dokumentu(conn)
    t = n["texty"] or {}
    polozky = n["polozky"] or []
    sazby = {}
    radky = []
    for x in polozky:
        zaklad = Decimal(str(x["price"])) * Decimal(str(x["count"]))
        dan = zaklad * Decimal(str(x["taxRate"])) / 100
        sazby.setdefault(x["taxRate"], [Decimal(0), Decimal(0)])
        sazby[x["taxRate"]][0] += zaklad
        sazby[x["taxRate"]][1] += dan
        radky.append({"OfferItemName": x["name"], "OfferItemDescription": x.get("description") or "",
                      "OfferItemCount": nt._txt(x["count"]), "OfferItemUnit": x.get("unit") or "",
                      "OfferItemPrice": _kc(x["price"]), "OfferItemTaxRate": nt._txt(x["taxRate"]),
                      "OfferItemTotalPriceWithTax": _kc(zaklad + dan)})
    data = {
        "code": n["cislo"], "name": n["nazev"], "validFrom": _d(n["platnost_od"]), "expirationDate": _d(n["platnost_do"]),
        "companyName": z["nazev"], "companyStreet": ulice, "companyZipCode": psc, "companyCity": mesto,
        "companyTel1": (kontakt or {}).get("telefon") or z.get("telefon") or "",
        "companyEmail": (kontakt or {}).get("email") or z.get("email") or "",
        "offerStatus": STAVY.get(n["stav"], n["stav"]), "currency": MENY.get(n.get("mena") or "CZK", "Kč"),
        "items": radky, "hasVatBreakdown": len(sazby) > 0,
        "vatBreakdown": [{"VatBreakdownTaxRate": nt._txt(k), "VatBreakdownTotalPrice": _kc(v[0]), "VatBreakdownTax": _kc(v[1])}
                         for k, v in sorted(sazby.items(), key=lambda i: float(i[0]))],
        "totalAmount": _kc(n["bez_dph"]), "totalAmountWithTax": _kc(n["s_dph"]),
        "hasDescription": bool((t.get("informace") or "").strip()), "description": t.get("informace") or "",
        "createdByFullName": ob.get("jmeno") or n["zpracoval"] or "", "createdByEmail": ob.get("email") or n["zpracoval"] or "",
        "createdByTel1": odeslani.hezky_telefon(ob.get("telefon") or ""), "createdByPosition": ob.get("funkce") or "",
        # údaje firmy z Nastavení → Firma (prázdné pole = výchozí hodnota)
        "firmaNazev": f["nazev"], "firmaObchodniFirma": f["pravni_nazev"],
        "firmaSpolecnost": f["pravni_nazev"].split(" – ")[0].strip(), "firmaSidlo": f["sidlo"],
        "firmaAdresa": f["adresa"] or f["sidlo"], "firmaIco": f["ico"], "firmaDic": f["dic"],
        "firmaTelefon": f["telefon"], "firmaEmail": f["email"], "firmaReklamace": f["email_reklamace"],
        "firmaWeb": f["web"], "firmaZapis": f["zapis"], "firmaUcet": f["ucet"],
    }
    for kl, (znacka, _, _) in POLE.items():
        if znacka != "description":
            data[znacka] = t.get(kl) or ""
    return data


def docx(conn, n, jazyk=None):
    """Word nabídky; jazyk dokumentu = zvolený u nabídky (nebo předaný – např. příloha smlouvy)."""
    s = sablona(conn, n["produkt"])
    if not s:
        raise HTTPException(status_code=409, detail="Výrobek nemá Word šablonu nabídky.")
    obsah = docx_sablona.vypln(s, data_sablony(conn, n))
    obsah = docx_sablona.nahrad_obrazky(obsah, obrazky_nabidky(conn, n))
    from . import preklady_dok
    return preklady_dok.prelozit_docx(obsah, jazyk or n.get("jazyk") or "cs")


def _otisk_souboru(conn, n, jazyk, obr):
    """Otisk všeho, co ovlivní dokument: data šablony, šablona, obrázky, jazyk, slovník překladů, verze programu."""
    import hashlib
    import json
    from . import VERZE
    h = hashlib.sha256()
    h.update(json.dumps(data_sablony(conn, n), sort_keys=True, default=str, ensure_ascii=False).encode())
    h.update(hashlib.sha256(sablona(conn, n["produkt"]) or b"").digest())
    for kl in sorted(obr):
        h.update(kl.encode() + hashlib.sha256(obr[kl] or b"").digest())
    h.update(f"{jazyk}|{VERZE}".encode())
    if jazyk != "cs":
        r = conn.execute("SELECT (SELECT max(zmeneno) FROM preklad WHERE jazyk = %s) AS a, "
                         "(SELECT max(zmeneno) FROM preklad_dokument WHERE jazyk = %s) AS b", (jazyk, jazyk)).fetchone()
        h.update(f"{r['a']}|{r['b']}".encode())
    return h.hexdigest()


def soubor_nabidky(conn, n, fmt="pdf", jazyk=None):
    """Hotové PDF / Word nabídky z mezipaměti; když se nabídka od posledně změnila, vytvoří se znovu (Word → překlad
    → LibreOffice trvá i desítky sekund) a uloží."""
    jazyk = jazyk or n.get("jazyk") or "cs"
    obr = obrazky_nabidky(conn, n)
    otisk = _otisk_souboru(conn, n, jazyk, {k: (v if isinstance(v, bytes) else b"") for k, v in obr.items()})
    r = conn.execute("SELECT obsah FROM nabidka_soubor WHERE nabidka_id = %s AND format = %s AND jazyk = %s "
                     "AND otisk = %s", (n["id"], fmt, jazyk, otisk)).fetchone()
    if r:
        return bytes(r["obsah"])
    dx = docx(conn, n, jazyk)
    obsah = na_pdf(dx) if fmt == "pdf" else dx
    for f_, o_ in ((("docx", dx),) if fmt == "pdf" else ()) + ((fmt, obsah),):
        conn.execute("INSERT INTO nabidka_soubor (nabidka_id, format, jazyk, otisk, obsah) VALUES (%s, %s, %s, %s, %s) "
                     "ON CONFLICT (nabidka_id, format, jazyk) DO UPDATE SET otisk = EXCLUDED.otisk, "
                     "obsah = EXCLUDED.obsah, vytvoreno = now()", (n["id"], f_, jazyk, otisk, o_))
    return obsah


PREDGENEROVAT = True                                       # testy vypínají (conftest)


def predgeneruj(cislo):
    """Po uložení / připravení nabídky připraví PDF na pozadí, aby se tlačítko PDF otevřelo hned."""
    import shutil
    import threading
    if not PREDGENEROVAT or not shutil.which("soffice"):
        return

    def bez():
        from . import db
        try:
            with db.spojeni() as conn:
                n = nabidka(conn, cislo)
                if n["stav"] not in ("zrusena",):
                    soubor_nabidky(conn, n, "pdf")
        except Exception:                                   # noqa: BLE001 – jen předpříprava, PDF vznikne i na požádání
            import logging
            logging.getLogger(__name__).warning("Předpříprava PDF nabídky %s selhala", cislo, exc_info=True)
    threading.Thread(target=bez, daemon=True).start()


def obrazky_nabidky(conn, n):
    """Logo (barevné z Nastavení; bez něj zůstane logo šablony) a fotka zpracovatele (bez fotky se obrázek odebere,
    aby u nabídky nebyla cizí fotka)."""
    from . import nastaveni_firmy
    ob = conn.execute("SELECT foto FROM uzivatel WHERE email = %s", (n["zpracoval"],)).fetchone()
    return {"logo": nastaveni_firmy.obrazek(conn, "logo_dokument"),
            "foto": bytes(ob["foto"]) if ob and ob["foto"] else False}


def nastav_jazyk(conn, kdo, cislo, jazyk):
    from . import preklady
    if jazyk not in preklady.JAZYKY:
        raise HTTPException(status_code=400, detail="Neznámý jazyk.")
    n = nabidka(conn, cislo)
    conn.execute("UPDATE nabidka SET jazyk = %s, zmeneno = now() WHERE id = %s", (jazyk, n["id"]))
    audit.zapis(conn, kdo, "nabidka", cislo, "zmena", {"jazyk": n.get("jazyk")}, {"jazyk": jazyk})


_LO_ZAMEK = __import__("threading").Lock()
_LO_PROFIL = "/tmp/wfk-libreoffice-profil"


def na_pdf(docx_bytes):
    """Word → PDF přes LibreOffice (v kontejneru; písmo Arial nahrazuje metricky shodné Liberation Sans).
    Profil LibreOffice se drží mezi převody (založení profilu je pomalé); souběžný převod dostane dočasný."""
    trvaly = _LO_ZAMEK.acquire(blocking=False)
    try:
        return _na_pdf(docx_bytes, _LO_PROFIL if trvaly else None)
    finally:
        if trvaly:
            _LO_ZAMEK.release()


def _na_pdf(docx_bytes, profil):
    with tempfile.TemporaryDirectory() as d:
        vstup = Path(d) / "nabidka.docx"
        vstup.write_bytes(docx_bytes)
        try:
            subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation=file://{profil or d + '/lo'}",
                            "--convert-to", "pdf", "--outdir", d, str(vstup)], check=True, timeout=180,
                           capture_output=True, env={**os.environ, "HOME": d})
        except (OSError, subprocess.SubprocessError) as e:
            raise HTTPException(status_code=500, detail=f"Převod nabídky do PDF selhal: {e}")
        vystup = Path(d) / "nabidka.pdf"
        if not vystup.exists():
            raise HTTPException(status_code=500, detail="Převod nabídky do PDF nevytvořil soubor.")
        return vystup.read_bytes()


def soubor(n, pripona):
    return f"{'Ponuka' if n.get('jazyk') == 'sk' else 'Nabidka'} {n['cislo']}.{pripona}"
