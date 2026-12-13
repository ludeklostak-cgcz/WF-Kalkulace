"""Šablony sestav (Luděk 11. 12. 2026): seznam tiskových sestav a exportů, které si administrátor v Nastavení
zapíná / vypíná a upravuje (název, texty záhlaví a zápatí, orientace, barva, logo, formáty). V modulech se aktivní
sestavy nabízejí tlačítkem „Tisk a sestavy“ (makro _sestavy.html → sestavy_menu(kontext, …)).

Sestava je buď „odkaz“ na existující výstup (nabídka, ekonomické zhodnocení, ceník, objednávka, faktura), nebo
„dokument“: generátor vrátí strukturu {titul, podtitul, bloky:[…]} a app/sestavy_render.py ji vykreslí do PDF
nebo Excelu – stejně pro všechny sestavy. Blok: {"typ": "udaje", "nadpis", "radky": [(popis, hodnota)]},
{"typ": "tabulka", "nadpis", "hlavicky", "radky", "soucty": {index: True}, "sirky": [...]},
{"typ": "text", "nadpis", "text"}, {"typ": "obrazek", "data": bytes}.
"""
import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit, prava

PRAHA = ZoneInfo("Europe/Prague")
KONTEXTY = {"kalkulace": "Kalkulace / nabídka", "zakazka": "Zakázka", "zakazky": "Seznam zakázek", "produkt": "Produkt",
            "cenik": "Prodejní ceník", "karta": "Skladová karta", "sklad": "Sklad", "vyroba": "Výroba – fronta",
            "objednavka": "Objednávka materiálu", "faktura": "Faktura", "faktury": "Faktury", "preprava": "Přeprava",
            "prepravy": "Logistika – přepravy"}
BARVY = {"#0f70b7": "modrá Comfort Group", "#12a19b": "tyrkysová", "#1d2733": "grafitová", "#8a5a2b": "dřevo"}


def _kc(v):
    from .formaty import penize
    return f"{penize(v)} Kč" if v is not None else ""


def _d(v):
    return v.strftime("%-d. %-m. %Y") if v else ""


# --- generátory dokumentů ------------------------------------------------------------------------------------

def _zakazkovy_list(conn, u, zid):
    from . import zakazky as zk
    from .poptavky import PRODUKTY
    z = zk.detail(conn, zid)
    if z is None:
        raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    ceny = prava.zvlastni(u, "ceny")
    from . import vyroba as vy
    x = vy.plan_zakazky(vy.planuj(conn), z["id"]) or {"operace": [], "zacatek": None, "konec": None}
    bloky = [{"typ": "udaje", "nadpis": "Zakázka", "radky": [
        ("Zákazník", z["zakaznik"]), ("Výrobek", PRODUKTY.get(z["produkt"], z["produkt"])),
        ("Poptávka / OP", " · ".join(v for v in (z["poptavka_cislo"], z["kod_op"]) if v)),
        ("Místo realizace", z["misto"] or ""), ("Stav", zk.STAVY.get(z["stav"], z["stav"])),
        ("Záloha", f"uhrazena {_d(z['zaloha_uhrazena'])}" if z["zaloha_uhrazena"] else "neuhrazena"),
        ("Termín výroby", _d(z["termin_vyroby"])), ("Termín expedice", _d(z["termin_expedice"])),
        ("Plán výroby", f"{_d(x['zacatek'])} – {_d(x['konec'])}" if x["zacatek"] else "není ve frontě"),
        *([("Cena bez DPH", _kc(z["cena"]))] if ceny else [])]}]
    k = conn.execute("SELECT vysledek FROM kalkulace WHERE id = %s", (z["kalkulace_id"],)).fetchone()
    nab = [r for r in ((k["vysledek"] or {}).get("nabidka") or []) if r.get("zahrnout")]
    if nab:
        bloky.append({"typ": "tabulka", "nadpis": "Rozsah dodávky (podle přijaté nabídky)",
                      "hlavicky": ["Položka", "Množství", "MJ"] + (["Cena bez DPH"] if ceny else []),
                      "radky": [[r.get("nazev") or "", r.get("mnozstvi") or 1, r.get("mj") or ""]
                                + ([Decimal(str(r.get("cena") or 0))] if ceny else []) for r in nab],
                      "soucty": {3: True} if ceny else {}})
    if x["operace"]:
        bloky.append({"typ": "tabulka", "nadpis": "Výrobní operace",
                      "hlavicky": ["Operace", "Zdroj", "Hodin", "Od", "Do", "Hotovo"],
                      "radky": [[vy.OPERACE.get(p["o"]["druh"], p["o"]["druh"]), (p["zdroj"] or {}).get("nazev", ""),
                                 p["o"]["hodiny"], _d(p["od"]), _d(p["do"]), "ano" if p["hotovo"] else ""]
                                for p in x["operace"]], "soucty": {2: True}})
    rez = zk.rezervace(conn, z["id"])
    if rez:
        bloky.append({"typ": "tabulka", "nadpis": "Materiál – rezervace",
                      "hlavicky": ["Karta", "Název", "Sklad", "Kusů", "Stav"],
                      "radky": [[r["kod"], r["nazev"], r["sklad_nazev"], r["kusy"], r["stav"]] for r in rez]})
    if z["poznamka"]:
        bloky.append({"typ": "text", "nadpis": "Poznámka", "text": z["poznamka"]})
    return {"titul": f"Zakázkový list {z['cislo']}", "podtitul": z["zakaznik"], "bloky": bloky,
            "soubor": f"Zakazkovy list {z['cislo']}"}


