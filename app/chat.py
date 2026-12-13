"""Chat s Claudem u poptávky: Claude vidí poptávku, parametry, části střechy a kalkulaci, radí a navrhuje změny.

Claude nic nemění sám. Navržené změny se uloží u odpovědi a provede je člověk jedním kliknutím – s oprávněním, které
by potřeboval i pro ruční změnu (parametry obchodník/technik, korekce a koeficienty technik). Konverzace je sdílená
týmem a je součástí poptávky.
"""
import json
import os

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import ai, auth
from . import kalkulace as kk
from . import poptavky as pp
from .engine import produkty

HISTORIE_ZPRAV = 30
MAX_DOTAZ = 4000

SYSTEM = """Jsi Claude, asistent technika a obchodníka firmy WOOD FORTE (dřevostavby, krovy, pergoly, carporty,
schodiště, dveře, nábytek a akustické obklady).
Pracuješ v kalkulační aplikaci nad jednou poptávkou. Níže máš aktuální data poptávky: zadání, parametry hlavní střechy
a dalších částí střechy (se zdrojem: ručně / formulář / e-mail / PD / přílohy AI) a kalkulaci (řádky interní kalkulace
s náklady, sekce s koeficienty zisku, položky nabídky pro klienta, kontrolní důvody).

Jak pracuješ:
- Odpovídej česky, věcně a stručně, jako zkušený kolega z výroby a rozpočtu. Čísla piš s jednotkami.
- Piš prostý text bez markdownu (žádné nadpisy, tabulky ani **tučné**); odrážky začínej „- “.
- Vysvětluj, odkud čísla v kalkulaci jsou (množství × (1 + prořez) × jednotková cena; sekce × koeficient).
- Když uživatel chce něco změnit nebo navrhuješ úpravu, NEPIŠ jen text – zavolej nástroj navrhni_zmeny se
  konkrétními změnami. Uživatel je uvidí jako tlačítka „Provést“ a sám rozhodne. Nikdy netvrď, že je změna hotová.
- Typy změn: parametr (hlavní střecha cast=1, další část cast=N), nová část střechy, korekce řádku kalkulace
  (množství, jednotková cena, vypnutí / zapnutí řádku – Zahrnout Ano/Ne, s důvodem), koeficient zisku sekce,
  text položky nabídky. Korekce, koeficienty a texty se týkají verze kalkulace v kontextu (jen neschválené verze).
- Ruční hodnoty technika (zdroj „ručně“) měň jen na výslovné přání.
- Pravidla kalkulace: prázdný počet montážníků = žádná montáž na stavbě (montáž, jeřáb, lešení, demontáž, četa);
  prázdný nájezd km = doprava čety se nepočítá; krytina se počítá jen při konkrétním typu a zaškrtnuté „Krytina
  vč. pokládky“. Návrh čety a km najdeš ve veličinách (osob_navrh, najezd_navrh) a v kontrolních důvodech.
- Do kalkulace patří jen to, co klient poptává. Když projekt obsahuje víc (např. krytinu), neber to jako zadání.
- Texty nabídky se skládají jen ze zahrnutých řádků; vypnutý řádek z popisu zmizí sám.
- Když něco nevíš nebo to v datech není, řekni to. Nic si nevymýšlej (ceny, rozměry, normy).
- Parametry a jejich povolené hodnoty:
{parametry}"""

