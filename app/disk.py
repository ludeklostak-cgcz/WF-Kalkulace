"""Google Disk (sdílené disky) – úložiště souborů aplikace a složky obchodních případů (převzato ze Stavby-legal).

Účet aplikace (wfk-run@…) je členem obou sdílených disků jako Správce obsahu:
  000_CG_APLIKACE / Wood-Forte / Firmy / <firma (IČO)> / soubory    – dokumenty firem, reklamace bez zakázky
  007_WOOD_FORTE / <001_Carport … 008_Stěny> / <Klient – OWF-26-0001> / 01 … 06 podsložky
Složka obchodního případu vzniká s poptávkou (název „Klient – P-26-0001“) a po přidělení kódu OP se přejmenuje na
„Klient – OWF-26-0001“. Cesty a id složek i souborů se ukládají do databáze (disk_slozka, *_disk_id).
Disk funguje jen na Cloud Run (K_SERVICE) nebo s DISK_ZAPNUTO=1 (DISK_VYPNUTO=1 ho vypne) a zapíná se přepínačem
ve Správa → Google Disk – až má účet aplikace práva na oba sdílené disky a test projde.
"""
import json
import logging
import os
import re
import threading

API = "https://www.googleapis.com/drive/v3/"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
SLOZKA = "application/vnd.google-apps.folder"
VYCHOZI = {"aplikace_disk": "0AEkMScTkD91QUk9PVA",        # sdílený disk 000_CG_APLIKACE
           "aplikace_slozka": "Wood-Forte",
           "zakazky_disk": "0ACzK3doOh1ZOUk9PVA"}          # sdílený disk 007_WOOD_FORTE
# výrobek poptávky → složka na disku 007_WOOD_FORTE (připravil Luděk 13. 12. 2026)
PRODUKTY = {"carport": "001_Carport", "pergola": "002_Pergola", "krov": "003_Krov", "schodiste": "004_Schodiště",
            "postele": "005_Postele", "dvere": "006_Dveře", "stoly": "007_Stoly_Lavice", "akustika": "008_Stěny"}
OSTATNI = "009_Ostatní"
# podsložky obchodního případu (názvy jdou změnit ve Správa → Google Disk)
PODSLOZKY_OP = {"podklady": "01 Poptávka a podklady klienta", "projekt": "02 Projektová dokumentace",
                "nabidka": "03 Nabídky a kalkulace", "smlouvy": "04 Smlouvy a protokoly",
                "montaz": "05 Výroba a montáž", "servis": "06 Reklamace a servis", "zamereni": "07 Data ze zaměření"}
POPIS_PODSLOZEK = {"podklady": "přílohy poptávky – fotky, zaměření, e-maily, ostatní",
                   "projekt": "výkresy, projektová dokumentace, statika",
                   "nabidka": "PDF nabídky při schválení kalkulace, odeslané nabídky",
                   "smlouvy": "podepsané smlouvy, předávací protokoly a dodací listy (PDF, fotky)",
                   "montaz": "fotky z montáže (i od čety z portálu)",
                   "servis": "fotky k reklamacím a servisním zásahům zakázky",
                   "zamereni": "data a fotky ze zaměření (technik)"}
# druh přílohy poptávky → podsložka
DRUH_SLOZKA = {"vykres": "projekt", "statika": "projekt", "nabidka": "nabidka", "smlouva": "smlouvy", "zamereni": "zamereni"}
KUS = 8 * 1024 * 1024                                     # resumable upload po 8 MB (násobek 256 KB)
log = logging.getLogger(__name__)
_SEZENI = {}
SYNCHRONNE = False                                        # testy: nahrání proběhne hned (ne ve vlákně)


class ChybaDisku(Exception):
    pass


_STAV = {"cas": 0.0, "zapnuto": False}


def prostredi():
    """Běží aplikace tam, kde Disk může fungovat (Cloud Run nebo DISK_ZAPNUTO=1)?"""
    return bool(os.environ.get("K_SERVICE") or os.environ.get("DISK_ZAPNUTO") == "1") and os.environ.get("DISK_VYPNUTO") != "1"


def zapnuto():
    """Ukládá se na Disk? Prostředí + přepínač ve Správa → Google Disk (zapíná se po nastavení práv a testu)."""
    if not prostredi():
        return False
    import time
    if time.monotonic() - _STAV["cas"] > 30:
        _STAV["zapnuto"] = bool(nastaveni().get("zapnuto"))
        _STAV["cas"] = time.monotonic()
    return _STAV["zapnuto"]


def vymaz_cache():
    _STAV["cas"] = 0.0


