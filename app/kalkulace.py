"""Kalkulace poptávek: parametry poptávky, výpočet enginem nad aktuálním ceníkem, verze, korekce, schválení.

Pravidla:
- Kalkulace se ukládá jako verze s přesnými vstupy, korekcemi, číslem verze ceníku a celým výsledkem.
- Koncept (a „ke kontrole“) lze upravovat a přepočítat; schválená verze je uzavřená – změny = nová verze.
- Ruční korekce (množství, cena, prořez, název, koeficient sekce, texty nabídky) přežijí přepočet i novou verzi,
  dokud je technik nesmaže.
"""
from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit, cenik
from . import poptavky as pp
from .engine import krov
from .engine.krov_parametry import PARAMETRY, ZDROJE, na_vstupy

ENGINY = {"krov": krov}
STAVY = {"koncept": "Koncept", "ke_kontrole": "Ke kontrole", "schvaleno": "Schváleno", "odeslano": "Odesláno",
         "prijato": "Přijato"}
UPRAVITELNE = ("koncept", "ke_kontrole")


def engine_pro(produkt):
    e = ENGINY.get(produkt)
    if e is None:
        raise HTTPException(status_code=400, detail=f"Pro produkt „{pp.PRODUKTY.get(produkt, produkt)}“ zatím "
                                                    "kalkulace v aplikaci není.")
    return e


# --- číselníky pro engine

def ciselniky(conn, produkt):
    """Aktuální parametry, materiál a práce ve tvaru pro engine + číslo verze ceníku."""
    param = {}
    for r in conn.execute("SELECT klic, hodnota, hodnota_text FROM parametr WHERE do_verze IS NULL "
                          "AND produkt IN (%s, '*') ORDER BY produkt = '*' DESC", (produkt,)):
        param[r["klic"]] = float(r["hodnota"]) if r["hodnota"] is not None else r["hodnota_text"]
    if not param:
        raise HTTPException(status_code=400, detail=f"Chybí parametry produktu {produkt} – naimportujte list Parametry "
                                                    "šablony (Číselníky → Import).")
    material = {}
    for r in cenik.seznam(conn, cenik.MATERIAL):
        material[r["id"]] = {"cena_mj": float(r["cena_mj"]), "mj": r["mj"], "klic_volby": r["klic_volby"]}
    prace, nahradni = {}, {}
    for r in cenik.seznam(conn, cenik.PRACE):
        pouziti = (r["produkty"] or "").lower()
        hodi_se = not pouziti or "všechny" in pouziti or produkt in pouziti
        cil = prace if hodi_se else nahradni
        cil.setdefault(r["klic"], float(r["hodnota"]))
    for k, v in nahradni.items():
        prace.setdefault(k, v)
    if not material or not prace:
        raise HTTPException(status_code=400, detail="Ceník materiálu nebo pracnost je prázdná – naimportujte DB.")
    return param, material, prace, cenik.aktualni_verze(conn)


# --- parametry poptávky

def parametry(conn, pid):
    return {r["klic"]: r for r in conn.execute(
        "SELECT * FROM poptavka_parametr WHERE poptavka_id = %s AND cast_strechy = 1", (pid,))}


