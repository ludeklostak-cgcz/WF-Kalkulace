"""Výroba (etapa 3c): číselník ZDROJŮ, operace zakázek, fronta a plán na zdrojích.

Zdroj = stroj, pracoviště nebo montážní četa (jeden číselník, Luděk 10. 12. 2026). Stroj a pracoviště mají
kapacitu v hodinách za pracovní den, pracovní dny v týdnu, státní svátky země provozu (ČR / SR) a odstávky.

Zakázka má operace v pořadí (formátování → obrábění → broušení → povrchová úprava → balení → expedice), každou na
zdroji s počtem hodin. Do příchodu XML kusovníku (krok 3b) se hodiny zadávají odhadem; dílce z XML je pak doplní.

Plán (konečná kapacita): zakázky ve frontě se berou podle pořadí, operace každé zakázky jdou za sebou a každá
zabírá volné hodiny svého zdroje den po dni (od dneška, ne dřív než je materiál). Zakázka dřív ve frontě má
přednost; posun ve frontě přepočítá termíny všech. Plán se nepamatuje, počítá se pokaždé znovu.
"""
import datetime as dt
from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException

from . import audit
from . import sklad as sk
from . import zakazky as zk

OPERACE = {
    "formatovani": "Formátování",
    "obrabeni": "CNC obrábění",
    "brouseni": "Broušení",
    "povrch": "Povrchová úprava",
    "baleni": "Balení",
    "expedice": "Expedice",
}
DRUHY = {"stroj": "Stroj", "pracoviste": "Pracoviště", "ceta": "Montážní četa"}
DNY = {1: "Po", 2: "Út", 3: "St", 4: "Čt", 5: "Pá", 6: "So", 7: "Ne"}
HORIZONT_DNI = 730                       # dál plán nehledá (zdroj bez kapacity = operace nezaplánovaná)


# --- kalendář

def _velikonoce(rok):
    """Velikonoční neděle (gregoriánský kalendář, anonymní algoritmus)."""
    a, b, c = rok % 19, rok // 100, rok % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    lm = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * lm) // 451
    mesic = (h + lm - 7 * m + 114) // 31
    den = ((h + lm - 7 * m + 114) % 31) + 1
    return dt.date(rok, mesic, den)


_SVATKY = {}


def svatky_cr(rok):
    """Dny pracovního klidu v ČR (zákon č. 245/2000 Sb.): státní a ostatní svátky."""
    return svatky("CZ", rok)


def svatky(zeme, rok):
    """Dny pracovního klidu podle země provozu.

    ČR: zákon č. 245/2000 Sb. SR: zákon č. 241/1993 Z. z. ve znění konsolidačních novel – 1. 9. není dnem
    pracovního klidu od roku 2024, 17. 11. od roku 2025, 8. 5. a 15. 9. jen v roce 2026 (zákon č. 261/2025 Z. z.).
    """
    klic = (zeme, rok)
    if klic not in _SVATKY:
        v = _velikonoce(rok)
        pohyblive = {v - dt.timedelta(days=2), v + dt.timedelta(days=1)}       # Velký pátek, Velikonoční pondělí
        if zeme == "SK":
            pevne = [(1, 1), (1, 6), (5, 1), (7, 5), (8, 29), (11, 1), (12, 24), (12, 25), (12, 26)]
            if rok != 2026:
                pevne += [(5, 8), (9, 15)]
            if rok < 2024:
                pevne.append((9, 1))
            if rok < 2025:
                pevne.append((11, 17))
        else:
            pevne = [(1, 1), (5, 1), (5, 8), (7, 5), (7, 6), (9, 28), (10, 28), (11, 17), (12, 24), (12, 25), (12, 26)]
        _SVATKY[klic] = {dt.date(rok, m, d) for m, d in pevne} | pohyblive
    return _SVATKY[klic]


