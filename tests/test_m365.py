"""Synchronizace pošty a kalendáře s Microsoft 365 – Graph napodobený v paměti."""
import datetime as dt
import re
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from app import aktivity, brany, db, m365
from test_poptavky import ROK, obchod, zaloz_zakaznika, zid_z  # noqa: F401  (fixture)

P = m365.PRAHA
TED = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FalesnyGraph:
    def __init__(self):
        self.posta = {}          # adresa → [zprávy]
        self.udalosti = {}       # adresa → {id: událost}
        self.zakazane = set()
        self.volani = []
        self.n = 0

    def zprava(self, schranka, od, komu, predmet, pred_min=60, telo="Text e-mailu", cc=()):
        self.n += 1
        self.posta.setdefault(schranka, []).append({
            "id": f"m{self.n}", "internetMessageId": f"<m{self.n}@test>", "conversationId": "c1", "subject": predmet,
            "bodyPreview": telo[:100], "body": {"content": telo}, "from": {"emailAddress": {"address": od, "name": od}},
            "toRecipients": [{"emailAddress": {"address": a}} for a in komu],
            "ccRecipients": [{"emailAddress": {"address": a}} for a in cc],
            "receivedDateTime": _iso(TED - dt.timedelta(minutes=pred_min)), "hasAttachments": False,
            "webLink": f"https://outlook.office.com/m{self.n}", "isDraft": False})

    def udalost(self, schranka, predmet, zacatek, ucastnici=(), ical=None):
        self.n += 1
        eid = f"e{self.n}"
        self.udalosti.setdefault(schranka, {})[eid] = {
            "id": eid, "iCalUId": ical or f"ical{self.n}", "subject": predmet, "isAllDay": False, "isCancelled": False,
            "start": {"dateTime": zacatek.astimezone(P).strftime("%Y-%m-%dT%H:%M:%S.0000000"), "timeZone": "Europe/Prague"},
            "end": {"dateTime": (zacatek + dt.timedelta(hours=1)).astimezone(P).strftime("%Y-%m-%dT%H:%M:%S.0000000"),
                    "timeZone": "Europe/Prague"},
            "location": {"displayName": "Showroom"}, "bodyPreview": "Popis", "sensitivity": "normal",
            "attendees": [{"emailAddress": {"address": a}} for a in ucastnici],
            "organizer": {"emailAddress": {"address": schranka}}, "lastModifiedDateTime": _iso(TED)}
        return eid

    def __call__(self, metoda, cesta, telo=None, prefer=None, timeout=40):
        self.volani.append((metoda, cesta))
        u = urlparse(cesta)
        m = re.match(r"/users/([^/]+)/(\w+)(?:/([^/?]+))?", unquote(u.path) if not cesta.startswith("https") else u.path)
        adresa, druh, eid = m.group(1), m.group(2), m.group(3)
        if adresa in self.zakazane:
            raise brany.ChybaBrany("HTTP 403: ErrorAccessDenied")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if druh == "messages":
            if q.get("$top") == "1" and "$filter" not in q:
                return {"value": []}
            od = re.search(r"ge (\S+)", unquote(q["$filter"])).group(1)
            return {"value": [x for x in self.posta.get(adresa, []) if x["receivedDateTime"] >= od]}
        if druh == "events":
            ud = self.udalosti.setdefault(adresa, {})
            if metoda == "GET":
                return {"value": []}
            if metoda == "POST":
                self.n += 1
                e = dict(telo, id=f"e{self.n}", iCalUId=f"ical{self.n}", lastModifiedDateTime=_iso(TED), isCancelled=False,
                         attendees=[], organizer={"emailAddress": {"address": adresa}}, bodyPreview="")
                ud[e["id"]] = e
                return e
            if eid not in ud:
                raise brany.ChybaBrany("HTTP 404: ErrorItemNotFound")
            if metoda == "PATCH":
                ud[eid].update(telo)
                return ud[eid]
            if metoda == "DELETE":
                del ud[eid]
                return {}
        if druh == "calendarView":
            return {"value": list(self.udalosti.get(adresa, {}).values())}
        raise AssertionError(cesta)


@pytest.fixture
def graph(monkeypatch):
    g = FalesnyGraph()
    monkeypatch.setattr(brany, "graph_zapnuto", lambda: True)
    monkeypatch.setattr(brany, "graph", g)
    return g


