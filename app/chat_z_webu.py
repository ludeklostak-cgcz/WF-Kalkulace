"""Chat z webu (Luděk 11. 12. 2026): přepis rozhovoru s asistentem na webu WOOD FORTE se uloží ke klientovi
(karta firmy → Komunikace) a vznikne úkol „kontaktovat klienta“ pro řešitele poptávek (Petra Čejková) –
dřív to dělal Make v Raynetu. Volá Make: POST /api/chat/web (hlavička x-wfk-token) se stejnými poli jako webhook
chatu (jmeno, email, telefon, obec, popis, obor, prubeh, ticket, stranka, zdrojNavstevy, lokalita, zarizeni,
idKonverzace)."""
import datetime as dt
import html
import re
from zoneinfo import ZoneInfo

from . import aktivity, audit
from . import poptavky as pp

KDO = "chat-web"
PRAHA = ZoneInfo("Europe/Prague")
OBORY = {"Pergoly": "pergola", "Carporty": "carport", "Krovy": "krov", "Schodiště": "schodiste", "Dveře": "dvere",
         "Postele": "postele", "Stoly a lavice": "stoly", "Stěny a stropy": "akustika"}


def _t(d, k, n=500):
    return str(d.get(k) or "").strip()[:n]


def _klient(conn, jmeno, email, telefon, obec):
    """Klient podle e-mailu, jinak telefonu; nový jako osoba (Příjmení Jméno) se vztahem zákazník."""
    from . import firmy
    z = None
    if email:
        z = conn.execute("SELECT id FROM zakaznik WHERE email = %s AND smazano IS NULL ORDER BY id LIMIT 1",
                         (email,)).fetchone()
        if z is None:
            z = conn.execute("SELECT zakaznik_id AS id FROM kontakt WHERE email = %s ORDER BY id LIMIT 1", (email,)).fetchone()
    cisla = re.sub(r"\D", "", telefon)[-9:]
    if z is None and len(cisla) == 9:
        z = conn.execute("SELECT id FROM zakaznik WHERE right(regexp_replace(telefon, '\\D', '', 'g'), 9) = %s "
                         "AND smazano IS NULL ORDER BY id LIMIT 1", (cisla,)).fetchone()
    if z:
        return z["id"], False
    casti = jmeno.split()
    nazev = " ".join(casti[1:] + casti[:1]) if len(casti) > 1 else (jmeno or email or telefon or "Klient z chatu")
    fid = conn.execute("INSERT INTO zakaznik (typ, nazev, adresa, email, telefon, poznamka, vytvoril) VALUES "
                       "('osoba', %s, %s, %s, %s, 'založen z chatu na webu', %s) RETURNING id",
                       (nazev[:300], obec, email or None, telefon, KDO)).fetchone()["id"]
    firmy.pridej_vztah(conn, fid, "zakaznik")
    audit.zapis(conn, KDO, "zakaznik", fid, "zalozeni", None, {"nazev": nazev, "zdroj": "chat"})
    return fid, True


def resitel(conn):
    from . import nastaveni_firmy
    return (nastaveni_firmy.nacti(conn, "firma").get("resitel_poptavek") or "petra.cejkova@wood-forte.eu").strip()


def termin_zitra():
    d = dt.date.today() + dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time(9, 0), tzinfo=PRAHA)


