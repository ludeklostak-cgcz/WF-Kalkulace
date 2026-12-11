"""Newsletter: bloky → e-mailové HTML (tabulky, styly v řádku, šířka 600 px – funguje v Outlooku, Gmailu i mobilu).

Šablona „WOOD FORTE“ navrhl Claude: logo na modrém pruhu, bílá karta obsahu, patička s identifikací firmy,
označením „obchodní sdělení“, důvodem zaslání a odhlášením. Bloky: nadpis, text (**tučně**, [odkaz](url)),
obrázek, produkty (z karty produktu s hlavním obrázkem, krátkým popisem a cenou z hladiny ceníku), tlačítko,
oddělovač a vlastní HTML. Režim „html“ = celé hotové HTML ode mě; patička s odhlášením se doplní vždy.
Osobní údaje: {{jmeno}}, {{firma}}, {{osloveni}}.
"""
import hashlib
import hmac
import html as H
import os
import re
from urllib.parse import urlencode

MODRA, TYRKYS, INK, SEDA, PODKLAD = "#0f70b7", "#12a19b", "#1d2733", "#5d6b7b", "#eef3f8"
TYPY = {"nadpis": "Nadpis", "text": "Text", "obrazek": "Obrázek", "produkty": "Produkty", "tlacitko": "Tlačítko",
        "oddelovac": "Oddělovač", "html": "Vlastní HTML"}
PISMO = "font-family:Arial,Helvetica,sans-serif"


def _klic():
    return (os.environ.get("SESSION_KEY") or "wfk").encode()


def podpis(token, url):
    return hmac.new(_klic(), f"{token}|{url}".encode(), hashlib.sha256).hexdigest()[:20]


def _text(t):
    """Jednoduché formátování: odstavce, **tučně**, [text](url)."""
    out = []
    for odst in re.split(r"\n\s*\n", (t or "").strip()):
        e = H.escape(odst)
        e = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", e)
        e = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                   lambda m: f'<a href="{m.group(2)}" style="color:{MODRA};text-decoration:underline">{m.group(1)}</a>', e)
        out.append(f'<p style="margin:0 0 14px;{PISMO};font-size:15px;line-height:23px;color:{INK}">'
                   f'{e.replace(chr(10), "<br>")}</p>')
    return "".join(out)


def _cena(c, mena):
    if c is None:
        return ""
    s = f"{c:,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} {'Kč' if mena == 'CZK' else '€'}"


def _produkty(b, base, produkty, mena):
    ids = [int(x) for x in b.get("karta_ids") or [] if str(x).isdigit()]
    polozky = [produkty[i] for i in ids if i in produkty]
    if not polozky:
        return ""
    sloupce = 2 if b.get("sloupce", 2) != 1 and len(polozky) > 1 else 1
    s_cenou = b.get("ceny", True)
    bunky = []
    for p in polozky:
        obr = (f'<img src="{base}/m/produkt/{p["id"]}" width="{260 if sloupce == 2 else 540}" alt="{H.escape(p["nazev"])}" '
               f'style="display:block;width:100%;max-width:{260 if sloupce == 2 else 540}px;height:auto;border:0;border-radius:8px">'
               if p.get("obrazek") else "")
        cena = ""
        if s_cenou and p.get("cena") is not None:
            cena = (f'<p style="margin:8px 0 0;{PISMO};font-size:17px;font-weight:bold;color:{MODRA}">'
                    f'{_cena(p["cena"], mena)} <span style="font-size:12px;font-weight:normal;color:{SEDA}">'
                    f'bez DPH / {H.escape(p["mj"])}</span></p>')
        odkaz = p.get("url") or ""
        nazev = H.escape(p["nazev"])
        if odkaz:
            nazev = f'<a href="{H.escape(odkaz)}" style="color:{INK};text-decoration:none">{nazev}</a>'
        bunky.append(f'<td valign="top" width="{50 if sloupce == 2 else 100}%" style="padding:8px">{obr}'
                     f'<p style="margin:10px 0 4px;{PISMO};font-size:15px;font-weight:bold;color:{INK}">{nazev}</p>'
                     f'<p style="margin:0;{PISMO};font-size:13px;line-height:19px;color:{SEDA}">{H.escape(p.get("popis") or "")}</p>'
                     f'{cena}</td>')
    radky = []
    for i in range(0, len(bunky), sloupce):
        r = bunky[i:i + sloupce]
        if len(r) < sloupce:
            r.append('<td width="50%"></td>')
        radky.append("<tr>" + "".join(r) + "</tr>")
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 12px">{"".join(radky)}</table>'


