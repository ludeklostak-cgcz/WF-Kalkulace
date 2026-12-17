---
klic: nabidky
nazev: Nabídky
poradi: 55
stranky: /nabidky, /nabidky/:id
---
Nabídka **NWF-RR-NNNN** je dokument pro klienta (Word a PDF) ze **schválené** kalkulace, podle šablony výrobku.

## Postup

1. U schválené kalkulace klikněte **Připravit nabídku**. Claude napíše oslovení, úvod a popis řešení (chvíli to trvá).
2. Projděte záložky nabídky:
   - **Položky a ceny** – položky z kalkulace (V1, V2…), vlastní položky, DPH;
   - **Dopis klientovi** – oslovení, úvod, řešení;
   - **Technické parametry**, **Rozsah dodávky** (v ceně / není v ceně, stavební připravenost), **Termín a podmínky** (platby).
   Červené číslo u záložky = nevyplněná pole.
3. Na nabídce dejte **Poslat klientovi** – otevře se okno s předvyplněným příjemcem, předmětem a textem, PDF nabídky je
   v příloze. Zkontrolujte a **Odeslat**. Viz [Odesílání e-mailů z aplikace](/navod/k/email).
4. Když jste nabídku předali jinak (osobně, poštou), označte ji na nabídce tlačítkem **Odesláno jinak**.
5. Až se klient rozhodne, dejte na nabídce **Výhra** 👍 (zeleně – poptávka je vyhraná a vznikne zakázka; jde až
   u odeslané nabídky) nebo **Prohra** 👎 (červeně). U prohry vyberte důvod (cena, termín, konkurence, klient
   nereaguje, odložil záměr, technicky nevyhovuje, jiný) a připište poznámku; zaškrtnutím **Označit klienta jako
   nezajímavého** dostane firma štítek „nezajímavý“, přepne se na neaktivní a u jeho další poptávky se ukáže
   upozornění. Volba je předvyplněná, jen když klient nemá jinou otevřenou poptávku ani zakázku. Označení zrušíte
   na kartě firmy tlačítkem **Zrušit označení**; nezajímavé firmy najdete v seznamu firem volbou *jen nezajímaví*.
   Když klient nemá jinou otevřenou poptávku, nabídku ani rozběhnutou zakázku, prohra mu zároveň **vypne automatickou
   lustraci CRIBIS** (volba Lustrace v Kredit a platby), aby se zbytečně nečerpal kredit.

!!! auto "Aplikace udělá sama"
    - Do Word nabídky doplní **údaje firmy** z Nastavení → Firma (patička, kontakty, e-mail pro reklamace)
      a **barevné logo** (Nastavení → Logo firmy – barevné).
    - V úvodu nabídky je podpis toho, **kdo nabídku zpracoval** – jméno, funkce a fotka z jeho profilu
      (Můj profil a podpis), dole jeho e-mail a mobil. Kdo fotku nemá, má podpis bez fotky.

Kalkulace slouží jen k výpočtu a schválení – odesílání a přijetí nabídky se dělá na nabídce. (Výjimka: výrobky bez
šablony nabídky, např. Rodinný dům a Jiné, kde je nabídkou PDF z kalkulace – tam jsou tato tlačítka u kalkulace.)

!!! auto "Aplikace udělá sama"
    Po odeslání uloží PDF nabídky k přílohám poptávky, nabídku **uzamkne** (už nejde měnit) a e-mail zapíše do komunikace
    firmy (Komunikace → Vše u klienta). Poptávka přejde do stavu *Nabídka odeslána* a vlastník poptávky dostane úkol
    **ozvat se klientovi** k nabídce (za 5 pracovních dnů).

## Nabídka pro Slovensko (v eurech)

> ⚙ **Aplikace udělá sama:** když je místo stavby na Slovensku (slovenské PSČ nebo „Slovensko“ v adrese), případně
> – bez místa stavby – sídlo klienta na Slovensku (i DIČ SK), připraví nabídku **v eurech, se slovenskou DPH a ve
> slovenštině**. Ceny z kalkulace (v Kč) přepočte kurzem ČNB ke dni přípravy navýšeným o přirážku na kurzové riziko
> (Správa → Pravidla → Nabídky pro Slovensko (EUR), výchozí 2 %) a zaokrouhlí na celá eura. Kurz se v nabídce zafixuje.

V záložce **Položky a ceny** je rámeček **Měna a DPH**: ukazuje použitý kurz (ČNB, datum, přirážka). U konceptu tu
můžete měnu přepnout (Kč – česká DPH / € – slovenská DPH) nebo zadat vlastní kurz a kliknout **Přepočítat ceny** –
ceny se znovu přepočtou z kalkulace. Ruční volba platí i při novém připravení nabídky. Kalkulace a Ekonomické
zhodnocení zůstávají v korunách; smlouva podle nabídky převezme částky v eurech.

> ✋ **Musíte udělat vy:** sazbu DPH pro slovenské zakázky (výchozí 23 %) si potvrďte s účetní – mění se v pravidle.

## Změna po odeslání

Uzamčenou nabídku neměníte – v kalkulaci dejte **Nová verze z této**, upravte, schvalte a připravte novou nabídku.

Jazyk nabídky zvolíte vpravo nahoře (**Jazyk dokumentu**) – viz [Jazyk aplikace a dokumentů](/navod/k/ovladani-jazyk).

Šablony a pravidla pro Clauda nastavuje administrátor ve **Správa → Šablony nabídek**.
