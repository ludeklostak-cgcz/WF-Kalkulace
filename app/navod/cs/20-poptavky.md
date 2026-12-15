---
klic: poptavky
nazev: Poptávky
poradi: 40
stranky: /poptavky, /poptavky/nova, /poptavky/z-emailu*, /poptavky/:id, /poptavky/:id/chat, /poptavky/:id/prilohy*
---
Poptávka je první krok každé zakázky. Má číslo **P-RR-NNNN** (např. P-26-0012) a po schválení kalkulace i kód obchodního případu **OWF-RR-NNNN**.

## Jak poptávka vznikne

1. **Formulář na webu** – vznikne sama (viz [Co aplikace dělá sama](/navod/k/automaticky)).
2. **E-mail** – Poptávky → **Z e-mailu (Claude)**: vložte text e-mailu a přílohy, Claude navrhne zákazníka a parametry, vy návrh zkontrolujete a potvrdíte.
3. **Ručně** – **Nová poptávka**: zadejte IČO nebo e-mail zákazníka (neznámý se založí, u IČO z ARES), produkt a zdroj.

## Detail poptávky

![Hlavička poptávky](/static/navod/poptavka-hlava.png)

- **Stavy** – řada tlačítek pod jménem. Do poznámky napište proč (hlavně u Prohráno / Zrušeno).
- **Vyfotit** – na tabletu fotí přímo do příloh (druh *Foto ze zaměření*); fotky se před odesláním zmenší.
- **Archivovat / koš** – vpravo nahoře.
- **Kalkulace** – tabulka verzí, tlačítko **Nová verze kalkulace**, import vyplněné matice (.xlsx).
- Záložky: **Zadání** (zákazník, místo, termín, zdroj, vlastník – obchodník a technik, popis od klienta), **Parametry** výrobku, **Části střechy** (jen krov), **Přílohy**, **Úkoly**, **Historie**.

!!! ty "Musíte udělat vy"
    Zkontrolovat a doplnit parametry. Prázdný počet montážníků = **bez montáže na stavbě**, prázdné km = **bez dopravy čety**, krytina „Zatím nevím“ = krytina se **nepočítá**. Kalkulace obsahuje jen to, co klient poptává a vy vyplníte.

## Přílohy

Nahrání souborů (výkresy, statika, fotky, zaměření, e-maily), náhled PDF a obrázků, stažení. **Claude umí přílohy rozebrat** a navrhnout parametry (u krovu i části střechy z projektové dokumentace) – návrh potvrzujete vy. Odeslané PDF nabídky se ukládá samo a nejde smazat.

## Obchodník a technik

Obchodník je **vlastník poptávky**. Technik je druhý odpovědný (kalkulace). Oba mají na poptávku automaticky práva ke správě. Měnit je smí jen ten, kdo upravuje všechny poptávky (viz [Práva, vlastník karty a koš](/navod/k/ovladani-prava)).

## Chat s Claudem

U poptávky Claude zná zadání, parametry a kalkulaci. Zeptejte se třeba „co v poptávce chybí?“ nebo „navrhni parametry podle přílohy“. Navržené změny se provedou až po potvrzení.

## Statický posudek (Statika)

Záložka **Statika** na poptávce objedná statický posudek v aplikaci **Statika** (statika.comfort-group.cz).
Tlačítko **Objednat statický posudek** pošle údaje o klientovi, místo stavby a sněhovou oblast. U **carportu a
pergoly s pultovou nebo plochou střechou** pošle celou sestavu z rozměrů kalkulace – Statika založí a provázaně
spočte krokve, nosný trám, sloupy a patky (u pásků kloubové sloupy, u zemních vrutů bez patek). U sedlové a valbové
střechy a u krovu pošle prvky z předběžné statiky kalkulace (rozpětí, sklon, průřezy). Statik posudek dopočítá
a ověří.

- Stav posudku a prvků se sem vrací sám (případně tlačítko **Načíst stav ze Statiky**).
- U sestavy se ukáže, kolik jejích prvků vyhovuje, a odkaz na její souhrn ve Statice (cesta zatížení od
  střechy po patky).
- Po ověření statikem se **statický výpočet** a **výkres sestavy (DXF)** uloží k přílohám poptávky (druh
  Statika) a na Disk do složky 02 Projektová dokumentace.
- Když se kalkulace změní, **Poslat aktualizované údaje** projekt ve Statice aktualizuje – sestavu přepočte
  s novými rozměry (průřez zadaný statikem zůstane), u jednotlivých prvků nové přidá a existující nemění.
