"""Registr výrobků s kalkulací v aplikaci: engine a definice parametrů poptávky."""
from . import (akustika, akustika_parametry, carport, carport_parametry, dvere, dvere_parametry, krov, krov_parametry,
               pergola, pergola_parametry, postele, postele_parametry, schodiste, schodiste_parametry, stoly,
               stoly_parametry)

ENGINY = {"krov": krov, "pergola": pergola, "carport": carport, "schodiste": schodiste, "dvere": dvere,
          "stoly": stoly, "postele": postele, "akustika": akustika}
DEFINICE = {"krov": krov_parametry, "pergola": pergola_parametry, "carport": carport_parametry,
            "schodiste": schodiste_parametry, "dvere": dvere_parametry, "stoly": stoly_parametry,
            "postele": postele_parametry, "akustika": akustika_parametry}
# 2. pád pro popisky („Parametry schodiště“)
GENITIV = {"krov": "krovu", "pergola": "pergoly", "carport": "carportu", "schodiste": "schodiště", "dvere": "dveří",
           "stoly": "stolů a lavic", "postele": "postele", "akustika": "akustiky"}
# Začátek hodnoty „produkt“ v listu Vstupy matice (kontrola při importu matice)
PRODUKT_MATICE = {"krov": "krov", "pergola": "pergol", "carport": "carport", "schodiste": "schod", "dvere": "dver",
                  "stoly": "stol", "postele": "postel", "akustika": "akust"}


def definice(produkt):
    """Parametry poptávky výrobku (pro produkty bez kalkulace se použijí parametry krovu jen jako fallback)."""
    return DEFINICE.get(produkt, krov_parametry)


def engine(produkt):
    return ENGINY.get(produkt)


def skupiny_nabidky(produkt):
    e = ENGINY.get(produkt)
    return getattr(e, "SKUPINY_NABIDKY", None) if e else None


def veliciny(produkt):
    """Popisky veličin listu Výpočet pro stránku kalkulace (None = výchozí popisky v šabloně)."""
    e = ENGINY.get(produkt)
    return getattr(e, "VELICINY", None) if e else None


def poradi_sekci(produkt):
    """Písmena sekcí v pořadí listu Kalkulace (výsledek uložený v JSONB má klíče seřazené abecedně)."""
    e = ENGINY.get(produkt)
    return [s[0] for s in getattr(e, "SEKCE", [])] if e else []
