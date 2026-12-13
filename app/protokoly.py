"""Předávací protokoly (PP-RR-NNNN) a dodací listy (DL-RR-NNNN) – vyplňují se na tabletu u klienta.

Položky ze zakázky (nabídka / kalkulace), výsledek převzetí, vady, fotky, podpis prstem (PNG z canvasu) za obě strany.
Uzavřením se vytvoří PDF (reportlab), uloží se k protokolu, volitelně odejde klientovi e-mailem (Microsoft 365)
a zakázka se posune: dodací list → „Převzato klientem“, předávací protokol bez vad / s drobnými vadami → „Dokončeno“.
"""
import base64
import datetime as dt
import io
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit

PRAHA = ZoneInfo("Europe/Prague")
DRUHY = {"predavaci": "Předávací protokol", "dodaci": "Dodací list"}
PREFIX = {"predavaci": "PP", "dodaci": "DL"}
STAVY = {"koncept": "Rozpracovaný", "podepsano": "Podepsaný", "zruseno": "Zrušený"}
VYSLEDKY = {
    "predavaci": {"bez_vad": "Dílo převzato bez vad a nedodělků",
                  "drobne_vady": "Dílo převzato s drobnými vadami a nedodělky, které nebrání užívání",
                  "neprevzato": "Dílo NEPŘEVZATO – vady bránící užívání"},
    "dodaci": {"bez_vad": "Zboží převzato kompletní a bez zjevného poškození",
               "drobne_vady": "Zboží převzato s výhradou (viz poznámka)",
               "neprevzato": "Zboží NEPŘEVZATO"},
}
MAX_FOTO = 12 * 1024 * 1024
MAX_PODPIS = 600 * 1024


def _cislo(conn, druh):
    rok = dt.date.today().year
    n = conn.execute("INSERT INTO protokol_rada (druh, rok, posledni) VALUES (%s, %s, 1) ON CONFLICT (druh, rok) "
                     "DO UPDATE SET posledni = protokol_rada.posledni + 1 RETURNING posledni", (druh, rok)).fetchone()
    return f"{PREFIX[druh]}-{rok % 100:02d}-{n['posledni']:04d}"


def zaloz(conn, kdo, druh, zakazka_cislo):
    from . import pole_op, smlouvy, zakazky as zk
    if druh not in DRUHY:
        raise HTTPException(status_code=400, detail="Neznámý druh dokladu.")
    z = zk.detail(conn, zakazka_cislo)
    if not z:
        raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
    k = conn.execute("SELECT * FROM kalkulace WHERE id = %s", (z["kalkulace_id"],)).fetchone()
    n = conn.execute("SELECT polozky FROM nabidka WHERE poptavka_id = %s AND stav <> 'zrusena' "
                     "ORDER BY (stav = 'prijata') DESC, vytvoreno DESC LIMIT 1", (z["poptavka_id"],)).fetchone()
    pol = [{"nazev": x["name"], "mnozstvi": float(x.get("count") or 1), "mj": x.get("unit") or "kpl",
            "prevzato": True, "poznamka": ""} for x in ((n or {}).get("polozky") or pole_op.polozky(k))]
    _, odb = smlouvy.udaje_odberatele(conn, z["zakaznik_id"])
    jmeno = conn.execute("SELECT jmeno FROM uzivatel WHERE email = %s", (kdo,)).fetchone()
    p = conn.execute(
        "INSERT INTO protokol (cislo, druh, zakazka_id, zakaznik_id, misto, polozky, predal_jmeno, prevzal_jmeno, "
        "email_klient, vytvoril) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (_cislo(conn, druh), druh, z["id"], z["zakaznik_id"], z.get("misto") or "", Jsonb(pol),
         (jmeno or {}).get("jmeno") or kdo, odb["obj_zastoupen"].split(",")[0] if odb["obj_zastoupen"] else odb["obj_nazev"],
         odb["obj_email"], kdo)).fetchone()
    audit.zapis(conn, kdo, "protokol", p["cislo"], "zalozeni", None, {"druh": druh, "zakazka": zakazka_cislo})
    zk.udalost(conn, z["id"], kdo, "protokol", f"{DRUHY[druh]} {p['cislo']} založen")
    return p


def protokol(conn, cislo, zamknout=False):
    p = conn.execute("SELECT * FROM protokol WHERE cislo = %s" + (" FOR UPDATE" if zamknout else ""), (cislo,)).fetchone()
    if not p:
        raise HTTPException(status_code=404, detail="Protokol nenalezen.")
    return p