def kapacita(z, den, volna=None):
    """Hodiny, které zdroj má v daný den (pracovní dny, svátky země provozu, odstávky)."""
    if volna and den in volna:
        return volna[den]
    if den.isoweekday() not in (z["dny"] or []):
        return Decimal(0)
    if z["svatky"] and den in svatky(z.get("zeme") or "CZ", den.year):
        return Decimal(0)
    return Decimal(z["hodin_den"] or 0)


# --- zdroje

def zdroje(conn, jen_aktivni=True, druh="", strediska=None):
    """Zdroje; strediska = id středisek v pohledu (čety bez střediska se ukazují vždy)."""
    podminky = []
    arg = []
    if strediska is not None:
        podminky.append("(z.stredisko_id = ANY(%s) OR z.stredisko_id IS NULL)")
        arg.append(list(strediska))
    if jen_aktivni:
        podminky.append("z.aktivni")
    if druh:
        podminky.append("z.druh = %s")
        arg.append(druh)
    return conn.execute("SELECT z.*, st.nazev AS stredisko_nazev, st.zeme FROM zdroj z "
                        "LEFT JOIN stredisko st ON st.id = z.stredisko_id" +
                        (" WHERE " + " AND ".join(podminky) if podminky else "") +
                        " ORDER BY z.aktivni DESC, z.druh = 'ceta', st.poradi, z.poradi, z.kod", arg).fetchall()


def zdroj(conn, zid):
    z = conn.execute("SELECT z.*, st.nazev AS stredisko_nazev, st.zeme FROM zdroj z "
                     "LEFT JOIN stredisko st ON st.id = z.stredisko_id WHERE z.id = %s", (zid,)).fetchone()
    if z is None:
        raise HTTPException(status_code=404, detail="Zdroj nenalezen.")
    return z


def zdroj_data(f):
    """Formulář zdroje → hodnoty pro uložení (s kontrolou)."""
    kod = (f.get("kod") or "").strip()
    nazev = (f.get("nazev") or "").strip()
    if not kod or not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte kód a název zdroje.")
    druh = f.get("druh") or "stroj"
    if druh not in DRUHY:
        raise HTTPException(status_code=400, detail="Neplatný druh zdroje.")
    operace = [o for o in OPERACE if f.get(f"op_{o}")]
    dny = sorted(int(d) for d in DNY if f.get(f"den_{d}"))
    hodin = sk.cislo(f.get("hodin_den"), "Kapacita (hodin za den)")
    if hodin is None:
        hodin = Decimal(0) if druh == "ceta" else Decimal(8)
    if hodin < 0 or hodin > 24:
        raise HTTPException(status_code=400, detail="Kapacita musí být 0–24 hodin za den.")
    if druh != "ceta" and not f.get("stredisko_id"):
        raise HTTPException(status_code=400, detail="Vyberte středisko stroje / pracoviště.")
    if druh != "ceta" and not operace:
        raise HTTPException(status_code=400, detail="Vyberte aspoň jednu operaci, kterou stroj nebo pracoviště dělá.")
    return {"kod": kod[:40], "nazev": nazev[:200], "druh": druh, "operace": operace,
            "stredisko_id": int(f["stredisko_id"]) if f.get("stredisko_id") and druh != "ceta" else None,
            "hodin_den": hodin, "dny": dny or [1, 2, 3, 4, 5], "svatky": bool(f.get("svatky")),
            "vychozi_misto": (f.get("vychozi_misto") or "").strip()[:300],
            "email": (f.get("email") or "").strip()[:200], "telefon": (f.get("telefon") or "").strip()[:50],
            "poradi": int(sk.cislo(f.get("poradi"), "Pořadí") or 0),
            "firma_id": int(f["firma_id"]) if druh == "ceta" and str(f.get("firma_id") or "").isdigit() else None,
            "jazyk": f.get("jazyk") if druh == "ceta" and f.get("jazyk") in ("cs", "sk") else "cs",
            "osob": int(sk.cislo(f.get("osob"), "Lidí v četě")) if druh == "ceta" and f.get("osob") else None,
            "poznamka": (f.get("poznamka") or "").strip()[:2000],
            "aktivni": bool(f.get("aktivni")) if f.get("aktivni_pole") else True}


