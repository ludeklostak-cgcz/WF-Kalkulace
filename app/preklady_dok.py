"""Jazyk tištěných dokumentů (nabídka, smlouva, protokol, objednávka, ceník, sestavy, PDF z kalkulace).

Dokument se vytvoří česky stejným kódem jako dosud a přeloží se:
* Word (.docx) – po řádcích odstavců (body, tabulky, záhlaví, zápatí), formát a obrázky zůstanou;
* PDF z reportlabu – texty Paragraph, buněk tabulek a canvas.drawString se překládají při vytváření
  (dva průchody: první sesbírá texty, pak se doplní chybějící překlady, druhý vytvoří PDF);
* Excel (openpyxl) – textové buňky před uložením;
* HTML dokument – šablona v jazyce dokumentu (main._Sablony, JAZYK_DOKUMENTU).
Překlady: nejdřív slovník rozhraní (tabulka preklad), pak paměť dokumentů (preklad_dokument podle otisku textu),
chybějící přeloží Claude (čísla, ceny, data, jména, adresy a kódy zachová) a uloží do paměti.
"""
import contextlib
import contextvars
import hashlib
import io
import json
import logging
import re

from . import preklady

log = logging.getLogger(__name__)
_KONTEXT = contextvars.ContextVar("preklad_dokumentu", default=None)
_PISMENO = re.compile(r"[A-Za-zÀ-ž]{2,}")
_ZNACKA = re.compile(r"(<[^>]+>)")
MAX_DAVKA = 2500                                       # menší dávky běží souběžně (do 4 najednou)


def platny(jazyk):
    return jazyk if jazyk in preklady.JAZYKY else preklady.VYCHOZI


class _Kontext:
    def __init__(self, jazyk, sber):
        self.jazyk, self.sber, self.slovnik, self.chybi = jazyk, sber, {}, set()


_JEDNOTKY = {"Kč", "CZK", "EUR", "mm", "cm", "ks", "kpl", "MJ", "NJ", "DPH", "bm", "kg", "kW", "IČO", "DIČ", "IČ", "PDF"}


def _je_k_prekladu(s):
    s = s.strip()
    if not s or not _PISMENO.search(s):
        return False
    if re.fullmatch(r"[\w.\-/@+:]+@[\w.\-]+|https?://\S+|[A-Z]{1,5}-\d{2}-\d{4}\S*", s):
        return False
    return not all(w in _JEDNOTKY for w in _PISMENO.findall(s))          # jen čísla a jednotky


def _segment(s, k):
    """Překlad jednoho úseku textu (zachová mezery okolo). Chybí-li, zapíše ho k doplnění."""
    jadro = s.strip()
    if not _je_k_prekladu(jadro):
        return s
    p = k.slovnik.get(jadro)
    if p is None:
        m = re.match(r"^(.{2,80}?)(\s*[:–]\s+)(.+)$", jadro)          # „Popisek: hodnota“ – popisek ze slovníku
        if m and m.group(1) in k.slovnik and not _je_k_prekladu(m.group(3)):
            p = k.slovnik[m.group(1)] + m.group(2) + m.group(3)
    if p is None:
        k.chybi.add(jadro)
        return s
    return s[:len(s) - len(s.lstrip())] + p + s[len(s.rstrip()):]


def text(t):
    """Překlad textu v aktivním kontextu dokumentu (i s mini-HTML značkami reportlabu); bez kontextu beze změny."""
    k = _KONTEXT.get()
    if k is None or not isinstance(t, str) or not t.strip():
        return t
    if "<" in t and ">" in t:
        return "".join(c if i % 2 else _segment(c, k) for i, c in enumerate(_ZNACKA.split(t)))
    return _segment(t, k)