def uloz_parametry(conn, kdo, p, hodnoty, zdroj="technik", popis_zdroje=None, jistota=None):
    """hodnoty: klíč → text (prázdné = smazat); zdroj: text nebo klíč → zdroj; jistota: klíč → 0–1. Vrací změny."""
    jistota = jistota or {}
    stare = parametry(conn, p["id"])
    zmeny = []
    for klic, hodnota in hodnoty.items():
        if klic not in PARAMETRY:
            continue
        hodnota = (hodnota or "").strip()
        z = zdroj[klic] if isinstance(zdroj, dict) else zdroj
        puvodni = stare.get(klic)
        if not hodnota:
            if puvodni:
                conn.execute("DELETE FROM poptavka_parametr WHERE poptavka_id = %s AND cast_strechy = 1 AND klic = %s",
                             (p["id"], klic))
                zmeny.append((klic, puvodni["hodnota"], ""))
            continue
        if puvodni and puvodni["hodnota"] == hodnota and puvodni["zdroj"] == z:
            continue
        conn.execute(
            "INSERT INTO poptavka_parametr (poptavka_id, klic, hodnota, zdroj, jistota, autor) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (poptavka_id, cast_strechy, klic) DO UPDATE SET hodnota = EXCLUDED.hodnota, "
            "zdroj = EXCLUDED.zdroj, jistota = EXCLUDED.jistota, autor = EXCLUDED.autor, zmeneno = now()",
            (p["id"], klic, hodnota, z, jistota.get(klic), kdo))
        if not puvodni or puvodni["hodnota"] != hodnota:
            zmeny.append((klic, puvodni["hodnota"] if puvodni else "", hodnota))
    if zmeny:
        text = "Parametry" + (f" ({popis_zdroje})" if popis_zdroje else "") + ": " + "; ".join(
            f"{PARAMETRY[k].popis}: {a or '—'} → {b or '—'}" for k, a, b in zmeny[:15])
        if len(zmeny) > 15:
            text += f" … a dalších {len(zmeny) - 15}"
        pp.udalost(conn, p["id"], kdo, "zmena", text)
        audit.zapis(conn, kdo, "poptavka", p["cislo"], "zmena", {"parametry": {k: a for k, a, _ in zmeny}},
                    {"parametry": {k: b for k, _, b in zmeny}})
        conn.execute("UPDATE poptavka SET zmeneno = now() WHERE id = %s", (p["id"],))
    return zmeny


# --- výpočet a verze

def _vypocti(conn, p, korekce, koeficienty, nabidka_korekce):
    eng = engine_pro(p["produkt"])
    param, material, prace, cv = ciselniky(conn, p["produkt"])
    pars = parametry(conn, p["id"])
    vstupy = na_vstupy({k: r["hodnota"] for k, r in pars.items()})
    if not vstupy.get("delka_mm") or not vstupy.get("sirka_mm"):
        raise HTTPException(status_code=400, detail="Pro výpočet vyplňte aspoň délku a šířku objektu.")
    ai_doplneno = sum(1 for r in pars.values() if r["zdroj"] == "ai")      # jako matice: hodnoty jen z příloh (AI)
    vysledek = eng.spocitej(vstupy, param, material, prace, korekce=korekce, koeficienty=koeficienty,
                            nabidka_korekce={int(k): v for k, v in (nabidka_korekce or {}).items()},
                            ai_doplneno=ai_doplneno)
    return vstupy, vysledek, cv


def _stav_po_vypoctu(vysledek):
    return "ke_kontrole" if vysledek["vystup"]["kontrola_nutna"] else "koncept"


def zaloz_verzi(conn, kdo, p, korekce=None, koeficienty=None, nabidka_korekce=None, porovnani=None,
                poznamka="", varianta=""):
    korekce, koeficienty, nabidka_korekce = korekce or {}, koeficienty or {}, nabidka_korekce or {}
    vstupy, v, cv = _vypocti(conn, p, korekce, koeficienty, nabidka_korekce)
    conn.execute("SELECT pg_advisory_xact_lock(4711_0002, %s)", (p["id"],))
    cislo = conn.execute("SELECT coalesce(max(verze), 0) + 1 AS n FROM kalkulace WHERE poptavka_id = %s",
                         (p["id"],)).fetchone()["n"]
    k = conn.execute(
        "INSERT INTO kalkulace (poptavka_id, verze, varianta, produkt, stav, cenik_verze, vstupy, korekce, koeficienty, "
        "nabidka_korekce, vysledek, cena, naklady, kontrola, porovnani, poznamka, vytvoril) VALUES "
        "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (p["id"], cislo, varianta, p["produkt"], _stav_po_vypoctu(v), cv, Jsonb(vstupy), Jsonb(korekce),
         Jsonb(koeficienty), Jsonb(nabidka_korekce), Jsonb(v), v["vystup"]["cena_bez_dph"],
         round(v["souhrn"]["naklady"], 2), v["vystup"]["kontrola_duvod"], Jsonb(porovnani) if porovnani else None,
         poznamka, kdo)).fetchone()
    pp.udalost(conn, p["id"], kdo, "zmena",
               f"Kalkulace V{cislo}: {round(v['vystup']['cena_bez_dph']):,} Kč bez DPH (ceník verze {cv})".replace(",", " ")
               + (f" – {poznamka}" if poznamka else ""))
    if p["stav"] == "nova":
        pp.poptavka_stav(conn, kdo, p["cislo"], "v_reseni")
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{cislo}", "zalozeni", None,
                {"cena": v["vystup"]["cena_bez_dph"], "cenik_verze": cv, "korekci": len(korekce)})
    return k


