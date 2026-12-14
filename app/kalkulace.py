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
from .engine import produkty
from .engine.krov_parametry import CAST_KLICE, CAST_PARAMETRY, NAZEV_HLAVNI, ZDROJE

POLE_CASTI = {par.klic: par for par in CAST_PARAMETRY}

ENGINY = produkty.ENGINY
STAVY = {"koncept": "Koncept", "ke_kontrole": "Ke kontrole", "schvaleno": "Schváleno", "odeslano": "Odesláno",
         "prijato": "Přijato", "zamitnuto": "Zamítnuto"}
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


def zkusebni_vypocet(conn, produkt):
    """Kontrola číselníků výrobku: počet parametrů v aktuálním ceníku a výpočet vzorové poptávky."""
    n = conn.execute("SELECT count(*) AS n FROM parametr WHERE do_verze IS NULL AND produkt = %s",
                     (produkt,)).fetchone()["n"]
    definice = produkty.definice(produkt)
    vysledek = {"parametru": n, "vzor": getattr(definice, "VZOR_POPIS", "")}
    try:
        param, material, prace, cv = ciselniky(conn, produkt)

        class Sledovane(dict):
            chybejici = set()
        sledovane = Sledovane(param)
        sledovane.chybejici = set()
        v = produkty.engine(produkt).spocitej(dict(definice.VZOR), sledovane, material, prace)
        vysledek.update(ok=True, cena=v["vystup"]["cena_bez_dph"], cenik_verze=cv,
                        chybi_parametry=sorted(sledovane.chybejici),
                        chybi_ceny=v["souhrn"]["chybi_ceny"], kontrola=v["vystup"]["kontrola_duvod"],
                        chybi=[r["nazev"] for r in v["polozky"] if r["cenik_id"] == "chybí"])
    except HTTPException as e:
        vysledek.update(ok=False, chyba=e.detail)
    except Exception as e:  # noqa: BLE001  – chybějící klíč pracnosti apod. ukázat adminovi, ne spadnout
        vysledek.update(ok=False, chyba=f"{type(e).__name__}: {e}")
    return vysledek


# --- parametry poptávky

def parametry(conn, pid, cast=1):
    return {r["klic"]: r for r in conn.execute(
        "SELECT * FROM poptavka_parametr WHERE poptavka_id = %s AND cast_strechy = %s", (pid, cast))}


def casti(conn, pid):
    """Další části střechy (2, 3, …): číslo části → klíč → řádek parametru."""
    vysledek = {}
    for r in conn.execute("SELECT * FROM poptavka_parametr WHERE poptavka_id = %s AND cast_strechy > 1 "
                          "ORDER BY cast_strechy", (pid,)):
        vysledek.setdefault(r["cast_strechy"], {})[r["klic"]] = r
    return vysledek


def nazev_casti(cislo, radky):
    r = radky.get("nazev_casti")
    return r["hodnota"] if r else (NAZEV_HLAVNI if cislo == 1 else f"Část {cislo}")


def pridej_cast(conn, kdo, p, nazev="", predvyplnit=True):
    conn.execute("SELECT pg_advisory_xact_lock(4711_0003, %s)", (p["id"],))
    cislo = conn.execute("SELECT greatest(coalesce(max(cast_strechy), 1), 1) + 1 AS n FROM poptavka_parametr "
                         "WHERE poptavka_id = %s", (p["id"],)).fetchone()["n"]
    hlavni = parametry(conn, p["id"])
    hodnoty = {"nazev_casti": nazev or f"Část {cislo}"}
    if predvyplnit and "sklon_st" in hlavni:                   # rozumný začátek: sklon jako hlavní (krytina prázdná = jako hlavní)
        hodnoty["sklon_st"] = hlavni["sklon_st"]["hodnota"]
    uloz_parametry(conn, kdo, p, hodnoty, cast=cislo)
    return cislo


def uloz_cast_z_navrhu(conn, kdo, p, hodnoty, zdroj, jistota, popis_zdroje):
    """Část střechy navržená z podkladů: část se stejným názvem doplní (ruční hodnoty technika nepřepíše),
    jinak založí novou. Vrací (číslo části, nová?)."""
    nazev = hodnoty["nazev_casti"].strip()
    cislo = next((n for n, radky in casti(conn, p["id"]).items()
                  if nazev_casti(n, radky).strip().lower() == nazev.lower()), None)
    nova = cislo is None
    if nova:
        cislo = pridej_cast(conn, kdo, p, nazev, predvyplnit=False)
    stare = parametry(conn, p["id"], cislo)
    k_ulozeni = {k: h for k, h in hodnoty.items()
                 if k != "nazev_casti" and not (k in stare and stare[k]["zdroj"] == "technik")}
    uloz_parametry(conn, kdo, p, k_ulozeni, zdroj, popis_zdroje=popis_zdroje,
                   jistota={k: jistota for k in k_ulozeni}, cast=cislo)
    return cislo, nova