NASTROJ = {
    "name": "navrhni_zmeny",
    "description": "Navrhne uživateli konkrétní změny poptávky nebo kalkulace. Uživatel je potvrdí nebo zamítne.",
    "input_schema": {
        "type": "object",
        "properties": {
            "zmeny": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "druh": {"type": "string", "enum": ["parametr", "cast", "korekce", "koeficient", "text_nabidky"]},
                        "cast": {"type": "integer", "description": "parametr: 1 = hlavní střecha, N = další část"},
                        "klic": {"type": "string", "description": "parametr: klíč parametru"},
                        "hodnota": {"type": "string", "description": "parametr: nová hodnota (prázdné = smazat); "
                                                                     "koeficient: číslo"},
                        "hodnoty": {"type": "object", "description": "cast: parametry nové části (nazev_casti, "
                                                                     "tvar_strechy, delka_mm, sirka_mm, …)"},
                        "kod": {"type": "string", "description": "korekce: kód řádku kalkulace (např. A04)"},
                        "mnozstvi": {"type": "number"}, "cena": {"type": "number", "description": "jednotková cena"},
                        "zahrnout": {"type": "boolean", "description": "korekce: false = vypnout řádek"},
                        "sekce": {"type": "string", "description": "koeficient: písmeno sekce"},
                        "cislo": {"type": "integer", "description": "text_nabidky: číslo položky nabídky"},
                        "popis": {"type": "string", "description": "text_nabidky: nový text položky"},
                        "duvod": {"type": "string", "description": "Proč – uloží se ke korekci a do historie"},
                    },
                    "required": ["druh"],
                },
            },
        },
        "required": ["zmeny"],
    },
}


# --- kontext pro Clauda

def _parametry_text(radky):
    return {k: {"hodnota": r["hodnota"], "zdroj": kk.zdroj_popis(r["zdroj"])} for k, r in radky.items()}


def kontext(conn, p, k):
    """Data poptávky a kalkulace pro Clauda (kompaktní JSON)."""
    z = pp.zakaznik(conn, p["zakaznik_id"])
    data = {
        "poptavka": {"cislo": p["cislo"], "kod_op": p["kod_op"], "produkt": pp.PRODUKTY.get(p["produkt"]),
                     "stav": pp.STAVY.get(p["stav"]), "zakaznik": z["nazev"], "misto": p["misto"],
                     "termin": p["termin"], "popis_od_klienta": p["popis"]},
        "hlavni_strecha_parametry": _parametry_text(kk.parametry(conn, p["id"])),
        "dalsi_casti_strechy": {str(n): _parametry_text(r) for n, r in kk.casti(conn, p["id"]).items()},
        "verze_kalkulace": [{"verze": r["verze"], "varianta": r["varianta"], "stav": kk.STAVY[r["stav"]],
                             "cena_bez_dph": float(r["cena"])} for r in kk.seznam(conn, p["id"])],
    }
    if k is not None:
        v = k["vysledek"]
        x = v["vypocet"]
        data["kalkulace_v_kontextu"] = {
            "verze": k["verze"], "varianta": k["varianta"], "stav": kk.STAVY[k["stav"]],
            "lze_upravit": k["stav"] in kk.UPRAVITELNE, "cenik_verze": k["cenik_verze"],
            "vystup": v["vystup"],
            "veliciny": ({kl: x.get(kl) for kl, _, _ in produkty.veliciny(p["produkt"])}
                         if produkty.veliciny(p["produkt"]) else
                         {kl: x.get(kl) for kl in ("plocha_st", "pudorys_st", "sklon", "m3_celkem", "m3_pd", "krok_ks",
                                                   "roztec", "hamb_ks", "nvaz", "osob", "osob_navrh", "najezd_navrh",
                                                   "mont_h", "mont_dny", "krytina_urcena", "pudorys",
                                                   "sloupy", "plocha_krytiny")}),
            "statika": {kl: val for kl, val in (x.get("statika") or {}).items()
                        if kl.endswith(("_b", "_h", "_mat", "_util", "_ok")) or kl in ("s_k", "stat_ok")} or None,
            "casti": x.get("casti"),
            "sekce": {s: {"nazev": d["nazev"], "naklad": round(d["naklad"]), "koeficient": d["koef"],
                          "koeficient_auto": d["koef_auto"], "cena": round(d["cena"])} for s, d in v["sekce"].items()},
            "radky": [{"kod": r["kod"], "nazev": r["nazev"], "cenik": r["cenik_id"], "mnozstvi": round(r["mnozstvi"], 3),
                       "mj": r["mj"], "prorez": r["prorez"], "cena": r["cena"], "naklad": round(r["naklad"]),
                       "zahrnout": r.get("zahrnout", True), "rucne": r["rucne"], "duvod": r.get("duvod") or None}
                      for r in v["polozky"] if r["naklad"] or r["rucne"] or r["mnozstvi"]],
            "nabidka": [{"cislo": r["cislo"], "nazev": r["nazev"], "cena": r["cena"], "zahrnout": r["zahrnout"],
                         "popis": r["popis"]} for r in v["nabidka"]],
            "minimalni_zisk": {"navyseni": round(v["souhrn"]["navyseni"]), "min_zisk": v["souhrn"]["min_zisk"]},
        }
    return data


