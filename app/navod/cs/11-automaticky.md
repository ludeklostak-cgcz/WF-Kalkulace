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
| **schválíte kalkulaci** | přidělí kód obchodního případu **OWF-RR-NNNN**, založí úkol obchodníkovi „odeslat nabídku V… klientovi“, připraví složku na Disku (rok / klient / „kód – výrobek“ / 01–03) |
| kliknete **Připravit nabídku** | založí nabídku NWF-RR-NNNN, Claude napíše oslovení a úvod, doplní parametry, rozsah, termín, platby a DPH |
| označíte **Odesláno klientovi** | uloží PDF nabídky k přílohám, nabídku uzamkne, poptávka → *Nabídka odeslána* |
| označíte **Klient přijal** | poptávka → *Vyhráno*, nabídka → *Přijatá*, vznikne **zakázka Z-RR-NNNN** ve stavu *Čeká na zálohu* |
| přesunete poptávku **do koše** | zruší její otevřené úkoly a události (obnovení je vrátí) |
| karta nemá **vlastníka** | doplní zakladatele / výchozího obchodníka / administrátora |

## Zakázky, výroba, sklad

| Když… | …aplikace sama |
|---|---|
| je **záloha uhrazena** (iDoklad, Make každé ráno + hodinová synchronizace faktur) | zakázka přejde z *Čeká na zálohu* do *Příprava výroby*; od té chvíle jde plánovat a rezervovat materiál |
| zakázku **zařadíte do fronty** | spočítá plán výroby s konečnou kapacitou zdrojů, svátky podle země střediska, upozorní na chybějící časy, materiál a expedici po termínu |
| **podepíšete dodací list** na tabletu | uloží PDF k zakázce, pošle e-mail klientovi, zakázka → *Převzato klientem* |
| **podepíšete předávací protokol** | uloží PDF, pošle e-mail, zakázka → *Dokončeno* |
| přijmete zboží **v EUR** | přepočte kurzem ČNB ke dni nákupu; při výpadku ČNB nabídne ruční kurz |
| stornujete zakázku | zruší její rezervace materiálu |

## Komunikace

| Když… | …aplikace sama |
|---|---|
| každých 5 minut | zpracuje frontu SMS a e-mailů, načte poštu ze zapnutých schránek Microsoft 365 (jen e-maily přiřaditelné k firmě/osobě nebo s P-/OWF-/Z- v předmětu), synchronizuje kalendáře s Outlookem |
| odešlete **SMS** mimo 8:00–18:00 nebo o víkendu/svátku | podrží ji do nejbližší povolené chvíle (svátky ČR, u +421 SR); připojí podpis firmy |
| klient odpoví **STOP** | odhlásí číslo z obchodních sdělení |
| úkol má **připomenutí** | pošle e-mail / SMS v nastavený čas |

!!! warning "Pozor"
    Automatické kroky se zapisují do **Historie** záznamu (boční panel) jako uživatel *aplikace* nebo *formular*. Když něco nesedí, podívejte se tam jako první.
