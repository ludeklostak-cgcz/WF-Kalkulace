"""Pravidla aplikace (Správa → Nastavení → Pravidla).

Každé pravidlo má v kódu definici (oblast, popis, kde se uplatňuje, parametry s výchozí hodnotou) a v tabulce
`pravidlo` jen to, co uživatel změnil (zapnuto / vypnuto, hodnoty parametrů). Stav pravidla:
  plati      – aplikace se jím už řídí a hodnoty bere odsud,
  pripraveno – hodnota je uložená pro modul, který se teprve staví (SMS, montáže, kusovník),
  pevne      – popis pravidla zabudovaného v programu (změna = úprava programu).
Hodnoty se drží v paměti instance nejvýš 30 s (Cloud Run má více instancí), po uložení se cache smaže hned.
"""
import datetime as dt
import json
import re
import threading
import time
from zoneinfo import ZoneInfo

from fastapi import HTTPException

PRAHA = ZoneInfo("Europe/Prague")

OBLASTI = {
    "sms": "SMS a komunikace",
    "crm": "Firmy (CRM)",
    "obchod": "Obchod a nabídky",
    "zakazky": "Zakázky a výroba",
    "sklad": "Sklad a nákup",
    "montaze": "Montáže a čety",
    "obecne": "Obecné",
}

STAVY = {"plati": "platí", "pripraveno": "připraveno pro nový modul", "pevne": "pevné – mění se v programu"}

ZEME = {"CZ": "Česko", "SK": "Slovensko"}

