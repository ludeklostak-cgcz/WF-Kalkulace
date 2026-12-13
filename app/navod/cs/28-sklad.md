---
klic: sklad
nazev: Sklad a nákup
poradi: 85
stranky: /sklad, /sklad/*, /nakup*
---
## Sklad

Sklady jsou dva: **Rýmařov** (Kč) a **Snina** (EUR). Přepínač střediska v hlavičce omezí, co vidíte.

**Skladová karta** – kód, název, kategorie, rozměry, nákupní jednotka a kusy na ni (paleta, balení), váha, dodavatel a dodací lhůta v týdnech, minimální zásoba po skladech, odkaz na produkt a obrázek, pro které výrobky se hodí.

**Pohyby**: počáteční stav, **příjem** (v nákupních jednotkách nebo kusech, cena za MJ nebo kus), **výdej do zakázky**, **převod** mezi sklady, **inventura**.

!!! auto "Aplikace udělá sama"
    Oceňuje sklad **váženým průměrem** nákupních cen; příjem v EUR přepočte kurzem ČNB ke dni nákupu. Výroba nákupní ceny nevidí.

## Nákup

- **Co objednat** – potřeba po kartě a skladu v čase: stav + otevřené objednávky − rezervace zakázek (podle plánu výroby), minimální zásoba. Sloupec **Objednat nejpozději do** = potřeba − dodací lhůta; pozdě je červeně. Návrh je v celých nákupních jednotkách.
- **Objednávky OBJ-RR-NNNN** – z výběru vznikne jedna objednávka na dodavatele a sklad. Stavy: návrh → odeslaná → potvrzená → částečně přijatá → přijatá (zrušení, uzavření zbytku). Tlačítko **Odeslat dodavateli e-mailem** pošle objednávku s PDF z aplikace a návrh označí jako odeslaný; tisk zůstává v Sestavách.
- **Příjem proti objednávce** – po položkách, i částečný; pohyb nese číslo objednávky a dodací list.
- **Dodavatelé** = firmy se vztahem *Dodavatel* (záložka Nákup na kartě firmy).