def _duplicita(conn, kod, krome=None):
    r = conn.execute("SELECT id FROM zdroj WHERE lower(kod) = lower(%s)" + (" AND id <> %s" if krome else ""),
                     (kod, krome) if krome else (kod,)).fetchone()
    if r:
        raise HTTPException(status_code=409, detail=f"Zdroj s kódem {kod} už existuje.")


def zdroj_zaloz(conn, kdo, d):
    _duplicita(conn, d["kod"])
    z = conn.execute(f"INSERT INTO zdroj ({', '.join(d)}) VALUES ({', '.join(['%s'] * len(d))}) RETURNING *",
                     list(d.values())).fetchone()
    audit.zapis(conn, kdo, "zdroj", z["kod"], "zalozeni", None, {k: str(v) for k, v in d.items()})
    return z


def zdroj_uprav(conn, kdo, zid, d):
    puvodni = zdroj(conn, zid)
    _duplicita(conn, d["kod"], zid)
    zmeny = {k: v for k, v in d.items() if puvodni[k] != v}
    if zmeny:
        conn.execute(f"UPDATE zdroj SET {', '.join(k + ' = %s' for k in zmeny)}, zmeneno = now() WHERE id = %s",
                     list(zmeny.values()) + [zid])
        audit.zapis(conn, kdo, "zdroj", d["kod"], "zmena", {k: str(puvodni[k]) for k in zmeny},
                    {k: str(v) for k, v in zmeny.items()})
    return zdroj(conn, zid)


def volna(conn, zid=None, od=None):
    return conn.execute("SELECT * FROM zdroj_volno WHERE true" + (" AND zdroj_id = %s" if zid else "") +
                        (" AND \"do\" >= %s" if od else "") + " ORDER BY od",
                        [x for x in (zid, od) if x]).fetchall()


def volno_pridej(conn, kdo, zid, od, do, hodin, duvod):
    z = zdroj(conn, zid)
    if do < od:
        raise HTTPException(status_code=400, detail="Konec odstávky je před začátkem.")
    if (do - od).days > 366:
        raise HTTPException(status_code=400, detail="Odstávka může trvat nejvýš rok.")
    conn.execute("INSERT INTO zdroj_volno (zdroj_id, od, \"do\", hodin, duvod, kdo) VALUES (%s, %s, %s, %s, %s, %s)",
                 (zid, od, do, hodin or 0, (duvod or "").strip()[:300], kdo))
    audit.zapis(conn, kdo, "zdroj", z["kod"], "zmena", None,
                {"odstavka": f"{od} – {do}", "hodin": str(hodin or 0), "duvod": duvod})


def volno_smaz(conn, kdo, zid, vid):
    z = zdroj(conn, zid)
    v = conn.execute("DELETE FROM zdroj_volno WHERE id = %s AND zdroj_id = %s RETURNING *", (vid, zid)).fetchone()
    if v is None:
        raise HTTPException(status_code=404, detail="Odstávka nenalezena.")
    audit.zapis(conn, kdo, "zdroj", z["kod"], "zmena", {"odstavka": f"{v['od']} – {v['do']}"}, None)


def _mapa_volna(conn, od):
    m = defaultdict(dict)
    for v in volna(conn, od=od):
        d = v["od"]
        while d <= v["do"]:
            m[v["zdroj_id"]][d] = Decimal(v["hodin"])
            d += dt.timedelta(days=1)
    return m