PRAVIDLA = [
    {"kod": "mapy", "oblast": "obecne", "stav": "plati",
     "nazev": "Mapy pro místa a adresy",
     "popis": "Kterou mapu aplikace používá při zadávání místa konání události: návrhy míst při psaní, ověření adresy "
              "a typu lokality (obec, ulice, adresa, firma / bod zájmu) a odkaz „Otevřít v mapě“.",
     "kde": "Úkoly a kalendář → událost → Místo. Google Maps používá klíč wfk-maps-key (zapnout Places API a "
            "Geocoding API), Mapy.cz klíč wfk-mapycz-key z developer.mapy.com.",
     "vypinatelne": False,
     "parametry": [{"klic": "poskytovatel", "nazev": "Mapa", "typ": "volba", "vychozi": "google",
                    "volby": {"google": "Google Maps", "mapycz": "Mapy.cz"}}]},
    {"kod": "sms_okno", "oblast": "sms", "stav": "plati",
     "nazev": "Čas odesílání SMS",
     "popis": "SMS klientům ani četám neodchází mimo povolený čas. Zpráva zadaná mimo okno počká na nejbližší "
              "povolený okamžik (např. v pátek v 19:00 → pondělí 8:00, přes svátek až další pracovní den).",
     "kde": "Modul SMS (fronta odchozích zpráv). Scénáře v Make se mohou zeptat přes "
            "GET /api/pravidla/sms-okno (klíč x-wfk-token, volitelně ?telefon=… – číslo +421 = svátky Slovenska).",
     "vypinatelne": True,
     "parametry": [
         {"klic": "od", "nazev": "Nejdříve od", "typ": "cas", "vychozi": "08:00"},
         {"klic": "do", "nazev": "Nejpozději do", "typ": "cas", "vychozi": "18:00"},
         {"klic": "jen_pracovni", "nazev": "Jen v pracovní dny (ne víkend a státní svátky)", "typ": "bool",
          "vychozi": True},
         {"klic": "zeme", "nazev": "Státní svátky podle země (výchozí)", "typ": "zeme", "vychozi": "CZ"},
     ]},
    {"kod": "sms_podpis", "oblast": "sms", "stav": "plati",
     "nazev": "Podpis SMS",
     "popis": "Na konec každé SMS klientovi se automaticky doplní podpis firmy. Při psaní SMS jde místo něj zvolit "
              "osobní podpis odesílatele – jméno a telefon z jeho profilu (Uživatelé → telefon). Připomínky "
              "zaměstnancům se nepodepisují; u marketingových SMS je podpis před textem o odhlášení.",
     "kde": "Modul SMS (nová SMS, SMS kampaně). V osobním podpisu: {jmeno}, {telefon}, {email} – když uživatel "
            "nemá telefon, část „tel. {telefon}“ se vynechá.",
     "vypinatelne": True,
     "parametry": [
         {"klic": "spolecny", "nazev": "Podpis firmy (doplní se vždy)", "typ": "text",
          "vychozi": "Děkujeme, Comfort Group - WOOD FORTE", "max": 80},
         {"klic": "osobni", "nazev": "Osobní podpis odesílatele (volba u každé SMS)", "typ": "text",
          "vychozi": "Děkuji, {jmeno}, tel. {telefon} - Comfort Group - WOOD FORTE", "max": 120},
         {"klic": "osobni_vychozi", "nazev": "Osobní podpis předvybrat u nové SMS", "typ": "bool", "vychozi": False},
     ]},
    {"kod": "cribis_kontrola", "oblast": "crm", "stav": "plati",
     "nazev": "Pravidelná kontrola firem (CRIBIS)",
     "popis": "Firmy, které mají na kartě (Kredit a platby) zaškrtnutou volbu „Lustrace“, se mají znovu prověřit, "
              "když od poslední lustrace uplynul nastavený počet dní. Nezaškrtnuté firmy se automaticky neprověřují "
              "(ručně je lze lustrovat kdykoli). Karta firmy to ukáže jako „kontrola po termínu“ a nabídne tlačítko "
              "„Lustrovat v CRIBIS“. Automatická lustrace (volba níže) prověří firmy po termínu sama – každá lustrace "
              "čerpá kredit CRIBIS, proto je denní strop.",
     "kde": "Karta firmy → Kredit a platby (volba Lustrace, tlačítko Lustrovat v CRIBIS, poslední výsledek); "
            "automatická lustrace ve frontě (každých 5 minut, nejvýš 3 firmy najednou).",
     "vypinatelne": True,
     "parametry": [{"klic": "interval_dni", "nazev": "Kontrolovat každých", "typ": "cislo", "vychozi": 90,
                    "min": 7, "max": 730, "jednotka": "dní"},
                   {"klic": "automaticky", "nazev": "Automatická lustrace firem se zaškrtnutou Lustrací po termínu (čerpá kredit)",
                    "typ": "bool", "vychozi": False},
                   {"klic": "max_denne", "nazev": "Nejvýš automatických lustrací za den", "typ": "cislo",
                    "vychozi": 20, "min": 0, "max": 500, "jednotka": "firem"}]},
    {"kod": "cenik_expirace", "oblast": "obchod", "stav": "plati",
     "nazev": "Upozornění na konec platnosti ceníku",
     "popis": "Prodejní ceník, kterému brzy končí platnost, se v seznamu ceníků a na kartě ceníku označí „brzy končí“ "
              "(s počtem dní), aby se včas připravila nová verze (tlačítko „Nová verze“).",
     "kde": "Prodej → Ceníky.", "vypinatelne": True,
     "parametry": [{"klic": "dni", "nazev": "Upozornit předem", "typ": "cislo", "vychozi": 14, "min": 1, "max": 120,
                    "jednotka": "dní"}]},
    {"kod": "kalkulace_jen_poptavane", "oblast": "obchod", "stav": "pevne",
     "nazev": "Kalkulace jen z toho, co klient poptává",
     "popis": "Prázdné pole nákladové položky (montážníci, km, krytina, vzdálenost) = položka se nepočítá; "
              "aplikace jen navrhuje hodnotu. Texty nabídky vznikají jen ze zahrnutých řádků.",
     "kde": "Výpočet všech výrobků a texty nabídky.", "vypinatelne": False, "parametry": []},
    {"kod": "schvalena_verze", "oblast": "obchod", "stav": "pevne",
     "nazev": "Schválená verze kalkulace je uzavřená",
     "popis": "Změna schválené kalkulace = nová verze; ruční korekce se do nové verze přenáší. Do nabídky a "
              "obchodního případu jde vždy poslední schválená verze.",
     "kde": "Kalkulace.", "vypinatelne": False, "parametry": []},
    {"kod": "ozvat_se_po_nabidce", "oblast": "obchod", "stav": "plati",
     "nazev": "Úkol ozvat se klientovi po odeslání nabídky",
     "popis": "Když nabídka odejde klientovi (e-mailem z aplikace nebo „Odesláno jinak“), založí se vlastníkovi "
              "poptávky úkol zeptat se klienta, zda je s nabídkou spokojen a má zájem o spolupráci. Úkol je navázaný "
              "na nabídku, firmu a kontaktní osobu. Vypnutím pravidla se úkol nezakládá.",
     "kde": "Nabídky – po odeslání klientovi.", "vypinatelne": True,
     "parametry": [{"klic": "pracovnich_dnu", "nazev": "Termín úkolu", "typ": "cislo", "vychozi": 5, "min": 1,
                    "max": 30, "jednotka": "prac. dny"}]},
    {"kod": "nabidky_sk", "oblast": "obchod", "stav": "plati",
     "nazev": "Nabídky pro Slovensko (EUR)",
     "popis": "Když je místo stavby na Slovensku (slovenské PSČ 0xx xx, 8xx xx, 9xx xx nebo „Slovensko“ v adrese), "
              "případně – bez místa stavby – sídlo klienta na Slovensku (i DIČ SK), připraví se nabídka v eurech, se "
              "slovenskou DPH a ve slovenštině. Ceny z kalkulace (v Kč) se přepočtou kurzem ČNB ke dni přípravy "
              "navýšeným o přirážku na kurzové riziko a ceny položek se zaokrouhlí na celá eura. Kurz se v nabídce "
              "zafixuje; měnu a kurz jde u konceptu nabídky změnit ručně. Vypnutím pravidla budou všechny nabídky v Kč.",
     "kde": "Nabídky – příprava nabídky ze schválené kalkulace, záložka Položky a ceny (Měna a DPH); smlouva "
            "převezme měnu z nabídky.",
     "vypinatelne": True,
     "parametry": [{"klic": "prirazka_kurzu", "nazev": "Přirážka ke kurzu ČNB", "typ": "cislo", "vychozi": 2,
                    "min": 0, "max": 20, "jednotka": "%"},
                   {"klic": "sazba_dph", "nazev": "Sazba DPH na Slovensku", "typ": "cislo", "vychozi": 23,
                    "min": 0, "max": 30, "jednotka": "%"}]},
    {"kod": "brana_zalohy", "oblast": "zakazky", "stav": "plati",
     "nazev": "Brána zálohy",
     "popis": "Dokud není uhrazená zálohová faktura (z iDokladu přes Make nebo ručně), nejde zakázku posunout "
              "dál, nastavit termíny, rezervovat materiál ani zařadit do fronty výroby. Výjimku s důvodem dává "
              "uživatel se zvláštním právem „Výjimka brány zálohy“. Vypnutím pravidla se brána otevře všem "
              "zakázkám.",
     "kde": "Zakázky, rezervace materiálu, fronta výroby.", "vypinatelne": True, "parametry": []},
    {"kod": "kurz_cnb", "oblast": "sklad", "stav": "pevne",
     "nazev": "Přepočet měny kurzem ČNB ke dni nákupu",
     "popis": "Příjem v EUR se přepočte na Kč kurzem ČNB platným ke dni nákupu; při výpadku ČNB se zadá kurz "
              "ručně. Sklad se oceňuje váženým průměrem nákupních cen.",
     "kde": "Příjem na sklad, příjem proti objednávce.", "vypinatelne": False, "parametry": []},
    {"kod": "zbytky", "oblast": "sklad", "stav": "pripraveno",
     "nazev": "Evidence zbytků z nářezu",
     "popis": "Zbytek se eviduje jako skladová položka, jen když souvislá plocha zbytku přesáhne daný podíl "
              "z celku; menší odpad se neeviduje.",
     "kde": "Kusovník z XML (krok 3b).", "vypinatelne": False,
     "parametry": [{"klic": "procent", "nazev": "Evidovat od podílu plochy", "typ": "cislo", "vychozi": 20,
                    "min": 1, "max": 100, "jednotka": "%"}]},
    {"kod": "ceta_odpoved", "oblast": "montaze", "stav": "plati",
     "nazev": "Lhůta čety na odpověď",
     "popis": "Poptávka montáže jde četám po řadě od nejbližší k adrese klienta (e-mail a SMS). Když četa "
              "neodpoví ve lhůtě nebo odmítne, jde poptávka další četě.",
     "kde": "Montáže – poptávka montáže četám.", "vypinatelne": False,
     "parametry": [{"klic": "pracovnich_dnu", "nazev": "Lhůta", "typ": "cislo", "vychozi": 2, "min": 1, "max": 20,
                    "jednotka": "prac. dny"}]},
]