def kalkulace(conn, p, verze):
    k = conn.execute("SELECT * FROM kalkulace WHERE poptavka_id = %s AND verze = %s", (p["id"], verze)).fetchone()
    if k is None:
        raise HTTPException(status_code=404, detail="Verze kalkulace nenalezena.")
    return k


def seznam(conn, pid):
    return conn.execute("SELECT id, verze, varianta, stav, cena, naklady, kontrola, cenik_verze, vytvoril, vytvoreno, "
                        "schvalil, schvaleno FROM kalkulace WHERE poptavka_id = %s ORDER BY verze DESC", (pid,)).fetchall()


def prepocitej(conn, kdo, p, k, korekce=None, koeficienty=None, nabidka_korekce=None, duvod=""):
    """Přepočítá koncept s aktuálními parametry a ceníkem (a případně novými korekcemi)."""
    if k["stav"] not in UPRAVITELNE:
        raise HTTPException(status_code=409, detail="Schválenou kalkulaci nelze měnit – založte novou verzi.")
    korekce = k["korekce"] if korekce is None else korekce
    koeficienty = k["koeficienty"] if koeficienty is None else koeficienty
    nabidka_korekce = k["nabidka_korekce"] if nabidka_korekce is None else nabidka_korekce
    vstupy, v, cv = _vypocti(conn, p, korekce, koeficienty, nabidka_korekce)
    conn.execute(
        "UPDATE kalkulace SET vstupy = %s, korekce = %s, koeficienty = %s, nabidka_korekce = %s, vysledek = %s, "
        "cena = %s, naklady = %s, kontrola = %s, cenik_verze = %s, stav = %s, prepocteno = now() WHERE id = %s",
        (Jsonb(vstupy), Jsonb(korekce), Jsonb(koeficienty), Jsonb(nabidka_korekce), Jsonb(v),
         v["vystup"]["cena_bez_dph"], round(v["souhrn"]["naklady"], 2), v["vystup"]["kontrola_duvod"], cv,
         _stav_po_vypoctu(v), k["id"]))
    if float(k["cena"]) != v["vystup"]["cena_bez_dph"] or k["korekce"] != korekce:
        audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena",
                    {"cena": float(k["cena"]), "korekce": k["korekce"]},
                    {"cena": v["vystup"]["cena_bez_dph"], "korekce": korekce, "duvod": duvod})
    return v


def schval(conn, kdo, p, k):
    if k["stav"] not in UPRAVITELNE:
        raise HTTPException(status_code=409, detail="Tuto verzi už nelze schválit.")
    prepocitej(conn, kdo, p, k)          # schvaluje se vždy čerstvý výpočet
    k = kalkulace(conn, p, k["verze"])
    conn.execute("UPDATE kalkulace SET stav = 'schvaleno', schvalil = %s, schvaleno = now() WHERE id = %s",
                 (kdo, k["id"]))
    pp.udalost(conn, p["id"], kdo, "stav",
               f"Kalkulace V{k['verze']} schválena: {round(float(k['cena'])):,} Kč bez DPH".replace(",", " "))
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena", {"stav": k["stav"]},
                {"stav": "schvaleno"})


def nova_verze(conn, kdo, p, k, poznamka="", varianta=None):
    """Nová verze z existující: stejné ruční korekce a texty, aktuální parametry a ceník."""
    nova = zaloz_verzi(conn, kdo, p, k["korekce"], k["koeficienty"], k["nabidka_korekce"],
                       poznamka=poznamka or f"z verze V{k['verze']}", varianta=k["varianta"] if varianta is None else varianta)
    if k.get("nabidka_texty"):
        conn.execute("UPDATE kalkulace SET nabidka_texty = %s WHERE id = %s", (Jsonb(k["nabidka_texty"]), nova["id"]))
    return nova


