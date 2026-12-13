---
klic: zakazky
nazev: Zakázky
poradi: 70
stranky: /zakazky, /zakazky/:id
---
Zakázka **Z-RR-NNNN** vzniká **automaticky**, když klient přijme nabídku. Navazuje na poptávku a přijatou verzi kalkulace.

![Seznam zakázek](/static/navod/zakazky.png)

![Stavy zakázky](/static/navod/zakazka-stavy.svg)

## Brána zálohy

!!! warning "Pozor"
    Dokud není **záloha uhrazená**, nejde zakázku posunout dál, plánovat termíny ani rezervovat materiál. Výjimku (s důvodem) nebo ruční zápis zálohy dělá jen administrátor.

!!! auto "Aplikace udělá sama"
    Uhrazenou zálohovou fakturu z iDokladu spáruje se zakázkou (kód OWF, číslo zakázky nebo poptávky v čísle objednávky) a zakázku otevře – přejde do *Příprava výroby*.

## Karta zakázky

- **Stav a termíny** – výroba, expedice, „materiál k dispozici od“; hlavní středisko.
- **Materiál** – rezervace ze skladu zakázky (volné kusy), výdej rezervace.
- **Výroba** – operace a časy (zatím odhadem), zdroj podle operace, hotové operace.
- **Faktury** – vystavit zálohu, doplatek, daňový doklad (iDoklad).
- **Smlouvy a protokoly** – smlouva o dílo / kupní, dodatek, dodací list, předávací protokol.
- **Doprava** – přepravy se součtem nákladů.
- **Montáž** – montáž a poptávka montáže četám (viz kapitola *Montáže a čety*).

## Vlastník

Vlastník zakázky je obchodník poptávky. Změníte ho v bočním panelu (mění obchodníka poptávky).