def prijmi(conn, d, web="wf"):
    """Uloží chat, klienta a úkol. Opakovaný požadavek se stejným idKonverzace nic nezdvojí."""
    idk = _t(d, "idKonverzace", 200)
    if idk:
        stary = conn.execute("SELECT id, firma_id, aktivita_id FROM chat_web WHERE web = %s AND id_konverzace = %s",
                             (web, idk)).fetchone()
        if stary:
            return {"ok": True, "chat": stary["id"], "firma": stary["firma_id"], "ukol": stary["aktivita_id"], "nova": False}
    jmeno, email = _t(d, "jmeno", 200), _t(d, "email", 200).lower()
    email = email if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else ""
    telefon = re.sub(r"[\s/-]", "", _t(d, "telefon", 50))
    obec, obor, popis = _t(d, "obec", 200), _t(d, "obor", 100), _t(d, "popis", 4000)
    prubeh = str(d.get("prubeh") or "(rozhovor nebyl zaznamenán, klient vyplnil rovnou formulář)")[:20000]
    produkt = OBORY.get(obor)
    fid, novy = _klient(conn, jmeno, email, telefon, obec)
    ticket = _t(d, "ticket", 100)
    nazev_produktu = pp.PRODUKTY.get(produkt, "poptávka") if produkt else "poptávka"
    popis_ukolu = (
        "<p>Klient poslal poptávku přes chat na webu a zatím nezná technické parametry. Kontaktujte ho prosím, zjistěte "
        "potřebné informace (telefonát nebo schůzka s technikem) a podle potřeby založte poptávku.</p>"
        f"<p>Číslo dotazu (ticket): <strong>{html.escape(ticket or '–')}</strong>. Klient ho zná a v chatu podle něj "
        "asistent naváže.</p>"
        f"<p>Klient: {html.escape(jmeno)}, tel. {html.escape(telefon or 'neuveden')}, e-mail {html.escape(email or 'neuveden')}<br>"
        f"Obec stavby: {html.escape(obec or 'neuvedena')}<br>Produkt: {html.escape(nazev_produktu)}<br>"
        f"Co poptává: {html.escape(popis or '(nevyplněno)')}</p><p>Přepis chatu je na kartě klienta (Komunikace).</p>")
    aid = aktivity.zaloz(conn, KDO, {
        "druh": "ukol", "nazev": f"Chat na webu – kontaktovat klienta – {nazev_produktu} – {jmeno or email} {ticket}".strip(),
        "popis": popis_ukolu, "zacatek": termin_zitra(), "resitel": resitel(conn), "priorita": "vysoka", "firma_id": fid})
    cid = conn.execute(
        "INSERT INTO chat_web (web, ticket, firma_id, aktivita_id, jmeno, email, telefon, obec, obor, produkt, popis, "
        "prubeh, stranka, zdroj_navstevy, lokalita, zarizeni, id_konverzace) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (web, ticket, fid, aid, jmeno, email, telefon, obec, obor, produkt, popis, prubeh, _t(d, "stranka", 500),
         _t(d, "zdrojNavstevy", 300), _t(d, "lokalita", 200), _t(d, "zarizeni", 200), idk)).fetchone()["id"]
    audit.zapis(conn, KDO, "chat_web", cid, "zalozeni", None, {"firma": fid, "ticket": ticket, "ukol": aid})
    return {"ok": True, "chat": cid, "firma": fid, "novy_klient": novy, "ukol": aid, "nova": True,
            "produkt_nazev": nazev_produktu}


def k_firme(conn, fid):
    return conn.execute("SELECT * FROM chat_web WHERE firma_id = %s ORDER BY prijato DESC", (fid,)).fetchall()


def seznam(conn, q="", limit=300):
    arg, podm = [], ""
    if q:
        podm = " WHERE (c.jmeno ILIKE %s OR c.email ILIKE %s OR c.ticket ILIKE %s OR c.popis ILIKE %s OR z.nazev ILIKE %s)"
        arg = [f"%{q}%"] * 5
    return conn.execute("SELECT c.*, z.nazev AS firma_nazev, a.stav AS ukol_stav FROM chat_web c LEFT JOIN zakaznik z "
                        "ON z.id = c.firma_id LEFT JOIN aktivita a ON a.id = c.aktivita_id" + podm
                        + " ORDER BY c.prijato DESC LIMIT %s", (*arg, limit)).fetchall()


def chat(conn, cid):
    return conn.execute("SELECT c.*, z.nazev AS firma_nazev FROM chat_web c LEFT JOIN zakaznik z ON z.id = c.firma_id "
                        "WHERE c.id = %s", (cid,)).fetchone()
