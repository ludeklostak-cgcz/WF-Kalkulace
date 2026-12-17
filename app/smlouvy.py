"""Smlouvy skládané z pasáží: smlouva o dílo, kupní, rámcová B2B a dodatek.

- Výchozí vzory a texty jsou v smlouvy_knihovna.py, do DB se doplní při prvním použití.
- Smlouva drží snímek pasáží (zapnuto / vlastní text) a údaje pro zástupné značky {…}; změna knihovny už uzavřené
  smlouvy nemění.
- Smlouva vzniká ze VZORU (smlouva_vzor): účel = druh × spotřebitel / podnikatel. Každý vzor má vlastní články
  a pasáže (smlouva_vzor_pasaz); ve smlouvě se pasáže jen zapínají / vypínají a dají se upravit.
- Výstup: náhled HTML, Word (python-docx) a PDF (LibreOffice jako u nabídek).
- Stavy: koncept → odeslaná → podepsaná (nahraný sken) / zrušená. Odeslanou a podepsanou smlouvu už nejde upravit.
"""
import datetime as dt
import html
import io
import re
from decimal import Decimal

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit, pravni
from . import pravni_texty as pt
from . import smlouvy_knihovna as kn

STAVY = {"koncept": "Rozpracovaná", "odeslana": "Odeslaná k podpisu", "podepsana": "Podepsaná", "zrusena": "Zrušená"}
KONCEPTY = kn.KONCEPTY
RIMSKE = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII"]
FIRMA_VYCHOZI = {   # Comfort group, s.r.o. – z patičky e-mailů WOOD FORTE; přepíše Nastavení → Firma
    "pravni_nazev": "Comfort group, s.r.o. – divize WOOD FORTE",
    "sidlo": "Argentinská 1027/20, Holešovice, 170 00 Praha 7",
    "ico": "28575903", "zapis": "vedeném Městským soudem v Praze, oddíl C, vložka 155503",
    "jednatel": "Luděk Lošťák", "ucet": "",
}


# --- vzory smluv (každý účel má vlastní články a pasáže)

def _prilohy_vzoru_vychozi(v):
    return [p for p in pt.PRILOHY if v["druh"] in p["druhy"] and v["koncept"] in p["koncepty"]]


