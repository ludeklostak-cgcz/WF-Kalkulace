"""Právní dokumenty (VOP, Zásady ochrany osobních údajů) a texty s asistencí Clauda (přílohy smluv, články dokumentů).

- Pracovní znění dokumentu je v pravni_dokument.clanky (seznam článků {kod, nazev, text, pro}); „Vydat verzi“ uloží
  snímek do pravni_dokument_verze s verzí, účinností a adresou na webu. Smlouvy berou údaje vop_url / vop_verze /
  vop_platnost / gdpr_url z poslední vydané verze (dokud žádná není, z pracovního znění).
- Dokumenty se zveřejňují na webu – aplikace dává Word, PDF a HTML k vložení na web.
- Claude: claude_text() – jedno volání, výstup je holý text ve formátu pasáží (řádek = odstavec, „- “ odrážka,
  „# “ mezititulek). Bez klíče ANTHROPIC_API_KEY vrací chybu 409.
"""
import datetime as dt
import html
import io
import os
import re

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import audit
from . import pravni_texty as pt

PRO = {"vse": "pro všechny", "osoba": "jen spotřebitelé", "firma": "jen podnikatelé"}
RIMSKE = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII",
          "XVIII", "XIX", "XX"]


# ---------------------------------------------------------------- Claude

PRAVIDLA_TEXTU = """Pravidla výstupu:
- Piš česky, právně přesně, ale srozumitelně; žádné vymyšlené ceny, termíny ani čísla – co neznáš, nahraď
  zástupným údajem ve složených závorkách ze seznamu níže, nebo tečkami „……“.
- Výstup je JEN samotný text (bez úvodu, bez komentáře, bez Markdownu kromě níže uvedeného).
- Každý řádek = samostatný odstavec. Řádek začínající „- “ = odrážka. Řádek začínající „# “ = mezititulek.
- Žádné číslování odstavců (čísluje aplikace), žádné tabulky."""


def ai_zapnuto():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def claude_text(zadani):
    """Jedno volání Clauda → text. (V testech se nahrazuje.)"""
    if not ai_zapnuto():
        raise HTTPException(status_code=409, detail="Claude není v aplikaci zapnutý (chybí klíč ANTHROPIC_API_KEY).")
    import anthropic

    from . import ai
    klient = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=180, max_retries=1)
    try:
        odp = klient.messages.create(model=ai.MODEL, max_tokens=8000, messages=[{"role": "user", "content": zadani}])
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"Claude neodpověděl: {str(e)[:300]}")
    return _ocisti("".join(b.text for b in odp.content if getattr(b, "type", "") == "text"))


def _ocisti(text):
    text = text.strip().replace("\r\n", "\n")
    text = re.sub(r"^```[a-z]*\n|\n```$", "", text)
    radky = []
    for r in text.split("\n"):
        r = r.rstrip()
        r = re.sub(r"^#{2,}\s*", "# ", r)                  # ## nadpis → # nadpis
        r = re.sub(r"^[*•]\s+", "- ", r)                    # * odrážka → - odrážka
        r = r.replace("**", "")
        if r.strip():
            radky.append(r)
    return "\n".join(radky)


def zadani_textu(co, kontext, pokyn, stavajici="", udaje_popis=()):
    casti = [f"Jsi právník firmy WOOD FORTE (Comfort group, s.r.o. – výroba a montáž dřevěných konstrukcí: krovy, "
             f"pergoly, carporty, schodiště, dveře, nábytek). Úkol: {co}", "", "Kontext:", kontext.strip()]
    if stavajici.strip():
        casti += ["", "Stávající znění (uprav podle pokynu, zachovej, co pokyn nemění):", stavajici.strip()]
    casti += ["", "Pokyn uživatele:", (pokyn or "").strip() or "(bez dalšího pokynu – napiš kvalitní standardní znění)",
              "", PRAVIDLA_TEXTU]
    if udaje_popis:
        casti += ["", "Zástupné údaje, které smíš použít:"] + [f"- {{{k}}} = {p}" for k, p in udaje_popis]
    return "\n".join(casti)


# ---------------------------------------------------------------- dokumenty

def zajisti(conn):
    for kod, d in pt.DOKUMENTY.items():
        conn.execute("INSERT INTO pravni_dokument (kod, nazev, clanky) VALUES (%s, %s, %s) ON CONFLICT (kod) DO NOTHING",
                     (kod, d["nazev"], Jsonb(d["clanky"])))


def dokument(conn, kod):
    zajisti(conn)
    d = conn.execute("SELECT * FROM pravni_dokument WHERE kod = %s", (kod,)).fetchone()
    if not d:
        raise HTTPException(status_code=404, detail="Dokument nenalezen.")
    return d


def dokumenty(conn):
    zajisti(conn)
    return conn.execute("SELECT d.*, (SELECT count(*) FROM pravni_dokument_verze v WHERE v.dokument = d.kod) AS verzi "
                        "FROM pravni_dokument d ORDER BY d.kod = 'gdpr', d.kod").fetchall()


