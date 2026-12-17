"""Odesílání e-mailů přímo z aplikace (Microsoft 365 / Graph) – jedno místo pro všechno, co se posílá ven.

Účely (UCELY): objednávka materiálu dodavateli (PDF), nabídka klientovi (PDF), smlouva k podpisu (PDF),
objednávka přepravy dopravci (PDF), poptávka přepravy jednomu dopravci a obecný e-mail z karty firmy, osoby,
poptávky, zakázky, dodavatele nebo čety. Každý účel: kontrola práv, předvyplnění (komu, předmět, text, přílohy),
vytvoření příloh na serveru (klient je nikdy neposílá) a akce po odeslání (stav, historie, uložení PDF).

Odesílatel: schránka přihlášeného uživatele (doména firmy z POVOLENE_DOMENY), když ji Microsoft 365 nepřijme
(např. uživatel bez schránky), společná schránka MARKETING_SCHRANKA se jménem uživatele a Reply-To na něj.
Zpráva se zapíše do e-mailů (tabulka email_zprava, směr out) s vazbou na firmu / osobu / poptávku / zakázku.
"""
import datetime as dt
import os
import re
from html import escape

from fastapi import HTTPException

from . import audit, brany

LIMIT_MIME = 3_000_000                     # sendMail má limit 4 MB po base64 – nad tím koncept + přílohy zvlášť
LIMIT_PRILOH = 25 * 1024 * 1024
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")

NAZVY = {"objednavka": "Objednávka dodavateli", "nabidka": "Nabídka klientovi", "smlouva": "Smlouva k podpisu",
         "preprava": "Objednávka přepravy", "preprava_poptavka": "Poptávka přepravy", "obecny": "Nový e-mail"}

TEXTY = {
    "cs": {
        "objednavka_predmet": "Objednávka {cislo} – {firma}",
        "objednavka_text": "Dobrý den,\n\nv příloze posíláme objednávku {cislo}{termin}. Prosíme o potvrzení objednávky "
                           "a termínu dodání.\n\nDěkujeme a jsme s pozdravem",
        "objednavka_termin": " s požadovaným termínem dodání {d}",
        "nabidka_predmet": "Cenová nabídka {cislo} – {produkt}",
        "nabidka_text": "Dobrý den,\n\nděkujeme za Váš zájem. V příloze posíláme cenovou nabídku {cislo} – {produkt}. "
                        "Pokud budete mít jakékoli dotazy nebo budete chtít nabídku upravit, rádi Vám pomůžeme.\n\n"
                        "S pozdravem",
        "smlouva_predmet": "{druh} {cislo} k podpisu",
        "smlouva_text": "Dobrý den,\n\nv příloze posíláme {druh_m} {cislo} k podpisu. Prosíme o kontrolu, podpis "
                        "a zaslání podepsané smlouvy zpět – stačí sken nebo fotografie.\n\nS pozdravem",
    },
    "sk": {
        "objednavka_predmet": "Objednávka {cislo} – {firma}",
        "objednavka_text": "Dobrý deň,\n\nv prílohe posielame objednávku {cislo}{termin}. Prosíme o potvrdenie "
                           "objednávky a termínu dodania.\n\nĎakujeme a s pozdravom",
        "objednavka_termin": " s požadovaným termínom dodania {d}",
        "nabidka_predmet": "Cenová ponuka {cislo} – {produkt}",
        "nabidka_text": "Dobrý deň,\n\nďakujeme za Váš záujem. V prílohe posielame cenovú ponuku {cislo} – {produkt}. "
                        "Ak budete mať akékoľvek otázky alebo budete chcieť ponuku upraviť, radi Vám pomôžeme.\n\n"
                        "S pozdravom",
        "smlouva_predmet": "{druh} {cislo} na podpis",
        "smlouva_text": "Dobrý deň,\n\nv prílohe posielame {druh_m} {cislo} na podpis. Prosíme o kontrolu, podpis "
                        "a zaslanie podpísanej zmluvy späť – stačí sken alebo fotografia.\n\nS pozdravom",
    },
}
DRUHY_SMLOUVY_SK = {"Smlouva o dílo": "Zmluva o dielo", "Kupní smlouva": "Kúpna zmluva",
                    "Rámcová smlouva o spolupráci": "Rámcová zmluva o spolupráci", "Dodatek ke smlouvě": "Dodatok k zmluve"}


