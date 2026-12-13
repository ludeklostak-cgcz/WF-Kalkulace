"""Ukládání souborů na Google Disk z modulů (app/disk.py): složky obchodních případů a firem, přílohy, protokoly,
smlouvy, fotky z montáží a reklamací. Po nahrání se obsah z databáze maže (zůstane záznam s id souboru na Disku);
čtení jde přes nacti() – z databáze, jinak z Disku.

Složka obchodního případu: 007_WOOD_FORTE / <složka výrobku> / „Klient – OWF-26-0001“ (bez roku). Zakládá se, až je
co uložit (příloha poptávky) nebo při schválení kalkulace; dokud poptávka nemá kód OP, jmenuje se „Klient – P-26-0001“
a po přidělení kódu se přejmenuje. Složka firmy (dokumenty firmy, reklamace bez zakázky): 000_CG_APLIKACE / Wood-Forte /
Firmy / „Název (IČO …)“.
"""
import json
import logging
import time

from . import db, disk

log = logging.getLogger(__name__)
ZAMEK_PRESUNU = 731_202_651


def _radek(sql, args, pokusu=10):
    """Řádek z databáze; nahrává se hned po uložení, záznam může být ještě v neuzavřené transakci – chvíli počkáme."""
    for i in range(pokusu):
        with db.spojeni() as conn:
            r = conn.execute(sql, args).fetchone()
        if r or not disk.zapnuto() or disk.SYNCHRONNE:
            return r
        time.sleep(1 + i * 0.5)
    return None


def nacti(data, disk_id):
    """Obsah souboru: z databáze, a když už je jen na Disku, stáhne se odtud."""
    if data is not None and len(data):
        return bytes(data)
    if disk_id:
        return disk.stahni(disk_id)
    return b""


# --- složky -----------------------------------------------------------------------------------------------------

def nazev_op(p):
    return f"{p['klient'] or 'Klient'} – {p['kod_op'] or p['cislo']}"


def slozka_op(pid):
    """Složka obchodního případu poptávky (založí / přejmenuje po přidělení kódu OP) → {op, nazev, <podsložky>}."""
    p = _radek("SELECT p.id, p.cislo, p.kod_op, p.produkt, p.disk, p.slozka_url, p.slozky, z.nazev AS klient "
               "FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id WHERE p.id = %s", (pid,))
    if not p:
        return None
    nazev = disk.bezpecny_nazev(nazev_op(p))
    d = dict(p["disk"] or {})
    with db.spojeni() as conn:
        n = disk.nastaveni(conn)
        if d.get("op"):
            if d.get("nazev") != nazev:
                disk.prejmenuj(d["op"], nazev)
                d["nazev"] = nazev
                conn.execute("UPDATE poptavka SET disk = %s WHERE id = %s", (json.dumps(d, ensure_ascii=False), pid))
        else:
            vyrobek = disk.slozka(disk.PRODUKTY.get(p["produkt"], disk.OSTATNI), n["zakazky_disk"], conn)
            d = {"op": disk.slozka(nazev, vyrobek, conn), "nazev": nazev}
            conn.execute("UPDATE poptavka SET disk = %s WHERE id = %s", (json.dumps(d, ensure_ascii=False), pid))
            stara = (p["slozky"] or {}).get("op")
            if not p["slozka_url"] or (stara and stara in p["slozka_url"]):
                conn.execute("UPDATE poptavka SET slozka_url = %s WHERE id = %s", (disk.odkaz_slozky(d["op"]), pid))
        chybi = {k: nz for k, nz in n["podslozky"].items() if k not in d}
        if chybi:
            for k, nz in chybi.items():
                d[k] = disk.slozka(nz, d["op"], conn)
            conn.execute("UPDATE poptavka SET disk = %s WHERE id = %s", (json.dumps(d, ensure_ascii=False), pid))
    return d


def slozka_firmy(fid):
    f = _radek("SELECT id, nazev, ico, disk_slozka FROM zakaznik WHERE id = %s", (fid,))
    if not f:
        return None
    if f["disk_slozka"]:
        return f["disk_slozka"]
    with db.spojeni() as conn:
        n = disk.nastaveni(conn)
        nazev = f"{f['nazev']} (IČO {f['ico']})" if f["ico"] else f"{f['nazev']} (č. {f['id']})"
        sid = disk.cesta(n["aplikace_disk"], n["aplikace_slozka"], "Firmy", nazev, conn=conn)
        conn.execute("UPDATE zakaznik SET disk_slozka = %s WHERE id = %s", (sid, fid))
    return sid