def zajisti_knihovnu(conn):
    """Doplní chybějící výchozí vzory, jejich pasáže a přílohy (upravené, vlastní a vyřazené nechá být). Převezme
    úpravy textů ze staré společné knihovny smlouva_pasaz (verze 1.0.5)."""
    kody = [v["kod"] for v in kn.VZORY]
    ocek_p = {(v["kod"], p["kod"]) for v in kn.VZORY for p in kn.pasaze_vzoru(v["druh"], v["koncept"])}
    ocek_pr = {(v["kod"], p["kod"]) for v in kn.VZORY for p in _prilohy_vzoru_vychozi(v)}
    mame_p = {(r["vzor"], r["kod"]) for r in conn.execute(
        "SELECT vzor, kod FROM smlouva_vzor_pasaz WHERE vzor = ANY(%s)", (kody,))}
    mame_pr = {(r["vzor"], r["kod"]) for r in conn.execute(
        "SELECT vzor, kod FROM smlouva_vzor_priloha WHERE vzor = ANY(%s)", (kody,))}
    if ocek_p <= mame_p and ocek_pr <= mame_pr:
        return
    stare = {r["kod"]: r for r in conn.execute(
        "SELECT kod, nazev, text, upravil, upraveno FROM smlouva_pasaz WHERE upraveno IS NOT NULL AND NOT vlastni")}
    for v in kn.VZORY:
        conn.execute("INSERT INTO smlouva_vzor (kod, druh, koncept, nazev, popis, poradi, clanky, vychozi) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s, true) ON CONFLICT (kod) DO NOTHING",
                     (v["kod"], v["druh"], v["koncept"], v["nazev"], v["popis"], v["poradi"],
                      Jsonb(kn.clanky_vzoru(v["druh"], v["koncept"]))))
        for p in kn.pasaze_vzoru(v["druh"], v["koncept"]):
            if (v["kod"], p["kod"]) in mame_p:
                continue
            st = stare.get(p["kod"])
            conn.execute(
                "INSERT INTO smlouva_vzor_pasaz (vzor, kod, clanek, poradi, nazev, text, vychozi, povinna, produkty, "
                "upravil, upraveno) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (v["kod"], p["kod"], p["clanek"], p["poradi"], st["nazev"] if st else p["nazev"], st["text"] if st else p["text"],
                 p["vychozi"], p["povinna"], p["produkty"], st["upravil"] if st else None, st["upraveno"] if st else None))
        for p in _prilohy_vzoru_vychozi(v):
            conn.execute("INSERT INTO smlouva_vzor_priloha (vzor, kod, poradi, nazev, zadani, text, typ, vychozi) "
                         "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                         (v["kod"], p["kod"], p["poradi"], p["nazev"], p["zadani"], p["text"], p["typ"], p["vychozi"]))


def vzory(conn, druh=None, koncept=None, jen_aktivni=False):
    zajisti_knihovnu(conn)
    podm, arg = [], []
    if druh:
        podm.append("v.druh = ANY(%s)"); arg.append([druh] if isinstance(druh, str) else list(druh))
    if koncept:
        podm.append("v.koncept = %s"); arg.append(koncept)
    if jen_aktivni:
        podm.append("v.aktivni")
    return conn.execute(
        "SELECT v.*, (SELECT count(*) FROM smlouva_vzor_pasaz p WHERE p.vzor = v.kod AND p.aktivni) AS pasazi, "
        "(SELECT count(*) FROM smlouva s WHERE s.vzor = v.kod) AS smluv FROM smlouva_vzor v"
        + (" WHERE " + " AND ".join(podm) if podm else "") +
        " ORDER BY v.koncept = 'firma', v.poradi, v.nazev", arg).fetchall()


def vzor(conn, kod):
    zajisti_knihovnu(conn)
    v = conn.execute("SELECT * FROM smlouva_vzor WHERE kod = %s", (kod,)).fetchone()
    if not v:
        raise HTTPException(status_code=404, detail="Vzor smlouvy nenalezen.")
    return v


def pasaze_vzoru(conn, v):
    rows = conn.execute("SELECT * FROM smlouva_vzor_pasaz WHERE vzor = %s", (v["kod"],)).fetchall()
    poradi = {c[0]: i for i, c in enumerate(v["clanky"])}
    return sorted(rows, key=lambda r: (poradi.get(r["clanek"], 99), r["poradi"], r["kod"]))


def vychozi_vzor(conn, druh, koncept):
    """Vzor, který se nabídne pro druh × koncept: výchozí aktivní, jinak jakýkoli aktivní, jinak jakýkoli daného druhu."""
    kandidati = sorted(vzory(conn, druh), key=lambda v: (not v["aktivni"], v["koncept"] != koncept, not v["vychozi"], v["poradi"]))
    if not kandidati:
        raise HTTPException(status_code=400, detail="Pro tento druh smlouvy není žádný vzor.")
    return kandidati[0]


def vzory_pro_klienta(conn, druhy, zakaznik_id):
    """Aktivní vzory daných druhů + kód toho, který se má předvybrat podle typu klienta (osoba / firma)."""
    typ = conn.execute("SELECT typ FROM zakaznik WHERE id = %s", (zakaznik_id,)).fetchone()
    koncept = "firma" if typ and typ["typ"] == "firma" else "osoba"
    seznam = vzory(conn, druhy, jen_aktivni=True)
    pred = vychozi_vzor(conn, druhy[0], koncept)["kod"] if seznam else None
    return seznam, pred, koncept


def uloz_vzor(conn, kdo, kod, d):
    v = vzor(conn, kod)
    nazev = (d.get("nazev") or "").strip()[:200] or v["nazev"]
    zk = (d.get("zkontrolovano") or "").strip()
    hodnoty = {"nazev": nazev, "popis": (d.get("popis") or "").strip()[:1000], "aktivni": bool(d.get("aktivni")),
               "vychozi": bool(d.get("vychozi")), "zkontroloval": (d.get("zkontroloval") or "").strip()[:200],
               "zkontrolovano": dt.date.fromisoformat(zk) if zk else None}
    if hodnoty["vychozi"]:
        conn.execute("UPDATE smlouva_vzor SET vychozi = false WHERE druh = %s AND koncept = %s AND kod <> %s",
                     (v["druh"], v["koncept"], kod))
    conn.execute("UPDATE smlouva_vzor SET nazev = %(nazev)s, popis = %(popis)s, aktivni = %(aktivni)s, vychozi = %(vychozi)s, "
                 "zkontroloval = %(zkontroloval)s, zkontrolovano = %(zkontrolovano)s, upravil = %(kdo)s, upraveno = now() "
                 "WHERE kod = %(kod)s", {**hodnoty, "kdo": kdo, "kod": kod})
    audit.zapis(conn, kdo, "smlouva_vzor", kod, "zmena", {k: v[k] for k in ("nazev", "aktivni", "vychozi", "zkontroloval")},
                {k: hodnoty[k] for k in ("nazev", "aktivni", "vychozi", "zkontroloval")})


def kopiruj_vzor(conn, kdo, z_kodu, nazev):
    v = vzor(conn, z_kodu)
    n = conn.execute("SELECT count(*) AS n FROM smlouva_vzor WHERE kod LIKE %s", (f"{v['druh']}_{v['koncept']}%",)).fetchone()["n"]
    kod = f"{v['druh']}_{v['koncept']}_{n + 1}"
    while conn.execute("SELECT 1 FROM smlouva_vzor WHERE kod = %s", (kod,)).fetchone():
        n += 1
        kod = f"{v['druh']}_{v['koncept']}_{n + 1}"
    conn.execute("INSERT INTO smlouva_vzor (kod, druh, koncept, nazev, popis, poradi, clanky, vlastni, upravil, upraveno) "
                 "VALUES (%s, %s, %s, %s, %s, %s, %s, true, %s, now())",
                 (kod, v["druh"], v["koncept"], (nazev or "").strip()[:200] or f"{v['nazev']} (kopie)", v["popis"],
                  v["poradi"] + 1, Jsonb(v["clanky"]), kdo))
    conn.execute("INSERT INTO smlouva_vzor_pasaz (vzor, kod, clanek, poradi, nazev, text, vychozi, povinna, produkty, aktivni, "
                 "vlastni) SELECT %s, kod, clanek, poradi, nazev, text, vychozi, povinna, produkty, aktivni, vlastni "
                 "FROM smlouva_vzor_pasaz WHERE vzor = %s", (kod, z_kodu))
    conn.execute("INSERT INTO smlouva_vzor_priloha (vzor, kod, poradi, nazev, zadani, text, typ, vychozi, aktivni, vlastni) "
                 "SELECT %s, kod, poradi, nazev, zadani, text, typ, vychozi, aktivni, vlastni FROM smlouva_vzor_priloha "
                 "WHERE vzor = %s", (kod, z_kodu))
    audit.zapis(conn, kdo, "smlouva_vzor", kod, "zalozeni", None, {"kopie_z": z_kodu})
    return kod


def vychozi_pasaz(v, kod):
    """Výchozí znění pasáže pro vzor (podle druhu a konceptu, platí i pro kopie vzorů)."""
    return next((p for p in kn.pasaze_vzoru(v["druh"], v["koncept"]) if p["kod"] == kod), None)


def uloz_pasaz(conn, kdo, vzor_kod, kod, d):
    """Uloží / založí pasáž vzoru. d: nazev, text, clanek, poradi, vychozi, povinna, aktivni."""
    v = vzor(conn, vzor_kod)
    stara = conn.execute("SELECT * FROM smlouva_vzor_pasaz WHERE vzor = %s AND kod = %s", (vzor_kod, kod)).fetchone() if kod else None
    if not (d.get("nazev") or "").strip() or not (d.get("text") or "").strip():
        raise HTTPException(status_code=400, detail="Pasáž potřebuje název a text.")
    clanky = [c[0] for c in v["clanky"]]
    clanek = d.get("clanek") if d.get("clanek") in clanky else (stara["clanek"] if stara else clanky[-1])
    h = {"clanek": clanek, "poradi": int(d.get("poradi") or (stara["poradi"] if stara else 100)),
         "nazev": d["nazev"].strip()[:200], "text": d["text"].strip().replace("\r\n", "\n"),
         "vychozi": bool(d.get("vychozi")), "povinna": bool(d.get("povinna")), "aktivni": bool(d.get("aktivni", True)),
         "kdo": kdo, "vzor": vzor_kod}
    if stara:
        conn.execute("UPDATE smlouva_vzor_pasaz SET clanek = %(clanek)s, poradi = %(poradi)s, nazev = %(nazev)s, text = %(text)s, "
                     "vychozi = %(vychozi)s, povinna = %(povinna)s, aktivni = %(aktivni)s, upravil = %(kdo)s, upraveno = now() "
                     "WHERE vzor = %(vzor)s AND kod = %(kod)s", {**h, "kod": kod})
        audit.zapis(conn, kdo, "smlouva_vzor", vzor_kod, "zmena", {"pasaz": kod, "text": stara["text"]},
                    {"pasaz": kod, "text": h["text"], "aktivni": h["aktivni"]})
    else:
        kod = f"v{int(dt.datetime.now().timestamp() * 1000) % 10**10}"
        conn.execute("INSERT INTO smlouva_vzor_pasaz (vzor, kod, clanek, poradi, nazev, text, vychozi, povinna, aktivni, vlastni, "
                     "upravil, upraveno) VALUES (%(vzor)s, %(kod)s, %(clanek)s, %(poradi)s, %(nazev)s, %(text)s, %(vychozi)s, "
                     "%(povinna)s, %(aktivni)s, true, %(kdo)s, now())", {**h, "kod": kod})
        audit.zapis(conn, kdo, "smlouva_vzor", vzor_kod, "zmena", None, {"nova_pasaz": h["nazev"]})
    return kod


def obnov_vychozi_pasaz(conn, kdo, vzor_kod, kod):
    v = vzor(conn, vzor_kod)
    p = vychozi_pasaz(v, kod)
    if not p:
        raise HTTPException(status_code=404, detail="Pasáž nemá výchozí znění (je vlastní).")
    conn.execute("UPDATE smlouva_vzor_pasaz SET nazev = %s, text = %s, upravil = NULL, upraveno = NULL, aktivni = true "
                 "WHERE vzor = %s AND kod = %s", (p["nazev"], p["text"], vzor_kod, kod))
    audit.zapis(conn, kdo, "smlouva_vzor", vzor_kod, "zmena", None, {"pasaz": kod, "vychozi_text": True})


def uloz_clanek(conn, kdo, vzor_kod, kod, nazev):
    """Přejmenuje článek vzoru, nebo (kod prázdný) přidá nový článek před Závěrečná ustanovení."""
    v = vzor(conn, vzor_kod)
    nazev = (nazev or "").strip()[:150]
    if not nazev:
        raise HTTPException(status_code=400, detail="Doplňte název článku.")
    clanky = [list(c) for c in v["clanky"]]
    if kod:
        clanky = [[k, nazev if k == kod else n] for k, n in clanky]
    else:
        kod = f"c{len(clanky) + 1}_{int(dt.datetime.now().timestamp()) % 100000}"
        idx = next((i for i, c in enumerate(clanky) if c[0] == "zaver"), len(clanky))
        clanky.insert(idx, [kod, nazev])
    conn.execute("UPDATE smlouva_vzor SET clanky = %s, upravil = %s, upraveno = now() WHERE kod = %s",
                 (Jsonb(clanky), kdo, vzor_kod))
    return kod


# --- přílohy vzorů

def prilohy_vzoru(conn, vzor_kod):
    return conn.execute("SELECT * FROM smlouva_vzor_priloha WHERE vzor = %s ORDER BY poradi, nazev", (vzor_kod,)).fetchall()


def _kontext_vzoru(v):
    return (f"Příloha ke vzoru smlouvy „{v['nazev']}“ ({kn.DRUHY[v['druh']]}, smluvní strana: {kn.KONCEPTY[v['koncept']]}). "
            "Text je vzor – konkrétní údaje zakázky vkládej zástupnými údaji.")


def _popis_udaju(druh):
    return [(k, p) for k, p, d in kn.UDAJE if d == "vse" or druh in d.split()] + [("cislo_smlouvy", "číslo smlouvy")]


def ai_text_prilohy(kontext, nazev, zadani, pokyn, stavajici, druh):
    co = f"napiš obsah přílohy smlouvy „{nazev}“." + (f" Příloha má obsahovat: {zadani.strip()}" if zadani.strip() else "")
    return pravni.claude_text(pravni.zadani_textu(co, kontext, pokyn, stavajici, _popis_udaju(druh)))


def uloz_prilohu_vzoru(conn, kdo, vzor_kod, kod, d, ai_pokyn=None):
    """Uloží / založí přílohu vzoru; ai_pokyn (i prázdný řetězec) = text napíše / upraví Claude podle zadání."""
    v = vzor(conn, vzor_kod)
    stara = conn.execute("SELECT * FROM smlouva_vzor_priloha WHERE vzor = %s AND kod = %s", (vzor_kod, kod)).fetchone() if kod else None
    nazev = (d.get("nazev") or (stara or {}).get("nazev") or "").strip()[:200]
    if not nazev:
        raise HTTPException(status_code=400, detail="Doplňte název přílohy.")
    zadani = (d.get("zadani") if d.get("zadani") is not None else (stara or {}).get("zadani") or "").strip()
    text = (d.get("text") if d.get("text") is not None else (stara or {}).get("text") or "").strip().replace("\r\n", "\n")
    typ = (stara or {}).get("typ") or "text"
    if ai_pokyn is not None and typ == "text":
        text = ai_text_prilohy(_kontext_vzoru(v), nazev, zadani, ai_pokyn, text, v["druh"])
    h = {"vzor": vzor_kod, "nazev": nazev, "zadani": zadani, "text": text, "vychozi": bool(d.get("vychozi")),
         "aktivni": bool(d.get("aktivni", True)), "poradi": int(d.get("poradi") or (stara or {}).get("poradi") or 100), "kdo": kdo}
    if stara:
        conn.execute("UPDATE smlouva_vzor_priloha SET nazev = %(nazev)s, zadani = %(zadani)s, text = %(text)s, "
                     "vychozi = %(vychozi)s, aktivni = %(aktivni)s, poradi = %(poradi)s, upravil = %(kdo)s, upraveno = now() "
                     "WHERE vzor = %(vzor)s AND kod = %(kod)s", {**h, "kod": kod})
    else:
        kod = f"p{int(dt.datetime.now().timestamp() * 1000) % 10**10}"
        conn.execute("INSERT INTO smlouva_vzor_priloha (vzor, kod, poradi, nazev, zadani, text, vychozi, aktivni, vlastni, "
                     "upravil, upraveno) VALUES (%(vzor)s, %(kod)s, %(poradi)s, %(nazev)s, %(zadani)s, %(text)s, %(vychozi)s, "
                     "%(aktivni)s, true, %(kdo)s, now())", {**h, "kod": kod})
    audit.zapis(conn, kdo, "smlouva_vzor", vzor_kod, "zmena", None,
                {"priloha": kod, "nazev": nazev, "claude": ai_pokyn is not None, "aktivni": h["aktivni"]})
    return kod


def snimek_priloh(conn, v, udaje):
    out = []
    for p in prilohy_vzoru(conn, v["kod"]):
        if not p["aktivni"]:
            continue
        zap = p["vychozi"] and (p["typ"] != "nabidka" or bool(udaje.get("cislo_nabidky")))
        out.append({"kod": p["kod"], "nazev": p["nazev"], "zadani": p["zadani"], "text": p["text"], "typ": p["typ"],
                    "zapnuto": zap, "upraveno": False})
    return out


def vzor_jako_smlouva(conn, v):
    """Pseudo-smlouva pro náhled vzoru: zapnuté výchozí pasáže, údaje jako popisky [údaj]."""
    udaje = {k: f"[{popis}]" for k, popis, _ in kn.UDAJE}
    pas = [{"kod": p["kod"], "clanek": p["clanek"], "nazev": p["nazev"], "text": p["text"], "povinna": p["povinna"],
            "vychozi": p["vychozi"], "zapnuto": p["povinna"] or p["vychozi"], "upraveno": False}
           for p in pasaze_vzoru(conn, v) if p["aktivni"]]
    pr = snimek_priloh(conn, v, {"cislo_nabidky": "x"})
    return {"druh": v["druh"], "koncept": v["koncept"], "cislo": "[číslo]", "udaje": udaje, "pasaze": pas, "clanky": v["clanky"],
            "prilohy": pr}


# --- číslování

def _cislo(conn):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO smlouva_rada (rok, posledni) VALUES (%s, 1) ON CONFLICT (rok) "
                     "DO UPDATE SET posledni = smlouva_rada.posledni + 1 RETURNING posledni", (rok,)).fetchone()
    return f"SWF-{rok % 100:02d}-{n['posledni']:04d}"


