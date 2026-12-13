---
klic: montaze
nazev: Montáže a čety
poradi: 96
stranky: /montaze*, /zdroje/:id
---
Montáž **MO-RR-NNNN** patří k zakázce. Aplikace ji poptá u montážních čet **po řadě od nejbližší** ke stavbě
a hlídá, jestli četa odpověděla včas.

## Postup

1. V detailu zakázky v sekci **Montáž** klikněte na **Nová montáž**. Místo, termín, počet dní a lidí a rozsah
   prací se předvyplní ze zakázky a kalkulace. Doplňte **pokyny pro četu** a **cenu montáže** (montuje se za
   sjednanou cenu, ne podle hodin).
2. Na kartě montáže je seznam čet seřazený podle **vzdálenosti** jejich výchozího místa od stavby. Zaškrtněte, koho
   poptat, případně upravte pořadí, a klikněte na **Poptat vybrané čety po řadě**.
3. Četa dostane **e-mail a SMS** s odkazem. Na odkazu montáž **přijme** (s datem nástupu) nebo **odmítne**.
4. Když četa odmítne nebo neodpoví do lhůty, jde výzva **další četě** v pořadí.
5. Po přijetí je montáž **Potvrzená** a v kalendáři vznikne událost **Montáž**.
6. Četa v portálu (nebo vy na kartě) označí **zahájení** a **dokončení** s hlášením a fotkami.

!!! auto "Aplikace udělá sama"
    Spočítá vzdálenosti čet, osloví vždy jen jednu četu, po lhůtě (výchozí **2 pracovní dny**, víkendy a svátky se
    nepočítají) osloví další, po přijetí zruší ostatní výzvy a založí událost v kalendáři. Zahájení montáže posune
    zakázku do stavu **Montáž**, dokončení do stavu **Dokončeno**. Když nepřijme nikdo, založí vám úkol.

!!! tip "Tip"
    Domluvili jste montáž po telefonu? Použijte **Přiřadit četu napřímo**. Když vám četa zavolá místo kliknutí na
    odkaz, zapište její odpověď u výzvy (**zapsat odpověď za ni**).

## Stavy montáže

| Stav | Význam |
|---|---|
| Příprava | Montáž je založená, zatím nikdo nebyl osloven. |
| Poptávka u čet | Jedna četa je oslovená a aplikace čeká na odpověď. |
| Nikdo nepřijal | Všechny vybrané čety odmítly nebo neodpověděly – oslovte další nebo přiřaďte napřímo. |
| Potvrzeno | Četa přijala, termín nástupu je potvrzený. |
| Probíhá | Četa je na stavbě. |
| Dokončeno | Hotovo, hlášení a fotky jsou u montáže. |

## Čety

Četa je zdroj druhu **Montážní četa** (Montáže → Čety → Nová četa). Pro poptávku potřebuje **výchozí místo**
a **e-mail nebo telefon**. Můžete ji propojit s firmou v CRM (fakturace) a zvolit **jazyk** zpráv a portálu
(čeština / slovenština). Lhůtu na odpověď změníte ve Správa → Pravidla → *Lhůta čety na odpověď*.

## Portál čet

Čety mají vlastní jednoduchý portál na adrese **/portal** (funguje i v mobilu):

- **Přihlášení bez hesla** – četa zadá svůj e-mail a dostane odkaz platný 30 minut. Odkaz z výzvy ji přihlásí rovnou.
- Četa vidí jen **svoje** výzvy, přijaté montáže a přidělené servisní zásahy.
- **Kontakt na klienta** a pokyny vidí až po přijetí montáže, interní poznámky nikdy.
- V portálu montáž přijme / odmítne, označí zahájení a dokončení a nahraje fotky.

!!! warning "Pozor"
    Když četa ztratí telefon nebo s ní skončíte spolupráci, otevřete kartu čety a klikněte na **Odhlásit z portálu
    všude**, případně četu vyřaďte (neaktivní).
