"""Claude na každé stránce: poradí k záznamu, který máte otevřený (nebo obecně k aplikaci), a co poradí, to umí
na vaši výzvu i provést – změnu údajů záznamu, nový úkol, poznámku do historie.

Claude sám nic nemění. Navržené akce uloží k odpovědi a provede je až člověk tlačítkem „Provést“ – s oprávněním,
které by potřeboval i pro ruční změnu (modul záznamu: úprava, úkoly: zápis). Každá provedená akce jde do historie
záznamu (audit / deník) s poznámkou, že ji navrhl Claude a kdo ji potvrdil.

Konverzace k záznamu je sdílená týmem (kontext „firma:12“), mimo záznam osobní („osobni:email“). Poptávka
a kalkulace mají vlastní chat s návrhy parametrů a korekcí (chat.py) – tam se tento chat nezobrazuje.
"""
import datetime as dt
import json
import os
import re

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import ai, audit, prava, souvislosti as sv

HISTORIE_ZPRAV = 30
MAX_DOTAZ = 4000
MAX_KOL = 6                                              # kolik kol nástrojů (hledání, detail) v jedné odpovědi
MAX_JSON = 14000

# stránky s vlastním chatem (poptávka, kalkulace) – globální chat se tam nezobrazuje
VLASTNI_CHAT = re.compile(r"^/poptavky/P-\d{2}-\d+(/kalkulace/\d+)?/?$")

# Co smí Claude navrhnout změnit: druh → (tabulka, sloupec klíče v záznamu, {pole: (popis, typ)}, objekt auditu, deník)
UPRAVY = {
    "firma": ("zakaznik", "id", {"nazev": ("Název", "text"), "ico": ("IČO", "text"), "dic": ("DIČ", "text"),
                                 "adresa": ("Adresa", "text"), "email": ("E-mail", "text"),
                                 "telefon": ("Telefon", "text"), "web": ("Web", "text"),
                                 "datova_schranka": ("Datová schránka", "text"), "poznamka": ("Poznámka", "text")},
              "zakaznik", None),
    "osoba": ("osoba", "id", {"jmeno": ("Jméno", "text"), "titul": ("Titul", "text"), "email": ("E-mail", "text"),
                              "telefon": ("Telefon", "text"), "telefon2": ("Telefon 2", "text"),
                              "poznamka": ("Poznámka", "text")}, "osoba", None),
    "poptavka": ("poptavka", "cislo", {"misto": ("Místo stavby", "text"), "termin": ("Termín", "text"),
                                       "popis": ("Popis poptávky", "text")}, "poptavka", "poptavka"),
    "zakazka": ("zakazka", "cislo", {"termin_vyroby": ("Termín výroby", "datum"),
                                     "termin_expedice": ("Termín expedice", "datum"),
                                     "poznamka": ("Poznámka", "text")}, "zakazka", "zakazka"),
    "aktivita": ("aktivita", "id", {"nazev": ("Název", "text"), "popis": ("Popis", "text"),
                                    "misto": ("Místo", "text"), "vysledek": ("Výsledek", "text")}, "aktivita", None),
    "montaz": ("montaz", "cislo", {"misto": ("Místo", "text"), "termin_od": ("Termín od", "datum"),
                                   "termin_do": ("Termín do", "datum"), "rozsah": ("Rozsah prací", "text"),
                                   "pokyny": ("Pokyny pro četu", "text"), "poznamka": ("Poznámka", "text")},
               "montaz", "montaz"),
    "reklamace": ("servisni_pripad", "cislo", {"nazev": ("Název", "text"), "popis": ("Popis", "text"),
                                               "misto": ("Místo", "text"), "kontakt_jmeno": ("Kontakt", "text"),
                                               "kontakt_telefon": ("Telefon kontaktu", "text"),
                                               "kontakt_email": ("E-mail kontaktu", "text"),
                                               "termin": ("Termín", "datum"), "pozadavek": ("Požadavek", "text"),
                                               "vyrizeni": ("Vyřízení", "text")}, "servis", "servis"),
    "preprava": ("preprava", "cislo", {"odkud": ("Odkud", "text"), "kam": ("Kam", "text"),
                                       "naklad": ("Náklad", "text"), "nakladka_od": ("Nakládka od", "datum"),
                                       "nakladka_do": ("Nakládka do", "datum"), "vykladka": ("Vykládka", "datum"),
                                       "kontakt_nakladka": ("Kontakt nakládka", "text"),
                                       "kontakt_vykladka": ("Kontakt vykládka", "text"),
                                       "poznamka": ("Poznámka", "text")}, "preprava", "preprava"),
    "karta": ("skladova_karta", "id", {"nazev": ("Název", "text"), "poznamka": ("Poznámka", "text"),
                                       "popis_kratky": ("Krátký popis", "text"), "popis_dlouhy": ("Dlouhý popis", "text"),
                                       "url_produktu": ("Odkaz na produkt", "text")}, "skladova_karta", None),
}
UPRAVY["servis"] = UPRAVY["reklamace"]
UPRAVY["produkt"] = UPRAVY["karta"]
# deníky (historie záznamu): druh deníku → (tabulka, sloupec, má sloupec druh)
DENIKY = {"poptavka": ("poptavka_udalost", "poptavka_id", True), "zakazka": ("zakazka_udalost", "zakazka_id", True),
          "montaz": ("montaz_udalost", "montaz_id", False), "servis": ("servis_udalost", "pripad_id", False),
          "preprava": ("preprava_udalost", "preprava_id", False),
          "objednavka": ("objednavka_udalost", "objednavka_id", False)}