# --- údaje smlouvy

def _kc(x):
    try:
        return f"{Decimal(str(x)).quantize(Decimal('0.01')):,.2f}".replace(",", " ").replace(".", ",").replace(",00", "")
    except Exception:
        return str(x or "")


def _d(x):
    return x.strftime("%-d. %-m. %Y") if x else ""


def udaje_dodavatele(conn):
    from . import nastaveni_firmy as nf
    f = nf.nacti(conn, "firma")
    return {
        "dod_nazev": f.get("pravni_nazev") or FIRMA_VYCHOZI["pravni_nazev"],
        "dod_sidlo": f.get("sidlo") or FIRMA_VYCHOZI["sidlo"],
        "dod_ico": f.get("ico") or FIRMA_VYCHOZI["ico"], "dod_dic": f.get("dic") or ("CZ" + (f.get("ico") or FIRMA_VYCHOZI["ico"])),
        "dod_zapis": f.get("zapis") or FIRMA_VYCHOZI["zapis"], "dod_jednatel": f.get("jednatel") or FIRMA_VYCHOZI["jednatel"],
        "dod_ucet": f.get("ucet") or FIRMA_VYCHOZI["ucet"], "dod_email": f.get("email") or "", "dod_telefon": f.get("telefon") or "",
    }


def udaje_odberatele(conn, zakaznik_id):
    from . import poptavky as pp
    z = pp.zakaznik(conn, zakaznik_id)
    kontakty = pp.kontakty(conn, zakaznik_id)
    k = kontakty[0] if kontakty else None
    jmeno = z["nazev"]
    if z["typ"] == "osoba" and " " in jmeno:                      # „Příjmení Jméno“ → „Jméno Příjmení“
        prijmeni, krestni = jmeno.split(" ", 1)
        jmeno = f"{krestni} {prijmeni}"
    return z, {
        "obj_nazev": jmeno, "obj_adresa": z.get("adresa") or "", "obj_ico": z.get("ico") or "", "obj_dic": z.get("dic") or "",
        "obj_narozen": "", "obj_zastoupen": (k["jmeno"] + (f", {k['funkce']}" if k.get("funkce") else "")) if k else "",
        "obj_email": (k or {}).get("email") or z.get("email") or "", "obj_telefon": (k or {}).get("telefon") or z.get("telefon") or "",
    }


