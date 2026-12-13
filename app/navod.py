"""Návod k aplikaci (F1).

Kapitoly jsou v tabulce navod_kapitola (po jazycích). Výchozí obsah je BALÍK v repozitáři: app/navod/<jazyk>/*.md
(hlavička YAML-like: klic, nazev, nadrazena, poradi, stranky) a obrázky v app/static/navod/. Při prvním otevření
se balík načte sám; s novou verzí aplikace admin v Nastavení → Návod klikne „Načíst aktualizovaný návod“ – nové
a nezměněné kapitoly se převezmou, ručně upravené se nepřepíšou bez jeho volby (konflikt).

F1 na stránce otevře kapitolu, jejíž „stranky“ odpovídají adrese (čísla v adrese = :id, '*' na konci = vše pod).
"""
import hashlib
import re
from pathlib import Path

import markdown as md
import nh3
from fastapi import HTTPException

from . import audit
from .napoveda import klic_stranky

BALIK = Path(__file__).parent / "navod"
JAZYKY = {"cs": "Čeština", "sk": "Slovenčina"}
VYCHOZI_KAPITOLA = "uvod"

_ZNACKY = {"h1", "h2", "h3", "h4", "p", "br", "hr", "strong", "b", "em", "i", "u", "s", "code", "pre", "blockquote",
           "ul", "ol", "li", "a", "img", "table", "thead", "tbody", "tr", "th", "td", "div", "span", "kbd", "figure",
           "figcaption", "details", "summary", "sup", "sub"}
_ATRIBUTY = {"a": {"href", "title"}, "img": {"src", "alt", "title", "width", "height", "loading"},
             "div": {"class"}, "span": {"class"}, "p": {"class"}, "td": {"align"}, "th": {"align"},
             "h2": {"id"}, "h3": {"id"}, "h4": {"id"}, "figure": {"class"}, "table": {"class"}, "code": {"class"}}


# --- balík ---------------------------------------------------------------------------------------------------------
def _hlavicka(text):
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        raise ValueError("Kapitola nemá hlavičku ---")
    hl = {}
    for radek in m.group(1).splitlines():
        if ":" in radek:
            k, v = radek.split(":", 1)
            hl[k.strip()] = v.strip()
    return hl, m.group(2).strip() + "\n"


def nacti_balik(jazyk="cs"):
    """Kapitoly z repozitáře: [{klic, nazev, nadrazena, poradi, stranky, obsah, otisk}]."""
    adr = BALIK / jazyk
    out = []
    for soubor in sorted(adr.glob("*.md")) if adr.is_dir() else []:
        hl, obsah = _hlavicka(soubor.read_text(encoding="utf-8"))
        k = {"klic": hl["klic"], "nazev": hl["nazev"], "nadrazena": hl.get("nadrazena") or None,
             "poradi": int(hl.get("poradi") or 100),
             "stranky": [s.strip() for s in (hl.get("stranky") or "").split(",") if s.strip()], "obsah": obsah}
        k["otisk"] = otisk(k)
        out.append(k)
    return out


def otisk(k):
    t = "\x1f".join([k["nazev"], k.get("nadrazena") or "", str(k["poradi"]), ",".join(k["stranky"]), k["obsah"]])
    return hashlib.sha1(t.encode()).hexdigest()[:12]


def _uloz_z_baliku(conn, k, jazyk, kdo):
    conn.execute(
        "INSERT INTO navod_kapitola (klic, jazyk, nadrazena, poradi, nazev, obsah, stranky, zdroj, otisk_baliku, upraveno, "
        "skryta, zmenil, zmeneno) VALUES (%(klic)s, %(j)s, %(nadrazena)s, %(poradi)s, %(nazev)s, %(obsah)s, %(stranky)s, "
        "'balik', %(otisk)s, false, false, %(kdo)s, now()) ON CONFLICT (klic, jazyk) DO UPDATE SET nadrazena = EXCLUDED.nadrazena, "
        "poradi = EXCLUDED.poradi, nazev = EXCLUDED.nazev, obsah = EXCLUDED.obsah, stranky = EXCLUDED.stranky, zdroj = 'balik', "
        "otisk_baliku = EXCLUDED.otisk_baliku, upraveno = false, zmenil = EXCLUDED.zmenil, zmeneno = now()",
        {**k, "j": jazyk, "kdo": kdo})


def zajisti(conn, jazyk="cs"):
    """Prázdný návod → načte celý balík (první spuštění)."""
    if conn.execute("SELECT 1 FROM navod_kapitola WHERE jazyk = %s LIMIT 1", (jazyk,)).fetchone():
        return
    for k in nacti_balik(jazyk):
        _uloz_z_baliku(conn, k, jazyk, "system")


