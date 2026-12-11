"""Vlastní (volné) položky kalkulace – cokoli mimo matici výrobku s vlastním popisem a cenou.

Uloženy v kalkulace.volne_polozky (seznam), po výpočtu enginu se přidají na konec nabídky (čísla V1, V2…),
k ceně bez DPH, k pořizovacím nákladům a do souhrnu (volne_cena, volne_naklad). DPH mají stejnou jako kalkulace.
"""
from .engine.excel import n


def _cislo(v):
    s = str(v or "").replace(" ", "").replace(" ", "").replace(",", ".").strip()
    try:
        return float(s) if s else None
    except ValueError:
        return None


def z_formulare(form):
    """Řádky formuláře (vp_nazev, vp_popis, vp_mnozstvi, vp_mj, vp_cena, vp_naklad, vp_smazat) → seznam položek."""
    nazvy = form.getlist("vp_nazev")
    sloupec = {k: form.getlist(k) for k in ("vp_popis", "vp_mnozstvi", "vp_mj", "vp_cena", "vp_naklad", "vp_id")}
    smazat = set(form.getlist("vp_smazat"))
    vysledek, chyby = [], []
    for i, nazev in enumerate(nazvy):
        def h(k):
            x = sloupec[k]
            return x[i] if i < len(x) else ""
        nazev = str(nazev or "").strip()
        rid = str(h("vp_id") or "").strip()
        if not nazev or (rid and rid in smazat):
            continue
        cena = _cislo(h("vp_cena"))
        if cena is None:
            chyby.append(f"„{nazev}“: chybí cena")
            continue
        mnozstvi = _cislo(h("vp_mnozstvi"))
        vysledek.append({"nazev": nazev[:250], "popis": str(h("vp_popis") or "").strip().replace("\r\n", "\n")[:4000],
                         "mnozstvi": mnozstvi if mnozstvi not in (None, 0) else 1.0,
                         "mj": (str(h("vp_mj") or "").strip() or "ks")[:20], "cena": cena,
                         "naklad": _cislo(h("vp_naklad")) or 0.0})
    return vysledek, chyby


def pridej(v, volne):
    """Přidá vlastní položky do výsledku výpočtu (nabídka, cena, náklady, zisk)."""
    if not volne:
        return v
    nab, vy, s = v["nabidka"], v["vystup"], v["souhrn"]
    cena_sum = naklad_sum = 0.0
    for i, x in enumerate(volne, 1):
        m, c, nk = n(x.get("mnozstvi")) or 1.0, n(x.get("cena")), n(x.get("naklad"))
        celkem, naklad = round(m * c, 2), round(m * nk, 2)
        cena_sum += celkem
        naklad_sum += naklad
        nab.append({"cislo": f"V{i}", "nazev": x["nazev"], "nazev_auto": x["nazev"], "popis": x.get("popis") or "",
                    "popis_auto": x.get("popis") or "", "popis_zastaraly": None, "mnozstvi": m, "mj": x.get("mj") or "ks",
                    "cena": celkem, "cena_jedn": c, "naklad": naklad, "zahrnout": True, "zdroj": "vlastní položka",
                    "rucne": True, "volna": True})
    stara = float(vy.get("cena_bez_dph") or 0)
    nova = stara + cena_sum
    for k in list(vy):
        if k.startswith("cena_") and k.endswith("_bez_dph") and k != "cena_bez_dph" and stara:
            vy[k] = float(vy[k] or 0) * nova / stara
    vy["cena_bez_dph"] = nova
    vy["porizovaci_naklady"] = float(vy.get("porizovaci_naklady") or s.get("naklady") or 0) + naklad_sum
    vy["hruby_zisk"] = nova - vy["porizovaci_naklady"]
    vy["hruby_zisk_pct"] = vy["hruby_zisk"] / nova if nova else 0.0
    s["naklady"] = float(s.get("naklady") or 0) + naklad_sum
    s["volne_cena"], s["volne_naklad"] = cena_sum, naklad_sum
    return v