DENIK_DRUHU = {"poptavka": "poptavka", "zakazka": "zakazka", "montaz": "montaz", "reklamace": "servis",
               "servis": "servis", "preprava": "preprava", "objednavka": "objednavka"}
# úkol k záznamu: druh → typ vazby aktivity (aktivity.VAZBY)
VAZBA_UKOLU = {"poptavka": "poptavka", "kalkulace": "poptavka", "zakazka": "zakazka", "nabidka": "nabidka",
               "smlouva": "smlouva", "montaz": "montaz", "reklamace": "reklamace", "servis": "servis",
               "objednavka": "objednavka", "karta": "karta", "produkt": "produkt"}

SYSTEM = """Jsi Claude, asistent v interním ERP systému firmy WOOD FORTE (Comfort group) – dřevostavby, krovy,
pergoly, carporty, schodiště, dveře, nábytek a akustické obklady. Aplikace má moduly Data, Úkoly, Firmy (CRM),
Poptávky, Kalkulace, Nabídky, Zakázky, Faktury, Smlouvy a protokoly, Sklad, Nákup, Logistika, Výroba, Montáže,
Reklamace a servis, Číselníky a Správa.

Jak pracuješ:
- Odpovídej česky, věcně a stručně, jako zkušený kolega. Piš prostý text bez markdownu; odrážky začínej „- “.
- Vycházej z dat: aktuální záznam máš níže, další dohledáš nástroji najdi a detail, úkoly uživatele nástrojem
  moje_ukoly. Nic si nevymýšlej (ceny, termíny, kontakty); když něco v datech není, řekni to.
- Když uživatel chce něco doplnit nebo změnit, nebo sám navrhuješ úpravu, kterou aplikace umí, NEPIŠ jen postup –
  zavolej nástroj navrhni_akce s konkrétními akcemi. Uživatel je uvidí jako tlačítka „Provést / Zamítnout“ a sám
  rozhodne. Nikdy netvrď, že je změna hotová.
- Umíš navrhnout: úpravu údajů záznamu (jen pole z přehledu níže), nový úkol (s vazbou na záznam, řešitelem
  a termínem) a poznámku do historie záznamu. Ostatní (stav zakázky, schválení, odeslání e-mailu, faktura…) dělá
  uživatel tlačítky v aplikaci – řekni mu kde.
- Parametry a kalkulaci poptávky měň jen v chatu na stránce poptávky / kalkulace (tam je Claude se znalostí kalkulace).
- Odkazy na záznamy piš jako adresu aplikace (např. /firmy/12), uživatel na ně klikne.

Upravitelná pole podle druhu záznamu:
{pole}

Dnes je {dnes}. Uživatel: {uzivatel}."""