def rozdil(conn, jazyk="cs"):
    """Porovnání balíku s návodem v aplikaci: [{klic, nazev, stav}] – nova / zmenena / konflikt / shodna / vlastni."""
    db_k = {r["klic"]: r for r in conn.execute("SELECT * FROM navod_kapitola WHERE jazyk = %s", (jazyk,))}
    out = []
    for k in nacti_balik(jazyk):
        r = db_k.pop(k["klic"], None)
        if r is None:
            stav = "nova"
        elif r["otisk_baliku"] == k["otisk"]:
            stav = "shodna"
        elif r["upraveno"] or r["zdroj"] == "rucne":
            stav = "konflikt"
        else:
            stav = "zmenena"
        out.append({"klic": k["klic"], "nazev": k["nazev"], "stav": stav, "upraveno": bool(r and r["upraveno"])})
    out += [{"klic": r["klic"], "nazev": r["nazev"], "stav": "vlastni", "upraveno": True} for r in db_k.values()]
    return out


def nacti_aktualizaci(conn, kdo, jazyk="cs", prevzit=(), ponechat=()):
    """Převezme nové a změněné kapitoly; u konfliktů podle volby (prevzit = přepsat balíkem, ponechat = moje)."""
    balik = {k["klic"]: k for k in nacti_balik(jazyk)}
    pocet = 0
    for r in rozdil(conn, jazyk):
        k = balik.get(r["klic"])
        if r["stav"] in ("nova", "zmenena") or (r["stav"] == "konflikt" and r["klic"] in prevzit):
            _uloz_z_baliku(conn, k, jazyk, kdo)
            pocet += 1
        elif r["stav"] == "konflikt" and r["klic"] in ponechat:      # beru na vědomí – moje verze zůstává
            conn.execute("UPDATE navod_kapitola SET otisk_baliku = %s WHERE klic = %s AND jazyk = %s",
                         (k["otisk"], r["klic"], jazyk))
    audit.zapis(conn, kdo, "navod", jazyk, "aktualizace", None, {"prevzato": pocet})
    return pocet


# --- čtení ---------------------------------------------------------------------------------------------------------
def kapitoly(conn, jazyk="cs", vcetne_skrytych=False):
    """Kapitoly jazyka; cizí jazyk = české kapitoly nahrazené přeloženými (nepřeložené zůstanou česky)."""
    zajisti(conn, "cs")
    sql = "SELECT * FROM navod_kapitola WHERE jazyk = %s" + ("" if vcetne_skrytych else " AND NOT skryta") + " ORDER BY poradi, nazev"
    cs = conn.execute(sql, ("cs",)).fetchall()
    if jazyk == "cs":
        return cs
    cizi = {r["klic"]: r for r in conn.execute(sql, (jazyk,)).fetchall()}
    out = [cizi.pop(k["klic"], k) for k in cs]
    return sorted(out + list(cizi.values()), key=lambda r: (r["poradi"], r["nazev"]))


def stav_prekladu(conn, jazyk):
    """{klic: 'chybi' | 'zastaraly' | 'prelozeno' | 'upraveno'} – překlad kapitol vůči češtině."""
    cizi = {r["klic"]: r for r in conn.execute("SELECT * FROM navod_kapitola WHERE jazyk = %s", (jazyk,))}
    out = {}
    for k in kapitoly(conn, "cs", vcetne_skrytych=True):
        r = cizi.get(k["klic"])
        if r is None:
            out[k["klic"]] = "chybi"
        elif r["otisk_baliku"] != _otisk_kapitoly(k):
            out[k["klic"]] = "upraveno" if r["upraveno"] else "zastaraly"
        else:
            out[k["klic"]] = "upraveno" if r["upraveno"] else "prelozeno"
    return out


def _otisk_kapitoly(r):
    return otisk({"nazev": r["nazev"], "nadrazena": r["nadrazena"], "poradi": r["poradi"], "stranky": list(r["stranky"] or []),
                  "obsah": r["obsah"]})