def test_schranky_posta_a_prirazeni(admin, obchod, graph):  # noqa: F811
    # schránky: uživatel (dvě domény) a společná; cizí doména nejde
    r = admin.post("/schranky/pridat", data={"adresa": "Petra@Wood-Forte.eu", "uzivatel": "petra@comfort-group.cz",
                                             "posta": "1", "kalendar": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "p%C5%99%C3%ADstup" in r.headers["location"]
    admin.post("/schranky/pridat", data={"adresa": "obchod@wood-forte.eu", "posta": "1"})
    assert admin.post("/schranky/pridat", data={"adresa": "x@gmail.com", "posta": "1"}).status_code == 400
    assert admin.post("/schranky/pridat", data={"adresa": "obchod@wood-forte.eu", "posta": "1"}).status_code == 409
    graph.zakazane.add("cizi@comfort-group.cz")
    admin.post("/schranky/pridat", data={"adresa": "cizi@comfort-group.cz", "posta": "1"})
    t = admin.get("/schranky").text
    assert "petra@wood-forte.eu" in t and "společná" in t and "nemá ke schránce přístup" in t
    assert "petra@wood-forte.eu" in admin.get("/uzivatele/detail?email=petra@comfort-group.cz").text

    # firma s e-mailem a poptávka
    zid = zid_z(zaloz_zakaznika(obchod))                                      # jan.kopecky@seznam.cz
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "krov", "zdroj": "email"})
    p1 = f"P-{ROK:02d}-0001"
    graph.zprava("petra@wood-forte.eu", "jan.kopecky@seznam.cz", ["petra@wood-forte.eu"], "Dotaz na krov")
    graph.zprava("petra@wood-forte.eu", "petra@wood-forte.eu", ["jan.kopecky@seznam.cz"], "Re: Dotaz na krov")
    graph.zprava("petra@wood-forte.eu", "kolega@comfort-group.cz", ["petra@wood-forte.eu"], "Oběd?")           # interní
    graph.zprava("petra@wood-forte.eu", "neznamy@example.com", ["petra@wood-forte.eu"], "Soukromé")          # neznámý
    graph.zprava("obchod@wood-forte.eu", "neznamy@example.com", ["obchod@wood-forte.eu"], f"Dotaz k {p1}")    # číslo
    # stejný e-mail ve dvou schránkách = jeden záznam
    graph.posta["obchod@wood-forte.eu"].append(dict(graph.posta["petra@wood-forte.eu"][0]))

    v = m365.synchronizuj()
    assert v["schranek"] == 3 and v["emailu"] == 3 and v["chyb"] == 1
    with db.spojeni() as conn:
        e = conn.execute("SELECT predmet, smer, firma_id, poptavka_id, prirazeno FROM email_zprava ORDER BY id").fetchall()
        pid = conn.execute("SELECT id FROM poptavka WHERE cislo = %s", (p1,)).fetchone()["id"]
        stav = {r["adresa"]: r["stav"] for r in conn.execute("SELECT adresa, stav FROM schranka")}
    assert [x["predmet"] for x in e] == ["Dotaz na krov", "Re: Dotaz na krov", f"Dotaz k {p1}"]
    assert [x["smer"] for x in e] == ["in", "out", "in"]
    assert all(x["firma_id"] == zid and x["poptavka_id"] == pid for x in e)
    assert e[2]["prirazeno"] == "cislo" and e[0]["prirazeno"] == "adresa"
    assert stav["cizi@comfort-group.cz"] == "chyba" and stav["petra@wood-forte.eu"] == "ok"
    # opakovaná synchronizace nic nezdvojí
    assert m365.synchronizuj()["emailu"] == 0
    # karta firmy, seznam, detail, ruční přiřazení
    assert "Dotaz na krov" in obchod.get(f"/firmy/{zid}?tab=komunikace").text
    assert "Re: Dotaz na krov" in obchod.get("/posta").text
    with db.spojeni() as conn:
        eid = conn.execute("SELECT id FROM email_zprava ORDER BY id LIMIT 1").fetchone()["id"]
    d = obchod.get(f"/posta/{eid}").text
    assert "Text e-mailu" in d and "Otevřít v Outlooku" in d and p1 in d
    obchod.post("/poptavky/nova", data={"zakaznik_id": zid, "produkt": "pergola", "zdroj": "telefon"})
    p2 = f"P-{ROK:02d}-0002"
    assert obchod.post(f"/posta/{eid}/priradit", data={"poptavka": p2}, follow_redirects=False).status_code == 303
    with db.spojeni() as conn:
        assert conn.execute("SELECT p.cislo FROM email_zprava e JOIN poptavka p ON p.id = e.poptavka_id WHERE e.id = %s",
                            (eid,)).fetchone()["cislo"] == p2
    # vypnutá pošta se nenačítá; odebrání schránky e-maily nechá
    with db.spojeni() as conn:
        sid = conn.execute("SELECT id FROM schranka WHERE adresa = 'obchod@wood-forte.eu'").fetchone()["id"]
    admin.post(f"/schranky/{sid}", data={"akce": "ulozit"})
    graph.zprava("obchod@wood-forte.eu", "jan.kopecky@seznam.cz", ["obchod@wood-forte.eu"], "Další")
    assert m365.synchronizuj()["emailu"] == 0
    admin.post(f"/schranky/{sid}", data={"akce": "odebrat"})
    with db.spojeni() as conn:
        assert conn.execute("SELECT count(*) AS n FROM email_zprava").fetchone()["n"] == 3
    # práva: správa schránek jen admin
    assert obchod.post("/schranky/pridat", data={"adresa": "a@wood-forte.eu"}).status_code == 403


