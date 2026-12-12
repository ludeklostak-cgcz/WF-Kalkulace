"""Výchozí znění právních dokumentů a příloh smluv WOOD FORTE (návrh Claude 12. 12. 2026 – před ostrým použitím
zkontroluje advokát). Texty se v aplikaci upravují (Smlouvy a protokoly → VOP a ochrana údajů, Vzory smluv → Přílohy);
tento soubor je jen výchozí stav při prvním založení.

Formát textu: každý řádek = odstavec (v dokumentu se čísluje), „- “ = odrážka, „# “ = mezititulek.
Zástupné údaje {…}: údaje dodavatele (dod_nazev, dod_sidlo, dod_ico, dod_email, dod_telefon), adresy dokumentů
(vop_url, gdpr_url) a u příloh všechny údaje smlouvy.
pro: vse / osoba (jen spotřebitelé) / firma (jen podnikatelé) – jen štítek pro orientaci v editoru.
"""


def _c(kod, nazev, text, pro="vse"):
    return {"kod": kod, "nazev": nazev, "text": text, "pro": pro}


VOP = [
    _c("uvod", "Úvodní ustanovení",
       "Tyto všeobecné obchodní podmínky (dále jen „VOP“) upravují vzájemná práva a povinnosti mezi společností "
       "{dod_nazev}, se sídlem {dod_sidlo}, IČO {dod_ico} (dále jen „dodavatel“), a jejími zákazníky při výrobě, dodávce "
       "a montáži dřevěných konstrukcí a výrobků, zejména krovů, pergol, carportů, schodišť, dveří, nábytku a akustických "
       "prvků.\n"
       "Zákazníkem je spotřebitel, tedy fyzická osoba, která při uzavírání smlouvy nejedná v rámci své podnikatelské "
       "činnosti nebo samostatného výkonu povolání, nebo podnikatel (dále jen „zákazník“). Ustanovení, která platí jen "
       "pro jednu skupinu zákazníků, jsou v článcích VIII. a IX.\n"
       "VOP jsou nedílnou součástí smlouvy o dílo, kupní smlouvy i rámcové smlouvy uzavřené s dodavatelem. Odchylná "
       "ujednání ve smlouvě mají před VOP přednost."),
    _c("uzavreni", "Poptávka, nabídka a uzavření smlouvy",
       "Na základě poptávky zákazníka zpracuje dodavatel cenovou nabídku. Nabídka je platná po dobu v ní uvedenou, "
       "jinak 14 dnů ode dne jejího odeslání.\n"
       "Smlouva vzniká podpisem písemné smlouvy oběma stranami, případně písemným přijetím nabídky zákazníkem bez "
       "výhrad. Přijetí nabídky s dodatkem nebo odchylkou je novou nabídkou zákazníka.\n"
       "Rozměry a údaje uvedené v nabídce vycházejí z podkladů zákazníka. Ukáže-li zaměření nebo projektová "
       "dokumentace odchylky, upraví dodavatel nabídku a cenu; změnu musí zákazník odsouhlasit."),
    _c("cena", "Cena a platební podmínky",
       "Cena je sjednána ve smlouvě nebo v přijaté nabídce. U plátců DPH se k ceně připočítá DPH v zákonné výši.\n"
       "Není-li ve smlouvě ujednáno jinak, hradí zákazník zálohu ve výši 50 % ceny při uzavření smlouvy; výroba se "
       "zahajuje až po připsání zálohy na účet dodavatele. Zbývající část ceny je splatná podle smlouvy, nejpozději při "
       "předání díla nebo dodání zboží.\n"
       "Faktury jsou splatné do 14 dnů od vystavení, není-li uvedeno jinak. Při prodlení s platbou je dodavatel "
       "oprávněn přerušit plnění do doby zaplacení a požadovat úrok z prodlení v zákonné výši."),
    _c("plneni", "Termíny, součinnost a stavební připravenost",
       "Termíny plnění běží od zaplacení zálohy a odsouhlasení výrobní dokumentace. Dodavatel je oprávněn plnit i před "
       "sjednaným termínem.\n"
       "Zákazník zajistí včas stavební připravenost uvedenou ve smlouvě nebo nabídce, zejména volný a zpevněný příjezd "
       "pro nákladní vozidlo, místo pro složení materiálu, přístup k elektřině a potřebná povolení stavby.\n"
       "Nelze-li z důvodů na straně zákazníka nebo pro nepříznivé počasí (déšť, silný vítr, mráz) plnit, prodlužuje se "
       "termín o dobu překážky. Marný výjezd montážní čety z důvodů na straně zákazníka hradí zákazník."),
    _c("predani", "Předání, převzetí a vlastnické právo",
       "O předání díla nebo dodání zboží sepíší strany předávací protokol nebo dodací list. Drobné vady, které nebrání "
       "užívání, nejsou důvodem k odmítnutí převzetí; dodavatel je odstraní v dohodnuté lhůtě.\n"
       "Nebezpečí škody přechází na zákazníka převzetím. Vlastnické právo k dodaným věcem přechází na zákazníka až "
       "úplným zaplacením ceny."),
    _c("drevo", "Vlastnosti dřeva",
       "Dřevo je přírodní materiál. Výsušné trhliny, změny barvy vlivem slunečního záření, rozdíly v kresbě, suky a "
       "drobné rozměrové změny vlivem vlhkosti jsou přirozenými vlastnostmi dřeva, nikoli vadou.\n"
       "Životnost povrchové úpravy závisí na pravidelné údržbě podle pokynů dodavatele, které zákazník obdrží při předání."),
    _c("vady", "Vady a záruka",
       "Vady je zákazník povinen oznámit dodavateli bez zbytečného odkladu po jejich zjištění, písemně na e-mail "
       "{dod_email} nebo na adresu sídla, s popisem vady a fotodokumentací.\n"
       "Záruční doba je uvedena ve smlouvě. Záruka se nevztahuje na vady způsobené neodbornou údržbou, zásahem třetí "
       "osoby, živelní událostí, přetížením konstrukce nad projektované zatížení ani na přirozené vlastnosti dřeva."),
    _c("spotrebitel", "Zvláštní ustanovení pro spotřebitele",
       "Spotřebitel má práva z vadného plnění v rozsahu a lhůtách podle občanského zákoníku, nejméně 24 měsíců od "
       "převzetí; jde-li o vadu stavby, může je uplatnit do pěti let od převzetí.\n"
       "Reklamaci vyřídí dodavatel bez zbytečného odkladu, nejpozději do 30 dnů od jejího uplatnění, nedohodnou-li se "
       "strany na delší lhůtě, a vydá spotřebiteli potvrzení o uplatnění a vyřízení reklamace.\n"
       "Je-li smlouva uzavřena mimo obchodní prostory dodavatele nebo distančním způsobem, má spotřebitel právo od ní "
       "odstoupit do 14 dnů (u smlouvy o dílo od jejího uzavření, u kupní smlouvy od převzetí zboží). Toto právo nemá u "
       "věcí vyrobených podle jeho požadavků (§ 1837 občanského zákoníku). Požádá-li spotřebitel o zahájení plnění před "
       "uplynutím lhůty, uhradí při odstoupení poměrnou část ceny.\n"
       "Spotřebitel má právo na mimosoudní řešení sporu u České obchodní inspekce (www.coi.cz).", pro="osoba"),
    _c("podnikatel", "Zvláštní ustanovení pro podnikatele",
       "Zákazník – podnikatel přebírá nebezpečí změny okolností podle § 1765 občanského zákoníku; použití § 1799 a § 1800 "
       "občanského zákoníku a obchodních zvyklostí se vylučuje. Obchodní podmínky zákazníka se nepoužijí ani v případě, "
       "že na ně odkazuje.\n"
       "Celková náhrada škody, kterou je dodavatel povinen zákazníkovi uhradit, je omezena výší ceny díla nebo zboží; "
       "to neplatí pro škodu způsobenou úmyslně nebo z hrubé nedbalosti a pro újmu na zdraví.\n"
       "Při prodlení se zaplacením ceny je zákazník povinen zaplatit smluvní pokutu 0,05 % z dlužné částky za každý den "
       "prodlení. Nepřevezme-li zákazník dílo do 10 dnů od výzvy, ačkoli tomu nebrání vada, považuje se dílo za převzaté.",
       pro="firma"),
    _c("osobni", "Ochrana osobních údajů",
       "Dodavatel zpracovává osobní údaje zákazníků a jejich zástupců v souladu s nařízením (EU) 2016/679 (GDPR). "
       "Podrobné informace jsou uvedeny v Zásadách ochrany osobních údajů zveřejněných na {gdpr_url}."),
    _c("zaver", "Závěrečná ustanovení",
       "Právní vztahy se řídí právním řádem České republiky, zejména občanským zákoníkem.\n"
       "Dodavatel může VOP měnit; pro smlouvu platí znění účinné ke dni jejího uzavření. Aktuální znění je zveřejněno "
       "na {vop_url}."),
]