def kalkulace_pro_kontext(conn, p, verze):
    if verze:
        return kk.kalkulace(conn, p, int(verze))
    return conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s ORDER BY verze DESC LIMIT 1",
                        (p["id"],)).fetchone()


def zpravy(conn, pid):
    return conn.execute(
        "SELECT c.*, coalesce(nullif(u.jmeno, ''), c.autor) AS autor_jmeno FROM chat_zprava c "
        "LEFT JOIN uzivatel u ON u.email = c.autor WHERE c.poptavka_id = %s ORDER BY c.id", (pid,)).fetchall()


# --- návrhy změn: kontrola a popis

def _cislo(h):
    try:
        return float(str(h).replace(",", ".").replace(" ", ""))
    except (TypeError, ValueError):
        return None


def _ocisti_navrhy(conn, p, k, zmeny):
    """Ponechá jen proveditelné návrhy a doplní jim čitelný popis. Vrací (návrhy, odmítnuté popisy)."""
    hlavni = kk.parametry(conn, p["id"])
    casti = kk.casti(conn, p["id"])
    radky = {r["kod"]: r for r in (k["vysledek"]["polozky"] if k else [])}
    sekce = k["vysledek"]["sekce"] if k else {}
    nabidka = {r["cislo"]: r for r in (k["vysledek"]["nabidka"] if k else [])}
    ok, spatne = [], []
    for z in zmeny or []:
        druh = z.get("druh")
        duvod = str(z.get("duvod") or "").strip()[:300]
        if druh == "parametr":
            cast = int(z.get("cast") or 1)
            klic, hodnota = z.get("klic"), str(z.get("hodnota") or "").strip()
            pole = produkty.definice(p["produkt"]).PARAMETRY if cast == 1 else kk.POLE_CASTI
            if klic not in pole or (cast != 1 and cast not in casti):
                spatne.append(f"parametr {klic} (část {cast})")
                continue
            par = pole[klic]
            if hodnota and par.typ == "volba" and hodnota not in par.volby:
                spatne.append(f"{par.popis}: neplatná volba „{hodnota}“")
                continue
            if hodnota and par.typ == "cislo":
                c = _cislo(hodnota)
                if c is None:
                    spatne.append(f"{par.popis}: „{hodnota}“ není číslo")
                    continue
                hodnota = f"{c:g}"
            if hodnota and par.typ == "anone":
                hodnota = "1" if hodnota.lower() in ("1", "ano", "true") else "0"
            stare = (hlavni if cast == 1 else casti[cast]).get(klic)
            kde = "" if cast == 1 else f"{kk.nazev_casti(cast, casti[cast])}: "
            ok.append({"druh": druh, "cast": cast, "klic": klic, "hodnota": hodnota, "duvod": duvod,
                       "popis": f"{kde}{par.popis}: {stare['hodnota'] if stare else '—'} → {hodnota or '— (smazat)'}"})
        elif druh == "cast":
            from .ai import _ocisti_casti
            c = _ocisti_casti([{**(z.get("hodnoty") or {}), "jistota": 1, "zdroj": "pd"}])
            if not c:
                spatne.append("nová část bez názvu")
                continue
            h = c[0]["hodnoty"]
            rozmer = f", {h['delka_mm']} × {h['sirka_mm']} mm" if c[0]["uplna"] else ", bez rozměrů"
            ok.append({"druh": druh, "hodnoty": h, "duvod": duvod,
                       "popis": f"Část střechy {h['nazev_casti']}: {h.get('tvar_strechy', '—')}{rozmer}"
                                + (f", {h['krytina']}" if h.get("krytina") else "")})
        elif druh in ("korekce", "koeficient", "text_nabidky"):
            if k is None:
                spatne.append("změna kalkulace bez kalkulace")
                continue
            if druh == "korekce":
                kod = str(z.get("kod") or "")
                if kod not in radky:
                    spatne.append(f"řádek {kod} v kalkulaci není")
                    continue
                zmena, casti_popisu = {}, []
                if z.get("mnozstvi") is not None and _cislo(z["mnozstvi"]) is not None:
                    zmena["mnozstvi"] = _cislo(z["mnozstvi"])
                    casti_popisu.append(f"množství {radky[kod]['mnozstvi']:.3g} → {zmena['mnozstvi']:g} {radky[kod]['mj']}")
                if z.get("cena") is not None and _cislo(z["cena"]) is not None:
                    zmena["cena"] = _cislo(z["cena"])
                    casti_popisu.append(f"cena {radky[kod]['cena']:g} → {zmena['cena']:g} Kč")
                if z.get("zahrnout") is not None:
                    zmena["vypnuto"] = not bool(z["zahrnout"])
                    casti_popisu.append("vypnout z kalkulace" if zmena["vypnuto"] else "znovu zahrnout")
                if not zmena:
                    spatne.append(f"korekce {kod} bez změny")
                    continue
                ok.append({"druh": druh, "verze": k["verze"], "kod": kod, "zmena": zmena, "duvod": duvod,
                           "popis": f"V{k['verze']} · {kod} {radky[kod]['nazev']}: " + ", ".join(casti_popisu)})
            elif druh == "koeficient":
                s, hodnota = str(z.get("sekce") or "").upper(), _cislo(z.get("hodnota"))
                if s not in sekce or hodnota is None or not 0.5 <= hodnota <= 5:
                    spatne.append(f"koeficient sekce {s}")
                    continue
                ok.append({"druh": druh, "verze": k["verze"], "sekce": s, "hodnota": hodnota, "duvod": duvod,
                           "popis": f"V{k['verze']} · koeficient sekce {s} {sekce[s]['nazev']}: "
                                    f"{sekce[s]['koef']:g} → {hodnota:g}"})
            else:
                cislo, popis = z.get("cislo"), str(z.get("popis") or "").strip()
                if cislo not in nabidka or not popis:
                    spatne.append(f"text položky nabídky {cislo}")
                    continue
                ok.append({"druh": druh, "verze": k["verze"], "cislo": cislo, "text": popis[:3000], "duvod": duvod,
                           "popis": f"V{k['verze']} · text položky {cislo} {nabidka[cislo]['nazev']}: „{popis[:90]}"
                                    + ("…“" if len(popis) > 90 else "“")})
        else:
            spatne.append(f"neznámý druh změny {druh}")
    for n in ok:
        n["stav"] = "navrzeno"
    return ok, spatne