def smaz_cast(conn, kdo, p, cislo):
    if cislo <= 1:
        raise HTTPException(status_code=400, detail="Hlavní střechu nelze smazat.")
    stare = parametry(conn, p["id"], cislo)
    if not stare:
        raise HTTPException(status_code=404, detail="Část střechy nenalezena.")
    conn.execute("DELETE FROM poptavka_parametr WHERE poptavka_id = %s AND cast_strechy = %s", (p["id"], cislo))
    nazev = nazev_casti(cislo, stare)
    pp.udalost(conn, p["id"], kdo, "zmena", f"Smazána část střechy {nazev}")
    audit.zapis(conn, kdo, "poptavka", p["cislo"], "zmena", {"cast": cislo, "parametry": {
        k: r["hodnota"] for k, r in stare.items()}}, None)
    conn.execute("UPDATE poptavka SET zmeneno = now() WHERE id = %s", (p["id"],))


def uloz_parametry(conn, kdo, p, hodnoty, zdroj="technik", popis_zdroje=None, jistota=None, cast=1):
    """hodnoty: klíč → text (prázdné = smazat); zdroj: text nebo klíč → zdroj; jistota: klíč → 0–1. Vrací změny.

    cast: 1 = hlavní střecha (všechny parametry), 2+ = další část (jen geometrie, krytina a název)."""
    jistota = jistota or {}
    povolene = produkty.definice(p["produkt"]).PARAMETRY if cast == 1 else POLE_CASTI
    stare = parametry(conn, p["id"], cast)
    zmeny = []
    for klic, hodnota in hodnoty.items():
        if klic not in povolene:
            continue
        hodnota = (hodnota or "").strip()
        z = zdroj[klic] if isinstance(zdroj, dict) else zdroj
        puvodni = stare.get(klic)
        if not hodnota:
            if puvodni:
                conn.execute("DELETE FROM poptavka_parametr WHERE poptavka_id = %s AND cast_strechy = %s AND klic = %s",
                             (p["id"], cast, klic))
                zmeny.append((klic, puvodni["hodnota"], ""))
            continue
        if puvodni and puvodni["hodnota"] == hodnota and puvodni["zdroj"] == z:
            continue
        conn.execute(
            "INSERT INTO poptavka_parametr (poptavka_id, cast_strechy, klic, hodnota, zdroj, jistota, autor) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (poptavka_id, cast_strechy, klic) DO UPDATE SET hodnota = EXCLUDED.hodnota, "
            "zdroj = EXCLUDED.zdroj, jistota = EXCLUDED.jistota, autor = EXCLUDED.autor, zmeneno = now()",
            (p["id"], cast, klic, hodnota, z, jistota.get(klic), kdo))
        if not puvodni or puvodni["hodnota"] != hodnota:
            zmeny.append((klic, puvodni["hodnota"] if puvodni else "", hodnota))
    if zmeny:
        kde = "" if cast == 1 else f" části {nazev_casti(cast, parametry(conn, p['id'], cast))}"
        text = "Parametry" + kde + (f" ({popis_zdroje})" if popis_zdroje else "") + ": " + "; ".join(
            f"{povolene[k].popis}: {a or '—'} → {b or '—'}" for k, a, b in zmeny[:15])
        if len(zmeny) > 15:
            text += f" … a dalších {len(zmeny) - 15}"
        pp.udalost(conn, p["id"], kdo, "zmena", text)
        stare_a = {"parametry": {k: a for k, a, _ in zmeny}}
        nove_a = {"parametry": {k: b for k, _, b in zmeny}}
        if cast != 1:
            stare_a["cast"] = nove_a["cast"] = cast
        audit.zapis(conn, kdo, "poptavka", p["cislo"], "zmena", stare_a, nove_a)
        conn.execute("UPDATE poptavka SET zmeneno = now() WHERE id = %s", (p["id"],))
    return zmeny


# --- výpočet a verze

NAJEZD_AUTO = "_najezd_auto"          # značka ve vstupech verze: nájezd čety dopočten ze vzdálenosti