def zdroj_popis(z):
    return ZDROJE.get(z, z)


# --- porovnání verzí

def _rozdil(a, b):
    return (b or 0) - (a or 0)


def porovnej(ka, kb):
    """Porovnání dvou verzí kalkulace: parametry, položky nabídky, sekce (náklady, cena, marže) a řádky."""
    va, vb = ka["vysledek"], kb["vysledek"]
    from .engine.krov_parametry import PARAMETRY as P
    parametry = []
    for klic in sorted(set(ka["vstupy"]) | set(kb["vstupy"]), key=lambda x: list(P).index(x) if x in P else 999):
        a, b = ka["vstupy"].get(klic), kb["vstupy"].get(klic)
        if klic in P and a != b:
            parametry.append({"klic": klic, "popis": P[klic].popis, "a": a, "b": b})
    nab_a = {r["cislo"]: r for r in va["nabidka"]}
    nabidka = []
    for r in vb["nabidka"]:
        a = nab_a.get(r["cislo"], {})
        ca = a.get("cena", 0) if a.get("zahrnout") else 0
        cb = r["cena"] if r["zahrnout"] else 0
        nabidka.append({"cislo": r["cislo"], "nazev": r["nazev"], "a": ca, "b": cb, "rozdil": cb - ca,
                        "popis_zmenen": a.get("popis") != r["popis"]})
    sekce = []
    for pismeno, sb in vb["sekce"].items():
        sa = va["sekce"].get(pismeno, {"naklad": 0, "cena": 0, "koef": sb["koef"]})
        marze = lambda s: (s["cena"] - s["naklad"]) / s["cena"] if s["cena"] else 0  # noqa: E731
        sekce.append({"pismeno": pismeno, "nazev": sb["nazev"], "naklad_a": sa["naklad"], "naklad_b": sb["naklad"],
                      "cena_a": sa["cena"], "cena_b": sb["cena"], "koef_a": sa["koef"], "koef_b": sb["koef"],
                      "marze_a": marze(sa), "marze_b": marze(sb), "rozdil": sb["cena"] - sa["cena"]})
    radky_a = {r["kod"]: r for r in va["polozky"]}
    radky = []
    for r in vb["polozky"]:
        a = radky_a.get(r["kod"])
        if a is None:
            continue
        zmena = (abs(a["mnozstvi"] - r["mnozstvi"]) > 1e-9 or abs(a["cena"] - r["cena"]) > 1e-9
                 or abs(a["prorez"] - r["prorez"]) > 1e-9 or a["nazev"] != r["nazev"])
        if zmena or abs(a["naklad"] - r["naklad"]) > 0.005:
            radky.append({"kod": r["kod"], "sekce": r["sekce"], "nazev": r["nazev"], "mj": r["mj"],
                          "mnozstvi_a": a["mnozstvi"], "mnozstvi_b": r["mnozstvi"], "cena_a": a["cena"], "cena_b": r["cena"],
                          "naklad_a": a["naklad"], "naklad_b": r["naklad"], "rozdil": r["naklad"] - a["naklad"],
                          "duvod": r.get("duvod") or ("ruční korekce" if r["rucne"] and not a["rucne"] else "")})
    sa, sb = va["souhrn"], vb["souhrn"]
    ca, cb = va["vystup"]["cena_bez_dph"], vb["vystup"]["cena_bez_dph"]
    souhrn = {"cena_a": ca, "cena_b": cb, "rozdil": cb - ca, "rozdil_pct": (cb - ca) / ca if ca else 0,
              "naklady_a": sa["naklady"], "naklady_b": sb["naklady"],
              "zisk_a": va["vystup"]["hruby_zisk_pct"], "zisk_b": vb["vystup"]["hruby_zisk_pct"],
              "cenik_a": ka["cenik_verze"], "cenik_b": kb["cenik_verze"]}
    return {"parametry": parametry, "nabidka": nabidka, "sekce": sekce, "radky": radky, "souhrn": souhrn}