# --- odeslání dotazu

def _historie_pro_api(zpravy_db):
    vysledek = []
    for z in zpravy_db[-HISTORIE_ZPRAV:]:
        if z["role"] == "uzivatel":
            text = f"[{z['autor_jmeno']}] {z['text']}"
        else:
            text = z["text"]
            if z["navrhy"]:
                text += "\n\n(Navržené změny: " + "; ".join(
                    f"{n['popis']} [{ {'navrzeno': 'čeká', 'provedeno': 'provedeno', 'zamitnuto': 'zamítnuto'}[n['stav']]}]"
                    for n in z["navrhy"]) + ")"
        role = "user" if z["role"] == "uzivatel" else "assistant"
        if vysledek and vysledek[-1]["role"] == role:          # API chce střídání rolí
            vysledek[-1]["content"] += "\n\n" + text
        else:
            vysledek.append({"role": role, "content": text})
    while vysledek and vysledek[0]["role"] != "user":
        vysledek.pop(0)
    return vysledek


def zavolej(system, zpravy_api):
    """Volání API (v testech se nahrazuje). Vrací (text, změny, metadata)."""
    import anthropic
    klient = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=180, max_retries=1)
    try:
        odp = klient.messages.create(model=ai.MODEL, max_tokens=4000, system=system, tools=[NASTROJ],
                                     tool_choice={"type": "auto"}, messages=zpravy_api)
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"Claude neodpověděl ({getattr(e, 'message', e)}). Zkuste to znovu.")
    text = "\n\n".join(b.text for b in odp.content if getattr(b, "type", "") == "text").strip()
    zmeny = []
    for b in odp.content:
        if getattr(b, "type", "") == "tool_use" and b.name == NASTROJ["name"]:
            zmeny += (b.input or {}).get("zmeny") or []
    return text, zmeny, {"model": odp.model, "vstup_tokenu": odp.usage.input_tokens,
                         "vystup_tokenu": odp.usage.output_tokens}


