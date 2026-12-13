"""Stránky nákupu: co objednat (/nakup), objednávky (/nakup/objednavky), dodavatelé (/nakup/dodavatele)."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, db, nastaveni_firmy, prava
from . import nakup as nk
from . import sklad as sk
from . import strediska as st
from .sklad_web import _cele, _ctx, _form, _stranka, _zpet

router = APIRouter(prefix="/nakup")


def _datum(v):
    return sk.datum(v) if (v or "").strip() else None


def _kontext(u):
    return {"muze": prava.smi(u, "nakup", "zapis"), "muze_uprava": prava.smi(u, "nakup", "uprava"),
            "muze_zrusit": prava.smi(u, "nakup", "mazani"), "muze_dodavatel": prava.smi(u, "dodavatele", "uprava"),
            "muze_novy_dodavatel": prava.smi(u, "dodavatele", "zapis"), "muze_tisk": prava.zvlastni(u, "tisk"),
            "STAVY": nk.STAVY}


def _over_objednavku(conn, u, cislo, akce):
    """Objednávka patří skladu střediska v rozsahu práva k akci."""
    o = nk.objednavka(conn, cislo)
    st.over_sklad(conn, u, "nakup", akce, o["sklad_id"])
    return o


@router.get("")
def co_objednat(request: Request, sklad: int = 0, dodavatel: int = 0, tyden: str = "", zprava: str = "",
                u=Depends(auth.pravo("nakup", "cteni"))):
    dnes = dt.date.today()
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "nakup")
        radky = nk.potreba(conn, dnes, sklad_id=sklad or None, dodavatel_id=dodavatel or None, sklad_ids=ctx["sklad_ids"])
        konec_tydne = dnes + dt.timedelta(days=6 - dnes.weekday())
        if tyden:
            radky = [r for r in radky if r["objednat_do"] <= konec_tydne]
        return _stranka(request, "nakup.html", u, radky=radky, sklady=ctx["sklady"], STR=ctx,
                        dodavatele=nk.dodavatele(conn), vybrany_sklad=sklad, vybrany_dodavatel=dodavatel, tyden=tyden,
                        dnes=dnes, konec_tydne=konec_tydne, zprava=zprava, **_kontext(u))


@router.post("/objednavky/z-navrhu")
async def z_navrhu(request: Request, u=Depends(auth.pravo("nakup", "zapis"))):
    form = await request.form()
    vybrane = {}
    for klic in form.getlist("vyber"):
        try:
            kid, sid = (int(x) for x in klic.split("_"))
        except ValueError:
            continue
        vybrane[(kid, sid)] = sk.cislo(form.get(f"mj_{klic}"), "Množství", kladne=True)
    if not vybrane:
        raise HTTPException(status_code=400, detail="Vyberte položky k objednání.")
    with db.spojeni() as conn:
        st.over_sklad(conn, u, "nakup", "zapis", *{sid for _, sid in vybrane})
        objednavky = nk.z_navrhu(conn, u["email"], vybrane)
    if len(objednavky) == 1:
        return _zpet(f"/nakup/objednavky/{objednavky[0]['cislo']}", "Návrh objednávky vytvořen – zkontrolujte a odešlete")
    return _zpet("/nakup/objednavky?stav=navrh", f"Vytvořeno {len(objednavky)} návrhů objednávek (po dodavatelích a skladech)")


@router.get("/objednavky")
def objednavky(request: Request, stav: str = "otevrene", dodavatel: int = 0, zprava: str = "",
               u=Depends(auth.pravo("nakup", "cteni"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "nakup")
        return _stranka(request, "objednavky.html", u, STR=ctx, stav=stav,
                        objednavky=nk.seznam(conn, stav, dodavatel or None, sklad_ids=ctx["sklad_ids"]),
                        dodavatele=nk.dodavatele(conn, jen_aktivni=False), vybrany_dodavatel=dodavatel, zprava=zprava,
                        **_kontext(u))


@router.get("/objednavky/nova")
def objednavka_nova(request: Request, dodavatel: int = 0, u=Depends(auth.pravo("nakup", "zapis"))):
    with db.spojeni() as conn:
        ctx = _ctx(conn, request, u, "nakup")
        sklady = [x for x in ctx["sklady"] if x["stredisko_id"] in {y["id"] for y in st.pristupna(conn, u, "nakup", "zapis")}]
        return _stranka(request, "objednavka_nova.html", u, sklady=sklady, STR=ctx, vybrany_dodavatel=dodavatel,
                        vybrany_dodavatel_nazev=nk.dodavatel(conn, dodavatel)["nazev"] if dodavatel else "")


@router.post("/objednavky/nova")
async def objednavka_zaloz(request: Request, u=Depends(auth.pravo("nakup", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        st.over_sklad(conn, u, "nakup", "zapis", _cele(f.get("sklad_id"), "sklad"))
        o = nk.zaloz(conn, u["email"], _cele(f.get("dodavatel_id"), "dodavatele"), _cele(f.get("sklad_id"), "sklad"),
                     pozadovany_termin=_datum(f.get("pozadovany_termin")), poznamka=(f.get("poznamka") or "").strip())
    return _zpet(f"/nakup/objednavky/{o['cislo']}", "Objednávka založena – přidejte položky")


@router.get("/objednavky/{cislo}")
def objednavka_detail(request: Request, cislo: str, zprava: str = "", u=Depends(auth.pravo("nakup", "cteni"))):
    with db.spojeni() as conn:
        o = nk.objednavka(conn, cislo)
        ctx = _ctx(conn, request, u, "nakup")
        st.over_sklad(conn, u, "nakup", "cteni", o["sklad_id"])
        pol = nk.polozky(conn, o["id"])
        karty = []                                   # karta se vybírá v okně s hledáním (/api/vyber/karta)
        from .sklad_web import _doprava
        return _stranka(request, "objednavka.html", u, o=o, polozky=pol, karty=karty, STR=ctx,
                        doprava=_doprava(conn, u, objednavka_id=o["id"]),
                        udalosti=nk.udalosti(conn, o["id"]), dnes=dt.date.today(), zprava=zprava, **_kontext(u))


@router.get("/objednavky/{cislo}/tisk")
def objednavka_tisk(request: Request, cislo: str, jazyk: str = "", u=Depends(auth.zvlastni("tisk"))):
    with db.spojeni() as conn:
        prava.over(u, "nakup", "cteni")
        _over_objednavku(conn, u, cislo, "cteni")
        o = nk.objednavka(conn, cislo)
        return _stranka(request, "objednavka_tisk.html", u, o=o, polozky=nk.polozky(conn, o["id"]),
                        firma=nastaveni_firmy.nacti(conn, "firma"), dnes=dt.date.today(),
                        JAZYK_DOKUMENTU=jazyk if jazyk in ("cs", "sk") else None)


@router.post("/objednavky/{cislo}/polozky")
async def objednavka_polozky(request: Request, cislo: str, u=Depends(auth.pravo("nakup", "uprava"))):
    f = await _form(request)
    zmeny = {}
    for k, v in f.items():
        if k.startswith("mj_"):
            pid = int(k[3:])
            zmeny[pid] = (sk.cislo(v, "Množství"), sk.cislo(f.get(f"cena_{pid}"), "Cena"))
    with db.spojeni() as conn:
        _over_objednavku(conn, u, cislo, "uprava")
        nk.uprav_polozky(conn, u["email"], cislo, zmeny)
    return _zpet(f"/nakup/objednavky/{cislo}", "Položky uloženy")


@router.post("/objednavky/{cislo}/polozka")
async def objednavka_pridej(request: Request, cislo: str, u=Depends(auth.pravo("nakup", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over_objednavku(conn, u, cislo, "uprava")
        nk.pridej_polozku(conn, u["email"], cislo, _cele(f.get("karta_id"), "skladovou kartu"),
                          sk.cislo(f.get("mnozstvi_mj"), "Množství", povinne=True, kladne=True),
                          sk.cislo(f.get("cena_mj"), "Cena"))
    return _zpet(f"/nakup/objednavky/{cislo}", "Položka přidána")


@router.post("/objednavky/{cislo}/nastaveni")
async def objednavka_nastaveni(request: Request, cislo: str, u=Depends(auth.pravo("nakup", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over_objednavku(conn, u, cislo, "uprava")
        nk.nastav(conn, u["email"], cislo, _datum(f.get("pozadovany_termin")), _datum(f.get("potvrzeny_termin")),
                  (f.get("poznamka") or "").strip())
    return _zpet(f"/nakup/objednavky/{cislo}", "Uloženo")


@router.post("/objednavky/{cislo}/stav")
async def objednavka_stav(request: Request, cislo: str, u=Depends(auth.prihlaseny)):
    f = await _form(request)
    with db.spojeni() as conn:
        akce = "mazani" if f.get("akce") == "zrusit" else "uprava"
        prava.over(u, "nakup", akce)
        _over_objednavku(conn, u, cislo, akce)
        nk.zmen_stav(conn, u["email"], cislo, f.get("akce"))
    return _zpet(f"/nakup/objednavky/{cislo}", {"odeslat": "Označeno jako odeslané", "zrusit": "Objednávka zrušena",
                                                "uzavrit": "Zbytek uzavřen"}.get(f.get("akce"), ""))


@router.post("/objednavky/{cislo}/prijem/{pid}")
async def objednavka_prijem(request: Request, cislo: str, pid: int, u=Depends(auth.pravo("nakup", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        _over_objednavku(conn, u, cislo, "zapis")
        p, stav = nk.prijmi(conn, u["email"], cislo, pid, sk.cislo(f.get("mnozstvi"), "Přijaté množství", povinne=True,
                                                                     kladne=True),
                            jednotka="ks" if f.get("jednotka") == "ks" else "mj", cena=sk.cislo(f.get("cena"), "Cena"),
                            den=sk.datum(f.get("datum")), doklad=(f.get("doklad") or "").strip(),
                            ks_na_mj=sk.cislo(f.get("ks_na_mj"), "Kusů na jednotku", kladne=True),
                            kurz_rucne=sk.cislo(f.get("kurz"), "Kurz"))
    return _zpet(f"/nakup/objednavky/{cislo}", f"Přijato {sk._fmt(p['kusy'])} ks na sklad" +
                 (" – objednávka je přijatá celá" if stav == "prijata" else ""))


# --- dodavatelé

@router.get("/dodavatele")
def dodavatele(request: Request, vse: str = "", zprava: str = "", u=Depends(auth.pravo("dodavatele", "cteni"))):
    with db.spojeni() as conn:
        return _stranka(request, "dodavatele.html", u, dodavatele=nk.dodavatele(conn, jen_aktivni=not vse), vse=vse,
                        zprava=zprava, **_kontext(u))


@router.get("/dodavatele/novy")
def dodavatel_novy(request: Request, u=Depends(auth.pravo("dodavatele", "zapis"))):
    return _stranka(request, "dodavatel_form.html", u, d=None)


@router.post("/dodavatele/novy")
async def dodavatel_zaloz(request: Request, u=Depends(auth.pravo("dodavatele", "zapis"))):
    f = await _form(request)
    with db.spojeni() as conn:
        d = nk.dodavatel_zaloz(conn, u["email"], nk.dodavatel_data(f))
    return _zpet(f"/nakup/dodavatele/{d['id']}", "Dodavatel založen")


@router.get("/dodavatele/{did}")
def dodavatel_detail(request: Request, did: int, upravit: str = "", zprava: str = "", u=Depends(auth.pravo("dodavatele", "cteni"))):
    with db.spojeni() as conn:
        d = nk.dodavatel(conn, did)
        if upravit and prava.smi(u, "dodavatele", "uprava"):
            return _stranka(request, "dodavatel_form.html", u, d=d)
        karty = conn.execute("SELECT * FROM skladova_karta WHERE dodavatel_id = %s ORDER BY aktivni DESC, kod",
                             (did,)).fetchall()
        return _stranka(request, "dodavatel.html", u, d=d, karty=karty, objednavky=nk.seznam(conn, "", did),
                        zprava=zprava, **_kontext(u))


@router.post("/dodavatele/{did}")
async def dodavatel_uloz(request: Request, did: int, u=Depends(auth.pravo("dodavatele", "uprava"))):
    f = await _form(request)
    with db.spojeni() as conn:
        d = nk.dodavatel_data(f)
        if nk.dodavatel(conn, did)["aktivni"] and not d["aktivni"]:
            prava.over(u, "dodavatele", "mazani")              # vyřazení dodavatele = právo mazání
        nk.dodavatel_uprav(conn, u["email"], did, d)
    return _zpet(f"/nakup/dodavatele/{did}", "Uloženo")