def detail(conn, cislo):
    return conn.execute(
        "SELECT p.*, zk.nazev AS zakaznik, zk.adresa AS zakaznik_adresa, zk.ico AS zakaznik_ico, z.cislo AS zakazka_cislo, "
        "z.stav AS zakazka_stav, pt.cislo AS poptavka_cislo, pt.produkt FROM protokol p "
        "JOIN zakaznik zk ON zk.id = p.zakaznik_id LEFT JOIN zakazka z ON z.id = p.zakazka_id "
        "LEFT JOIN poptavka pt ON pt.id = z.poptavka_id WHERE p.cislo = %s", (cislo,)).fetchone()


def fotky(conn, pid):
    return conn.execute("SELECT id, nazev, mime, vytvoreno, vytvoril, length(data) AS velikost FROM protokol_foto "
                        "WHERE protokol_id = %s ORDER BY id", (pid,)).fetchall()


def seznam(conn, druh="", stav="", q="", zakazka_id=None, limit=300):
    podm, arg = [], []
    for sl, h in (("p.druh", druh), ("p.stav", stav)):
        if h:
            podm.append(f"{sl} = %s"); arg.append(h)
    if zakazka_id:
        podm.append("p.zakazka_id = %s"); arg.append(zakazka_id)
    if q:
        podm.append("(p.cislo ILIKE %s OR zk.nazev ILIKE %s OR z.cislo ILIKE %s)"); arg += [f"%{q}%"] * 3
    return conn.execute(
        "SELECT p.id, p.cislo, p.druh, p.stav, p.datum, p.vysledek, p.misto, p.odeslano, p.uzavreno, zk.nazev AS zakaznik, "
        "z.cislo AS zakazka_cislo, (SELECT count(*) FROM protokol_foto f WHERE f.protokol_id = p.id) AS fotek "
        "FROM protokol p JOIN zakaznik zk ON zk.id = p.zakaznik_id LEFT JOIN zakazka z ON z.id = p.zakazka_id"
        + (" WHERE " + " AND ".join(podm) if podm else "") + " ORDER BY p.vytvoreno DESC LIMIT %s", (*arg, limit)).fetchall()


def _upravitelny(p):
    if p["stav"] != "koncept":
        raise HTTPException(status_code=409, detail="Podepsaný nebo zrušený protokol už nejde měnit.")


def _png(data_url):
    if not data_url:
        return None
    if not data_url.startswith("data:image/png;base64,"):
        raise HTTPException(status_code=400, detail="Neplatný podpis.")
    b = base64.b64decode(data_url.split(",", 1)[1])
    if len(b) > MAX_PODPIS:
        raise HTTPException(status_code=400, detail="Podpis je příliš velký.")
    return b


def uloz(conn, kdo, cislo, f):
    """f = formulář: datum, misto, vysledek, vady, poznamka, jména, polozky (pol_nazev/mnozstvi/mj/poznamka/prevzato),
    podpisy (data URL, prázdné = beze změny, 'smazat' = smazat), email_klient."""
    p = protokol(conn, cislo, zamknout=True)
    _upravitelny(p)
    nazvy = f.getlist("pol_nazev")
    mn, mj, pozn = f.getlist("pol_mnozstvi"), f.getlist("pol_mj"), f.getlist("pol_poznamka")
    prevzato = set(f.getlist("pol_prevzato"))
    pol = []
    for i, nazev in enumerate(nazvy):
        if not nazev.strip():
            continue
        try:
            m = float((mn[i] if i < len(mn) else "1").replace(",", ".") or 1)
        except ValueError:
            m = 1.0
        pol.append({"nazev": nazev.strip()[:300], "mnozstvi": m, "mj": (mj[i] if i < len(mj) else "")[:20],
                    "poznamka": (pozn[i] if i < len(pozn) else "")[:500], "prevzato": str(i) in prevzato})
    datum = p["datum"]
    if f.get("datum"):
        try:
            datum = dt.datetime.fromisoformat(f["datum"]).replace(tzinfo=PRAHA)
        except ValueError:
            pass
    sady = {"datum": datum, "misto": (f.get("misto") or "")[:500], "polozky": Jsonb(pol),
            "vysledek": f.get("vysledek") if f.get("vysledek") in VYSLEDKY[p["druh"]] else p["vysledek"],
            "vady": (f.get("vady") or "")[:5000], "poznamka": (f.get("poznamka") or "")[:5000],
            "predal_jmeno": (f.get("predal_jmeno") or "")[:200], "prevzal_jmeno": (f.get("prevzal_jmeno") or "")[:200],
            "email_klient": (f.get("email_klient") or "").strip().lower()[:200]}
    for pole in ("podpis_predal", "podpis_prevzal"):
        h = f.get(pole) or ""
        if h == "smazat":
            sady[pole] = None
        elif h:
            sady[pole] = _png(h)
    conn.execute("UPDATE protokol SET " + ", ".join(f"{k} = %s" for k in sady) + " WHERE id = %s", (*sady.values(), p["id"]))
    return protokol(conn, cislo)