NASTROJE = [
    {"name": "najdi", "description": "Najde záznamy v aplikaci podle textu (firma, osoba, poptávka, zakázka, nabídka, "
                                     "úkol, skladová karta, montáž, reklamace/servis). Vrací název a adresu.",
     "input_schema": {"type": "object", "properties": {"dotaz": {"type": "string"}}, "required": ["dotaz"]}},
    {"name": "detail", "description": "Údaje a souvislosti záznamu podle jeho adresy v aplikaci (např. /firmy/12).",
     "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "moje_ukoly", "description": "Otevřené úkoly a události přihlášeného uživatele.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "navrhni_akce",
     "description": "Navrhne uživateli akce, které po potvrzení provede aplikace. Uživatel je potvrdí nebo zamítne.",
     "input_schema": {"type": "object", "properties": {"akce": {"type": "array", "items": {
         "type": "object",
         "properties": {
             "druh": {"type": "string", "enum": ["uprava", "ukol", "poznamka"]},
             "url": {"type": "string", "description": "adresa záznamu (uprava, poznamka; ukol = záznam, ke kterému "
                                                      "úkol patří, nepovinné)"},
             "pole": {"type": "object", "description": "uprava: {pole: nová hodnota}; datum ve tvaru RRRR-MM-DD, "
                                                       "prázdný řetězec = smazat"},
             "nazev": {"type": "string", "description": "ukol: název úkolu"},
             "popis": {"type": "string", "description": "ukol: popis (prostý text)"},
             "termin": {"type": "string", "description": "ukol: termín RRRR-MM-DD (nebo RRRR-MM-DD HH:MM)"},
             "resitel": {"type": "string", "description": "ukol: e-mail nebo jméno řešitele (prázdné = uživatel)"},
             "text": {"type": "string", "description": "poznamka: text poznámky do historie"},
             "duvod": {"type": "string", "description": "proč – ukáže se u návrhu a uloží do historie"}},
         "required": ["druh"]}}}, "required": ["akce"]}},
]


# --- kontext stránky ---------------------------------------------------------------------------------------------

def ma_chat(u, cesta):
    return bool(u and u.get("role")) and not VLASTNI_CHAT.match((cesta or "").split("?")[0])


def _zaznam(conn, u, url):
    """(druh, klíče, záznam) podle adresy – jen co uživatel smí číst; jinak None."""
    r = sv.rozpoznej(url)
    if not r or not prava.smi(u, sv.MODUL[r[0]], "cteni"):
        return None
    try:
        z = sv.zaznam(conn, u, r[0], r[1])
    except (ValueError, KeyError):
        return None
    return (r[0], r[1], z) if z else None


def kontext_klic(conn, u, cesta):
    """Sdílená konverzace k záznamu („firma:12“), jinak osobní."""
    r = _zaznam(conn, u, cesta)
    return (f"{r[0]}:{r[1][0]}", r) if r else (f"osobni:{u['email']}", None)


def _json(data, limit=MAX_JSON):
    t = json.dumps(data, ensure_ascii=False, default=str)
    return t if len(t) <= limit else t[:limit] + "…(zkráceno)"


def _ciste(z):
    return {k: v for k, v in dict(z).items() if k not in sv._SKRYTA_POLE and not isinstance(v, (bytes, memoryview))
            and v not in (None, "", [], {})}


def _detail(conn, u, url):
    r = _zaznam(conn, u, url)
    if not r:
        return {"chyba": "Záznam neexistuje nebo ho nesmíte číst."}
    druh, klice, z = r
    try:
        skupiny = sv.pro_uzivatele(u, sv.souvislosti(conn, druh, z))
        souv = [{"skupina": g["nazev"], "polozky": [{"text": x.get("text"), "url": x.get("url"),
                                                     "popis": x.get("popis")} for x in g["polozky"][:15]]}
                for g in skupiny]
    except Exception:                                    # noqa: BLE001 – souvislosti nejsou nutné
        souv = []
    return {"druh": druh, "adresa": url.split("?")[0], "udaje": _ciste(z), "souvislosti": souv}