# --- adresy a odesílatel

def adresy(text):
    """„a@b.cz; c@d.cz“ → ['a@b.cz', 'c@d.cz'] (malými písmeny, bez duplicit). Neplatná adresa = 400."""
    vysledek = []
    for a in re.split(r"[,;\s]+", text or ""):
        a = a.strip().strip("<>").lower()
        if not a:
            continue
        if not EMAIL_RE.match(a):
            raise HTTPException(status_code=400, detail=f"Neplatná e-mailová adresa: {a}")
        if a not in vysledek:
            vysledek.append(a)
    return vysledek


def _domeny():
    return {d.strip().lower() for d in (os.environ.get("POVOLENE_DOMENY") or "").split(",") if d.strip()}


def _uzivatel(conn, u):
    r = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS jmeno, telefon FROM uzivatel WHERE email = %s",
                     (u["email"],)).fetchone()
    return (r["jmeno"], r["telefon"] or "") if r else (u.get("jmeno") or u["email"], "")


def odesilatele(u):
    """[(schránka, vlastní)] v pořadí pokusů: vlastní schránka uživatele (doména firmy), pak společná."""
    seznam = []
    email = (u.get("email") or "").lower()
    if "@" in email and email.split("@")[-1] in _domeny():
        seznam.append((email, True))
    spolecna = (brany.schranka() or "").lower()
    if spolecna and spolecna not in [s for s, _ in seznam]:
        seznam.append((spolecna, False))
    return seznam


def hezky_telefon(t):
    """+420601539267 → +420 601 539 267 (CZ/SK); jiné tvary beze změny."""
    c = re.sub(r"[^\d+]", "", t or "")
    m = re.fullmatch(r"(\+42[01])?(\d{3})(\d{3})(\d{3})", c)
    return " ".join(x for x in m.groups() if x) if m else (t or "")


def podpis(conn, u):
    from . import nastaveni_firmy
    jmeno, telefon = _uzivatel(conn, u)
    f = nastaveni_firmy.nacti(conn, "firma") or {}
    radky = [jmeno, ", ".join(x for x in (hezky_telefon(telefon), u["email"]) if x), f.get("nazev") or "WOOD FORTE",
             f.get("web") or ""]
    return "\n".join(x for x in radky if x)


def _html(text):
    odstavce = [o for o in re.split(r"\n\s*\n", text.strip()) if o.strip()]
    return ("<div style=\"font-family:Segoe UI,Arial,sans-serif;font-size:14px;line-height:1.5;color:#1d2733\">"
            + "".join(f"<p>{_odkazy(str(escape(o))).replace(chr(10), '<br>')}</p>" for o in odstavce) + "</div>")


def _odkazy(t):
    """V už escapovaném textu udělá z adres webu a e-mailů odkazy."""
    t = re.sub(r"(?<![\w@/.])((?:https?://|www\.)[\w.-]+\.[a-z]{2,}(?:/[^\s<]*)?)",
               lambda m: f'<a href="{m.group(1) if m.group(1).startswith("http") else "https://" + m.group(1)}">'
                         f'{m.group(1)}</a>', t)
    return re.sub(r"(?<![\w.])([\w.+-]+@[\w-]+(?:\.[\w-]+)+)", r'<a href="mailto:\1">\1</a>', t)