def pridej_fotky(conn, kdo, cislo, soubory):
    p = protokol(conn, cislo, zamknout=True)
    _upravitelny(p)
    n = 0
    for nazev, mime, data in soubory:
        if not data:
            continue
        if not (mime or "").startswith("image/"):
            raise HTTPException(status_code=400, detail="Nahrávat jde jen fotky.")
        if len(data) > MAX_FOTO:
            raise HTTPException(status_code=400, detail="Fotka je větší než 12 MB.")
        fid = conn.execute("INSERT INTO protokol_foto (protokol_id, data, mime, nazev, vytvoril) VALUES (%s, %s, %s, %s, %s) "
                           "RETURNING id", (p["id"], data, mime, (nazev or "foto.jpg")[:200], kdo)).fetchone()["id"]
        from . import disk, disk_zapis
        disk.na_pozadi(disk_zapis.protokol_foto, fid, conn=conn)
        n += 1
    return n


def smaz_fotku(conn, cislo, fid):
    p = protokol(conn, cislo, zamknout=True)
    _upravitelny(p)
    conn.execute("DELETE FROM protokol_foto WHERE id = %s AND protokol_id = %s", (fid, p["id"]))


def foto(conn, cislo, fid):
    r = conn.execute("SELECT f.* FROM protokol_foto f JOIN protokol p ON p.id = f.protokol_id "
                     "WHERE p.cislo = %s AND f.id = %s", (cislo, fid)).fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Fotka nenalezena.")
    from .disk_zapis import nacti
    return {**r, "data": nacti(r["data"], r["disk_id"])}


def uzavri(conn, kdo, cislo, poslat=True, zaklad=""):
    """Podepsání: vyžaduje podpis přebírajícího; vytvoří PDF, pošle ho klientovi a posune zakázku."""
    from . import zakazky as zk
    p = protokol(conn, cislo, zamknout=True)
    _upravitelny(p)
    if not p["podpis_prevzal"]:
        raise HTTPException(status_code=400, detail="Chybí podpis přebírajícího (klienta).")
    if not p["prevzal_jmeno"].strip():
        raise HTTPException(status_code=400, detail="Doplňte jméno přebírajícího.")
    conn.execute("UPDATE protokol SET stav = 'podepsano', uzavrel = %s, uzavreno = now() WHERE id = %s", (kdo, p["id"]))
    d = detail(conn, cislo)
    pdf_data = pdf(conn, d)
    conn.execute("UPDATE protokol SET pdf = %s WHERE id = %s", (pdf_data, p["id"]))
    from . import disk, disk_zapis
    disk.na_pozadi(disk_zapis.protokol_pdf, p["id"], conn=conn)
    audit.zapis(conn, kdo, "protokol", cislo, "zmena", {"stav": "koncept"}, {"stav": "podepsano", "vysledek": p["vysledek"]})
    zprava = [f"{DRUHY[p['druh']]} {cislo} podepsán"]
    if p["zakazka_id"] and p["vysledek"] != "neprevzato":
        z = conn.execute("SELECT cislo, stav FROM zakazka WHERE id = %s", (p["zakazka_id"],)).fetchone()
        cil = "prevzato" if p["druh"] == "dodaci" else "dokonceno"
        poradi = zk.PORADI
        if z["stav"] in poradi and poradi.index(z["stav"]) < poradi.index(cil):
            try:
                zk.zmen_stav(conn, kdo, z["cislo"], cil, f"podle {DRUHY[p['druh']].lower()}u {cislo}")
                zprava.append(f"zakázka → {zk.STAVY[cil]}")
            except HTTPException as e:
                zprava.append(f"stav zakázky nezměněn ({e.detail})")
        zk.udalost(conn, p["zakazka_id"], kdo, "protokol", f"{DRUHY[p['druh']]} {cislo} podepsán – {VYSLEDKY[p['druh']][p['vysledek']]}")
    if poslat and p["email_klient"]:
        ok = posli(conn, kdo, cislo)
        zprava.append("PDF odesláno klientovi" if ok else "e-mail klientovi se nepodařilo odeslat")
    return ", ".join(zprava)


