"""Přehled (dashboard) z widgetů (Luděk 11. 12. 2026): každý uživatel si widgety zapíná / vypíná, mění velikost,
pořadí a pastelovou barvu; rozložení se ukládá v uzivatel.prehled. Obchodní souhrny za měsíc a rok + graf."""
import datetime as dt
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import prava

PRAHA = ZoneInfo("Europe/Prague")
VELIKOSTI = {"s": "malý", "m": "střední", "l": "široký"}
BARVY = {"modra": "#e8f1fb", "zelena": "#e6f5ef", "zluta": "#fdf6dd", "ruzova": "#fbe9ef", "fialova": "#efeafb",
         "oranzova": "#fdeee2", "seda": "#f1f4f7", "bila": "#ffffff"}

# klíč → název, výchozí velikost, výchozí barva, podmínka zobrazení (práva)
WIDGETY = {
    "moduly": ("Moduly", "l", "bila", lambda u: True),
    "ukoly_po": ("Úkoly po termínu", "m", "ruzova", lambda u: prava.smi(u, "aktivity", "cteni")),
    "ukoly_pred": ("Nadcházející úkoly", "m", "zluta", lambda u: prava.smi(u, "aktivity", "cteni")),
    "schuzky": ("Schůzky a události", "m", "modra", lambda u: prava.smi(u, "aktivity", "cteni")),
    "delegovane": ("Delegované úkoly", "m", "fialova", lambda u: prava.smi(u, "aktivity", "cteni")),
    "ceka": ("Čeká na vás", "l", "oranzova",
             lambda u: prava.zvlastni(u, "schvaleni_kalkulace") or prava.zvlastni(u, "odeslani_nabidky")),
    "obchod": ("Obchodní souhrn", "l", "zelena", lambda u: prava.smi(u, "poptavky", "cteni")),
    "graf": ("Obrat po měsících", "m", "zelena", lambda u: prava.smi(u, "poptavky", "cteni") and prava.zvlastni(u, "ceny")),
    "poptavky": ("Moje otevřené poptávky", "m", "seda", lambda u: prava.smi(u, "poptavky", "cteni")),
    "admin": ("Administrace", "s", "seda", lambda u: prava.smi(u, "sprava", "cteni")),
}
VYCHOZI_PORADI = ["ukoly_po", "ukoly_pred", "schuzky", "delegovane", "ceka", "obchod", "graf", "poptavky", "moduly", "admin"]


def rozlozeni(u):
    """[{klic, nazev, velikost, barva, skryty}] v pořadí uživatele; nové widgety na konec, nepovolené pryč."""
    ulozene = u.get("prehled") or {}
    poradi = [k for k in ulozene.get("poradi", []) if k in WIDGETY] + \
        [k for k in VYCHOZI_PORADI if k not in ulozene.get("poradi", [])]
    nast = ulozene.get("widgety", {})
    vysledek = []
    for k in poradi:
        nazev, vel, barva, smi = WIDGETY[k]
        if not smi(u):
            continue
        w = nast.get(k, {})
        vysledek.append({"klic": k, "nazev": nazev,
                         "velikost": w.get("velikost") if w.get("velikost") in VELIKOSTI else vel,
                         "barva": w.get("barva") if w.get("barva") in BARVY else barva,
                         "skryty": bool(w.get("skryty"))})
    return vysledek


def uloz_rozlozeni(conn, email, data):
    """data = {poradi: [klíče], widgety: {klíč: {velikost, barva, skryty}}} – jen známé hodnoty."""
    poradi = [k for k in (data.get("poradi") or []) if k in WIDGETY][:len(WIDGETY)]
    widgety = {}
    for k, w in (data.get("widgety") or {}).items():
        if k in WIDGETY and isinstance(w, dict):
            widgety[k] = {"velikost": w.get("velikost") if w.get("velikost") in VELIKOSTI else WIDGETY[k][1],
                          "barva": w.get("barva") if w.get("barva") in BARVY else WIDGETY[k][2],
                          "skryty": bool(w.get("skryty"))}
    conn.execute("UPDATE uzivatel SET prehled = %s WHERE email = %s", (Jsonb({"poradi": poradi, "widgety": widgety}), email))