def posli(conn, u, komu, predmet, text, prilohy=(), kopie=(), vazby=None):
    """Odešle e-mail (text + podpis uživatele + přílohy (název, MIME, bajty)) a zapíše ho do e-mailů.
    Vrací {od, message_id}. Chyba Microsoft 365 = HTTPException 502 se srozumitelným důvodem."""
    if not brany.graph_zapnuto():
        raise HTTPException(status_code=409, detail="Odesílání e-mailů (Microsoft 365) není v aplikaci nastavené – "
                                                    "obraťte se na správce.")
    komu, kopie = list(komu), [k for k in kopie if k not in komu]
    if not komu:
        raise HTTPException(status_code=400, detail="Vyplňte příjemce (Komu).")
    predmet = (predmet or "").strip()[:250]
    if not predmet:
        raise HTTPException(status_code=400, detail="Vyplňte předmět.")
    prilohy = list(prilohy)
    if sum(len(p[2]) for p in prilohy) > LIMIT_PRILOH:
        raise HTTPException(status_code=400, detail="Přílohy mají dohromady víc než 25 MB.")
    jmeno, _ = _uzivatel(conn, u)
    from . import podpis as podpis_html
    sig = podpis_html.do_emailu(conn, u["email"])          # HTML podpis z editoru (s logem / fotkou), jinak textový
    if sig:
        sig_html, sig_text, vlozene = sig
        telo = (text or "").strip() + "\n\n" + sig_text
        html = _html((text or "").strip()) + ('<div style="margin-top:10px;font-family:Segoe UI,Arial,sans-serif;'
                                               'font-size:14px;line-height:1.45;color:#1d2733">' + sig_html + "</div>")
    else:
        vlozene = []
        telo = (text or "").strip() + "\n\n" + podpis(conn, u)
        html = _html(telo)
    chyba = None
    for adresa, vlastni in odesilatele(u):
        odpovedet = None if vlastni else u["email"]
        nazev = jmeno if vlastni else f"{jmeno} – WOOD FORTE"
        try:
            if sum(len(p[2]) for p in prilohy) < LIMIT_MIME:
                hl = {"Cc": ", ".join(kopie)} if kopie else {}
                if odpovedet:
                    hl["Reply-To"] = odpovedet
                z = brany.sestav_email(", ".join(komu), predmet, html, telo, nazev, hlavicky=hl, prilohy=prilohy,
                                       od=adresa, vlozene=vlozene)
                brany.email_odesli(z, od=adresa)
                mid = z["Message-ID"]
            else:
                mid = brany.email_velky(adresa, komu, kopie, predmet, html, prilohy, odpovedet, vlozene=vlozene)
            break
        except brany.ChybaBrany as e:
            chyba = e
            if vlastni:                                  # schránka uživatele nejde → zkusí se společná
                continue
            raise HTTPException(status_code=502, detail=f"E-mail se nepodařilo odeslat: {e}")
    else:
        raise HTTPException(status_code=502, detail=f"E-mail se nepodařilo odeslat: {chyba or 'není schránka'}")
    v = vazby or {}
    sid = conn.execute("SELECT id FROM schranka WHERE adresa = %s", (adresa,)).fetchone()
    conn.execute(
        "INSERT INTO email_zprava (schranka_id, graph_id, internet_message_id, smer, od, od_jmeno, komu, kopie, predmet, "
        "nahled, telo, prilohy, kdy, firma_id, osoba_id, poptavka_id, zakazka_id, prirazeno) "
        "VALUES (%s, '', %s, 'out', %s, %s, %s, %s, %s, %s, %s, %s, now(), %s, %s, %s, %s, 'aplikace') "
        "ON CONFLICT (internet_message_id) DO NOTHING",
        (sid["id"] if sid else None, mid or f"<aplikace-{dt.datetime.now().timestamp()}@wfk>", adresa, nazev, komu,
         kopie, predmet, telo[:500], telo[:100000], bool(prilohy), v.get("firma_id"), v.get("osoba_id"),
         v.get("poptavka_id"), v.get("zakazka_id")))
    audit.zapis(conn, u["email"], "email", ", ".join(komu)[:120], "odeslani", None,
                {"predmet": predmet, "od": adresa, "prilohy": [p[0] for p in prilohy]})
    return {"od": adresa, "message_id": mid}


# --- účely