def posli(conn, kdo, cislo):
    from . import brany
    from .disk_zapis import nacti
    d = detail(conn, cislo)
    d = {**d, "pdf": nacti(d["pdf"], d.get("pdf_disk_id")) or None}
    if not d["pdf"] or not d["email_klient"]:
        return False
    druh = DRUHY[d["druh"]]
    text = (f"Dobrý den,\n\nv příloze posíláme {druh.lower()} {d['cislo']}"
            + (f" k zakázce {d['zakazka_cislo']}" if d["zakazka_cislo"] else "") + ".\n\nDěkujeme za důvěru.\nWOOD FORTE")
    if (d.get("jazyk") or "cs") != "cs":                    # e-mail v jazyce protokolu
        from . import preklady_dok
        radky = [r for r in text.split("\n") if r.strip()]
        sl = preklady_dok.dopln(conn, d["jazyk"], radky + [druh])
        text = "\n".join(sl.get(r.strip(), r) if r.strip() else r for r in text.split("\n"))
        druh = sl.get(druh, druh)
    html_t = text.replace("\n", "<br>")
    try:
        brany.email_odesli(brany.sestav_email(d["email_klient"], f"{druh} {d['cislo']} | WOOD FORTE", html_t, text,
                                              prilohy=[(f"{druh.replace(' ', '_')}_{d['cislo']}.pdf", "application/pdf", bytes(d["pdf"]))]))
    except brany.ChybaBrany:
        return False
    conn.execute("UPDATE protokol SET odeslano = now() WHERE id = %s", (d["id"],))
    audit.zapis(conn, kdo, "protokol", cislo, "zmena", None, {"odeslano": d["email_klient"]})
    return True


def zrus(conn, kdo, cislo):
    p = protokol(conn, cislo, zamknout=True)
    _upravitelny(p)
    conn.execute("UPDATE protokol SET stav = 'zruseno' WHERE id = %s", (p["id"],))
    audit.zapis(conn, kdo, "protokol", cislo, "zmena", {"stav": "koncept"}, {"stav": "zruseno"})


# --- PDF

def pdf(conn, d):
    """PDF protokolu v jazyce protokolu (volba u protokolu, předvyplněno jazykem uživatele)."""
    from . import preklady_dok
    return preklady_dok.vyrob(d.get("jazyk") or "cs", lambda: _pdf_cs(conn, d))