def vstupy_z_parametru(conn, p):
    """Vstupy enginu z aktuálních parametrů poptávky (bez dopočtů), pro srovnání s uloženou verzí."""
    definice = produkty.definice(p["produkt"])
    vstupy = definice.na_vstupy({k: r["hodnota"] for k, r in parametry(conn, p["id"]).items()})
    for cislo, radky in (casti(conn, p["id"]) if definice.CASTI else {}).items():
        c = definice.na_vstupy({k: r["hodnota"] for k, r in radky.items()},
                               povolene=set(CAST_KLICE) | {"nazev_casti"})
        c.setdefault("nazev_casti", nazev_casti(cislo, radky))
        vstupy.setdefault("casti", []).append(c)
    return vstupy


def _bez_dopoctu(vstupy):
    v = dict(vstupy or {})
    if v.pop(NAJEZD_AUTO, None):
        v.pop("najezd_km", None)
    return v


def parametry_zmeneny(conn, p, k):
    """Liší se aktuální parametry poptávky od vstupů, se kterými byla verze spočtena? Vrací seznam klíčů."""
    ted, verze = vstupy_z_parametru(conn, p), _bez_dopoctu(k["vstupy"])
    klice = sorted(set(ted) | set(verze))
    return [x for x in klice if (ted.get(x) if ted.get(x) not in ("", None) else None)
            != (verze.get(x) if verze.get(x) not in ("", None) else None)]


def _vypocti(conn, p, korekce, koeficienty, nabidka_korekce, volne=None, vstupy_verze=None):
    """Výpočet. vstupy_verze = vstupy uložené verze (úprava korekcí, textů, schválení); jinak aktuální parametry."""
    eng = engine_pro(p["produkt"])
    param, material, prace, cv = ciselniky(conn, p["produkt"])
    pars = parametry(conn, p["id"])
    definice = produkty.definice(p["produkt"])
    if vstupy_verze is not None:
        vstupy = _bez_dopoctu(vstupy_verze)
        dalsi = vstupy.pop("casti", None) or []
    else:
        vstupy = definice.na_vstupy({k: r["hodnota"] for k, r in pars.items()})
        dalsi = None
    povinne = getattr(definice, "POVINNE", ("delka_mm", "sirka_mm"))
    if any(not vstupy.get(k) for k in povinne):
        raise HTTPException(status_code=400, detail="Pro výpočet vyplňte aspoň délku a šířku objektu.")
    if dalsi is None:
        dalsi = []
        for cislo, radky in (casti(conn, p["id"]) if definice.CASTI else {}).items():
            c = definice.na_vstupy({k: r["hodnota"] for k, r in radky.items()},
                                   povolene=set(CAST_KLICE) | {"nazev_casti"})
            if not c.get("delka_mm") or not c.get("sirka_mm"):
                raise HTTPException(status_code=400, detail=f"Část střechy „{nazev_casti(cislo, radky)}“: vyplňte "
                                                            "délku a šířku, nebo část smažte.")
            c.setdefault("nazev_casti", nazev_casti(cislo, radky))
            dalsi.append(c)
    if dalsi:
        vstupy["casti"] = dalsi
    ai_doplneno = sum(1 for r in pars.values() if r["zdroj"] == "ai")      # jako matice: hodnoty jen z příloh (AI)
    najezd_auto = False
    if "najezd_km" in definice.PARAMETRY and not vstupy.get("najezd_km") and vstupy.get("vzdalenost_km"):
        # nájezd čety ze vzdálenosti: potřebuje dny montáže, proto dvakrát
        x = eng.spocitej(vstupy, param, material, prace, korekce=korekce, koeficienty=koeficienty)["vypocet"]
        if x.get("ceta", 1) and x.get("mont_dny"):
            from .mapy import najezd_ceta
            vstupy["najezd_km"] = najezd_ceta(vstupy["vzdalenost_km"], x["mont_dny"], vstupy.get("ubytovani") == 1)
            najezd_auto = True
    vysledek = eng.spocitej(vstupy, param, material, prace, korekce=korekce, koeficienty=koeficienty,
                            nabidka_korekce={int(k): v for k, v in (nabidka_korekce or {}).items() if str(k).isdigit()},
                            ai_doplneno=ai_doplneno)
    from .volne_polozky import pridej
    pridej(vysledek, volne or [])
    if najezd_auto:
        vstupy = {**vstupy, NAJEZD_AUTO: 1}
    return vstupy, vysledek, cv


def _stav_po_vypoctu(vysledek):
    return "ke_kontrole" if vysledek["vystup"]["kontrola_nutna"] else "koncept"