def _firma_adresy(conn, firma_id):
    """Návrhy příjemců z firmy: obecný e-mail firmy a e-maily kontaktních osob."""
    if not firma_id:
        return []
    vysledek = []
    z = conn.execute("SELECT nazev, email FROM zakaznik WHERE id = %s", (firma_id,)).fetchone()
    if z and z["email"]:
        vysledek.append((z["email"], f"{z['nazev']} (firma)"))
    for k in conn.execute("SELECT k.email, coalesce(nullif(o.jmeno, ''), k.jmeno) AS jmeno, k.funkce FROM kontakt k "
                          "LEFT JOIN osoba o ON o.id = k.osoba_id WHERE k.zakaznik_id = %s AND k.email IS NOT NULL "
                          "AND k.email <> '' ORDER BY k.hlavni DESC, k.id", (firma_id,)):
        if k["email"] not in [a for a, _ in vysledek]:
            vysledek.append((k["email"], k["jmeno"] + (f" – {k['funkce']}" if k["funkce"] else "")))
    return vysledek


def _d(d):
    return f"{d.day}. {d.month}. {d.year}" if d else ""


def _jazyk(j, u):
    return j if j in TEXTY else (u.get("jazyk") if u.get("jazyk") in TEXTY else "cs")


def priprav(conn, u, ucel, p, jazyk=""):
    """Předvyplnění okna Odeslat e-mailem + kontrola práv. p = parametry z adresy (id, firma, osoba…).
    Vrací dict: nadpis, zpet, komu, kopie, predmet, text, prilohy (názvy), vazby, adresy, jazyky, jazyk."""
    from . import prava
    j = _jazyk(jazyk, u)
    t = TEXTY[j]
    n = {"ucel": ucel, "kopie": "", "prilohy": [], "vazby": {}, "adresy": [], "jazyky": False, "jazyk": j}
    if ucel == "objednavka":
        from . import nakup as nk
        from .nakup_web import _over_objednavku
        prava.over(u, "nakup", "uprava")
        o = _over_objednavku(conn, u, p.get("id") or "", "uprava")
        if o["stav"] in ("zrusena", "prijata"):
            raise HTTPException(status_code=409, detail="Zrušenou nebo přijatou objednávku už nejde posílat.")
        if not nk.polozky(conn, o["id"]):
            raise HTTPException(status_code=400, detail="Objednávka nemá žádné položky.")
        d = conn.execute("SELECT firma_id FROM dodavatel WHERE id = %s", (o["dodavatel_id"],)).fetchone()
        from . import nastaveni_firmy
        firma = (nastaveni_firmy.nacti(conn, "firma") or {}).get("nazev") or "WOOD FORTE"
        termin = t["objednavka_termin"].format(d=_d(o["pozadovany_termin"])) if o["pozadovany_termin"] else ""
        n.update(nadpis=f"Odeslat objednávku {o['cislo']} dodavateli {o['dodavatel_nazev']}",
                 zpet=f"/nakup/objednavky/{o['cislo']}", komu=o["dodavatel_email"] or "",
                 predmet=t["objednavka_predmet"].format(cislo=o["cislo"], firma=firma),
                 text=t["objednavka_text"].format(cislo=o["cislo"], termin=termin),
                 prilohy=[f"Objednavka {o['cislo']}.pdf"], vazby={"firma_id": d["firma_id"] if d else None},
                 adresy=([(o["dodavatel_email"], "e-mail pro objednávky")] if o["dodavatel_email"] else [])
                 + _firma_adresy(conn, d["firma_id"] if d else None), jazyky=True,
                 poznamka="Objednávka v návrhu se po odeslání označí jako odeslaná." if o["stav"] == "navrh" else "")
        return n
    if ucel == "nabidka":
        from . import kalkulace as kk
        from . import nabidky as nb
        from . import poptavky as pp
        from .kalkulace_web import _over_kalkulaci
        cislo, verze = (p.get("id") or "").rsplit("/", 1) if "/" in (p.get("id") or "") else (p.get("id") or "", "0")
        if not prava.zvlastni(u, "odeslani_nabidky"):
            raise HTTPException(status_code=403, detail="Nemáte právo odesílat nabídky klientům.")
        _over_kalkulaci(u, cislo)
        pop = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, pop, int(verze) if str(verze).isdigit() else 0)
        if k["stav"] not in ("schvaleno", "odeslano", "prijato"):
            raise HTTPException(status_code=409, detail="Klientovi lze poslat jen schválenou kalkulaci.")
        w = nb.posledni_k_verzi(conn, k["id"])
        j = _jazyk(jazyk or (w["jazyk"] if w and w.get("jazyk") else ""), u)
        t = TEXTY[j]
        kontakt = conn.execute("SELECT email FROM kontakt WHERE id = %s", (pop["kontakt_id"],)).fetchone() \
            if pop["kontakt_id"] else None
        z = pp.zakaznik(conn, pop["zakaznik_id"])
        cislo_nab = w["cislo"] if w else (pop["kod_op"] or pop["cislo"]) + f"-V{k['verze']}"
        produkt = pp.PRODUKTY.get(pop["produkt"], pop["produkt"])
        if j == "sk":
            from . import preklady
            produkt = preklady.t(produkt, "sk")
        n.update(nadpis=f"Poslat nabídku {cislo_nab} klientovi {z['nazev']}",
                 zpet=f"/nabidky/{w['cislo']}" if w else f"/poptavky/{cislo}/kalkulace/{k['verze']}", jazyk=j,
                 komu=(kontakt["email"] if kontakt and kontakt["email"] else z["email"]) or "",
                 predmet=t["nabidka_predmet"].format(cislo=cislo_nab, produkt=produkt),
                 text=t["nabidka_text"].format(cislo=cislo_nab, produkt=produkt),
                 prilohy=[(nb.soubor(w, "pdf") if w else f"Nabidka {cislo_nab}.pdf")],
                 vazby={"firma_id": z["id"], "poptavka_id": pop["id"]}, adresy=_firma_adresy(conn, z["id"]),
                 poznamka=("Nabídka se po odeslání označí jako odeslaná klientovi a PDF se uloží k přílohám poptávky."
                           if k["stav"] == "schvaleno" else ""))
        return n
    if ucel == "smlouva":
        from . import smlouvy as sm
        prava.over(u, "smlouvy", "uprava")
        s = sm.detail(conn, p.get("id") or "")
        if not s:
            raise HTTPException(status_code=404, detail="Smlouva nenalezena.")
        if s["stav"] not in ("koncept", "odeslana"):
            raise HTTPException(status_code=409, detail="Podepsanou nebo zrušenou smlouvu už nejde posílat k podpisu.")
        j = _jazyk(s.get("jazyk") or "", u)
        t = TEXTY[j]
        from . import smlouvy_knihovna as kn
        druh = kn.DRUHY.get(s["druh"], "Smlouva")
        if j == "sk":
            druh = DRUHY_SMLOUVY_SK.get(druh, druh)
        r = conn.execute("SELECT coalesce(nullif(k.email, ''), zk.email) AS email FROM smlouva s "
                         "JOIN zakaznik zk ON zk.id = s.zakaznik_id LEFT JOIN zakazka z ON z.id = s.zakazka_id "
                         "LEFT JOIN poptavka pp ON pp.id = z.poptavka_id LEFT JOIN kontakt k ON k.id = pp.kontakt_id "
                         "WHERE s.id = %s", (s["id"],)).fetchone()
        n.update(nadpis=f"Poslat smlouvu {s['cislo']} k podpisu – {s['zakaznik']}", zpet=f"/smlouvy/{s['cislo']}",
                 komu=(r["email"] if r else "") or "", jazyk=j,
                 predmet=t["smlouva_predmet"].format(druh=druh, cislo=s["cislo"]),
                 text=t["smlouva_text"].format(druh_m=druh[:1].lower() + druh[1:], cislo=s["cislo"]),
                 prilohy=[sm.soubor(s, "pdf")], vazby={"firma_id": s["zakaznik_id"], "zakazka_id": s["zakazka_id"]},
                 adresy=_firma_adresy(conn, s["zakaznik_id"]),
                 poznamka=("Smlouva se po odeslání označí jako odeslaná k podpisu (uzamkne se pro úpravy)."
                           if s["stav"] == "koncept" else ""))
        return n
    if ucel in ("preprava", "preprava_poptavka"):
        from . import logistika as lg
        prava.over(u, "logistika", "uprava" if ucel == "preprava" else "zapis")
        if ucel == "preprava":
            pr = lg.podle_cisla(conn, p.get("id") or "")
            if not pr["dopravce_id"]:
                raise HTTPException(status_code=409, detail="Přeprava ještě nemá vybraného dopravce.")
            predmet, _, text = lg.email_objednavky(pr)
            komu, firma_id = pr["dopravce_email"] or "", pr["dopravce_id"]
            prilohy = [f"Objednavka prepravy {pr['cislo']}.pdf"]
            nadpis = f"Poslat objednávku přepravy {pr['cislo']} dopravci {pr['dopravce_nazev']}"
        else:
            x = conn.execute("SELECT n.*, z.nazev FROM preprava_nabidka n JOIN zakaznik z ON z.id = n.dopravce_id "
                             "WHERE n.id = %s", (_int(p.get("id")),)).fetchone()
            if x is None:
                raise HTTPException(status_code=404, detail="Poptávka dopravci nenalezena.")
            pr = lg.preprava(conn, x["preprava_id"])
            if pr["stav"] not in lg.K_RESENI:
                raise HTTPException(status_code=409, detail="Přeprava už je objednaná nebo uzavřená.")
            predmet, _, text = lg.email_poptavky(pr)
            komu, firma_id, prilohy = x["email"] or "", x["dopravce_id"], []
            nadpis = f"Poslat poptávku přepravy {pr['cislo']} dopravci {x['nazev']}"
        text = re.sub(r"\n+Děkujeme\nWOOD FORTE – logistika\s*$", "\n\nDěkujeme", text)
        n.update(nadpis=nadpis, zpet=f"/logistika/{pr['cislo']}", komu=komu, predmet=predmet, text=text,
                 prilohy=prilohy, vazby={"firma_id": firma_id, "zakazka_id": pr["zakazka_id"]},
                 adresy=_firma_adresy(conn, firma_id), jazyky=ucel == "preprava")
        return n
    if ucel == "obecny":
        return _obecny(conn, u, p, n)
    raise HTTPException(status_code=404, detail="Neznámý druh odeslání.")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _obecny(conn, u, p, n):
    """E-mail z karty firmy, osoby, poptávky, zakázky, dodavatele nebo čety – práva ke kartě, vazba do komunikace."""
    from . import prava
    v, zpet, nadpis, adresy_ = {}, "/posta", "Nový e-mail", []
    if p.get("poptavka"):
        from . import poptavky as pp
        prava.over(u, "poptavky", "cteni")
        pop = pp.poptavka(conn, p["poptavka"])
        if prava.rozsah(u, "poptavky", "cteni") == "moje" and not prava.je_moje(u, pop):
            raise HTTPException(status_code=403, detail="Tato poptávka nepatří vám.")
        v.update(poptavka_id=pop["id"], firma_id=pop["zakaznik_id"])
        zpet, nadpis = f"/poptavky/{pop['cislo']}", f"E-mail k poptávce {pop['kod_op'] or pop['cislo']}"
    if p.get("zakazka"):
        prava.over(u, "zakazky", "cteni")
        z = conn.execute("SELECT z.id, z.cislo, pp.zakaznik_id FROM zakazka z LEFT JOIN poptavka pp ON pp.id = z.poptavka_id "
                         "WHERE z.cislo = %s", (p["zakazka"],)).fetchone()
        if z is None:
            raise HTTPException(status_code=404, detail="Zakázka nenalezena.")
        v.update(zakazka_id=z["id"], firma_id=v.get("firma_id") or z["zakaznik_id"])
        zpet, nadpis = f"/zakazky/{z['cislo']}", f"E-mail k zakázce {z['cislo']}"
    if p.get("firma"):
        prava.over(u, "zakaznici", "cteni")
        f = conn.execute("SELECT id, nazev FROM zakaznik WHERE id = %s", (_int(p["firma"]),)).fetchone()
        if f is None:
            raise HTTPException(status_code=404, detail="Firma nenalezena.")
        v["firma_id"] = f["id"]
        if not (p.get("poptavka") or p.get("zakazka")):
            zpet, nadpis = f"/firmy/{f['id']}", f"E-mail – {f['nazev']}"
    if p.get("osoba"):
        prava.over(u, "zakaznici", "cteni")
        o = conn.execute("SELECT id, jmeno, email FROM osoba WHERE id = %s", (_int(p["osoba"]),)).fetchone()
        if o is None:
            raise HTTPException(status_code=404, detail="Osoba nenalezena.")
        v["osoba_id"] = o["id"]
        if o["email"]:
            adresy_.append((o["email"], o["jmeno"]))
        if not v.get("firma_id") and not (p.get("poptavka") or p.get("zakazka")):
            zpet, nadpis = f"/osoby/{o['id']}", f"E-mail – {o['jmeno']}"
    if p.get("dodavatel"):
        prava.over(u, "dodavatele", "cteni")
        d = conn.execute("SELECT id, nazev, email, zastupce, zastupce_email, firma_id FROM dodavatel WHERE id = %s",
                         (_int(p["dodavatel"]),)).fetchone()
        if d is None:
            raise HTTPException(status_code=404, detail="Dodavatel nenalezen.")
        v["firma_id"] = v.get("firma_id") or d["firma_id"]
        adresy_ += [(a, x) for a, x in ((d["email"], "e-mail pro objednávky"),
                                        (d["zastupce_email"], f"obchodní zástupce {d['zastupce'] or ''}".strip())) if a]
        zpet, nadpis = f"/nakup/dodavatele/{d['id']}", f"E-mail – {d['nazev']}"
    if p.get("zdroj"):
        prava.over(u, "zdroje", "cteni")
        c = conn.execute("SELECT id, nazev, email, firma_id FROM zdroj WHERE id = %s", (_int(p["zdroj"]),)).fetchone()
        if c is None:
            raise HTTPException(status_code=404, detail="Zdroj nenalezen.")
        v["firma_id"] = v.get("firma_id") or c["firma_id"]
        if c["email"]:
            adresy_.append((c["email"], c["nazev"]))
        zpet, nadpis = f"/zdroje/{c['id']}", f"E-mail – {c['nazev']}"
    if not v and not p.get("komu"):
        prava.over(u, "zakaznici", "cteni")
    for a in _firma_adresy(conn, v.get("firma_id")):
        if a[0] not in [x for x, _ in adresy_]:
            adresy_.append(a)
    komu = p.get("komu") or (adresy_[0][0] if len(adresy_) == 1 else "")
    n.update(nadpis=nadpis, zpet=p.get("zpet") if (p.get("zpet") or "").startswith("/") else zpet, komu=komu,
             predmet="", text="Dobrý den,\n\n\n\nS pozdravem", vazby=v, adresy=adresy_)
    return n


