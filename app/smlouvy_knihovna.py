"""Výchozí knihovna pasáží smluv WOOD FORTE (návrh Claude 12. 12. 2026 – před ostrým použitím zkontroluje advokát).

Pasáž = jeden číslovaný odstavec článku. Smlouvy vznikají ze VZORŮ (VZORY níže: účel = druh × spotřebitel / podnikatel);
každý vzor má v DB vlastní články a vlastní kopie pasáží (smlouva_vzor, smlouva_vzor_pasaz) a upravuje se zvlášť
(Smlouvy → Vzory smluv). Tento soubor je výchozí stav pro založení vzoru a pro tlačítko „Vrátit výchozí text“.

Zástupné údaje ve složených závorkách {…} se doplní z údajů smlouvy (viz UDAJE). Nový řádek = nový odstavec,
řádek začínající „- “ = odrážka.

pro: vse / firma (objednatel podnikatel) / osoba (spotřebitel) – do kterých vzorů pasáž patří.
vychozi = ve smlouvě zapnutá, povinna = nejde vypnout.
"""

DRUHY = {
    "sod": "Smlouva o dílo",
    "kupni": "Kupní smlouva",
    "ramcova": "Rámcová smlouva o spolupráci",
    "dodatek": "Dodatek ke smlouvě",
}

NADPISY = {
    "sod": ("SMLOUVA O DÍLO", "uzavřená podle § 2586 a násl. zákona č. 89/2012 Sb., občanský zákoník, ve znění pozdějších předpisů"),
    "kupni": ("KUPNÍ SMLOUVA", "uzavřená podle § 2079 a násl. zákona č. 89/2012 Sb., občanský zákoník, ve znění pozdějších předpisů"),
    "ramcova": ("RÁMCOVÁ SMLOUVA O SPOLUPRÁCI", "uzavřená podle § 1746 odst. 2 zákona č. 89/2012 Sb., občanský zákoník, ve znění pozdějších předpisů"),
    "dodatek": ("DODATEK č. {cislo_dodatku}", "ke smlouvě č. {puvodni_cislo} ze dne {puvodni_datum}"),
}

# role stran podle druhu smlouvy (pro podpisy a hlavičku)
ROLE = {
    "sod": ("Zhotovitel", "Objednatel"),
    "kupni": ("Prodávající", "Kupující"),
    "ramcova": ("Dodavatel", "Partner"),
    "dodatek": ("Zhotovitel", "Objednatel"),
}

# tvary rolí do textu: (1. pád malým, 2. pád) – {Role1_1}, {Role1_2}, {Role2_1}, {Role2_2}
ROLE_TVARY = {
    "sod": (("zhotovitel", "zhotovitele"), ("objednatel", "objednatele")),
    "kupni": (("prodávající", "prodávajícího"), ("kupující", "kupujícího")),
    "ramcova": (("dodavatel", "dodavatele"), ("partner", "partnera")),
    "dodatek": (("zhotovitel", "zhotovitele"), ("objednatel", "objednatele")),
}

# články v pořadí; „strany“ se vykreslí bez čísel odstavců
CLANKY = {
    "sod": [("strany", "Smluvní strany"), ("predmet", "Předmět smlouvy"), ("misto", "Místo a doba plnění"),
            ("cena", "Cena díla"), ("platby", "Platební podmínky"), ("soucinnost", "Součinnost objednatele a stavební připravenost"),
            ("provadeni", "Provádění díla"), ("predani", "Předání a převzetí díla"), ("vlastnictvi", "Vlastnické právo a nebezpečí škody"),
            ("zaruka", "Odpovědnost za vady a záruka"), ("sankce", "Smluvní pokuty a úroky z prodlení"),
            ("odstoupeni", "Odstoupení od smlouvy"), ("spotrebitel", "Informace pro spotřebitele"),
            ("osobni", "Ochrana osobních údajů"), ("zaver", "Závěrečná ustanovení")],
    "kupni": [("strany", "Smluvní strany"), ("predmet", "Předmět smlouvy"), ("dodani", "Dodání zboží"),
              ("cena", "Kupní cena"), ("platby", "Platební podmínky"), ("prevzeti", "Převzetí zboží"),
              ("vlastnictvi", "Vlastnické právo a nebezpečí škody"), ("zaruka", "Práva z vadného plnění a záruka"),
              ("sankce", "Smluvní pokuty a úroky z prodlení"), ("odstoupeni", "Odstoupení od smlouvy"),
              ("spotrebitel", "Informace pro spotřebitele"), ("osobni", "Ochrana osobních údajů"),
              ("zaver", "Závěrečná ustanovení")],
    "ramcova": [("strany", "Smluvní strany"), ("predmet", "Předmět smlouvy"), ("objednavky", "Dílčí objednávky"),
                ("ceny", "Ceny a platební podmínky"), ("dodani", "Dodání, montáž a převzetí"),
                ("zaruka", "Vady a záruka"), ("klienti", "Ochrana klientů a obchodní spolupráce"),
                ("mlcenlivost", "Mlčenlivost a osobní údaje"), ("trvani", "Doba trvání a ukončení"),
                ("zaver", "Závěrečná ustanovení")],
    "dodatek": [("strany", "Smluvní strany"), ("predmet", "Předmět dodatku"), ("zaver", "Závěrečná ustanovení")],
}