def zaloz_verzi(conn, kdo, p, korekce=None, koeficienty=None, nabidka_korekce=None, porovnani=None,
                poznamka="", varianta="", volne=None):
    korekce, koeficienty, nabidka_korekce, volne = korekce or {}, koeficienty or {}, nabidka_korekce or {}, volne or []
    vstupy, v, cv = _vypocti(conn, p, korekce, koeficienty, nabidka_korekce, volne)
    conn.execute("SELECT pg_advisory_xact_lock(4711_0002, %s)", (p["id"],))
    cislo = conn.execute("SELECT coalesce(max(verze), 0) + 1 AS n FROM kalkulace WHERE poptavka_id = %s",
                         (p["id"],)).fetchone()["n"]
    k = conn.execute(
        "INSERT INTO kalkulace (poptavka_id, verze, varianta, produkt, stav, cenik_verze, vstupy, korekce, koeficienty, "
        "nabidka_korekce, vysledek, cena, naklady, kontrola, porovnani, poznamka, vytvoril, volne_polozky) VALUES "
        "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (p["id"], cislo, varianta, p["produkt"], _stav_po_vypoctu(v), cv, Jsonb(vstupy), Jsonb(korekce),
         Jsonb(koeficienty), Jsonb(nabidka_korekce), Jsonb(v), v["vystup"]["cena_bez_dph"],
         round(v["souhrn"]["naklady"], 2), v["vystup"]["kontrola_duvod"], Jsonb(porovnani) if porovnani else None,
         poznamka, kdo, Jsonb(volne))).fetchone()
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
                        "schvalil, schvaleno, zamitnuti_duvod FROM kalkulace WHERE poptavka_id = %s ORDER BY verze DESC", (pid,)).fetchall()


def prepocitej(conn, kdo, p, k, korekce=None, koeficienty=None, nabidka_korekce=None, duvod="", volne=None,
               aktualni_parametry=False):
    """Přepočítá koncept s aktuálním ceníkem (a případně novými korekcemi). Parametry: aktualni_parametry=True →
    aktuální parametry poptávky (tlačítko Přepočítat, změna parametrů), jinak vstupy této verze – úprava korekcí,
    textů nebo schválení jedné varianty tak nepřevezme parametry rozpracované jiné varianty."""
    if k["stav"] not in UPRAVITELNE:
        raise HTTPException(status_code=409, detail="Schválenou kalkulaci nelze měnit – založte novou verzi.")
    korekce = k["korekce"] if korekce is None else korekce
    koeficienty = k["koeficienty"] if koeficienty is None else koeficienty
    nabidka_korekce = k["nabidka_korekce"] if nabidka_korekce is None else nabidka_korekce
    puvodni_volne = k.get("volne_polozky") or []
    volne = puvodni_volne if volne is None else volne
    vstupy, v, cv = _vypocti(conn, p, korekce, koeficienty, nabidka_korekce, volne,
                             vstupy_verze=None if aktualni_parametry or not k.get("vstupy") else k["vstupy"])
    conn.execute(
        "UPDATE kalkulace SET vstupy = %s, korekce = %s, koeficienty = %s, nabidka_korekce = %s, vysledek = %s, "
        "cena = %s, naklady = %s, kontrola = %s, cenik_verze = %s, stav = %s, volne_polozky = %s, prepocteno = now() "
        "WHERE id = %s",
        (Jsonb(vstupy), Jsonb(korekce), Jsonb(koeficienty), Jsonb(nabidka_korekce), Jsonb(v),
         v["vystup"]["cena_bez_dph"], round(v["souhrn"]["naklady"], 2), v["vystup"]["kontrola_duvod"], cv,
         _stav_po_vypoctu(v), Jsonb(volne), k["id"]))
    if float(k["cena"]) != v["vystup"]["cena_bez_dph"] or k["korekce"] != korekce or puvodni_volne != volne:
        audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena",
                    {"cena": float(k["cena"]), "korekce": k["korekce"], "volne_polozky": puvodni_volne},
                    {"cena": v["vystup"]["cena_bez_dph"], "korekce": korekce, "volne_polozky": volne, "duvod": duvod})
    return v


def schval(conn, kdo, p, k):
    if k["stav"] not in UPRAVITELNE:
        raise HTTPException(status_code=409, detail="Tuto verzi už nelze schválit.")
    prepocitej(conn, kdo, p, k)          # schvaluje se čerstvý výpočet (aktuální ceník) se vstupy této verze
    k = kalkulace(conn, p, k["verze"])
    conn.execute("UPDATE kalkulace SET stav = 'schvaleno', schvalil = %s, schvaleno = now() WHERE id = %s",
                 (kdo, k["id"]))
    pp.udalost(conn, p["id"], kdo, "stav",
               f"Kalkulace V{k['verze']} schválena: {round(float(k['cena'])):,} Kč bez DPH".replace(",", " "))
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena", {"stav": k["stav"]},
                {"stav": "schvaleno"})