def prilohy_ucelu(conn, u, ucel, p, jazyk):
    """Přílohy vytvořené aplikací pro daný účel: [(název, MIME, bajty)]."""
    from . import preklady_dok
    if ucel == "objednavka":
        from . import sestavy
        return [_pdf(*preklady_dok.vyrob(jazyk, lambda: sestavy.pdf_objednavky_materialu(conn, u, p["id"])))]
    if ucel == "preprava":
        from . import logistika as lg
        pr = lg.podle_cisla(conn, p["id"])
        return [_pdf(*preklady_dok.vyrob(jazyk, lambda: lg.pdf_objednavky(conn, u, pr["id"])))]
    if ucel == "nabidka":
        return [_pdf(*_nabidka_pdf(conn, p))]
    if ucel == "smlouva":
        from . import smlouvy as sm
        return [_pdf(*pdf_smlouvy(sm.detail(conn, p["id"])))]
    return []


def _pdf(obsah, nazev):
    return (nazev if nazev.lower().endswith(".pdf") else nazev + ".pdf", "application/pdf", obsah)


def _nabidka_pdf(conn, p):
    from . import kalkulace as kk
    from . import nabidky as nb
    from . import poptavky as pp
    from .kalkulace_web import pdf_nabidky
    cislo, verze = p["id"].rsplit("/", 1)
    pop = pp.poptavka(conn, cislo)
    k = kk.kalkulace(conn, pop, int(verze))
    w = nb.posledni_k_verzi(conn, k["id"])
    if w:                                                # nabídka ze šablony výrobku (Word → PDF)
        return nb.soubor_nabidky(conn, w, "pdf"), nb.soubor(w, "pdf")
    return pdf_nabidky(conn, pop, k)


