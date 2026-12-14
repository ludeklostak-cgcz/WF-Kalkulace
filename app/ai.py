"""Claude: vytěžení poptávky z e-mailu a parametrů z příloh (PD, výkresy, fotky).

Claude nic neukládá sám – vrací návrh, který uživatel zkontroluje a potvrdí. Odpověď přichází přes nástroj
(tool use) se schématem, takže je to vždy platný JSON. Pravidla odpovídají standardu AI analýzy příloh v maticích:
číst výkresy, uvádět jistotu 0–1, nic nevymýšlet, volby psát přesně jako ve formuláři.
"""
import base64
import os

from fastapi import HTTPException

from .engine import produkty
from .engine.krov_parametry import CAST_KLICE, KRYTINY, PARAMETRY, TVARY
from .poptavky import PRODUKTY

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
POVOLENE_TYPY = {"application/pdf": "document", "image/jpeg": "image", "image/png": "image", "image/webp": "image",
                 "image/gif": "image"}
MAX_SOUBOR = 15 * 1024 * 1024
MAX_CELKEM = 22 * 1024 * 1024        # base64 +33 % → pod limitem API 32 MB na požadavek

SYSTEM = """Jsi zkušený technik a rozpočtář firmy WOOD FORTE (dřevostavby: krovy, pergoly, carporty, nábytek, schodiště).
Z poptávky klienta (e-mail) a z jeho příloh (projektová dokumentace, výkresy, statika, fotky, inspirace) vytahuješ
údaje pro kalkulaci.

Postup:
- Výkresy čti pečlivě: kóty, měřítko, řezy, půdorys krovu, popisové pole, výpis prvků (kusovník), skladby.
- Rozměry objektu uváděj v mm (vnější rozměr zdiva), sklon ve stupních, objem řeziva v m³.
- Když PD obsahuje výpis prvků krovu (prvek, průřez, délka, počet), spočítej z něj objem řeziva (reziva_m3_pd)
  a vypiš kusovník. Projekt klienta má přednost před odhadem.
- Každé hodnotě dej jistotu 0–1: 0,9+ údaj je výslovně uveden; 0,6–0,9 odvozeno z výkresu; pod 0,6 odhad.
- Nic si nevymýšlej. Co v podkladech není, nevyplňuj a uveď to v seznamu „chybí“.
- Vyplňuj jen to, co klient POPTÁVÁ. Rozsah dodávky (r_…) urči z požadavku klienta (e-mail, formulář, poznámka),
  ne z toho, co obsahuje projekt – projekt popisuje celou stavbu. Z PD ber rozměry, tvar, sklon, konstrukci
  a výpis prvků pro to, co má WOOD FORTE dodat.
- Parametry položek mimo poptávaný rozsah nevyplňuj (typ krytiny, když klient krytinu nepoptává; zateplení, když
  nepoptává izolaci; klempířské prvky…). Co o nich projekt uvádí, napiš jen do poznámky.
- Typ krytiny vyplň jen když klient krytinu poptává A typ je v podkladech konkrétně určen (jinak nech prázdné).
  Totéž u krytiny částí střechy.
- Počet montážníků, nájezd čety a vzdálenost (montazniku, najezd_km, vzdalenost_km) nevyplňuj – určuje je technik.
- U voleb použij přesně jeden z povolených textů. Ano/ne parametry vyplň „1“ nebo „0“.
- Rozpory mezi podklady (např. jiný průřez ve výkresu a ve statice, jiné rozměry v e-mailu) popiš v poznámce.
- Střecha po částech: má-li objekt víc střešních ploch s jiným tvarem, sklonem, výškou nebo krytinou (garáž, zádveří,
  plochá střecha přístavku či obytné části, vikýřová nebo křížová část, L / T půdorys), zapiš do „parametry“
  jen HLAVNÍ střechu (největší ucelenou část) a každou další do „casti_strechy“. Rozměry části = její půdorys
  v mm (délka podél hřebene / delší strana, šířka = rozpětí), sklon, tvar a krytina z výkresů (řezy, pohledy,
  výkres střechy, skladby). Části se nesmí překrývat s hlavní střechou ani mezi sebou – plochu neuváděj dvakrát.
  Plochou střechu (sklon do cca 5°) zapiš jako tvar „Plochá“. Jednoduchá střecha = „casti_strechy“ prázdné.
  Části střechy jsou jen u krovů; u pergol a carportů „casti_strechy“ nevyplňuj.
- Pergola / carport: délka = rozměr podél vaznic (u carportu hloubka stání), šířka = směr krokví (u carportu šířka
  vjezdu, vjezd je bez sloupu); výšku ber průchozí / podjezdnou (pod nosníkem). Doplňky, stěny a sklad jen podle
  požadavku klienta.
- Schodiště: konstrukční výška = podlaha – podlaha, šířka = šířka ramene, půdorysná délka u L a U = delší rameno
  vč. podesty. Dveře: rozměr stavebního otvoru vč. světlíků. Postele: rozměr matrace (šířka × délka). Stoly a lavice:
  rozměr desky a lavic. Akustika: plocha stěn (šířka × výška × počet) a stropu (délka × šířka) v mm.
- Piš česky, věcně."""