def bloky_html(bloky, base, produkty, mena="CZK"):
    out = []
    for b in bloky or []:
        t = b.get("typ")
        if t == "nadpis":
            out.append(f'<h1 style="margin:0 0 14px;{PISMO};font-size:24px;line-height:30px;color:{INK}">{H.escape(b.get("text", ""))}</h1>')
        elif t == "text":
            out.append(_text(b.get("text", "")))
        elif t == "obrazek" and (b.get("url") or "").startswith(("https://", "http://", "/")):
            url = b["url"] if b["url"].startswith("http") else base + b["url"]
            img = (f'<img src="{H.escape(url)}" width="540" alt="{H.escape(b.get("alt", ""))}" '
                   f'style="display:block;width:100%;max-width:540px;height:auto;border:0;border-radius:10px">')
            if b.get("odkaz"):
                img = f'<a href="{H.escape(b["odkaz"])}">{img}</a>'
            out.append(f'<div style="margin:0 0 16px">{img}</div>')
        elif t == "produkty":
            out.append(_produkty(b, base, produkty, mena))
        elif t == "tlacitko" and b.get("url"):
            out.append(f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:6px 0 18px"><tr>'
                       f'<td style="background:{MODRA};border-radius:8px"><a href="{H.escape(b["url"])}" '
                       f'style="display:inline-block;padding:13px 26px;{PISMO};font-size:15px;font-weight:bold;'
                       f'color:#ffffff;text-decoration:none">{H.escape(b.get("text") or "Zobrazit")}</a></td></tr></table>')
        elif t == "oddelovac":
            out.append(f'<hr style="border:0;border-top:1px solid #dbe2ea;margin:18px 0">')
        elif t == "html":
            out.append(b.get("html", ""))
    return "".join(out)


def paticka(firma, odhlaseni, duvod, v_prohlizeci=""):
    radek = " · ".join(H.escape(x) for x in (firma.get("nazev"), firma.get("adresa"),
                                             f"IČO {firma['ico']}" if firma.get("ico") else "",
                                             firma.get("telefon"), firma.get("email")) if x)
    prohlizec = f' · <a href="{v_prohlizeci}" style="color:{SEDA}">Zobrazit v prohlížeči</a>' if v_prohlizeci else ""
    return (f'<p style="margin:0 0 6px;{PISMO};font-size:12px;line-height:18px;color:{SEDA}">{radek}</p>'
            f'<p style="margin:0 0 6px;{PISMO};font-size:12px;line-height:18px;color:{SEDA}">Toto je obchodní sdělení. '
            f'{H.escape(duvod)}</p>'
            f'<p style="margin:0;{PISMO};font-size:12px;line-height:18px;color:{SEDA}">'
            f'<a href="{odhlaseni}" style="color:{SEDA};text-decoration:underline">Odhlásit odběr</a>{prohlizec}</p>')