def pdf_smlouvy(s):
    """PDF smlouvy v jejím jazyce, s vloženou cenovou nabídkou, je-li příloha zapnutá. → (bajty, název)."""
    from . import preklady_dok
    from . import smlouvy as sm
    from .nabidky import na_pdf
    obsah = na_pdf(preklady_dok.prelozit_docx(sm.docx(s), s.get("jazyk") or "cs"))
    if s["nabidka_id"] and any(x["typ"] == "nabidka" for x in sm.prilohy_zapnute(s)):
        from .smlouvy_web import _s_nabidkou
        obsah = _s_nabidkou(obsah, s["nabidka_id"], s.get("jazyk") or "cs")
    return obsah, sm.soubor(s, "pdf")


def po_odeslani(conn, u, ucel, p, komu, prilohy):
    """Stav a historie záznamu po odeslání. Vrací text hlášky."""
    kdo, adr = u["email"], ", ".join(komu)
    if ucel == "objednavka":
        from . import nakup as nk
        o = nk.objednavka(conn, p["id"])
        if o["stav"] == "navrh":
            nk.zmen_stav(conn, kdo, o["cislo"], "odeslat")
        nk.udalost(conn, o["id"], kdo, f"Objednávka odeslána e-mailem na {adr}")
        return f"Objednávka odeslána dodavateli na {adr}"
    if ucel == "nabidka":
        from . import kalkulace as kk
        from . import nabidky as nb
        from . import poptavky as pp
        from . import prilohy as pr
        cislo, verze = p["id"].rsplit("/", 1)
        pop = pp.poptavka(conn, cislo)
        k = kk.kalkulace(conn, pop, int(verze))
        if k["stav"] == "schvaleno":
            kk.oznac_odeslanou(conn, kdo, pop, k)
            if nb.posledni_k_verzi(conn, k["id"]):
                nb.zmen_stav(conn, kdo, k["id"], "odeslana")
            for nazev, mime, data in prilohy[:1]:        # přesně to, co klient dostal
                pr.uloz(conn, kdo, pop["id"], nazev, mime, data, "nabidka", "nabidka",
                        popis=f"Odeslaná nabídka V{k['verze']}")
        pp.udalost(conn, pop["id"], kdo, "poznamka", f"Nabídka V{k['verze']} poslána e-mailem na {adr}")
        return f"Nabídka odeslána klientovi na {adr}"
    if ucel == "smlouva":
        from . import smlouvy as sm
        s = sm.detail(conn, p["id"])
        if s["stav"] == "koncept":
            sm.zmen_stav(conn, kdo, s["cislo"], "odeslana")
        audit.zapis(conn, kdo, "smlouva", s["cislo"], "odeslani", None, {"komu": komu})
        return f"Smlouva odeslána k podpisu na {adr}"
    if ucel == "preprava":
        from . import logistika as lg
        pid = lg.podle_cisla(conn, p["id"])["id"]
        lg.udalost(conn, kdo, pid, f"Objednávka odeslána na {adr}")
        return f"Objednávka přepravy odeslána na {adr}"
    if ucel == "preprava_poptavka":
        from . import logistika as lg
        x = conn.execute("UPDATE preprava_nabidka SET poslano = now(), email = %s WHERE id = %s "
                         "RETURNING preprava_id", (komu[0], _int(p["id"]))).fetchone()
        lg.udalost(conn, kdo, x["preprava_id"], f"Poptávka odeslána na {adr}")
        return f"Poptávka odeslána dopravci na {adr}"
    return f"E-mail odeslán na {adr}"