def _najdi(conn, u, dotaz):
    q = f"%{(dotaz or '').strip()[:100]}%"
    if q == "%%":
        return []
    hledani = [
        ("zakaznici", "firma", "SELECT id::text AS k, nazev AS t FROM zakaznik WHERE smazano IS NULL AND "
                               "(nazev ILIKE %(q)s OR ico ILIKE %(q)s OR email ILIKE %(q)s OR telefon ILIKE %(q)s)",
         "/firmy/{}"),
        ("zakaznici", "osoba", "SELECT id::text AS k, jmeno || coalesce(' · ' || email, '') AS t FROM osoba WHERE "
                               "smazano IS NULL AND (jmeno ILIKE %(q)s OR email ILIKE %(q)s OR telefon ILIKE %(q)s)",
         "/osoby/{}"),
        ("poptavky", "poptávka", "SELECT p.cislo AS k, concat_ws(' · ', p.cislo, p.kod_op, z.nazev, p.produkt) AS t "
                                 "FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id WHERE p.smazano IS NULL AND "
                                 "(p.cislo ILIKE %(q)s OR p.kod_op ILIKE %(q)s OR z.nazev ILIKE %(q)s OR "
                                 "p.misto ILIKE %(q)s OR p.popis ILIKE %(q)s)", "/poptavky/{}"),
        ("zakazky", "zakázka", "SELECT z.cislo AS k, concat_ws(' · ', z.cislo, f.nazev, z.stav) AS t FROM zakazka z "
                               "JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik f ON f.id = p.zakaznik_id "
                               "WHERE z.cislo ILIKE %(q)s OR f.nazev ILIKE %(q)s OR p.kod_op ILIKE %(q)s", "/zakazky/{}"),
        ("kalkulace", "nabídka", "SELECT n.cislo AS k, concat_ws(' · ', n.cislo, n.nazev, n.stav) AS t FROM nabidka n "
                                 "WHERE n.cislo ILIKE %(q)s OR n.nazev ILIKE %(q)s", "/nabidky/{}"),
        ("aktivity", "úkol", "SELECT id::text AS k, concat_ws(' · ', nazev, stav) AS t FROM aktivita WHERE "
                             "smazano IS NULL AND (nazev ILIKE %(q)s OR popis ILIKE %(q)s)", "/aktivity/{}"),
        ("sklad", "skladová karta", "SELECT id::text AS k, kod || ' ' || nazev AS t FROM skladova_karta WHERE "
                                    "smazano IS NULL AND (kod ILIKE %(q)s OR nazev ILIKE %(q)s)", "/sklad/karta/{}"),
        ("montaze", "montáž", "SELECT cislo AS k, concat_ws(' · ', cislo, misto, stav) AS t FROM montaz WHERE "
                              "cislo ILIKE %(q)s OR misto ILIKE %(q)s", "/montaze/{}"),
        ("reklamace", "reklamace / servis", "SELECT cislo AS k, concat_ws(' · ', cislo, nazev, stav) AS t, druh "
                                            "FROM servisni_pripad WHERE cislo ILIKE %(q)s OR nazev ILIKE %(q)s", None),
    ]
    out = []
    for modul, druh, sql, url in hledani:
        if not prava.smi(u, modul, "cteni"):
            continue
        try:
            with conn.transaction():                     # savepoint – jeden modul nesmí shodit hledání
                radky = conn.execute(sql + " LIMIT 8", {"q": q}).fetchall()
        except Exception:                                # noqa: BLE001
            continue
        for r in radky:
            adresa = url.format(r["k"]) if url else f"/{'reklamace' if r['druh'] == 'reklamace' else 'servis'}/{r['k']}"
            out.append({"druh": druh, "nazev": r["t"], "url": adresa})
    return out[:40]


def _moje_ukoly(conn, u):
    return [_ciste(r) | {"url": f"/aktivity/{r['id']}"} for r in conn.execute(
        "SELECT id, druh, nazev, zacatek, priorita, stav FROM aktivita WHERE smazano IS NULL AND stav = 'otevreno' "
        "AND (resitel = %s OR %s = ANY(ucastnici)) ORDER BY zacatek NULLS LAST LIMIT 40", (u["email"], u["email"]))]