def _produktovy_list(conn, u, kid):
    from . import produkty
    k = produkty.produkt(conn, int(kid))
    ceny_nakup = prava.zvlastni(u, "ceny")
    obr = conn.execute("SELECT data FROM karta_obrazek WHERE karta_id = %s", (k["id"],)).fetchone()
    bloky = []
    if obr:
        bloky.append({"typ": "obrazek", "data": bytes(obr["data"])})
    bloky.append({"typ": "udaje", "nadpis": "Produkt", "radky": [
        ("Kód", k["kod"]), ("Název", k["nazev"]), ("Kategorie", k.get("kategorie") or ""),
        ("Prodejní jednotka", k.get("prodejni_mj") or ""),
        ("Cena bez DPH", _kc(k.get("prodejni_cena")) or "na dotaz"),
        *([("Cena EUR bez DPH", f"{k['prodejni_cena_eur']} €")] if k.get("prodejni_cena_eur") is not None else []),
        ("DPH ČR / SR", f"{k.get('dph_cz') or ''} / {k.get('dph_sk') or ''} %"),
        *([("Nákupní cena", _kc(k.get("nakupni_cena")))] if ceny_nakup and k.get("nakupni_cena") is not None else [])]})
    if k.get("popis_kratky"):
        bloky.append({"typ": "text", "nadpis": "Krátký popis", "text": k["popis_kratky"]})
    if k.get("popis_dlouhy"):
        bloky.append({"typ": "text", "nadpis": "Popis", "text": k["popis_dlouhy"]})
    return {"titul": f"{k['kod']} {k['nazev']}", "podtitul": "Produktový list", "bloky": bloky,
            "soubor": f"Produktovy list {k['kod']}"}


