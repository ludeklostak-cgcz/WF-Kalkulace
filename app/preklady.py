"""Národní prostředí – jazyk rozhraní za uživatele (uzivatel.jazyk), první cizí jazyk slovenština.

Jak to funguje (šablony se nemusí přepisovat):
1. ZDROJE = všechny texty rozhraní: statický text šablon (mezi značkami HTML, vybrané atributy, řetězce v {{ }}
   a v inline JS), texty z Pythonu (popisky, stavy, menu, hlášky) a ze /static/*.js. Vytahují se automaticky.
2. SLOVNÍK = tabulka preklad (jazyk, zdroj → preklad). Chybějící přeloží Claude (Správa → Překlady), ručně jde
   každý překlad opravit (stav 'rucne' – Claude ho už nepřepíše).
3. Šablony pro cizí jazyk načítá zvláštní prostředí Jinja, které při načtení přeloží statický text (data z {{ }}
   se nemění). Po vykreslení se ještě přeloží celé textové úseky, které přesně odpovídají textu z Pythonu
   (menu, stavy, popisky polí, hlášky).
4. Chybí-li překlad, zůstane čeština.
"""
import ast
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from jinja2 import BaseLoader

log = logging.getLogger(__name__)
KOREN = Path(__file__).parent
JAZYKY = {"cs": "Čeština", "sk": "Slovenčina"}
VYCHOZI = "cs"
OBNOVA_S = 30
MAX_ZNAKU_DAVKY = 9000

# odborné pojmy pro Clauda (a pro kontrolu v Nastavení)
POJMY = {"sk": [
    ("poptávka", "dopyt"), ("nabídka", "ponuka"), ("zakázka", "zákazka"), ("kalkulace", "kalkulácia"),
    ("úkol", "úloha"), ("událost", "udalosť"), ("smlouva", "zmluva"), ("předávací protokol", "odovzdávací protokol"),
    ("dodací list", "dodací list"), ("záloha (platba)", "záloha"), ("středisko", "stredisko"), ("ceník", "cenník"),
    ("číselník", "číselník"), ("koš", "kôš"), ("vlastník", "vlastník"), ("obchodník", "obchodník"), ("technik", "technik"),
    ("krov", "krov"), ("krytina", "krytina"), ("střecha", "strecha"), ("pergola", "pergola"), ("schodiště", "schodisko"),
    ("akustika", "akustika"), ("montáž", "montáž"), ("četa", "partia (montážna)"), ("řezivo", "rezivo"),
    ("faktura", "faktúra"), ("dobropis", "dobropis"), ("sklad", "sklad"), ("objednávka", "objednávka"),
    ("přeprava", "preprava"), ("dopravce", "dopravca"), ("popisky", "popisky"), ("upozornění", "upozornenie"),
    ("návod", "návod"), ("schválit", "schváliť"), ("zamítnout", "zamietnuť"), ("varianta", "variant"),
    ("verze", "verzia"), ("přílohy", "prílohy"), ("firma", "firma"), ("IČO", "IČO"), ("DIČ", "DIČ"),
]}


# --- rozpoznání textu ------------------------------------------------------------------------------------------
_PISMENO = re.compile(r"[A-Za-zÀ-ž]")
_DIAKRITIKA = re.compile(r"[À-ž]")