PODLE_KODU = {p["kod"]: p for p in PRAVIDLA}


def souhrn(p, h):
    """Krátký popis nastavení pravidla pro řádek seznamu (např. „08:00–18:00 · jen pracovní dny · CZ“)."""
    if p["stav"] == "pevne":
        return "pevné v programu"
    if p["vypinatelne"] and not h["aktivni"]:
        return "vypnuto"
    v = h["parametry"]
    casti = []
    if "od" in v and "do" in v:
        casti.append(f"{v['od']}–{v['do']}")
    for x in p["parametry"]:
        hod = v.get(x["klic"])
        if x["klic"] in ("od", "do") and "od" in v and "do" in v:
            continue
        if x["typ"] == "bool":
            if hod:
                casti.append(x["nazev"].split(" (")[0].lower())
        elif x["typ"] == "zeme":
            casti.append(f"svátky {hod}")
        elif x["typ"] == "volba":
            casti.append(x["volby"].get(hod, hod))
        elif x["typ"] == "cislo":
            casti.append(f"{x['nazev'].lower()} {hod}{' ' + x['jednotka'] if x.get('jednotka') else ''}")
        elif x["typ"] == "text":
            if hod and x["klic"] == "spolecny":
                casti.append(f"„{hod}“")
        else:
            casti.append(f"{x['nazev'].lower()} {hod}")
    return " · ".join(casti) or "zapnuto"