def _skladova_karta(conn, u, kid):
    from . import sklad as sk
    k = sk.karta(conn, int(kid))
    ceny = prava.zvlastni(u, "ceny")
    stavy = conn.execute(sk._STAV_SQL + " AND k.id = %s ORDER BY s.poradi", (k["id"],)).fetchall()
    pohyby = conn.execute("SELECT p.*, s.nazev AS sklad_nazev FROM pohyb p JOIN sklad s ON s.id = p.sklad_id "
                          "WHERE p.karta_id = %s ORDER BY p.datum DESC, p.id DESC LIMIT 60", (k["id"],)).fetchall()
    bloky = [{"typ": "udaje", "nadpis": "Karta", "radky": [
        ("Kód", k["kod"]), ("Název", k["nazev"]), ("Kategorie", k.get("druh") or ""),
        ("Nákupní jednotka", f"{k['nakupni_mj']} = {k['ks_na_mj']} ks"), ("Dodavatel", k.get("dodavatel") or ""),
        ("Dodací lhůta", f"{k['dodaci_lhuta_tydny']} týd." if k.get("dodaci_lhuta_tydny") else "")]},
        {"typ": "tabulka", "nadpis": "Stav po skladech", "hlavicky": ["Sklad", "Na skladě", "Rezervováno", "Volné", "Minimum"],
         "radky": [[s["sklad_nazev"], s["fyzicky"], s["rezervovano"],
                    s["volne"], s.get("min_zasoba") or ""] for s in stavy], "soucty": {1: True, 2: True, 3: True}}]
    if pohyby:
        bloky.append({"typ": "tabulka", "nadpis": "Posledních 60 pohybů",
                      "hlavicky": ["Datum", "Druh", "Sklad", "Kusů", "Doklad / zakázka"] + (["Cena / ks"] if ceny else []),
                      "radky": [[_d(p["datum"]), p["druh"], p["sklad_nazev"],
                                 p.get("kusy"), p.get("doklad") or p.get("poznamka") or ""]
                                + ([p.get("cena_ks")] if ceny else []) for p in pohyby]})
    return {"titul": f"Skladová karta {k['kod']}", "podtitul": k["nazev"], "bloky": bloky,
            "soubor": f"Skladova karta {k['kod']}"}


def _vypis_skladu(conn, u, _):
    from . import sklad as sk
    from .strediska import pristupna
    sklady = conn.execute("SELECT * FROM sklad WHERE aktivni AND stredisko_id = ANY(%s) ORDER BY poradi",
                          ([s["id"] for s in pristupna(conn, u, "sklad")],)).fetchall()
    karty = sk.seznam(conn, sklad_ids={s["id"] for s in sklady})
    hl = ["Kód", "Název", "Kategorie", "MJ"]
    for s in sklady:
        hl += [f"{s['nazev']} – stav", f"{s['nazev']} – volné"]
    radky = []
    for k in karty:
        r = [k["kod"], k["nazev"], k["druh"], k["nakupni_mj"]]
        for s in sklady:
            x = k["stavy"].get(s["id"])
            r += [x["fyzicky"] if x else 0, x["volne"] if x else 0]
        radky.append(r)
    return {"titul": "Výpis skladu", "podtitul": f"stav k {_d(dt.datetime.now(PRAHA))} · {len(karty)} karet",
            "bloky": [{"typ": "tabulka", "nadpis": "", "hlavicky": hl, "radky": radky,
                       "soucty": {i: True for i in range(4, len(hl))}}], "soubor": "Vypis skladu", "na_sirku": True}


def _plan_vyroby(conn, u, _):
    from . import vyroba as vy
    from .poptavky import PRODUKTY
    plan = vy.planuj(conn)
    radky = [[i + 1, x["z"]["cislo"], x["z"]["zakaznik"], PRODUKTY.get(x["z"]["produkt"], x["z"]["produkt"]),
              x["z"].get("stredisko_nazev") or "", _d(x["zacatek"]), _d(x["konec"]), _d(x["z"]["termin_expedice"]),
              x["zbyva"], "; ".join(x["varovani"])] for i, x in enumerate(plan["zakazky"])]
    return {"titul": "Plán výroby – naplánované zakázky", "podtitul": f"stav k {_d(plan['dnes'])}",
            "bloky": [{"typ": "tabulka", "nadpis": "",
                       "hlavicky": ["#", "Zakázka", "Zákazník", "Výrobek", "Středisko", "Začátek", "Konec",
                                    "Požadovaná expedice", "Zbývá hodin", "Upozornění"],
                       "radky": radky, "soucty": {8: True}}], "soubor": "Plan vyroby", "na_sirku": True}