GDPR = [
    _c("spravce", "Kdo vaše údaje zpracovává",
       "Správcem osobních údajů je {dod_nazev}, se sídlem {dod_sidlo}, IČO {dod_ico} (dále jen „správce“). Ve věcech "
       "ochrany osobních údajů nás kontaktujte na e-mailu {dod_email} nebo na adrese sídla."),
    _c("udaje", "Jaké údaje zpracováváme",
       "- identifikační údaje: jméno a příjmení, u podnikatelů název, IČO a DIČ,\n"
       "- kontaktní údaje: adresa, e-mail, telefon,\n"
       "- údaje o zakázce: adresa stavby, poptávka, projektová dokumentace, fotografie místa, nabídky, smlouvy, předávací "
       "protokoly, platby a komunikace,\n"
       "- údaje z webu: obsah formulářů a chatu, technické údaje a cookies podle nastavení vašeho prohlížeče."),
    _c("ucely", "Proč údaje zpracováváme a na jakém základě",
       "- příprava nabídky a uzavření a plnění smlouvy (čl. 6 odst. 1 písm. b) GDPR),\n"
       "- plnění právních povinností, zejména účetních a daňových (čl. 6 odst. 1 písm. c) GDPR),\n"
       "- ochrana našich právních nároků a zasílání obchodních sdělení stávajícím zákazníkům o obdobných výrobcích "
       "(oprávněný zájem, čl. 6 odst. 1 písm. f) GDPR); proti tomu můžete kdykoli vznést námitku,\n"
       "- zasílání novinek a použití fotografií realizace jako reference, jen pokud jste udělili souhlas (čl. 6 odst. 1 "
       "písm. a) GDPR); souhlas lze kdykoli odvolat."),
    _c("doba", "Jak dlouho údaje uchováváme",
       "Údaje ke smlouvě uchováváme po dobu jejího trvání a poté po dobu promlčení práv ze smlouvy a záruky, nejdéle "
       "10 let; účetní a daňové doklady po dobu stanovenou zákonem. Údaje z nerealizované poptávky uchováváme 3 roky. "
       "Údaje zpracovávané na základě souhlasu do jeho odvolání."),
    _c("prijemci", "Komu údaje předáváme",
       "Údaje předáváme jen v nezbytném rozsahu: dopravcům a montážním partnerům, účetní a daňové kanceláři, advokátům, "
       "bankám a poskytovatelům IT služeb (e-mail, cloudové úložiště, účetní a CRM systém), kteří s nimi nakládají jen "
       "podle našich pokynů. Mimo Evropskou unii údaje předáváme jen poskytovatelům, kteří zajišťují ochranu podle GDPR "
       "(standardní smluvní doložky nebo rozhodnutí o odpovídající ochraně)."),
    _c("prava", "Vaše práva",
       "Máte právo na přístup ke svým údajům, jejich opravu, výmaz, omezení zpracování, přenositelnost, právo vznést "
       "námitku a odvolat souhlas. Žádost vyřídíme do jednoho měsíce.\n"
       "Máte také právo podat stížnost u Úřadu pro ochranu osobních údajů (www.uoou.gov.cz)."),
    _c("zaver", "Účinnost",
       "Tyto zásady jsou zveřejněny na {gdpr_url}. Aktualizace zveřejníme na stejném místě."),
]

