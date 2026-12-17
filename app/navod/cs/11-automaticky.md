---
klic: automaticky
nazev: Co aplikace dělá sama
poradi: 35
stranky: 
---
Přehled všech automatických kroků. Když se vám zdá, že „se něco stalo samo“, tady najdete proč.

## Obchod

| Když… | …aplikace sama |
|---|---|
| přijde **poptávka z formuláře na webu** (Tally) | založí nebo najde zákazníka (IČO → ARES, jinak e-mail), založí poptávku se zdrojem *formulář*, uloží přílohy, spočítá vzdálenost z nejbližší provozovny (Praha 9 – Vinoř / Rýmařov), Claude přečte přílohy a popis a doplní prázdné parametry, spočítá **kalkulaci V1**, pošle oznámení e-mailem, založí **úkol řešiteli poptávek**; neúplné poptávce pošle klientovi e-mail s návodem, co doplnit |
| přijde zpráva z **chatu na webu** | zákazník, přepis chatu na kartě firmy (Komunikace) a ve Firmy → Chaty z webu, úkol |
| zadáte **IČO** | dotáhne název, DIČ, sídlo, právní formu a datum vzniku z ARES; neplatné IČO označí upozorněním |
| změníte **parametry** poptávky | kalkulaci přepočítá; upozorní, když se verze liší od aktuálních parametrů |
| **schválíte kalkulaci** | přidělí kód obchodního případu **OWF-RR-NNNN**, založí úkol obchodníkovi „odeslat nabídku V… klientovi“, připraví složku obchodního případu na Google Disku (*007_WOOD_FORTE / výrobek / Klient – OWF-…* s podsložkami 01–07), PDF nabídky do *03 Nabídky a kalkulace* |
| kliknete **Připravit nabídku** | založí nabídku NWF-RR-NNNN, Claude napíše oslovení a úvod, doplní parametry, rozsah, termín, platby a DPH |
| **pošlete nabídku e-mailem** z aplikace (nebo označíte *Odesláno jinak*) | uloží PDF nabídky k přílohám, nabídku uzamkne, poptávka → *Nabídka odeslána*, e-mail zapíše do komunikace firmy |
| nabídka **odejde klientovi** | založí vlastníkovi poptávky úkol **ozvat se klientovi k nabídce** (spokojenost, zájem o spolupráci) s termínem za 5 pracovních dnů, navázaný na nabídku, firmu a osobu (pravidlo *Úkol ozvat se klientovi po odeslání nabídky*, lze vypnout nebo změnit lhůtu ve Správa → Pravidla) |
| **pošlete smlouvu k podpisu** | přiloží PDF smlouvy (s cenovou nabídkou), smlouva → *Odeslaná k podpisu* (uzamčená) |
| označíte **Výhra** 👍 | poptávka → *Vyhráno*, nabídka → *Přijatá*, vznikne **zakázka Z-RR-NNNN** ve stavu *Čeká na zálohu* |
| označíte **Prohra** 👎 | poptávka → *Prohráno* s důvodem, nabídky → *Odmítnuté* (koncepty *Zrušené*), otevřené úkoly a události k poptávce a nabídkám se zruší; zaškrtnutý klient → **nezajímavý** (štítek, firma neaktivní, upozornění u nové poptávky); bez jiných otevřených obchodů se klientovi **vypne lustrace CRIBIS** |
| přesunete poptávku **do koše** | zruší její otevřené úkoly a události (obnovení je vrátí) |
| karta nemá **vlastníka** | doplní zakladatele / výchozího obchodníka / administrátora |

## Zakázky, výroba, sklad

| Když… | …aplikace sama |
|---|---|
| je **záloha uhrazena** (iDoklad, Make každé ráno + hodinová synchronizace faktur) | zakázka přejde z *Čeká na zálohu* do *Příprava výroby*; od té chvíle jde plánovat a rezervovat materiál |
| zakázku **zařadíte do fronty** | spočítá plán výroby s konečnou kapacitou zdrojů, svátky podle země střediska, upozorní na chybějící časy, materiál a expedici po termínu |
| **podepíšete dodací list** na tabletu | uloží PDF k zakázce, pošle e-mail klientovi, zakázka → *Převzato klientem* |
| **podepíšete předávací protokol** | uloží PDF, pošle e-mail, zakázka → *Dokončeno* |
| **odešlete objednávku** dodavateli e-mailem | přiloží PDF objednávky, návrh → *Odeslaná* |
| nahrajete **soubor** (Nahrát soubory, přílohy, fotky) | uloží ho do správné podsložky obchodního případu na Google Disku, zapíše do historie |
| přijmete zboží **v EUR** | přepočte kurzem ČNB ke dni nákupu; při výpadku ČNB nabídne ruční kurz |
| stornujete zakázku | zruší její rezervace materiálu |

## Montáže, reklamace a servis

| Když… | …aplikace sama |
|---|---|
| **poptáte montáž** | seřadí čety podle vzdálenosti od stavby a osloví první e-mailem a SMS s odkazem do portálu |
| četa **neodpoví do lhůty** nebo **odmítne** | osloví další četu v pořadí; když nepřijme nikdo, založí úkol s vysokou prioritou |
| četa **přijme** montáž | zruší ostatní výzvy, založí událost *Montáž* v kalendáři, pošle e-mail zakladateli a obchodníkovi |
| zapíšete **reklamaci spotřebitele** | nastaví lhůtu 30 dnů a v přehledu hlídá reklamace s 5 a méně dny i po lhůtě; konec záruky dopočítá z předávacího protokolu |
| přidělíte reklamaci / servis **četě** | pošle jí e-mail a SMS s odkazem do portálu, kde zapíše hlášení a fotky |

## Komunikace

| Když… | …aplikace sama |
|---|---|
| každých 5 minut | zpracuje frontu SMS a e-mailů, načte poštu ze zapnutých schránek Microsoft 365 (jen e-maily přiřaditelné k firmě/osobě nebo s P-/OWF-/Z- v předmětu), synchronizuje kalendáře s Outlookem |
| odešlete **SMS** mimo 8:00–18:00 nebo o víkendu/svátku | podrží ji do nejbližší povolené chvíle (svátky ČR, u +421 SR); připojí podpis firmy |
| klient odpoví **STOP** | odhlásí číslo z obchodních sdělení |
| úkol má **připomenutí** | pošle e-mail / SMS v nastavený čas |
| odešlete **e-mail z aplikace** | připojí váš podpis, pošle ho z vaší schránky (jinak ze společné s odpovědí na vás) a zapíše do Firmy → E-maily |

!!! warning "Pozor"
    Automatické kroky se zapisují do **Historie** záznamu (boční panel) jako uživatel *aplikace* nebo *formular*. Když něco nesedí, podívejte se tam jako první.
