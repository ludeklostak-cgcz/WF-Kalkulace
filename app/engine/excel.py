"""Pomocné funkce, které se chovají jako funkce tabulky (Google Sheets / Excel), aby výsledky seděly na korunu."""
import math


def n(x):
    """N(): číslo, jinak 0."""
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, (int, float)):
        return float(x)
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def roundup(x, des=0):
    """ROUNDUP: zaokrouhlení směrem od nuly. Tabulka počítá s 15 platnými číslicemi, proto nejdřív round(…, 9)."""
    k = 10 ** des
    v = round(x * k, 9)
    return (math.ceil(v) if v >= 0 else math.floor(v)) / k


def round_half_up(x, des=0):
    """ROUND v tabulce zaokrouhluje 0,5 od nuly (Python round zaokrouhluje k sudé)."""
    k = 10 ** des
    v = abs(x) * k
    r = math.floor(v + 0.5 + 1e-9) / k
    return r if x >= 0 else -r


def text0(x):
    """TEXT(x; "0")."""
    return str(int(round_half_up(x, 0)))


def fixed(x, des):
    """FIXED(x; des; TRUE) v české lokalizaci: bez oddělovače tisíců, desetinná čárka."""
    v = round_half_up(x, des)
    s = f"{v:.{des}f}"
    return s.replace(".", ",")


def mid_od_3(s):
    """MID(…; 3; …) – odřízne úvodní „, “ ze skládaného výčtu."""
    return s[2:]