def vychozi_zdroj(seznam, druh, stredisko_id=None):
    """Zdroj pro operaci: aktivní stroj/pracoviště s touto operací, přednostně v hlavním středisku zakázky."""
    kandidati = [z for z in seznam if z["aktivni"] and z["druh"] != "ceta" and druh in (z["operace"] or [])]
    kandidati.sort(key=lambda z: (z["stredisko_id"] != stredisko_id, z["poradi"], z["kod"]))
    return kandidati[0] if kandidati else None


# --- operace zakázky

def operace(conn, zakazka_id):
    return conn.execute("SELECT o.*, z.kod AS zdroj_kod, z.nazev AS zdroj_nazev FROM zakazka_operace o "
                        "LEFT JOIN zdroj z ON z.id = o.zdroj_id WHERE o.zakazka_id = %s ORDER BY o.poradi, o.id",
                        (zakazka_id,)).fetchall()


def uloz_operace(conn, kdo, cislo, radky):
    """Odhad časů operací zakázky: radky = {druh: (hodiny | None, zdroj_id | None)}.

    Prázdné hodiny = operace se nedělá (smaže se, pokud není hotová). Hotové operace a operace z kusovníku se
    nemění.
    """
    z = zk.zakazka(conn, cislo, zamknout=True)
    if z["stav"] in ("uzavreno", "storno", "expedovano", "prevzato", "montaz", "dokonceno"):
        raise HTTPException(status_code=409, detail="U zakázky v tomto stavu už operace nejde měnit.")
    stavajici = {o["druh"]: o for o in operace(conn, z["id"]) if o["puvod"] == "odhad"}
    poradi = {d: i for i, d in enumerate(OPERACE, start=1)}
    zmeny = []
    for druh, (hodiny, zdroj_id) in radky.items():
        if druh not in OPERACE:
            continue
        o = stavajici.get(druh)
        if o and o["hotovo"]:
            continue
        if zdroj_id:
            zr = zdroj(conn, zdroj_id)
            if druh not in (zr["operace"] or []):
                raise HTTPException(status_code=400, detail=f"{zr['nazev']} nedělá operaci {OPERACE[druh]}.")
        if hodiny is None or hodiny == 0:
            if o:
                conn.execute("DELETE FROM zakazka_operace WHERE id = %s", (o["id"],))
                zmeny.append(f"{OPERACE[druh]} zrušeno")
            continue
        if hodiny < 0 or hodiny > 10000:
            raise HTTPException(status_code=400, detail=f"{OPERACE[druh]}: neplatný počet hodin.")
        if o is None:
            conn.execute("INSERT INTO zakazka_operace (zakazka_id, druh, zdroj_id, hodiny, poradi, kdo) "
                         "VALUES (%s, %s, %s, %s, %s, %s)", (z["id"], druh, zdroj_id, hodiny, poradi[druh], kdo))
            zmeny.append(f"{OPERACE[druh]} {sk._fmt(hodiny)} h")
        elif o["hodiny"] != hodiny or o["zdroj_id"] != zdroj_id:
            conn.execute("UPDATE zakazka_operace SET hodiny = %s, zdroj_id = %s, kdo = %s, zmeneno = now() "
                         "WHERE id = %s", (hodiny, zdroj_id, kdo, o["id"]))
            zmeny.append(f"{OPERACE[druh]} {sk._fmt(o['hodiny'])} → {sk._fmt(hodiny)} h")
    if zmeny:
        zk.udalost(conn, z["id"], kdo, "vyroba", "Časy operací (odhad): " + ", ".join(zmeny))
        audit.zapis(conn, kdo, "zakazka", cislo, "zmena", None, {"operace": zmeny})
    return zmeny