def zamitni(conn, kdo, p, k, duvod):
    """Zamítnutá varianta: zůstane v historii, ale nejde upravit, schválit, odeslat ani přijmout. Jde vrátit."""
    duvod = (duvod or "").strip()
    if not duvod:
        raise HTTPException(status_code=400, detail="Napište důvod zamítnutí.")
    if k["stav"] in ("prijato", "zamitnuto"):
        raise HTTPException(status_code=409, detail="Přijatou ani už zamítnutou verzi nelze zamítnout.")
    conn.execute("UPDATE kalkulace SET stav_pred_zamitnutim = stav, stav = 'zamitnuto', zamitl = %s, zamitnuto = now(), "
                 "zamitnuti_duvod = %s WHERE id = %s", (kdo, duvod[:500], k["id"]))
    nazev = f"V{k['verze']}" + (f" ({k['varianta']})" if k.get("varianta") else "")
    pp.udalost(conn, p["id"], kdo, "stav", f"Kalkulace {nazev} zamítnuta: {duvod[:300]}")
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zamitnuti", {"stav": k["stav"]},
                {"stav": "zamitnuto", "duvod": duvod[:500]})


def vrat_zamitnutou(conn, kdo, p, k):
    if k["stav"] != "zamitnuto":
        raise HTTPException(status_code=409, detail="Verze není zamítnutá.")
    stav = k.get("stav_pred_zamitnutim") or "koncept"
    conn.execute("UPDATE kalkulace SET stav = %s, stav_pred_zamitnutim = NULL, zamitl = NULL, zamitnuto = NULL, "
                 "zamitnuti_duvod = NULL WHERE id = %s", (stav, k["id"]))
    pp.udalost(conn, p["id"], kdo, "stav", f"Zamítnutí kalkulace V{k['verze']} zrušeno – vrácena do stavu {STAVY[stav]}")
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena", {"stav": "zamitnuto"}, {"stav": stav})


def nova_verze(conn, kdo, p, k, poznamka="", varianta=None):
    """Nová verze z existující: stejné ruční korekce a texty, aktuální parametry a ceník."""
    nova = zaloz_verzi(conn, kdo, p, k["korekce"], k["koeficienty"], k["nabidka_korekce"],
                       poznamka=poznamka or f"z verze V{k['verze']}", varianta=k["varianta"] if varianta is None else varianta,
                       volne=k.get("volne_polozky") or [])
    if k.get("nabidka_texty"):
        conn.execute("UPDATE kalkulace SET nabidka_texty = %s WHERE id = %s", (Jsonb(k["nabidka_texty"]), nova["id"]))
    return nova


def zdroj_popis(z):
    return ZDROJE.get(z, z)


# --- porovnání verzí

def _rozdil(a, b):
    return (b or 0) - (a or 0)


def _duvod_zahrnuti(a, b):
    za, zb = a.get("zahrnout", True), b.get("zahrnout", True)
    return "" if za == zb else ("vypnuto z kalkulace" if za else "znovu zahrnuto")


