"""Data zakázek na Google Disku – přístup jen přes aplikaci (Luděk 13. 12. 2026, podle Stavby-legal).

Soubory obchodního případu (složka „Klient – OWF-…“ na 007_WOOD_FORTE) se nahrávají jen modulem Nahrát a otevírají jen
v aplikaci. Práva jsou po podsložkách: modul práv data_<podsložka> (čtení = vidět a stahovat, zápis = nahrávat,
mazání = do koše Disku), rozsah Vše / Jen moje (případy, kde je uživatel obchodníkem, technikem nebo je založil).
Technik tak nahrává data ze zaměření, projektant projekty, výroba fotky z montáže; projektant vidí jen projekt,
zaměření a podklady. Uživatelé do sdíleného disku přímý přístup nemají (jen správce a účet aplikace).

Nahrávání po kusech 8 MB (limit požadavku Cloud Run 32 MB): /nahrat/start → resumable relace Drive, /nahrat/{id}/kus.
Po posledním kusu vznikne záznam přílohy poptávky (bez obsahu, s disk_id a podsložkou) a zápis do historie poptávky.
"""
import os

from fastapi import HTTPException

from . import audit, disk, disk_zapis, prava

KUS = 8 * 1024 * 1024
PROJEKTOVE = (".pln", ".pla", ".tpl", ".rvt", ".rfa", ".rte", ".rft", ".dwg", ".dxf", ".ifc", ".skp", ".3dm", ".bak",
              ".stp", ".step", ".dwf", ".e57", ".las", ".laz", ".rcp", ".rcs")
ZAMERENI = (".e57", ".las", ".laz", ".rcp", ".rcs", ".pts", ".xyz", ".ply")         # mračna bodů ze skeneru
DRUH_PRILOHY = {"projekt": "vykres", "zamereni": "zamereni", "smlouvy": "smlouva", "nabidka": "nabidka"}
AKCE = ("cteni", "zapis", "mazani")


def podslozky(conn=None):
    """Podsložky obchodního případu v pořadí: {klíč: název} (názvy ze Správa → Google Disk)."""
    return disk.nastaveni(conn)["podslozky"]


def prava_slozek(u, p=None):
    """{podsložka: {cteni, zapis, mazani}} pro uživatele; s poptávkou p se uplatní i rozsah „Jen moje“."""
    out = {}
    for k in disk.PODSLOZKY_OP:
        out[k] = {}
        for a in AKCE:
            rz = prava.rozsah(u, f"data_{k}", a)
            out[k][a] = bool(rz) and (rz != "moje" or p is None or prava.je_moje(u, p))
    return out


def muze(u, p, k, akce="cteni"):
    return prava_slozek(u, p).get(k, {}).get(akce, False)


def ma_pristup(u, akce="cteni"):
    return any(prava.smi(u, f"data_{k}", akce) for k in disk.PODSLOZKY_OP)


def jen_moje(u):
    """Má uživatel ke všem čitelným podsložkám jen rozsah „Jen moje“? → e-mail pro filtr případů, jinak None."""
    rozsahy = [prava.rozsah(u, f"data_{k}", "cteni") for k in disk.PODSLOZKY_OP]
    rozsahy = [r for r in rozsahy if r]
    return u["email"] if rozsahy and all(r == "moje" for r in rozsahy) else None


def pripad(conn, cislo):
    p = conn.execute("SELECT p.*, z.nazev AS klient, zk.cislo AS zakazka_cislo, zk.stav AS zakazka_stav FROM poptavka p "
                     "JOIN zakaznik z ON z.id = p.zakaznik_id LEFT JOIN zakazka zk ON zk.poptavka_id = p.id "
                     "WHERE p.cislo = %s OR p.kod_op = %s OR zk.cislo = %s LIMIT 1", (cislo, cislo, cislo)).fetchone()
    if p is None:
        raise HTTPException(status_code=404, detail="Obchodní případ nenalezen.")
    return p