def _pdf_cs(conn, d):
    from PIL import Image as PILImage
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from . import nabidka_pdf, smlouvy
    nabidka_pdf._pisma()
    s = nabidka_pdf._styly()
    dod = smlouvy.udaje_dodavatele(conn)
    b = io.BytesIO()
    doc = SimpleDocTemplate(b, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"{DRUHY[d['druh']]} {d['cislo']}", author="WOOD FORTE")
    P = lambda t, st="text": Paragraph(t, s[st])                       # noqa: E731
    esc = lambda t: (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")  # noqa: E731
    obsah = [P(f"<b>{DRUHY[d['druh']].upper()}</b> č. {d['cislo']}", "nadpis"),
             P(f"Zakázka {d['zakazka_cislo'] or '—'} · {d['datum'].astimezone(PRAHA).strftime('%d. %m. %Y %H:%M')}"
               f" · místo: {esc(d['misto']) or '—'}", "maly"), Spacer(1, 4 * mm)]
    role = ("Předávající (zhotovitel)", "Přebírající (objednatel)") if d["druh"] == "predavaci" else \
           ("Dodavatel", "Odběratel")
    strany = Table([[P(f"<b>{role[0]}</b><br/>{esc(dod['dod_nazev'])}<br/>{esc(dod['dod_sidlo'])}<br/>IČO {dod['dod_ico']}"),
                     P(f"<b>{role[1]}</b><br/>{esc(d['zakaznik'])}<br/>{esc(d['zakaznik_adresa'])}"
                       + (f"<br/>IČO {d['zakaznik_ico']}" if d["zakaznik_ico"] else ""))]],
                   colWidths=[87 * mm, 87 * mm])
    strany.setStyle(TableStyle([("BOX", (0, 0), (0, 0), 0.5, colors.HexColor("#c9d3de")),
                                ("BOX", (1, 0), (1, 0), 0.5, colors.HexColor("#c9d3de")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                                ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    obsah += [strany, Spacer(1, 5 * mm), P("<b>Předmět předání</b>", "text")]
    radky = [[P("<b>Položka</b>", "maly"), P("<b>Množství</b>", "maly"), P("<b>Převzato</b>", "maly"), P("<b>Poznámka</b>", "maly")]]
    for x in d["polozky"]:
        radky.append([P(esc(x["nazev"]), "maly"), P(f"{x['mnozstvi']:g} {esc(x.get('mj') or '')}", "maly"),
                      P("ano" if x.get("prevzato") else "<b>ne</b>", "maly"), P(esc(x.get("poznamka")), "maly")])
    t = Table(radky, colWidths=[86 * mm, 24 * mm, 18 * mm, 46 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3f8")),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#d6dee7")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    obsah += [t, Spacer(1, 5 * mm),
              P(f"<b>Výsledek:</b> {VYSLEDKY[d['druh']][d['vysledek']]}", "text")]
    if d["vady"].strip():
        obsah.append(P(f"<b>{'Vady a nedodělky (lhůta k odstranění)' if d['druh'] == 'predavaci' else 'Výhrady a poškození'}:</b><br/>"
                       f"{esc(d['vady'])}", "text"))
    if d["poznamka"].strip():
        obsah.append(P(f"<b>Poznámka:</b> {esc(d['poznamka'])}", "text"))
    if d["druh"] == "predavaci":
        obsah.append(P("Podpisem protokolu objednatel potvrzuje převzetí díla v uvedeném stavu. Dnem podpisu začíná běžet "
                       "záruční doba podle smlouvy.", "maly"))
    else:
        obsah.append(P("Podpisem dodacího listu odběratel potvrzuje převzetí uvedeného zboží. Skryté vady oznámí bez "
                       "zbytečného odkladu po jejich zjištění.", "maly"))

    def podpis(data):
        if not data:
            return P("<br/><br/>(bez podpisu)", "maly")
        im = PILImage.open(io.BytesIO(bytes(data)))
        w, h = im.size
        sirka = 60 * mm
        return Image(io.BytesIO(bytes(data)), width=sirka, height=sirka * h / w if w else 20 * mm)
    cas = d["uzavreno"].astimezone(PRAHA).strftime("%d. %m. %Y %H:%M") if d["uzavreno"] else ""
    pod = Table([[P(f"<b>{role[0]}</b>", "maly"), P(f"<b>{role[1]}</b>", "maly")],
                 [podpis(d["podpis_predal"]), podpis(d["podpis_prevzal"])],
                 [P(f"{esc(d['predal_jmeno'])}<br/>{cas}", "maly"), P(f"{esc(d['prevzal_jmeno'])}<br/>{cas}", "maly")]],
                colWidths=[87 * mm, 87 * mm])
    pod.setStyle(TableStyle([("LINEABOVE", (0, 2), (-1, 2), 0.5, colors.HexColor("#8a97a5")), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    obsah += [Spacer(1, 6 * mm), KeepTogether([pod])]
    from .disk_zapis import nacti
    fot = [{"data": nacti(x["data"], x["disk_id"])} for x in
           conn.execute("SELECT data, disk_id FROM protokol_foto WHERE protokol_id = %s ORDER BY id", (d["id"],)).fetchall()]
    if fot:
        obsah += [Spacer(1, 6 * mm), P(f"<b>Fotodokumentace</b> ({len(fot)})", "text")]
        bunky, radek = [], []
        for x in fot:
            try:
                im = PILImage.open(io.BytesIO(bytes(x["data"])))
                im.thumbnail((900, 900))
                bb = io.BytesIO()
                im.convert("RGB").save(bb, "JPEG", quality=78)
                w, h = im.size
                sirka = 55 * mm
                radek.append(Image(io.BytesIO(bb.getvalue()), width=sirka, height=sirka * h / w))
            except Exception:
                continue
            if len(radek) == 3:
                bunky.append(radek); radek = []
        if radek:
            bunky.append(radek + [""] * (3 - len(radek)))
        if bunky:
            ft = Table(bunky, colWidths=[58 * mm] * 3)
            ft.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            obsah.append(ft)
    doc.build(obsah)
    return b.getvalue()