def _seznam_zakazek(conn, u, stav):
    from . import zakazky as zk
    from .poptavky import PRODUKTY
    ceny = prava.zvlastni(u, "ceny")
    radky = [[z["cislo"], z["zakaznik"], PRODUKTY.get(z["produkt"], z["produkt"]), z.get("stredisko_nazev") or "",
              zk.STAVY.get(z["stav"], z["stav"]), _d(z["zaloha_uhrazena"]) or "neuhrazena", _d(z["termin_vyroby"]),
              _d(z["termin_expedice"])] + ([z["cena"]] if ceny else []) for z in zk.seznam(conn, stav or "otevrene")]
    return {"titul": "Seznam zakázek", "podtitul": {"vse": "všechny"}.get(stav, zk.STAVY.get(stav, "otevřené")),
            "bloky": [{"typ": "tabulka", "nadpis": "",
                       "hlavicky": ["Zakázka", "Zákazník", "Výrobek", "Středisko", "Stav", "Záloha", "Termín výroby",
                                    "Expedice"] + (["Cena bez DPH"] if ceny else []),
                       "radky": radky, "soucty": {8: True} if ceny else {}}], "soubor": "Seznam zakazek", "na_sirku": True}


def _neuhrazene_faktury(conn, u, _):
    from . import faktury
    f = faktury.seznam(conn, stav="neuhrazene")
    return {"titul": "Neuhrazené faktury", "podtitul": f"stav k {_d(dt.datetime.now(PRAHA))}",
            "bloky": [{"typ": "tabulka", "nadpis": "",
                       "hlavicky": ["Číslo", "Druh", "Odběratel", "Zakázka", "Vystaveno", "Splatnost", "Po splatnosti",
                                    "S DPH", "Uhrazeno", "Zbývá"],
                       "radky": [[x["cislo"], faktury.DRUHY[x["druh"]], x["partner"], x["zakazka_cislo"] or "",
                                  _d(x["datum_vystaveni"]), _d(x["splatnost"]), "ano" if x["po_splatnosti"] else "",
                                  x["s_dph"], x["uhrazeno"], x["s_dph"] - x["uhrazeno"]] for x in f],
                       "soucty": {7: True, 8: True, 9: True}}], "soubor": "Neuhrazene faktury", "na_sirku": True}


def _objednavka_prepravy(conn, u, pid):
    from . import logistika as lg
    try:
        p = lg.preprava(conn, int(pid))
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="Přeprava nenalezena.")
    if not p["dopravce_id"]:
        raise HTTPException(status_code=409, detail="Přeprava ještě nemá vybraného dopravce.")
    from . import nastaveni_firmy
    f = nastaveni_firmy.nacti(conn, "firma") or {}
    bloky = [{"typ": "udaje", "nadpis": "Dopravce", "radky": [
                 ("Firma", p["dopravce_nazev"]), ("E-mail", p["dopravce_email"] or ""), ("Telefon", p["dopravce_telefon"] or "")]},
             {"typ": "udaje", "nadpis": "Zadání přepravy", "radky": lg._radky_zadani(p)[1:]},
             {"typ": "udaje", "nadpis": "Cena", "radky": [
                 ("Sjednaná cena bez DPH", f"{_kc(p['cena_sjednana'])[:-3]} {p['mena']}" if p["cena_sjednana"] is not None else ""),
                 ("Fakturujte na", ", ".join(x for x in (f.get("nazev"), f.get("adresa"), f"IČO {f['ico']}" if f.get("ico") else "")
                                             if x)),
                 ("Na faktuře uveďte", f"číslo objednávky {p['cislo']}" + (f" / zakázka {p['zakazka_cislo']}" if p["zakazka_cislo"] else ""))]},
             {"typ": "text", "nadpis": "Podmínky", "text": "Objednávka je závazná po potvrzení dopravcem. Dopravce odpovídá za "
              "náklad od převzetí na nakládce do předání na vykládce. Změny termínu prosíme avizovat předem."}]
    return {"titul": f"Objednávka přepravy {p['cislo']}", "podtitul": f"{p['odkud'][:60]} → {p['kam'][:60]}",
            "bloky": bloky, "soubor": f"Objednavka prepravy {p['cislo']}"}