# --- slovník: rozhraní + paměť dokumentů + Claude --------------------------------------------------------------
def _otisk(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _zadani(jazyk, texty):
    pojmy = "\n".join(f"- {a} → {b}" for a, b in preklady.POJMY.get(jazyk, []))
    return (f"Přelož texty obchodního dokumentu (cenová nabídka, smlouva, protokol, objednávka, ceník nebo sestava) "
            f"firmy WOOD FORTE (dřevostavby: krovy, pergoly, carporty, schodiště, nábytek) z češtiny do jazyka "
            f"{preklady.JAZYKY[jazyk]}. Spisovně a obchodně, vykání zachovej.\n\nPravidla:\n- čísla, ceny, měny, "
            f"data, jednotky (mm, m², m³, ks, Kč, €), procenta, kódy dokladů (P-26-0001, OWF-, NWF-, Z-, SWF-, PP-, DL-, "
            f"OBJ-, PR-), IČO, DIČ, e-maily, telefony, adresy a jména osob a firem ponech beze změny;\n- zachovej "
            f"interpunkci, odrážky, mezery na začátku a konci, velká písmena;\n- WOOD FORTE, Comfort group, KVH, BSH, "
            f"EPDM, CNC a obchodní názvy nepřekládej;\n- odborné pojmy:\n{pojmy}\n\nVrať POUZE JSON pole řetězců – "
            f"překlady ve stejném pořadí a počtu ({len(texty)}).\n\n" + json.dumps(texty, ensure_ascii=False))


def _nacti(conn, jazyk, texty):
    """Známé překlady z databáze pro dané texty."""
    sl = {z: p for z, p in preklady.slovnik(jazyk).items() if z in texty}
    zbyle = [t for t in texty if t not in sl]
    if zbyle:
        otisky = {_otisk(t): t for t in zbyle}
        for r in conn.execute("SELECT otisk, preklad FROM preklad_dokument WHERE jazyk = %s AND otisk = ANY(%s)",
                              (jazyk, list(otisky))):
            sl[otisky[r["otisk"]]] = r["preklad"]
    return sl


def dopln(conn, jazyk, texty, claude=None):
    """Vrátí slovník {text: překlad} pro texty; chybějící přeloží Claude a uloží (bez Clauda zůstanou česky)."""
    from . import ai
    texty = sorted({t for t in texty if _je_k_prekladu(t)}, key=len)
    sl = _nacti(conn, jazyk, set(texty))
    chybi = [t for t in texty if t not in sl]
    if chybi and (claude or ai.zapnuto()):
        fn = claude or preklady._claude
        davky, davka, znaku = [], [], 0
        for t in chybi:
            if davka and znaku + len(t) > MAX_DAVKA:
                davky.append(davka)
                davka, znaku = [], 0
            davka.append(t)
            znaku += len(t)
        if davka:
            davky.append(davka)

        def preloz(d):
            try:
                return d, preklady._preloz_seznam(jazyk, d, fn, zadani=_zadani)
            except Exception as e:                      # noqa: BLE001 – dokument vznikne, nepřeložené zůstanou česky
                log.warning("Překlad dokumentu: %s", e)
                return d, []
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(4, len(davky))) as ex:      # dávky souběžně – kratší čekání
            vysledky = list(ex.map(preloz, davky))
        for davka, vysl in vysledky:
            for z, p in zip(davka, vysl):
                p = str(p or "").strip()
                if p:
                    sl[z] = p
                    conn.execute("INSERT INTO preklad_dokument (jazyk, otisk, zdroj, preklad) VALUES (%s, %s, %s, %s) "
                                 "ON CONFLICT (jazyk, otisk) DO UPDATE SET preklad = EXCLUDED.preklad, zmeneno = now()",
                                 (jazyk, _otisk(z), z, p))
    return sl


@contextlib.contextmanager
def _kontext(k):
    znacka = _KONTEXT.set(k)
    try:
        yield k
    finally:
        _KONTEXT.reset(znacka)


def vyrob(jazyk, vytvor, claude=None):
    """Vytvoří dokument v jazyce: vytvor() → bytes (reportlab / openpyxl / HTML text). Čeština = jeden průchod."""
    jazyk = platny(jazyk)
    if jazyk == preklady.VYCHOZI:
        return vytvor()
    _zajisti_hacky()
    with _kontext(_Kontext(jazyk, sber=True)) as k:
        vytvor()
    from . import db
    with db.spojeni() as conn:
        sl = dopln(conn, jazyk, k.chybi, claude)
    k2 = _Kontext(jazyk, sber=False)
    k2.slovnik = sl
    with _kontext(k2):
        return vytvor()