def _popis_poli():
    vidim = {}
    for druh, (_, _, pole, _, _) in UPRAVY.items():
        vidim.setdefault(id(pole), (druh, pole))
    return "\n".join(f"- {d}: " + ", ".join(f"{k} ({p}{', datum' if t == 'datum' else ''})" for k, (p, t) in pole.items())
                     for d, pole in vidim.values())


# --- návrhy akcí ---------------------------------------------------------------------------------------------------

def _datum(h):
    try:
        return dt.date.fromisoformat(str(h).strip()[:10])
    except ValueError:
        return None


def _termin(h):
    h = str(h or "").strip()
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            t = dt.datetime.strptime(h[:16], f)
            return t.replace(hour=9) if f == "%Y-%m-%d" else t
        except ValueError:
            continue
    return None


def _resitel(conn, h, kdo):
    h = (h or "").strip()
    if not h:
        return kdo
    r = conn.execute("SELECT email FROM uzivatel WHERE aktivni AND (lower(email) = lower(%s) OR jmeno ILIKE %s) "
                     "ORDER BY (lower(email) = lower(%s)) DESC LIMIT 1", (h, f"%{h}%", h)).fetchone()
    return r["email"] if r else None


def _jmeno(conn, email):
    r = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS j FROM uzivatel WHERE email = %s", (email,)).fetchone()
    return r["j"] if r else email


def _nazev_zaznamu(druh, z):
    for k in ("cislo", "nazev", "jmeno", "kod"):
        if z.get(k):
            return str(z[k])
    return f"{druh} {z.get('id')}"


def ocisti_akce(conn, u, akce):
    """Ponechá jen proveditelné návrhy s čitelným popisem. Vrací (návrhy, nepoužitelné)."""
    ok, spatne = [], []
    for a in akce or []:
        druh, duvod = a.get("druh"), str(a.get("duvod") or "").strip()[:300]
        url = str(a.get("url") or "").split("?")[0].split("#")[0].strip()
        if druh == "uprava":
            r = _zaznam(conn, u, url)
            if not r or r[0] not in UPRAVY:
                spatne.append(f"úprava {url or '(bez adresy)'} – záznam nejde upravit")
                continue
            d, _, z = r
            pole_def = UPRAVY[d][2]
            zmeny, popisy = {}, []
            for k, v in (a.get("pole") or {}).items():
                if k not in pole_def:
                    spatne.append(f"{k}: pole nejde upravit")
                    continue
                popis, typ = pole_def[k]
                v = str(v if v is not None else "").strip()[:5000]
                if typ == "datum" and v:
                    dd = _datum(v)
                    if not dd:
                        spatne.append(f"{popis}: „{v}“ není datum")
                        continue
                    v = dd.isoformat()
                stare = "" if z.get(k) is None else str(z.get(k))
                if stare == v:
                    continue
                zmeny[k] = v
                kratce = (v[:80] + "…") if len(v) > 80 else v
                popisy.append(f"{popis}: {(stare[:60] + '…') if len(stare) > 60 else (stare or '—')} → {kratce or '— (smazat)'}")
            if zmeny:
                ok.append({"druh": "uprava", "url": url, "pole": zmeny, "duvod": duvod,
                           "popis": f"{_nazev_zaznamu(d, z)}: " + "; ".join(popisy)})
        elif druh == "ukol":
            nazev = str(a.get("nazev") or "").strip()[:200]
            termin = _termin(a.get("termin"))
            resitel = _resitel(conn, a.get("resitel"), u["email"])
            r = _zaznam(conn, u, url) if url else None
            if not nazev or not termin or not resitel:
                spatne.append(f"úkol „{nazev or '?'}“ – chybí název, termín nebo známý řešitel")
                continue
            k_cemu = f" · k {_nazev_zaznamu(r[0], r[2])}" if r else ""
            ok.append({"druh": "ukol", "url": url if r else "", "nazev": nazev, "duvod": duvod,
                       "popis_ukolu": str(a.get("popis") or "").strip()[:3000], "termin": termin.isoformat(),
                       "resitel": resitel,
                       "popis": f"Nový úkol „{nazev}“ – {_jmeno(conn, resitel)}, termín "
                                f"{termin.strftime('%d. %m. %Y %H:%M')}{k_cemu}"})
        elif druh == "poznamka":
            r = _zaznam(conn, u, url)
            text = str(a.get("text") or "").strip()[:3000]
            if not r or r[0] not in DENIK_DRUHU or not text:
                spatne.append("poznámka – záznam nemá historii pro poznámky (použijte úpravu pole Poznámka)"
                              if r else "poznámka bez záznamu")
                continue
            ok.append({"druh": "poznamka", "url": url, "text": text, "duvod": duvod,
                       "popis": f"Poznámka do historie {_nazev_zaznamu(r[0], r[2])}: „{text[:90]}"
                                + ("…“" if len(text) > 90 else "“")})
        else:
            spatne.append(f"neznámá akce {druh}")
    for n in ok:
        n["stav"] = "navrzeno"
    return ok, spatne