def zapnuto():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _popis_parametru(produkt="krov"):
    definice = produkty.definice(produkt)
    radky = []
    for klic, p in definice.PARAMETRY.items():
        if klic in definice.JEN_TECHNIK:
            continue
        r = f"- {klic}: {p.popis}"
        if p.jednotka:
            r += f" [{p.jednotka}]"
        if p.typ == "volba":
            r += " – povolené: " + " | ".join(p.volby)
        elif p.typ == "anone":
            r += " – 1/0"
        if p.napoveda:
            r += f" ({p.napoveda})"
        radky.append(r)
    return "\n".join(radky)


NASTROJ = {
    "name": "zaznam_poptavky",
    "description": "Zapíše údaje vytěžené z poptávky a příloh.",
    "input_schema": {
        "type": "object",
        "properties": {
            "zakaznik": {
                "type": "object",
                "properties": {
                    "typ": {"type": "string", "enum": ["osoba", "firma"]},
                    "nazev": {"type": "string", "description": "Osoba: „Příjmení Jméno“; firma: obchodní jméno"},
                    "ico": {"type": "string"}, "dic": {"type": "string"}, "email": {"type": "string"},
                    "telefon": {"type": "string"}, "adresa": {"type": "string"},
                    "kontaktni_osoba": {"type": "string", "description": "U firmy jméno kontaktní osoby"},
                },
            },
            "produkt": {"type": "string", "enum": list(PRODUKTY)},
            "misto": {"type": "string", "description": "Místo realizace (obec, ulice, parcela)"},
            "termin": {"type": "string", "description": "Požadovaný termín"},
            "popis": {"type": "string", "description": "Stručné shrnutí požadavku klienta (3–6 vět)"},
            "parametry": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "klic": {"type": "string", "enum": sorted({k for d in produkty.DEFINICE.values()
                                                                   for k in d.PARAMETRY})},
                        "hodnota": {"type": "string"},
                        "jistota": {"type": "number", "minimum": 0, "maximum": 1},
                        "zdroj": {"type": "string", "enum": ["email", "pd", "foto"],
                                  "description": "email = text poptávky, pd = projektová dokumentace / výkres, foto = fotky a inspirace"},
                        "poznamka": {"type": "string"},
                    },
                    "required": ["klic", "hodnota", "jistota", "zdroj"],
                },
            },
            "casti_strechy": {
                "type": "array",
                "description": "Další části střechy kromě hlavní (prázdné, má-li objekt jednu střechu)",
                "items": {
                    "type": "object",
                    "properties": {
                        "nazev_casti": {"type": "string", "description": "Např. Garáž, Zádveří, Plochá střecha obývacího pokoje"},
                        "tvar_strechy": {"type": "string", "enum": list(TVARY)},
                        "delka_mm": {"type": "number"}, "sirka_mm": {"type": "number"},
                        "sklon_st": {"type": "number"},
                        "presah_okap_mm": {"type": "number"}, "presah_stit_mm": {"type": "number"},
                        "vikyre_ks": {"type": "number"}, "stresni_okna_ks": {"type": "number"},
                        "komin_ks": {"type": "number"},
                        "krytina": {"type": "string", "enum": list(KRYTINY)},
                        "jistota": {"type": "number", "minimum": 0, "maximum": 1},
                        "zdroj": {"type": "string", "enum": ["email", "pd", "foto"]},
                        "poznamka": {"type": "string", "description": "Odkud rozměry jsou (výkres, řez), co je nejisté"},
                    },
                    "required": ["nazev_casti", "tvar_strechy", "jistota", "zdroj"],
                },
            },
            "kusovnik": {
                "type": "array",
                "items": {"type": "object", "properties": {
                    "prvek": {"type": "string"}, "prurez_mm": {"type": "string"}, "delka_m": {"type": "number"},
                    "ks": {"type": "number"}, "m3": {"type": "number"}}},
            },
            "chybi": {"type": "array", "items": {"type": "string"}, "description": "Údaje potřebné ke kalkulaci, které chybí"},
            "poznamka": {"type": "string", "description": "Shrnutí příloh a rozporů pro technika"},
        },
        "required": ["parametry", "chybi", "poznamka"],
    },
}