def odeslat(conn, u, p, text, verze=None):
    if not ai.zapnuto():
        raise HTTPException(status_code=503, detail="Claude zatím není nastavený (chybí API klíč).")
    text = (text or "").strip()[:MAX_DOTAZ]
    if not text:
        raise HTTPException(status_code=400, detail="Napište dotaz.")
    k = kalkulace_pro_kontext(conn, p, verze)
    conn.execute("INSERT INTO chat_zprava (poptavka_id, kalkulace_verze, role, autor, text) VALUES (%s, %s, 'uzivatel', "
                 "%s, %s)", (p["id"], k["verze"] if k else None, u["email"], text))
    system = SYSTEM.format(parametry=ai._popis_parametru(p["produkt"])) + "\n\nDATA POPTÁVKY (JSON):\n" + json.dumps(
        kontext(conn, p, k), ensure_ascii=False, default=str)
    if (u.get("jazyk") or "cs") == "sk":                 # národní prostředí uživatele
        system += "\n\nUživatel používá aplikaci ve slovenštině – odpovídej slovensky."
    odpoved, zmeny, meta = zavolej(system, _historie_pro_api(zpravy(conn, p["id"])))
    navrhy, spatne = _ocisti_navrhy(conn, p, k, zmeny)
    if spatne:
        odpoved += "\n\n(Některé návrhy nešly použít: " + "; ".join(spatne) + ".)"
    if not odpoved:
        odpoved = "Navrhuji tyto změny:" if navrhy else "(bez odpovědi)"
    conn.execute("INSERT INTO chat_zprava (poptavka_id, kalkulace_verze, role, autor, text, navrhy, meta) "
                 "VALUES (%s, %s, 'claude', 'claude', %s, %s, %s)",
                 (p["id"], k["verze"] if k else None, odpoved, Jsonb(navrhy), Jsonb(meta)))


# --- provedení návrhu

def _muze(u, druh):
    from . import prava
    if druh in ("korekce", "koeficient"):
        return prava.zvlastni(u, "korekce_kalkulace")
    return prava.smi(u, "kalkulace", "uprava")


def proved(conn, u, p, zprava_id, index, akce):
    z = conn.execute("SELECT * FROM chat_zprava WHERE id = %s AND poptavka_id = %s AND role = 'claude' FOR UPDATE",
                     (zprava_id, p["id"])).fetchone()
    if z is None or not 0 <= index < len(z["navrhy"]):
        raise HTTPException(status_code=404, detail="Návrh nenalezen.")
    navrhy = z["navrhy"]
    n = navrhy[index]
    if n["stav"] != "navrzeno":
        raise HTTPException(status_code=409, detail="Návrh už byl vyřízen.")
    if not _muze(u, n["druh"]):
        raise HTTPException(status_code=403, detail="Tuto změnu může provést jen technik.")
    zprava = "Návrh zamítnut"
    if akce == "provest":
        zprava = _proved(conn, u, p, n)
    n.update({"stav": "provedeno" if akce == "provest" else "zamitnuto", "kdo": u["email"]})
    conn.execute("UPDATE chat_zprava SET navrhy = %s WHERE id = %s", (Jsonb(navrhy), z["id"]))
    return zprava