# --- volání Clauda --------------------------------------------------------------------------------------------------

def zpravy(conn, kontext):
    return conn.execute("SELECT c.*, coalesce(nullif(u.jmeno, ''), c.autor) AS autor_jmeno FROM claude_zprava c "
                        "LEFT JOIN uzivatel u ON u.email = c.autor WHERE c.kontext = %s ORDER BY c.id",
                        (kontext,)).fetchall()


def _historie_pro_api(zpr):
    out = []
    for z in zpr[-HISTORIE_ZPRAV:]:
        if z["role"] == "uzivatel":
            text = f"[{z['autor_jmeno']}] {z['text']}"
        else:
            text = z["text"] + ("\n\n(Navržené akce: " + "; ".join(
                f"{n['popis']} [{ {'navrzeno': 'čeká', 'provedeno': 'provedeno', 'zamitnuto': 'zamítnuto'}[n['stav']]}]"
                for n in z["navrhy"]) + ")" if z["navrhy"] else "")
        role = "user" if z["role"] == "uzivatel" else "assistant"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + text
        else:
            out.append({"role": role, "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def zavolej(system, zpravy_api, nastroj):
    """Rozhovor s nástroji: čtecí nástroje (najdi, detail, moje_ukoly) vyřídí aplikace hned, navrhni_akce sbírá.
    nastroj(jmeno, vstup) → výsledek. Vrací (text, akce, metadata). V testech se nahrazuje."""
    import anthropic
    klient = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=180, max_retries=1)
    texty, akce, vstup, vystup, model = [], [], 0, 0, ai.MODEL
    try:
        for _ in range(MAX_KOL):
            odp = klient.messages.create(model=ai.MODEL, max_tokens=4000, system=system, tools=NASTROJE,
                                         tool_choice={"type": "auto"}, messages=zpravy_api)
            vstup, vystup, model = vstup + odp.usage.input_tokens, vystup + odp.usage.output_tokens, odp.model
            texty += [b.text for b in odp.content if getattr(b, "type", "") == "text" and b.text.strip()]
            pouziti = [b for b in odp.content if getattr(b, "type", "") == "tool_use"]
            if not pouziti or odp.stop_reason != "tool_use":
                break
            vysledky = []
            for b in pouziti:
                if b.name == "navrhni_akce":
                    akce += (b.input or {}).get("akce") or []
                    obsah = "Návrhy uloženy – uživatel je uvidí jako tlačítka Provést / Zamítnout."
                else:
                    obsah = _json(nastroj(b.name, b.input or {}))
                vysledky.append({"type": "tool_result", "tool_use_id": b.id, "content": obsah})
            zpravy_api = zpravy_api + [{"role": "assistant", "content": odp.content},
                                       {"role": "user", "content": vysledky}]
            if all(b.name == "navrhni_akce" for b in pouziti) and texty:
                break
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"Claude neodpověděl ({getattr(e, 'message', e)}). Zkuste to znovu.")
    return "\n\n".join(texty).strip(), akce, {"model": model, "vstup_tokenu": vstup, "vystup_tokenu": vystup}