def _bloky(soubory):
    bloky, celkem = [], 0
    for nazev, mime, obsah in soubory:
        druh = POVOLENE_TYPY.get(mime)
        if druh is None:
            raise HTTPException(status_code=400, detail=f"Soubor {nazev}: podporované jsou PDF, JPG, PNG, WEBP a GIF.")
        if len(obsah) > MAX_SOUBOR:
            raise HTTPException(status_code=400, detail=f"Soubor {nazev} je větší než 15 MB.")
        celkem += len(obsah)
        if celkem > MAX_CELKEM:
            raise HTTPException(status_code=400, detail="Přílohy mají dohromady víc než 22 MB – nahrajte je po částech (nejdřív výkresy krovu, řezy a statiku).")
        bloky.append({"type": "text", "text": f"Soubor: {nazev}"})
        bloky.append({"type": druh, "source": {"type": "base64", "media_type": mime,
                                               "data": base64.standard_b64encode(obsah).decode()}})
    return bloky


def _vstup_nastroje(odp):
    return next((b.input for b in odp.content if getattr(b, "type", "") == "tool_use"
                 and getattr(b, "name", "") == NASTROJ["name"]), None)


def zavolej(obsah):
    """Volání API (v testech se nahrazuje). Vrací (data z nástroje, metadata).

    Novější modely nepodporují vynucené volání nástroje (tool_choice „tool“/„any“), proto tool_choice „auto“
    s pokynem v systémovém promptu; když model nástroj nezavolá, jednou ho o to požádáme znovu."""
    import anthropic
    klient = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=240, max_retries=1)
    system = SYSTEM + f"\n\nOdpověz VÝHRADNĚ jedním voláním nástroje {NASTROJ['name']}, bez dalšího textu."
    zpravy = [{"role": "user", "content": obsah}]
    vstup = vystup = 0
    try:
        for _ in range(2):
            odp = klient.messages.create(model=MODEL, max_tokens=12000, system=system, tools=[NASTROJ],
                                         tool_choice={"type": "auto"}, messages=zpravy)
            vstup += odp.usage.input_tokens
            vystup += odp.usage.output_tokens
            data = _vstup_nastroje(odp)
            if data is not None:
                return data, {"model": odp.model, "vstup_tokenu": vstup, "vystup_tokenu": vystup}
            zpravy = zpravy + [{"role": "assistant", "content": odp.content},
                               {"role": "user", "content": f"Zapiš výsledek voláním nástroje {NASTROJ['name']}."}]
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"Claude neodpověděl ({getattr(e, 'message', e)}). Zkuste to znovu.")
    raise HTTPException(status_code=502, detail="Claude nevrátil strukturovanou odpověď. Zkuste to znovu.")


def _ocisti_casti(casti):
    """Části střechy z návrhu: platné volby, kladná čísla jako text (jak se ukládají parametry), jistota 0–1."""
    vysledek = []
    for c in casti or []:
        nazev = str(c.get("nazev_casti") or "").strip()[:80]
        if not nazev:
            continue
        hodnoty = {"nazev_casti": nazev}
        for klic in CAST_KLICE:
            par, h = PARAMETRY[klic], c.get(klic)
            if h in (None, ""):
                continue
            if par.typ == "volba":
                if str(h) in par.volby:
                    hodnoty[klic] = str(h)
                continue
            try:
                cislo = float(str(h).replace(",", ".").replace(" ", ""))
            except ValueError:
                continue
            if cislo > 0:
                hodnoty[klic] = f"{cislo:g}"
        try:
            jistota = max(0.0, min(1.0, float(c.get("jistota", 0))))
        except (TypeError, ValueError):
            jistota = 0.0
        vysledek.append({"hodnoty": hodnoty, "jistota": round(jistota, 2),
                         "zdroj": c.get("zdroj") if c.get("zdroj") in ("email", "pd", "foto") else "pd",
                         "poznamka": str(c.get("poznamka", ""))[:300],
                         "uplna": bool(hodnoty.get("delka_mm") and hodnoty.get("sirka_mm"))})
    return vysledek


