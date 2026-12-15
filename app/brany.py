"""Brány pro odesílání: GoSMS (SMS) a Microsoft Graph (e-mail ze schránky Microsoft 365).

GoSMS (https://app.gosms.cz): OAuth2 client_credentials na /oauth/v2/token, odeslání POST /api/v1/messages
{message, recipients, channel}, detail GET /api/v1/messages/{id}, odpovědi GET /api/v1/messages/{id}/replies.
Proměnné: GOSMS_CLIENT_ID, GOSMS_CLIENT_SECRET (Secret Manager), GOSMS_KANAL (ID kanálu), volitelně GOSMS_API.

Graph: token client_credentials (GRAPH_TENANT, GRAPH_CLIENT_ID, GRAPH_SECRET), odeslání POST
/users/{schránka}/sendMail v MIME formátu (base64, Content-Type text/plain) – jen tak jdou přidat hlavičky
List-Unsubscribe a List-Unsubscribe-Post (JSON formát povolí jen hlavičky x-…). Schránka: MARKETING_SCHRANKA.
Bez nastavení brány se nic neodesílá (zpráva čeká ve frontě s chybou „brána není nastavená“).
"""
import base64
import datetime
import json
import os
import time
import urllib.parse
import urllib.request
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

_TOKENY = {}


class ChybaBrany(Exception):
    pass