# zástupné údaje → popis do formuláře „Údaje smlouvy“ (druhy, kde se pole zobrazí)
UDAJE = [
    ("dod_nazev", "Zhotovitel / prodávající – název", "vse"),
    ("dod_sidlo", "Sídlo", "vse"),
    ("dod_ico", "IČO", "vse"),
    ("dod_dic", "DIČ", "vse"),
    ("dod_zapis", "Zápis v obchodním rejstříku", "vse"),
    ("dod_jednatel", "Jednající (statutární orgán)", "vse"),
    ("dod_ucet", "Bankovní účet", "vse"),
    ("dod_email", "E-mail pro doručování", "vse"),
    ("dod_telefon", "Telefon", "vse"),
    ("obj_nazev", "Objednatel / kupující – název nebo jméno", "vse"),
    ("obj_adresa", "Sídlo / bydliště", "vse"),
    ("obj_ico", "IČO", "vse"),
    ("obj_dic", "DIČ", "vse"),
    ("obj_narozen", "Datum narození (u fyzické osoby, nepovinné)", "vse"),
    ("obj_zastoupen", "Jednající / kontaktní osoba", "vse"),
    ("obj_email", "E-mail pro doručování", "vse"),
    ("obj_telefon", "Telefon", "vse"),
    ("predmet", "Předmět (název díla / zboží)", "sod kupni dodatek"),
    ("polozky", "Rozsah – položky (každá na řádek)", "sod kupni"),
    ("cislo_nabidky", "Číslo nabídky (příloha č. 1)", "sod kupni"),
    ("datum_nabidky", "Datum nabídky", "sod kupni"),
    ("misto_plneni", "Místo plnění (adresa stavby / dodání)", "sod kupni"),
    ("termin_zahajeni", "Zahájení prací / expedice", "sod kupni"),
    ("termin_dokonceni", "Dokončení a předání díla / dodání", "sod kupni"),
    ("cena_bez_dph", "Cena bez DPH (Kč)", "sod kupni"),
    ("sazba_dph", "Sazba DPH (%)", "sod kupni"),
    ("dph", "DPH (Kč)", "sod kupni"),
    ("cena_s_dph", "Cena včetně DPH (Kč)", "sod kupni"),
    ("platebni_podminky", "Platební podmínky (rozpis plateb)", "sod kupni"),
    ("splatnost_dni", "Splatnost faktur (dní)", "vse"),
    ("stavebni_pripravenost", "Stavební připravenost / co zajišťuje objednatel", "sod"),
    ("zaruka_konstrukce", "Záruka na nosnou konstrukci", "sod kupni"),
    ("zaruka_ostatni", "Záruka na ostatní části a montáž", "sod kupni"),
    ("cenova_hladina", "Cenová hladina / B2B ceník", "ramcova"),
    ("sleva_pct", "Sleva z ceníku (%)", "ramcova"),
    ("zaloha_pct", "Záloha (%)", "ramcova"),
    ("kreditni_limit", "Kreditní limit (Kč)", "ramcova"),
    ("vypovedni_lhuta", "Výpovědní lhůta", "ramcova"),
    ("puvodni_cislo", "Číslo původní smlouvy", "dodatek"),
    ("puvodni_datum", "Datum původní smlouvy", "dodatek"),
    ("cislo_dodatku", "Číslo dodatku", "dodatek"),
    ("zmena_text", "Co se mění (vícepráce, méněpráce, termín…)", "dodatek"),
    ("nova_cena", "Nová cena (text, např. 312 000 Kč bez DPH)", "dodatek"),
    ("novy_termin", "Nový termín", "dodatek"),
    ("mesto_podpisu", "Místo podpisu", "vse"),
]

# ---------------------------------------------------------------- VZORY SMLUV
# Vzor = smlouva pro jeden účel (druh × pro koho). Každý vzor má vlastní články a vlastní sadu pasáží s vlastními
# texty – spotřebitel a podnikatel se upravují zvlášť a navzájem se neovlivňují.
KONCEPTY = {"osoba": "Spotřebitel (fyzická osoba)", "firma": "Podnikatel / firma"}
KONCEPTY_POPIS = {
    "osoba": "Fyzická osoba, která nejedná v rámci svého podnikání – rodinný dům, chata, zahrada. Platí ochrana "
             "spotřebitele: předsmluvní informace, odstoupení do 14 dnů u smlouvy uzavřené mimo provozovnu, reklamace, ČOI.",
    "firma": "Firma, OSVČ při podnikání, developer, stavební firma, obec. Bez ochrany spotřebitele: smluvní pokuty, "
             "omezení náhrady škody, přenesená daňová povinnost, vyloučení některých ustanovení občanského zákoníku.",
}


def _v(kod, druh, koncept, nazev, popis, poradi):
    return {"kod": kod, "druh": druh, "koncept": koncept, "nazev": nazev, "popis": popis, "poradi": poradi}


VZORY = [
    _v("sod_osoba", "sod", "osoba", "Smlouva o dílo – spotřebitel",
       "Výroba a montáž pro soukromou osobu (krov, pergola, carport, schodiště…).", 10),
    _v("kupni_osoba", "kupni", "osoba", "Kupní smlouva – spotřebitel",
       "Dodávka bez montáže pro soukromou osobu (stavebnice krovu, nábytek, dveře).", 20),
    _v("dodatek_osoba", "dodatek", "osoba", "Dodatek – spotřebitel",
       "Změna podepsané smlouvy se spotřebitelem (vícepráce, méněpráce, termín, cena).", 30),
    _v("sod_firma", "sod", "firma", "Smlouva o dílo – podnikatel / firma",
       "Výroba a montáž pro firmu, developera, stavební firmu nebo OSVČ při podnikání.", 10),
    _v("kupni_firma", "kupni", "firma", "Kupní smlouva – podnikatel / firma",
       "Dodávka bez montáže pro firmu nebo podnikatele.", 20),
    _v("ramcova_firma", "ramcova", "firma", "Rámcová smlouva – B2B partner",
       "Dlouhodobá spolupráce s partnerem (stavební firma, architekt, prodejce): partnerské ceny, kredit, dílčí objednávky.", 25),
    _v("dodatek_firma", "dodatek", "firma", "Dodatek – podnikatel / firma",
       "Změna podepsané smlouvy s firmou (vícepráce, méněpráce, termín, cena).", 30),
]

# pasáže, které jsou ve vzoru POVINNÉ, i když v obecné knihovně nejsou (strana smlouvy podle konceptu)
_POVINNE_VE_VZORU = {"strany_objednatel_firma", "strany_objednatel_osoba"}


def clanky_vzoru(druh, koncept):
    return [[k, n] for k, n in CLANKY[druh] if not (k == "spotrebitel" and koncept != "osoba")]


def pasaze_vzoru(druh, koncept):
    """Výchozí pasáže vzoru (druh × koncept) – z knihovny vybere ty pro daný druh a pro všechny / daný koncept."""
    out = []
    for p in PASAZE:
        if druh not in p["druhy"] or p["pro"] not in ("vse", koncept):
            continue
        out.append({"kod": p["kod"], "clanek": p["clanek"], "poradi": p["poradi"], "nazev": p["nazev"], "text": p["text"],
                    "vychozi": p["vychozi"] or p["kod"] in _POVINNE_VE_VZORU,
                    "povinna": p["povinna"] or p["kod"] in _POVINNE_VE_VZORU, "produkty": p["produkty"]})
    return out


def _p(kod, druhy, clanek, poradi, nazev, text, pro="vse", vychozi=True, povinna=False, produkty=()):
    return {"kod": kod, "druhy": druhy.split(), "clanek": clanek, "poradi": poradi, "nazev": nazev, "text": text,
            "pro": pro, "vychozi": vychozi, "povinna": povinna, "produkty": list(produkty)}