def _objednavka_materialu(conn, u, cislo):
    """Objednávka materiálu dodavateli – PDF do přílohy e-mailu (tisk v prohlížeči zůstává /nakup/objednavky/{c}/tisk)."""
    from . import nakup as nk
    from . import nastaveni_firmy
    o = nk.objednavka(conn, cislo)
    f = nastaveni_firmy.nacti(conn, "firma") or {}
    mena = "Kč" if o["mena"] == "CZK" else o["mena"]
    pol = nk.polozky(conn, o["id"])
    radky = [[p["kod"], p["nazev"], p["mnozstvi_mj"], p["nakupni_mj"], p["kusy"],
              p["cena_mj"] if p["cena_mj"] is not None else "",
              (p["cena_mj"] * p["mnozstvi_mj"]) if p["cena_mj"] is not None else ""] for p in pol]
    ceny = any(p["cena_mj"] is not None for p in pol)
    bloky = [{"typ": "udaje", "nadpis": "Dodavatel", "radky": [
                 ("Firma", o["dodavatel_nazev"]), ("IČO", o["dodavatel_ico"] or ""), ("Kontakt", o["dodavatel_kontakt"] or ""),
                 ("E-mail", o["dodavatel_email"] or ""), ("Telefon", o["dodavatel_telefon"] or "")]},
             {"typ": "udaje", "nadpis": "Odběratel a dodání", "radky": [
                 ("Odběratel", ", ".join(x for x in (f.get("nazev"), f.get("adresa")) if x)),
                 ("IČO / DIČ", " / ".join(x for x in (f.get("ico"), f.get("dic")) if x)),
                 ("Místo dodání", f"sklad {o['sklad_nazev']}"),
                 ("Požadovaný termín", _d(o["pozadovany_termin"]) if o["pozadovany_termin"] else ""),
                 ("Datum objednávky", _d(o["odeslano"] or dt.date.today())),
                 ("Kontakt", ", ".join(x for x in (f.get("telefon"), f.get("email")) if x))]},
             {"typ": "tabulka", "nadpis": "Položky",
              "hlavicky": ["Kód", "Položka", "Množství", "MJ", "Kusů"] + ([f"Cena / MJ ({mena})", f"Celkem ({mena})"] if ceny else []),
              "radky": [r if ceny else r[:5] for r in radky], "soucty": {6: True} if ceny else {}}]
    if o.get("poznamka"):
        bloky.append({"typ": "text", "nadpis": "Poznámka", "text": o["poznamka"]})
    bloky.append({"typ": "text", "nadpis": "Podmínky", "text": f"Na dodacím listu a faktuře uveďte číslo objednávky {o['cislo']}. "
                  "Prosíme o potvrzení objednávky a termínu dodání. Ceny jsou uvedeny bez DPH."})
    return {"titul": f"Objednávka {o['cislo']}", "podtitul": o["dodavatel_nazev"], "bloky": bloky,
            "soubor": f"Objednavka {o['cislo']}"}


def pdf_objednavky_materialu(conn, u, cislo):
    """→ (PDF bajty, název souboru) v grafice sestav (barva a logo podle nastavení sestavy Objednávka materiálu)."""
    from . import nastaveni_firmy, sestavy_render
    dok = _objednavka_materialu(conn, u, cislo)
    n = nastaveni(conn)["objednavka"]
    logo = nastaveni_firmy.obrazek(conn, "logo") if n["logo"] else None
    return (sestavy_render.pdf(dok, n, nastaveni_firmy.nacti(conn, "firma") or {}, logo, u.get("jmeno") or u["email"]),
            dok["soubor"] + ".pdf")


def _prehled_preprav(conn, u, stav):
    from . import logistika as lg
    ceny = prava.zvlastni(u, "ceny")
    x = lg.seznam(conn, stav=stav or "")
    hl = ["Číslo", "Typ", "Stav", "Nakládka", "Odkud", "Kam", "Vykládka", "Dopravce", "Zakázka / objednávka"]
    return {"titul": "Přehled přeprav", "podtitul": (lg.STAVY.get(stav) or {"k_reseni": "k vyřízení", "plan": "plán – objednané",
                                                                        "vse": "všechny"}.get(stav, "otevřené"))
            + f" · {_d(dt.datetime.now(PRAHA))}", "na_sirku": True, "soubor": "Prehled preprav",
            "bloky": [{"typ": "tabulka", "nadpis": "", "hlavicky": hl + (["Náklad dopravy", "Měna"] if ceny else []),
                       "radky": [[r["cislo"], lg.TYPY[r["typ"]], lg.STAVY[r["stav"]], _d(r["nakladka_od"]), r["odkud"], r["kam"],
                                  _d(r["vykladka"]), r["dopravce_nazev"] or "", r["zakazka_cislo"] or r["objednavka_cislo"] or ""]
                                 + ([r["naklad_kc"], r["mena"]] if ceny else []) for r in x],
                       "soucty": {9: True} if ceny else {}}]}