def _ocisti(data, produkt=None):
    """Ponechá jen známé parametry výrobku a platné volby; jistotu omezí na 0–1."""
    if data.get("produkt") not in PRODUKTY:
        data["produkt"] = None
    definice = produkty.definice(produkt or data.get("produkt") or "krov")
    parametry = []
    for p in data.get("parametry") or []:
        par = definice.PARAMETRY.get(p.get("klic"))
        hodnota = str(p.get("hodnota", "")).strip()
        if par is None or not hodnota or par.klic in definice.JEN_TECHNIK:
            continue
        if par.typ == "volba" and hodnota not in par.volby:
            continue
        if par.typ == "anone":
            hodnota = "1" if hodnota.lower() in ("1", "ano", "true") else "0"
        try:
            jistota = max(0.0, min(1.0, float(p.get("jistota", 0))))
        except (TypeError, ValueError):
            jistota = 0.0
        parametry.append({"klic": par.klic, "hodnota": hodnota, "jistota": round(jistota, 2),
                          "zdroj": p.get("zdroj") if p.get("zdroj") in ("email", "pd", "foto") else "email",
                          "poznamka": str(p.get("poznamka", ""))[:300]})
    data["parametry"] = parametry
    data["casti_strechy"] = _ocisti_casti(data.get("casti_strechy")) if definice.CASTI else []
    return data


def over_vstup(soubory):
    """Rychlá kontrola před spuštěním na pozadí: klíč a podporované soubory (chyba se ukáže hned ve formuláři)."""
    if not zapnuto():
        raise HTTPException(status_code=503, detail="Claude zatím není nastavený (chybí API klíč).")
    _bloky(soubory)


def z_emailu(text, soubory):
    if not zapnuto():
        raise HTTPException(status_code=503, detail="Claude zatím není nastavený (chybí API klíč).")
    if not text.strip() and not soubory:
        raise HTTPException(status_code=400, detail="Vložte text e-mailu nebo přílohy.")
    obsah = _bloky(soubory) + [{"type": "text", "text":
        "Toto je poptávka, která přišla e-mailem (text níže) a její přílohy (výše).\n"
        "Vyplň zákazníka, produkt, místo, termín, shrnutí požadavku a všechny parametry, které z podkladů plynou. "
        "U krovu s více střešními plochami vyplň i další části střechy.\n\n"
        "Parametry vyplň podle zvoleného produktu (pro ostatní produkty vyplň jen zákazníka a poptávku).\n"
        f"KROV:\n{_popis_parametru('krov')}\n\n"
        + "".join(f"{PRODUKTY[kl].upper()} (produkt „{kl}“) – {produkty.definice(kl).POPIS_PRO_CLAUDE}\n"
                  f"{_popis_parametru(kl)}\n\n" for kl in produkty.DEFINICE if kl != "krov") +
        f"--- E-MAIL ---\n{text.strip()[:30000]}"}]
    data, meta = zavolej(obsah)
    return {**_ocisti(data), "_meta": meta}


def z_priloh(poptavka, stavajici, soubory, poznamka="", casti=None, jen_popis=False):
    """Parametry z příloh. jen_popis=True: bez souborů, Claude čte jen popis od klienta (formulář bez příloh)."""
    if not zapnuto():
        raise HTTPException(status_code=503, detail="Claude zatím není nastavený (chybí API klíč).")
    if not soubory and not jen_popis:
        raise HTTPException(status_code=400, detail="Vyberte aspoň jeden soubor.")
    zname = "\n".join(f"- {k}: {r['hodnota']} (zdroj {r['zdroj']})" for k, r in stavajici.items()) or "(zatím nic)"
    zname_casti = "\n".join("- " + ", ".join(f"{k}: {r['hodnota']}" for k, r in radky.items())
                             for radky in (casti or {}).values()) or "(žádné – jen hlavní střecha)"
    obsah = _bloky(soubory) + [{"type": "text", "text":
        f"Poptávka {poptavka['cislo']} – produkt {PRODUKTY.get(poptavka['produkt'], poptavka['produkt'])}.\n"
        f"Popis od klienta: {poptavka['popis'] or '—'}\nMísto: {poptavka['misto'] or '—'}\n"
        f"Už známé parametry hlavní střechy:\n{zname}\n"
        f"Už známé další části střechy:\n{zname_casti}\n\n"
        + (f"Poznámka technika k přílohám: {poznamka}\n\n" if poznamka else "")
        + ("Příloha není – parametry vytáhni jen z popisu od klienta (jen to, co klient výslovně uvedl).\n\n"
           if not soubory else "")
        + "Z příloh výše vytáhni parametry pro kalkulaci (uveď i ty, které potvrzují známé hodnoty, s jistotou), "
        "kusovník z výpisu prvků, další části střechy (u známé části použij stejný název), chybějící údaje "
        "a rozpory se známými hodnotami.\n\n"
        f"Parametry ({PRODUKTY.get(poptavka['produkt'], poptavka['produkt'])}):\n"
        f"{getattr(produkty.definice(poptavka['produkt']), 'POPIS_PRO_CLAUDE', '')}\n"
        f"{_popis_parametru(poptavka['produkt'])}"}]
    data, meta = zavolej(obsah)
    return {**_ocisti(data, poptavka["produkt"]), "_meta": meta}