def verze(conn, kod):
    return conn.execute("SELECT id, verze, platnost_od, url, vydal, vydano FROM pravni_dokument_verze WHERE dokument = %s "
                        "ORDER BY id DESC", (kod,)).fetchall()


def verze_detail(conn, vid):
    v = conn.execute("SELECT * FROM pravni_dokument_verze WHERE id = %s", (vid,)).fetchone()
    if not v:
        raise HTTPException(status_code=404, detail="Verze nenalezena.")
    return v


def _uloz_clanky(conn, kdo, kod, clanky, puvodni=None):
    conn.execute("UPDATE pravni_dokument SET clanky = %s, upravil = %s, upraveno = now() WHERE kod = %s",
                 (Jsonb(clanky), kdo, kod))
    audit.zapis(conn, kdo, "pravni_dokument", kod, "zmena", puvodni, None)


def uloz_clanek(conn, kdo, kod, ck, nazev, text, pro):
    d = dokument(conn, kod)
    cl = [dict(c) for c in d["clanky"]]
    c = next((c for c in cl if c["kod"] == ck), None)
    if not c:
        raise HTTPException(status_code=404, detail="Článek nenalezen.")
    puvodni = {"clanek": ck, "text": c["text"]}
    c.update(nazev=(nazev or c["nazev"]).strip()[:200], text=(text or "").strip().replace("\r\n", "\n"),
             pro=pro if pro in PRO else c.get("pro", "vse"))
    _uloz_clanky(conn, kdo, kod, cl, puvodni)


def pridej_clanek(conn, kdo, kod, nazev, text="", pred_kod=None):
    d = dokument(conn, kod)
    cl = [dict(c) for c in d["clanky"]]
    novy = {"kod": f"c{int(dt.datetime.now().timestamp() * 1000) % 10**9}", "nazev": (nazev or "").strip()[:200] or "Nový článek",
            "text": (text or "").strip(), "pro": "vse"}
    idx = next((i for i, c in enumerate(cl) if c["kod"] == (pred_kod or "zaver")), len(cl))
    cl.insert(idx, novy)
    _uloz_clanky(conn, kdo, kod, cl)
    return novy["kod"]


def posun_clanek(conn, kdo, kod, ck, smer):
    d = dokument(conn, kod)
    cl = [dict(c) for c in d["clanky"]]
    i = next((i for i, c in enumerate(cl) if c["kod"] == ck), None)
    j = (i or 0) + (-1 if smer == "nahoru" else 1)
    if i is None or not 0 <= j < len(cl):
        return
    cl[i], cl[j] = cl[j], cl[i]
    _uloz_clanky(conn, kdo, kod, cl)


def smaz_clanek(conn, kdo, kod, ck):
    d = dokument(conn, kod)
    _uloz_clanky(conn, kdo, kod, [c for c in d["clanky"] if c["kod"] != ck], {"smazan_clanek": ck})


def vychozi_clanek(kod, ck):
    return next((c for c in pt.DOKUMENTY[kod]["clanky"] if c["kod"] == ck), None) if kod in pt.DOKUMENTY else None


def nastav(conn, kdo, kod, url):
    dokument(conn, kod)
    conn.execute("UPDATE pravni_dokument SET url = %s, upravil = %s, upraveno = now() WHERE kod = %s",
                 ((url or "").strip()[:300], kdo, kod))


