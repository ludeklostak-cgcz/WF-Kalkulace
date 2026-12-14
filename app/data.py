"""Data zakázek na Google Disku – přístup jen přes aplikaci (Luděk 13. 12. 2026, podle Stavby-legal).

Soubory obchodního případu (složka „Klient – OWF-…“ na 007_WOOD_FORTE) se nahrávají jen modulem Nahrát a otevírají jen
v aplikaci. Práva jsou po podsložkách: modul práv data_<podsložka> (čtení = vidět a stahovat, zápis = nahrávat,
mazání = do koše Disku), rozsah Vše / Jen moje (případy, kde je uživatel obchodníkem, technikem nebo je založil).
Technik tak nahrává data ze zaměření, projektant projekty, výroba fotky z montáže; projektant vidí jen projekt,
zaměření a podklady. Uživatelé do sdíleného disku přímý přístup nemají (jen správce a účet aplikace).

Nahrávání po kusech 8 MB (limit požadavku Cloud Run 32 MB): /nahrat/start → resumable relace Drive, /nahrat/{id}/kus.
Po posledním kusu vznikne záznam přílohy poptávky (bez obsahu, s disk_id a podsložkou) a zápis do historie poptávky.

Uvnitř podsložek si uživatelé s právem zápisu zakládají vlastní složky (Varianta B, Revize 2…) – při nahrávání nebo
v prohlížeči; s právem mazání je mažou do koše Disku. Hromadné stažení: vybrané soubory a složky, celá složka nebo celá
zakázka (jen podsložky, které uživatel smí číst) jako ZIP, streamovaný z Disku bez dočasného souboru.
"""
import os
import re
import time
import zipfile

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


ZAKAZANE_ZNAKY = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
MAX_HLOUBKA = 6                       # vlastní složky pod podsložkou
MAX_ZIP_SOUBORU = 3000
MAX_ZIP_VELIKOST = 8 * 1024 ** 3      # 8 GB


def nazev_slozky(t):
    """Kontrola názvu nové složky – zakázané znaky se nenahrazují tiše, uživatel je musí opravit."""
    t = re.sub(r"\s+", " ", str(t or "")).strip(" .")         # tečky na konci Windows ani Disk nechtějí
    if not t:
        raise HTTPException(status_code=400, detail="Zadejte název složky.")
    if len(t) > 100:
        raise HTTPException(status_code=400, detail="Název složky může mít nejvýš 100 znaků.")
    if ZAKAZANE_ZNAKY.search(t):
        raise HTTPException(status_code=400, detail='Název složky nesmí obsahovat znaky \\ / : * ? " < > | ani být jen tečky.')
    return t


def cil_slozky(conn, u, p, cil, akce="zapis"):
    """Ověří složku na Disku (podsložka případu nebo složka pod ní) a právo k ní. → (klíč podsložky, cesta pod ní)"""
    d = p["disk"] or {}
    k = podslozka_souboru(d, cil, je_slozka=True)
    if not k or not muze(u, p, k, akce):
        raise HTTPException(status_code=403, detail="Do této složky nemáte právo nahrávat." if akce == "zapis"
                            else "K této složce nemáte přístup.")
    return k, cesta_pod(d, k, cil)


def cesta_pod(d, k, cil):
    """„Varianta B / Revize 1“ – cesta složky pod podsložkou (prázdná, je-li to podsložka sama)."""
    casti, x = [], cil
    while x and x != d.get(k) and len(casti) < 10:
        m = disk.metadata(x)
        casti.insert(0, m.get("name") or "")
        x = (m.get("parents") or [None])[0]
    return " / ".join(casti)


def nova_slozka(conn, u, p, rodic, nazev):
    """Založí složku v podsložce případu (nebo ve složce pod ní). → (id, klíč podsložky, cesta)"""
    nazev = nazev_slozky(nazev)
    k, cesta = cil_slozky(conn, u, p, rodic)
    if cesta.count(" / ") + (1 if cesta else 0) >= MAX_HLOUBKA:
        raise HTTPException(status_code=400, detail=f"Složky jdou vnořit nejvýš {MAX_HLOUBKA} úrovní pod podsložku.")
    byla = conn.execute("SELECT 1 FROM disk_slozka WHERE klic = %s",
                        (f"{rodic}/{disk.bezpecny_nazev(nazev)}",)).fetchone()
    fid = disk.slozka(nazev, rodic, conn)
    cela = (cesta + " / " if cesta else "") + nazev
    if not byla:                                         # při nahrávání více souborů se zapíše jen jednou
        from . import poptavky as pp
        pp.udalost(conn, p["id"], u["email"], "zmena", f"Založena složka {podslozky(conn)[k]} / {cela}")
        audit.zapis(conn, u["email"], "data", p["id"], "zalozeni", None, {"slozka": k, "nova_slozka": cela})
    return fid, k, cela