def pripady(conn, u, q="", jen_se_slozkou=True, limit=300):
    """Obchodní případy, ke kterým má uživatel data (Data zakázek, výběr v Nahrát)."""
    podm, arg = ["p.smazano IS NULL"], []
    if jen_se_slozkou:
        podm.append("p.disk ? 'op'")
    moje = jen_moje(u)
    if moje:
        podm.append("(p.obchodnik = %s OR p.technik = %s OR p.vytvoril = %s)")
        arg += [moje] * 3
    if q:
        podm.append("(p.cislo ILIKE %s OR p.kod_op ILIKE %s OR z.nazev ILIKE %s OR zk.cislo ILIKE %s OR p.misto ILIKE %s)")
        arg += [f"%{q}%"] * 5
    arg.append(limit)
    return conn.execute(
        "SELECT p.id, p.cislo, p.kod_op, p.produkt, p.stav, p.misto, p.disk, p.obchodnik, p.technik, p.vytvoril, "
        "p.zmeneno, z.nazev AS klient, zk.cislo AS zakazka_cislo, zk.stav AS zakazka_stav, "
        "(SELECT count(*) FROM priloha x WHERE x.poptavka_id = p.id AND x.smazano IS NULL AND x.disk_id IS NOT NULL) AS souboru "
        "FROM poptavka p JOIN zakaznik z ON z.id = p.zakaznik_id LEFT JOIN zakazka zk ON zk.poptavka_id = p.id "
        "WHERE " + " AND ".join(podm) + " ORDER BY (zk.id IS NOT NULL) DESC, p.zmeneno DESC LIMIT %s", arg).fetchall()


# --- nahrávání ----------------------------------------------------------------------------------------------------

def vychozi_slozka(u, p, nazev):
    """Kam soubor patří, když uživatel nechá „automaticky“: CAD → projekt, mračno bodů → zaměření, jinak první
    podsložka, kam smí nahrávat (technik zaměření, výroba montáž…)."""
    ps = prava_slozek(u, p)
    pripona = os.path.splitext(nazev or "")[1].lower()
    for k, podminka in (("zamereni", pripona in ZAMERENI), ("projekt", pripona in PROJEKTOVE)):
        if podminka and ps[k]["zapis"]:
            return k
    for k in ("zamereni", "podklady", "projekt", "montaz", "servis", "smlouvy", "nabidka"):
        if ps[k]["zapis"]:
            return k
    return None