def oznac_hotovo(conn, kdo, cislo, oid, hotovo=True):
    z = zk.zakazka(conn, cislo)
    o = conn.execute("SELECT * FROM zakazka_operace WHERE id = %s AND zakazka_id = %s FOR UPDATE",
                     (oid, z["id"])).fetchone()
    if o is None:
        raise HTTPException(status_code=404, detail="Operace nenalezena.")
    if o["hotovo"] == hotovo:
        return
    conn.execute("UPDATE zakazka_operace SET hotovo = %s, hotovo_kdy = CASE WHEN %s THEN now() END, "
                 "hotovo_kdo = CASE WHEN %s THEN %s END WHERE id = %s", (hotovo, hotovo, hotovo, kdo, oid))
    zk.udalost(conn, z["id"], kdo, "vyroba", f"{OPERACE.get(o['druh'], o['druh'])}: " +
               ("hotovo" if hotovo else "vráceno jako nehotové"))


def zarad_do_fronty(conn, kdo, cislo):
    z = zk.zakazka(conn, cislo)
    if z["stav"] not in ("priprava",):
        raise HTTPException(status_code=409, detail="Do fronty jde zařadit zakázka v přípravě výroby.")
    zk.zmen_stav(conn, kdo, cislo, "ve_fronte")


# --- plán

def planuj(conn, dnes=None):
    """Plán fronty na zdrojích. Vrací {"zakazky": [...], "zdroje": {id: zdroj}, "vytizeni": {id: {den: hodin}},
    "operace": {zdroj_id: [...]}}. Zakázky bez brány zálohy se nikdy neplánují."""
    dnes = dnes or dt.date.today()
    seznam_zdroju = zdroje(conn, jen_aktivni=False)
    zdr = {z["id"]: z for z in seznam_zdroju}
    volno = _mapa_volna(conn, dnes)
    pouzito = defaultdict(lambda: defaultdict(Decimal))
    po_zdrojich = defaultdict(list)
    fronta = conn.execute(
        "SELECT z.*, p.cislo AS poptavka_cislo, p.produkt, zk.nazev AS zakaznik, "
        "(SELECT nazev FROM stredisko WHERE id = z.stredisko_id) AS stredisko_nazev FROM zakazka z "
        "JOIN poptavka p ON p.id = z.poptavka_id JOIN zakaznik zk ON zk.id = p.zakaznik_id "
        "WHERE z.fronta_poradi IS NOT NULL AND (z.zaloha_uhrazena IS NOT NULL OR z.vyjimka IS NOT NULL) "
        "ORDER BY z.fronta_poradi").fetchall()
    ops = defaultdict(list)
    if fronta:
        for o in conn.execute("SELECT * FROM zakazka_operace WHERE zakazka_id = ANY(%s) ORDER BY poradi, id",
                              ([z["id"] for z in fronta],)).fetchall():
            ops[o["zakazka_id"]].append(o)
    chybi_mat = {z["id"] for z in fronta if _chybi_material(conn, z["id"])}
    konec_horizontu = dnes + dt.timedelta(days=HORIZONT_DNI)
    vysledek = []
    for z in fronta:
        start = max(dnes, z["material_od"] or dnes)
        kurzor = start
        plan_ops, varovani = [], []
        zacatek = konec = None
        zbyva = Decimal(0)
        for o in ops[z["id"]]:
            if o["hotovo"]:
                plan_ops.append({"o": o, "zdroj": zdr.get(o["zdroj_id"]), "od": None, "do": None, "hotovo": True})
                continue
            hodiny = Decimal(o["hodiny"])
            zr = zdr.get(o["zdroj_id"]) or vychozi_zdroj(seznam_zdroju, o["druh"], z["stredisko_id"])
            if hodiny <= 0:
                continue
            zbyva += hodiny
            if zr is None:
                varovani.append(f"chybí zdroj pro operaci {OPERACE.get(o['druh'], o['druh'])}")
                plan_ops.append({"o": o, "zdroj": None, "od": None, "do": None, "hotovo": False})
                continue
            zbytek, den, od, do = hodiny, kurzor, None, None
            while zbytek > 0 and den <= konec_horizontu:
                volne = kapacita(zr, den, volno.get(zr["id"])) - pouzito[zr["id"]][den]
                if volne > 0:
                    vzit = min(volne, zbytek)
                    pouzito[zr["id"]][den] += vzit
                    zbytek -= vzit
                    od = od or den
                    do = den
                if zbytek > 0:
                    den += dt.timedelta(days=1)
            if zbytek > 0:
                varovani.append(f"{zr['nazev']}: bez kapacity – operace se nevejde do plánu")
                plan_ops.append({"o": o, "zdroj": zr, "od": od, "do": None, "hotovo": False})
                continue
            plan_ops.append({"o": o, "zdroj": zr, "od": od, "do": do, "hotovo": False})
            po_zdrojich[zr["id"]].append({"zakazka": z, "druh": o["druh"], "hodiny": hodiny, "od": od, "do": do})
            zacatek = zacatek or od
            konec = do
            kurzor = do                 # další operace smí začít týž den, kdy předchozí skončila
        if not ops[z["id"]]:
            varovani.append("zakázka nemá zadané časy operací")
        if z["id"] in chybi_mat:
            varovani.append("chybí rezervovaný materiál – nutno objednat")
        zpozdeni = (konec - z["termin_expedice"]).days if konec and z["termin_expedice"] else None
        if zpozdeni and zpozdeni > 0:
            varovani.append(f"vypočtená expedice o {zpozdeni} dní po požadovaném termínu")
        vysledek.append({"z": z, "operace": plan_ops, "zacatek": zacatek, "konec": konec, "zbyva": zbyva,
                         "zpozdeni": zpozdeni, "varovani": varovani})
    return {"zakazky": vysledek, "zdroje": zdr, "vytizeni": pouzito, "operace": po_zdrojich, "volno": volno,
            "dnes": dnes}