def obchod(conn, dnes=None):
    """Souhrny za tento měsíc a rok: nové poptávky, odeslané nabídky (Kč), vyhrané zakázky (obrat Kč), úspěšnost."""
    dnes = dnes or dt.datetime.now(PRAHA).date()
    obdobi = {"mesic": dt.datetime.combine(dnes.replace(day=1), dt.time(0), PRAHA),
              "rok": dt.datetime.combine(dnes.replace(month=1, day=1), dt.time(0), PRAHA)}
    vysledek = {}
    for k, od in obdobi.items():
        r = conn.execute("""
            SELECT
              (SELECT count(*) FROM poptavka WHERE vytvoreno >= %(od)s AND smazano IS NULL) AS poptavek,
              (SELECT count(*) FROM kalkulace WHERE odeslano >= %(od)s) AS nabidek,
              (SELECT coalesce(sum(cena), 0) FROM kalkulace WHERE odeslano >= %(od)s) AS nabidek_kc,
              (SELECT count(*) FROM zakazka WHERE vytvoreno >= %(od)s) AS zakazek,
              (SELECT coalesce(sum(k.cena), 0) FROM zakazka z JOIN kalkulace k ON k.id = z.kalkulace_id
                 WHERE z.vytvoreno >= %(od)s AND z.stav <> 'storno') AS obrat,
              (SELECT count(*) FROM poptavka WHERE zmeneno >= %(od)s AND stav = 'vyhrano' AND smazano IS NULL) AS vyhrano,
              (SELECT count(*) FROM poptavka WHERE zmeneno >= %(od)s AND stav IN ('vyhrano', 'prohrano')
                 AND smazano IS NULL) AS rozhodnuto""", {"od": od}).fetchone()
        d = dict(r)
        d["uspesnost"] = round(100 * d["vyhrano"] / d["rozhodnuto"]) if d["rozhodnuto"] else None
        vysledek[k] = d
    return vysledek


def graf_obratu(conn, mesicu=12, dnes=None):
    """Obrat vyhraných zakázek po měsících (posledních `mesicu`): [{mesic: date, obrat, zakazek}]."""
    dnes = dnes or dt.datetime.now(PRAHA).date()
    prvni = dnes.replace(day=1)
    for _ in range(mesicu - 1):
        prvni = (prvni - dt.timedelta(days=1)).replace(day=1)
    data = {r["m"]: r for r in conn.execute(
        "SELECT date_trunc('month', z.vytvoreno AT TIME ZONE 'Europe/Prague')::date AS m, count(*) AS zakazek, "
        "coalesce(sum(k.cena), 0) AS obrat FROM zakazka z JOIN kalkulace k ON k.id = z.kalkulace_id "
        "WHERE z.vytvoreno >= %s AND z.stav <> 'storno' GROUP BY 1",
        (dt.datetime.combine(prvni, dt.time(0), PRAHA),)).fetchall()}
    radky, m = [], prvni
    for _ in range(mesicu):
        r = data.get(m)
        radky.append({"mesic": m, "obrat": float(r["obrat"]) if r else 0.0, "zakazek": r["zakazek"] if r else 0})
        m = (m + dt.timedelta(days=32)).replace(day=1)
    return radky


def graf_svg(radky, sirka=560, vyska=200):
    """Jednoduchý sloupcový graf (jedna řada, bez legendy) jako SVG s popisky a nápovědou při najetí."""
    from markupsafe import Markup, escape
    if not radky or not any(r["obrat"] for r in radky):
        return Markup("")
    from .formaty import cislo
    MES = ["led", "úno", "bře", "dub", "kvě", "čvn", "čvc", "srp", "zář", "říj", "lis", "pro"]
    maximum = max(r["obrat"] for r in radky) or 1
    levy, dole, horni = 8, 22, 18
    sl = (sirka - levy) / len(radky)
    bar = max(6, sl * 0.62)
    vysl = [f'<svg viewBox="0 0 {sirka} {vyska}" class="graf-obrat" role="img" aria-label="Obrat vyhraných zakázek po měsících">',
            f'<line x1="{levy}" y1="{vyska - dole}" x2="{sirka}" y2="{vyska - dole}" class="graf-osa"/>']
    for i, r in enumerate(radky):
        h = (vyska - dole - horni) * r["obrat"] / maximum
        x = levy + i * sl + (sl - bar) / 2
        y = vyska - dole - h
        popis = f"{MES[r['mesic'].month - 1]} {r['mesic'].year}: {cislo(round(r['obrat']), 0)} Kč, {r['zakazek']} zakázek"
        if h > 0:
            rr = min(4, h / 2, bar / 2)
            vysl.append(f'<path class="graf-sloupec" d="M{x:.1f},{vyska - dole} V{y + rr:.1f} Q{x:.1f},{y:.1f} {x + rr:.1f},{y:.1f} '
                        f'H{x + bar - rr:.1f} Q{x + bar:.1f},{y:.1f} {x + bar:.1f},{y + rr:.1f} V{vyska - dole} Z">'
                        f'<title>{escape(popis)}</title></path>')
        vysl.append(f'<rect x="{levy + i * sl:.1f}" y="{horni}" width="{sl:.1f}" height="{vyska - dole - horni}" '
                    f'class="graf-zasah"><title>{escape(popis)}</title></rect>')
        vysl.append(f'<text x="{x + bar / 2:.1f}" y="{vyska - 6}" class="graf-popisek">{MES[r["mesic"].month - 1]}</text>')
    nej = max(range(len(radky)), key=lambda i: radky[i]["obrat"])
    if radky[nej]["obrat"] > 0:
        x = levy + nej * sl + sl / 2
        vysl.append(f'<text x="{x:.1f}" y="{horni - 5}" class="graf-hodnota">{cislo(round(radky[nej]["obrat"] / 1000), 0)} tis.</text>')
    vysl.append("</svg>")
    return Markup("".join(vysl))