def porovnej(ka, kb):
    """Porovnání dvou verzí kalkulace: parametry, položky nabídky, sekce (náklady, cena, marže) a řádky."""
    va, vb = ka["vysledek"], kb["vysledek"]
    P = produkty.definice(ka["produkt"]).PARAMETRY
    parametry = []
    for klic in sorted(set(ka["vstupy"]) | set(kb["vstupy"]), key=lambda x: list(P).index(x) if x in P else 999):
        a, b = ka["vstupy"].get(klic), kb["vstupy"].get(klic)
        if klic in P and a != b:
            parametry.append({"klic": klic, "popis": P[klic].popis, "a": a, "b": b})

    def popis_casti(k):
        return "; ".join(f"{c.get('nazev_casti', '')}: {c.get('tvar_strechy') or '—'} "
                         f"{c.get('delka_mm', 0):g} × {c.get('sirka_mm', 0):g} mm, {c.get('krytina') or 'krytina jako hlavní'}"
                         for c in k["vstupy"].get("casti") or []) or "jen hlavní střecha"
    if (ka["vstupy"].get("casti") or []) != (kb["vstupy"].get("casti") or []):
        parametry.append({"klic": "casti", "popis": "Další části střechy", "a": popis_casti(ka), "b": popis_casti(kb)})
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
    radky_b = {r["kod"]: r for r in vb["polozky"]}
    nic = {"mnozstvi": 0.0, "cena": 0.0, "prorez": 0.0, "naklad": 0.0, "rucne": False}
    dvojice = [(radky_a.get(kod), r) for kod, r in radky_b.items()]
    dvojice += [(a, None) for kod, a in radky_a.items() if kod not in radky_b]   # řádky, které v nové verzi nejsou
    radky = []
    for a, b in dvojice:
        duvod = ""
        if a is None:
            a, duvod = dict(nic, nazev=b["nazev"], prorez=b["prorez"]), "nový řádek"
        if b is None:
            b, duvod = {**a, **nic, "prorez": a["prorez"]}, "řádek v nové verzi není"
        zmena = (abs(a["mnozstvi"] - b["mnozstvi"]) > 1e-9 or abs(a["cena"] - b["cena"]) > 1e-9
                 or abs(a["prorez"] - b["prorez"]) > 1e-9 or a["nazev"] != b["nazev"])
        if zmena or abs(a["naklad"] - b["naklad"]) > 0.005:
            radky.append({"kod": b["kod"], "sekce": b["sekce"], "nazev": b["nazev"], "mj": b["mj"],
                          "mnozstvi_a": a["mnozstvi"], "mnozstvi_b": b["mnozstvi"], "cena_a": a["cena"],
                          "cena_b": b["cena"], "naklad_a": a["naklad"], "naklad_b": b["naklad"],
                          "rozdil": b["naklad"] - a["naklad"],
                          "duvod": duvod or _duvod_zahrnuti(a, b) or b.get("duvod")
                          or ("ruční korekce" if b["rucne"] and not a["rucne"] else "")})
    sa, sb = va["souhrn"], vb["souhrn"]
    ca, cb = va["vystup"]["cena_bez_dph"], vb["vystup"]["cena_bez_dph"]
    souhrn = {"cena_a": ca, "cena_b": cb, "rozdil": cb - ca, "rozdil_pct": (cb - ca) / ca if ca else 0,
              "naklady_a": sa["naklady"], "naklady_b": sb["naklady"],
              "zisk_a": va["vystup"]["hruby_zisk_pct"], "zisk_b": vb["vystup"]["hruby_zisk_pct"],
              "cenik_a": ka["cenik_verze"], "cenik_b": kb["cenik_verze"]}
    return {"parametry": parametry, "nabidka": nabidka, "sekce": sekce, "radky": radky, "souhrn": souhrn}


# --- odeslání a přijetí nabídky

def oznac_odeslanou(conn, kdo, p, k):
    """Schválená kalkulace odeslána klientovi; poptávka přejde do stavu „Nabídka odeslána“."""
    if k["stav"] != "schvaleno":
        raise HTTPException(status_code=409, detail="Klientovi lze odeslat jen schválenou kalkulaci.")
    from . import obchodni_pripad
    obchodni_pripad.prirad_kod(conn, kdo, p)            # starší schválení bez kódu OP
    conn.execute("UPDATE kalkulace SET stav = 'odeslano', odeslal = %s, odeslano = now() WHERE id = %s",
                 (kdo, k["id"]))
    cena = f"{round(float(k['cena'])):,}".replace(",", " ")
    pp.udalost(conn, p["id"], kdo, "stav", f"Nabídka V{k['verze']} odeslána klientovi: {cena} Kč bez DPH")
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena", {"stav": k["stav"]},
                {"stav": "odeslano"})
    if p["stav"] in ("nova", "v_reseni"):
        pp.poptavka_stav(conn, kdo, p["cislo"], "nabidka", f"odeslána nabídka V{k['verze']}")
    ukol_ozvat_se(conn, kdo, p, k)