def _udaje_zakazky(conn, zakazka_id):
    """Údaje ze zakázky: předmět, položky a cena z přijaté (jinak poslední) nabídky, jinak z kalkulace."""
    from . import kalkulace as kk, pole_op, poptavky as pp
    z = conn.execute("SELECT * FROM zakazka WHERE id = %s", (zakazka_id,)).fetchone()
    p = conn.execute("SELECT * FROM poptavka WHERE id = %s", (z["poptavka_id"],)).fetchone()
    k = conn.execute("SELECT * FROM kalkulace WHERE id = %s", (z["kalkulace_id"],)).fetchone()
    n = conn.execute("SELECT * FROM nabidka WHERE poptavka_id = %s AND stav <> 'zrusena' "
                     "ORDER BY (stav = 'prijata') DESC, (kalkulace_id = %s) DESC, vytvoreno DESC LIMIT 1",
                     (p["id"], k["id"])).fetchone()
    polozky = (n["polozky"] if n else None) or pole_op.polozky(k)
    sazba = Decimal(str(polozky[0]["taxRate"])) if polozky else Decimal(21)
    bez = Decimal(str(n["bez_dph"])) if n else Decimal(str(k["cena"]))
    s_dph = Decimal(str(n["s_dph"])) if n else (bez * (1 + sazba / 100)).quantize(Decimal("0.01"))
    texty = (n["texty"] if n else {}) or {}
    produkt = pp.PRODUKTY.get(p["produkt"], p["produkt"])
    zaruka = kn.ZARUKA.get(p["produkt"], kn.ZARUKA_VYCHOZI)

    def radek(x):
        mn = float(x.get("count") or 1)
        return f"- {x['name']}" + (f" ({mn:g} {x.get('unit') or ''})".replace(" )", ")") if mn != 1 else "")
    termin = texty.get("termin") or ""
    return n, {
        "predmet": f"{produkt} – {p['misto']}" if p.get("misto") else produkt,
        "polozky": "\n".join(radek(x) for x in polozky),
        "cislo_nabidky": n["cislo"] if n else f"{p['cislo']} / kalkulace V{k['verze']}",
        "datum_nabidky": _d(n["platnost_od"]) if n else _d(k["vytvoreno"].date() if hasattr(k["vytvoreno"], "date") else None),
        "misto_plneni": p.get("misto") or "", "termin_zahajeni": "po zaplacení zálohy a odsouhlasení výrobní dokumentace",
        "termin_dokonceni": (termin.split("\n")[0][:300] if termin else
                             (f"do {_d(z['termin_expedice'])}" if z.get("termin_expedice") else "v termínu dohodnutém dle nabídky")),
        "cena_bez_dph": _kc(bez), "sazba_dph": f"{sazba:g}", "dph": _kc(s_dph - bez), "cena_s_dph": _kc(s_dph),
        "mena": (n.get("mena") if n else None) or "CZK",
        "platebni_podminky": (texty.get("platby") or "").strip() or
        "- 50 % ceny jako záloha při uzavření smlouvy,\n- 50 % ceny po předání díla.",
        "splatnost_dni": "14",
        "stavebni_pripravenost": (texty.get("neni_v_cene") or "").strip() or
        "- volný a zpevněný příjezd pro nákladní vozidlo a místo pro složení materiálu,\n- přístup k elektřině 230 V.",
        "zaruka_konstrukce": zaruka[0], "zaruka_ostatni": zaruka[1],
    }


def vychozi_udaje(conn, druh, zakaznik_id, zakazka_id=None, nadrazena=None):
    _, odb = udaje_odberatele(conn, zakaznik_id)
    u = {**udaje_dodavatele(conn), **odb, **pravni.udaje_pro_smlouvu(conn), "mesto_podpisu": "Praze", "splatnost_dni": "14"}
    n = None
    if zakazka_id:
        n, uz = _udaje_zakazky(conn, zakazka_id)
        u.update(uz)
    if druh == "ramcova":
        z = conn.execute("SELECT z.*, h.nazev AS hladina FROM zakaznik z LEFT JOIN cenik_hladina h ON h.id = z.cenik_hladina_id "
                         "WHERE z.id = %s", (zakaznik_id,)).fetchone()
        u.update({"cenova_hladina": z.get("hladina") or "B2B partner",
                  "sleva_pct": f"{Decimal(str(z['sleva_procent'])):g}" if z.get("sleva_procent") is not None else "0",
                  "zaloha_pct": "50", "kreditni_limit": _kc(z["uverovy_limit"]) if z.get("uverovy_limit") else "0",
                  "vypovedni_lhuta": "3 měsíce", "splatnost_dni": str(z.get("splatnost_dni") or 14)})
    if druh == "dodatek" and nadrazena:
        pocet = conn.execute("SELECT count(*) AS n FROM smlouva WHERE nadrazena_id = %s", (nadrazena["id"],)).fetchone()["n"]
        u.update({"puvodni_cislo": nadrazena["cislo"],
                  "puvodni_datum": _d(nadrazena["podepsano"]) or _d(nadrazena["vytvoreno"].date()),
                  "cislo_dodatku": str(pocet + 1), "zmena_text": "", "nova_cena": "", "novy_termin": ""})
        for k in ("predmet", "misto_plneni"):
            u.setdefault(k, (nadrazena["udaje"] or {}).get(k, ""))
    return n, u


