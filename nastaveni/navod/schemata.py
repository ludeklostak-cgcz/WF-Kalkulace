"""Schémata do návodu (SVG) – generuje se jednou, výsledek v app/static/navod/."""
from xml.sax.saxutils import escape
OUT = "/home/claude/wf-kalkulace/app/static/navod/"
FONT = "Inter, 'Segoe UI', Arial, sans-serif"
MODRA, FIAL, ORAN, SEDA, TEXT, LINKA = "#0f70b7", "#7b5cd6", "#d98200", "#6b7785", "#1d2733", "#d6dde5"

def zalom(t, sirka, px=6.9):
    slova, radky, r = t.split(), [], ""
    for s in slova:
        if len(r + " " + s) * px > sirka and r:
            radky.append(r); r = s
        else:
            r = (r + " " + s).strip()
    if r: radky.append(r)
    return radky

def text(x, y, radky, barva=TEXT, vel=13, tucne=False, stred=False):
    a = ' text-anchor="middle"' if stred else ""
    w = ' font-weight="600"' if tucne else ""
    return "".join(f'<text x="{x}" y="{y + i * (vel + 4)}" font-size="{vel}" fill="{barva}"{a}{w}>{escape(r)}</text>' for i, r in enumerate(radky))

def svg(w, h, telo):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="{FONT}">'
            f'<defs><marker id="s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0 0L10 5L0 10z" fill="{SEDA}"/></marker></defs><rect width="{w}" height="{h}" fill="#fff"/>{telo}</svg>')

# 1) Životní cyklus: Vy | Krok | Aplikace sama
KROKY = [
    ("Poptávka přijde", "Klient vyplní formulář na webu, pošle e-mail nebo napíše do chatu. E-mail založíte tlačítkem „Z e-mailu (Claude)“.",
     "Založí zákazníka (IČO → ARES), poptávku P-RR-NNNN, spočítá vzdálenost, Claude přečte přílohy, spočítá kalkulaci V1, pošle oznámení a úkol řešiteli poptávek; neúplné poptávce pošle klientovi návod."),
    ("Zpracování", "Zkontrolujete a doplníte parametry, části střechy, přílohy; zavoláte klientovi, domluvíte zaměření (úkol / událost).",
     "Po každé změně parametrů kalkulaci přepočítá; hlídá nesmyslné vstupy a upozorní „Ke kontrole“."),
    ("Kalkulace a varianty", "Technik upraví korekce, vypne řádky, založí variantu nebo novou verzi, nevhodnou variantu zamítne.",
     "Počítá ceny podle aktuálního ceníku, minimální zisk, texty nabídky jen z toho, co je v ceně."),
    ("Schválení", "Technik (právo Schválení) klikne „Schválit kalkulaci“.",
     "Přidělí kód OWF-RR-NNNN, založí úkol obchodníkovi „odeslat nabídku“, připraví složku na Disku."),
    ("Nabídka", "Obchodník klikne „Připravit nabídku“, upraví dopis a texty, stáhne PDF / Word.",
     "Claude napíše oslovení a úvod, doplní parametry, rozsah dodávky, platby a DPH z kalkulace."),
    ("Odesláno klientovi", "Pošlete nabídku klientovi a označíte „Odesláno klientovi“.",
     "Uloží PDF k přílohám, nabídku uzamkne, poptávka přejde do stavu „Nabídka odeslána“."),
    ("Klient přijal", "Označíte „Klient přijal“ (u odeslané verze).",
     "Poptávka = Vyhráno, vznikne zakázka Z-RR-NNNN ve stavu „Čeká na zálohu“."),
    ("Záloha", "Vystavíte zálohovou fakturu ze zakázky (iDoklad).",
     "Uhrazená záloha (iDoklad / Make) otevře zakázku: stav „Příprava výroby“, lze plánovat a rezervovat materiál."),
    ("Výroba a montáž", "Zařadíte do fronty, hlásíte hotové operace, expedujete, podepíšete dodací list a předávací protokol na tabletu.",
     "Plán výroby podle kapacit, podepsaný protokol uloží PDF, pošle e-mail klientovi a posune zakázku (Převzato / Dokončeno)."),
]
W, LV, ST, PV = 900, 300, 220, 300
x_l, x_s, x_p = 10, 10 + LV + 20, 10 + LV + 20 + ST + 20
y, telo = 64, []
telo.append(text(x_l + LV / 2, 30, ["✋  Co uděláte vy"], ORAN, 15, True, True))
telo.append(text(x_s + ST / 2, 30, ["Krok"], MODRA, 15, True, True))
telo.append(text(x_p + PV / 2, 30, ["⚙  Co udělá aplikace sama"], FIAL, 15, True, True))
for i, (krok, vy, app) in enumerate(KROKY):
    rv, ra = zalom(vy, LV - 24), zalom(app, PV - 24)
    h = max(len(rv), len(ra), 2) * 17 + 22
    telo.append(f'<rect x="{x_l}" y="{y}" width="{LV}" height="{h}" rx="10" fill="#fff8ec" stroke="#f0d3a0"/>')
    telo.append(text(x_l + 12, y + 22, rv))
    telo.append(f'<rect x="{x_p}" y="{y}" width="{PV}" height="{h}" rx="10" fill="#f6f3fd" stroke="#d9cff5"/>')
    telo.append(text(x_p + 12, y + 22, ra))
    cy = y + h / 2
    telo.append(f'<rect x="{x_s}" y="{cy - 22}" width="{ST}" height="44" rx="22" fill="{MODRA}"/>')
    telo.append(text(x_s + ST / 2, cy + 5, [f"{i + 1}. {krok}"], "#fff", 14, True, True))
    telo.append(f'<line x1="{x_s}" y1="{cy}" x2="{x_l + LV}" y2="{cy}" stroke="{LINKA}" stroke-dasharray="3 3"/>')
    telo.append(f'<line x1="{x_s + ST}" y1="{cy}" x2="{x_p}" y2="{cy}" stroke="{LINKA}" stroke-dasharray="3 3"/>')
    if i < len(KROKY) - 1:
        telo.append(f'<line x1="{x_s + ST / 2}" y1="{cy + 22}" x2="{x_s + ST / 2}" y2="{y + h + 14 + 8}" stroke="{SEDA}" stroke-width="1.6" marker-end="url(#s)"/>')
    y += h + 30