# kód → definice: nazev, kontext, modul práv, druh (dokument / odkaz), formáty, generátor nebo URL, popis
SESTAVY = {
    "nabidka_jednoducha": {"nazev": "Cenová nabídka – čistá", "kontext": "kalkulace", "modul": "kalkulace", "druh": "odkaz",
                           "formaty": ["pdf"], "url": "/poptavky/{cislo}/kalkulace/{verze}/nabidka.pdf?sablona=jednoducha",
                           "popis": "Obchodní dopis s rozpisem po blocích, rekapitulací a podmínkami (Nastavení → Nabídka)."},
    "nabidka_graficka": {"nazev": "Cenová nabídka – grafická", "kontext": "kalkulace", "modul": "kalkulace", "druh": "odkaz",
                         "formaty": ["pdf"], "url": "/poptavky/{cislo}/kalkulace/{verze}/nabidka.pdf?sablona=graficka",
                         "popis": "Barevná hlavička s logem a fotkou realizace výrobku."},
    "zhodnoceni": {"nazev": "Ekonomické zhodnocení (interní)", "kontext": "kalkulace", "modul": "kalkulace", "druh": "odkaz",
                   "formaty": ["pdf"], "url": "/poptavky/{cislo}/kalkulace/{verze}/zhodnoceni.pdf",
                   "popis": "Náklady, marže, práce a materiál kalkulace – jen pro interní potřebu."},
    "zakazkovy_list": {"nazev": "Zakázkový list", "kontext": "zakazka", "modul": "zakazky", "druh": "dokument",
                       "formaty": ["pdf", "xlsx"], "gen": _zakazkovy_list,
                       "popis": "Údaje zakázky, rozsah dodávky, výrobní operace s plánem, rezervovaný materiál, poznámka."},
    "seznam_zakazek": {"nazev": "Seznam zakázek", "kontext": "zakazky", "modul": "zakazky", "druh": "dokument",
                       "formaty": ["pdf", "xlsx"], "gen": _seznam_zakazek,
                       "popis": "Zakázky v aktuálním filtru stavu se zálohou, termíny a cenou."},
    "plan_vyroby": {"nazev": "Plán výroby – naplánované zakázky", "kontext": "vyroba", "modul": "vyroba", "druh": "dokument",
                    "formaty": ["pdf", "xlsx"], "gen": _plan_vyroby,
                    "popis": "Fronta výroby s vypočteným začátkem a koncem, požadovanou expedicí a upozorněními."},
    "produktovy_list": {"nazev": "Produktový list", "kontext": "produkt", "modul": "produkty", "druh": "dokument",
                        "formaty": ["pdf"], "gen": _produktovy_list,
                        "popis": "Obrázek, popisy a cena produktu pro klienta."},
    "cenik_pdf": {"nazev": "Ceník – PDF", "kontext": "cenik", "modul": "produkty", "druh": "odkaz", "formaty": ["pdf"],
                  "url": "/ceniky/{id}/pdf", "popis": "Prodejní ceník v hladině (logo, kategorie, obrázky, podmínky)."},
    "cenik_xlsx": {"nazev": "Ceník – Excel", "kontext": "cenik", "modul": "produkty", "druh": "odkaz", "formaty": ["xlsx"],
                   "url": "/ceniky/{id}/xlsx", "popis": "Ceník pro odběratele nebo všechny hladiny (interně)."},
    "skladova_karta": {"nazev": "Skladová karta", "kontext": "karta", "modul": "sklad", "druh": "dokument",
                       "formaty": ["pdf", "xlsx"], "gen": _skladova_karta,
                       "popis": "Údaje karty, stav po skladech a posledních 60 pohybů."},
    "vypis_skladu": {"nazev": "Výpis skladu", "kontext": "sklad", "modul": "sklad", "druh": "dokument",
                     "formaty": ["pdf", "xlsx"], "gen": _vypis_skladu,
                     "popis": "Všechny skladové karty se stavem a volnými kusy po skladech přístupných středisek."},
    "objednavka": {"nazev": "Objednávka materiálu", "kontext": "objednavka", "modul": "nakup", "druh": "odkaz",
                   "formaty": ["pdf"], "url": "/nakup/objednavky/{cislo}/tisk",
                   "popis": "Objednávka dodavateli k tisku / uložení do PDF."},
    "faktura": {"nazev": "Faktura (PDF z iDokladu)", "kontext": "faktura", "modul": "faktury", "druh": "odkaz",
                "formaty": ["pdf"], "url": "/faktury/{id}/pdf", "popis": "Doklad tak, jak ho vystavil iDoklad."},
    "objednavka_prepravy": {"nazev": "Objednávka přepravy", "kontext": "preprava", "modul": "logistika", "druh": "dokument",
                            "formaty": ["pdf"], "gen": _objednavka_prepravy,
                            "popis": "Závazná objednávka vybranému dopravci – zadání, cena, fakturační údaje; posílá se e-mailem."},
    "prehled_preprav": {"nazev": "Přehled přeprav", "kontext": "prepravy", "modul": "logistika", "druh": "dokument",
                        "formaty": ["pdf", "xlsx"], "gen": _prehled_preprav,
                        "popis": "Přepravy v aktuálním filtru se stavem, termíny, dopravcem a náklady."},
    "neuhrazene_faktury": {"nazev": "Neuhrazené faktury", "kontext": "faktury", "modul": "faktury", "druh": "dokument",
                           "formaty": ["pdf", "xlsx"], "gen": _neuhrazene_faktury,
                           "popis": "Přehled pohledávek se splatností a zbývající částkou."},
}