def vydej(conn, kdo, kod, verze_txt, platnost_od, url):
    d = dokument(conn, kod)
    if not (verze_txt or "").strip() or not platnost_od:
        raise HTTPException(status_code=400, detail="Doplňte označení verze a datum účinnosti.")
    url = (url or d["url"] or "").strip()[:300]
    conn.execute("UPDATE pravni_dokument SET verze = %s, platnost_od = %s, url = %s, upravil = %s, upraveno = now() "
                 "WHERE kod = %s", (verze_txt.strip()[:50], platnost_od, url, kdo, kod))
    v = conn.execute("INSERT INTO pravni_dokument_verze (dokument, verze, platnost_od, url, clanky, vydal) "
                     "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                     (kod, verze_txt.strip()[:50], platnost_od, url, Jsonb(d["clanky"]), kdo)).fetchone()
    audit.zapis(conn, kdo, "pravni_dokument", kod, "vydani", None, {"verze": verze_txt, "platnost_od": str(platnost_od)})
    return v["id"]


def udaje_pro_smlouvu(conn):
    """{vop_url, vop_verze, vop_platnost, gdpr_url} z poslední vydané verze, jinak z pracovního znění."""
    zajisti(conn)
    out = {}
    for kod in ("vop", "gdpr"):
        d = conn.execute("SELECT * FROM pravni_dokument WHERE kod = %s", (kod,)).fetchone()
        v = conn.execute("SELECT * FROM pravni_dokument_verze WHERE dokument = %s ORDER BY id DESC LIMIT 1", (kod,)).fetchone()
        url = (v["url"] if v and v["url"] else d["url"]) or ""
        out[f"{kod}_url"] = url
        if kod == "vop":
            out["vop_verze"] = v["verze"] if v else ""
            pl = v["platnost_od"] if v else None
            out["vop_platnost"] = f"{pl.day}. {pl.month}. {pl.year}" if pl else ""
    return out


def _udaje_textu(conn, kod, d):
    from . import smlouvy as sm
    u = {**sm.udaje_dodavatele(conn), **udaje_pro_smlouvu(conn)}
    u[f"{kod}_url"] = d.get("url") or u.get(f"{kod}_url", "")
    return u


def vyplnene(conn, kod, d):
    """Články s doplněnými údaji (dodavatel, adresy dokumentů)."""
    from . import smlouvy as sm
    u = _udaje_textu(conn, kod, d)
    return [dict(c, vyplneno=sm.vypln(c["text"], u)) for c in d["clanky"]]


# ---------------------------------------------------------------- výstupy

def _odstavce(text, cislo_cl=None):
    """Text článku → [(druh, text, číslo)] – druh: p odstavec, li odrážka, h mezititulek."""
    out, i = [], 0
    for r in text.split("\n"):
        if not r.strip():
            continue
        if r.startswith("- "):
            out.append(("li", r[2:], ""))
        elif r.startswith("# "):
            out.append(("h", r[2:], ""))
        else:
            i += 1
            out.append(("p", r, f"{cislo_cl}.{i}." if cislo_cl else ""))
    return out


def html_dokumentu(nazev, clanky, podnadpis="", pro_web=False):
    h = [f"<h1>{html.escape(nazev)}</h1>"]
    if podnadpis:
        h.append(f"<p class='pod'>{html.escape(podnadpis)}</p>")
    for i, c in enumerate(clanky, 1):
        h.append(f"<h2>{RIMSKE[i - 1] if i <= len(RIMSKE) else i}. {html.escape(c['nazev'])}</h2>")
        ul = []
        for druh, t, cis in _odstavce(c.get("vyplneno", c["text"]), i):
            if druh == "li":
                ul.append(f"<li>{html.escape(t)}</li>")
                continue
            if ul:
                h.append("<ul>" + "".join(ul) + "</ul>"); ul = []
            if druh == "h":
                h.append(f"<h3>{html.escape(t)}</h3>")
            else:
                h.append(f"<p><span class='c'>{cis}</span> {html.escape(t)}</p>")
        if ul:
            h.append("<ul>" + "".join(ul) + "</ul>")
    telo = "\n".join(h)
    if not pro_web:
        return telo
    return ("<!DOCTYPE html>\n<html lang=\"cs\"><head><meta charset=\"utf-8\"><title>" + html.escape(nazev) +
            "</title><style>body{font-family:Arial,sans-serif;max-width:820px;margin:32px auto;padding:0 16px;line-height:1.55;"
            "color:#1d2733}h1{font-size:26px}h2{font-size:18px;margin-top:28px}h3{font-size:15px}.pod{color:#5b6773}"
            ".c{font-weight:600;color:#5b6773}</style></head><body>\n" + telo + "\n</body></html>\n")


def docx_dokumentu(nazev, clanky, podnadpis=""):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor
    d = Document()
    sec = d.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.2)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Arial", Pt(10)
    st.paragraph_format.space_after = Pt(4)
    p = d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(nazev.upper()); r.bold = True; r.font.size = Pt(15); r.font.color.rgb = RGBColor(0x0F, 0x3F, 0x6B)
    if podnadpis:
        p = d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(podnadpis); r.font.size = Pt(9); r.font.color.rgb = RGBColor(0x55, 0x60, 0x6B)
    for i, c in enumerate(clanky, 1):
        p = d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(10)
        r = p.add_run(f"Článek {RIMSKE[i - 1] if i <= len(RIMSKE) else i}.\n{c['nazev']}"); r.bold = True; r.font.size = Pt(11)
        pis_odstavce(d, c.get("vyplneno", c["text"]), i)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def pis_odstavce(d, text, cislo_cl=None):
    """Zapíše text (formát pasáží) do dokumentu python-docx; cislo_cl → odstavce 1.1., 1.2. …"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt
    for druh, t, cis in _odstavce(text, cislo_cl):
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if druh == "li":
            p.paragraph_format.left_indent = Cm(1.4)
            p.add_run("•  " + t)
        elif druh == "h":
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(8)
            r = p.add_run(t); r.bold = True
        else:
            if cis:
                p.paragraph_format.left_indent = Cm(0.8)
                p.paragraph_format.first_line_indent = Cm(-0.8)
                p.add_run(cis + "\t")
            p.add_run(t)
