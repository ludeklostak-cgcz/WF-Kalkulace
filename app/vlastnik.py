"""Vlastník karty – přidělený uživatel záznamu.

* Žádný záznam není bez vlastníka (databáze doplní výchozího – migrace 045, wf_vychozi_vlastnik).
* Vlastník má na svůj záznam automaticky práva ke správě (čtení, zápis, úprava) i bez práva v roli – povýšení
  se přidá při načtení uživatele podle adresy stránky (auth.aktualni_uzivatel → povys). Přidělování (změna
  vlastníka) a mazání tím nezíská.
* Vlastníka mění jen ten, kdo má v modulu právo „úprava“ v rozsahu Vše / Středisko (ne „Jen moje“).
* Vybrat jde aktivního uživatele, který smí modul číst.
"""
import re

from fastapi import HTTPException

from . import audit, prava

# adresa (i podstránky a POST) → druh záznamu, který vlastní
ADRESY = [
    (re.compile(r"^/poptavky/(P-\d{2}-\d+)(?:/|$)"), "poptavka"),
    (re.compile(r"^/zakazky/(Z-\d{2}-\d+)(?:/|$)"), "zakazka"),
    (re.compile(r"^/nabidky/(NWF-\d{2}-\d+)(?:/|$)"), "nabidka"),
    (re.compile(r"^/firmy/(\d+)(?:/|$)"), "firma"),
    (re.compile(r"^/osoby/(\d+)(?:/|$)"), "osoba"),
    (re.compile(r"^/nakup/objednavky/(OBJ-\d{2}-\d+)(?:/|$)"), "objednavka"),
    (re.compile(r"^/logistika/(PR-\d{2}-\d+)(?:/|$)"), "preprava"),
    (re.compile(r"^/aktivity/(\d+)(?:/|$)"), "aktivita"),
]
# druh → (moduly, na které vlastník dostane správu, modul pro změnu vlastníka a výběr lidí, popisek)
DRUHY = {
    "poptavka": (("poptavky", "kalkulace"), "poptavky", "Vlastník (obchodník)"),
    "zakazka": (("zakazky", "poptavky", "kalkulace"), "poptavky", "Vlastník zakázky (obchodník)"),
    "nabidka": (("kalkulace", "poptavky"), "poptavky", "Vlastník případu (obchodník)"),
    "firma": (("zakaznici",), "zakaznici", "Vlastník firmy"),
    "osoba": (("zakaznici",), "zakaznici", "Vlastník kontaktu"),
    "objednavka": (("nakup",), "nakup", "Vlastník objednávky"),
    "preprava": (("logistika",), "logistika", "Vlastník přepravy"),
    "aktivita": (("aktivity",), "aktivity", "Řešitel"),
}
AKCE_VLASTNIKA = ("cteni", "zapis", "uprava")


def rozpoznej(cesta):
    cesta = (cesta or "").split("?")[0]
    for vzor, druh in ADRESY:
        m = vzor.match(cesta)
        if m:
            return druh, m.group(1)
    return None


def _int(k):
    try:
        return int(k)
    except (TypeError, ValueError):
        return 0


def zaznam(conn, druh, klic):
    """{'vlastnik', 'dalsi' (spoluvlastníci – technik), 'poptavka' (číslo, mění-li se přes poptávku)} nebo None."""
    if druh in ("poptavka", "zakazka", "nabidka"):
        sql = {"poptavka": "SELECT cislo, obchodnik, technik FROM poptavka WHERE cislo = %s",
               "zakazka": "SELECT p.cislo, p.obchodnik, p.technik FROM zakazka z JOIN poptavka p ON p.id = z.poptavka_id "
                          "WHERE z.cislo = %s",
               "nabidka": "SELECT p.cislo, p.obchodnik, p.technik FROM nabidka n JOIN poptavka p ON p.id = n.poptavka_id "
                          "WHERE n.cislo = %s"}[druh]
        r = conn.execute(sql, (klic,)).fetchone()
        return {"vlastnik": r["obchodnik"], "dalsi": [r["technik"]] if r["technik"] else [], "poptavka": r["cislo"]} if r else None
    tab, sl, k = {"firma": ("zakaznik", "vlastnik", _int(klic)), "osoba": ("osoba", "vlastnik", _int(klic)),
                  "objednavka": ("objednavka", "vlastnik", klic), "preprava": ("preprava", "vlastnik", klic),
                  "aktivita": ("aktivita", "resitel", _int(klic))}[druh]
    pole = "cislo" if druh in ("objednavka", "preprava") else "id"
    r = conn.execute(f"SELECT {sl} AS vlastnik FROM {tab} WHERE {pole} = %s", (k,)).fetchone()
    return {"vlastnik": r["vlastnik"], "dalsi": [], "poptavka": None} if r else None


def povys(conn, u, cesta):
    """Vlastník záznamu z adresy dostane na této žádosti práva ke správě (rozsah „Jen moje“), chybí-li mu v roli."""
    r = rozpoznej(cesta)
    if not r or not u or not u.get("role"):
        return
    druh, klic = r
    z = zaznam(conn, druh, klic)
    if not z or u["email"] not in [z["vlastnik"], *z["dalsi"]]:
        return
    p = u.get("prava")
    if p is None:
        p = u["prava"] = prava.vychozi_prava(u.get("role") or [])
    for modul in DRUHY[druh][0]:
        for akce in AKCE_VLASTNIKA:
            if akce in prava.MODULY[modul]["akce"] and (modul, akce) not in p:
                p[(modul, akce)] = "moje"
    u["vlastni_zaznam"] = druh