def obal(obsah, preheader, firma, base, paticka_html, logo=True):
    """Šablona WOOD FORTE kolem obsahu."""
    hlava = (f'<img src="{base}/m/logo" height="40" alt="{H.escape(firma.get("nazev") or "WOOD FORTE")}" '
             f'style="display:block;height:40px;width:auto;border:0">' if logo else
             f'<span style="{PISMO};font-size:20px;font-weight:bold;color:#ffffff">{H.escape(firma.get("nazev") or "WOOD FORTE")}</span>')
    return f"""<!DOCTYPE html>
<html lang="cs"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting"><title>{H.escape(firma.get("nazev") or "WOOD FORTE")}</title>
<style>@media (max-width:620px){{.karta{{width:100%!important}}.obsah{{padding:22px 18px!important}}td[width="50%"]{{display:block!important;width:100%!important}}}}</style>
</head><body style="margin:0;padding:0;background:{PODKLAD}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{PODKLAD}">{H.escape(preheader or "")}&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PODKLAD}"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" class="karta" width="600" cellpadding="0" cellspacing="0" style="width:600px;max-width:600px">
<tr><td style="background:{MODRA};border-radius:12px 12px 0 0;padding:20px 30px">{hlava}</td></tr>
<tr><td style="height:4px;background:{TYRKYS};line-height:4px;font-size:0">&nbsp;</td></tr>
<tr><td class="obsah" style="background:#ffffff;padding:30px;border-radius:0 0 12px 12px">{obsah}</td></tr>
<tr><td style="padding:20px 30px 6px">{paticka_html}</td></tr>
</table></td></tr></table></body></html>"""


def osobni(text, prijemce):
    jmeno = (prijemce or {}).get("jmeno") or ""
    firma = (prijemce or {}).get("firma") or ""
    return (text.replace("{{jmeno}}", H.escape(jmeno)).replace("{{firma}}", H.escape(firma))
            .replace("{{osloveni}}", "Dobrý den" + (f", {H.escape(jmeno)}" if jmeno else "")))


def sledovani(html_, base, token):
    """Odkazy přes /m/k (klik), pixel otevření. Odhlášení a „v prohlížeči“ se nesledují."""
    def nahrad(m):
        url = H.unescape(m.group(2))
        if "/m/o/" in url or "/m/v/" in url or not url.startswith(("http://", "https://")):
            return m.group(0)
        return f'{m.group(1)}{base}/m/k/{token}?{urlencode({"u": url, "s": podpis(token, url)})}{m.group(3)}'
    html_ = re.sub(r'(href=")([^"]+)(")', nahrad, html_)
    pixel = f'<img src="{base}/m/p/{token}.gif" width="1" height="1" alt="" style="display:block;border:0;width:1px;height:1px">'
    return html_.replace("</body>", pixel + "</body>", 1)


def text_verze(html_):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html_, flags=re.S | re.I)
    t = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', r"\2 (\1)", t, flags=re.S)
    t = re.sub(r"<br\s*/?>|</p>|</h1>|</tr>|<hr[^>]*>", "\n", t, flags=re.I)
    t = H.unescape(re.sub(r"<[^>]+>", "", t))
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", re.sub(r"[ \t ]+", " ", t)).strip()


def vykresli(k, firma, base, produkty, mena="CZK", prijemce=None, sledovat=False):
    """(HTML, text) kampaně; prijemce = {jmeno, firma, token, duvod} (náhled bez příjemce)."""
    token = (prijemce or {}).get("token") or "nahled"
    odhlaseni = f"{base}/m/o/{token}"
    duvod = {"souhlas": "Dostáváte jej, protože jste nám dali souhlas se zasíláním novinek.",
             "zakaznik": "Dostáváte jej jako náš zákazník – nabízíme podobné výrobky a služby."}.get(
        (prijemce or {}).get("duvod"), "Dostáváte jej jako náš zákazník nebo na základě souhlasu.")
    pat = paticka(firma, odhlaseni, duvod, f"{base}/m/v/{token}" if prijemce else "")
    if k["rezim"] == "html" and k["html"].strip():
        h = k["html"]
        if "/m/o/" not in h and "{{odhlaseni}}" not in h:            # patička s odhlášením vždy
            h = h.replace("</body>", f'<div style="max-width:600px;margin:0 auto;padding:16px">{pat}</div></body>', 1) \
                if "</body>" in h else h + pat
        h = h.replace("{{odhlaseni}}", odhlaseni)
    else:
        h = obal(bloky_html(k["bloky"], base, produkty, mena), k["preheader"], firma, base, pat, logo=firma.get("_logo", True))
    h = osobni(h, prijemce)
    if sledovat and prijemce:
        h = sledovani(h, base, token)
    return h, text_verze(h)