def start(conn, u, f):
    """Založí nahrávání: ověří práva a cíl, připraví složku na Disku a relaci. → {id, kus, slozka}"""
    if not disk.zapnuto():
        raise HTTPException(status_code=400, detail="Ukládání na Google Disk není zapnuté (Správa → Google Disk).")
    try:
        velikost = int(f.get("velikost") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Neplatné údaje souboru.")
    nazev = str(f.get("nazev") or "").strip()[:200]
    if not nazev or velikost <= 0:
        raise HTTPException(status_code=400, detail="Prázdný soubor.")
    if not str(f.get("pripad") or "").strip():
        raise HTTPException(status_code=400, detail="Vyberte zakázku (obchodní případ).")
    p = pripad(conn, str(f.get("pripad")).strip().upper())
    k = str(f.get("slozka") or "auto")
    if k == "auto":
        k = vychozi_slozka(u, p, nazev)
    if k not in disk.PODSLOZKY_OP or not muze(u, p, k, "zapis"):
        raise HTTPException(status_code=403, detail="Do této složky nemáte právo nahrávat.")
    slozky = disk_zapis.slozka_op(p["id"])
    if not slozky:
        raise HTTPException(status_code=500, detail="Složku zakázky na Google Disku se nepodařilo připravit.")
    mime = str(f.get("mime") or "") or "application/octet-stream"
    adresa = disk.relace(slozky[k], nazev, mime, velikost)
    nid = conn.execute(
        "INSERT INTO nahravani (kdo, nazev, mime, velikost, poptavka_id, slozka, slozka_id, popis, relace) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (u["email"], nazev, mime, velikost, p["id"], k, slozky[k], str(f.get("popis") or "").strip()[:500], adresa)
    ).fetchone()["id"]
    return {"id": nid, "kus": KUS, "slozka": podslozky(conn)[k]}


def kus(conn, u, nid, od, data):
    """Další kus souboru; po posledním vznikne záznam přílohy. → {prijato, hotovo, …}"""
    n = conn.execute("SELECT * FROM nahravani WHERE id = %s AND kdo = %s FOR UPDATE", (nid, u["email"])).fetchone()
    if not n or n["stav"] != "nahrava":
        raise HTTPException(status_code=404, detail="Nahrávání nenalezeno nebo už skončilo.")
    if od != n["prijato"]:
        return {"prijato": n["prijato"], "hotovo": False}      # klient pošle znovu od správného místa
    if not data or len(data) > KUS or (od + len(data) < n["velikost"] and len(data) != KUS) \
            or od + len(data) > n["velikost"]:
        raise HTTPException(status_code=400, detail="Neplatný kus souboru.")
    try:
        f = disk.kus(n["relace"], data, od, n["velikost"])
    except disk.ChybaDisku as e:
        conn.execute("UPDATE nahravani SET stav = 'chyba', zprava = %s, konec = now() WHERE id = %s", (str(e)[:500], nid))
        return {"prijato": od, "hotovo": False, "chyba": f"Google Disk soubor nepřijal: {e}"}
    prijato = od + len(data)
    conn.execute("UPDATE nahravani SET prijato = %s WHERE id = %s", (prijato, nid))
    if not f:
        return {"prijato": prijato, "hotovo": False}
    pid = _dokonci(conn, u, n, f)
    return {"prijato": prijato, "hotovo": True, "priloha": str(pid)}


def _dokonci(conn, u, n, f):
    from . import poptavky as pp
    druh = DRUH_PRILOHY.get(n["slozka"]) or ("foto" if (n["mime"] or "").startswith("image/") else "jine")
    pid = conn.execute(
        "INSERT INTO priloha (poptavka_id, nazev, mime, velikost, sha256, obsah, druh, zdroj, popis, autor, disk_id, slozka) "
        "VALUES (%s, %s, %s, %s, %s, ''::bytea, %s, 'data', %s, %s, %s, %s) RETURNING id",
        (n["poptavka_id"], n["nazev"], n["mime"], n["velikost"], f.get("md5Checksum") or "", druh, n["popis"], u["email"],
         f["id"], n["slozka"])).fetchone()["id"]
    conn.execute("UPDATE nahravani SET stav = 'hotovo', disk_id = %s, priloha_id = %s, konec = now() WHERE id = %s",
                 (f["id"], pid, n["id"]))
    nazev_slozky = podslozky(conn).get(n["slozka"], n["slozka"])
    pp.udalost(conn, n["poptavka_id"], u["email"], "zmena",
               f"Nahrán soubor {n['nazev']} → {nazev_slozky}" + (f" – {n['popis']}" if n["popis"] else ""))
    audit.zapis(conn, u["email"], "data", n["poptavka_id"], "zalozeni", None, {"soubor": n["nazev"], "slozka": n["slozka"]})
    return pid


def historie(conn, kdo=None, pid=None, limit=40):
    return conn.execute(
        "SELECT n.*, p.cislo AS poptavka_cislo, p.kod_op, zk.cislo AS zakazka_cislo, z.nazev AS klient, "
        "coalesce(nullif(u.jmeno, ''), n.kdo) AS kdo_jmeno FROM nahravani n JOIN poptavka p ON p.id = n.poptavka_id "
        "JOIN zakaznik z ON z.id = p.zakaznik_id LEFT JOIN zakazka zk ON zk.poptavka_id = p.id "
        "LEFT JOIN uzivatel u ON u.email = n.kdo "
        "WHERE (%(kdo)s::text IS NULL OR n.kdo = %(kdo)s) AND (%(p)s::int IS NULL OR n.poptavka_id = %(p)s) "
        "ORDER BY n.zacatek DESC LIMIT %(n)s", {"kdo": kdo, "p": pid, "n": limit}).fetchall()


# --- prohlížení složky ----------------------------------------------------------------------------------------------

def podslozka_souboru(d, fid, je_slozka=False):
    """Do které podsložky případu patří složka / soubor? Projde rodiče na Disku (nejvýš 8 úrovní). → klíč | None"""
    ids = {v: k for k, v in d.items() if k in disk.PODSLOZKY_OP}
    x, krok = fid, 0
    if not je_slozka:
        try:
            x = (disk.metadata(fid).get("parents") or [None])[0]
        except disk.ChybaDisku:
            return None
    while x and krok < 8:
        if x in ids:
            return ids[x]
        if x == d.get("op"):
            return None
        try:
            x = (disk.metadata(x).get("parents") or [None])[0]
        except disk.ChybaDisku:
            return None
        krok += 1
    return None


def smaz(conn, u, p, fid):
    d = p["disk"] or {}
    k = podslozka_souboru(d, fid)
    if not k or not muze(u, p, k, "mazani"):
        raise HTTPException(status_code=403, detail="Tento soubor nemáte právo smazat.")
    m = disk.metadata(fid)
    disk.do_kose(fid)
    conn.execute("UPDATE priloha SET smazano = now(), smazal = %s WHERE disk_id = %s AND smazano IS NULL", (u["email"], fid))
    from . import poptavky as pp
    pp.udalost(conn, p["id"], u["email"], "zmena", f"Smazán soubor {m.get('name')} ({podslozky(conn)[k]}) – v koši Disku 30 dní")
    audit.zapis(conn, u["email"], "data", p["id"], "smazani", {"soubor": m.get("name"), "slozka": k}, None)
    return k