def muze_menit(u, druh):
    """Měnit vlastníka smí jen ten, kdo má v modulu úpravu v rozsahu Vše / Středisko."""
    return prava.rozsah(u, DRUHY[druh][1], "uprava") in ("vse", "stredisko")


def kandidati(conn, druh):
    """Aktivní uživatelé, kteří smí číst modul záznamu (administrátor vždy)."""
    return lide_s_pravem(conn, DRUHY[druh][1])


def lide_s_pravem(conn, modul):
    """Aktivní uživatelé s právem číst modul – výběr vlastníka, obchodníka, technika."""
    lide = []
    for x in conn.execute("SELECT * FROM uzivatel WHERE aktivni AND role <> '{}' ORDER BY coalesce(nullif(jmeno, ''), email)"):
        if prava.efektivni(conn, x).get((modul, "cteni")):
            lide.append({"email": x["email"], "jmeno": x["jmeno"] or x["email"]})
    return lide


def nastav(conn, u, druh, klic, email):
    """Změní vlastníka (právo, vybraný uživatel musí smět modul číst). Vrací True, když se změnil."""
    if druh not in DRUHY:
        raise HTTPException(status_code=404, detail="Tento záznam vlastníka nemá.")
    if not muze_menit(u, druh):
        raise HTTPException(status_code=403, detail="Vlastníka může měnit jen ten, kdo má v modulu právo úpravy pro všechny záznamy.")
    email = (email or "").strip().lower()
    if email not in {x["email"] for x in kandidati(conn, druh)}:
        raise HTTPException(status_code=400, detail="Vyberte uživatele, který má k modulu přístup.")
    z = zaznam(conn, druh, klic)
    if z is None:
        raise HTTPException(status_code=404, detail="Záznam nenalezen.")
    if z["vlastnik"] == email:
        return False
    kdo = u["email"]
    if z["poptavka"]:                                    # poptávka, zakázka, nabídka → obchodník poptávky
        from . import poptavky
        return poptavky.prirad(conn, kdo, z["poptavka"], "obchodnik", email)
    tab, sl, objekt = {"firma": ("zakaznik", "vlastnik", "zakaznik"), "osoba": ("osoba", "vlastnik", "osoba"),
                       "objednavka": ("objednavka", "vlastnik", "objednavka"), "preprava": ("preprava", "vlastnik", "preprava"),
                       "aktivita": ("aktivita", "resitel", "aktivita")}[druh]
    pole = "cislo" if druh in ("objednavka", "preprava") else "id"
    k = klic if pole == "cislo" else _int(klic)
    r = conn.execute(f"UPDATE {tab} SET {sl} = %s WHERE {pole} = %s RETURNING id", (email, k)).fetchone()
    jmeno = conn.execute("SELECT coalesce(nullif(jmeno, ''), email) AS j FROM uzivatel WHERE email = %s", (email,)).fetchone()["j"]
    if druh == "objednavka":
        conn.execute("INSERT INTO objednavka_udalost (objednavka_id, kdo, text) VALUES (%s, %s, %s)",
                     (r["id"], kdo, f"Vlastník: {jmeno}"))
    elif druh == "preprava":
        conn.execute("INSERT INTO preprava_udalost (preprava_id, kdo, text) VALUES (%s, %s, %s)",
                     (r["id"], kdo, f"Vlastník: {jmeno}"))
    klic_auditu = klic if druh in ("objednavka", "preprava") else r["id"]
    audit.zapis(conn, kdo, objekt, klic_auditu, "vlastnik", {sl: z["vlastnik"]}, {sl: email})
    if druh == "aktivita":
        conn.execute("UPDATE aktivita SET zmeneno = now() WHERE id = %s", (r["id"],))
    return True


def pro_panel(conn, u, cesta):
    """Data bloku Vlastník v bočním panelu, nebo None."""
    r = rozpoznej(cesta)
    if not r:
        return None
    druh, klic = r
    z = zaznam(conn, druh, klic)
    if not z:
        return None
    jmena = {x["email"]: x["jmeno"] for x in conn.execute(
        "SELECT email, coalesce(nullif(jmeno, ''), email) AS jmeno FROM uzivatel WHERE email = ANY(%s)",
        ([z["vlastnik"], *z["dalsi"]],))}
    muze = muze_menit(u, druh)
    return {"druh": druh, "klic": klic, "popisek": DRUHY[druh][2], "vlastnik": z["vlastnik"],
            "vlastnik_jmeno": jmena.get(z["vlastnik"], z["vlastnik"] or "—"),
            "technik_jmeno": jmena.get(z["dalsi"][0]) if z["dalsi"] else None,
            "muze_menit": muze, "kandidati": kandidati(conn, druh) if muze else [],
            "ja": u["email"] in [z["vlastnik"], *z["dalsi"]]}