def ukol_ozvat_se(conn, kdo, p, k):
    """Úkol pro vlastníka poptávky: ozvat se klientovi k odeslané nabídce (pravidlo „ozvat_se_po_nabidce“)."""
    from . import pravidla
    if not pravidla.plati("ozvat_se_po_nabidce"):
        return None
    import datetime as dt
    from . import aktivity as ak
    from .montaze import lhuta
    from .nabidky import posledni_k_verzi
    n = posledni_k_verzi(conn, k["id"])
    oznaceni = n["cislo"] if n else f"V{k['verze']} ({p['kod_op'] or p['cislo']})"
    resitel = conn.execute("SELECT email FROM uzivatel WHERE email = %s AND aktivni",
                           (p.get("vlastnik") or p.get("obchodnik") or kdo,)).fetchone()
    osoba = conn.execute("SELECT osoba_id FROM kontakt WHERE id = %s", (p["kontakt_id"],)).fetchone() \
        if p.get("kontakt_id") else None
    firma = conn.execute("SELECT nazev FROM zakaznik WHERE id = %s", (p["zakaznik_id"],)).fetchone()
    termin = lhuta(dt.datetime.now(ak.PRAHA).replace(hour=9, minute=0, second=0, microsecond=0),
                   pravidla.hodnota("ozvat_se_po_nabidce", "pracovnich_dnu"))
    vazby = [("nabidka", n["cislo"], f"{n['cislo']} · {firma['nazev']}")] if n else []
    vazby.append(("poptavka", p["cislo"], f"{p['cislo']} · {firma['nazev']}"))
    return ak.zaloz(conn, kdo, {
        "druh": "ukol", "nazev": f"Ozvat se klientovi k nabídce {oznaceni} – {firma['nazev']}",
        "popis": "<p>Zeptat se klienta, zda nabídku obdržel, je s ní spokojen a má zájem o spolupráci. "
                 "Výsledek zapište do úkolu; při zájmu domluvte další krok (úprava nabídky, zaměření, smlouva).</p>",
        "resitel": resitel["email"] if resitel else kdo, "priorita": "normalni", "zacatek": termin,
        "firma_id": p["zakaznik_id"], "osoba_id": osoba["osoba_id"] if osoba else None, "poptavka_id": p["id"],
        "_vazby": vazby})


def oznac_prijatou(conn, kdo, p, k):
    """Klient přijal nabídku (verzi); poptávka je vyhraná. Ostatní verze zůstávají beze změny."""
    if k["stav"] not in ("schvaleno", "odeslano"):
        raise HTTPException(status_code=409, detail="Přijmout lze jen schválenou nebo odeslanou kalkulaci.")
    from . import obchodni_pripad
    obchodni_pripad.prirad_kod(conn, kdo, p)
    jina = conn.execute("SELECT verze FROM kalkulace WHERE poptavka_id = %s AND stav = 'prijato' AND id <> %s",
                        (p["id"], k["id"])).fetchone()
    if jina:
        raise HTTPException(status_code=409, detail=f"Klient už přijal verzi V{jina['verze']}.")
    conn.execute("UPDATE kalkulace SET stav = 'prijato', prijal = %s, prijato = now(), "
                 "odeslano = coalesce(odeslano, now()), odeslal = coalesce(odeslal, %s) WHERE id = %s",
                 (kdo, kdo, k["id"]))
    cena = f"{round(float(k['cena'])):,}".replace(",", " ")
    pp.udalost(conn, p["id"], kdo, "stav", f"Klient přijal nabídku V{k['verze']}: {cena} Kč bez DPH")
    audit.zapis(conn, kdo, "kalkulace", f"{p['cislo']}/V{k['verze']}", "zmena", {"stav": k["stav"]},
                {"stav": "prijato"})
    pp.poptavka_stav(conn, kdo, p["cislo"], "vyhrano", f"přijata nabídka V{k['verze']}")
    from . import zakazky
    zakazky.zaloz(conn, kdo, p, k)        # etapa 3: přijatá nabídka = zakázka (čeká na zálohu)


# --- přehledy napříč poptávkami

_PREHLED_SQL = """
SELECT k.id, k.verze, k.varianta, k.stav, k.cena, k.naklady, k.kontrola, k.cenik_verze, k.vytvoril, k.vytvoreno,
       k.prepocteno, k.schvalil, k.schvaleno, k.odeslano, k.prijato,
       p.cislo, p.kod_op, p.produkt, p.stav AS poptavka_stav, p.obchodnik, p.technik, p.termin,
       z.id AS zakaznik_id, z.nazev AS zakaznik,
       coalesce(nullif(uv.jmeno, ''), k.vytvoril) AS vytvoril_jmeno,
       coalesce(nullif(us.jmeno, ''), k.schvalil) AS schvalil_jmeno,
       coalesce(nullif(ut.jmeno, ''), p.technik) AS technik_jmeno,
       (SELECT count(*) FROM kalkulace x WHERE x.poptavka_id = k.poptavka_id) AS verzi
FROM {zdroj} k
JOIN poptavka p ON p.id = k.poptavka_id AND p.smazano IS NULL JOIN zakaznik z ON z.id = p.zakaznik_id
LEFT JOIN uzivatel uv ON uv.email = k.vytvoril LEFT JOIN uzivatel us ON us.email = k.schvalil
LEFT JOIN uzivatel ut ON ut.email = p.technik
{where}
ORDER BY {razeni} LIMIT %(l)s"""