def _je_text(s, prisne=True):
    """Vypadá řetězec jako text rozhraní? prisne = musí mít diakritiku nebo mezeru mezi slovy."""
    s = s.strip()
    if len(s) < 2 or len(s) > 400 or not _PISMENO.search(s):
        return False
    if s.startswith(("/", "http", "#", ".", "{", "%", "<", "data:", "application/", "image/", "text/")) or "{{" in s or "{%" in s:
        return False
    if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|WHERE|FROM|JOIN|CREATE|ALTER)\b", s) and s.upper() != s.title():
        return False
    if re.fullmatch(r"[a-z0-9_\-.:]+", s):                  # kódy, klíče, třídy
        return False
    if re.search(r"%s|%\(|\bIS (NOT )?NULL\b|::|\b[a-z]\.[a-z_]+\b\s*(=|IS|<|>)", s):   # SQL a formáty
        return False
    if re.search(r"[|^\\]|\$$|\(\?", s):                       # regulární výrazy
        return False
    if prisne:
        return bool(_DIAKRITIKA.search(s) or re.search(r"[A-Za-zÀ-ž]{2,}\s+[A-Za-zÀ-ž]{2,}", s)
                    or re.fullmatch(r"[A-ZÀ-Ž][a-zà-ž]{2,}", s))
    return True


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


# --- průchod šablonou (vytažení i překlad stejným kódem) ------------------------------------------------------
_JINJA = re.compile(r"({{.*?}}|{%.*?%}|{#.*?#})", re.S)
_LIT = re.compile(r"'((?:[^'\\\n]|\\.){0,400})'|\"((?:[^\"\\\n]|\\.){0,400})\"")
_ATR = re.compile(r"\b(placeholder|title|aria-label|alt|data-potvrdit)(\s*=\s*)\"([^\"{}]*)\"")
_UDALOST = re.compile(r"\b(on[a-z]+)(\s*=\s*)\"([^\"]*)\"")
_NEPREKLADAT_JINJA = re.compile(r"{%-?\s*(extends|include|import|from|block|endblock|macro|endmacro|call|endcall)\b")


_POROVNANI_PRED = re.compile(r"(==|!=|===|!==|\bin|\bis|equalto|\bcase|\[)\s*\(?\s*$")
_POROVNANI_PO = re.compile(r"^\s*(:|==|!=|===|!==|in\b|\))")


def _literaly(kod, fn):
    def nahrad(m):
        q = "'" if m.group(1) is not None else '"'
        obsah = m.group(1) if m.group(1) is not None else m.group(2)
        if not _je_text(obsah):
            return m.group(0)
        pred, po = kod[max(0, m.start() - 20):m.start()], kod[m.end():m.end() + 6]
        if _POROVNANI_PRED.search(pred) or (_POROVNANI_PO.match(po) and not po.lstrip().startswith(")")):
            return m.group(0)                          # hodnota k porovnání / klíč slovníku – nepřekládat
        p = fn("lit", obsah)
        if p is None:
            return m.group(0)
        p = p.replace("\\", "").replace(q, "’" if q == "'" else '\\"')
        return f"{q}{p}{q}"
    return _LIT.sub(nahrad, kod)


def _text(t, fn):
    k = _norm(t)
    if not k or len(k) > 400 or not _PISMENO.search(re.sub(r"&#?\w+;", "", k)):
        return t
    p = fn("text", k)
    if p is None:
        return t
    zac = t[:len(t) - len(t.lstrip())]
    kon = t[len(t.rstrip()):]
    return zac + p + kon


def _atributy(t, fn):
    def atr(m):
        hodnota = m.group(3)
        if not _je_text(hodnota, prisne=False):
            return m.group(0)
        p = fn("atr", _norm(hodnota))
        return m.group(0) if p is None else f'{m.group(1)}{m.group(2)}"{p.replace(chr(34), "&quot;")}"'

    def udalost(m):
        return f'{m.group(1)}{m.group(2)}"{_literaly(m.group(3), fn)}"'
    return _UDALOST.sub(udalost, _ATR.sub(atr, t))


def zpracuj_sablonu(src, fn):
    """Projde zdroj šablony; fn(druh, text) vrací překlad nebo None. Vrací (případně přeložený) zdroj."""
    stav = {"tag": False, "rezim": ""}               # rezim: '' | 'script' | 'style' | 'textarea'
    out = []
    for i, kus in enumerate(_JINJA.split(src)):
        if i % 2:
            if kus.startswith("{#") or _NEPREKLADAT_JINJA.match(kus):
                out.append(kus)
            else:
                out.append(_literaly(kus, fn))
            continue
        out.append(_staticky(kus, stav, fn))
    return "".join(out)


