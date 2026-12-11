"""Obchodní případ v aplikaci (místo Raynetu, Luděk 11. 12. 2026).

Při schválení kalkulace: kód OP OWF-RR-NNNN (navazuje na řadu z Raynetu), složka na Disku (rok / klient / „kód –
výrobek“ / 01–03 s PDF nabídky a přílohami) a úkol obchodníkovi „odeslat nabídku klientovi“. Chyba Disku nezastaví
schválení, zapíše se do historie poptávky.
"""
import datetime as dt
import logging
import re
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import aktivity, db, disk
from . import kalkulace as kk
from . import poptavky as pp

log = logging.getLogger(__name__)
PRAHA = ZoneInfo("Europe/Prague")
KDO = "aplikace"


def prirad_kod(conn, kdo, p):
    """Poptávka bez kódu OP dostane OWF-RR-NNNN (pokračuje za nejvyšším použitým číslem roku)."""
    if p.get("kod_op"):
        return p["kod_op"]
    rok = dt.date.today().year % 100
    conn.execute("SELECT pg_advisory_xact_lock(4711, 6)")
    pouzite = [int(m.group(1)) for r in conn.execute(
        "SELECT kod_op FROM poptavka WHERE kod_op LIKE %s", (f"OWF-{rok:02d}-%",)).fetchall()
        if (m := re.fullmatch(rf"OWF-{rok:02d}-(\d+)", r["kod_op"] or ""))]
    rada = conn.execute("SELECT posledni FROM op_rada WHERE rok = %s FOR UPDATE", (rok,)).fetchone()
    dalsi = max([0, *pouzite, rada["posledni"] if rada else 0]) + 1
    conn.execute("INSERT INTO op_rada (rok, posledni) VALUES (%s, %s) ON CONFLICT (rok) DO UPDATE SET posledni = %s",
                 (rok, dalsi, dalsi))
    kod = f"OWF-{rok:02d}-{dalsi:04d}"
    conn.execute("UPDATE poptavka SET kod_op = %s, zmeneno = now() WHERE id = %s", (kod, p["id"]))
    pp.udalost(conn, p["id"], kdo, "zmena", f"Přidělen kód obchodního případu {kod}")
    return kod


def _vychozi(conn, klic, vychozi=""):
    from . import nastaveni_firmy
    return (nastaveni_firmy.nacti(conn, "firma").get(klic) or vychozi).strip()


def _pracovni_den(d):
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def ukol_odeslat(conn, kdo, p, k, kod):
    """Úkol obchodníkovi (jinak výchozí obchodník z Nastavení → Firma): odeslat nabídku klientovi."""
    resitel = p.get("obchodnik") or _vychozi(conn, "vychozi_obchodnik") or kdo
    jiny = conn.execute("SELECT id FROM aktivita WHERE poptavka_id = %s AND stav = 'otevreno' AND nazev LIKE %s",
                        (p["id"], f"%odeslat nabídku V{k['verze']}%")).fetchone()
    if jiny:
        return None
    z = pp.zakaznik(conn, p["zakaznik_id"])
    zitra = _pracovni_den(dt.date.today() + dt.timedelta(days=1))
    cena = f"{round(float(k['cena'])):,}".replace(",", " ")
    return aktivity.zaloz(conn, kdo, {
        "druh": "ukol", "nazev": f"{kod} – odeslat nabídku V{k['verze']} klientovi ({pp.PRODUKTY.get(p['produkt'], '')})",
        "popis": f"<p>Kalkulace V{k['verze']} je schválená: {cena} Kč bez DPH. Klient: {z['nazev']} "
                 f"{z.get('email') or ''} {z.get('telefon') or ''}.</p><p>Připravte nabídku (tlačítko „Připravit nabídku“ u "
                 f"kalkulace), zkontrolujte texty, odešlete PDF klientovi a označte „Odesláno klientovi“.</p>",
        "zacatek": dt.datetime.combine(zitra, dt.time(9, 0), tzinfo=PRAHA), "resitel": resitel, "priorita": "normalni",
        "firma_id": z["id"], "poptavka_id": p["id"]})


def _disk(cislo, verze, kod):
    """Složka OP (rok / klient / „kód – výrobek“ / 01–03), PDF nabídky do 01 a přílohy poptávky do 02."""
    from .kalkulace_web import pdf_nabidky
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        z = pp.zakaznik(conn, p["zakaznik_id"])
        slozky = p.get("slozky") or {}
    if not slozky.get("op"):
        slozky = disk.slozky_op(z["nazev"], f"{kod} – {pp.PRODUKTY.get(p['produkt'], p['produkt'])}",
                                (p.get("vytvoreno") or dt.datetime.now()).year)
        with db.spojeni() as conn:
            conn.execute("UPDATE poptavka SET slozky = %s, slozka_url = %s WHERE cislo = %s",
                         (Jsonb(slozky), disk.url_slozky(slozky["op"]), cislo))
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        pdf, nazev = pdf_nabidky(conn, p, k)
        nahrat = conn.execute("SELECT id, nazev, mime, obsah FROM priloha WHERE poptavka_id = %s AND smazano IS NULL "
                              "AND disk_id IS NULL AND druh <> 'nabidka' ORDER BY id", (p["id"],)).fetchall()
    disk.nahraj(slozky["nabidka"], nazev.replace(".pdf", f" (V{verze}).pdf") if f"V{verze}" not in nazev else nazev,
                "application/pdf", pdf)
    for r in nahrat:
        fid = disk.nahraj(slozky["podklady"], r["nazev"], r["mime"], bytes(r["obsah"]))
        with db.spojeni() as conn:
            conn.execute("UPDATE priloha SET disk_id = %s WHERE id = %s", (fid, r["id"]))
    return disk.url_slozky(slozky["op"])


def po_schvaleni(cislo, verze, kdo):
    """Kód OP, úkol obchodníkovi a složka na Disku. Vrací text pro hlášku; chyby jen zapíše."""
    zpravy = []
    with db.spojeni() as conn:
        p = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, p, verze)
        kod = prirad_kod(conn, kdo, p)
        if ukol_odeslat(conn, kdo, pp.poptavka(conn, cislo), k, kod):
            zpravy.append("úkol odeslat nabídku založen")
    zpravy.insert(0, f"obchodní případ {kod}")
    if disk.zapnuto():
        try:
            _disk(cislo, verze, kod)
            zpravy.append("složka na Disku připravena")
        except Exception as e:                           # noqa: BLE001 – Disk nesmí zastavit schválení
            log.warning("Disk %s: %s", cislo, e)
            with db.spojeni() as conn:
                pp.udalost(conn, pp.poptavka(conn, cislo)["id"], kdo, "poznamka", f"Složka na Disku se nepodařila: {e}")
            zpravy.append(f"Disk: {str(e)[:120]}")
    return ", ".join(zpravy)