# --- pasáže smlouvy

def snimek_pasazi(conn, v, produkt=None):
    out = []
    for p in pasaze_vzoru(conn, v):
        if not p["aktivni"] or (p["produkty"] and produkt not in p["produkty"]):
            continue
        out.append({"kod": p["kod"], "clanek": p["clanek"], "nazev": p["nazev"], "text": p["text"],
                    "povinna": p["povinna"], "vychozi": p["vychozi"], "zapnuto": p["povinna"] or p["vychozi"],
                    "upraveno": False})
    return out


def zaloz(conn, kdo, druh, zakaznik_id, zakazka_id=None, nadrazena_cislo=None, koncept=None, vzor_kod=None):
    """Založí smlouvu ze vzoru. Bez vzoru se vybere výchozí vzor pro druh a typ klienta (osoba / firma)."""
    nadrazena = None
    produkt = None
    v = vzor(conn, vzor_kod) if vzor_kod else None
    if v:
        druh = v["druh"]
    if druh not in kn.DRUHY:
        raise HTTPException(status_code=400, detail="Neznámý druh smlouvy.")
    if druh == "dodatek":
        nadrazena = smlouva(conn, nadrazena_cislo)
        if nadrazena["stav"] != "podepsana":
            raise HTTPException(status_code=409, detail="Dodatek jde založit jen k podepsané smlouvě.")
        zakaznik_id, zakazka_id = nadrazena["zakaznik_id"], nadrazena["zakazka_id"]
        koncept = nadrazena["koncept"]
    if zakazka_id:
        produkt = conn.execute("SELECT p.produkt FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.id = %s",
                               (zakazka_id,)).fetchone()["produkt"]
    z = conn.execute("SELECT typ, nazev FROM zakaznik WHERE id = %s", (zakaznik_id,)).fetchone()
    if not z:
        raise HTTPException(status_code=404, detail="Firma nenalezena.")
    if not v:
        koncept = koncept if koncept in KONCEPTY else ("firma" if (z["typ"] == "firma" or druh == "ramcova") else "osoba")
        v = vychozi_vzor(conn, druh, koncept)
    if not v["aktivni"]:
        raise HTTPException(status_code=400, detail="Vzor smlouvy je vyřazený.")
    koncept = v["koncept"]
    n, udaje = vychozi_udaje(conn, druh, zakaznik_id, zakazka_id, nadrazena)
    cislo = f"{nadrazena['cislo']}-D{udaje['cislo_dodatku']}" if nadrazena else _cislo(conn)
    nazev = f"{kn.DRUHY[druh]} – {z['nazev']}" + (f" – {udaje.get('predmet')}" if udaje.get("predmet") and druh != "dodatek" else "")
    s = conn.execute(
        "INSERT INTO smlouva (cislo, druh, koncept, vzor, clanky, zakaznik_id, zakazka_id, nabidka_id, nadrazena_id, nazev, "
        "udaje, pasaze, prilohy, vytvoril) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (cislo, druh, koncept, v["kod"], Jsonb(v["clanky"]), zakaznik_id, zakazka_id, n["id"] if n else None,
         nadrazena["id"] if nadrazena else None, nazev[:250], Jsonb(udaje), Jsonb(snimek_pasazi(conn, v, produkt)),
         Jsonb(snimek_priloh(conn, v, {"cislo_nabidky": n["cislo"] if n else ""})), kdo)).fetchone()
    audit.zapis(conn, kdo, "smlouva", cislo, "zalozeni", None, {"druh": druh, "vzor": v["kod"]})
    if zakazka_id:
        from . import zakazky as zk
        zk.udalost(conn, zakazka_id, kdo, "smlouva", f"{kn.DRUHY[druh]} {cislo} založena ({v['nazev']})")
    return s


def zmen_vzor(conn, kdo, cislo, vzor_kod):
    """Rozpracovanou smlouvu přestaví podle jiného vzoru stejného druhu (pasáže a články znovu ze vzoru, údaje zůstanou)."""
    s = smlouva(conn, cislo, zamknout=True)
    _upravitelna(s)
    v = vzor(conn, vzor_kod)
    if v["druh"] != s["druh"]:
        raise HTTPException(status_code=400, detail="Vzor je pro jiný druh smlouvy.")
    produkt = None
    if s["zakazka_id"]:
        produkt = conn.execute("SELECT p.produkt FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id WHERE z.id = %s",
                               (s["zakazka_id"],)).fetchone()["produkt"]
    conn.execute("UPDATE smlouva SET vzor = %s, koncept = %s, clanky = %s, pasaze = %s, prilohy = %s, zmeneno = now() "
                 "WHERE id = %s", (v["kod"], v["koncept"], Jsonb(v["clanky"]), Jsonb(snimek_pasazi(conn, v, produkt)),
                                   Jsonb(snimek_priloh(conn, v, {"cislo_nabidky": "x" if s["nabidka_id"] else ""})), s["id"]))
    audit.zapis(conn, kdo, "smlouva", cislo, "zmena", {"vzor": s["vzor"]}, {"vzor": v["kod"]})


def smlouva(conn, cislo, zamknout=False):
    s = conn.execute("SELECT * FROM smlouva WHERE cislo = %s" + (" FOR UPDATE" if zamknout else ""), (cislo,)).fetchone()
    if not s:
        raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
    return s


def detail(conn, cislo):
    return conn.execute(
        "SELECT s.*, zk.nazev AS zakaznik, zk.typ AS zakaznik_typ, z.cislo AS zakazka_cislo, n.cislo AS nabidka_cislo, "
        "nd.cislo AS nadrazena_cislo, v.nazev AS vzor_nazev, v.zkontrolovano AS vzor_zkontrolovano, "
        "v.zkontroloval AS vzor_zkontroloval FROM smlouva s JOIN zakaznik zk ON zk.id = s.zakaznik_id "
        "LEFT JOIN smlouva_vzor v ON v.kod = s.vzor "
        "LEFT JOIN zakazka z ON z.id = s.zakazka_id LEFT JOIN nabidka n ON n.id = s.nabidka_id "
        "LEFT JOIN smlouva nd ON nd.id = s.nadrazena_id WHERE s.cislo = %s", (cislo,)).fetchone()