def _staticky(s, stav, fn):
    res, pos = [], 0
    while pos < len(s):
        if stav["tag"]:
            j = s.find(">", pos)
            kus = s[pos:j if j >= 0 else len(s)]
            res.append(_atributy(kus, fn))
            if j < 0:
                break
            res.append(">")
            stav["tag"] = False
            if stav.get("rezim_po_tagu"):               # otevírací <script>/<style>/<textarea> rozdělená Jinjou
                stav["rezim"] = stav.pop("rezim_po_tagu")
            pos = j + 1
            continue
        if stav["rezim"] in ("script", "style", "textarea"):
            m = re.compile(rf"</{stav['rezim']}", re.I).search(s, pos)
            j = m.start() if m else -1
            kus = s[pos:j if j >= 0 else len(s)]
            res.append(_literaly(kus, fn) if stav["rezim"] == "script" else kus)
            if j < 0:
                break
            stav["rezim"] = ""
            pos = j
            # pokračuje jako běžná značka
        j = s.find("<", pos)
        res.append(_text(s[pos:j if j >= 0 else len(s)], fn))
        if j < 0:
            break
        m = re.match(r"<(/?)([a-zA-Z0-9]+)", s[j:])
        stav.pop("rezim_po_tagu", None)
        if m and not m.group(1) and m.group(2).lower() in ("script", "style", "textarea"):
            stav["rezim_po_tagu"] = m.group(2).lower()
        res.append("<")
        stav["tag"] = True
        pos = j + 1
        # konec otevírací značky script/style/textarea → přepnout režim
        k = s.find(">", pos)
        if stav.get("rezim_po_tagu") and k >= 0:
            res.append(_atributy(s[pos:k], fn))
            res.append(">")
            stav["tag"] = False
            stav["rezim"] = stav.pop("rezim_po_tagu")
            pos = k + 1
    return "".join(res)


# --- zdroje ------------------------------------------------------------------------------------------------------
_zdroje_cache = None


def _z_pythonu(soubor):
    try:
        strom = ast.parse(soubor.read_text(encoding="utf-8"))
    except SyntaxError:
        return set()
    docstringy = {id(n.body[0].value) for n in ast.walk(strom)
                  if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body
                  and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant)}
    ve_fstring = {id(v) for n in ast.walk(strom) if isinstance(n, ast.JoinedStr) for v in n.values}
    out = set()
    for n in ast.walk(strom):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstringy and id(n) not in ve_fstring:
            t = _norm(n.value)
            if _je_text(t) and "\n" not in n.value.strip() and len(t) <= 300:
                out.add(t)
    return out


def zdroje():
    """Všechny texty rozhraní k překladu (z šablon, Pythonu a JS)."""
    global _zdroje_cache
    if _zdroje_cache is not None:
        return _zdroje_cache
    out = set()

    def sber(druh, t):
        out.add(_norm(t))
        return None
    for f in sorted((KOREN / "templates").rglob("*.html")):
        zpracuj_sablonu(f.read_text(encoding="utf-8"), sber)
    for f in sorted(KOREN.glob("*.py")) + sorted((KOREN / "engine").glob("*.py")):
        if f.name not in ("preklady.py",):
            out |= _z_pythonu(f)
    for f in sorted((KOREN / "static").glob("*.js")):
        _literaly(f.read_text(encoding="utf-8"), sber)
    _zdroje_cache = {t for t in out if t and len(t) <= 400}
    return _zdroje_cache


# --- slovník a prostředí Jinja (cache s kontrolou verze) -------------------------------------------------------
_zamek = threading.Lock()
_cache = {"cas": 0.0, "verze": None, "slovniky": {}, "prostredi": {}}


