---
klic: firmy
nazev: Firmy a osoby (CRM)
poradi: 60
stranky: /firmy, /firmy/:id, /osoby, /osoby/:id, /zakaznici*, /chaty, /posta*
---
**Firma** je zákazník, dodavatel, partner, dopravce… (jedna karta, víc vztahů). **Osoba** je kontakt – může být u více firem.

![Karta firmy](/static/navod/firma.png)

## Nová firma

**Firmy → Nová firma**: zadejte IČO a klikněte **Doplnit z ARES** – doplní se název, DIČ, právní forma, datum vzniku a sídlo. Soukromou osobu zakládáte jako *Soukromá osoba* (název ve tvaru Příjmení Jméno).

!!! auto "Aplikace udělá sama"
    Hlídá duplicity podle IČO a e-mailu. Stejné IČO nepovolí – nabídne existující firmu.

## Záložky karty

| Záložka | Obsah |
|---|---|
| **Základ** | údaje, vztahy (zákazník, dodavatel, B2B partner, projektant, dopravce…), vlastník firmy; **Osoby** (funkce, hlavní kontakt); **Adresy** (sídlo, fakturační, doručovací, provozovna, stavba…) |
| **Obchod** | poptávky, kalkulace, zakázky; **Nákup** (u dodavatele: dodací lhůta, e-mail pro objednávky, zástupce, materiál v ceníku od této firmy); **Kredit a platby** (limit, splatnost, záloha %, blokace, CRIBIS – zvláštní právo); **Ceník** (cenová hladina a sleva) |
| **Komunikace** | **Vše u klienta** – časová osa všeho, co se u klienta stalo, ze všech modulů: e-maily (přijaté i odeslané z aplikace, i s textem), SMS, chaty, úkoly (založení i splnění s výsledkem), poptávky, kalkulace a nabídky, zakázky, smlouvy, protokoly, montáže, reklamace a servis, faktury a změny karty. Řádek rozkliknete na podrobnosti a odkaz na záznam; nahoře filtr podle oblasti a hledání. Dál podzáložky Komunikace a úkoly (e-maily, SMS, chaty, úkoly) a Historie změn karty. Klikem na e-mail firmy nebo osoby napíšete e-mail přímo z aplikace ([Odesílání e-mailů](/navod/k/email)). |
| **Reklamace, Servis** | připravuje se |
| **Dokumenty** | smlouvy, výpisy, doklady (do 25 MB) + přílohy poptávek |

## GDPR

Administrátor může osobu nebo firmu **anonymizovat** (hromadná akce *GDPR*). Je to nevratné: jméno, e-mail, telefon, adresy a poznámky se přepíšou; doklady a částky zůstanou kvůli účetnictví.

## Lustrace v CRIBIS

Na kartě firmy v záložce **Kredit a platby** je tlačítko **Lustrovat v CRIBIS** (jen se zvláštním právem kreditu
a jen u firmy s IČO). Lustrace běží na pozadí (hodiny nahoře) a zapíše do karty:

- **Index CRIBIS** (A1 = minimální riziko … E = velmi vysoké riziko) a z něj **riziko** nízké / střední / vysoké;
  vedle indexu malý **semafor CRIBIS** (zelený / žlutý / červený podle negativních informací),
- finanční situaci, pravděpodobnost selhání a úvěrovou kapacitu,
- **negativní informace** – exekuce, insolvence, nespolehlivý plátce DPH, dluhy… (aktuální i historické),
- datum ověření; poslední výsledek je pod formulářem, negativní informace v rozbalovací roletce (nahoře počet
  aktuálních a ukončených), předchozí lustrace v rozbalovacím seznamu.

Aktuální negativní informace zvedne riziko aspoň na střední, zaniklá firma má riziko vysoké. Každá lustrace čerpá
kredit CRIBIS.

Pod nadpisem je volba **Lustrace – automatické prověřování v CRIBIS**. Všechny firmy ji mají
na začátku **vypnutou**: automaticky se prověřují (a termín další kontroly se hlídá) jen firmy, u kterých ji někdo
ručně zaškrtne a uloží tlačítkem *Uložit kredit a podmínky*. Ruční lustrace tlačítkem funguje u každé firmy.

Tlačítko **Vazby společností** ukáže diagram vazeb z CRIBIS: lustrovaná firma vlevo, vpravo společníci, jednatelé,
dceřiné a sesterské firmy po úrovních (hloubka 1–3). Barva proužku u subjektu je semafor CRIBIS (zelený / žlutý /
červený), ⚠ s číslem = aktuální negativní informace; firmy, které máme v aplikaci, jdou rozkliknout. Pod diagramem je
tabulka se všemi subjekty. Vazby načítá uživatel s právem kreditu tlačítkem **Načíst vazby z CRIBIS** (na pozadí);
načtení čerpá roční limit CRIBIS jako lustrace (opakované načtení stejné firmy v roce se nepočítá). Uložený diagram
zůstává, dokud ho někdo nenačte znovu.

Vedle je tlačítko **Nápověda CRIBIS** – rozbalí legendu: co znamená Index CRIBIS (10 … 1) a rating (A1 … E),
jak se z nich určuje riziko, stupně finanční situace a vysvětlení pravděpodobnosti selhání, úvěrové kapacity
a negativních informací.
Automatickou lustraci zařazených firem po termínu kontroly zapnete v **Správa → Pravidla → Pravidelná kontrola
firem (CRIBIS)** (s denním stropem); stav napojení a zbývající kredit ukazuje **Správa → CRIBIS (lustrace firem)**.