DOKUMENTY = {
    "vop": {"nazev": "Všeobecné obchodní podmínky", "kratce": "VOP", "clanky": VOP,
            "popis": "Společné pro spotřebitele i podnikatele; rozdíly jsou ve zvláštních článcích. Smlouvy na ně odkazují "
                     "údaji {vop_url}, {vop_verze} a {vop_platnost}."},
    "gdpr": {"nazev": "Zásady ochrany osobních údajů", "kratce": "Ochrana osobních údajů", "clanky": GDPR,
             "popis": "Zveřejňují se jen na webu; smlouvy na ně odkazují údajem {gdpr_url}."},
}


# ---------------------------------------------------------------- výchozí přílohy vzorů smluv
# typ: text = vlastní obsah přílohy (vytiskne se za podpisy) / nabidka = cenová nabídka zakázky (v PDF se vloží celá)
def _pr(kod, druhy, koncepty, poradi, nazev, zadani, text="", typ="text", vychozi=True):
    return {"kod": kod, "druhy": druhy.split(), "koncepty": koncepty.split(), "poradi": poradi, "nazev": nazev,
            "zadani": zadani, "text": text, "typ": typ, "vychozi": vychozi}


PRILOHY = [
    _pr("nabidka", "sod kupni", "osoba firma", 10, "Cenová nabídka",
        "Cenová nabídka ze zakázky (číslo a datum se doplní samy).", typ="nabidka"),
    _pr("formular_odstoupeni", "sod kupni", "osoba", 20, "Vzorový formulář pro odstoupení od smlouvy",
        "Vzorový formulář podle přílohy nařízení vlády č. 363/2013 Sb. pro spotřebitele.",
        "# Oznámení o odstoupení od smlouvy\n"
        "(vyplňte a odešlete jen v případě, že chcete od smlouvy odstoupit)\n"
        "- Adresát: {dod_nazev}, {dod_sidlo}, e-mail: {dod_email}\n"
        "- Oznamuji, že tímto odstupuji od smlouvy č. {cislo_smlouvy} ze dne ……………………\n"
        "- Jméno a příjmení: ……………………………………………\n"
        "- Adresa: ……………………………………………\n"
        "- Datum: ……………………          Podpis: ……………………………"),
    _pr("pripravenost", "sod", "osoba firma", 30, "Stavební připravenost a součinnost objednatele",
        "Seznam toho, co musí objednatel zajistit před příjezdem montážní čety (příjezd, skládka materiálu, elektřina, "
        "stav stavby, povolení), podle stavební připravenosti ze zakázky.",
        "Objednatel zajistí do zahájení montáže:\n{stavebni_pripravenost}\n"
        "Nebude-li stavební připravenost zajištěna, postupuje se podle smlouvy (prodloužení termínu, úhrada marného výjezdu).",
        vychozi=False),
    _pr("cenik_partner", "ramcova", "firma", 10, "Partnerské ceny a podmínky",
        "Přehled partnerských podmínek: cenová hladina, sleva, záloha, splatnost, kreditní limit.",
        "# Partnerské podmínky\n"
        "- Cenová hladina: {cenova_hladina}\n- Sleva z ceníku: {sleva_pct} %\n- Záloha: {zaloha_pct} % z ceny dílčí objednávky\n"
        "- Splatnost faktur: {splatnost_dni} dnů\n- Kreditní limit: {kreditni_limit} Kč\n"
        "Aktuální ceník poskytne dodavatel partnerovi na vyžádání; změny ceníku oznámí nejméně 30 dnů předem."),
]