def _verze(conn):
    r = conn.execute("SELECT count(*) AS n, max(zmeneno) AS m FROM preklad").fetchone()
    return (r["n"], r["m"])


def slovnik(jazyk):
    """{zdroj: překlad} pro jazyk (cache, obnova při změně v databázi nejvýš po 30 s)."""
    if jazyk == VYCHOZI or jazyk not in JAZYKY:
        return {}
    ted = time.monotonic()
    with _zamek:
        if ted - _cache["cas"] > OBNOVA_S:
            from . import db
            try:
                with db.spojeni() as conn:
                    v = _verze(conn)
                    if v != _cache["verze"]:
                        sl = {}
                        for r in conn.execute("SELECT jazyk, zdroj, preklad FROM preklad WHERE preklad <> ''"):
                            sl.setdefault(r["jazyk"], {})[r["zdroj"]] = r["preklad"]
                        _cache.update(verze=v, slovniky=sl, prostredi={})
            except Exception as e:                     # noqa: BLE001 – bez databáze zůstane čeština
                log.warning("Překlady nelze načíst: %s", e)
            _cache["cas"] = ted
        return _cache["slovniky"].get(jazyk, {})


def zneplatni():
    with _zamek:
        _cache["cas"] = 0.0


class _PrekladovyLoader(BaseLoader):
    def __init__(self, zaklad, jazyk):
        self.zaklad, self.jazyk = zaklad, jazyk

    def get_source(self, env, template):
        src, jmeno, aktualni = self.zaklad.get_source(env, template)
        sl = slovnik(self.jazyk)
        return zpracuj_sablonu(src, lambda druh, t: sl.get(t)), jmeno, aktualni


def prostredi(env, jazyk):
    """Prostředí Jinja pro jazyk (sdílí filtry a globální proměnné, vlastní cache přeložených šablon)."""
    slovnik(jazyk)
    with _zamek:
        p = _cache["prostredi"].get(jazyk)
        if p is None:
            p = env.overlay(loader=_PrekladovyLoader(env.loader, jazyk))
            _cache["prostredi"][jazyk] = p
        return p


# --- překlad vykresleného HTML (texty z Pythonu) ---------------------------------------------------------------
_ZNACKA = re.compile(r"(<[^>]+>)")


def dopln_html(html, jazyk):
    sl = slovnik(jazyk)
    if not sl:
        return html

    def text(t):
        k = _norm(t)
        if not k or not _PISMENO.search(k):
            return t
        p = sl.get(k)
        if p is None and k.endswith(" *") and k[:-2] in sl:
            p = sl[k[:-2]] + " *"
        if p is None:
            return t
        return t[:len(t) - len(t.lstrip())] + p + t[len(t.rstrip()):]

    def atr(m):
        p = sl.get(_norm(m.group(3)))
        return m.group(0) if p is None else f'{m.group(1)}{m.group(2)}"{p.replace(chr(34), "&quot;")}"'
    casti, rezim, bez = _ZNACKA.split(html), "", []      # bez = zásobník značek s translate="no"
    for i, c in enumerate(casti):
        if i % 2:
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", c)
            if m:
                jm = m.group(2).lower()
                if jm in ("script", "style", "textarea", "pre"):
                    rezim = "" if m.group(1) else jm
                if bez and jm == bez[-1][0]:
                    if m.group(1):
                        bez[-1][1] -= 1
                        if bez[-1][1] == 0:
                            bez.pop()
                    elif not c.endswith("/>"):
                        bez[-1][1] += 1
                elif not m.group(1) and 'translate="no"' in c and not c.endswith("/>"):
                    bez.append([jm, 1])
            if (not rezim or c.startswith("</")) and not bez:
                casti[i] = _ATR.sub(atr, c)
        elif not rezim and not bez:
            casti[i] = text(c)
    return "".join(casti)