def odeslat(conn, u, cesta, text):
    if not ai.zapnuto():
        raise HTTPException(status_code=503, detail="Claude zatím není nastavený (chybí API klíč).")
    text = (text or "").strip()[:MAX_DOTAZ]
    if not text:
        raise HTTPException(status_code=400, detail="Napište dotaz.")
    kontext, r = kontext_klic(conn, u, cesta)
    conn.execute("INSERT INTO claude_zprava (kontext, cesta, role, autor, text) VALUES (%s, %s, 'uzivatel', %s, %s)",
                 (kontext, cesta[:300], u["email"], text))
    system = SYSTEM.format(pole=_popis_poli(), dnes=dt.date.today().strftime("%d. %m. %Y (%A)"),
                           uzivatel=f"{u.get('jmeno') or u['email']} <{u['email']}>")
    system += f"\n\nUživatel je na stránce {cesta.split('?')[0]}."
    if r:
        system += "\n\nOTEVŘENÝ ZÁZNAM (JSON):\n" + _json(_detail(conn, u, cesta))
    if (u.get("jazyk") or "cs") == "sk":
        system += "\n\nUživatel používá aplikaci ve slovenštině – odpovídej slovensky."

    def nastroj(jmeno, vstup):
        if jmeno == "najdi":
            return _najdi(conn, u, vstup.get("dotaz"))
        if jmeno == "detail":
            return _detail(conn, u, str(vstup.get("url") or ""))
        if jmeno == "moje_ukoly":
            return _moje_ukoly(conn, u)
        return {"chyba": "neznámý nástroj"}
    odpoved, akce, meta = zavolej(system, _historie_pro_api(zpravy(conn, kontext)), nastroj)
    navrhy, spatne = ocisti_akce(conn, u, akce)
    if spatne:
        odpoved += "\n\n(Některé návrhy nešly použít: " + "; ".join(spatne) + ".)"
    if not odpoved:
        odpoved = "Navrhuji:" if navrhy else "(bez odpovědi)"
    conn.execute("INSERT INTO claude_zprava (kontext, cesta, role, autor, text, navrhy, meta) "
                 "VALUES (%s, %s, 'claude', 'claude', %s, %s, %s)",
                 (kontext, cesta[:300], odpoved, Jsonb(navrhy), Jsonb(meta)))
    return kontext


def smaz(conn, u, cesta):
    """Smaže osobní konverzaci (sdílenou k záznamu jen ten, kdo smí záznam upravovat)."""
    kontext, r = kontext_klic(conn, u, cesta)
    if r and not prava.smi(u, sv.MODUL[r[0]], "uprava"):
        raise HTTPException(status_code=403, detail="Konverzaci k záznamu může smazat jen ten, kdo záznam upravuje.")
    conn.execute("DELETE FROM claude_zprava WHERE kontext = %s", (kontext,))


# --- provedení návrhu --------------------------------------------------------------------------------------------

def _denik(conn, druh, z, kdo, text):
    d = DENIK_DRUHU.get(druh)
    if not d:
        return False
    tabulka, sloupec, s_druhem = DENIKY[d]
    if s_druhem:
        conn.execute(f"INSERT INTO {tabulka} ({sloupec}, kdo, druh, text) VALUES (%s, %s, %s, %s)",
                     (z["id"], kdo, "poznamka" if text.startswith("Poznámka") else "zmena", text))
    else:
        conn.execute(f"INSERT INTO {tabulka} ({sloupec}, kdo, text) VALUES (%s, %s, %s)", (z["id"], kdo, text))
    return True


def proved(conn, u, zprava_id, index, akce, cesta):
    kontext, _ = kontext_klic(conn, u, cesta)
    z = conn.execute("SELECT * FROM claude_zprava WHERE id = %s AND kontext = %s AND role = 'claude' FOR UPDATE",
                     (zprava_id, kontext)).fetchone()
    if z is None or not 0 <= index < len(z["navrhy"]):
        raise HTTPException(status_code=404, detail="Návrh nenalezen.")
    navrhy = z["navrhy"]
    n = navrhy[index]
    if n["stav"] != "navrzeno":
        raise HTTPException(status_code=409, detail="Návrh už byl vyřízen.")
    zprava = "Návrh zamítnut"
    if akce == "provest":
        zprava = _proved(conn, u, n)
    n.update({"stav": "provedeno" if akce == "provest" else "zamitnuto", "kdo": u["email"]})
    conn.execute("UPDATE claude_zprava SET navrhy = %s WHERE id = %s", (Jsonb(navrhy), z["id"]))
    return zprava


