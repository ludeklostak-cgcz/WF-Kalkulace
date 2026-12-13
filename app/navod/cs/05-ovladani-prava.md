---
klic: ovladani-prava
nazev: Práva, vlastník karty a koš
nadrazena: ovladani
poradi: 24
stranky: 
---
## Role a práva

Každý uživatel má jednu nebo více **rolí** (Obchodník, Technik, Správce cen, Výroba, Sklad a nákup, Plánovač, Čtenář, Administrátor). Role určuje, které moduly vidíte a co v nich smíte:

- **čtení** – vidět seznam a kartu,
- **zápis** – zakládat nové záznamy,
- **úprava** – měnit údaje, stavy, přidělovat,
- **mazání** – do koše, rušit.

Každé právo má **rozsah**: *Vše* (všechny záznamy), *Středisko* (jen přiřazená střediska) nebo *Jen moje* (kde jste obchodník, technik, řešitel nebo jste záznam založili). Navíc existují **zvláštní práva**: schválení kalkulace, ruční korekce, odeslání nabídky, nákupní ceny a marže, B2B ceny, export, tisk, výjimka brány zálohy… Nastavuje je administrátor ve **Správa → Role a práva**.

## Vlastník karty

**Každá karta má vlastníka** – kdo ji má na starosti. Poptávka: obchodník (a technik), firma a osoba: vlastník, objednávka a přeprava: vlastník, úkol: řešitel.

!!! auto "Aplikace udělá sama"
    Když vlastníka nikdo nezadá, doplní toho, kdo kartu založil (u poptávky nejdřív **výchozího obchodníka** z Nastavení → Firma), jinak administrátora. Vlastníka nejde vymazat.

- **Vlastník (i technik poptávky) má na svou kartu automaticky práva ke správě** – otevřít, upravit, kalkulovat – i když je jeho role nemá. Nezíská tím ale právo kartu přidělit někomu jinému ani ji smazat.
- **Vlastníka mění jen ten, kdo má v modulu „úpravu“ pro všechny záznamy** (rozsah Vše nebo Středisko): v bočním panelu (blok Vlastník), ve formuláři poptávky / firmy nebo hromadně v seznamu poptávek.
- Ve výběru jsou všichni aktivní uživatelé, kteří smějí modul číst.

## Archiv a koš

- **Archiv** – hotové nebo neaktuální poptávky; nepočítají se do přehledů. Vrátit jde kdykoli.
- **Koš** – smazané záznamy (poptávky, firmy, osoby, skladové karty, produkty, úkoly). Zmizí ze seznamů i výběrů. **Koš vidí a obnovuje jen administrátor.**

!!! auto "Aplikace udělá sama"
    Poptávka smazaná do koše zruší své otevřené úkoly a události; obnovení je zase otevře.

**Vysypat koš** (jen administrátor) maže **trvale** – nejde vrátit. Záznamy s doklady (zakázka, odeslaná nabídka, faktura, smlouva, protokol, skladový pohyb, dodavatel v ceníku…) se trvale nesmažou – aplikace je přeskočí a napíše proč. V auditu zůstane, kdo co smazal.
