"""České formátování čísel a dat pro šablony."""
import datetime as dt
from decimal import Decimal

NBSP = " "


def cislo(v, desetin=4):
    """12500 → '12 500', 0.15 → '0,15', 12141.38 → '12 141,38'. Nuly na konci se nezobrazují."""
    if v is None or str(v) == "":
        return "—"
    d = Decimal(str(v)).quantize(Decimal(1).scaleb(-desetin))
    znamenko = "−" if d < 0 else ""
    cela, _, des = f"{abs(d):f}".partition(".")
    des = des.rstrip("0")
    skupiny = []
    while len(cela) > 3:
        skupiny.insert(0, cela[-3:])
        cela = cela[:-3]
    skupiny.insert(0, cela)
    return znamenko + NBSP.join(skupiny) + ("," + des if des else "")


def vstup(v):
    """Hodnota do formulářového pole: bez mezer mezi tisíci, s desetinnou čárkou."""
    if v is None or v == "":
        return ""
    if isinstance(v, (Decimal, int, float)):
        return cislo(v).replace(NBSP, "").replace("−", "-")
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10]
    return str(v)


def datum(v):
    if not v:
        return "—"
    if isinstance(v, str):
        v = dt.date.fromisoformat(v[:10])
    return f"{v.day}. {v.month}. {v.year}"


def hodnota(v):
    """Obecné zobrazení hodnoty z číselníku."""
    if v is None or v == "":
        return "—"
    if isinstance(v, bool):
        return "ano" if v else "ne"
    if isinstance(v, (Decimal, int, float)):
        return cislo(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return datum(v)
    return str(v)


def penize(v):
    """Částka vždy na 2 desetinná místa: 653.4 → '653,40', 12500 → '12 500,00'."""
    if v is None or str(v) == "":                       # i nedefinovaná proměnná šablony
        return "—"
    d = Decimal(str(v)).quantize(Decimal("0.01"))
    znamenko = "−" if d < 0 else ""
    cela, _, des = f"{abs(d):f}".partition(".")
    skupiny = []
    while len(cela) > 3:
        skupiny.insert(0, cela[-3:])
        cela = cela[:-3]
    skupiny.insert(0, cela)
    return znamenko + " ".join(skupiny) + "," + des