def predem(conn, jazyk, texty, claude=None):
    """Kontext s připraveným slovníkem (pro dokumenty, kde se texty znají předem)."""
    k = _Kontext(platny(jazyk), sber=False)
    k.slovnik = dopln(conn, k.jazyk, texty, claude)
    return _kontext(k)


# --- Word -------------------------------------------------------------------------------------------------------
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _odstavce(doc):
    def z_bloku(blok):
        for p in blok.paragraphs:
            yield p
        for t in getattr(blok, "tables", []):
            for r in t.rows:
                for c in r.cells:
                    yield from z_bloku(c)
    yield from z_bloku(doc)
    for s in doc.sections:
        for cast in (s.header, s.footer, s.first_page_header, s.first_page_footer):
            try:
                yield from z_bloku(cast)
            except Exception:                              # noqa: BLE001 – oddíl bez záhlaví
                pass


def _skupiny(p):
    """Řádky odstavce: seznamy prvků w:t oddělené zalomením w:br / w:cr."""
    skup = [[]]
    for el in p._p.iter():
        if el.tag == _W + "t":
            skup[-1].append(el)
        elif el.tag in (_W + "br", _W + "cr"):
            skup.append([])
    return [g for g in skup if g]


def prelozit_docx(obsah, jazyk, claude=None):
    """Přeloží hotový .docx (bytes) do jazyka; formát, obrázky a zalomení zůstanou."""
    jazyk = platny(jazyk)
    if jazyk == preklady.VYCHOZI:
        return obsah
    from docx import Document

    from . import db
    doc = Document(io.BytesIO(obsah))
    radky = []
    videne = set()
    for p in _odstavce(doc):
        if id(p._p) in videne:
            continue
        videne.add(id(p._p))
        for g in _skupiny(p):
            radky.append(g)
    texty = {"".join(t.text or "" for t in g).strip() for g in radky}
    with db.spojeni() as conn:
        sl = dopln(conn, jazyk, texty, claude)
    for g in radky:
        puvodni = "".join(t.text or "" for t in g)
        jadro = puvodni.strip()
        p = sl.get(jadro)
        if not p or p == jadro:
            continue
        g[0].text = puvodni[:len(puvodni) - len(puvodni.lstrip())] + p + puvodni[len(puvodni.rstrip()):]
        g[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        for t in g[1:]:
            t.text = ""
    vystup = io.BytesIO()
    doc.save(vystup)
    return vystup.getvalue()


# --- háčky do reportlabu a openpyxl (aktivní jen v kontextu dokumentu) ------------------------------------------
_hacky = False


def _zajisti_hacky():
    global _hacky
    if _hacky:
        return
    _hacky = True
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import Paragraph, Table

    puvodni_p = Paragraph.__init__

    def p_init(self, text, *a, **kw):
        puvodni_p(self, globals()["text"](text) if _KONTEXT.get() else text, *a, **kw)
    Paragraph.__init__ = p_init

    puvodni_t = Table.__init__

    def t_init(self, data, *a, **kw):
        if _KONTEXT.get():
            data = [[globals()["text"](c) if isinstance(c, str) else c for c in r] for r in data]
        puvodni_t(self, data, *a, **kw)
    Table.__init__ = t_init

    for jmeno in ("drawString", "drawRightString", "drawCentredString"):
        puvodni = getattr(Canvas, jmeno)

        def kresli(self, x, y, s, *a, _p=puvodni, **kw):
            return _p(self, x, y, globals()["text"](s) if _KONTEXT.get() else s, *a, **kw)
        setattr(Canvas, jmeno, kresli)

    try:
        from openpyxl.workbook.workbook import Workbook
        puvodni_ulozit = Workbook.save

        def ulozit(self, filename):
            if _KONTEXT.get():
                for ws in self.worksheets:
                    ws.title = globals()["text"](ws.title)[:31] or ws.title
                    for r in ws.iter_rows():
                        for c in r:
                            if isinstance(c.value, str) and not c.value.startswith("="):
                                c.value = globals()["text"](c.value)
            return puvodni_ulozit(self, filename)
        Workbook.save = ulozit
    except ImportError:
        pass