open(OUT + "cyklus.svg", "w").write(svg(W, y - 10, "".join(telo)))

# 2) Stavy zakázky
def pilulka(x, y, w, t, barva=MODRA, vypln=None):
    v = vypln or "#fff"
    return (f'<rect x="{x}" y="{y}" width="{w}" height="40" rx="20" fill="{v}" stroke="{barva}" stroke-width="1.6"/>'
            + text(x + w / 2, y + 25, [t], barva if not vypln else "#fff", 13, True, True))

def sipka(x1, y1, x2, y2, popis=None, nad=True):
    s = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{SEDA}" stroke-width="1.6" marker-end="url(#s)"/>'
    if popis:
        s += text((x1 + x2) / 2, (y1 + y2) / 2 + (-8 if nad else 18), [popis], FIAL, 11, False, True)
    return s
R1 = [("Čeká na zálohu", "záloha uhrazena"), ("Příprava výroby", "zařazení do fronty"), ("Ve frontě", "výroba začala"),
      ("Ve výrobě", "expedice"), ("Expedováno", None)]
R2 = [("Převzato klientem", "montáž"), ("Montáž", "předávací protokol"), ("Dokončeno", "uzavření"), ("Uzavřeno", None)]
telo, w, gap = [], 150, 46
for i, (t, p) in enumerate(R1):
    x = 10 + i * (w + gap)
    telo.append(pilulka(x, 30, w, t, MODRA, MODRA if i == 0 else None))
    if p: telo.append(sipka(x + w, 50, x + w + gap - 2, 50))
    if p: telo.append(text(x + w + gap / 2, 104, zalom(p, 120, 6), FIAL, 11, False, True))
xe = 10 + 4 * (w + gap) + w / 2
telo.append(sipka(xe, 70, xe, 148))
telo.append(text(xe + 10, 116, ["dodací list"], FIAL, 11))
for i, (t, p) in enumerate(R2):
    x = 10 + (4 - i) * (w + gap)
    telo.append(pilulka(x, 150, w, t, "#1f8f5f" if t in ("Dokončeno", "Uzavřeno") else MODRA))
    if p: telo.append(sipka(x, 170, x - gap + 2, 170))
    if p: telo.append(text(x - gap / 2, 224, zalom(p, 100, 6), FIAL, 11, False, True))
telo.append(pilulka(10, 230, 150, "Pozastaveno", SEDA))
telo.append(pilulka(176, 230, 120, "Storno", "#c0392b"))
telo.append(text(10, 296, ["Pozastavit nebo stornovat jde zakázku v kterémkoli stavu. Bez uhrazené zálohy nejde měnit stav dál,"], SEDA, 12))
telo.append(text(10, 313, ["plánovat ani rezervovat materiál – výjimku s důvodem povolí jen administrátor."], SEDA, 12))
open(OUT + "zakazka-stavy.svg", "w").write(svg(980, 330, "".join(telo)))

# 3) Verze kalkulace
telo = []
telo.append(pilulka(10, 40, 170, "Koncept / Ke kontrole", MODRA))
telo.append(sipka(180, 60, 236, 60, "Schválit"))
telo.append(pilulka(238, 40, 130, "Schváleno", "#1f8f5f"))
telo.append(sipka(368, 60, 424, 60, "Odesláno"))
telo.append(pilulka(426, 40, 130, "Odesláno", MODRA))
telo.append(sipka(556, 60, 612, 60, "Klient přijal"))
telo.append(pilulka(614, 40, 150, "Přijato → zakázka", "#1f8f5f", "#1f8f5f"))
telo.append(sipka(95, 80, 95, 140))
telo.append(sipka(303, 80, 210, 140))
telo.append(sipka(491, 80, 230, 140))
telo.append(pilulka(110, 142, 160, "Zamítnuto", "#c0392b"))
telo.append(text(285, 160, ["„Zamítnout variantu…“ s důvodem; „Zrušit zamítnutí“ ji vrátí."], SEDA, 12))
telo.append(text(10, 214, ["Upravovat (parametry, korekce, texty) jde jen Koncept / Ke kontrole. Změna schválené verze = „Nová verze z této“"], SEDA, 12))
telo.append(text(10, 231, ["(převezme korekce a texty). „Nová varianta…“ = souběžná nabídka jiného řešení (např. bez izolace)."], SEDA, 12))
open(OUT + "kalkulace-stavy.svg", "w").write(svg(780, 245, "".join(telo)))
print("ok")
