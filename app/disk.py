"""Složky obchodních případů na sdíleném Disku (Google Drive API účtem služby aplikace).

Struktura jako dosud v Make: Obchodní případy / <rok> / <klient> / <kód OP – výrobek> / 01 Cenová nabídka,
02 Foto a podklady klienta, 03 Projektová data. Účet služby wfk-run musí být členem sdíleného disku (Správce obsahu).
Zapíná se proměnnou DISK_ZAPNUTO=1; kořen lze změnit proměnnou DISK_OP_SLOZKA.
"""
import json
import os
import uuid

KOREN = "1nmRL7Z9Rh1ac7Ed8GSCwd8hQv1tulmXK"        # sdílený disk MAKE / Obchodní případy
SLOZKA = "application/vnd.google-apps.folder"
PODSLOZKY = {"nabidka": "01 Cenová nabídka", "podklady": "02 Foto a podklady klienta", "projekt": "03 Projektová data"}
API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
_relace = None


def zapnuto():
    return os.environ.get("DISK_ZAPNUTO") == "1"


def koren():
    return os.environ.get("DISK_OP_SLOZKA") or KOREN


def _s():
    global _relace
    if _relace is None:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        cred, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
        _relace = AuthorizedSession(cred)
    return _relace


def _kontrola(r):
    if r.status_code >= 400:
        try:
            zprava = r.json().get("error", {}).get("message")
        except ValueError:
            zprava = r.text[:200]
        raise RuntimeError(f"Disk: {r.status_code} {zprava}")
    return r.json()


def _uvozovky(t):
    return t.replace("\\", "\\\\").replace("'", "\\'")


def slozka(nazev, rodic):
    """Najde podsložku podle názvu, nebo ji založí. Vrací id."""
    nazev = nazev.replace("/", "-").strip()[:200] or "bez názvu"
    q = f"name = '{_uvozovky(nazev)}' and '{rodic}' in parents and mimeType = '{SLOZKA}' and trashed = false"
    d = _kontrola(_s().get(API, params={"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                                       "includeItemsFromAllDrives": "true", "corpora": "allDrives", "pageSize": 1}))
    if d.get("files"):
        return d["files"][0]["id"]
    return _kontrola(_s().post(API, params={"supportsAllDrives": "true", "fields": "id"},
                               json={"name": nazev, "mimeType": SLOZKA, "parents": [rodic]}))["id"]


def slozky_op(klient, nazev_op, rok):
    rok_id = slozka(str(rok), koren())
    klient_id = slozka(klient, rok_id)
    op = slozka(nazev_op, klient_id)
    return {"op": op, **{k: slozka(n, op) for k, n in PODSLOZKY.items()}}


def url_slozky(fid):
    return f"https://drive.google.com/drive/folders/{fid}"


def nahraj(rodic, nazev, mime, obsah):
    """Nahraje soubor do složky (multipart). Vrací id souboru."""
    hranice = uuid.uuid4().hex
    meta = json.dumps({"name": nazev[:200], "parents": [rodic]}).encode()
    telo = (f"--{hranice}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode() + meta +
            f"\r\n--{hranice}\r\nContent-Type: {mime or 'application/octet-stream'}\r\n\r\n".encode() + obsah +
            f"\r\n--{hranice}--".encode())
    return _kontrola(_s().post(UPLOAD, params={"uploadType": "multipart", "supportsAllDrives": "true", "fields": "id"},
                               data=telo, headers={"Content-Type": f"multipart/related; boundary={hranice}"}))["id"]