_CACHE = {"cas": 0.0, "data": None}
_ZAMEK = threading.Lock()
PLATNOST_CACHE = 30


def vymaz_cache():
    with _ZAMEK:
        _CACHE["cas"], _CACHE["data"] = 0.0, None


def _vychozi(d):
    return {"aktivni": True, "parametry": {x["klic"]: x["vychozi"] for x in d["parametry"]}, "upraveno": None,
            "upravil": None}


def nacti(conn):
    """{kod: {aktivni, parametry, upraveno, upravil}} – výchozí hodnoty přepsané uloženými."""
    ulozene = {r["kod"]: r for r in conn.execute("SELECT * FROM pravidlo").fetchall()}
    vysledek = {}
    for d in PRAVIDLA:
        v = _vychozi(d)
        r = ulozene.get(d["kod"])
        if r:
            v["aktivni"] = r["aktivni"] if d["vypinatelne"] else True
            p = r["parametry"] or {}
            for x in d["parametry"]:
                if x["klic"] in p:
                    v["parametry"][x["klic"]] = p[x["klic"]]
            v["upraveno"], v["upravil"] = r["upraveno"], r["upravil"]
        vysledek[d["kod"]] = v
    return vysledek


def _aktualni():
    with _ZAMEK:
        if _CACHE["data"] is not None and time.monotonic() - _CACHE["cas"] < PLATNOST_CACHE:
            return _CACHE["data"]
    from . import db
    with db.spojeni() as conn:
        data = nacti(conn)
    with _ZAMEK:
        _CACHE["data"], _CACHE["cas"] = data, time.monotonic()
    return data


def plati(kod):
    """Je pravidlo zapnuté?"""
    return _aktualni()[kod]["aktivni"]


def hodnota(kod, klic):
    return _aktualni()[kod]["parametry"][klic]