def nastaveni(conn=None):
    """Nastavení disků a podsložek (Správa → Google Disk) doplněné výchozími hodnotami."""
    from . import db
    try:
        if conn is None:
            with db.spojeni() as c:
                r = c.execute("SELECT hodnota FROM nastaveni WHERE klic = 'disk'").fetchone()
        else:
            r = conn.execute("SELECT hodnota FROM nastaveni WHERE klic = 'disk'").fetchone()
    except Exception:                                    # noqa: BLE001
        r = None
    h = (r or {}).get("hodnota") or {}
    v = {**VYCHOZI, **{k: h[k] for k in VYCHOZI if h.get(k)}}
    v["zapnuto"] = bool(h.get("zapnuto"))
    v["podslozky"] = {**PODSLOZKY_OP, **{k: n for k, n in (h.get("podslozky") or {}).items() if k in PODSLOZKY_OP and n}}
    return v


def _s():
    if "s" not in _SEZENI:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        cred, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
        _SEZENI["s"] = AuthorizedSession(cred)
    return _SEZENI["s"]


def _dotaz(metoda, url, **kw):
    params = {"supportsAllDrives": "true", **(kw.pop("params", None) or {})}
    r = _s().request(metoda, url, params=params, timeout=kw.pop("timeout", 60), **kw)
    if r.status_code >= 400:
        try:
            zprava = r.json().get("error", {}).get("message")
        except ValueError:
            zprava = r.text[:200]
        raise ChybaDisku(f"Google Disk {r.status_code}: {zprava}")
    return r


def _esc(t):
    return str(t).replace("\\", "\\\\").replace("'", "\\'")


def bezpecny_nazev(t, n=120):
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", str(t or "")).strip(" .")
    return t[:n] or "bez názvu"


def slozka(nazev, rodic, conn=None):
    """Id podsložky (najde, jinak založí). Výsledek se pamatuje v tabulce disk_slozka."""
    from . import db
    nazev = bezpecny_nazev(nazev)
    klic = f"{rodic}/{nazev}"

    def z_db(c):
        r = c.execute("SELECT id FROM disk_slozka WHERE klic = %s", (klic,)).fetchone()
        return r["id"] if r else None

    def do_db(c, fid):
        c.execute("INSERT INTO disk_slozka (klic, id) VALUES (%s, %s) ON CONFLICT (klic) DO UPDATE SET id = EXCLUDED.id",
                  (klic, fid))
    if conn is not None:
        fid = z_db(conn)
    else:
        with db.spojeni() as c:
            fid = z_db(c)
    if fid:
        return fid
    q = f"name = '{_esc(nazev)}' and '{rodic}' in parents and mimeType = '{SLOZKA}' and trashed = false"
    nalez = _dotaz("GET", API + "files", params={"q": q, "fields": "files(id)", "includeItemsFromAllDrives": "true",
                                                 "corpora": "allDrives", "pageSize": 5}).json().get("files") or []
    if nalez:
        fid = nalez[0]["id"]
    else:
        fid = _dotaz("POST", API + "files", params={"fields": "id"},
                     json={"name": nazev, "mimeType": SLOZKA, "parents": [rodic]}).json()["id"]
    if conn is not None:
        do_db(conn, fid)
    else:
        with db.spojeni() as c:
            do_db(c, fid)
    return fid


def cesta(koren, *casti, conn=None):
    fid = koren
    for c in casti:
        fid = slozka(c, fid, conn)
    return fid


def prejmenuj(file_id, nazev):
    _dotaz("PATCH", API + f"files/{file_id}", params={"fields": "id"}, json={"name": bezpecny_nazev(nazev)})


def nahraj(rodic, nazev, obsah, mime="application/octet-stream"):
    """Soubor do složky → {id, webViewLink}. Malé najednou, velké po kusech (resumable)."""
    meta = {"name": bezpecny_nazev(nazev, 200), "parents": [rodic]}
    mime = mime or "application/octet-stream"
    if len(obsah) <= 5 * 1024 * 1024:
        hranice = "woodforte-hranice"
        telo = (f"--{hranice}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
                f"--{hranice}\r\nContent-Type: {mime}\r\n\r\n").encode() + obsah + f"\r\n--{hranice}--".encode()
        return _dotaz("POST", UPLOAD, params={"uploadType": "multipart", "fields": "id,webViewLink"}, data=telo,
                      headers={"Content-Type": f"multipart/related; boundary={hranice}"}, timeout=120).json()
    sezeni = _dotaz("POST", UPLOAD, params={"uploadType": "resumable", "fields": "id,webViewLink"}, json=meta,
                    headers={"X-Upload-Content-Type": mime}).headers["Location"]
    vysledek = None
    for poz in range(0, len(obsah), KUS):
        dil = obsah[poz:poz + KUS]
        r = _s().put(sezeni, data=dil, headers={"Content-Range": f"bytes {poz}-{poz + len(dil) - 1}/{len(obsah)}"},
                     timeout=300)
        if r.status_code in (200, 201):
            vysledek = r.json()
        elif r.status_code != 308:
            raise ChybaDisku(f"Google Disk {r.status_code} při nahrávání: {r.text[:200]}")
    return vysledek


