"""Registr výrobků s kalkulací v aplikaci: engine a definice parametrů poptávky."""
from . import carport, carport_parametry, krov, krov_parametry, pergola, pergola_parametry

ENGINY = {"krov": krov, "pergola": pergola, "carport": carport}
DEFINICE = {"krov": krov_parametry, "pergola": pergola_parametry, "carport": carport_parametry}


def definice(produkt):
    """Parametry poptávky výrobku (pro produkty bez kalkulace se použijí parametry krovu jen jako fallback)."""
    return DEFINICE.get(produkt, krov_parametry)


def engine(produkt):
    return ENGINY.get(produkt)


def skupiny_nabidky(produkt):
    e = ENGINY.get(produkt)
    return getattr(e, "SKUPINY_NABIDKY", None) if e else None