def strom(conn, u, p, k, hloubka=4, limit=300):
    """Složky pod podsložkou případu pro výběr při nahrávání: [(id, „Varianta B / Revize 1“)]."""
    if k not in disk.PODSLOZKY_OP or not muze(u, p, k, "zapis"):
        raise HTTPException(status_code=403, detail="Do této složky nemáte právo nahrávat.")
    koren = (p["disk"] or {}).get(k)
    if not koren:
        return []
    vysledek, fronta = [], [(koren, "", 0)]
    while fronta and len(vysledek) < limit:
        fid, cesta, uroven = fronta.pop(0)
        if uroven >= hloubka:
            continue
        for x in disk.seznam(fid):
            if x.get("mimeType") == disk.SLOZKA:
                c = (cesta + " / " if cesta else "") + x["name"]
                vysledek.append((x["id"], c))
                fronta.append((x["id"], c, uroven + 1))
    return sorted(vysledek, key=lambda x: x[1].lower())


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
    cil = str(f.get("cil") or "").strip()
    nova = str(f.get("nova") or "").strip()
    if k == "auto":
        if cil or nova:
            raise HTTPException(status_code=400, detail="Pro vlastní složku vyberte konkrétní podsložku (ne automaticky).")
        k = vychozi_slozka(u, p, nazev)
    if k not in disk.PODSLOZKY_OP or not muze(u, p, k, "zapis"):
        raise HTTPException(status_code=403, detail="Do této složky nemáte právo nahrávat.")
    slozky = disk_zapis.slozka_op(p["id"])
    if not slozky:
        raise HTTPException(status_code=500, detail="Složku zakázky na Google Disku se nepodařilo připravit.")
    p = pripad(conn, p["cislo"])                         # s id složek
    rodic, cesta = slozky[k], ""
    if cil:                                              # vybraná složka pod podsložkou
        kc, cesta = cil_slozky(conn, u, p, cil)
        if kc != k:
            raise HTTPException(status_code=400, detail="Vybraná složka nepatří do zvolené podsložky.")
        rodic = cil
    if nova:                                             # nová složka (find-or-create – další soubory ji najdou)
        rodic, _, cesta = nova_slozka(conn, u, p, rodic, nova)
    mime = str(f.get("mime") or "") or "application/octet-stream"
    adresa = disk.relace(rodic, nazev, mime, velikost)
    nid = conn.execute(
        "INSERT INTO nahravani (kdo, nazev, mime, velikost, poptavka_id, slozka, slozka_id, popis, relace) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (u["email"], nazev, mime, velikost, p["id"], k, rodic, str(f.get("popis") or "").strip()[:500], adresa)
    ).fetchone()["id"]
    return {"id": nid, "kus": KUS, "slozka": podslozky(conn)[k] + (f" / {cesta}" if cesta else ""), "cil": rodic}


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
    p = conn.execute("SELECT disk FROM poptavka WHERE id = %s", (n["poptavka_id"],)).fetchone()
    d = (p["disk"] if p else None) or {}
    if n["slozka_id"] and n["slozka_id"] != d.get(n["slozka"]):
        try:
            nazev_slozky += " / " + cesta_pod(d, n["slozka"], n["slozka_id"])
        except disk.ChybaDisku:
            pass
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
    """Soubor nebo vlastní složku (s obsahem) do koše Disku. Podsložky případu smazat nejde."""
    d = p["disk"] or {}
    k = podslozka_souboru(d, fid)
    if not k or not muze(u, p, k, "mazani"):
        raise HTTPException(status_code=403, detail="Tento soubor nemáte právo smazat.")
    m = disk.metadata(fid)
    je_slozka = m.get("mimeType") == disk.SLOZKA
    ids = [fid] + ([x[1] for x in _obsah(fid, "")] if je_slozka else [])
    disk.do_kose(fid)
    conn.execute("UPDATE priloha SET smazano = now(), smazal = %s WHERE disk_id = ANY(%s) AND smazano IS NULL",
                 (u["email"], ids))
    if je_slozka:                                        # zapamatovaná id složek – jinak by se nahrávalo do koše
        conn.execute("DELETE FROM disk_slozka WHERE id = ANY(%s)",
                     (ids + [x["id"] for x in _slozky_pod(fid)],))
    from . import poptavky as pp
    co = f"složka {m.get('name')} i s obsahem ({len(ids) - 1} souborů)" if je_slozka else f"soubor {m.get('name')}"
    pp.udalost(conn, p["id"], u["email"], "zmena", f"Smazán(a) {co} ({podslozky(conn)[k]}) – v koši Disku 30 dní")
    audit.zapis(conn, u["email"], "data", p["id"], "smazani", {"soubor": m.get("name"), "slozka": k,
                                                               "slozka_s_obsahem": je_slozka}, None)
    return k


def _slozky_pod(fid, hloubka=0):
    if hloubka > 10:
        return []
    v = []
    for x in disk.seznam(fid):
        if x.get("mimeType") == disk.SLOZKA:
            v += [x] + _slozky_pod(x["id"], hloubka + 1)
    return v


