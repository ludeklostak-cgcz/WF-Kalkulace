---
klic: kalkulace
nazev: Kalkulace
poradi: 50
stranky: /poptavky/:id/kalkulace/:id, /kalkulace, /kontrola, /poptavky/:id/porovnani
---
Kalkulace počítá cenu výrobku (krov, pergola, carport, schodiště, dveře, stoly a lavice, postele, akustika) z parametrů poptávky a z ceníku materiálu a práce. Výpočty odpovídají původním maticím na korunu.

![Hlavní čísla kalkulace](/static/navod/kalkulace-cisla.png)

## Verze a varianty

- **Verze** (V1, V2…) – každý přepočet po schválení je nová verze. Schválená verze je uzavřená.
- **Varianta** – souběžná nabídka jiného řešení (např. *bez izolace*, *Buk*). **Nová varianta…** začne jako kopie, parametry pak upravíte u poptávky a přepočítáte.
- Každá verze si drží **své vstupy** – úprava jedné varianty nezmění jinou. Když se aktuální parametry poptávky od verze liší, uvidíte upozornění s tlačítkem **Přepočítat s aktuálními parametry**.

![Stavy kalkulace](/static/navod/kalkulace-stavy.svg)

## Tlačítka

![Akce kalkulace](/static/navod/kalkulace-akce.png)

| Skupina | Tlačítko | Co udělá |
|---|---|---|
| Postup | Přepočítat | nový výpočet s aktuálními parametry a ceníkem |
| | Schválit kalkulaci | uzavře verzi (právo Schválení); viz [Co aplikace dělá sama](/navod/k/automaticky) |
| | Připravit nabídku / Nabídka NWF-… | dokument pro klienta ([Nabídky](/navod/k/nabidky)) |
| | Poslat klientovi e-mailem / Odesláno jinak / Klient přijal | e-mail s PDF nabídky z aplikace ([Odesílání e-mailů](/navod/k/email)), posun obchodu, u přijetí vznikne zakázka |
| Dokumenty | PDF nabídky, PDF grafické | rychlé PDF z kalkulace |
| | Ekonomické zhodnocení | **interní** PDF: náklady, zisk, marže, práce, materiál pro objednávku – nepředávat klientovi |
| Verze a varianty | Nová verze z této / Nová varianta… | kopie se stejnými korekcemi a texty |
| | Zamítnout variantu… | s důvodem; zamítnutá verze nejde upravit, schválit ani poslat; jde vrátit |
| | Porovnat s … | rozdíl dvou verzí po řádcích |

## Úpravy kalkulace (jen neschválená verze)

- **Kalkulace (interní)** – řádky po sekcích (materiál, práce, služby, doprava…). Sloupec **Zahrnout** Ano/Ne vypne řádek (vypnuté řezivo se odečte z objemu).
- **Ruční korekce** (právo Korekce) – změna množství nebo ceny řádku **s povinným důvodem**; přenáší se do dalších verzí.
- **Koeficienty sekcí** – přirážka po sekcích.
- **Vlastní položky** – cokoli mimo kalkulační matici (název, popis, množství, MJ, cena, náklad). Jdou do nabídky, PDF i zakázky.
- **Nabídka pro klienta** – položky a texty nabídky; ručně upravený text se po změně obsahu nahradí s upozorněním.

!!! auto "Aplikace udělá sama"
    Hlídá **nesmyslné vstupy** (záporná množství → řádek 0 a kontrola), minimální zisk malé zakázky, texty nabídky jen z toho, co je v ceně. Když výpočet narazí na něco k posouzení, kalkulace je **Ke kontrole** (červeně) s důvodem.

## Kontrola a schválení

**Kalkulace → Kontrola a schválení** je fronta: *Ke kontrole* (musí posoudit technik), *Koncepty*, *Schválené* (čekají na odeslání).