def seznam(conn, stav="", druh="", q="", zakazka_id=None, zakaznik_id=None, limit=300):
    podm, arg = [], []
    if stav:
        podm.append("s.stav = %s"); arg.append(stav)
    if druh:
        podm.append("s.druh = %s"); arg.append(druh)
    if zakazka_id:
        podm.append("s.zakazka_id = %s"); arg.append(zakazka_id)
    if zakaznik_id:
        podm.append("s.zakaznik_id = %s"); arg.append(zakaznik_id)
    if q:
        podm.append("(s.cislo ILIKE %s OR s.nazev ILIKE %s OR zk.nazev ILIKE %s)"); arg += [f"%{q}%"] * 3
    return conn.execute(
        "SELECT s.id, s.cislo, s.druh, s.koncept, s.stav, s.nazev, s.vytvoreno, s.podepsano, s.odeslano, s.udaje->>'cena_s_dph' AS cena, "
        "zk.nazev AS zakaznik, zk.id AS zakaznik_id, z.cislo AS zakazka_cislo, v.nazev AS vzor_nazev FROM smlouva s "
        "JOIN zakaznik zk ON zk.id = s.zakaznik_id LEFT JOIN zakazka z ON z.id = s.zakazka_id "
        "LEFT JOIN smlouva_vzor v ON v.kod = s.vzor"
        + (" WHERE " + " AND ".join(podm) if podm else "") + " ORDER BY s.vytvoreno DESC LIMIT %s", (*arg, limit)).fetchall()


def _upravitelna(s):
    if s["stav"] != "koncept":
        raise HTTPException(status_code=409, detail="Odeslanou, podepsanou nebo zrušenou smlouvu už nejde upravit "
                                                    "(změny řešte dodatkem).")


def uloz(conn, kdo, cislo, zapnute, texty, udaje, prilohy=None):
    """zapnute = množina kódů zapnutých pasáží, texty = {kod: text}, udaje = {klic: hodnota},
    prilohy = {"zapnuto": množina kódů, "texty": {kod: text}, "nazvy": {kod: název}} (None = přílohy beze změny)."""
    s = smlouva(conn, cislo, zamknout=True)
    _upravitelna(s)
    pas = []
    for p in s["pasaze"]:
        p = dict(p)
        if not p["povinna"]:
            p["zapnuto"] = p["kod"] in zapnute
        t = texty.get(p["kod"])
        if t is not None:
            t = t.strip().replace("\r\n", "\n")
            if t and t != p["text"]:
                p["text"], p["upraveno"] = t, True
        pas.append(p)
    nove = {**(s["udaje"] or {}), **{k: (v or "").strip() for k, v in udaje.items()}}
    pr = list(s["prilohy"] or [])
    if prilohy is not None:
        pr = []
        for p in s["prilohy"] or []:
            p = dict(p, zapnuto=p["kod"] in prilohy["zapnuto"])
            t = prilohy["texty"].get(p["kod"])
            if t is not None and p["typ"] == "text":
                t = t.strip().replace("\r\n", "\n")
                if t != p["text"]:
                    p["text"], p["upraveno"] = t, True
            n = (prilohy["nazvy"].get(p["kod"]) or "").strip()
            if n:
                p["nazev"] = n[:200]
            pr.append(p)
    conn.execute("UPDATE smlouva SET pasaze = %s, udaje = %s, prilohy = %s, zmeneno = now() WHERE id = %s",
                 (Jsonb(pas), Jsonb(nove), Jsonb(pr), s["id"]))
    audit.zapis(conn, kdo, "smlouva", cislo, "zmena", None, {"zapnuto": sorted(p["kod"] for p in pas if p["zapnuto"])})


def obnov_pasaz(conn, kdo, cislo, kod):
    """Vrátí text pasáže smlouvy na aktuální znění ze vzoru."""
    s = smlouva(conn, cislo, zamknout=True)
    _upravitelna(s)
    k = conn.execute("SELECT text FROM smlouva_vzor_pasaz WHERE vzor = %s AND kod = %s", (s["vzor"], kod)).fetchone()
    pas = [dict(p, text=k["text"], upraveno=False) if p["kod"] == kod and k else p for p in s["pasaze"]]
    conn.execute("UPDATE smlouva SET pasaze = %s, zmeneno = now() WHERE id = %s", (Jsonb(pas), s["id"]))


def pridej_pasaz(conn, kdo, cislo, clanek, nazev, text):
    s = smlouva(conn, cislo, zamknout=True)
    _upravitelna(s)
    if not text.strip():
        raise HTTPException(status_code=400, detail="Doplňte text pasáže.")
    kod = f"x{len(s['pasaze']) + 1}_{int(dt.datetime.now().timestamp())}"
    pas = list(s["pasaze"])
    idx = max((i for i, p in enumerate(pas) if p["clanek"] == clanek), default=len(pas) - 1) + 1
    pas.insert(idx, {"kod": kod, "clanek": clanek, "nazev": (nazev or "Vlastní pasáž").strip()[:200],
                     "text": text.strip().replace("\r\n", "\n"), "povinna": False, "vychozi": True,
                     "zapnuto": True, "upraveno": True, "jen_zde": True})
    conn.execute("UPDATE smlouva SET pasaze = %s, zmeneno = now() WHERE id = %s", (Jsonb(pas), s["id"]))
    audit.zapis(conn, kdo, "smlouva", cislo, "zmena", None, {"pridana_pasaz": nazev})


def _kontext_smlouvy(s):
    u = s["udaje"] or {}
    klice = ("predmet", "polozky", "misto_plneni", "termin_zahajeni", "termin_dokonceni", "cena_bez_dph", "cena_s_dph",
             "platebni_podminky", "stavebni_pripravenost", "zaruka_konstrukce", "zaruka_ostatni", "obj_nazev", "cenova_hladina")
    radky = [f"Smlouva {s['cislo']} – {kn.DRUHY[s['druh']]}, smluvní strana: {kn.KONCEPTY[s['koncept']]}.",
             "Údaje smlouvy (v textu je můžeš použít přímo, nebo zástupným údajem):"]
    radky += [f"- {k}: {u[k]}" for k in klice if str(u.get(k) or "").strip()]
    return "\n".join(radky)


def ai_priloha_smlouvy(conn, kdo, cislo, kod, pokyn):
    """Claude napíše / upraví text přílohy smlouvy podle jejího zadání, pokynu a údajů smlouvy."""
    s = smlouva(conn, cislo, zamknout=True)
    _upravitelna(s)
    pr = [dict(p) for p in s["prilohy"] or []]
    p = next((p for p in pr if p["kod"] == kod), None)
    if not p or p["typ"] != "text":
        raise HTTPException(status_code=404, detail="Příloha nenalezena.")
    p["text"] = ai_text_prilohy(_kontext_smlouvy(s), p["nazev"], p.get("zadani") or "", pokyn, p["text"], s["druh"])
    p["upraveno"] = True
    conn.execute("UPDATE smlouva SET prilohy = %s, zmeneno = now() WHERE id = %s", (Jsonb(pr), s["id"]))
    audit.zapis(conn, kdo, "smlouva", cislo, "zmena", None, {"priloha_claude": p["nazev"]})