def t(text, jazyk):
    """Překlad textu z Pythonu (hlášky, PDF…); chybí-li, vrátí češtinu."""
    return slovnik(jazyk).get(_norm(text), text) if jazyk != VYCHOZI else text


def jazyk_uzivatele(u):
    j = (u or {}).get("jazyk") or VYCHOZI
    return j if j in JAZYKY else VYCHOZI


def js(soubor, jazyk):
    """Statický JS s přeloženými řetězci."""
    src = (KOREN / "static" / soubor).read_text(encoding="utf-8")
    sl = slovnik(jazyk)
    return _literaly(src, lambda druh, x: sl.get(_norm(x))) if sl else src


# --- správa: stav, ruční úpravy, překlad Claudem ----------------------------------------------------------------
def prehled(conn, jazyk):
    zdr = zdroje()
    hotove = {r["zdroj"]: r for r in conn.execute("SELECT zdroj, preklad, stav FROM preklad WHERE jazyk = %s", (jazyk,))}
    rucne = sum(1 for z in zdr if z in hotove and hotove[z]["stav"] == "rucne")
    prelozeno = sum(1 for z in zdr if z in hotove and hotove[z]["preklad"])
    return {"celkem": len(zdr), "prelozeno": prelozeno, "rucne": rucne, "chybi": len(zdr) - prelozeno}


def seznam(conn, jazyk, q="", filtr="", limit=200):
    zdr = sorted(zdroje(), key=lambda s: (len(s) > 60, s.lower()))
    hotove = {r["zdroj"]: r for r in conn.execute("SELECT * FROM preklad WHERE jazyk = %s", (jazyk,))}
    out = []
    q = (q or "").lower().strip()
    for z in zdr:
        r = hotove.get(z)
        if filtr == "chybi" and r and r["preklad"]:
            continue
        if filtr == "claude" and not (r and r["stav"] == "claude"):
            continue
        if filtr == "rucne" and not (r and r["stav"] == "rucne"):
            continue
        if q and q not in z.lower() and not (r and q in (r["preklad"] or "").lower()):
            continue
        out.append({"zdroj": z, "preklad": r["preklad"] if r else "", "stav": r["stav"] if r else ""})
        if len(out) >= limit:
            break
    return out


def uloz(conn, kdo, jazyk, zdroj, preklad):
    if jazyk not in JAZYKY or jazyk == VYCHOZI:
        raise ValueError("Neplatný jazyk.")
    preklad = (preklad or "").strip()[:2000]
    conn.execute("INSERT INTO preklad (jazyk, zdroj, preklad, stav, zmenil) VALUES (%s, %s, %s, 'rucne', %s) "
                 "ON CONFLICT (jazyk, zdroj) DO UPDATE SET preklad = EXCLUDED.preklad, stav = 'rucne', "
                 "zmenil = EXCLUDED.zmenil, zmeneno = now()", (jazyk, zdroj, preklad, kdo))
    zneplatni()


def chybejici(conn, jazyk, limit=120):
    hotove = {r["zdroj"] for r in conn.execute("SELECT zdroj FROM preklad WHERE jazyk = %s AND preklad <> ''", (jazyk,))}
    return sorted((z for z in zdroje() if z not in hotove), key=lambda s: (len(s), s))[:limit]