# Rozhodující verze poptávky (přehledy, fronty, počty): přijatá > nejnovější nezamítnutá > nejnovější.
# Zamítnutá varianta tak nepřekryje odeslanou nabídku; nová verze rozpracovaná po odeslání se ukáže (je ve frontě).
ROZHODUJICI = "(stav = 'prijato') DESC, (stav = 'zamitnuto') ASC, verze DESC"
POSLEDNI = f"(SELECT DISTINCT ON (poptavka_id) * FROM kalkulace ORDER BY poptavka_id, {ROZHODUJICI})"


def prehled(conn, stav="", produkt="", q="", vse_verze=False, osoba="", limit=300):
    podminky, arg = [], {"l": limit}
    if stav in STAVY:
        podminky.append("k.stav = %(stav)s")
        arg["stav"] = stav
    elif stav == "rozpracovane":
        podminky.append("k.stav IN ('koncept', 'ke_kontrole')")
    if produkt:
        podminky.append("p.produkt = %(produkt)s")
        arg["produkt"] = produkt
    if osoba:
        podminky.append("(p.obchodnik = %(osoba)s OR p.technik = %(osoba)s OR k.vytvoril = %(osoba)s)")
        arg["osoba"] = osoba
    q = (q or "").strip()
    if q:
        podminky.append("(p.cislo ILIKE %(v)s OR p.kod_op ILIKE %(v)s OR z.nazev ILIKE %(v)s OR k.varianta ILIKE %(v)s)")
        arg["v"] = f"%{q}%"
    where = ("WHERE " + " AND ".join(podminky)) if podminky else ""
    return conn.execute(_PREHLED_SQL.format(zdroj="kalkulace" if vse_verze else POSLEDNI, where=where,
                                            razeni="k.prepocteno DESC"), arg).fetchall()


def fronta(conn):
    """Kontrola a schválení: poslední verze otevřených poptávek, které čekají na technika nebo na odeslání."""
    radky = conn.execute(_PREHLED_SQL.format(
        zdroj=POSLEDNI, where="WHERE p.stav = ANY(%(otevrene)s) AND p.archivovano IS NULL "
                              "AND k.stav IN ('ke_kontrole', 'koncept', 'schvaleno')",
        razeni="k.prepocteno ASC"), {"l": 500, "otevrene": list(pp.OTEVRENE)}).fetchall()
    return {s: [r for r in radky if r["stav"] == s] for s in ("ke_kontrole", "koncept", "schvaleno")}


def pocty(conn):
    """Počty pro přehled (dashboard)."""
    r = conn.execute(f"""
        SELECT
          (SELECT count(*) FROM poptavka WHERE stav = ANY(%(o)s) AND archivovano IS NULL AND smazano IS NULL) AS otevrene,
          (SELECT count(*) FROM poptavka WHERE stav = 'nova' AND archivovano IS NULL AND smazano IS NULL) AS nove,
          (SELECT count(*) FROM poptavka p WHERE stav = ANY(%(o)s) AND archivovano IS NULL AND smazano IS NULL
             AND NOT EXISTS (SELECT 1 FROM kalkulace k WHERE k.poptavka_id = p.id)) AS bez_kalkulace,
          (SELECT count(*) FROM {POSLEDNI} k JOIN poptavka p ON p.id = k.poptavka_id
             WHERE p.stav = ANY(%(o)s) AND p.archivovano IS NULL AND p.smazano IS NULL AND k.stav = 'ke_kontrole') AS ke_kontrole,
          (SELECT count(*) FROM {POSLEDNI} k JOIN poptavka p ON p.id = k.poptavka_id
             WHERE p.stav = ANY(%(o)s) AND p.archivovano IS NULL AND p.smazano IS NULL AND k.stav = 'koncept') AS koncepty,
          (SELECT count(*) FROM {POSLEDNI} k JOIN poptavka p ON p.id = k.poptavka_id
             WHERE p.stav = ANY(%(o)s) AND p.archivovano IS NULL AND p.smazano IS NULL AND k.stav = 'schvaleno') AS k_odeslani,
          (SELECT count(*) FROM kalkulace WHERE stav = 'odeslano') AS odeslane,
          (SELECT coalesce(sum(cena), 0) FROM kalkulace WHERE stav = 'odeslano') AS odeslane_kc,
          (SELECT count(*) FROM kalkulace) AS kalkulaci""", {"o": list(pp.OTEVRENE)}).fetchone()
    return dict(r)