VYCHOZI = {"aktivni": True, "titul": "", "zahlavi": "", "zapati": "", "orientace": "auto", "barva": "#0f70b7",
           "logo": True, "formaty": None}


def nastaveni(conn):
    """{kód: nastavení} – výchozí hodnoty přepsané uloženými."""
    ulozene = {r["kod"]: r for r in conn.execute("SELECT * FROM sestava_nastaveni").fetchall()}
    vysledek = {}
    for k, d in SESTAVY.items():
        r = ulozene.get(k)
        n = {**VYCHOZI, **((r["nastaveni"] or {}) if r else {})}
        n["aktivni"] = r["aktivni"] if r else True
        n["formaty"] = [f for f in (n["formaty"] or d["formaty"]) if f in d["formaty"]] or d["formaty"]
        n["upraveno"], n["upravil"] = (r["upraveno"], r["upravil"]) if r else (None, None)
        vysledek[k] = n
    return vysledek


def uloz(conn, kdo, kod, f):
    d = SESTAVY.get(kod)
    if not d:
        raise HTTPException(status_code=404, detail="Sestava neexistuje.")
    barva = f.get("barva") if f.get("barva") in BARVY else VYCHOZI["barva"]
    formaty = [x for x in d["formaty"] if f.get(f"format_{x}")] or d["formaty"]
    n = {"titul": (f.get("titul") or "").strip()[:150], "zahlavi": (f.get("zahlavi") or "").strip()[:500],
         "zapati": (f.get("zapati") or "").strip()[:500],
         "orientace": f.get("orientace") if f.get("orientace") in ("auto", "na_vysku", "na_sirku") else "auto",
         "barva": barva, "logo": bool(f.get("logo")), "formaty": formaty}
    aktivni = bool(f.get("aktivni"))
    conn.execute("INSERT INTO sestava_nastaveni (kod, aktivni, nastaveni, upraveno, upravil) VALUES (%s, %s, %s, now(), %s) "
                 "ON CONFLICT (kod) DO UPDATE SET aktivni = EXCLUDED.aktivni, nastaveni = EXCLUDED.nastaveni, "
                 "upraveno = now(), upravil = EXCLUDED.upravil", (kod, aktivni, Jsonb(n), kdo))
    audit.zapis(conn, kdo, "sestava", kod, "zmena", None, {"aktivni": aktivni, **n})


