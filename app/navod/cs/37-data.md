---
klic: data
nazev: Data zakázek a nahrávání souborů
poradi: 15
stranky: /data*, /nahrat*
---
Soubory k zakázkám (fotky, zaměření, projekty, smlouvy…) jsou na sdíleném Google Disku firmy, ale **pracuje se s nimi jen
přes aplikaci**. Do složek na Disku uživatelé přímo nechodí – tak je jasné, kdo co nahrál a kdo k čemu má přístup.

## Nahrát soubory

1. Menu **Data → Nahrát soubory** (nebo tlačítko *Nahrát soubory* u zakázky či poptávky).
2. Vyberte **zakázku** a **složku** – nabízí se jen složky, kam máte právo nahrávat. Při volbě *automaticky* jdou
   CAD soubory do projektové dokumentace, mračna bodů do dat ze zaměření a ostatní do vaší hlavní složky
   (technik zaměření, výroba montáž…).
3. Chcete-li soubory do **vlastní složky** (např. *Varianta B*, *Revize 2*), zvolte konkrétní podsložku (ne
   *automaticky*) a pak buď vyberte existující složku v poli **Do složky**, nebo napište název do pole **Nová
   složka** – založí se s prvním souborem a další soubory půjdou do ní.
4. Přetáhněte soubory (víc najednou). Velké soubory se nahrávají po částech, vidíte průběh.

!!! auto "Aplikace udělá sama"
    Uloží soubor do složky obchodního případu (*007_WOOD_FORTE / výrobek / Klient – OWF-…*), zapíše ho k přílohám
    poptávky a do historie („Nahrán soubor … → 02 Projektová dokumentace / Varianta B“). Založení nové složky
    se zapíše do historie jednou.

## Data zakázek

Menu **Data → Data zakázek** ukáže zakázky a podsložky, ke kterým máte přístup. Kliknutím otevřete složku, soubor se
otevře nebo stáhne přes aplikaci. Kdo má právo mazat, přesune soubor nebo vlastní složku (i s obsahem) do koše Disku
(správce je 30 dní obnoví). Samotné podsložky 01–07 smazat nejde.

- **Nová složka** – uvnitř podsložky (kam smíte nahrávat) založíte vlastní složku; jde vnořit až 6 úrovní. Název bez
  znaků \ / : * ? " < > |.
- **Nahrát sem** – nahrávání rovnou do složky, kterou máte otevřenou.

## Hromadné stažení (ZIP)

- **Stáhnout vše (ZIP)** na hlavní stránce zakázky – všechny podsložky, ke kterým máte přístup.
- **Stáhnout celou složku (ZIP)** – otevřená složka i se všemi složkami pod ní.
- **Stáhnout vybrané (ZIP)** – zaškrtněte soubory a složky (zaškrtávátko v hlavičce vybere vše).

ZIP zachová strukturu složek. Najednou jde stáhnout nejvýš 3 000 souborů a 8 GB; u větších zakázek stahujte po
složkách. Stažení se zapíše do historie poptávky.

| Podsložka | Co do ní patří |
|---|---|
| 01 Poptávka a podklady klienta | fotky a podklady od klienta, e-maily |
| 02 Projektová dokumentace | výkresy, projekty (ArchiCAD, Revit, DWG…), statika |
| 03 Nabídky a kalkulace | PDF nabídek |
| 04 Smlouvy a protokoly | podepsané smlouvy, protokoly, dodací listy |
| 05 Výroba a montáž | fotky z výroby a montáže (i od čety z portálu) |
| 06 Reklamace a servis | fotky k reklamacím a servisu |
| 07 Data ze zaměření | data a fotky ze zaměření (i tlačítko *Vyfotit* u poptávky) |

## Kdo kam smí

Práva se nastavují ve **Správa → Role a práva** po podsložkách (*Data – Projektová dokumentace* atd.): čtení =
vidět a stahovat, zápis = nahrávat, mazání = mazat. Rozsah *Jen moje* = jen zakázky, kde je uživatel obchodníkem,
technikem nebo je založil.

!!! tip "Tip"
    Pro externí projektanty je připravená role **Projektant**: nahrává a maže projektovou dokumentaci, čte data ze
    zaměření a podklady klienta. Nabídky, smlouvy ani ceny nevidí.