def relace(rodic, nazev, mime, velikost):
    """Zahájí nahrávání po kusech (resumable) – vrací adresu relace; kusy posílá aplikace (kus())."""
    return _dotaz("POST", UPLOAD, params={"uploadType": "resumable", "fields": "id,md5Checksum,size"},
                  json={"name": bezpecny_nazev(nazev, 200), "parents": [rodic]},
                  headers={"X-Upload-Content-Type": mime or "application/octet-stream",
                           "X-Upload-Content-Length": str(int(velikost))}).headers["Location"]


def kus(adresa, data, od, celkem):
    """Pošle kus souboru do relace. Vrací metadata souboru po posledním kusu, jinak None."""
    konec = od + len(data) - 1
    r = _s().put(adresa, data=data, headers={"Content-Range": f"bytes {od}-{konec}/{celkem}"}, timeout=300)
    if r.status_code in (200, 201):
        return r.json()
    if r.status_code == 308:
        return None
    raise ChybaDisku(f"Google Disk {r.status_code} při nahrávání: {r.text[:200]}")


def seznam(slozka_id):
    """Obsah složky: [{id, name, mimeType, size, modifiedTime}] – složky první."""
    v, token = [], None
    while True:
        params = {"q": f"'{slozka_id}' in parents and trashed = false", "includeItemsFromAllDrives": "true",
                  "corpora": "allDrives", "pageSize": 200, "orderBy": "folder,name",
                  "fields": "nextPageToken,files(id,name,mimeType,size,modifiedTime)"}
        if token:
            params["pageToken"] = token
        d = _dotaz("GET", API + "files", params=params).json()
        v += d.get("files") or []
        token = d.get("nextPageToken")
        if not token:
            return v


def metadata(file_id):
    return _dotaz("GET", API + f"files/{file_id}", params={"fields": "id,name,mimeType,size,parents,modifiedTime"}).json()


def proud(file_id, velikost_kusu=1024 * 1024):
    """Obsah souboru po kusech (velké soubory – odpověď aplikace se streamuje)."""
    r = _s().request("GET", API + f"files/{file_id}", params={"alt": "media", "supportsAllDrives": "true"},
                     stream=True, timeout=300)
    if r.status_code >= 400:
        raise ChybaDisku(f"Google Disk {r.status_code}")
    yield from r.iter_content(velikost_kusu)


def do_kose(file_id):
    """Soubor do koše sdíleného disku (obnovit ho jde 30 dní v Disku)."""
    _dotaz("PATCH", API + f"files/{file_id}", params={"fields": "id"}, json={"trashed": True})


def stahni(file_id):
    return _dotaz("GET", API + f"files/{file_id}", params={"alt": "media"}, timeout=300).content


def odkaz(file_id):
    return f"https://drive.google.com/file/d/{file_id}/view"


def odkaz_slozky(file_id):
    return f"https://drive.google.com/drive/folders/{file_id}"


def ucet():
    """E-mail účtu, pod kterým aplikace na Disk přistupuje (pro nastavení práv na sdílených discích)."""
    try:
        import requests
        r = requests.get("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email",
                         headers={"Metadata-Flavor": "Google"}, timeout=2)
        if r.ok:
            return r.text.strip()
    except Exception:                                    # noqa: BLE001
        pass
    try:
        import google.auth
        cred, projekt = google.auth.default()
        return getattr(cred, "service_account_email", None) or (f"wfk-run@{projekt}.iam.gserviceaccount.com" if projekt else None)
    except Exception:                                    # noqa: BLE001
        return None


def na_pozadi(funkce, *args, conn=None):
    """Nahrání na Disk ve vlákně (uživatel nečeká) – až po uložení transakce conn; chyba se jen zapíše do logu."""
    from . import db
    if not zapnuto():
        return
    if conn is not None:
        return db.po_commitu(conn, lambda: na_pozadi(funkce, *args))

    def beh():
        try:
            funkce(*args)
        except Exception:                                # noqa: BLE001
            log.exception("Google Disk: nahrání se nepovedlo")
    if SYNCHRONNE:
        beh()
    else:
        threading.Thread(target=beh, daemon=True).start()


def test():
    """Kontrola připojení pro Správu: názvy sdílených disků a složka aplikace."""
    n = nastaveni()
    v = {}
    for k in ("aplikace_disk", "zakazky_disk"):
        try:
            d = _dotaz("GET", API + f"drives/{n[k]}", params={"fields": "id,name"}).json()
            v[k] = f"OK – {d.get('name')}"
        except Exception as e:                           # noqa: BLE001
            v[k] = f"chyba – {e}"
    try:
        v["slozka"] = "OK – " + odkaz_slozky(cesta(n["aplikace_disk"], n["aplikace_slozka"]))
    except Exception as e:                               # noqa: BLE001
        v["slozka"] = f"chyba – {e}"
    return v