def _op_zakazky(zakazka_id):
    r = _radek("SELECT poptavka_id FROM zakazka WHERE id = %s", (zakazka_id,))
    return slozka_op(r["poptavka_id"]) if r else None


def prejmenuj_op(pid):
    """Po přidělení kódu OP: existující složka se přejmenuje (nová se zakládá až s prvním souborem)."""
    p = _radek("SELECT disk FROM poptavka WHERE id = %s", (pid,))
    if p and (p["disk"] or {}).get("op"):
        slozka_op(pid)


# --- soubory ----------------------------------------------------------------------------------------------------

def priloha(prid):
    """Příloha poptávky → podsložka složky OP podle druhu; dokument firmy → složka firmy."""
    p = _radek("SELECT id, poptavka_id, firma_id, nazev, mime, druh, obsah FROM priloha WHERE id = %s", (str(prid),))
    if not p or not p["obsah"] or not len(p["obsah"]):
        return
    if p["poptavka_id"]:
        s = slozka_op(p["poptavka_id"])
        rodic = s[disk.DRUH_SLOZKA.get(p["druh"], "podklady")]
    elif p["firma_id"]:
        rodic = slozka_firmy(p["firma_id"])
    else:
        return
    f = disk.nahraj(rodic, p["nazev"], bytes(p["obsah"]), p["mime"])
    with db.spojeni() as conn:
        conn.execute("UPDATE priloha SET disk_id = %s, obsah = ''::bytea WHERE id = %s", (f["id"], p["id"]))


def _foto(tabulka, sql_kontext, fid, podslozka):
    r = _radek(f"SELECT f.id, f.nazev, f.mime, f.data, {sql_kontext} FROM {tabulka} f WHERE f.id = %s", (fid,))
    if not r or not r["data"] or not len(r["data"]):
        return
    if r["zakazka_id"]:
        rodic = _op_zakazky(r["zakazka_id"])[podslozka]
    elif r.get("firma_id"):
        rodic = slozka_firmy(r["firma_id"])
    else:
        return
    f = disk.nahraj(rodic, f"{r['predpona']} – {r['nazev'] or 'foto.jpg'}", bytes(r["data"]), r["mime"])
    with db.spojeni() as conn:
        conn.execute(f"UPDATE {tabulka} SET disk_id = %s, data = ''::bytea WHERE id = %s", (f["id"], fid))


def protokol_foto(fid):
    _foto("protokol_foto", "(SELECT p.zakazka_id FROM protokol p WHERE p.id = f.protokol_id) AS zakazka_id, "
          "(SELECT p.zakaznik_id FROM protokol p WHERE p.id = f.protokol_id) AS firma_id, "
          "(SELECT p.cislo FROM protokol p WHERE p.id = f.protokol_id) AS predpona", fid, "smlouvy")


def montaz_foto(fid):
    _foto("montaz_foto", "(SELECT m.zakazka_id FROM montaz m WHERE m.id = f.montaz_id) AS zakazka_id, "
          "(SELECT m.cislo FROM montaz m WHERE m.id = f.montaz_id) AS predpona", fid, "montaz")


def servis_foto(fid):
    _foto("servis_foto", "(SELECT s.zakazka_id FROM servisni_pripad s WHERE s.id = f.pripad_id) AS zakazka_id, "
          "(SELECT s.firma_id FROM servisni_pripad s WHERE s.id = f.pripad_id) AS firma_id, "
          "(SELECT s.cislo FROM servisni_pripad s WHERE s.id = f.pripad_id) AS predpona", fid, "servis")


