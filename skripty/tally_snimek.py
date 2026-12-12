"""Model formulářů Tally z ledgerů (aktuální stav 8 formulářů WF) – otázky, typy, volby, povinnost, stránky."""
import html
import json
import re
from pathlib import Path

ADR = Path(__file__).parent  # složka s ledger_<formId>.md (výstup Tally list_blocks)
FORMULARE = {"4arDBY": "krov", "EqWrdr": "pergola", "aOdP2B": "carport", "xVY1EG": "schodiste", "yXYR8p": "dvere",
             "bZdEdg": "stoly", "VpJBzg": "postele", "Kp1NlA": "akustika"}
NAZVY = {"krov": "Poptávka Krovy", "pergola": "Poptávka Pergoly", "carport": "Poptávka Carporty",
         "schodiste": "Poptávka Schodiště", "dvere": "Poptávka Dveře", "stoly": "Poptávka Stoly a lavice",
         "postele": "Poptávka Postele", "akustika": "Poptávka Akustické stěny"}
VSTUPY = {"INPUT_TEXT", "TEXTAREA", "INPUT_NUMBER", "INPUT_EMAIL", "INPUT_PHONE_NUMBER", "INPUT_DATE", "INPUT_LINK",
          "FILE_UPLOAD", "SIGNATURE", "INPUT_TIME"}
VOLBY = {"MULTIPLE_CHOICE_OPTION": "MULTIPLE_CHOICE", "DROPDOWN_OPTION": "DROPDOWN", "CHECKBOX": "CHECKBOXES",
         "MULTI_SELECT_OPTION": "MULTI_SELECT"}


def _text(h):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", h or "")).split())


def _vlastnosti(s):
    return {k: v for k, v in re.findall(r'(\w+)=("[^"]*"|\[[^\]]*\]|[^,]+)', s or "")}


def nacti(form_id):
    led = (ADR / f"ledger_{form_id}.md").read_text(encoding="utf-8")
    bloky_txt, zbytek = led.split("\n## Logic rules", 1)
    radky = [r for r in bloky_txt.split("\n") if r.startswith("| ") and not r.startswith("| #") and not r.startswith("| -")]
    otazky, poradi = {}, []
    for r in radky:
        c = [x.strip() for x in r.split(" | ")]
        if len(c) < 7:
            continue
        text, uuid, typ, q, strana, vl = c[1], c[2], c[3], c[4], c[5], " | ".join(c[7:]).rstrip(" |")
        vl = _vlastnosti(vl)
        if typ == "CALCULATED_FIELDS":
            for cu, jmeno, t in re.findall(r"([0-9a-f-]{36})=(\w+)\((TEXT|NUMBER)", r):
                otazky[cu] = {"q": cu, "label": jmeno, "typ": "CALCULATED_FIELDS", "volby": [], "strana": 1,
                              "povinne": False, "calc": t}
                poradi.append(cu)
            continue
        if q in ("-", "") or typ in ("PAGE_BREAK", "FORM_TITLE", "TEXT", "CONDITIONAL_LOGIC", "CAPTCHA"):
            continue
        o = otazky.get(q)
        if o is None:
            o = otazky[q] = {"q": q, "label": "", "typ": None, "volby": [], "strana": int(strana), "povinne": True,
                             "skryta": False, "placeholder": ""}
            poradi.append(q)
        if typ in ("TITLE", "LABEL"):
            o["label"] = _text(text)
            o["skryta"] = vl.get("isHidden") == "true"
        elif typ in VSTUPY:
            o["typ"] = typ
            o["povinne"] = vl.get("isRequired") != "false"
            o["placeholder"] = text
            for k in ("minCharacters", "maxCharacters", "minNumber", "maxNumber"):
                if k in vl:
                    o[k] = float(vl[k])
        elif typ in VOLBY:
            o["typ"] = VOLBY[typ]
            o["volby"].append({"id": uuid, "text": _text(text)})
            if vl.get("isRequired") == "false":
                o["povinne"] = False
            if vl.get("allowMultiple") == "true":
                o["vice"] = True
        elif typ == "MATRIX":
            o["typ"] = "MATRIX"
    pravidla = [r for r in zbytek.split("\n## Page flow")[0].split("\n") if r.startswith("| ") and "WHEN" not in r[:3]]
    return [otazky[q] for q in poradi if otazky[q].get("typ")], pravidla


if __name__ == "__main__":
    vse = {}
    for f, produkt in FORMULARE.items():
        o, p = nacti(f)
        vse[f] = {"produkt": produkt, "otazky": o}
        print(f, produkt, len(o), "otázek,", sum(len(x["volby"]) for x in o), "voleb")
    (Path(__file__).parent.parent / "tests" / "data" / "tally_formulare.json").write_text(json.dumps(vse, ensure_ascii=False, indent=1), encoding="utf-8")