# --- hromadné stažení (ZIP) -----------------------------------------------------------------------------------

def _obsah(fid, cesta, hloubka=0):
    """Soubory ve složce a pod ní: [(cesta v ZIPu, id, velikost)]. Dokumenty Google (bez obsahu) se vynechají."""
    if hloubka > 10:
        return []
    v = []
    for x in disk.seznam(fid):
        c = f"{cesta}/{x['name']}" if cesta else x["name"]
        if x.get("mimeType") == disk.SLOZKA:
            v += _obsah(x["id"], c, hloubka + 1)
        elif not (x.get("mimeType") or "").startswith("application/vnd.google-apps."):
            v.append((c, x["id"], int(x.get("size") or 0)))
        if len(v) > MAX_ZIP_SOUBORU:
            break
    return v


def k_zipu(conn, u, p, slozka="", vybrane=()):
    """Co se zabalí: celá zakázka (podsložky ke čtení), celá složka nebo vybrané soubory/složky jedné složky.
    Kontroluje právo čtení ke každé podsložce. → (název ZIPu, [(cesta, id, velikost)])"""
    d = p["disk"] or {}
    if not d.get("op"):
        raise HTTPException(status_code=404, detail="Zakázka zatím nemá složku na Disku.")
    nazvy = podslozky(conn)
    zaklad = d.get("nazev") or f"{p['klient']} – {p['kod_op'] or p['cislo']}"
    polozky = []
    if vybrane:
        for fid in vybrane:
            m = disk.metadata(fid)
            k = podslozka_souboru(d, fid, je_slozka=False)
            if m.get("mimeType") == disk.SLOZKA and fid in [d.get(x) for x in nazvy]:
                k = next(x for x in nazvy if d.get(x) == fid)
            if not k or not muze(u, p, k, "cteni"):
                raise HTTPException(status_code=403, detail=f"K souboru {m.get('name')} nemáte přístup.")
            if m.get("mimeType") == disk.SLOZKA:
                polozky += _obsah(fid, m["name"])
            elif not (m.get("mimeType") or "").startswith("application/vnd.google-apps."):
                polozky.append((m["name"], fid, int(m.get("size") or 0)))
        nazev = f"{zaklad} – výběr"
    elif slozka:
        k, cesta = cil_slozky(conn, u, p, slozka, "cteni")
        polozky = _obsah(slozka, "")
        nazev = f"{zaklad} – {nazvy[k]}" + (f" – {cesta.split(' / ')[-1]}" if cesta else "")
    else:
        for k in nazvy:
            if d.get(k) and muze(u, p, k, "cteni"):
                polozky += _obsah(d[k], nazvy[k])
        nazev = zaklad
    if not polozky:
        raise HTTPException(status_code=404, detail="Ve výběru nejsou žádné soubory ke stažení.")
    if len(polozky) > MAX_ZIP_SOUBORU or sum(x[2] for x in polozky) > MAX_ZIP_VELIKOST:
        raise HTTPException(status_code=413, detail=f"Najednou jde stáhnout nejvýš {MAX_ZIP_SOUBORU} souborů a 8 GB – "
                                                    "vyberte menší část (jednotlivé složky).")
    # stejná jména v jedné cestě (Disk je dovoluje) → „název (2).pdf“
    videne, vysledek = {}, []
    for cesta, fid, vel in polozky:
        n = videne.get(cesta.lower(), 0)
        videne[cesta.lower()] = n + 1
        if n:
            koren, tecka, pripona = cesta.rpartition(".")
            cesta = f"{koren} ({n + 1}).{pripona}" if tecka and "/" not in pripona else f"{cesta} ({n + 1})"
        vysledek.append((cesta, fid, vel))
    return disk.bezpecny_nazev(nazev, 150) + ".zip", vysledek


class _Proud:
    """Výstup pro zipfile bez možnosti seek – ZIP se posílá klientovi průběžně (datové deskriptory)."""
    def __init__(self):
        self.kusy, self.pozice = [], 0

    def write(self, b):
        self.kusy.append(bytes(b))
        self.pozice += len(b)
        return len(b)

    def tell(self):
        return self.pozice

    def flush(self):
        pass

    def vydej(self):
        k, self.kusy = self.kusy, []
        return b"".join(k)


def zip_proud(polozky):
    """Generátor bajtů ZIPu: soubory se čtou z Disku po 1 MB a hned odcházejí (paměť ani /tmp nerostou).
    Bez komprese – výkresy, PDF i fotky jsou většinou už komprimované a CPU Cloud Run se šetří."""
    out = _Proud()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for cesta, fid, _ in polozky:
            info = zipfile.ZipInfo(cesta, date_time=time.localtime()[:6])
            with z.open(info, "w", force_zip64=True) as w:
                for kus in disk.proud(fid):
                    w.write(kus)
                    if out.pozice and len(out.kusy) > 4:
                        yield out.vydej()
            yield out.vydej()
    yield out.vydej()