def protokol_pdf(protokol_id):
    p = _radek("SELECT id, cislo, druh, zakazka_id, zakaznik_id, pdf FROM protokol WHERE id = %s", (protokol_id,))
    if not p or not p["pdf"]:
        return
    rodic = _op_zakazky(p["zakazka_id"])["smlouvy"] if p["zakazka_id"] else slozka_firmy(p["zakaznik_id"])
    nazev = f"{'Predavaci_protokol' if p['druh'] == 'predavaci' else 'Dodaci_list'}_{p['cislo']}.pdf"
    f = disk.nahraj(rodic, nazev, bytes(p["pdf"]), "application/pdf")
    with db.spojeni() as conn:
        conn.execute("UPDATE protokol SET pdf_disk_id = %s, pdf = NULL WHERE id = %s", (f["id"], protokol_id))


def smlouva(sid):
    s = _radek("SELECT id, cislo, zakazka_id, zakaznik_id, podepsany_soubor, podepsany_nazev, podepsany_mime "
               "FROM smlouva WHERE id = %s", (sid,))
    if not s or not s["podepsany_soubor"]:
        return
    rodic = _op_zakazky(s["zakazka_id"])["smlouvy"] if s["zakazka_id"] else slozka_firmy(s["zakaznik_id"])
    f = disk.nahraj(rodic, f"{s['cislo']} – podepsaná – {s['podepsany_nazev'] or 'smlouva.pdf'}", bytes(s["podepsany_soubor"]),
                    s["podepsany_mime"] or "application/pdf")
    with db.spojeni() as conn:
        conn.execute("UPDATE smlouva SET podepsany_disk_id = %s, podepsany_soubor = NULL WHERE id = %s", (f["id"], sid))


def soubor_op(pid, podslozka, nazev, obsah, mime):
    """Vygenerovaný soubor (PDF nabídky při schválení) do složky OP – v databázi se neukládá."""
    s = slozka_op(pid)
    if s:
        disk.nahraj(s[podslozka], nazev, obsah, mime)


# --- přesun dříve uložených souborů z databáze na Disk ------------------------------------------------------------

DOTAZY_PRESUNU = [
    ("přílohy a dokumenty firem", "SELECT id FROM priloha WHERE smazano IS NULL AND octet_length(obsah) > 0 "
                                  "AND (poptavka_id IS NOT NULL OR firma_id IS NOT NULL)", priloha),
    ("fotky protokolů", "SELECT id FROM protokol_foto WHERE octet_length(data) > 0", protokol_foto),
    ("PDF protokolů", "SELECT id FROM protokol WHERE pdf IS NOT NULL", protokol_pdf),
    ("podepsané smlouvy", "SELECT id FROM smlouva WHERE podepsany_soubor IS NOT NULL", smlouva),
    ("fotky z montáží", "SELECT id FROM montaz_foto WHERE octet_length(data) > 0", montaz_foto),
    ("fotky reklamací a servisu", "SELECT id FROM servis_foto WHERE octet_length(data) > 0", servis_foto),
]


def zbyva_presunout(conn):
    return {nazev: conn.execute(f"SELECT count(*) AS n FROM ({sql}) x").fetchone()["n"] for nazev, sql, _ in DOTAZY_PRESUNU}


def presun_vse():
    """Soubory, které jsou ještě v databázi, nahraje na Disk a obsah z databáze smaže. Bezpečné opakovat;
    běží jen jednou naráz (zámek)."""
    if not disk.zapnuto():
        return "Google Disk není v tomto prostředí zapnutý."
    with db.otevri().connection() as zamek:
        zamek.autocommit = True
        if not zamek.execute("SELECT pg_try_advisory_lock(%s) AS ok", (ZAMEK_PRESUNU,)).fetchone()["ok"]:
            return "Přesun už běží."
        try:
            hotovo, chyby = 0, 0
            for nazev, sql, funkce in DOTAZY_PRESUNU:
                with db.spojeni() as conn:
                    ids = [r["id"] for r in conn.execute(sql).fetchall()]
                for i in ids:
                    try:
                        funkce(i)
                        hotovo += 1
                    except Exception:                    # noqa: BLE001
                        log.exception("Přesun na Disk: %s %s", nazev, i)
                        chyby += 1
            return f"přesunuto {hotovo} souborů" + (f", {chyby} se nepodařilo (zkuste znovu)" if chyby else "")
        finally:
            zamek.execute("SELECT pg_advisory_unlock(%s)", (ZAMEK_PRESUNU,))