PASAZE = [
    # ---------------- smluvní strany (všechny druhy) ----------------
    _p("strany_dodavatel", "sod kupni ramcova dodatek", "strany", 10, "Zhotovitel / prodávající (WOOD FORTE)",
       "{dod_nazev}\nse sídlem {dod_sidlo}\nIČO: {dod_ico}, DIČ: {dod_dic}\nzapsaná v obchodním rejstříku {dod_zapis}\n"
       "jednající: {dod_jednatel}\nbankovní účet: {dod_ucet}\ne-mail: {dod_email}, tel.: {dod_telefon}\n"
       "(dále jen „{Role1}“)", povinna=True),
    _p("strany_objednatel_firma", "sod kupni ramcova dodatek", "strany", 20, "Objednatel – podnikatel (firma)",
       "a\n{obj_nazev}\nse sídlem {obj_adresa}\nIČO: {obj_ico}, DIČ: {obj_dic}\njednající: {obj_zastoupen}\n"
       "e-mail: {obj_email}, tel.: {obj_telefon}\n(dále jen „{Role2}“)", pro="firma"),
    _p("strany_objednatel_osoba", "sod kupni dodatek", "strany", 21, "Objednatel – fyzická osoba (spotřebitel)",
       "a\n{obj_nazev}\nnarozen(a): {obj_narozen}\nbydliště: {obj_adresa}\ne-mail: {obj_email}, tel.: {obj_telefon}\n"
       "(dále jen „{Role2}“)", pro="osoba"),
    _p("strany_spolecne", "sod kupni ramcova", "strany", 30, "Uzavírají smlouvu",
       "uzavírají níže uvedeného dne, měsíce a roku tuto smlouvu (dále jen „smlouva“).", povinna=True),
    _p("strany_spolecne_dodatek", "dodatek", "strany", 30, "Uzavírají dodatek",
       "uzavírají níže uvedeného dne, měsíce a roku tento dodatek ke smlouvě č. {puvodni_cislo} ze dne {puvodni_datum} "
       "(dále jen „smlouva“).", povinna=True),

    # ---------------- SMLOUVA O DÍLO ----------------
    _p("sod_predmet", "sod", "predmet", 10, "Předmět díla",
       "Zhotovitel se zavazuje na svůj náklad a nebezpečí provést pro objednatele dílo „{predmet}“ v rozsahu a provedení "
       "podle cenové nabídky č. {cislo_nabidky} ze dne {datum_nabidky}, která je přílohou č. 1 a nedílnou součástí smlouvy "
       "(dále jen „dílo“), a objednatel se zavazuje dílo převzít a zaplatit zhotoviteli sjednanou cenu.", povinna=True),
    _p("sod_rozsah", "sod", "predmet", 20, "Rozsah díla – položky",
       "Dílo zahrnuje zejména:\n{polozky}"),
    _p("sod_mimo_rozsah", "sod", "predmet", 30, "Co není součástí díla",
       "Součástí díla nejsou práce a dodávky, které nejsou výslovně uvedeny v příloze č. 1, zejména stavební, zednické, "
       "elektroinstalační a klempířské práce, není-li v nabídce uvedeno jinak."),
    _p("sod_pd", "sod", "predmet", 40, "Projektová dokumentace a statika",
       "Dílo bude provedeno podle projektové dokumentace předané objednatelem, popř. podle výrobní dokumentace zhotovitele "
       "odsouhlasené objednatelem. Objednatel odpovídá za správnost a úplnost jím předaných podkladů; zhotovitel je povinen "
       "na zjevné nesprávnosti podkladů objednatele bez zbytečného odkladu upozornit.", vychozi=True),
    _p("sod_zmeny", "sod", "predmet", 50, "Změny díla jen písemně",
       "Změny rozsahu díla (vícepráce a méněpráce) a jejich vliv na cenu a termín musí být sjednány písemným dodatkem "
       "ke smlouvě nebo písemně odsouhlaseným změnovým listem. Bez takové dohody není zhotovitel povinen změnu provést."),

    _p("sod_misto", "sod", "misto", 10, "Místo plnění",
       "Místem provedení díla je {misto_plneni}. Výroba prvků díla probíhá ve výrobně zhotovitele.", povinna=True),
    _p("sod_termin", "sod", "misto", 20, "Termíny",
       "Zhotovitel zahájí provádění díla {termin_zahajeni} a dílo dokončí a předá objednateli {termin_dokonceni}.",
       povinna=True),
    _p("sod_termin_zaloha", "sod", "misto", 30, "Termín běží od zaplacení zálohy",
       "Termíny dle předchozího odstavce se prodlužují o dobu prodlení objednatele se zaplacením zálohy, s poskytnutím "
       "součinnosti nebo se zajištěním stavební připravenosti."),
    _p("sod_termin_pocasi", "sod", "misto", 40, "Počasí a vyšší moc",
       "Brání-li provádění montáže nepříznivé počasí (zejména déšť, sníh, vítr nad 10 m/s, teploty, při nichž nelze "
       "dodržet technologické postupy) nebo jiné okolnosti vylučující odpovědnost, prodlužuje se termín dokončení o dobu "
       "jejich trvání. Zhotovitel o takové skutečnosti objednatele bez zbytečného odkladu informuje."),

    _p("sod_cena", "sod", "cena", 10, "Výše ceny",
       "Cena díla je sjednána dohodou smluvních stran ve výši {cena_bez_dph} Kč bez DPH. K ceně bude připočtena DPH "
       "v zákonné výši, ke dni uzavření smlouvy {sazba_dph} % ({dph} Kč), tj. cena celkem {cena_s_dph} Kč včetně DPH.",
       povinna=True),
    _p("sod_cena_pevna", "sod", "cena", 20, "Cena je pevná",
       "Cena díla je pevná a zahrnuje veškeré náklady zhotovitele na provedení díla v rozsahu dle přílohy č. 1, včetně "
       "dopravy a montáže, jsou-li v příloze uvedeny. Cenu lze změnit pouze písemným dodatkem nebo v případě změny sazby DPH."),
    _p("sod_cena_dph_osoba", "sod", "cena", 30, "Snížená sazba DPH – prohlášení (bydlení)",
       "Objednatel prohlašuje, že dílo je prováděno na stavbě pro bydlení ve smyslu § 48 zákona č. 235/2004 Sb., o dani "
       "z přidané hodnoty, a souhlasí s uplatněním snížené sazby DPH. Pokud by se prohlášení ukázalo nepravdivým, uhradí "
       "objednatel zhotoviteli rozdíl daně včetně případného penále.", pro="osoba", vychozi=False),
    _p("sod_cena_prenesena", "sod", "cena", 40, "Přenesená daňová povinnost (stavební práce pro plátce)",
       "Smluvní strany berou na vědomí, že plnění podléhá režimu přenesení daňové povinnosti podle § 92e zákona o DPH; "
       "daň přizná a zaplatí objednatel jako plátce.", pro="firma", vychozi=False),

    _p("sod_platby", "sod", "platby", 10, "Rozpis plateb",
       "Cena díla bude uhrazena takto:\n{platebni_podminky}", povinna=True),
    _p("sod_faktury", "sod", "platby", 20, "Faktury a splatnost",
       "Platby budou hrazeny na základě zálohových faktur a faktur – daňových dokladů vystavených zhotovitelem se splatností "
       "{splatnost_dni} dní ode dne vystavení na účet zhotovitele uvedený v záhlaví smlouvy. Dnem úhrady je den připsání "
       "částky na účet zhotovitele."),
    _p("sod_zaloha_vyroba", "sod", "platby", 30, "Výroba až po zaplacení zálohy",
       "Zhotovitel není povinen zahájit výrobu ani objednat materiál před připsáním zálohy na svůj účet."),
    _p("sod_pozastaveni", "sod", "platby", 40, "Přerušení prací při prodlení s platbou",
       "Je-li objednatel v prodlení s úhradou kterékoli platby déle než 7 dní, je zhotovitel oprávněn přerušit provádění "
       "díla až do zaplacení; o dobu přerušení se prodlužuje termín dokončení."),

    _p("sod_pripravenost", "sod", "soucinnost", 10, "Stavební připravenost",
       "Objednatel zajistí nejpozději ke dni zahájení montáže stavební připravenost a podmínky pro provádění díla, zejména:\n"
       "{stavebni_pripravenost}", povinna=False),
    _p("sod_soucinnost", "sod", "soucinnost", 20, "Součinnost",
       "Objednatel poskytne zhotoviteli součinnost potřebnou k provedení díla, zejména umožní přístup na místo plnění "
       "v pracovní dny od 7 do 19 hodin, zajistí odběr elektrické energie a vody a místo pro složení materiálu."),
    _p("sod_povoleni", "sod", "soucinnost", 30, "Povolení stavby",
       "Zajištění povolení stavby, ohlášení nebo jiných rozhodnutí potřebných k provedení díla je povinností objednatele, "
       "není-li v příloze č. 1 výslovně uvedeno, že je zajišťuje zhotovitel."),
    _p("sod_nepripravenost", "sod", "soucinnost", 40, "Marný výjezd",
       "Nebude-li v dohodnutém termínu montáže zajištěna stavební připravenost a montáž nebude možné zahájit, je objednatel "
       "povinen uhradit zhotoviteli účelně vynaložené náklady marného výjezdu montážní čety a dopravy."),

    _p("sod_odbornost", "sod", "provadeni", 10, "Odborné provedení",
       "Zhotovitel provede dílo s odbornou péčí, v souladu s platnými právními předpisy, technickými normami a technologickými "
       "postupy výrobců použitých materiálů."),
    _p("sod_subdodavatele", "sod", "provadeni", 20, "Subdodavatelé",
       "Zhotovitel je oprávněn provést část díla, zejména montáž a dopravu, prostřednictvím třetích osob; za jejich plnění "
       "odpovídá, jako by dílo prováděl sám."),
    _p("sod_bozp", "sod", "provadeni", 30, "BOZP a pořádek na místě plnění",
       "Zhotovitel dodržuje na místě plnění předpisy o bezpečnosti a ochraně zdraví při práci a požární ochraně, udržuje "
       "pořádek a po dokončení odveze odpad vzniklý jeho činností, není-li dohodnuto jinak."),
    _p("sod_drevo", "sod", "provadeni", 40, "Vlastnosti dřeva",
       "Objednatel bere na vědomí, že dřevo je přírodní materiál; výsušné trhliny, změny barevného odstínu, pryskyřičné "
       "výrony a mírné tvarové změny v důsledku změn vlhkosti jsou přirozenou vlastností dřeva a nejsou vadou díla, "
       "pokud nemají vliv na jeho statickou funkci a neodporují příslušným normám."),
    _p("sod_foto", "sod", "provadeni", 50, "Fotodokumentace pro reference",
       "Objednatel souhlasí s tím, aby zhotovitel pořídil fotodokumentaci díla a použil ji pro své reference a propagaci, "
       "a to bez uvedení adresy a jména objednatele.", vychozi=True),

    _p("sod_predani", "sod", "predani", 10, "Předávací protokol",
       "Dílo je dokončeno jeho předáním objednateli, o kterém smluvní strany sepíší předávací protokol. V protokolu se "
       "uvedou případné vady a nedodělky a lhůty k jejich odstranění.", povinna=True),
    _p("sod_drobne_vady", "sod", "predani", 20, "Drobné vady nebrání převzetí",
       "Objednatel není oprávněn odmítnout převzetí díla pro ojedinělé drobné vady a nedodělky, které samy o sobě ani ve "
       "spojení s jinými nebrání užívání díla; zhotovitel je odstraní v lhůtě uvedené v předávacím protokolu."),
    _p("sod_fikce_prevzeti", "sod", "predani", 30, "Převzetí užíváním (firma)",
       "Začne-li objednatel dílo užívat nebo na něj navazovat dalšími pracemi bez podpisu předávacího protokolu, má se "
       "za to, že dílo bylo převzato bez vad dnem zahájení užívání.", pro="firma"),
    _p("sod_doplatek_predani", "sod", "predani", 40, "Doplatek při předání",
       "Část ceny splatná při předání díla (viz čl. Platební podmínky) je splatná při podpisu předávacího protokolu, "
       "případně platební kartou nebo převodem na účet zhotovitele v den předání."),

    _p("sod_vlastnictvi", "sod", "vlastnictvi", 10, "Výhrada vlastnictví k materiálu",
       "Vlastnické právo k vyrobeným a dosud nezabudovaným prvkům díla a k dodanému materiálu přechází na objednatele "
       "úplným zaplacením ceny díla."),
    _p("sod_nebezpeci", "sod", "vlastnictvi", 20, "Nebezpečí škody",
       "Nebezpečí škody na díle a na materiálu složeném na místě plnění nese od jeho dodání na místo plnění objednatel, "
       "s výjimkou škod způsobených zhotovitelem."),

    _p("sod_zaruka", "sod", "zaruka", 10, "Záruka za jakost",
       "Zhotovitel poskytuje objednateli záruku za jakost na nosnou dřevěnou konstrukci díla v délce {zaruka_konstrukce} "
       "a na ostatní části díla a montážní práce v délce {zaruka_ostatni}, vždy ode dne předání díla.", povinna=True),
    _p("sod_zaruka_vyluky", "sod", "zaruka", 20, "Na co se záruka nevztahuje",
       "Záruka se nevztahuje na vady způsobené nesprávným užíváním, zanedbáním údržby (zejména obnovy povrchových úprav "
       "podle návodu zhotovitele), mechanickým poškozením, zásahem třetích osob, živelní událostí, nadměrným zatížením "
       "nad rámec projektu a na přirozené vlastnosti dřeva podle článku Provádění díla."),
    _p("sod_reklamace", "sod", "zaruka", 30, "Uplatnění vad",
       "Vady díla uplatní objednatel písemně (i e-mailem) bez zbytečného odkladu po jejich zjištění, s popisem vady "
       "a fotodokumentací. Zhotovitel se k reklamaci vyjádří do 10 pracovních dnů a oprávněnou vadu odstraní v přiměřené "
       "lhůtě dohodnuté s objednatelem."),
    _p("sod_reklamace_osoba", "sod", "zaruka", 40, "Práva spotřebitele z vadného plnění",
       "Práva objednatele – spotřebitele z vadného plnění se řídí příslušnými ustanoveními občanského zákoníku; ustanovení "
       "této smlouvy je neomezují. Jde-li o vadu stavby, může objednatel právo z vadného plnění uplatnit do pěti let od "
       "převzetí díla.", pro="osoba"),
    _p("sod_nahrada_skody_firma", "sod", "zaruka", 50, "Omezení náhrady škody (firma)",
       "Celková výše náhrady škody, kterou je zhotovitel povinen uhradit objednateli v souvislosti se smlouvou, je omezena "
       "výší ceny díla; to neplatí pro škodu způsobenou úmyslně nebo z hrubé nedbalosti a pro újmu na zdraví.",
       pro="firma"),

    _p("sod_pokuta_termin", "sod", "sankce", 10, "Pokuta za prodlení zhotovitele",
       "Bude-li zhotovitel v prodlení s dokončením a předáním díla, zaplatí objednateli smluvní pokutu ve výši 0,05 % "
       "z ceny díla bez DPH za každý den prodlení, nejvýše však 10 % z ceny díla."),
    _p("sod_urok", "sod", "sankce", 20, "Úrok z prodlení objednatele",
       "Bude-li objednatel v prodlení se zaplacením kterékoli platby, je povinen zaplatit zhotoviteli úrok z prodlení ve výši "
       "stanovené nařízením vlády č. 351/2013 Sb."),
    _p("sod_pokuta_platba_firma", "sod", "sankce", 30, "Pokuta za prodlení s platbou (firma)",
       "Vedle úroku z prodlení je objednatel povinen zaplatit zhotoviteli smluvní pokutu ve výši 0,05 % z dlužné částky "
       "za každý den prodlení.", pro="firma"),
    _p("sod_skoda_vedle_pokuty", "sod", "sankce", 40, "Náhrada škody vedle pokuty",
       "Zaplacením smluvní pokuty není dotčen nárok na náhradu škody v rozsahu převyšujícím smluvní pokutu.",
       pro="firma"),

    _p("sod_odstoupeni", "sod", "odstoupeni", 10, "Odstoupení pro podstatné porušení",
       "Každá smluvní strana může od smlouvy odstoupit při jejím podstatném porušení druhou stranou, zejména je-li "
       "objednatel v prodlení s úhradou zálohy déle než 30 dní nebo je-li zhotovitel v prodlení s dokončením díla "
       "déle než 30 dní a nezjedná nápravu ani v dodatečné přiměřené lhůtě."),
    _p("sod_odstoupeni_naklady", "sod", "odstoupeni", 20, "Vypořádání po odstoupení",
       "Odstoupí-li od smlouvy objednatel z jiného důvodu než pro porušení povinností zhotovitelem, uhradí zhotoviteli "
       "cenu již provedené části díla a náklady na materiál a výrobu prvků zhotovených na míru, které nelze jinak využít."),
    _p("sod_odstoupeni_osoba", "sod", "spotrebitel", 40, "Spotřebitel – výroba na míru (§ 1837 OZ)",
       "Byla-li smlouva uzavřena distančním způsobem nebo mimo obchodní prostory, bere objednatel na vědomí, že podle "
       "§ 1837 písm. d) občanského zákoníku nemůže odstoupit od smlouvy o dodávce věci vyrobené podle jeho požadavků; "
       "do zahájení výroby lze smlouvu zrušit dohodou s úhradou již vynaložených nákladů.", pro="osoba"),

    # ---------------- KUPNÍ SMLOUVA ----------------
    _p("kup_predmet", "kupni", "predmet", 10, "Předmět koupě",
       "Prodávající se zavazuje dodat kupujícímu zboží „{predmet}“ podle cenové nabídky č. {cislo_nabidky} ze dne "
       "{datum_nabidky}, která je přílohou č. 1 a nedílnou součástí smlouvy (dále jen „zboží“), a převést na něj vlastnické "
       "právo k zboží; kupující se zavazuje zboží převzít a zaplatit kupní cenu.", povinna=True),
    _p("kup_rozsah", "kupni", "predmet", 20, "Položky zboží", "Zboží tvoří zejména:\n{polozky}"),
    _p("kup_stavebnice", "kupni", "predmet", 30, "Stavebnice bez montáže",
       "Zboží se dodává jako stavebnice připravená k montáži (opracované a označené prvky) bez montáže. Montáž provede "
       "kupující sám nebo prostřednictvím třetí osoby podle montážních výkresů a pokynů prodávajícího; za vady způsobené "
       "montáží prodávající neodpovídá."),

    _p("kup_misto", "kupni", "dodani", 10, "Místo dodání",
       "Zboží bude dodáno na adresu {misto_plneni}, není-li dohodnut osobní odběr ve výrobně prodávajícího.", povinna=True),
    _p("kup_termin", "kupni", "dodani", 20, "Termín dodání",
       "Prodávající dodá zboží {termin_dokonceni}; přesný den dodání oznámí kupujícímu nejméně 3 pracovní dny předem.",
       povinna=True),
    _p("kup_doprava", "kupni", "dodani", 30, "Doprava a vykládka",
       "Kupující zajistí příjezd pro nákladní vozidlo, místo pro složení zboží a obsluhu nebo techniku pro vykládku, "
       "není-li vykládka součástí dodávky dle přílohy č. 1."),
    _p("kup_termin_zaloha", "kupni", "dodani", 40, "Termín běží od zaplacení zálohy",
       "Termín dodání se prodlužuje o dobu prodlení kupujícího se zaplacením zálohy nebo s poskytnutím podkladů potřebných "
       "pro výrobu zboží."),

    _p("kup_cena", "kupni", "cena", 10, "Výše kupní ceny",
       "Kupní cena je sjednána ve výši {cena_bez_dph} Kč bez DPH, k níž bude připočtena DPH v zákonné výši, ke dni uzavření "
       "smlouvy {sazba_dph} % ({dph} Kč), tj. celkem {cena_s_dph} Kč včetně DPH.", povinna=True),
    _p("kup_cena_obsah", "kupni", "cena", 20, "Co cena zahrnuje",
       "Kupní cena zahrnuje zboží a jeho balení; dopravu, je-li uvedena v příloze č. 1."),

    _p("kup_platby", "kupni", "platby", 10, "Rozpis plateb",
       "Kupní cena bude uhrazena takto:\n{platebni_podminky}", povinna=True),
    _p("kup_faktury", "kupni", "platby", 20, "Faktury a splatnost",
       "Platby budou hrazeny na základě zálohových faktur a faktur – daňových dokladů se splatností {splatnost_dni} dní "
       "na účet prodávajícího uvedený v záhlaví smlouvy. Prodávající není povinen zboží expedovat před úhradou splatných plateb."),

    _p("kup_prevzeti", "kupni", "prevzeti", 10, "Dodací list a kontrola",
       "Kupující je povinen zboží při převzetí prohlédnout, zkontrolovat jeho úplnost podle dodacího listu a zjevné vady "
       "nebo poškození uvést v dodacím listu. Podpisem dodacího listu kupující potvrzuje převzetí zboží.", povinna=True),
    _p("kup_skryte_vady", "kupni", "prevzeti", 20, "Skryté vady",
       "Vady, které nebylo možné zjistit při převzetí, oznámí kupující prodávajícímu bez zbytečného odkladu po jejich zjištění."),

    _p("kup_vlastnictvi", "kupni", "vlastnictvi", 10, "Výhrada vlastnictví",
       "Vlastnické právo ke zboží přechází na kupujícího úplným zaplacením kupní ceny (výhrada vlastnického práva)."),
    _p("kup_nebezpeci", "kupni", "vlastnictvi", 20, "Nebezpečí škody",
       "Nebezpečí škody na zboží přechází na kupujícího jeho převzetím, popř. okamžikem, kdy mu prodávající umožní se zbožím "
       "nakládat a kupující je nepřevezme."),

    _p("kup_zaruka", "kupni", "zaruka", 10, "Záruka",
       "Prodávající poskytuje záruku za jakost na nosné konstrukční prvky v délce {zaruka_konstrukce} a na ostatní části "
       "zboží v délce {zaruka_ostatni} ode dne převzetí zboží; záruka se nevztahuje na vady způsobené montáží, nesprávným "
       "skladováním a užíváním, zanedbáním údržby a na přirozené vlastnosti dřeva.", povinna=True),
    _p("kup_zaruka_osoba", "kupni", "zaruka", 20, "Spotřebitel – 24 měsíců",
       "Je-li kupující spotřebitelem, má práva z vadného plnění v rozsahu a lhůtách podle občanského zákoníku, nejméně po dobu "
       "24 měsíců od převzetí zboží; ustanovení smlouvy tato práva neomezují.", pro="osoba"),
    _p("kup_reklamace", "kupni", "zaruka", 30, "Uplatnění reklamace",
       "Reklamaci uplatní kupující písemně nebo e-mailem s popisem vady a fotodokumentací; prodávající ji vyřídí bez "
       "zbytečného odkladu, u spotřebitele nejpozději do 30 dnů."),

    _p("kup_urok", "kupni", "sankce", 10, "Úrok z prodlení",
       "Při prodlení s úhradou je kupující povinen zaplatit úrok z prodlení ve výši stanovené nařízením vlády č. 351/2013 Sb."),
    _p("kup_pokuta_firma", "kupni", "sankce", 20, "Pokuta za prodlení s platbou (firma)",
       "Vedle úroku z prodlení zaplatí kupující smluvní pokutu 0,05 % z dlužné částky za každý den prodlení.", pro="firma"),
    _p("kup_pokuta_dodani", "kupni", "sankce", 30, "Pokuta za prodlení s dodáním",
       "Bude-li prodávající v prodlení s dodáním zboží, zaplatí kupujícímu smluvní pokutu 0,05 % z kupní ceny bez DPH za "
       "každý den prodlení, nejvýše 10 % z kupní ceny."),

    _p("kup_odstoupeni", "kupni", "odstoupeni", 10, "Odstoupení pro podstatné porušení",
       "Smluvní strany mohou od smlouvy odstoupit při jejím podstatném porušení, zejména při prodlení kupujícího s úhradou "
       "zálohy déle než 30 dní nebo při prodlení prodávajícího s dodáním déle než 30 dní."),
    _p("kup_odstoupeni_osoba", "kupni", "spotrebitel", 40, "Spotřebitel – zboží vyrobené na míru (§ 1837 OZ)",
       "Byla-li smlouva uzavřena distančním způsobem nebo mimo obchodní prostory, bere kupující na vědomí, že nemůže odstoupit "
       "od smlouvy o dodávce zboží vyrobeného podle jeho požadavků (§ 1837 písm. d) občanského zákoníku).", pro="osoba"),

    # ---------------- RÁMCOVÁ SMLOUVA B2B ----------------
    _p("ram_predmet", "ramcova", "predmet", 10, "Rámec spolupráce",
       "Předmětem smlouvy je úprava podmínek, za kterých bude dodavatel na základě dílčích objednávek partnera vyrábět "
       "a dodávat dřevěné konstrukce a výrobky (zejména krovy, pergoly, carporty, schodiště a truhlářské výrobky), "
       "případně zajišťovat jejich montáž, projektovou dokumentaci a statické posouzení.", povinna=True),
    _p("ram_nezavazuje", "ramcova", "predmet", 20, "Bez povinnosti odběru",
       "Smlouva nezakládá povinnost partnera objednat ani povinnost dodavatele přijmout určitý objem plnění."),
    _p("ram_objednavka", "ramcova", "objednavky", 10, "Dílčí objednávka",
       "Dílčí smlouva vzniká písemným (i e-mailovým) přijetím cenové nabídky dodavatele partnerem nebo potvrzením objednávky "
       "partnera dodavatelem. Dílčí smlouva musí obsahovat alespoň předmět, cenu, termín a místo dodání.", povinna=True),
    _p("ram_prednost", "ramcova", "objednavky", 20, "Přednost ujednání",
       "Ujednání dílčí smlouvy mají přednost před touto smlouvou; v ostatním se dílčí smlouvy řídí touto smlouvou."),
    _p("ram_podklady", "ramcova", "objednavky", 30, "Podklady od partnera",
       "Partner odpovídá za správnost rozměrů a podkladů předaných dodavateli; výrobu na míru zahájí dodavatel po jejich "
       "odsouhlasení partnerem."),
    _p("ram_ceny", "ramcova", "ceny", 10, "Ceny pro partnera",
       "Ceny jednotlivých dodávek se stanoví podle ceníku dodavatele pro cenovou hladinu „{cenova_hladina}“ se slevou "
       "{sleva_pct} %, není-li v dílčí smlouvě dohodnuto jinak.", povinna=True),
    _p("ram_platby", "ramcova", "ceny", 20, "Záloha a splatnost",
       "Není-li v dílčí smlouvě uvedeno jinak, uhradí partner zálohu ve výši {zaloha_pct} % ceny před zahájením výroby; "
       "zbývající část ceny je splatná na základě faktury se splatností {splatnost_dni} dní."),
    _p("ram_limit", "ramcova", "ceny", 30, "Kreditní limit",
       "Dodavatel poskytuje partnerovi kreditní limit {kreditni_limit} Kč; při jeho překročení nebo při prodlení s platbou "
       "je dodavatel oprávněn požadovat platbu předem a pozastavit rozpracované dodávky."),
    _p("ram_urok", "ramcova", "ceny", 40, "Prodlení s platbou",
       "Při prodlení s úhradou zaplatí partner úrok z prodlení podle nařízení vlády č. 351/2013 Sb. a smluvní pokutu "
       "0,05 % z dlužné částky za každý den prodlení."),
    _p("ram_dodani", "ramcova", "dodani", 10, "Dodání",
       "Místo a termín dodání stanoví dílčí smlouva. Převzetí potvrdí partner nebo jím určená osoba na dodacím listu; "
       "nebezpečí škody přechází převzetím."),
    _p("ram_montaz", "ramcova", "dodani", 20, "Montáž",
       "Montáž provádí partner, není-li v dílčí smlouvě sjednáno, že ji provede dodavatel; v takovém případě o předání "
       "sepíší strany předávací protokol."),
    _p("ram_zaruka", "ramcova", "zaruka", 10, "Záruka",
       "Dodavatel poskytuje partnerovi záruku za jakost v délce uvedené v dílčí smlouvě, jinak 24 měsíců od převzetí; "
       "na nosné konstrukce krovů montované dodavatelem 25 let a na pergoly a carporty montované dodavatelem 15 let."),
    _p("ram_reklamace", "ramcova", "zaruka", 20, "Reklamace koncových zákazníků",
       "Reklamace koncových zákazníků partnera vyřizuje partner; dodavatel mu poskytne součinnost a vady dodaných výrobků "
       "odstraní v rozsahu své odpovědnosti."),
    _p("ram_klienti", "ramcova", "klienti", 10, "Klient zůstává partnerovi",
       "Dodavatel nebude bez souhlasu partnera přímo oslovovat koncové zákazníky, které mu partner v rámci spolupráce "
       "předal, ani jim nabízet výrobky za jiných podmínek. Klient i prodejní cena zůstávají v rukou partnera."),
    _p("ram_reference", "ramcova", "klienti", 20, "Reference a značka",
       "Partner smí v propagaci uvádět, že spolupracuje s dodavatelem (WOOD FORTE); dodavatel smí uvádět partnera jako "
       "referenci. Použití log druhé strany je možné po jejím souhlasu."),
    _p("ram_mlcenlivost", "ramcova", "mlcenlivost", 10, "Mlčenlivost",
       "Smluvní strany zachovají mlčenlivost o obchodních podmínkách, cenách a know-how druhé strany i po skončení smlouvy."),
    _p("ram_gdpr", "ramcova", "mlcenlivost", 20, "Osobní údaje zákazníků",
       "Osobní údaje koncových zákazníků předává partner dodavateli jen v rozsahu nutném pro dodávku (jméno, adresa "
       "stavby, kontakt). Dodavatel je zpracovává jako samostatný správce pro účely plnění a oprávněných zájmů."),
    _p("ram_trvani", "ramcova", "trvani", 10, "Doba trvání",
       "Smlouva se uzavírá na dobu neurčitou. Každá strana ji může vypovědět i bez udání důvodu s výpovědní lhůtou "
       "{vypovedni_lhuta}, která začíná běžet prvním dnem měsíce následujícího po doručení výpovědi.", povinna=True),
    _p("ram_trvani_dilci", "ramcova", "trvani", 20, "Dokončení dílčích smluv",
       "Dílčí smlouvy uzavřené před skončením smlouvy se dokončí podle této smlouvy."),

    # ---------------- DODATEK ----------------
    _p("dod_predmet", "dodatek", "predmet", 10, "Co se mění",
       "Smluvní strany se dohodly na této změně smlouvy:\n{zmena_text}", povinna=True),
    _p("dod_cena", "dodatek", "predmet", 20, "Nová cena",
       "Cena se v souvislosti se změnou mění a nově činí {nova_cena}."),
    _p("dod_termin", "dodatek", "predmet", 30, "Nový termín",
       "Termín dokončení a předání se mění na {novy_termin}."),

    # ---------------- osobní údaje (sod, kupní) ----------------
    _p("gdpr", "sod kupni", "osobni", 10, "Zpracování osobních údajů",
       "Zhotovitel zpracovává osobní údaje objednatele (identifikační a kontaktní údaje, adresu místa plnění) za účelem "
       "plnění smlouvy, plnění právních povinností a ochrany svých oprávněných zájmů po dobu nezbytnou k těmto účelům, "
       "nejdéle 10 let od skončení smlouvy. Podrobnosti a práva subjektu údajů jsou uvedeny na "
       "www.wood-forte.cz/ochrana-osobnich-udaju."),

    # ---------------- závěrečná ustanovení ----------------
    _p("zaver_pravo", "sod kupni ramcova", "zaver", 10, "Rozhodné právo",
       "Smlouva se řídí právním řádem České republiky, zejména občanským zákoníkem.", povinna=True),
    _p("zaver_zmeny", "sod kupni ramcova", "zaver", 20, "Změny jen písemně",
       "Smlouvu lze měnit pouze písemnými, vzestupně číslovanými dodatky podepsanými oběma smluvními stranami."),
    _p("zaver_doruceni", "sod kupni ramcova", "zaver", 30, "Doručování e-mailem",
       "Písemnosti se doručují na e-mailové adresy uvedené v záhlaví smlouvy; za doručené se považují dnem odeslání, "
       "neobdrží-li odesílatel zprávu o nedoručení."),
    _p("zaver_spory_osoba", "sod kupni", "spotrebitel", 70, "Mimosoudní řešení sporů a dozor (ČOI)",
       "Spotřebitel má právo na mimosoudní řešení spotřebitelského sporu u České obchodní inspekce (www.coi.cz), "
       "Štěpánská 15, 120 00 Praha 2. Dozor nad dodržováním povinností z ochrany spotřebitele vykonává Česká obchodní "
       "inspekce.", pro="osoba"),
    _p("zaver_zastoupeni_firma", "sod kupni ramcova dodatek", "zaver", 45, "Oprávnění k podpisu (firma)",
       "Osoba podepisující smlouvu za {Role2_2} prohlašuje, že je k jejímu podpisu oprávněna.", pro="firma"),
    _p("zaver_vop_firma", "sod kupni ramcova", "zaver", 55, "Všeobecné obchodní podmínky (firma)",
       "Ve věcech smlouvou výslovně neupravených se použijí Všeobecné obchodní podmínky {Role1_2} zveřejněné na "
       "www.comfort-group.cz ve znění účinném ke dni uzavření smlouvy; odchylná ujednání smlouvy mají přednost.",
       pro="firma", vychozi=False),
    _p("zaver_vylouceni_firma", "sod kupni ramcova", "zaver", 50, "Vyloučení ustanovení OZ (firma)",
       "Smluvní strany vylučují použití § 1765, § 1766, § 1799 a § 1800 občanského zákoníku a obchodních zvyklostí; "
       "§ 2050 občanského zákoníku se nepoužije.", pro="firma"),
    _p("zaver_prilohy", "sod kupni", "zaver", 60, "Přílohy",
       "Nedílnou součástí smlouvy je příloha č. 1 – cenová nabídka č. {cislo_nabidky}.", povinna=True),
    _p("zaver_vyhotoveni", "sod kupni ramcova dodatek", "zaver", 70, "Vyhotovení a účinnost",
       "Smlouva nabývá platnosti a účinnosti dnem podpisu oběma smluvními stranami. Je vyhotovena ve dvou stejnopisech, "
       "z nichž každá strana obdrží jeden; podepíší-li ji strany elektronicky, vzniká v jednom elektronickém vyhotovení.",
       povinna=True),
    _p("zaver_vule", "sod kupni ramcova dodatek", "zaver", 80, "Prohlášení stran",
       "Smluvní strany prohlašují, že si smlouvu přečetly, souhlasí s jejím obsahem a na důkaz své svobodné a vážné vůle "
       "připojují své podpisy."),
    # ---------------- INFORMACE PRO SPOTŘEBITELE (jen vzory pro fyzickou osobu) ----------------
    _p("spotr_informace", "sod kupni", "spotrebitel", 10, "Předsmluvní informace",
       "{Role2} potvrzuje, že mu {Role1_1} před uzavřením smlouvy srozumitelně poskytl informace podle § 1811 a § 1820 "
       "občanského zákoníku, zejména o své totožnosti a kontaktních údajích, hlavních vlastnostech plnění, celkové ceně "
       "včetně daní a nákladů na dopravu, způsobu platby a plnění, právech z vadného plnění a záruce a o podmínkách "
       "odstoupení od smlouvy.", pro="osoba", povinna=True),
    _p("spotr_odstoupeni_sod", "sod", "spotrebitel", 20, "Odstoupení do 14 dnů (smlouva mimo provozovnu)",
       "Je-li smlouva uzavírána mimo obchodní prostory zhotovitele (např. v bydlišti objednatele nebo na místě stavby) "
       "nebo distančním způsobem (e-mailem, poštou), má objednatel právo od ní odstoupit bez udání důvodu ve lhůtě "
       "14 dnů ode dne uzavření smlouvy (§ 1829 občanského zákoníku), nejde-li o případ podle § 1837 občanského zákoníku. "
       "Lhůta je zachována, odešle-li objednatel oznámení o odstoupení v jejím průběhu na adresu sídla zhotovitele nebo "
       "na e-mail {dod_email}; může k tomu využít vzorový formulář uvedený v této smlouvě.", pro="osoba"),
    _p("spotr_odstoupeni_kup", "kupni", "spotrebitel", 20, "Odstoupení do 14 dnů (smlouva mimo provozovnu)",
       "Je-li smlouva uzavírána mimo obchodní prostory prodávajícího nebo distančním způsobem, má kupující právo od ní "
       "odstoupit bez udání důvodu ve lhůtě 14 dnů ode dne převzetí zboží (§ 1829 občanského zákoníku), nejde-li o případ "
       "podle § 1837 občanského zákoníku. Lhůta je zachována, odešle-li kupující oznámení o odstoupení v jejím průběhu na "
       "adresu sídla prodávajícího nebo na e-mail {dod_email}; může k tomu využít vzorový formulář uvedený v této smlouvě. "
       "Zboží vrátí kupující na své náklady do 14 dnů od odstoupení.", pro="osoba"),
    _p("spotr_zahajeni", "sod", "spotrebitel", 30, "Zahájení prací před uplynutím lhůty",
       "Objednatel výslovně žádá, aby zhotovitel začal s plněním (zaměření, výrobní dokumentace, objednání materiálu) "
       "ještě před uplynutím lhůty pro odstoupení. Odstoupí-li poté od smlouvy, uhradí zhotoviteli poměrnou část ceny za "
       "plnění poskytnuté do okamžiku odstoupení (§ 1834 občanského zákoníku).", pro="osoba"),
    _p("spotr_vraceni", "sod kupni", "spotrebitel", 50, "Vrácení plateb po odstoupení",
       "Odstoupí-li {Role2_1} od smlouvy, vrátí mu {Role1_1} přijaté peněžní prostředky do 14 dnů od doručení odstoupení "
       "stejným způsobem, jakým je přijal, po odečtení nároků podle smlouvy a zákona.", pro="osoba"),
    _p("spotr_reklamacni_rad", "sod kupni", "spotrebitel", 60, "Reklamační řád",
       "Vady lze uplatnit písemně na e-mailu {dod_email} nebo na adrese sídla; {Role1_1} vydá potvrzení o přijetí "
       "reklamace a vyřídí ji bez zbytečného odkladu, nejpozději do 30 dnů od jejího uplatnění, nedohodnou-li se strany "
       "na delší lhůtě.", pro="osoba"),
    _p("spotr_formular", "sod kupni", "spotrebitel", 80, "Vzorový formulář pro odstoupení",
       "Vzorový formulář pro odstoupení od smlouvy (vyplňte a odešlete jen v případě, že chcete od smlouvy odstoupit):\n"
       "- Adresát: {dod_nazev}, {dod_sidlo}, e-mail: {dod_email}\n"
       "- Oznamuji, že tímto odstupuji od smlouvy č. {cislo_smlouvy} ze dne ……………\n"
       "- Jméno a příjmení: ……………………………, adresa: ……………………………\n"
       "- Datum a podpis: ……………………………", pro="osoba"),

    _p("zaver_dodatek_ostatni", "dodatek", "zaver", 10, "Ostatní beze změny",
       "Ostatní ustanovení smlouvy, která nejsou tímto dodatkem dotčena, zůstávají beze změny.", povinna=True),
]

ZARUKA = {   # výchozí záruky podle výrobku (konstrukce, ostatní) – Luděk: krovy 25 let, pergoly a carporty 15 let
    "krov": ("25 let", "24 měsíců"),
    "pergola": ("15 let", "24 měsíců"),
    "carport": ("15 let", "24 měsíců"),
}
ZARUKA_VYCHOZI = ("24 měsíců", "24 měsíců")
