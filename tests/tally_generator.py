"""Generátor odpovědí Tally (webhook „FORM_RESPONSE“) ze snímku skutečných formulářů tests/data/tally_formulare.json.

Snímek vzniká z ledgerů formulářů (Tally MCP) – při změně formuláře v Tally se obnoví a testy příjmu ukážou,
co se v aplikaci přestalo ukládat. Odpověď má stejný tvar jako to, co Make předává aplikaci.
"""
import datetime as dt
import json
import random
from pathlib import Path

FORMULARE = json.loads((Path(__file__).parent / "data" / "tally_formulare.json").read_text(encoding="utf-8"))
PODLE_PRODUKTU = {f["produkt"]: (fid, f) for fid, f in FORMULARE.items()}
NAZVY = {"krov": "Poptávka Krovy", "pergola": "Poptávka Pergoly", "carport": "Poptávka Carporty",
         "schodiste": "Poptávka Schodiště", "dvere": "Poptávka Dveře", "stoly": "Poptávka Stoly a lavice",
         "postele": "Poptávka Postele", "akustika": "Poptávka Akustické stěny"}
SKRYTY = {"krov": "krovy", "pergola": "pergoly", "carport": "carporty", "schodiste": "schodiste", "dvere": "dvere",
          "stoly": "stoly-lavice", "postele": "postele", "akustika": "akusticke-steny"}

JMENA = ["Petr", "Jana", "Řehoř", "Žofie", "Ondřej", "Lucie", "Jiří", "Šárka", "Václav", "Eliška"]
PRIJMENI = ["Novák", "Dvořáková", "Černý", "Procházková", "Kučera", "Veselá", "Horák", "Němcová", "Pokorný", "Šťastná"]
MESTA = [("Praha", "11000"), ("Brno", "60200"), ("Ostrava", "70200"), ("Plzeň", "30100"), ("Olomouc", "77900"),
         ("Liberec", "46001"), ("Rýmařov", "79501"), ("Děčín", "40502"), ("Zlín", "76001"), ("Jihlava", "58601")]
ULICE = ["Husova 3", "Lipová 12", "Nádražní 8", "Školní 5", "Masarykova 451/10", "Na Výsluní 1027/20", "Dlouhá 7a"]
FIRMY = [("27074358", "Dřevo s.r.o."), ("28575903", "Comfort group, s.r.o."), ("25596641", "Stavby Morava a.s.")]
NEPLATNA_ICO = ["12345678", "00000001", "99999999"]
DIVNE = ["<script>alert('x')</script>", "Robert'); DROP TABLE poptavka;--", "😀🏠 krov prosím", "a" * 1500,
         "Řádek 1\nŘádek 2\r\n\tTab", "„uvozovky“ & <b>tučně</b>", "   ", "null", "None", "-"]


def _ok_ico(ico):
    s = sum(int(c) * w for c, w in zip(ico[:7], range(8, 1, -1)))
    return (11 - s % 11) % 10 == int(ico[7])


def _cislo(q, r, rezim):
    lo, hi = q.get("minNumber", 0.0), q.get("maxNumber", 10000.0)
    if rezim == "okraje":
        return r.choice([lo, hi, 0, -1, hi * 10, 2.5, 1e7])
    lab = q["label"].lower()
    if "počet" in lab:
        return float(r.randint(int(max(lo, 1)), int(min(hi, 6))))
    if "sklon" in lab:
        return float(r.choice([0, 5, 8, 15, 25, 35, 45]))
    # realistické mm: vnitřní třetina rozsahu
    return float(round(r.uniform(lo + (hi - lo) * 0.05, lo + (hi - lo) * 0.4) / 10) * 10)


def _pole(q, hodnota, volby_ids=None):
    f = {"key": f"question_{q['q'][:8]}", "label": q["label"], "type": q["typ"], "value": hodnota}
    if q["volby"]:
        f["options"] = [{"id": v["id"], "text": v["text"]} for v in q["volby"]]
    return f


