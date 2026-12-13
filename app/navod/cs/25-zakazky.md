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
- **Reklamace a servis** – případy k zakázce (viz kapitola *Reklamace a servis*).
- Nahoře tlačítka **Data zakázky** a **Nahrát soubory** ([Data zakázek](/navod/k/data)) a **E-mail klientovi**
  ([Odesílání e-mailů](/navod/k/email)).

## Vyhodnocení zakázky

Kdo má právo **Nákupní ceny a marže**, vidí u zakázky sekci **Vyhodnocení – kalkulace a skutečnost** a přehled všech
zakázek v menu Zakázky → **Vyhodnocení zakázek**.

| Skupina nákladů | Skutečnost se bere z |
|---|---|
| Materiál | výdejů ze skladu do zakázky (nákupní ceny) |
| Montáž na stavbě a cestovné | montáží – skutečná cena, jinak sjednaná |
| Doprava materiálu | přeprav – skutečná cena, jinak sjednaná |
| Výroba v dílně, služby, ostatní | kalkulace (zvlášť se neeviduje) |

Výnos je **vyfakturovaná částka bez DPH**; dokud se nefakturuje, počítá se s cenou kalkulace. Částky v EUR se
přepočtou kurzem ČNB.

!!! tip "Tip"
    Vyhodnocení je tak přesné, jak přesná je evidence: vydávejte materiál do zakázky, u montáže a přepravy zapište
    skutečnou cenu. Šedé částky v tabulce jsou převzaté z kalkulace.

## Vlastník

Vlastník zakázky je obchodník poptávky. Změníte ho v bočním panelu (mění obchodníka poptávky).