def test_kalendar_obousmerne(admin, obchod, graph):  # noqa: F811
    admin.post("/schranky/pridat", data={"adresa": "petra@wood-forte.eu", "uzivatel": "petra@comfort-group.cz",
                                         "kalendar": "1"})
    admin.post("/schranky/pridat", data={"adresa": "admin@comfort-group.cz", "uzivatel": "admin@comfort-group.cz",
                                         "kalendar": "1"})
    zid = zid_z(zaloz_zakaznika(obchod))
    zitra = (dt.datetime.now(P) + dt.timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    # událost v aplikaci → Outlook
    obchod.post("/aktivity/nova", data={"druh": "udalost", "nazev": "Zaměření krovu", "zacatek": zitra.strftime("%Y-%m-%dT%H:%M"),
                                        "resitel": "petra@comfort-group.cz", "misto": "Děčín", "firma_id": str(zid)})
    obchod.post("/aktivity/nova", data={"druh": "ukol", "nazev": "Zavolat", "zacatek": zitra.strftime("%Y-%m-%dT%H:%M"),
                                        "resitel": "petra@comfort-group.cz"})                  # úkol se neposílá
    v = m365.synchronizuj()
    assert v["udalosti_do"] == 1
    ud = graph.udalosti["petra@wood-forte.eu"]
    assert len(ud) == 1
    e = next(iter(ud.values()))
    assert e["subject"] == "Zaměření krovu" and e["start"]["dateTime"].startswith(zitra.strftime("%Y-%m-%dT10:00"))
    assert e["location"]["displayName"] == "Děčín" and "/aktivity/" in e["body"]["content"]
    with db.spojeni() as conn:
        a = conn.execute("SELECT * FROM aktivita WHERE nazev = 'Zaměření krovu'").fetchone()
    assert a["outlook_id"] == e["id"]
    # druhý běh nic nepošle ani nezaloží
    v = m365.synchronizuj()
    assert v["udalosti_do"] == 0 and v["udalosti_z"] == 0
    # změna v aplikaci → PATCH
    with db.spojeni() as conn:
        aktivity.uprav(conn, "petra@comfort-group.cz", a["id"], {"misto": "Děčín, parc. 216/5"})
    assert m365.synchronizuj()["udalosti_do"] == 1 and e["location"]["displayName"] == "Děčín, parc. 216/5"
    # změna v Outlooku → aplikace (posun o hodinu)
    e["start"]["dateTime"] = zitra.replace(hour=11).strftime("%Y-%m-%dT%H:%M:%S.0000000")
    e["end"]["dateTime"] = zitra.replace(hour=12).strftime("%Y-%m-%dT%H:%M:%S.0000000")
    e["lastModifiedDateTime"] = _iso(TED + dt.timedelta(minutes=5))
    assert m365.synchronizuj()["udalosti_z"] == 1
    with db.spojeni() as conn:
        a2 = conn.execute("SELECT * FROM aktivita WHERE id = %s", (a["id"],)).fetchone()
    assert a2["zacatek"].astimezone(P).hour == 11 and a2["konec"].astimezone(P).hour == 12
    assert m365.synchronizuj()["udalosti_do"] == 0                              # změna z Outlooku se nevrací zpět
    # nová schůzka z Outlooku → událost v aplikaci, firma podle účastníka; stejná schůzka u dvou lidí = jedna
    graph.udalost("petra@wood-forte.eu", "Schůzka s Kopeckým", zitra.replace(hour=14), ["jan.kopecky@seznam.cz"], ical="X1")
    graph.udalost("admin@comfort-group.cz", "Schůzka s Kopeckým", zitra.replace(hour=14), ["jan.kopecky@seznam.cz"], ical="X1")
    m365.synchronizuj()
    with db.spojeni() as conn:
        s = conn.execute("SELECT * FROM aktivita WHERE nazev = 'Schůzka s Kopeckým'").fetchall()
    assert len(s) == 1 and s[0]["firma_id"] == zid and s[0]["vytvoril"] == "outlook"
    assert {s[0]["resitel"], *s[0]["ucastnici"]} == {"petra@comfort-group.cz", "admin@comfort-group.cz"}
    assert "Schůzka s Kopeckým" in obchod.get(f"/firmy/{zid}?tab=komunikace").text
    # smazaná v Outlooku → zrušená v aplikaci; zrušená v aplikaci → smazaná v Outlooku
    eid_sch = s[0]["outlook_id"]
    del graph.udalosti[next(k for k, x in graph.udalosti.items() if eid_sch in x)][eid_sch]
    m365.synchronizuj()
    with db.spojeni() as conn:
        assert conn.execute("SELECT stav FROM aktivita WHERE id = %s", (s[0]["id"],)).fetchone()["stav"] == "zruseno"
        aktivity.zmen_stav(conn, "petra@comfort-group.cz", a["id"], "zruseno")
    m365.synchronizuj()
    assert e["id"] not in graph.udalosti["petra@wood-forte.eu"]