def _http(metoda, url, data=None, hlavicky=None, timeout=20):
    req = urllib.request.Request(url, data=data, method=metoda, headers=hlavicky or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            telo = r.read()
            return r.status, (json.loads(telo) if telo and telo[:1] in (b"{", b"[") else telo)
    except urllib.error.HTTPError as e:
        telo = e.read()[:500].decode("utf-8", "replace")
        raise ChybaBrany(f"HTTP {e.code}: {telo}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise ChybaBrany(f"Spojení selhalo: {e}")


# --- GoSMS

def gosms_zapnuto():
    return bool(os.environ.get("GOSMS_CLIENT_ID") and os.environ.get("GOSMS_CLIENT_SECRET") and os.environ.get("GOSMS_KANAL"))


def _gosms_kanal():
    """ID kanálu GoSMS (číslo z GoSMS → Nastavení → Kanály, např. 410076)."""
    k = (os.environ.get("GOSMS_KANAL") or "").strip()
    if not k.isdigit():
        raise ChybaBrany(f"Proměnná GOSMS_KANAL musí být číslo kanálu z GoSMS (např. 410076), teď je v ní „{k[:12]}…“"
                         + (" – to vypadá jako Client ID." if "_" in k else "."))
    return int(k)


def _gosms_api():
    return os.environ.get("GOSMS_API", "https://app.gosms.cz").rstrip("/")


def _gosms_token():
    t = _TOKENY.get("gosms")
    if t and t[1] > time.time() + 60:
        return t[0]
    data = urllib.parse.urlencode({"client_id": os.environ["GOSMS_CLIENT_ID"],
                                   "client_secret": os.environ["GOSMS_CLIENT_SECRET"],
                                   "grant_type": "client_credentials"}).encode()
    _, r = _http("POST", _gosms_api() + "/oauth/v2/token", data,
                 {"Content-Type": "application/x-www-form-urlencoded"})
    if not isinstance(r, dict) or not r.get("access_token"):
        raise ChybaBrany("GoSMS nevrátila přístupový token – zkontrolujte Client ID a Client Secret (wfk-gosms-client-id, "
                         "wfk-gosms-secret).")
    _TOKENY["gosms"] = (r["access_token"], time.time() + int(r.get("expires_in", 3600)))
    return r["access_token"]


def _gosms(metoda, cesta, telo=None):
    data = json.dumps(telo).encode() if telo is not None else None
    hl = {"Authorization": f"Bearer {_gosms_token()}", "Accept": "application/json"}
    if data:
        hl["Content-Type"] = "application/json"
    return _http(metoda, _gosms_api() + cesta, data, hl)[1]


def sms_odesli(telefon, text):
    """Odešle SMS; vrací ID zprávy v GoSMS. Chyba = ChybaBrany."""
    if not gosms_zapnuto():
        raise ChybaBrany("SMS brána GoSMS není nastavená.")
    r = _gosms("POST", "/api/v1/messages", {"message": text, "recipients": [telefon], "channel": _gosms_kanal()})
    if not isinstance(r, dict):
        raise ChybaBrany(f"GoSMS vrátila nečekanou odpověď: {str(r)[:200]}")
    prijemci = r.get("recipients") or {}
    if prijemci.get("invalid") or (prijemci.get("notSent") and not prijemci.get("sent")):
        raise ChybaBrany(f"GoSMS zprávu neodeslala (neplatné číslo {telefon}).")
    odkaz = r.get("link") or ""
    return odkaz.rstrip("/").split("/")[-1] or str(r.get("id") or "")


def sms_detail(gosms_id):
    """(doručeno?, odpovědi: [(telefon, text)])"""
    r = _gosms("GET", f"/api/v1/messages/{gosms_id}")
    dorucena = bool((r.get("delivery") or {}).get("isDelivered"))
    odpovedi = []
    if (r.get("reply") or {}).get("hasReplies"):
        rr = _gosms("GET", f"/api/v1/messages/{gosms_id}/replies")
        for p in ((rr.get("reply") or {}).get("recipients") or []):
            tel = p.get("recipient") or p.get("phoneNumber") or ""
            for z in (p.get("messages") or p.get("replies") or []):
                text = z.get("message") if isinstance(z, dict) else str(z)
                if text:
                    odpovedi.append((tel, text))
    return dorucena, odpovedi


# --- Microsoft Graph (e-mail)

def graph_zapnuto():
    return all(os.environ.get(k) for k in ("GRAPH_TENANT", "GRAPH_CLIENT_ID", "GRAPH_SECRET", "MARKETING_SCHRANKA"))


def schranka():
    return os.environ.get("MARKETING_SCHRANKA", "")


def _graph_token():
    t = _TOKENY.get("graph")
    if t and t[1] > time.time() + 60:
        return t[0]
    data = urllib.parse.urlencode({"client_id": os.environ["GRAPH_CLIENT_ID"], "client_secret": os.environ["GRAPH_SECRET"],
                                   "scope": "https://graph.microsoft.com/.default",
                                   "grant_type": "client_credentials"}).encode()
    _, r = _http("POST", f"https://login.microsoftonline.com/{os.environ['GRAPH_TENANT']}/oauth2/v2.0/token", data,
                 {"Content-Type": "application/x-www-form-urlencoded"})
    if not isinstance(r, dict) or not r.get("access_token"):
        raise ChybaBrany("Microsoft 365 nevrátil přístupový token – zkontrolujte wfk-graph-secret.")
    _TOKENY["graph"] = (r["access_token"], time.time() + int(r.get("expires_in", 3600)))
    return r["access_token"]


def graph(metoda, cesta, telo=None, prefer=None, timeout=40):
    """Volání Microsoft Graph za aplikaci (client credentials). cesta = /users/… nebo celá URL (@odata.nextLink).
    Chyba = ChybaBrany („HTTP 403: …“ apod.)."""
    if not graph_zapnuto():
        raise ChybaBrany("Microsoft 365 (Graph) není v aplikaci nastavený.")
    url = cesta if cesta.startswith("https://") else "https://graph.microsoft.com/v1.0" + cesta
    hl = {"Authorization": f"Bearer {_graph_token()}", "Accept": "application/json"}
    if prefer:
        hl["Prefer"] = prefer
    data = None
    if telo is not None:
        data = json.dumps(telo).encode()
        hl["Content-Type"] = "application/json"
    _, r = _http(metoda, url, data, hl, timeout)
    return r if isinstance(r, dict) else {}


def sestav_email(komu, predmet, html, text, odesilatel="WOOD FORTE", odhlaseni_url=None, odhlaseni_mailto=None,
                 hlavicky=None, prilohy=None, od=None, vlozene=None):
    """MIME zpráva (multipart/alternative: text + HTML) s hlavičkami pro hromadnou poštu.
    od = adresa odesílající schránky (výchozí společná MARKETING_SCHRANKA)."""
    z = EmailMessage()
    od = od or schranka() or "noreply@example.invalid"
    z["From"] = Address(odesilatel, addr_spec=od)
    z["To"] = komu
    z["Subject"] = predmet
    z["Date"] = format_datetime(datetime.datetime.now().astimezone())
    z["Message-ID"] = make_msgid(domain=od.split("@")[-1] if "@" in od else None)
    if odhlaseni_url:
        polozky = [f"<{odhlaseni_url}>"] + ([f"<mailto:{odhlaseni_mailto}>"] if odhlaseni_mailto else [])
        z["List-Unsubscribe"] = ", ".join(polozky)
        z["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        z["Precedence"] = "bulk"
    for k, v in (hlavicky or {}).items():
        z[k] = v
    # base64 + CRLF: quoted-printable s LF zalomením Exchange (Graph sendMail) dekóduje špatně – po měkkém
    # zalomení „=“ spolkne další znak („=ájem“, „NWF-2=-0002“), proto texty vždy v base64
    z.set_content(text or "", cte="base64")
    z.add_alternative(html, subtype="html", cte="base64")
    if vlozene:                                             # obrázky podpisu (cid:) → multipart/related u HTML
        h = z.get_body(("html",))
        for cid, data, mime in vlozene:
            hlavni, _, pod = (mime or "image/png").partition("/")
            h.add_related(data, maintype=hlavni, subtype=pod or "png", cid=f"<{cid}>", disposition="inline",
                          filename=cid.split("@")[0] + (".png" if pod == "png" else ".jpg"))
    for nazev, mime, data in prilohy or []:                 # (název, MIME, bajty) – např. PDF protokolu
        hlavni, _, pod = (mime or "application/octet-stream").partition("/")
        z.add_attachment(data, maintype=hlavni, subtype=pod or "octet-stream", filename=nazev)
    return z


def mime_bajty(zprava):
    """MIME zprávy s konci řádků CRLF (RFC 5322) – tak, jak je čte Exchange."""
    return zprava.as_bytes(policy=zprava.policy.clone(linesep="\r\n"))


def email_odesli(zprava, od=None):
    """Odešle MIME zprávu ze schránky přes Graph (202 = přijato k doručení). od = schránka (výchozí společná).
    Pozor: požadavek sendMail má limit 4 MB (MIME v base64) – větší zprávy posílá email_velky()."""
    if not graph_zapnuto():
        raise ChybaBrany("Odesílání e-mailů (Microsoft 365) není nastavené.")
    data = base64.b64encode(mime_bajty(zprava))
    stav, _ = _http("POST", f"https://graph.microsoft.com/v1.0/users/{urllib.parse.quote(od or schranka())}/sendMail",
                    data, {"Authorization": f"Bearer {_graph_token()}", "Content-Type": "text/plain"}, timeout=60)
    if stav not in (200, 202):
        raise ChybaBrany(f"Graph vrátil {stav}")


KUS_PRILOHY = 320 * 1024 * 10          # nahrávací relace Graph: násobky 320 KiB


def email_velky(od, komu, kopie, predmet, html, prilohy, odpovedet=None, vlozene=None):
    """Zpráva s přílohami nad limit sendMail: koncept → přílohy (velké přes nahrávací relaci) → odeslání.
    Vrací internetMessageId konceptu (stejný má odeslaná zpráva)."""
    if not graph_zapnuto():
        raise ChybaBrany("Odesílání e-mailů (Microsoft 365) není nastavené.")
    u = f"/users/{urllib.parse.quote(od)}/messages"
    adr = lambda seznam: [{"emailAddress": {"address": a}} for a in seznam]        # noqa: E731
    zprava = {"subject": predmet, "body": {"contentType": "HTML", "content": html},
              "toRecipients": adr(komu), "ccRecipients": adr(kopie or [])}
    if odpovedet:
        zprava["replyTo"] = adr([odpovedet])
    d = graph("POST", u, zprava)
    mid = d.get("id")
    if not mid:
        raise ChybaBrany("Microsoft 365 nevytvořil koncept zprávy.")
    for cid, data, mime in vlozene or []:                     # obrázky podpisu (cid:) jako vložené přílohy
        graph("POST", f"{u}/{mid}/attachments", {"@odata.type": "#microsoft.graph.fileAttachment",
                                                 "name": cid.split("@")[0], "contentType": mime, "isInline": True,
                                                 "contentId": cid, "contentBytes": base64.b64encode(data).decode()})
    for nazev, mime, data in prilohy or []:
        if len(data) < 3 * 1024 * 1024:
            graph("POST", f"{u}/{mid}/attachments", {"@odata.type": "#microsoft.graph.fileAttachment", "name": nazev,
                                                     "contentType": mime, "contentBytes": base64.b64encode(data).decode()},
                  timeout=120)
            continue
        rel = graph("POST", f"{u}/{mid}/attachments/createUploadSession",
                    {"AttachmentItem": {"attachmentType": "file", "name": nazev, "size": len(data), "contentType": mime}})
        if not rel.get("uploadUrl"):
            raise ChybaBrany("Microsoft 365 nevrátil adresu pro nahrání přílohy.")
        for zac in range(0, len(data), KUS_PRILOHY):
            kus = data[zac:zac + KUS_PRILOHY]
            _http("PUT", rel["uploadUrl"], kus, {"Content-Type": "application/octet-stream",
                                                 "Content-Range": f"bytes {zac}-{zac + len(kus) - 1}/{len(data)}"},
                  timeout=180)
    graph("POST", f"{u}/{mid}/send")
    return d.get("internetMessageId") or ""