def prelozit_dalsi(conn, kdo, jazyk, claude=None):
    """Přeloží Claudem další chybějící nebo zastaralou (ručně neupravenou) kapitolu. Vrací (klic, zbývá)."""
    import json as _json

    from . import preklady
    if jazyk not in JAZYKY or jazyk == "cs":
        raise HTTPException(status_code=400, detail="Neplatný jazyk.")
    stav = stav_prekladu(conn, jazyk)
    cekaji = [k for k in kapitoly(conn, "cs", vcetne_skrytych=True) if stav.get(k["klic"]) in ("chybi", "zastaraly")]
    if not cekaji:
        return None, 0
    k = cekaji[0]
    pojmy = "\n".join(f"- {a} → {b}" for a, b in preklady.POJMY.get(jazyk, []))
    zadani = (f"Přelož kapitolu návodu k podnikové aplikaci WOOD FORTE ERP z češtiny do jazyka {JAZYKY[jazyk]}. Text je "
              f"Markdown: zachovej přesně strukturu, nadpisy, tabulky, odkazy a jejich adresy (/navod/k/…, /static/…), "
              f"obrázky, značky <kbd>, rámečky „!!! druh \"Titulek\"“ (přelož jen titulek, druh nech) a odsazení. "
              f"Názvy tlačítek a menu přelož stejně jako v rozhraní aplikace. Odborné pojmy:\n{pojmy}\n\n"
              f"Vrať POUZE JSON {{\"nazev\": \"…\", \"obsah\": \"…\"}}.\n\nNÁZEV: {k['nazev']}\n\nOBSAH:\n{k['obsah']}")
    odp = (claude or preklady._claude)(zadani)
    m = re.search(r"\{.*\}", odp, re.S)
    try:
        d = _json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    if not d.get("nazev") or not d.get("obsah"):
        raise HTTPException(status_code=502, detail=f"Překlad kapitoly „{k['nazev']}“ se nepovedl – zkuste znovu.")
    conn.execute(
        "INSERT INTO navod_kapitola (klic, jazyk, nadrazena, poradi, nazev, obsah, stranky, zdroj, otisk_baliku, upraveno, "
        "skryta, zmenil, zmeneno) VALUES (%s, %s, %s, %s, %s, %s, %s, 'rucne', %s, false, %s, %s, now()) "
        "ON CONFLICT (klic, jazyk) DO UPDATE SET nadrazena = EXCLUDED.nadrazena, poradi = EXCLUDED.poradi, nazev = EXCLUDED.nazev, "
        "obsah = EXCLUDED.obsah, stranky = EXCLUDED.stranky, otisk_baliku = EXCLUDED.otisk_baliku, upraveno = false, "
        "skryta = EXCLUDED.skryta, zmenil = EXCLUDED.zmenil, zmeneno = now()",
        (k["klic"], jazyk, k["nadrazena"], k["poradi"], str(d["nazev"])[:200], str(d["obsah"])[:200_000],
         list(k["stranky"] or []), _otisk_kapitoly(k), k["skryta"], kdo))
    return k["klic"], len(cekaji) - 1


def strom(kap):
    """Kapitoly jako strom (kořeny s .deti), pořadí podle 'poradi'."""
    deti = {}
    for k in kap:
        deti.setdefault(k["nadrazena"], []).append(k)
    klice = {k["klic"] for k in kap}

    def uzel(k):
        return {**k, "deti": [uzel(d) for d in deti.get(k["klic"], [])]}
    return [uzel(k) for k in kap if not k["nadrazena"] or k["nadrazena"] not in klice]


def kapitola(conn, klic, jazyk="cs"):
    zajisti(conn, "cs")
    k = conn.execute("SELECT * FROM navod_kapitola WHERE klic = %s AND jazyk = %s", (klic, jazyk)).fetchone()
    if k is None and jazyk != "cs":                       # chybí překlad → česká kapitola
        k = conn.execute("SELECT * FROM navod_kapitola WHERE klic = %s AND jazyk = 'cs'", (klic,)).fetchone()
    return k


def _shoda(vzor, klic):
    """Délka shody vzoru stránky s klíčem adresy (0 = neshoduje)."""
    if vzor.endswith("*"):
        z = vzor[:-1].rstrip("/")
        return len(z) if klic == z or klic.startswith(z + "/") else 0
    return len(vzor) + 1000 if vzor == klic else 0


def pro_stranku(conn, cesta, jazyk="cs"):
    """Kapitola pro F1 na dané adrese (nejpřesnější shoda), jinak úvod."""
    klic = klic_stranky(cesta)
    nej, skore = None, 0
    for k in kapitoly(conn, jazyk):
        for vzor in k["stranky"] or []:
            s = _shoda(vzor, klic)
            if s > skore:
                nej, skore = k, s
    return nej or kapitola(conn, VYCHOZI_KAPITOLA, jazyk)