def _cas(text, nazev):
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(text or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise HTTPException(status_code=400, detail=f"{nazev}: zadejte čas ve tvaru HH:MM.")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def z_formulare(kod, f):
    """Formulář jednoho pravidla → (aktivni, parametry) s kontrolou hodnot."""
    d = PODLE_KODU.get(kod)
    if d is None:
        raise HTTPException(status_code=404, detail="Pravidlo neexistuje.")
    if d["stav"] == "pevne":
        raise HTTPException(status_code=409, detail="Pevné pravidlo se mění jen úpravou programu.")
    aktivni = bool(f.get("aktivni")) if d["vypinatelne"] else True
    par = {}
    for x in d["parametry"]:
        v = f.get(x["klic"])
        if x["typ"] == "bool":
            par[x["klic"]] = bool(v)
        elif x["typ"] == "cas":
            par[x["klic"]] = _cas(v, x["nazev"])
        elif x["typ"] == "volba":
            if v not in x["volby"]:
                raise HTTPException(status_code=400, detail=f"{x['nazev']}: neznámá volba.")
            par[x["klic"]] = v
        elif x["typ"] == "zeme":
            if v not in ZEME:
                raise HTTPException(status_code=400, detail=f"{x['nazev']}: neznámá země.")
            par[x["klic"]] = v
        elif x["typ"] == "text":
            t = " ".join(str(v or "").split())
            if len(t) > x.get("max", 200):
                raise HTTPException(status_code=400, detail=f"{x['nazev']}: nejvýš {x.get('max', 200)} znaků.")
            par[x["klic"]] = t
        elif x["typ"] == "cislo":
            try:
                n = int(str(v).strip())
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail=f"{x['nazev']}: zadejte celé číslo.")
            if not x.get("min", n) <= n <= x.get("max", n):
                raise HTTPException(status_code=400,
                                    detail=f"{x['nazev']}: povoleno {x.get('min')}–{x.get('max')}.")
            par[x["klic"]] = n
    if kod == "sms_okno" and par["od"] >= par["do"]:
        raise HTTPException(status_code=400, detail="Čas „nejdříve od“ musí být dřív než „nejpozději do“.")
    return aktivni, par


def uloz(conn, kdo, kod, f):
    from . import audit
    aktivni, par = z_formulare(kod, f)
    stare = nacti(conn)[kod]
    conn.execute("INSERT INTO pravidlo (kod, aktivni, parametry, upraveno, upravil) VALUES (%s, %s, %s, now(), %s) "
                 "ON CONFLICT (kod) DO UPDATE SET aktivni = EXCLUDED.aktivni, parametry = EXCLUDED.parametry, "
                 "upraveno = now(), upravil = EXCLUDED.upravil", (kod, aktivni, json.dumps(par), kdo))
    audit.zapis(conn, kdo, "pravidlo", kod, "zmena", {"aktivni": stare["aktivni"], **stare["parametry"]},
                {"aktivni": aktivni, **par})
    vymaz_cache()


def vratit_vychozi(conn, kdo, kod):
    from . import audit
    if kod not in PODLE_KODU:
        raise HTTPException(status_code=404, detail="Pravidlo neexistuje.")
    stare = nacti(conn)[kod]
    conn.execute("DELETE FROM pravidlo WHERE kod = %s", (kod,))
    audit.zapis(conn, kdo, "pravidlo", kod, "vychozi", {"aktivni": stare["aktivni"], **stare["parametry"]}, None)
    vymaz_cache()


# --- SMS: povolené okno odeslání

def zeme_z_telefonu(telefon):
    t = re.sub(r"[^\d+]", "", telefon or "")
    if t.startswith("+421") or t.startswith("00421"):
        return "SK"
    if t.startswith("+420") or t.startswith("00420"):
        return "CZ"
    return None


def _pracovni(den, zeme):
    from .vyroba import svatky
    return den.weekday() < 5 and den not in svatky(zeme, den.year)


def sms_okno(ted=None, zeme=None, nastaveni=None):
    """(smi_ted, nejdrive) – smí SMS odejít teď, a pokud ne, nejbližší povolený okamžik (Europe/Prague)."""
    n = nastaveni or _aktualni()["sms_okno"]
    ted = (ted or dt.datetime.now(PRAHA)).astimezone(PRAHA)
    if not n["aktivni"]:
        return True, ted
    p = n["parametry"]
    zeme = zeme or p["zeme"]
    od = dt.time(*map(int, p["od"].split(":")))
    do = dt.time(*map(int, p["do"].split(":")))

    def povoleny_den(d):
        return not p["jen_pracovni"] or _pracovni(d, zeme)

    if povoleny_den(ted.date()) and od <= ted.time().replace(second=0, microsecond=0) <= do:
        return True, ted
    den = ted.date()
    if povoleny_den(den) and ted.time() < od:
        return False, dt.datetime.combine(den, od, PRAHA)
    for _ in range(30):
        den += dt.timedelta(days=1)
        if povoleny_den(den):
            return False, dt.datetime.combine(den, od, PRAHA)
    return False, dt.datetime.combine(den, od, PRAHA)