def nova_priloha_smlouvy(conn, kdo, cislo, nazev, zadani, s_ai=True):
    s = smlouva(conn, cislo, zamknout=True)
    _upravitelna(s)
    nazev = (nazev or "").strip()[:200]
    if not nazev:
        raise HTTPException(status_code=400, detail="Doplňte název přílohy.")
    text = ai_text_prilohy(_kontext_smlouvy(s), nazev, zadani or "", "", "", s["druh"]) if s_ai else ""
    pr = list(s["prilohy"] or []) + [{"kod": f"x{int(dt.datetime.now().timestamp() * 1000) % 10**10}", "nazev": nazev,
                                      "zadani": (zadani or "").strip(), "text": text, "typ": "text", "zapnuto": True,
                                      "upraveno": True, "jen_zde": True}]
    conn.execute("UPDATE smlouva SET prilohy = %s, zmeneno = now() WHERE id = %s", (Jsonb(pr), s["id"]))
    audit.zapis(conn, kdo, "smlouva", cislo, "zmena", None, {"nova_priloha": nazev, "claude": s_ai})


def zmen_stav(conn, kdo, cislo, novy, podepsano=None, soubor=None):
    s = smlouva(conn, cislo, zamknout=True)
    if novy not in STAVY:
        raise HTTPException(status_code=400, detail="Neplatný stav.")
    if s["stav"] in ("podepsana", "zrusena") and novy != s["stav"]:
        raise HTTPException(status_code=409, detail="Podepsanou nebo zrušenou smlouvu už nejde změnit.")
    if novy == "podepsana":
        if not soubor:
            raise HTTPException(status_code=400, detail="Nahrajte podepsanou smlouvu (PDF nebo foto).")
        nazev, mime, data = soubor
        conn.execute("UPDATE smlouva SET stav = 'podepsana', podepsano = %s, podepsany_soubor = %s, podepsany_nazev = %s, "
                     "podepsany_mime = %s, zmeneno = now() WHERE id = %s",
                     (podepsano or dt.date.today(), data, nazev, mime, s["id"]))
        from . import disk, disk_zapis
        disk.na_pozadi(disk_zapis.smlouva, s["id"], conn=conn)
    elif novy == "odeslana":
        conn.execute("UPDATE smlouva SET stav = 'odeslana', odeslano = now(), zmeneno = now() WHERE id = %s", (s["id"],))
    elif novy == "koncept":
        conn.execute("UPDATE smlouva SET stav = 'koncept', zmeneno = now() WHERE id = %s", (s["id"],))
    else:
        conn.execute("UPDATE smlouva SET stav = %s, zmeneno = now() WHERE id = %s", (novy, s["id"]))
    audit.zapis(conn, kdo, "smlouva", cislo, "zmena", {"stav": s["stav"]}, {"stav": novy})
    if s["zakazka_id"]:
        from . import zakazky as zk
        zk.udalost(conn, s["zakazka_id"], kdo, "smlouva", f"Smlouva {cislo}: {STAVY[novy]}")


# --- vykreslení

class _Udaje(dict):
    def __missing__(self, k):
        return "…………………"


def vypln(text, udaje):
    """Doplní {klic}; neznámý / prázdný údaj → tečky k ručnímu vyplnění."""
    d = _Udaje({k: v for k, v in udaje.items() if str(v or "").strip()})
    text = re.sub(r"\{([a-zA-Z0-9_]+)\}", lambda m: str(d[m.group(1)]), text)
    if udaje.get("mena") == "EUR":                         # nabídka pro Slovensko: částky v eurech
        text = re.sub(r"(\d|…)\s*Kč\b", r"\1 €", text).replace("(Kč)", "(€)")
    return text


def prilohy_zapnute(s):
    return [p for p in (s.get("prilohy") or []) if p.get("zapnuto")]


def nazev_prilohy(p, udaje):
    if p["typ"] == "nabidka":
        return vypln(f"{p['nazev']} č. {{cislo_nabidky}} ze dne {{datum_nabidky}}", udaje)
    return p["nazev"]


def text_prilohy(p, udaje):
    if p["typ"] == "nabidka":
        return vypln("Obsahem přílohy je cenová nabídka č. {cislo_nabidky} ze dne {datum_nabidky}, která je připojena "
                     "za tímto listem.", udaje)
    return vypln(p["text"], udaje) if p["text"].strip() else "(příloha zatím nemá obsah)"


def udaje_vykresleni(s):
    udaje = {**(s["udaje"] or {}), **udaje_roli(s["druh"]), "cislo_smlouvy": s["cislo"]}
    udaje["seznam_priloh"] = "\n".join(f"- Příloha č. {i} – {nazev_prilohy(p, udaje)}"
                                        for i, p in enumerate(prilohy_zapnute(s), 1)) or "- bez příloh"
    return udaje


def udaje_roli(druh):
    r, t = kn.ROLE[druh], kn.ROLE_TVARY[druh]
    return {"Role1": r[0], "Role2": r[1], "Role1_1": t[0][0], "Role1_2": t[0][1], "Role2_1": t[1][0], "Role2_2": t[1][1]}


def struktura(s):
    """Smlouva → (nadpis, podnadpis, [(clanek_kod, nazev, [pasáž s vyplněným textem])], role)."""
    druh = s["druh"]
    role = kn.ROLE[druh]
    udaje = udaje_vykresleni(s)
    nadpis, pod = kn.NADPISY[druh]
    clanky = []
    for kod, nazev in (s.get("clanky") or kn.CLANKY[druh]):
        pas = [dict(p, vyplneno=vypln(p["text"], udaje)) for p in s["pasaze"] if p["clanek"] == kod]
        if pas:
            clanky.append((kod, nazev, pas))
    return f"{vypln(nadpis, udaje)} č. {s['cislo']}" if druh != "dodatek" else vypln(nadpis, udaje), vypln(pod, udaje), clanky, role


def _odstavce_html(text):
    out, odrazky = [], []
    for radek in text.split("\n"):
        if radek.startswith("- "):
            odrazky.append(f"<li>{html.escape(radek[2:])}</li>")
            continue
        if odrazky:
            out.append("<ul>" + "".join(odrazky) + "</ul>"); odrazky = []
        if radek.startswith("# "):
            out.append(f"<strong class='r'>{html.escape(radek[2:])}</strong>")
        elif radek.strip():
            out.append(f"<span class='r'>{html.escape(radek)}</span>")
    if odrazky:
        out.append("<ul>" + "".join(odrazky) + "</ul>")
    return "".join(out)