def _proved(conn, u, p, n):
    kdo, popis_zdroje = u["email"], "chat s Claudem"
    duvod = n.get("duvod") or "návrh Clauda v chatu"
    if n["druh"] == "parametr":
        kk.uloz_parametry(conn, kdo, p, {n["klic"]: n["hodnota"]}, "technik", popis_zdroje=popis_zdroje, cast=n["cast"])
        return _prepocti_posledni(conn, kdo, p, "Parametr uložen")
    if n["druh"] == "cast":
        cislo, nova = kk.uloz_cast_z_navrhu(conn, kdo, p, n["hodnoty"], "technik", None, popis_zdroje)
        return _prepocti_posledni(conn, kdo, p, "Část střechy " + ("přidána" if nova else "doplněna"))
    k = kk.kalkulace(conn, p, n["verze"])
    if k["stav"] not in kk.UPRAVITELNE:
        raise HTTPException(status_code=409, detail=f"Kalkulace V{k['verze']} je schválená – založte novou verzi "
                                                    "a návrh zadejte znovu.")
    if n["druh"] == "korekce":
        korekce = dict(k["korekce"])
        kor = dict(korekce.get(n["kod"], {}))
        for klic in ("mnozstvi", "cena"):
            if klic in n["zmena"]:
                kor[klic] = n["zmena"][klic]
        if "vypnuto" in n["zmena"]:
            if n["zmena"]["vypnuto"]:
                kor["vypnuto"] = True
            else:
                kor.pop("vypnuto", None)
        kor["duvod"] = duvod
        if set(kor) == {"duvod"}:
            korekce.pop(n["kod"], None)
        else:
            korekce[n["kod"]] = kor
        kk.prepocitej(conn, kdo, p, k, korekce=korekce, duvod=f"chat: {duvod}")
    elif n["druh"] == "koeficient":
        koef = dict(k["koeficienty"])
        koef[n["sekce"]] = n["hodnota"]
        kk.prepocitej(conn, kdo, p, k, koeficienty=koef, duvod=f"chat: {duvod}")
    elif n["druh"] == "text_nabidky":
        nab = dict(k["nabidka_korekce"])
        auto = next(r["popis_auto"] for r in k["vysledek"]["nabidka"] if r["cislo"] == n["cislo"])
        nab[str(n["cislo"])] = {**nab.get(str(n["cislo"]), {}), "popis": n["text"], "popis_zaklad": auto}
        kk.prepocitej(conn, kdo, p, k, nabidka_korekce=nab, duvod=f"chat: {duvod}")
    pp.udalost(conn, p["id"], kdo, "zmena", f"Chat s Claudem – provedeno: {n['popis']}"
               + (f" ({n['duvod']})" if n.get("duvod") else ""))
    return f"Provedeno: {n['popis']}"


def _prepocti_posledni(conn, kdo, p, zprava):
    """Po změně parametrů přepočítá poslední verzi kalkulace, je-li neschválená."""
    k = conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s ORDER BY verze DESC LIMIT 1", (p["id"],)).fetchone()
    if k and k["stav"] in kk.UPRAVITELNE:
        try:
            kk.prepocitej(conn, kdo, p, k, aktualni_parametry=True)
            return f"{zprava}, kalkulace V{k['verze']} přepočtena"
        except HTTPException as e:
            return f"{zprava}; kalkulaci zatím nelze přepočítat ({e.detail})"
    return zprava + (" – pro novou cenu založte novou verzi kalkulace" if k else "")