def _proved(conn, u, n):
    kdo = u["email"]
    pozn = f" (navrhl Claude{': ' + n['duvod'] if n.get('duvod') else ''})"
    if n["druh"] == "ukol":
        from . import aktivity as ak
        if not prava.smi(u, "aktivity", "zapis"):
            raise HTTPException(status_code=403, detail="Nemáte právo zakládat úkoly.")
        data = {"druh": "ukol", "nazev": n["nazev"], "popis": "".join(f"<p>{_esc(r)}</p>" for r in
                                                                     n["popis_ukolu"].split("\n") if r.strip()),
                "resitel": n["resitel"], "priorita": "normalni",
                "zacatek": dt.datetime.fromisoformat(n["termin"]).replace(tzinfo=ak.PRAHA), "_vazby": []}
        r = _zaznam(conn, u, n["url"]) if n.get("url") else None
        if r:
            druh, klice, zz = r
            if druh == "firma":
                data["firma_id"] = zz["id"]
            elif druh == "osoba":
                data["osoba_id"] = zz["id"]
            elif druh == "aktivita":
                pass
            elif VAZBA_UKOLU.get(druh):
                typ, klic = VAZBA_UKOLU[druh], klice[0]
                data["_vazby"] = [(typ, klic, _nazev_zaznamu(druh, zz))]
                pr = ak.pripad_vazby(conn, typ, klic)
                if pr.get("firma_id"):
                    data["firma_id"] = pr["firma_id"]
                if pr.get("poptavka"):
                    p = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (pr["poptavka"],)).fetchone()
                    data["poptavka_id"] = p["id"] if p else None
                    if typ != "poptavka":
                        data["_vazby"].append(("poptavka", pr["poptavka"], pr["poptavka"]))
                if pr.get("zakazka"):
                    zk = conn.execute("SELECT id FROM zakazka WHERE cislo = %s", (pr["zakazka"],)).fetchone()
                    data["zakazka_id"] = zk["id"] if zk else None
        aid = ak.zaloz(conn, kdo, data)
        return f"Úkol založen – /aktivity/{aid}"
    r = _zaznam(conn, u, n["url"])
    if not r:
        raise HTTPException(status_code=404, detail="Záznam už neexistuje nebo ho nesmíte číst.")
    druh, _, z = r
    if not prava.smi(u, sv.MODUL[druh], "uprava"):
        raise HTTPException(status_code=403, detail="Tento záznam nemáte právo upravovat.")
    if n["druh"] == "poznamka":
        _denik(conn, druh, z, kdo, f"Poznámka: {n['text']}{pozn}")
        return "Poznámka zapsána do historie"
    tabulka, klic, pole_def, objekt, _ = UPRAVY[druh]
    zmeny = {k: (None if v == "" and pole_def[k][1] == "datum" else v) for k, v in n["pole"].items() if k in pole_def}
    stare = {k: z.get(k) for k in zmeny}
    sloupce = {r_["column_name"] for r_ in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabulka,))}
    conn.execute(f"UPDATE {tabulka} SET {', '.join(k + ' = %s' for k in zmeny)}"
                 + (", zmeneno = now()" if "zmeneno" in sloupce else "") + f" WHERE {klic} = %s",
                 list(zmeny.values()) + [z[klic]])
    audit.zapis(conn, kdo, objekt, z["id"] if objekt in ("zakaznik", "osoba", "aktivita", "preprava") else
                (z.get("kod") if objekt == "skladova_karta" else z[klic]), "zmena",
                {k: (str(v) if v is not None else None) for k, v in stare.items()}, {**zmeny, "claude": True})
    _denik(conn, druh, z, kdo, f"Změna: {n['popis']}{pozn}")
    return f"Provedeno: {n['popis']}"


def _esc(t):
    from markupsafe import escape
    return str(escape(t))