def _zadani(jazyk, texty):
    pojmy = "\n".join(f"- {a} → {b}" for a, b in POJMY.get(jazyk, []))
    return (f"Přelož texty uživatelského rozhraní podnikové aplikace WOOD FORTE ERP (dřevostavby: krovy, pergoly, "
            f"carporty, schodiště, nábytek; obchod, kalkulace, výroba, sklad, fakturace) z češtiny do jazyka: "
            f"{JAZYKY[jazyk]}.\n\nPravidla:\n- spisovný jazyk, krátce a věcně jako v aplikaci, stejný tón (tykání/vykání "
            f"podle originálu – aplikace vyká);\n- zachovej přesně: čísla, kódy (P-26-0001, OWF-, NWF-, Z-, SWF-, PP-, DL-, "
            f"OBJ-, PR-), zkratky (IČO, DIČ, DPH, PDF, CSV, ARES, CRIBIS, M365, MJ, NJ), značky a entity (&nbsp;, &times;, "
            f"<kbd>), zástupné symboly ({{…}}, %s, %(x)s), interpunkci, velká a malá písmena na začátku, „uvozovky“, "
            f"šipky a symboly (→ · … × ✓ ★);\n- jména vlastní (WOOD FORTE, Comfort group, Claude, Google, Microsoft, "
            f"iDoklad, GoSMS, Tally, Make, Raynet) nepřekládej;\n- odborné pojmy:\n{pojmy}\n\n"
            f"Vrať POUZE JSON pole řetězců – překlady ve stejném pořadí a stejném počtu ({len(texty)}).\n\n"
            + json.dumps(texty, ensure_ascii=False))


def _claude(zadani, max_tokens=16000):
    import anthropic

    from . import ai
    klient = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=240, max_retries=1)
    odp = klient.messages.create(model=ai.MODEL, max_tokens=max_tokens, messages=[{"role": "user", "content": zadani}])
    return "".join(b.text for b in odp.content if getattr(b, "type", "") == "text")


def _preloz_seznam(jazyk, texty, claude, hloubka=0, zadani=None):
    """Seznam → překlady; nepovede-li se JSON (uvozovky, počet), dávka se půlí; jeden text = prostý překlad."""
    try:
        odpoved = claude((zadani or _zadani)(jazyk, texty))
        m = re.search(r"\[.*\]", odpoved, re.S)
        preklady = json.loads(m.group(0)) if m else []
        if len(preklady) == len(texty):
            return preklady
    except ValueError:
        pass
    if len(texty) == 1:
        if hloubka > 12:
            return [""]
        odp = claude(f"Přelož do jazyka {JAZYKY[jazyk]} tento text rozhraní aplikace (zachovej interpunkci, zkratky a "
                     f"symboly). Vrať jen samotný překlad, bez uvozovek a vysvětlení:\n\n{texty[0]}")
        return [odp.strip().strip('"').strip()]
    if hloubka > 12:
        raise ValueError("Claude nevrátil platné překlady – zkuste znovu.")
    pul = len(texty) // 2
    return (_preloz_seznam(jazyk, texty[:pul], claude, hloubka + 1, zadani)
            + _preloz_seznam(jazyk, texty[pul:], claude, hloubka + 1, zadani))


def prelozit_davku(conn, kdo, jazyk, limit=120, claude=None):
    """Přeloží další dávku chybějících textů Claudem. Vrací (přeloženo, zbývá)."""
    if jazyk not in JAZYKY or jazyk == VYCHOZI:
        raise ValueError("Neplatný jazyk.")
    texty, znaku = [], 0
    for x in chybejici(conn, jazyk, limit):            # dlouhé texty v menších dávkách (limit délky odpovědi)
        if texty and znaku + len(x) > MAX_ZNAKU_DAVKY:
            break
        texty.append(x)
        znaku += len(x)
    if not texty:
        return 0, 0
    preklady = _preloz_seznam(jazyk, texty, claude or _claude)
    n = 0
    for z, p in zip(texty, preklady):
        p = _norm(str(p or ""))
        if not p:
            continue
        conn.execute("INSERT INTO preklad (jazyk, zdroj, preklad, stav, zmenil) VALUES (%s, %s, %s, 'claude', %s) "
                     "ON CONFLICT (jazyk, zdroj) DO UPDATE SET preklad = EXCLUDED.preklad, stav = 'claude', zmenil = "
                     "EXCLUDED.zmenil, zmeneno = now() WHERE preklad.stav <> 'rucne'", (jazyk, z, p[:2000], kdo))
        n += 1
    zneplatni()
    return n, max(0, len(chybejici(conn, jazyk, 100000)))