def odpoved(produkt, seed, rezim="plna", znalost=None, typ="osoba", ico=None, kontakt=None, soubory=0, popis=None,
            uprav=None):
    """Jedna odpověď formuláře. rezim: plna (vše vyplněno) | cast (asi polovina technických otázek) | prazdna
    (nic technického) | okraje (krajní a nesmyslná čísla, divné texty). Vrací (data pro webhook, očekávání)."""
    r = random.Random(f"{produkt}-{seed}-{rezim}")
    fid, form = PODLE_PRODUKTU[produkt]
    zn_volby = next(q for q in form["otazky"] if q["label"].startswith("Znáte technické"))["volby"]
    znalost = znalost or r.choice([v["text"] for v in zn_volby])
    kontakt = kontakt or r.choice(["Zavolejte mi", "Přijeďte na zaměření", "Pošlete e-mail"])
    mesto, psc = r.choice(MESTA)
    if typ == "firma" and ico is None:
        ico, firma = r.choice(FIRMY)
    else:
        firma = r.choice(["TEST Akustika s.r.o.", "Tesařství Pokorný", "Bytové družstvo Lipová"])
    jmeno, prijmeni = r.choice(JMENA), r.choice(PRIJMENI)
    email = f"{jmeno.lower()}.{seed}@example.cz".replace("ř", "r").replace("ž", "z").replace("ó", "o")
    cesta_a = znalost.startswith("Ano")
    datum = (dt.date(2027, 1, 4) + dt.timedelta(days=r.randint(0, 60))).isoformat()
    poz = {"Jméno": jmeno, "Příjmení": prijmeni, "Email": email, "Telefonní číslo": f"+420{r.randint(600000000, 799999999)}",
           "Ulice a číslo popisné": r.choice(ULICE), "Město": mesto}
    pole, ocek = [], {"znalost": znalost, "kontakt": kontakt if not cesta_a else "", "psc": psc, "typ": typ, "ico": ico,
                      "vyplneno": {}, "email": email}
    psc_hotovo = False
    for q in form["otazky"]:
        lab, typq = q["label"], q["typ"]
        h = None
        if typq == "CALCULATED_FIELDS":
            h = SKRYTY[produkt] if lab == "produkt" else round(r.uniform(5, 60), 1)
        elif lab in poz:
            h = poz[lab]
        elif lab == "Typ zákazníka":
            h = [next(v["id"] for v in q["volby"] if (v["text"] == "Podnikatelský subjekt") == (typ == "firma"))]
        elif lab == "Název společnosti":
            h = firma if typ == "firma" else None
        elif lab == "IČO":
            h = ico if typ == "firma" else None
        elif lab == "DIČ":
            h = f"CZ{ico}" if typ == "firma" and ico and r.random() < 0.6 else None
        elif lab.startswith("Znáte technické"):
            h = [next(v["id"] for v in q["volby"] if v["text"] == znalost)]
        elif lab == "Jak se máme spojit?":
            h = None if cesta_a else [next(v["id"] for v in q["volby"] if v["text"].strip() == kontakt)]
        elif "termín kontaktu" in lab.lower():
            h = datum if (not cesta_a and kontakt != "Pošlete e-mail") else None
            if h:
                ocek["termin"] = h
        elif lab == "Preferovaná doba":
            h = ([r.choice(q["volby"])["id"]] if (not cesta_a and kontakt != "Pošlete e-mail") else None)
        elif lab == "PSČ místa realizace":
            # PSČ je ve formuláři dvakrát: cesta A ho vyplní až na poslední stránce, B/C na první
            h = psc if (not psc_hotovo and ((q["strana"] == 1) != cesta_a)) else None
            psc_hotovo = psc_hotovo or h is not None
        elif lab in ("Stručně popište, co potřebujete", "Další popis k poptávce"):
            h = popis if popis is not None and (lab.startswith("Další") == cesta_a) else (
                r.choice(DIVNE) if rezim == "okraje" and lab.startswith("Další") else None)
        elif typq == "FILE_UPLOAD":
            h = [{"id": f"s{i}", "name": f"vykres_{i}.pdf", "url": f"https://storage.tally.so/private/{seed}-{i}",
                  "mimeType": "application/pdf", "size": 1234} for i in range(soubory)] or None
            soubory = 0
        elif lab.startswith("Souhlas"):
            h = [q["volby"][0]["id"]]
        elif q["strana"] >= 2 or q["label"] not in ("",):
            vyplnit = {"plna": True, "cast": r.random() < 0.5, "prazdna": False, "okraje": r.random() < 0.8}[rezim]
            if cesta_a is False and znalost.startswith("Ne"):
                vyplnit = False                                   # „poradit“ technické stránky přeskočí
            if vyplnit:
                if typq in ("MULTIPLE_CHOICE", "DROPDOWN"):
                    v = r.choice(q["volby"])
                    h = [v["id"]]
                    ocek["vyplneno"][lab] = v["text"]
                elif typq == "CHECKBOXES":
                    vyb = [v for v in q["volby"] if r.random() < 0.5]
                    h = [v["id"] for v in vyb] or None
                    for v in q["volby"]:
                        pole.append({"key": f"question_{q['q'][:8]}_{v['id']}", "label": f"{lab} ({v['text']})",
                                     "type": "CHECKBOXES", "value": v in vyb})
                    ocek["vyplneno"][lab] = ", ".join(v["text"] for v in vyb)
                elif typq == "INPUT_NUMBER":
                    h = _cislo(q, r, rezim)
                    ocek["vyplneno"][lab] = h
                elif typq == "INPUT_DATE":
                    h = datum
                elif typq in ("INPUT_TEXT", "TEXTAREA"):
                    h = r.choice(DIVNE) if rezim == "okraje" else "Text klienta k poptávce"
        pole.append(_pole(q, h))
    data = {"eventId": f"ev-{produkt}-{seed}-{rezim}", "eventType": "FORM_RESPONSE",
            "data": {"responseId": f"R-{produkt}-{seed}-{rezim}-{typ}", "submissionId": f"S-{seed}",
                     "respondentId": "T", "formId": fid, "formName": NAZVY[produkt],
                     "createdAt": "2026-12-12T18:00:00.000Z", "fields": pole}}
    if uprav:
        uprav(data["data"]["fields"])
    return data, ocek


def nastav(data, stitek, hodnota):
    """Nastaví první pole se štítkem (u voleb hodnota = text volby)."""
    for f in data["data"]["fields"]:
        if f["label"] == stitek:
            if f.get("options"):
                f["value"] = [next(o["id"] for o in f["options"] if o["text"] == hodnota)]
            else:
                f["value"] = hodnota
            return data
    raise KeyError(stitek)