def _chybi_material(conn, zakazka_id):
    for r in conn.execute("SELECT karta_id, sklad_id FROM rezervace WHERE zakazka_id = %s AND stav = 'aktivni'",
                          (zakazka_id,)).fetchall():
        if sk.stav(conn, r["karta_id"], r["sklad_id"])["volne"] < 0:
            return True
    return False


def tydny(dnes, pocet=12):
    pondeli = dnes - dt.timedelta(days=dnes.weekday())
    return [pondeli + dt.timedelta(weeks=i) for i in range(pocet)]


def vytizeni_tydny(plan, pocet=12, strediska=None):
    """Vytížení zdrojů (strojů a pracovišť) po týdnech: {zdroj_id: [{tyden, hodin, kapacita, procent}]}."""
    dnes = plan["dnes"]
    vysledek = {}
    for zid, z in plan["zdroje"].items():
        if z["druh"] == "ceta" or not z["aktivni"]:
            continue
        if strediska is not None and z["stredisko_id"] not in strediska:
            continue
        radek = []
        for pondeli in tydny(dnes, pocet):
            hodin = kap = Decimal(0)
            for i in range(7):
                den = pondeli + dt.timedelta(days=i)
                if den < dnes:
                    continue
                kap += kapacita(z, den, plan["volno"].get(zid))
                hodin += plan["vytizeni"][zid].get(den, Decimal(0))
            radek.append({"tyden": pondeli, "hodin": hodin, "kapacita": kap,
                          "procent": int(round(hodin / kap * 100)) if kap else None})
        vysledek[zid] = radek
    return vysledek


def plan_zakazky(plan, zakazka_id):
    return next((x for x in plan["zakazky"] if x["z"]["id"] == zakazka_id), None)


def v_pohledu(x, strediska):
    """Patří zakázka z plánu do pohledu střediska (hlavní středisko nebo operace na jeho zdroji)?"""
    if strediska is None or x["z"]["stredisko_id"] in strediska:
        return True
    return any(p["zdroj"] and p["zdroj"]["stredisko_id"] in strediska for p in x["operace"])