def prepni(conn, kdo, kody, aktivni):
    for k in kody:
        if k in SESTAVY:
            conn.execute("INSERT INTO sestava_nastaveni (kod, aktivni, nastaveni, upraveno, upravil) VALUES "
                         "(%s, %s, '{}', now(), %s) ON CONFLICT (kod) DO UPDATE SET aktivni = EXCLUDED.aktivni, "
                         "upraveno = now(), upravil = EXCLUDED.upravil", (k, aktivni, kdo))
            audit.zapis(conn, kdo, "sestava", k, "zmena", None, {"aktivni": aktivni})


def smi(u, kod, fmt):
    d = SESTAVY[kod]
    return prava.smi(u, d["modul"], "cteni") and prava.zvlastni(u, "export" if fmt == "xlsx" else "tisk")


def pro_kontext(conn, u, kontext, **parametry):
    """Aktivní sestavy pro stránku: [{kod, nazev, odkazy: [(format, url)]}]."""
    from urllib.parse import urlencode
    nast = nastaveni(conn)
    vysledek = []
    for k, d in SESTAVY.items():
        if d["kontext"] != kontext or not nast[k]["aktivni"]:
            continue
        odkazy = []
        for fmt in nast[k]["formaty"]:
            if not smi(u, k, fmt):
                continue
            if d["druh"] == "odkaz":
                try:
                    odkazy.append((fmt, d["url"].format(**parametry)))
                except KeyError:
                    continue
            else:
                odkazy.append((fmt, f"/sestavy/{k}.{fmt}?" + urlencode({"id": parametry.get("id", "")})))
        if odkazy:
            vysledek.append({"kod": k, "nazev": nast[k]["titul"] or d["nazev"], "odkazy": odkazy})
    return vysledek


def vytvor(conn, u, kod, fmt, zaznam):
    """→ (bytes, mime, jméno souboru)."""
    from . import nastaveni_firmy, sestavy_render
    d = SESTAVY.get(kod)
    if not d or d["druh"] != "dokument" or fmt not in d["formaty"]:
        raise HTTPException(status_code=404, detail="Sestava neexistuje.")
    n = nastaveni(conn)[kod]
    if not n["aktivni"]:
        raise HTTPException(status_code=409, detail="Sestava je v Nastavení vypnutá.")
    if fmt not in n["formaty"]:
        raise HTTPException(status_code=409, detail="Tento formát sestavy je vypnutý.")
    if not smi(u, kod, fmt):
        raise HTTPException(status_code=403, detail="Na tuto sestavu nemáte oprávnění (modul a právo Tisk / Export).")
    dok = d["gen"](conn, u, zaznam)
    if n["titul"]:
        dok["titul"] = n["titul"] + (f" {dok['titul'].split(' ', 2)[-1]}" if kod in ("zakazkovy_list", "skladova_karta") else "")
    firma = nastaveni_firmy.nacti(conn, "firma")
    logo = nastaveni_firmy.obrazek(conn, "logo") if n["logo"] else None
    audit.zapis(conn, u["email"], "sestava", kod, "tisk", None, {"format": fmt, "zaznam": str(zaznam or "")[:60]})
    if fmt == "xlsx":
        return sestavy_render.xlsx(dok), \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", dok["soubor"] + ".xlsx"
    return sestavy_render.pdf(dok, n, firma, logo, u.get("jmeno") or u["email"]), "application/pdf", dok["soubor"] + ".pdf"


def pro_sablonu(u, kontext, **parametry):
    """Jinja globál sestavy_pro(u, kontext, id=…): aktivní sestavy pro stránku (bez chyby, když něco selže)."""
    from . import db
    if not u:
        return []
    try:
        with db.spojeni() as conn:
            return pro_kontext(conn, u, kontext, **parametry)
    except Exception:                                     # noqa: BLE001 – tlačítko tisku nesmí shodit stránku
        return []