def hledej(conn, q, jazyk="cs"):
    q = (q or "").strip()
    if len(q) < 2:
        return []
    return conn.execute("SELECT klic, nazev, obsah FROM navod_kapitola WHERE jazyk = %s AND NOT skryta AND "
                        "(nazev ILIKE %s OR obsah ILIKE %s) ORDER BY (nazev ILIKE %s) DESC, poradi LIMIT 30",
                        (jazyk, f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()


def ukazka(obsah, q, delka=160):
    t = re.sub(r"[#*_`>!\[\]()|-]+", " ", obsah)
    t = re.sub(r"\s+", " ", t)
    i = t.lower().find((q or "").lower())
    i = max(0, i - 50)
    return ("…" if i else "") + t[i:i + delka].strip() + "…"


def html(obsah):
    """Markdown → bezpečné HTML (tabulky, rámečky „!!! tip“, obrázky, odkazy, klávesy <kbd>)."""
    h = md.markdown(obsah or "", extensions=["tables", "admonition", "attr_list", "sane_lists", "toc"],
                    extension_configs={"toc": {"permalink": False}}, output_format="html")
    return nh3.clean(h, tags=_ZNACKY, attributes=_ATRIBUTY, url_schemes={"http", "https", "mailto"},
                     link_rel="noopener noreferrer")


# --- úpravy (Nastavení → Návod) ----------------------------------------------------------------------------------
def _stranky_z_textu(t):
    return [s.strip() for s in re.split(r"[,\n]", t or "") if s.strip()][:40]


def uloz(conn, kdo, klic, jazyk, form):
    nazev = (form.get("nazev") or "").strip()[:200]
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název kapitoly.")
    try:
        poradi = int(form.get("poradi") or 100)
    except ValueError:
        raise HTTPException(status_code=400, detail="Pořadí musí být celé číslo.")
    d = {"nazev": nazev, "obsah": (form.get("obsah") or "")[:200_000], "poradi": poradi,
         "nadrazena": (form.get("nadrazena") or "").strip() or None,
         "stranky": _stranky_z_textu(form.get("stranky")), "skryta": bool(form.get("skryta"))}
    if d["nadrazena"] == klic:
        d["nadrazena"] = None
    stary = conn.execute("SELECT * FROM navod_kapitola WHERE klic = %s AND jazyk = %s", (klic, jazyk)).fetchone()
    if stary is None:
        raise HTTPException(status_code=404, detail="Kapitola nenalezena.")
    conn.execute("UPDATE navod_kapitola SET nazev = %(nazev)s, obsah = %(obsah)s, poradi = %(poradi)s, "
                 "nadrazena = %(nadrazena)s, stranky = %(stranky)s, skryta = %(skryta)s, upraveno = true, zmenil = %(kdo)s, "
                 "zmeneno = now() WHERE id = %(id)s", {**d, "kdo": kdo, "id": stary["id"]})
    audit.zapis(conn, kdo, "navod", f"{jazyk}/{klic}", "zmena", {"nazev": stary["nazev"]}, {"nazev": nazev})


def zaloz(conn, kdo, jazyk, nazev, nadrazena=None):
    nazev = (nazev or "").strip()[:200]
    if not nazev:
        raise HTTPException(status_code=400, detail="Vyplňte název kapitoly.")
    zaklad = re.sub(r"[^a-z0-9]+", "-", nazev.lower().encode("ascii", "ignore").decode()).strip("-")[:40] or "kapitola"
    klic, n = zaklad, 1
    while conn.execute("SELECT 1 FROM navod_kapitola WHERE klic = %s AND jazyk = %s", (klic, jazyk)).fetchone():
        n += 1
        klic = f"{zaklad}-{n}"
    conn.execute("INSERT INTO navod_kapitola (klic, jazyk, nadrazena, nazev, obsah, zdroj, upraveno, zmenil) "
                 "VALUES (%s, %s, %s, %s, '', 'rucne', true, %s)", (klic, jazyk, nadrazena or None, nazev, kdo))
    audit.zapis(conn, kdo, "navod", f"{jazyk}/{klic}", "zalozeni", None, {"nazev": nazev})
    return klic


def smaz(conn, kdo, klic, jazyk):
    """Smaže vlastní kapitolu; kapitolu z balíku jen skryje (při načtení balíku by se vrátila)."""
    r = conn.execute("SELECT * FROM navod_kapitola WHERE klic = %s AND jazyk = %s", (klic, jazyk)).fetchone()
    if r is None:
        return
    if r["zdroj"] == "balik":
        conn.execute("UPDATE navod_kapitola SET skryta = true, upraveno = true, zmenil = %s, zmeneno = now() WHERE id = %s",
                     (kdo, r["id"]))
    else:
        conn.execute("DELETE FROM navod_kapitola WHERE id = %s", (r["id"],))
    audit.zapis(conn, kdo, "navod", f"{jazyk}/{klic}", "smazani", {"nazev": r["nazev"]}, None)


MAX_OBRAZEK = 5 * 1024 * 1024


def uloz_obrazek(conn, kdo, nazev, mime, obsah):
    if mime not in ("image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"):
        raise HTTPException(status_code=400, detail="Obrázek musí být PNG, JPG, GIF, WebP nebo SVG.")
    if not obsah or len(obsah) > MAX_OBRAZEK:
        raise HTTPException(status_code=400, detail="Obrázek je prázdný nebo větší než 5 MB.")
    r = conn.execute("INSERT INTO navod_obrazek (nazev, mime, obsah, nahral) VALUES (%s, %s, %s, %s) RETURNING id",
                     ((nazev or "obrazek")[:200], mime, obsah, kdo)).fetchone()
    return r["id"]