def nahled_html(s, cisla=False):
    """HTML náhled se všemi pasážemi (vypnuté skryté třídou) – JS je přepíná a čísluje živě.
    cisla=True: jen zapnuté pasáže, očíslované už na serveru (náhled vzoru bez JS)."""
    nadpis, pod, clanky, role = struktura(s)
    h = [f"<h1 class='sml-nadpis'>{html.escape(nadpis)}</h1><p class='sml-pod'>{html.escape(pod)}</p>"]
    c = 0
    for kod, nazev, pas in clanky:
        if cisla:
            pas = [p for p in pas if p["zapnuto"]]
            if not pas:
                continue
        h.append(f"<section class='sml-clanek' data-clanek='{kod}'>")
        if kod != "strany":
            c += 1
            cc = f"Článek {RIMSKE[c - 1] if c <= len(RIMSKE) else c}. " if cisla else ""
            h.append(f"<h2><span class='c-cislo'>{cc}</span>{html.escape(nazev)}</h2>")
        for i, p in enumerate(pas, 1):
            pc = f"{c}.{i}." if cisla else ""
            h.append(f"<div class='sml-pasaz{'' if p['zapnuto'] else ' vypnuto'}{' strany' if kod == 'strany' else ''}' "
                     f"data-kod='{p['kod']}'>{'' if kod == 'strany' else f'<span class=p-cislo>{pc}</span>'}"
                     f"<div class='p-text'>{_odstavce_html(p['vyplneno'])}</div></div>")
        h.append("</section>")
    u = s["udaje"] or {}
    h.append(f"<p class='sml-misto'>V {html.escape(u.get('mesto_podpisu') or '…')} dne ………………</p>"
             f"<div class='sml-podpisy'><div>…………………………………<br>{role[0]}<br><small>{html.escape(u.get('dod_nazev', ''))}</small></div>"
             f"<div>…………………………………<br>{role[1]}<br><small>{html.escape(u.get('obj_nazev', ''))}</small></div></div>")
    ud = udaje_vykresleni(s)
    for i, p in enumerate(prilohy_zapnute(s), 1):
        h.append(f"<section class='sml-priloha' data-priloha='{p['kod']}'><h2>Příloha č. {i}<br>"
                 f"{html.escape(nazev_prilohy(p, ud))}</h2><div class='p-text'>{_odstavce_html(text_prilohy(p, ud))}</div></section>")
    return "".join(h)


def docx(s):
    """Smlouva → Word (python-docx). Vypnuté pasáže se vynechají, čísluje se Článek I., odstavce 1., 2. …"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor
    nadpis, pod, clanky, role = struktura(s)
    d = Document()
    sec = d.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin, sec.bottom_margin = Cm(2), Cm(2)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Arial", Pt(10)
    st.paragraph_format.space_after = Pt(4)
    st.paragraph_format.line_spacing = 1.12

    def odst(text, zarovnani=WD_ALIGN_PARAGRAPH.JUSTIFY, tucne=False, velikost=None, pred=0, odsazeni=0, barva=None):
        p = d.add_paragraph()
        p.alignment = zarovnani
        p.paragraph_format.space_before = Pt(pred)
        if odsazeni:
            p.paragraph_format.left_indent = Cm(odsazeni)
        r = p.add_run(text)
        r.bold = tucne
        if velikost:
            r.font.size = Pt(velikost)
        if barva:
            r.font.color.rgb = RGBColor(*barva)
        return p

    odst(nadpis, WD_ALIGN_PARAGRAPH.CENTER, True, 15, barva=(0x0F, 0x3F, 0x6B))
    odst(pod, WD_ALIGN_PARAGRAPH.CENTER, velikost=9, barva=(0x55, 0x60, 0x6B))
    c = 0
    for kod, nazev, pas in clanky:
        zap = [p for p in pas if p["zapnuto"]]
        if not zap:
            continue
        if kod == "strany":
            for p in zap:
                for i, radek in enumerate(p["vyplneno"].split("\n")):
                    odst(radek, WD_ALIGN_PARAGRAPH.LEFT, tucne=(i == 0 and not radek.startswith("a") and "dále jen" not in radek)
                         or (i == 1 and p["vyplneno"].startswith("a\n")), pred=6 if i == 0 else 0)
            continue
        c += 1
        odst(f"Článek {RIMSKE[c - 1] if c <= len(RIMSKE) else c}.\n{nazev}", WD_ALIGN_PARAGRAPH.CENTER, True, 11, pred=10)
        for i, p in enumerate(zap, 1):
            radky = p["vyplneno"].split("\n")
            prvni = True
            for radek in radky:
                if radek.startswith("- "):
                    odst("•  " + radek[2:], odsazeni=1.4)
                elif radek.strip():
                    par = d.add_paragraph()
                    par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                    par.paragraph_format.left_indent = Cm(0.8)
                    par.paragraph_format.first_line_indent = Cm(-0.8) if prvni else Cm(0)
                    par.add_run(f"{c}.{i}.\t" if prvni else "").bold = False
                    par.add_run(radek)
                    prvni = False
    u = s["udaje"] or {}
    odst(f"V {u.get('mesto_podpisu') or '…'} dne ………………", WD_ALIGN_PARAGRAPH.LEFT, pred=24)
    t = d.add_table(rows=1, cols=2)
    for bunka, (r, jm) in zip(t.rows[0].cells, ((role[0], u.get("dod_nazev", "")), (role[1], u.get("obj_nazev", "")))):
        bunka.paragraphs[0].add_run("\n\n\n…………………………………………\n" + r + "\n").bold = True
        bunka.paragraphs[0].add_run(jm).font.size = Pt(8.5)
    ud = udaje_vykresleni(s)
    from docx.enum.text import WD_BREAK
    for i, p in enumerate(prilohy_zapnute(s), 1):
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        odst(f"Příloha č. {i}", WD_ALIGN_PARAGRAPH.CENTER, True, 12, barva=(0x0F, 0x3F, 0x6B))
        odst(f"ke smlouvě č. {s['cislo']}", WD_ALIGN_PARAGRAPH.CENTER, velikost=9, barva=(0x55, 0x60, 0x6B))
        odst(nazev_prilohy(p, ud), WD_ALIGN_PARAGRAPH.CENTER, True, 11, pred=4)
        if p["typ"] == "nabidka":
            odst(text_prilohy(p, ud), WD_ALIGN_PARAGRAPH.CENTER, pred=12)
            odst(ZNACKA_NABIDKY, velikost=1, barva=(0xFF, 0xFF, 0xFF))     # v PDF se za tuto stránku vloží nabídka
        else:
            pravni.pis_odstavce(d, text_prilohy(p, ud))
    pata = sec.footer.paragraphs[0]
    pata.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = pata.add_run(f"{nadpis} · WOOD FORTE")
    run.font.size, run.font.color.rgb = Pt(8), RGBColor(0x88, 0x92, 0x9C)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


ZNACKA_NABIDKY = "WFK-PRILOHA-NABIDKA"


def vloz_nabidku_do_pdf(pdf_smlouvy, pdf_nabidky):
    """Za stránku se značkou ZNACKA_NABIDKY (titulní list přílohy) vloží stránky PDF nabídky."""
    from pypdf import PdfReader, PdfWriter
    r = PdfReader(io.BytesIO(pdf_smlouvy))
    n = PdfReader(io.BytesIO(pdf_nabidky))
    w = PdfWriter()
    vlozeno = False
    for stranka in r.pages:
        w.add_page(stranka)
        if not vlozeno and ZNACKA_NABIDKY in (stranka.extract_text() or "").replace(" ", ""):
            for sn in n.pages:
                w.add_page(sn)
            vlozeno = True
    if not vlozeno:
        for sn in n.pages:
            w.add_page(sn)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def soubor(s, pripona):
    return f"{kn.DRUHY[s['druh']].replace(' ', '_')}_{s['cislo']}.{pripona}"
