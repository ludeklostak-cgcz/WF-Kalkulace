---
klic: ovladani-obrazovka
nazev: Rozložení obrazovky
nadrazena: ovladani
poradi: 21
stranky: 
---
![Rozložení obrazovky](/static/navod/obrazovka.png)

## Levé menu

Moduly aplikace (Přehled, Úkoly a kalendář, Poptávky, Kalkulace, Firmy, Prodej a ceníky, SMS a marketing, Zakázky, Smlouvy a protokoly, Faktury, Sklad, Nákup, Logistika, Výroba, Číselníky, Správa). Kliknutím na šipku se modul rozbalí na podmoduly. Úplně dole je **Sbalit menu** – menu se zúží na ikony a obsah dostane víc místa. Na tabletu a telefonu se menu otevírá tlačítkem ☰ vlevo nahoře.

Vidíte jen moduly, ke kterým máte práva (viz [Práva, vlastník karty a koš](/navod/k/ovladani-prava)).

## Hlavička

| Prvek | K čemu je |
|---|---|
| **Středisko** (Všechna střediska / Rýmařov / Snina) | Filtruje sklad, zakázky, výrobu a nákup podle provozu. Obchod (firmy, poptávky, kalkulace) je společný. |
| **Hodiny** (jen když něco běží nebo doběhlo) | Úlohy na pozadí – viz níže. |
| **? Popisky** | Návod (<kbd>F1</kbd>), zapnutí/vypnutí šedých vysvětlivek, znovuzobrazení zavřených upozornění. |
| **Kolečko se jménem** | Váš účet: **Můj profil a podpis** (jméno, funkce, mobil a fotka do nabídek, podpis v e-mailech) a jazyk aplikace. |
| **Odhlásit** | Ikona vpravo. |

## Úlohy na pozadí (hodiny v hlavičce)

Dlouhé akce běží **na pozadí** a vy mezitím pracujete dál – nemusíte čekat na stránce:

- Claude čte **poptávku z e-mailu** nebo **přílohy poptávky**,
- Claude píše **nabídku** (příprava nabídky, „Přepsat texty Claudem“),
- Claude píše nebo upravuje **článek VOP / zásad GDPR** a **přílohu smlouvy či vzoru**,
- **překlad aplikace a návodu** do slovenštiny,
- **přesun souborů na Google Disk**.

Po spuštění se v hlavičce objeví modré **točící se hodiny** s počtem běžících úloh. Když úloha doběhne, hodiny
**zezelenají** a nabídka se sama rozbalí: tlačítkem **Zobrazit** otevřete výsledek (návrh poptávky, nabídku,
článek…), křížkem hlášku skryjete. Chyba se ukáže přímo v nabídce hodin (např. „Claude neodpověděl – zkuste
znovu“). Stejnou akci nelze spustit dvakrát současně – druhé kliknutí jen ukáže, že už běží.

## Drobečková navigace

Nad nadpisem stránky je cesta (Přehled › Poptávky › P-26-0001). Každý díl je odkaz zpět.

## Boční panel „Historie a souvislosti“

Na každé **kartě záznamu** (poptávka, kalkulace, firma, osoba, zakázka, úkol, nabídka, smlouva, protokol, objednávka, přeprava, skladová karta, produkt) je u pravého okraje panel:

![Boční panel](/static/navod/panel.png)

- **Vlastník** – kdo má kartu na starosti; kdo má právo, může ho tu změnit (viz [Práva, vlastník karty a koš](/navod/k/ovladani-prava)).
- **Historie** – kdo, kdy a co se záznamem udělal (založení, změny polí, stavy, schválení…). Ukazuje 12 posledních, pod nimi **Zobrazit vše**.
- **Souvislosti** – přímé odkazy na navázané záznamy v jiných modulech. U všeho, co patří k obchodnímu případu
  (poptávka, kalkulace, nabídka, zakázka, smlouva, montáž, reklamace i úkol k nim), vidíte vždy **celý případ**:
  firmu a kontaktní osobu a pak kroky od nejdál pokročilého – zakázka, nabídky, kalkulace, poptávka – a dál smlouvy,
  protokoly, montáže, reklamace, faktury, přepravy, úkoly a e-maily. Každý záznam je v panelu jen jednou.
- U úkolu je nahoře skupina **Navázáno na** – záznam, ke kterému úkol patří (např. nabídka, ke které se máte klientovi
  ozvat).
- Tlačítkem **Úkol k tomuto záznamu** v panelu založíte úkol rovnou navázaný na otevřený záznam (a tím i na firmu
  a obchodní případ).

Obě části jdou rozbalit a sbalit, celý panel zavřete šipkou nahoře (zůstane úzký pruh). **Aplikace si stav pamatuje pro váš účet.** Na menší obrazovce je panel jen pruh u okraje – kliknutím se vysune.

## Claude

Tlačítko **Claude** vpravo dole je na **každé stránce**. Na detailu záznamu (firma, osoba, zakázka, úkol, nabídka,
smlouva, montáž, reklamace, servis, přeprava, objednávka, skladová karta…) vidí jeho údaje a souvislosti; jinde
umí dohledat firmy, poptávky, zakázky, nabídky, úkoly i skladové karty a ukázat vaše úkoly.

Co poradí, to umí **na vaši výzvu i provést** – jen ho o to požádejte („doplň telefon…“, „založ mi úkol na pátek…“,
„zapiš poznámku, že klient volal“). Claude změnu jen **navrhne** a vy ji potvrdíte tlačítkem **Provést**
(nebo **Zamítnout**). Umí:

- **upravit údaje záznamu** – kontakty a poznámky firmy a osoby, místo, termín a popis poptávky, termíny a poznámku
  zakázky, termíny, rozsah a pokyny montáže, údaje reklamace / servisu a přepravy, popisy skladové karty,
- **založit úkol** s řešitelem a termínem, navázaný na záznam (a přes něj na firmu a obchodní případ),
- **zapsat poznámku do historie** poptávky, zakázky, montáže, reklamace, servisu, přepravy nebo objednávky.

Provést smí jen ten, kdo by změnu mohl udělat i ručně (právo úpravy v modulu, u úkolů právo zakládat úkoly).
Každá provedená změna je v historii záznamu s poznámkou „navrhl Claude“ a jménem toho, kdo ji potvrdil.
Konverzace k záznamu je **společná pro tým**, mimo záznam je jen vaše; smažete ji odkazem pod zprávami.

U **poptávky a kalkulace** je Claude se znalostí kalkulace: navrhuje i změny parametrů, části střechy,
korekce řádků, koeficienty a texty nabídky – také jen tlačítkem **Provést**.
