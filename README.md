# WOOD FORTE – kalkulační aplikace

Jediné místo pro poptávky, ceníky, pracnost a kalkulace. Do Raynetu jdou až schválené konečné kalkulace.
Specifikace a architektura: dokument „WOOD FORTE – kalkulační aplikace (specifikace a architektura)“.

**Stav:** etapa 0 hotová (přihlášení, role, uživatelé, audit, nasazení). Etapa 1 rozpracovaná:
**číselníky s verzemi (v0.2.0)** – materiál, práce a sazby, parametry a koeficienty produktů, import z Google Sheets;
**zákazníci a poptávky (v0.3.0)**; **kalkulační engine krovu (v0.4.0)**.

## Kalkulace krovu

- **Engine** (`app/engine/krov.py`) je přepis matice „WF_Sablona_Kalkulace_Krov (v2)“: listy Výpočet (geometrie a výkaz),
  Kalkulace (16 sekcí, 70 řádků, koeficienty zisku, minimální zisk malých zakázek), Nabídka (15 položek s popisy)
  a Výstup. Každá veličina má v komentáři buňku šablony.
- **Shoda s maticí** hlídají testy `tests/test_engine_krov.py` nad reálnými poptávkami v `tests/data/krov_*.json`
  (OWF-26-0058 Kopecký: 141 veličin, 68 řádků, 15 položek a cena 2 478 780 Kč na korunu). Další případ přidáte:
  `python nastaveni/test_z_matice.py MATICE.xlsx SABLONA.xlsx tests/data/krov_NAZEV.json`.
- **Parametry poptávky** (průvodce u poptávky) se ukládají se zdrojem: ručně, formulář, e-mail, PD, přílohy (AI).
- **Verze kalkulace** uloží vstupy, korekce, číslo verze ceníku a celý výsledek. Koncept / „ke kontrole“ lze přepočítat
  a korigovat; schválená verze je uzavřená, změny = nová verze. Ruční korekce (množství, cena, prořez, název,
  koeficient sekce, texty nabídky) přežijí přepočet i novou verzi.
- **Import z matice** (.xlsx) převezme parametry, ruční korekce technika i přepsané texty a uloží cenu matice k porovnání.
- **Kdo co smí:** parametry, výpočet, texty nabídky a nové verze obchodník i technik; korekce řádků, koeficienty
  a schválení technik (a administrátor).
- **PDF nabídky** (v0.5.0): hlavička firmy, odběratel, předmět a místo, dopis (oslovení, úvod), položky s popisy,
  součty bez DPH / DPH / s DPH, závěr (co není v ceně, stavební připravenost), podpis obchodníka. Neschválená
  verze má vodoznak „NÁVRH – NESCHVÁLENO“. Údaje firmy a výchozí texty nastavuje administrátor na `/nastaveni`,
  u kalkulace je lze přepsat. Písmo DejaVu Sans je v `app/fonts` (licence přiložena).
- **Varianty a porovnání** (v0.6.0): „Nová varianta…“ založí pojmenovanou kopii verze (např. „bez izolace“).
  `/poptavky/{číslo}/porovnani?a=1&b=2` porovná dvě verze: cena, náklady, zisk, změněné parametry, položky nabídky,
  sekce (náklady, koeficient, cena, marže) a změněné řádky kalkulace s důvodem korekce.

## Zásady ovládání (v0.28.0)

- **Odkaz na záznam** (dodavatel, skladová karta, později zákazník, zdroj…) = pole s vybranou hodnotou + „…“ →
  okno se seznamem a hledáním (filtr při psaní, šipky, Enter, Esc) a tlačítkem **+** pro rychlé založení.
  Registr `app/vybery.py` (VYBERY: role, hledání, pole formuláře), API `GET/POST /api/vyber/<druh>`, makro
  `_vyber.html` → `vyber_zaznam(...)`, skript `static/vyber.js`; po výběru pole vyšle událost `wf-vyber`.
  Povinný výběr se kontroluje při odeslání formuláře.
- **Filtrovací číselník** (kategorie apod.) = roletka + malé tlačítko **+** vpravo (`_ciselnik.html`).
- **Seznam = mřížka s klikacími řádky** (v0.34.1): `<tr data-href="…">` otevře detail (Ctrl/Cmd = nová karta,
  odkazy a pole v řádku fungují samostatně), nastavení až na detailu. Takto Uživatelé (záložky Aktivní / Vypnutí /
  Všichni, hledání, detail `/uzivatele/detail?email=`, pozvání `/uzivatele/novy`) a Pravidla (záložky podle oblasti,
  filtr stavu, sloupec Nastavení = `pravidla.souhrn`, detail `/nastaveni/pravidla/<kod>`).
- **Řazení, filtry a sloupce v každé mřížce** (v0.35.0, `static/mrizka.js`): každá `table.seznam` se záhlavím `<th>`
  (bez colspan/rowspan v datech, ne `.matice`) dostane řazení kliknutím na záhlaví (vzestupně → sestupně → původní;
  čísla, Kč, %, data i české abecední pořadí), řádek **Filtry** (výběr u opakujících se hodnot, jinak hledání
  v textu) a nabídku **Sloupce** (zapnout / vypnout, „Výchozí sloupce“). Prohlížeč si pamatuje sloupce a řazení
  pro stránku. `<th data-skryty>` = další sloupec, ve výchozím stavu skrytý; `<th data-razeni="ne">` = bez řazení;
  `<td data-hodnota="…">` = hodnota pro řazení a filtr; `<table data-mrizka="ne">` = vypnout. Lišta se ukáže od
  5 řádků nebo když má tabulka další sloupce. Filtr a řazení pracují s načtenými řádky (seznamy mají limit 200–500),
  hledání na serveru zůstává. Další sloupce: poptávky, firmy, zakázky, produkty, uživatelé, úkoly.
- **Hromadný výběr a export** (v0.36.0, `app/hromadne.py`, `app/hromadne_web.py`): tabulka s
  `{{ hromadne('<druh>', u, slozka) }}` a řádky `data-id` dostane sloupec zaškrtávátek („označit vše zobrazené“)
  a lištu akcí podle práv. Druhy: firma, osoba (neaktivní / koš / GDPR), produkt, karta (vyřadit / koš), dodavatel,
  zdroj, uživatel (vypnout / zapnout, ne sebe, vždy zůstane admin), aktivita (splněno / zrušit / otevřít), sms
  (zrušit, přečteno, GDPR), marketing_adresa (odhlásit, odebrat souhlas, zrušit odhlášení), cenik (vyřadit položky
  jednou novou verzí). `POST /hromadne/<druh>/<akce>` (ids, zpet) → zpráva „X z Y“; audit u každého záznamu.
  **Koš** = `smazano` + `aktivni = false` (firmy, osoby, skladové karty; migrace 026), seznamy ho skrývají,
  `?kos=1` vidí jen administrátor, obnovuje jen administrátor. **GDPR** (jen admin, nevratné, potvrzení „rozumím“):
  soukromá osoba → jméno, e-mail, telefon, adresy, poznámky, popis a místo poptávek, přílohy firmy, SMS, souhlasy,
  příjemci kampaní a obsah auditu; právnická osoba → obchodní údaje z rejstříku zůstanou, anonymizují se kontaktní
  osoby, e-mail, telefon, poznámky a SMS. Poptávky, kalkulace, zakázky a částky zůstávají (účetnictví); odhlášení
  z obchodních sdělení zůstává (aby adresa nebyla znovu oslovena). Raynet se neanonymizuje – udělat ručně.
  **Export** (zvláštní právo Export): `POST /hromadne/export` – označené řádky, jinak všechny zobrazené, jen
  zobrazené sloupce; Excel (čísla a data jako hodnoty, záhlaví, filtr, ukotvení) nebo CSV (středník, UTF-8 s BOM).
- **Spodní lišta a stránkování** (v0.37.0): pod mřížkou počet záznamů (po filtru) a součty sloupců `<th data-soucet>`
  (poptávky – kalkulace, zakázky – cena a záloha, firmy – poptávek, kampaně – příjemci, odesláno, odhlášeno,
  objednávky – položek); stránky po 50 / 100 / 150 / 200 / vše (pamatuje si prohlížeč). „Označit vše“ označí
  stránku, odkaz „označit všech N“ celý vyfiltrovaný seznam; export bere všechny vyfiltrované řádky.

## Verze 1.0 (11. 12. 2026)

- Luděk označil aplikaci za verzi **1.0** (`VERZE = "1.0"` v `app/__init__.py`), v patičce každé stránky
  „© 2026 Comfort group s.r.o. · WOOD FORTE ERP systém · verze 1.0“. Další úpravy podle provozu = 1.0.x / 1.x.
- 1.0.1: **detail nabídky** v záložkách (`ZALOZKY` v `app/nabidky.py`; od 1.0.2 první záložka Položky a ceny): Dopis klientovi (oslovení, úvod, řešení),
  Technické parametry, Rozsah dodávky (v ceně / není v ceně), Termín a podmínky (platnost, termín, platby, DPH,
  informace), Položky a ceny; červené číslo = počet nevyplněných polí, uložení ukládá všechny záložky najednou.
- 1.0.3: **vlastní položky kalkulace** (`app/volne_polozky.py`, sloupec `kalkulace.volne_polozky`, migrace 034):
  u neschválené verze v kalkulaci karta „Vlastní položky“ – název, popis do nabídky, množství, MJ, cena / MJ bez DPH,
  náklad / MJ (nepovinný). Po výpočtu enginu se přidají na konec nabídky (V1, V2…), k ceně, nákladům, zisku,
  do PDF nabídky (blok Ostatní), Word nabídky (cena za MJ × množství), Ekonomického zhodnocení a zakázky. DPH stejná jako
  kalkulace. Nová verze je přenáší. `POST /poptavky/{c}/kalkulace/{v}/volne` ukládá celý seznam.
- 1.0.4: **přihlášení e-mailem a heslem** pro lidi bez Google účtu (`app/hesla.py`, migrace 035). Účet zakládá jen
  admin (Uživatelé → Pozvat uživatele, volba „Poslat e-mailem pozvánku k nastavení hesla“, nebo na detailu uživatele
  „Poslat pozvánku…“ / „Zrušit heslo“). Odkaz na nastavení hesla platí 72 h (pozvánka) / 1 h (zapomenuté heslo),
  jednorázově, v DB jen SHA-256. Heslo scrypt, min. 10 znaků; 5 chybných pokusů = zámek 15 min; odpovědi neprozradí,
  zda účet existuje. E-maily jdou přes Microsoft 365 (Graph); když neodejdou, admin dostane odkaz k ručnímu předání.
  Google přihlášení nově projde i adresám mimo POVOLENE_DOMENY, pokud účet předem založil admin.
  Trasy: `POST /auth/heslo`, `GET/POST /heslo/zapomenute`, `GET/POST /heslo/nastavit?t=…`, `POST /uzivatele/heslo`.
- 1.0.5: **smlouvy, předávací protokoly a dodací listy** (menu „Smlouvy a protokoly“, migrace 036,
  `app/smlouvy_knihovna.py`, `app/smlouvy.py`, `app/protokoly.py`, `app/smlouvy_web.py`). Smlouva o dílo, kupní smlouva,
  rámcová smlouva B2B partner a dodatek se skládají z pasáží: v editoru se zaškrtávají (povinné nejdou vypnout), přepínač
  koncept Firma / Fyzická osoba zapne pasáže pro podnikatele nebo spotřebitele, text každé pasáže jde ve smlouvě upravit,
  přidat vlastní pasáž, údaje (cena, termíny, záloha…) se doplní ze zakázky a nabídky a dají se přepsat. Výstup Word
  (python-docx) a PDF (LibreOffice); stav Rozpracovaná → Odeslaná k podpisu → Podepsaná (nahraje se sken). Dodatek se
  zakládá k podepsané smlouvě (číslo SWF-RR-NNNN-D1). Knihovna pasáží: Smlouvy a protokoly → Pasáže smluv – změny platí pro
  nové smlouvy, rozpracované drží svůj snímek. **Texty jsou návrh, před ostrým použitím je musí zkontrolovat advokát.**
  Protokoly PP-RR-NNNN / DL-RR-NNNN: položky z nabídky, výsledek (bez vad / drobné vady / nepřevzato), fotky, podpis prstem
  na tabletu (obě strany); „Podepsat a uzavřít“ vytvoří PDF, uloží ho k zakázce, pošle klientovi e-mailem a posune zakázku
  (dodací list → Převzato, předávací protokol → Dokončeno; jen dopředu, ne při nepřevzetí). Na zakázce karta „Smlouvy,
  protokoly a dodací listy“, na kartě firmy (Obchod) seznam smluv a „Nová rámcová smlouva“.
- 1.0.6: **vzory smluv místo jedné společné knihovny pasáží** (migrace 037, tabulky `smlouva_vzor`,
  `smlouva_vzor_pasaz`; Smlouvy a protokoly → Vzory smluv, `/smlouvy/vzory`). Vzor = smlouva pro jeden účel: Smlouva o dílo,
  Kupní smlouva a Dodatek zvlášť pro spotřebitele a zvlášť pro podnikatele/firmu + Rámcová smlouva B2B. Každý vzor má vlastní
  články a vlastní texty pasáží (úprava jednoho neovlivní ostatní), režim pasáže povinná / zapnutá / nabízená, vyřazení,
  vlastní pasáže a články, náhled celé smlouvy, kopie vzoru (např. „SoD – krov, spotřebitel“), výchozí vzor pro druh × klienta
  a záznam „zkontroloval advokát + datum“ (bez něj smlouva ukazuje upozornění). Vzory pro spotřebitele mají článek
  Informace pro spotřebitele (předsmluvní informace § 1811/1820, odstoupení do 14 dnů u smlouvy mimo provozovnu § 1829,
  zahájení před uplynutím lhůty § 1834, výjimka věci na míru § 1837, vrácení plateb, reklamace do 30 dnů, ČOI, vzorový
  formulář pro odstoupení); firemní vzory oprávnění k podpisu a volitelně VOP. Smlouva se zakládá výběrem vzoru (na zakázce
  předvybraný podle klienta osoba/firma), v editoru jde „změnit vzor“ (přestaví pasáže, údaje zůstanou). Úpravy textů ze
  staré knihovny (`smlouva_pasaz`, zůstává jako záloha) se převzaly do vzorů. `/smlouvy/pasaze` přesměruje na vzory.
- 1.0.7: **přílohy smluv s Claudem, VOP a Zásady ochrany osobních údajů** (migrace 038, `app/pravni.py`,
  `app/pravni_texty.py`). PŘÍLOHY: ve vzoru záložka Přílohy (název, „co má obsahovat“ = zadání pro Clauda, text, zapnutá
  v nové smlouvě, vyřazení, vrátit výchozí); „Napsat / Upravit s Claudem“ napíše text podle zadání a pokynu (holý text:
  řádek = odstavec, „- “ odrážka, „# “ mezititulek, údaje {…}). Výchozí přílohy: Cenová nabídka (typ nabidka – číslo a datum
  se doplní, do PDF smlouvy se za titulní list vloží celé PDF nabídky přes pypdf), Vzorový formulář pro odstoupení
  (spotřebitel), Stavební připravenost (SoD, nabízená), Partnerské podmínky (rámcová). Ve smlouvě záložka Přílohy: zapnout /
  vypnout, upravit text, Claude upraví přílohu podle údajů smlouvy, nová příloha jen do smlouvy. Přílohy se tisknou za
  podpisy (každá na nové straně), článek Přílohy je vyjmenuje sám (`{seznam_priloh}`). VOP A GDPR: Smlouvy a protokoly →
  VOP a ochrana údajů (`/smlouvy/dokumenty`): články (pro všechny / jen spotřebitelé / jen podnikatelé), úprava ručně
  i s Claudem, nový článek s Claudem, pořadí, náhled; „Verze a web“ = adresa na webu a vydání verze s účinností;
  stažení Word, PDF a HTML pro web. Nové smlouvy dostanou `{vop_url}`, `{vop_verze}`, `{vop_platnost}`, `{gdpr_url}`
  z poslední vydané verze. Pasáže: „Všeobecné obchodní podmínky“ (všechny SoD/kupní/rámcové) a „Odkaz na Zásady ochrany
  osobních údajů“ nahradily dřívější „Zpracování osobních údajů“ a „VOP (firma)“; formulář odstoupení je přílohou.
- 1.0.8: oprava „Zpracovat frontu“ → Internal Server Error. Příčina: v proměnné GOSMS_KANAL bylo Client ID místo čísla
  kanálu (int() spadl). Teď: špatný kanál / token = SMS ve stavu chyba se srozumitelným důvodem, chyba jedné SMS nezastaví
  frontu a ruční zpracování nikdy nevrátí 500 (ukáže důvod). GOSMS_KANAL = číslo kanálu z GoSMS (Make používá 410076
  „SMS - Comfort Group“).
- 1.0.9: **podpis SMS** – pravidlo „Podpis SMS“ (Správa → Pravidla, oblast SMS): podpis firmy na konci každé SMS
  klientovi (výchozí „Děkujeme, Comfort Group - WOOD FORTE“) a osobní podpis odesílatele jako volba u každé nové SMS
  („Děkuji, {jmeno}, tel. {telefon} - Comfort Group - WOOD FORTE“, telefon z profilu uživatele; bez telefonu se část
  vynechá), volitelně předvybraný. Připomínky zaměstnancům bez podpisu, SMS kampaně mají podpis před textem o odhlášení.
  Počítadlo znaků v nové SMS počítá i s podpisem. Nový typ parametru pravidla „text“.
- Plánovač fronty: `skripty/fronta_planovac.sh` (Cloud Shell) založí Cloud Scheduler `wfk-fronta` – každých 5 minut
  POST /api/fronta/zpracuj s klíčem z wfk-prijem-token (SMS podle pravidla času, doručenky, kampaně, připomínky).
- 1.0.10: **zákaz indexace** – každá odpověď má hlavičku `X-Robots-Tag: noindex, nofollow, noarchive, nosnippet`,
  stránky `<meta name="robots" content="noindex…">`, `/robots.txt` pouští roboty jen na `/` a `/prihlaseni` (aby viděli
  noindex), zbytek Disallow.
- 1.1.0: **pošta a kalendář z Microsoft 365** (migrace 039, `app/m365.py`, `app/m365_web.py`). Správa → Pošta a kalendář
  (M365) (`/schranky`) a detail uživatele: schránky (u uživatele i víc, domény wood-forte.eu a comfort-group.cz, nebo
  společná obchod@) s přepínači Pošta a Kalendář, Ověřit přístup, Synchronizovat. Běží s frontou každých 5 minut.
  POŠTA: nové e-maily (napoprvé 30 dní zpět) se uloží jen když jdou přiřadit – adresa protistrany patří firmě / osobě
  v CRM, nebo je v předmětu P-/OWF-/Z- číslo; jediná otevřená poptávka firmy se doplní; stejný e-mail ve více schránkách =
  jeden záznam. Firmy (CRM) → E-maily (`/posta`), detail s textem a odkazem do Outlooku, ruční přeřazení; e-maily na kartě
  firmy (Komunikace) a na zakázce. KALENDÁŘ obousměrně: události (ne úkoly) řešitele do jeho Outlooku (změny PATCH, zrušené
  smazat), z Outlooku nové schůzky do aplikace (firma podle účastníků, stejná schůzka u více lidí podle iCalUId = jedna
  událost s účastníky), změny času/místa a smazání zpět. Graph: oprávnění aplikace Mail.Read, Mail.Send,
  Calendars.ReadWrite omezená v Exchange rozsahem „WF ERP schranky“ (RBAC for Applications).
- 1.1.1: **opravy příjmu z formulářů** (po zkušebních poptávkách z webu 12. 12.). Vzdálenost: s klíčem Mapy.cz se adresa
  hledá v adresních bodech s přednostním PSČ zadaným klientem (Google podle textu skončil u stejnojmenné ulice v jiné
  obci); když mapa najde jiné PSČ, je to v historii, v úkolu i v e-mailu červeně „ověřte místo a vzdálenost“. Neplatné
  IČO (kontrolní číslice) se už nespolkne potichu: upozornění v historii, úkolu, oznámení a v poznámce zákazníka.
  Oznámení: řádek Firma (název, IČO, DIČ), „V aplikaci u“ (ke kterému zákazníkovi se poptávka přiřadila), adresa
  z mapy, termín kontaktu česky (18. 12. 2026). Claude čte i samotný popis od klienta, když formulář nemá přílohy;
  úplnost poptávky (a e-mail s návodem) se počítá až po doplnění Claudem. Carport bez podjezdné i celkové výšky = neúplný.
- 1.1.2: příjem z formuláře páruje zákazníka podle e-mailu jen stejného typu – soukromá osoba se už nepřiřadí k firmě,
  u které má stejný e-mail (kontaktní osoba), a naopak; firma s neplatným IČO jen k firmě se stejným názvem, jinak se
  založí nová (bez IČO). Shoda e-mailu u jiného typu se zapíše do historie „ověřte, zda nejde o stejného klienta“.
- 1.1.3: **úkoly a koš** (migrace 040). Poptávka přesunutá do koše zruší své otevřené úkoly a události (výsledek
  „Zrušeno automaticky – poptávka … přesunuta do koše“, počet v historii poptávky); obnovení poptávky z koše je znovu
  otevře. Migrace tak zrušila i úkoly poptávek, které už v koši byly. Úkoly → hromadně „Smazat (do koše)“, Stav → koš
  (smazané) s hromadným „Obnovit z koše“ (vrátí původní stav), na detailu tlačítka Smazat / Obnovit z koše. Smazaný
  úkol je zrušený i pro kalendář, připomínky a Outlook. Zvláštní právo „Mazání úkolů a událostí (koš a obnovení)“ –
  výchozí jen administrátor, jde přidat roli nebo uživateli ve Správa → Role a práva.
- 1.1.4: carport a pergola z formuláře bez vybraného **materiálu** se počítají s řezivem KVH smrk a kontrolou
  „materiál neurčen – ověřit s klientem“ (dřív nosná konstrukce bez ceny a „chybí ceny v Ceníku“); bez **povrchové
  úpravy** se nátěr (materiál ani práce) nepočítá a kontrola hlásí „povrchová úprava neurčena – nátěr není v ceně“
  (stejně jako neurčená krytina). Ceník byl v pořádku – hláška vznikala z prázdné volby klienta.
- 1.1.5: **příjem z formulářů po hromadném testu** (8 formulářů, tisíce generovaných odpovědí). Opraveno: schodiště
  – 9 technických polí se neukládalo (formulář je pojmenovává bez „(mm)“: Konstrukční výška, Šířka schodiště, otvor
  ve stropě, délky ramen, Typ konstrukce schodiště, Počet kusů schodiště, Délka zábradlí v patře); PSČ je ve všech
  formulářích dvakrát (úvod / poslední stránka) – bere se první vyplněné; texty voleb formuláře, které se liší od voleb
  výpočtu, se převedou (`ALIASY_VOLEB` + „Nevím – poraďte“ → „Nevím“), neznámá volba = varování v historii poptávky;
  postele – délka matrace 1400/1600/1800; ARES – nečekaná odpověď už příjem neshodí, při výpadku se firma založí
  s názvem a DIČ z formuláře. TESTY: `tests/data/tally_formulare.json` = snímek skutečných formulářů (obnova:
  `skripty/tally_snimek.py` z ledgerů Tally), `tests/tally_generator.py`, `tests/test_prijem_formulare.py` (každá
  otázka napojena, každá volba platná, hromadný příjem – úplné / částečné / prázdné / krajní hodnoty, firma, neplatné
  IČO, přílohy, duplicity, ceny rostou s rozměrem, stejný vstup = stejná cena), `tests/test_prijem_odolnost.py`
  (výpadek ARES, map, Clauda, stažení přílohy). Více variant: `WFK_VARIANT=150 pytest tests/test_prijem_formulare.py`.
  PO ZMĚNĚ FORMULÁŘE V TALLY obnovit snímek a pustit tyto testy.
- 1.1.6: Claude čte samotný popis (formulář bez příloh) jen když poptávce chybí rozměry – úplná poptávka ho nevolá.
- 1.1.7: varianty kalkulace – úprava korekcí, koeficientů, textů, vlastních položek i schválení verze počítá se vstupy
  té verze (dříve převzala parametry, které technik mezitím změnil pro jinou variantu); aktuální parametry bere jen
  „Přepočítat s aktuálními parametry“, nová verze a změna parametrů z chatu. Na verzi, jejíž vstupy se liší od
  parametrů poptávky, je upozornění s tlačítkem přepočtu. Nájezd dopočtený ze vzdálenosti se značí `_najezd_auto`
  a při přepočtu verze se počítá znovu. Nesmyslné vstupy (sklon přes 90°, výška menší než konstrukce, nadsvětlík
  vyšší než dveře…) už nedají záporné množství: řádek = 0 a kontrola „nesmyslné vstupy“. Testy:
  `test_kalkulace_toky.py` (náhodné sekvence úprav, invarianty), `test_engine_vlastnosti.py` (WFK_KOMBINACE,
  WFK_SEMINKO), `WFK_POSUN` pro jiná semínka hromadného příjmu; rozdílový test engine × původní matice
  (LibreOffice): pergola, carport, krov, schodiště, dveře, stoly, postele, akustika – shoda na všech případech mimo
  záměrné odchylky aplikace (prázdný počet montážníků / krytina / povrch, plochý krov, chybějící rozměr).
- 1.1.8: krov z více částí – podklad (laťování / bednění) se řídí krytinou každé části i když krytina sama není
  v dodávce (dřív se části seskupily pod krytinu hlavní střechy: pod šindel / falc se počítaly latě, při „Zatím
  nevím“ u hlavní střechy byl podklad bez ceny). Postele – „Jiná šířka / délka“ a „Vlastní výška“ platí jen při
  volbě Jiná / Vlastní (zapomenutá hodnota už nepřebije vybranou standardní šířku). Test `test_krov_casti.py`
  (střecha z částí = součet samostatných částí řádek po řádku, stejná část 2× = dvojnásobek). Rozdílový test s
  maticemi bez dopočtených klíčů šablon (krytina_klic, material_klic, drevo_klic… dřív zamykaly volbu klienta) a
  s porovnáním cen i textů každé položky nabídky: krov mřížka tvar × materiál × sklon 169, realistické 151,
  krytina × tvar × rozsah 217, texty 121; ostatní výrobky 40–60 případů – rozdíly jen záměrné (EPDM pod bednění,
  zaokrouhlení 0,5 nahoru, nesmyslné vstupy, chybějící rozměr).
  Nástroj rozdílového testu: `nastaveni/rozdil_matice.py` (popis v hlavičce; GEN=realny = realistická zadání všech
  výrobků – 13. 12. 2026: carport, pergola, dveře, stoly, postele, akustika 121/121, schodiště 119/121 jen
  zaokrouhlení v textu).
- 1.1.9: číselník materiálu – Dodavatel = odkaz na kartu firmy (`material.dodavatel_firma_id`, migrace 041,
  nepovinný). Výběr „…“ s hledáním (firmy se vztahem Dodavatel první) a „+“ pro novou firmu (stejné IČO = existující
  firma); vybraná firma dostane vztah Dodavatel, text „dodavatel“ nese její název. Položky jen s textem (import z
  tabulky) se propojí samy, když existuje jediná firma stejného názvu; import se stejným textem ruční propojení
  nezruší. Migrace propojila existující položky podle názvu. Karta firmy → Nákup: „Materiál v ceníku od této firmy“.
- 1.1.10: vysvětlující popisky stránek a formulářů lze vypnout za uživatele (`uzivatel.napoveda` jsonb, migrace 042).
  Tlačítko „? Popisky“ v hlavičce: Skrýt/Zobrazit na této stránce, Zobrazit všude, Skrýt všude. Výjimka platí pro
  typ stránky (čísla v adrese = `:id`, `app/napoveda.py`), „všude“ výjimky smaže. Skrývají se jen prvky s třídou
  `pomoc` (nápovědy polí, popisy oken); data, prázdné seznamy a upozornění zůstávají. Nový vysvětlující text
  v šabloně označte třídou `pomoc`.
- 1.1.11: nadpisy polí na jeden řádek. Dlouhé nadpisy zkráceny, vysvětlení přesunuto pod pole jako popisek
  (`pomoc`, dá se skrýt). Pojistka v CSS: od 701 px šířky je nadpis bez ovládacího prvku vždy na jednom řádku,
  co se nevejde, skončí „…“ a celý text je v bublině (skript v base.html). Nový nadpis držte krátký (do cca 28 znaků),
  vysvětlení patří do popisku pod polem.
- 1.2.0: BOČNÍ PANEL DETAILU – Historie (kdo, kdy, co; audit + události záznamu) a Souvislosti (přímé odkazy na
  navázané záznamy: firma, osoby, poptávka, kalkulace, nabídky, zakázka, smlouvy, protokoly, faktury, úkoly,
  objednávky, přepravy, skladové karty). Pozná se podle adresy (`app/souvislosti.py` STRANKY), obsah z
  `GET /api/panel?cesta=`, rozbalení si pamatuje uživatel (`uzivatel.panel`, migrace 043, `POST /api/panel/stav`).
  Od 1360 px vedle obsahu (zavřený = úzký pruh), užší obrazovka = výsuvná záložka u pravého okraje. Odkazy jen do
  modulů, které uživatel smí číst. ZAMÍTNUTÍ VARIANTY kalkulace (stav `zamitnuto`, důvod povinný, nejde upravit /
  schválit / odeslat, „Zrušit zamítnutí“ vrátí předchozí stav). VYSYPAT KOŠ (`app/kos.py`, jen admin): poptávky,
  firmy, osoby, skladové karty a produkty, úkoly – tlačítko „Vysypat koš“ i hromadné „Smazat trvale“; záznamy
  s doklady (zakázka, odeslaná nabídka, faktura, smlouva, protokol, skladový pohyb, dodavatel v ceníku…) se přeskočí
  s důvodem; audit zůstává (u firem a osob bez osobních údajů).
- 1.2.1: panel Historie a souvislosti u pravé hrany aplikace (jako Stavby-legal: `position:fixed`, `main` odsazený
  o `--pv`, zavřený = svislý pruh; do 1100 px jen vysunutí). Akce kalkulace ve skupinách Postup / Dokumenty /
  Verze a varianty, stejně vysoká tlačítka, „Nová varianta…“ a „Zamítnout variantu…“ jako vysouvací okénko,
  porovnání verzí v řadě (Porovnat s [verze] Porovnat).
- 1.2.2: ZAVÍRATELNÁ UPOZORNĚNÍ – každá `.hlaska` má křížek vpravo nahoře; zavřené se uživateli na stejné stránce
  už neukáže, dokud se nezmění jeho text (otisk textu, `uzivatel.skryta_upozorneni`, migrace 044, `app/upozorneni.py`,
  `POST /api/upozorneni`). Hláška po akci (`?zprava=`) se jen zavře. Menu Popisky → „Znovu zobrazit zavřená
  upozornění“. Výjimka: třída `bez-zavreni`.
- 1.2.3: VLASTNÍK KARTY (`app/vlastnik.py`, migrace 045). Poptávka (obchodník), firma, osoba, objednávka, přeprava
  vždy mají vlastníka – databázový trigger `wf_hlidej_vlastnika` doplní výchozího (zakladatel, je-li uživatel;
  u poptávky nejdřív výchozí obchodník z Nastavení; jinak první admin) a nedovolí ho vymazat; migrace doplnila
  existující záznamy. Vlastník (a technik poptávky) dostane na svůj záznam práva čtení/zápis/úprava i bez práva
  v roli (povýšení v `auth.aktualni_uzivatel` podle adresy, rozsah „Jen moje“); přidělení a mazání ne. Vlastníka
  mění jen uživatel s úpravou modulu v rozsahu Vše / Středisko – v bočním panelu (blok Vlastník, `POST /vlastnik`),
  ve formuláři poptávky a firmy, hromadně v seznamu poptávek. Výběr lidí = aktivní uživatelé s právem číst modul
  (dříve jen podle role – technika nešlo vybrat, protože nikdo neměl roli Technik).
- 1.3.0: NÁVOD K APLIKACI (F1). Kapitoly v `navod_kapitola` (migrace 046, po jazycích), výchozí obsah = balík
  `app/navod/<jazyk>/*.md` + obrázky `app/static/navod/` (schémata a výřezy: `nastaveni/navod/`). F1 na kterékoli
  stránce otevře kapitolu podle adresy (`stranky`, `:id`, `*`), `/navod` = celý návod s obsahem a hledáním.
  Správa → Návod k aplikaci: editor (Markdown, náhled, obrázky), stránky pro F1, skrytí, nová kapitola,
  „Načíst aktualizovaný návod“ (nové a nezměněné se převezmou, u ručně upravených volba ponechat / převzít).
  Při změně funkcí aplikace upravte i kapitolu v `app/navod/cs/`.
- 1.4.0: NÁRODNÍ PROSTŘEDÍ – jazyk za uživatele (`uzivatel.jazyk`, migrace 047; menu pod jménem uživatele, Správa →
  Uživatelé), první cizí jazyk slovenština. `app/preklady.py`: texty rozhraní se vytahují automaticky (statický text
  šablon, atributy, řetězce v {{ }} a inline JS, texty z Pythonu, /static/*.js), slovník v tabulce `preklad`
  (Správa → Překlady: přehled, oprava, „Přeložit chybějící (Claude)“; ruční oprava má přednost). Šablony pro cizí
  jazyk se překládají při načtení v samostatném prostředí Jinja (data z {{ }} se nemění), po vykreslení se doplní
  přesné texty z Pythonu (menu, stavy, popisky, hlášky). JS `/js/<jazyk>/<soubor>`. Hodnoty k porovnání v šablonách
  (`== 'Ano'`, klíče slovníků) se nepřekládají. Návod: překlad kapitol Claudem (Správa → Návod → Slovenčina),
  nepřeložené kapitoly se ukazují česky. Chat s Claudem odpovídá v jazyce uživatele.
- 1.5.0: JAZYK TIŠTĚNÝCH DOKUMENTŮ – volba u každého dokumentu, předvyplněná jazykem uživatele (migrace 048:
  `nabidka.jazyk`, `smlouva.jazyk`, `protokol.jazyk` + trigger podle zakladatele, `preklad_dokument`).
  `app/preklady_dok.py`: dokument vznikne česky a přeloží se – Word po řádcích odstavců (`prelozit_docx`, formát
  a obrázky zůstanou), PDF z reportlabu a Excel ve dvou průchodech (`vyrob`: sběr textů → slovník / paměť
  dokumentů / Claude → vykreslení), HTML dokument šablonou v jazyce (`JAZYK_DOKUMENTU`). Nabídka, smlouva (+ vložená
  nabídka, upozornění na kontrolu advokátem), protokol (PDF i e-mail), PDF z kalkulace, Ekonomické zhodnocení,
  prodejní ceník PDF/Excel, sestavy, tisk objednávky (`?jazyk=`). Volba: makra `_jazyk_dokumentu.html`.
- 1.6.0: MONTÁŽE A ČETY + PORTÁL ČET (migrace 049; `app/montaze.py`, `montaze_web.py`, `portal.py`, `portal_web.py`).
  Montáž MO-RR-NNNN u zakázky (sekce Montáž v detailu zakázky, `/montaze`, `/montaze/cety`); předvyplní se místo,
  termín expedice, dny a lidé z kalkulace (`vysledek.vystup.montaz_dny / montaznici`). Poptávka četám PO ŘADĚ:
  `mapy.vzdalenosti` (Distance Matrix, víc výchozích míst najednou) seřadí čety (zdroj druhu `ceta` s výchozím místem,
  e-mailem / telefonem), oslovená je vždy jedna (`montaz_vyzva` ceka → oslovena → prijato / odmitnuto / vyprselo),
  e-mail (Graph) + SMS (`ucel = provozni`, bez podpisu obchodníka) s odkazem `/portal/v/{token}` (v DB sha256),
  lhůta = pravidlo `ceta_odpoved` v pracovních dnech podle země telefonu (`montaze.lhuta`); fronta (`/api/fronta/zpracuj`)
  volá `montaze.zpracuj_lhuty` před odesláním SMS. Přijetí: ostatní výzvy zrušeny, událost „Montáž“ v kalendáři
  (`montaz.aktivita_id`), e-mail zakladateli a obchodníkovi; nikdo nepřijal → úkol s vysokou prioritou. Přiřazení
  napřímo, odpověď za četu (telefon), zahájení (zakázka → Montáž), dokončení s hlášením a skutečnou cenou (zakázka →
  Dokončeno, událost hotovo), fotky (`montaz_foto`). Četa: `zdroj.firma_id` (CRM), `jazyk` cs/sk (texty zpráv
  v `montaze.TEXTY`), `osob`. Modul práv `montaze`. PORTÁL `/portal`: bez menu, v jazyce čety, přihlášení odkazem
  z e-mailu (`portal_odkaz`, 30 min, jednorázově, max 5 za hodinu, odpověď neprozradí e-mail), cookie `wfk_portal`
  30 dní s `zdroj.portal_verze` (Odhlásit z portálu všude na kartě čety). Četa vidí jen svoje výzvy a montáže;
  kontakt na klienta a pokyny až po přijetí, interní poznámky nikdy.
- 1.7.0: VYHODNOCENÍ ZAKÁZEK + REKLAMACE A SERVIS. Vyhodnocení (`app/vyhodnoceni.py`, `/vyhodnoceni`, sekce u zakázky; zvláštní právo `ceny`). Plán =
  přijatá kalkulace po skupinách (`zhodnoceni_pdf.skupina`: materiál; práce v dílně; práce na stavbě + sekce L cestovné
  = montáž; sekce I = doprava materiálu; služby; ostatní + vlastní položky + rozdíl do `k.naklady`). Skutečnost:
  výdeje ze skladu (`pohyb` vydej/vraceni × `cena_ks_czk`), montáže (skutečná, jinak sjednaná), přepravy (dtto),
  výnos = faktury bez DPH (záloha + vydané + dobropisy); neevidované skupiny podle kalkulace (šedě). EUR kurzem ČNB
  (`sklad.kurz`) ke dni dokončení / vykládky. Přehled: filtr dokončené / rozpracované / vše, součty, marže plán / skutečnost.
  REKLAMACE A SERVIS (migrace 050; `app/servis.py`, `servis_web.py`; moduly práv `reklamace`, `servis`): tabulka
  `servisni_pripad` s druhem (RK- / SV-, `servis_rada`), stavy přijato → posouzení (reklamace) → v řešení → vyřízeno /
  zamítnuto, zrušeno. Spotřebitel (`zakaznik.typ <> 'firma'`) = lhůta 30 dní od uplatnění, záruka = podepsaný předávací
  protokol (jinak dokončená zakázka) + 24 měsíců. Potvrzení o přijetí / vyřízení: tisk `/reklamace/{c}/potvrzeni?druh_p=`
  a e-mail (Graph). Řešitel, termín → událost „Servis / reklamace“ (číselník typ_udalosti `servis`), četa → e-mail + SMS
  s odkazem `/portal/servis/{c}` (portál: hlášení, hotovo, fotky; e-mail řešiteli). Karta firmy (záložky Reklamace,
  Servis), zakázka, boční panel; náklady neplaceného servisu a reklamací ve vyhodnocení zakázky (skupina „servis“).
- 1.7.1: slovenské texty zpráv četám sjednocené se slovníkem pojmů (četa → partia).
- 1.8.0: GOOGLE DISK podle Stavby-legal (migrace 051; `app/disk.py`, `disk_zapis.py`, `disk_web.py`, Správa → Google Disk).
  Sdílené disky: 000_CG_APLIKACE (0AEkMScTkD91QUk9PVA) / Wood-Forte / Firmy / „Název (IČO)“ a 007_WOOD_FORTE
  (0ACzK3doOh1ZOUk9PVA) / složka výrobku (`disk.PRODUKTY`: 001_Carport … 008_Stěny = akustika) / „Klient – OWF-…“ (bez roku;
  do přidělení kódu „Klient – P-…“, `disk_zapis.slozka_op` přejmenuje) / podsložky 01–06 (`PODSLOZKY_OP`, názvy jdou
  změnit). Nahrání ve vlákně po commitu (`db.po_commitu`, `disk.na_pozadi`), pak obsah z DB pryč (priloha.obsah = '',
  *_foto.data = '', protokol.pdf / smlouva.podepsany_soubor = NULL; id v disk_id / pdf_disk_id / podepsany_disk_id),
  čtení `disk_zapis.nacti()`. Přílohy poptávky podle druhu, dokumenty firem, podepsané smlouvy, PDF a fotky protokolů,
  fotky montáží a reklamací, PDF nabídky při schválení. Zapnuto = Cloud Run (K_SERVICE) nebo DISK_ZAPNUTO=1 + přepínač
  ve Správě (výchozí vypnuto). Přesun starých souborů tlačítkem (`presun_vse`, advisory lock). Účet aplikace se ukáže
  na stránce (metadata server). Obrázky skladových karet, produktů a návodu zůstávají v databázi (rychlé náhledy).
- 1.9.0: DATA ZAKÁZEK A MODUL NAHRÁT podle Stavby-legal (migrace 052; `app/data.py`, `data_web.py`, `static/nahrat.js`).
  Soubory případů jen přes aplikaci: `/nahrat` (výběr případu a podsložky, drag&drop, kusy 8 MB → `/nahrat/start`
  = resumable relace Drive `disk.relace`, `/nahrat/{id}/kus?od=` = `disk.kus`, server hlídá offset; tabulka `nahravani`;
  po posledním kusu příloha poptávky bez obsahu s `disk_id`, `slozka`, `zdroj = 'data'` + zápis do historie), `/data`
  (případy se složkou a podsložky podle práv, naposledy nahrané), `/data/{P-|OWF-|Z-}` (prohlížeč jen uvnitř podsložek
  s právem – `data.podslozka_souboru` projde rodiče), `/data/{c}/soubor/{id}` (stream `disk.proud`, nikdy odkaz na Drive),
  mazání do koše Disku. Práva po podsložkách: moduly `data_podklady … data_zamereni` (čtení / zápis / mazání, rozsah
  Vše / Jen moje), nová role Projektant (projekt R/W/D, zaměření a podklady R). Nová podsložka 07 Data ze zaměření
  (příloha druhu „zaměření“ i „Vyfotit“ u poptávky). Výchozí složka: CAD → projekt, mračna bodů → zaměření, jinak
  první zapisovatelná. Stažení přílohy jen z Disku se streamuje. Odkazy Data / Nahrát u poptávky a zakázky.
- 1.10.0: ODESÍLÁNÍ E-MAILŮ Z APLIKACE (`app/odeslani.py`, `odeslani_web.py`, šablona `email_napsat.html`; bez migrace).
  Jedno okno `/email/napsat?ucel=…` pro vše, co jde ven: objednávka materiálu dodavateli (PDF z `sestavy.pdf_objednavky_materialu`,
  návrh → odeslaná), nabídka klientovi (PDF Word nabídky nebo z kalkulace, kalkulace → odesláno, PDF k přílohám), smlouva
  k podpisu (PDF v jazyce smlouvy s vloženou nabídkou, koncept → odeslaná), objednávka a poptávka přepravy, obecný e-mail
  z karty firmy / osoby / poptávky / zakázky / dodavatele / čety (odkazy mailto nahrazeny). Přílohy vytváří server (náhled
  `/email/priloha`), vlastní soubory do 25 MB. Odesílatel: schránka uživatele (doména z POVOLENE_DOMENY), při odmítnutí
  společná MARKETING_SCHRANKA se jménem uživatele a Reply-To. Nad ~3 MB příloh koncept + přílohy + nahrávací relace
  (`brany.email_velky`, limit sendMail 4 MB). Podpis z profilu uživatele; zápis do `email_zprava` (směr out, `prirazeno =
  'aplikace'`) s vazbou na firmu / osobu / poptávku / zakázku; stav po odeslání v savepointu (chyba stavu nezruší záznam).
  Návod: kapitola „Odesílání e-mailů z aplikace“ (`38-email.md`). Tlačítka „Odesláno jinak“ / „Označit jako odeslanou“ zůstávají.
- 1.11.0: DATA – VLASTNÍ SLOŽKY A HROMADNÉ STAŽENÍ (`app/data.py`, `data_web.py`, `data_slozka.html`, `nahrat.html/js`;
  bez migrace). Uvnitř podsložek 01–07 složky podle práva zápisu (prohlížeč „Nová složka“, při nahrávání „Do složky“ /
  „Nová složka“, find-or-create, max. 6 úrovní, název bez \\ / : * ? " < > |, tečky na konci pryč; `POST /data/{c}/slozka`,
  `GET /data/{c}/slozky?klic=` JSON). Mazání složky i s obsahem do koše Disku podle práva mazání (přílohy uvnitř →
  smazano, `disk_slozka` cache vyčištěna); podsložky 01–07 smazat nejde. ZIP: `GET /data/{c}/zip[?slozka=]` (celá
  složka / celá zakázka jen z čitelných podsložek) a `POST /data/{c}/zip` (vybrané soubory a složky), ZIP_STORED
  streamovaný z Disku bez dočasného souboru (`zip_proud`, zip64), duplicitní jména „(2)“, limit 3 000 souborů / 8 GB,
  zápis do historie a auditu.
- 1.11.1: Odeslání nabídky klientovi („Poslat klientovi“, „Odesláno jinak“) a „Klient přijal“ jen na nabídce
  (`POST /nabidky/{c}/odeslano`, `/nabidky/{c}/prijato` → stejná logika jako u kalkulace); u kalkulace výrobku se šablonou
  nabídky zůstává jen Připravit nabídku / odkaz na ni. U výrobků bez šablony (RD, Jiné) tlačítka u kalkulace zůstávají.
  Okno e-mailu nabídky se vrací na nabídku.
- 1.13.0: NAPOJENÍ NA STATIKU (statika.comfort-group.cz). Na poptávce záložka **Statika**: „Objednat statický posudek“
  (`POST /poptavky/{c}/statika`, právo poptávky – úprava) pošle do Statiky (`POST /api/v1/projekty`, `X-Api-Key`)
  klienta, místo, sněhovou / větrnou oblast z kalkulace a prvky z předběžné statiky poslední (přednostně schválené)
  kalkulace – carport: krokev (rozpětí, sklon, průřez, materiál) a vaznice (rozpětí, zatěžovací šířka, průřez);
  pergola: krokev a trám; krov: krokev (sklon, rozteč, průřez); krytina a materiál převedené na kódy Statiky,
  nic se nedomýšlí. Projekt ve Statice nese kód OP (jinak číslo poptávky) – opakované odeslání jen aktualizuje.
  Stav posudku a prvků v tabulce `statika_posudek` (migrace 053), „Načíst stav ze Statiky“.
  Zpět: `POST /api/statika/udalost` – podpis `X-Statika-Podpis` (HMAC-SHA256), události `projekt.stav`,
  `projekt.zprava`, `projekt.kos/obnoven` do `statika_udalost` a historie poptávky; po ověření statikem se
  statický výpočet (Word) uloží k přílohám (druh Statika, zdroj „ze Statiky“ → Disk 02 Projektová dokumentace).
  Panel Souvislosti: skupina Statický posudek. Tajemství `wfk-statika-api-key` a `wfk-statika-podpis` (nasazení je
  připojí samo, jakmile existují); adresa `STATIKA_URL` (výchozí https://statika.comfort-group.cz).
- 1.19.2: titulek „CRM WOOD FORTE | Comfort group“ (stránka | CRM WOOD FORTE | Comfort group), značka WF
  (`static/logo_wf.svg`) v hlavičce, na přihlášení a v portálu čet, favicon (SVG, PNG 32, `/favicon.ico`,
  apple-touch-icon); robots.txt navíc úplně zakazuje roboty AI a archivy (GPTBot, ClaudeBot, CCBot, Google-Extended…),
  X-Robots-Tag i `notranslate`.
- 1.19.1: prohra vypne klientovi automatickou lustraci CRIBIS (`cribis_lustrovat`), když nemá jinou otevřenou
  poptávku, nabídku ani rozběhnutou zakázku (`prohra.ma_jine_obchody`), zápis do auditu a do hlášky.
- 1.19.0: VÝHRA 👍 / PROHRA 👎 u nabídky (i u kalkulace výrobku bez šablony; makro `_prohra.html`). Prohra
  (`POST /poptavky/{č}/prohra`, `app/prohra.py`, migrace 062): důvod z výběru + poznámka (nepovinné), poptávka →
  Prohráno, nabídky → odmítnuté / koncepty zrušené, otevřené úkoly a události poptávky a nabídek → zrušené
  (`zruseno_s = prohra:<id>`); volba „nezajímavý klient“ (předvyplněná bez jiných otevřených obchodů) = štítek,
  firma neaktivní, upozornění u poptávky a v oznámení z formuláře; zrušení na kartě firmy, filtr „jen nezajímaví“.
- 1.18.1: RYCHLEJŠÍ PDF NABÍDKY – hotové PDF/Word v mezipaměti `nabidka_soubor` (migrace 061; otisk = data šablony,
  šablona, obrázky, jazyk, slovník překladů, verze), po připravení / uložení / změně jazyka či měny se PDF připraví
  na pozadí (`nabidky.predgeneruj`), stejně ho použije e-mail, „Odesláno“ i smlouva; překlad dokumentu po menších
  dávkách souběžně (až 4); profil LibreOffice se drží mezi převody.
- 1.18.0: NABÍDKY PRO SLOVENSKO V EUR (migrace 060, pravidlo `nabidky_sk`): země podle místa stavby (PSČ 0xx/8xx/9xx,
  „Slovensko“), bez něj podle sídla / DIČ SK → nabídka EUR, DPH 23 % (parametr), jazyk sk; kurz ČNB ke dni přípravy
  + přirážka (výchozí 2 %) zafixovaný v nabídce (`kurz`, `kurz_cnb`, `kurz_den`, `kurz_prirazka`), ceny položek na celá
  eura (pod 100 € na centy). U konceptu ruční měna / kurz (`POST /nabidky/{č}/mena`, přepočet z kalkulace, ruční volba
  drží i při novém připravení). Word `{currency}` = €, smlouva převezme `mena` (částky „Kč“ → „€“ ve `vypln`).
- 1.17.2: CRIBIS – malý semafor (zelený / žlutý / červený) vedle Indexu CRIBIS u poslední lustrace; čte se
  `CompanyIdentification/Semafor` a `SemaforGroup` (skupina propojených firem v bublině), u starších lustrací z uložené
  odpovědi CRIF.
- 1.17.1: CRIBIS – negativní informace u poslední lustrace v zavřené roletce (souhrn aktuální / ukončené), data česky;
  položka s datem konce v minulosti se počítá jako ukončená i bez příznaku Historical (nezvedá riziko).
- 1.17.0: CRIBIS – VAZBY SPOLEČNOSTÍ (Diagram vazeb, `CribisGetRelationsReport`, schéma GlobalRR2.0, migrace 059
  `cribis_vazby`): tlačítko v Kredit a platby, načtení na pozadí (`POST /firmy/{id}/cribis/vazby`, hloubka 1–3, bez
  historických vazeb, zástavních/insolvenčních věřitelů a veřejných zakázek). Diagram jako SVG ze serveru
  (`cribis.rozvrh_vazeb`: sloupce podle vzdálenosti od firmy, semafor, negativní informace, odkaz na firmu v CRM podle
  IČO) + tabulka subjektů. Oprava: úvěrová kapacita z CRIBIS je v tisících – karta ukazuje koruny; finanční situace
  5 = nestabilní, 8 = nehodnoceno; Nápověda CRIBIS podle číselníku CRIF (PD = úpadek do 1 roku, semafor).
- 1.16.6: CRIBIS: tlačítko **Nápověda CRIBIS** v Kredit a platby (rozbalovací legenda Index 10…1 / rating A1…E
  a riziko z `cribis.INDEX10`, finanční situace z `cribis.FINANCNI`, PD, úvěrová kapacita, negativní informace).
- 1.16.5: CRIBIS: volba **Lustrace** na kartě firmy (Kredit a platby, sloupec `zakaznik.cribis_lustrovat`, migrace 058,
  výchozí false pro všechny firmy). Automatická lustrace (`cribis.automaticka_kontrola`) a hlídání termínu kontroly
  (`firmy.kontrola_cribis`) jen u zaškrtnutých firem (dřív podle vztahu zákazník / dodavatel / B2B); ruční lustrace
  u každé firmy. Správa → CRIBIS ukazuje počet zařazených firem a kolik je po termínu.
- 1.16.4: CRIBIS: u kreditu i datum začátku platnosti (Platnost od) s upozorněním, když kredit ještě neplatí.
- 1.16.3: CRIBIS: lustrace plným Global reportem – smlouva (příloha 1, WS – API) zahrnuje jen Global Report
  a Diagram vazeb, roční limit 3 000 unikátních IČ; zkrácený report vracel 203 „došel kredit“.
- 1.16.2: CRIBIS: každá chyba lustrace (i neočekávaná) se zapíše do historie se surovou odpovědí CRIF
  (Správa → CRIBIS → „odpověď CRIF“); neznámý obal reportu se čte z celého <Data>. Úlohy na pozadí: když stejná
  úloha už běží, hláška to řekne (od kdy, uvolnění po přerušení).
- 1.16.1: CRIBIS: `iTradeConsent=false` (iTrade = zvlášť placený zdroj), při 203 (bez kreditu) / 201 postupně plný
  Global report a základní report (bez ratingu – firma se pak nepočítá jako prověřená), v hlášení popis stavu od CRIF,
  použitý report u výsledku; kredit a platnost čitelně. Nasazení vypisuje, zda našlo tajemství CRIBIS (deployer
  potřebuje roles/secretmanager.viewer na `wfk-cribis-*`).
- 1.16.0: CRIBIS CONNECTED – lustrace firem (WS 2.1 SOAP, https://ws.cribis.sk/v2.1/CribisSKWS.asmx, dokumentace
  CRIF 12/2026). `app/cribis.py`: obálka s credentials (Secret Manager `wfk-cribis-uzivatel`, `wfk-cribis-heslo` →
  CRIBIS_UZIVATEL / CRIBIS_HESLO, deploy je přidá sám), `CribisGetGlobalMicroReport` (Index CRIBIS 10 → rating A1…E
  a riziko, finanční situace, PD, úvěrová kapacita, KeyResultsWarning), `CribisGlobalValidateUser` (kredit), stavy
  101–401, volné čtení odpovědi. Migrace 057 `cribis_lustrace` (historie + XML). Karta firmy → Kredit a platby:
  „Lustrovat v CRIBIS“ (na pozadí, zvláštní právo kreditu), poslední výsledek s negativními informacemi.
  Správa → CRIBIS: stav, ověření spojení a kreditu, posledních 30 lustrací. Pravidla: automatická lustrace firem
  po termínu (výchozí vypnuto, denní strop) ve frontě (`automaticka_kontrola`, 3 za běh).
- 1.15.2: Oprava zarovnání polí v řádcích: pravidlo z 1.15.1 mělo vnořené `:has()`, které prohlížeče zahodí
  (pravidlo neplatilo). Teď `.radek>div:has(>label:first-child:not(.zaskrt))` + výjimka pro label se zaškrtávátkem;
  ověřeno měřením poloh polí na 93 stránkách s popisky i bez nich.
- 1.15.1: Fotka uživatele jako pevný čtverec 132 px (ořez na obličej, `.foto-blok`), řádky formulářů: pole s nadpisem
  začínají nahoře (`.radek>div:has(>label…){align-self:flex-start}`) – nápověda pod jedním polem nerozhodí sousední.
- 1.15.0: PROFIL UŽIVATELE, PODPIS V E-MAILECH A WORD NABÍDKY Z PROFILU FIRMY (převzato ze Stavby-legal 0.47–0.48).
  Migrace 056: `uzivatel.funkce/foto/foto_mime/podpis_email`, `podpis_obrazek`. `app/profil.py` (jméno, funkce, fotka),
  `app/podpis.py` (čištění nh3, návrh z údajů s barevným logem, obrázky → cid: přílohy), `profil_web.py`
  (`/muj-profil`, `/uzivatele/foto`, `/uzivatele/podpis`, `/podpis/obrazek`), editor.js ze Stavby (velikost písma,
  odkazy, obrázky). `brany.sestav_email(vlozene=…)` = multipart/related, `email_velky` vložené přílohy Graph.
  Nastavení: Logo firmy – barevné (`logo_dokument`), E-mail pro reklamace, výchozí IČO/DIČ/telefon/e-mail/web
  (`nastaveni_firmy.firma_dokumentu` – prázdné pole = výchozí). Word: značky `{firma…}` a `{createdByPosition}`,
  výchozí šablony bez natvrdo psaných údajů, `docx_sablona.nahrad_obrazky` (logo / foto podle alternativního textu
  nebo obsahu; logo do rámečku s poměrem stran, fotka ořez na rámeček, bez fotky se vynechá).
- 1.14.0: CLAUDE NA KAŽDÉ STRÁNCE s provedením na výzvu (`app/asistent.py`, `asistent_web.py`, `_claude.html`,
  `_claude_zpravy.html`, migrace 055 `claude_zprava`). Na detailu záznamu (souvislosti.rozpoznej) vidí údaje
  a souvislosti, jinde nástroje `najdi`, `detail`, `moje_ukoly`. Nástroj `navrhni_akce`: úprava povolených polí
  záznamu (`asistent.UPRAVY`), nový úkol s vazbou, poznámka do deníku – provádí člověk tlačítkem Provést s právem
  úpravy modulu (úkoly: zápis aktivit); audit `{"claude": true}` + zápis do deníku „navrhl Claude“. Konverzace
  k záznamu sdílená („firma:12“), jinak osobní; zprávy se načítají až po otevření panelu. Poptávka a kalkulace
  mají dál vlastní chat (chat.py). Oprava: styl `.uzivatel` z hlavičky rozbíjel bubliny chatu.
- 1.13.0: ÚLOHY NA POZADÍ – HODINY V HLAVIČCE (převzato ze Stavby-legal). `app/pozadi.py` (`spust`, `presmeruj`,
  `moje`, `videno`; stejná běžící úloha se nespustí dvakrát), `pozadi_web.py` (`/pozadi/stav`, `/otevrit`, `/videno`),
  `_pozadi.html` v liště (obnova à 5 s, po doběhnutí zezelená a rozbalí se), migrace 054 `uloha_pozadi`.
  Na pozadí: poptávka z e-mailu a analýza příloh (Claude; klíč a soubory se kontrolují hned – `ai.over_vstup`),
  příprava nabídky s Claudem a „Přepsat texty“ (`nabidky.over_pripravu`), články VOP/GDPR a přílohy smluv a vzorů
  Claudem, překlad aplikace a návodu (formuláře `/nastaveni/preklady/prelozit`, `/nastaveni/navod-prelozit` místo
  smyčky v JS), přesun souborů na Google Disk. Cloud Run `--no-cpu-throttling`. V testech `pozadi.SYNCHRONNE`.
- 1.12.4: POŘADÍ MENU podle obchodního toku: Přehled, Data, Úkoly, Firmy (+ SMS a marketing), Poptávky, Kalkulace
  (+ Prodej a ceníky), Zakázky, Faktury, Smlouvy, Sklad, Nákup, Logistika, Výroba, Montáže, Reklamace, Číselníky, Správa.
- 1.12.3: PLATNÁ VERZE KALKULACE v přehledech (Kalkulace, Kontrola a schválení, počty na Přehledu, sloupec Kalkulace
  v Poptávkách): přijatá → jinak nejnovější nezamítnutá → jinak nejnovější (`kalkulace.ROZHODUJICI`). Zamítnutá
  varianta už nepřekryje odeslanou nabídku; nová verze rozpracovaná po odeslání se ukáže. „celkem N verze“ s nápovědou.
- 1.12.2: OPRAVA KÓDOVÁNÍ E-MAILŮ. Exchange (Graph sendMail) špatně dekódoval quoted-printable se zalomením LF –
  po měkkém zalomení „=“ zmizel další znak („=ájem“, „NWF-2=-0002“, „<=>S pozdravem“). `brany.sestav_email` teď
  kóduje text i HTML vždy base64 a `brany.mime_bajty` zapisuje MIME s CRLF. Podpis: telefon ve tvaru
  +420 601 539 267, web a e-mail v HTML jako odkazy. Test `test_mime_bez_quoted_printable_a_s_crlf`.
- 1.12.1: ESTETICKÝ ÚKLID. Mřížka (`mrizka.js`): lišta, tabulka a patička jsou jeden celek uvnitř karty/panelu
  (skrytá záložka už nenechá lištu viset pod kartou), vodorovně se posouvá jen tabulka (`.mrizka-svitek.posun`),
  tlačítka „+ Úkol / + Událost“ jsou v liště. Úkoly: kulaté tlačítko „hotovo“ místo modré grafiky; sloupec
  zaškrtávátek pro hromadné akce jen v hlavním seznamu Úkolů (`aktivity_seznam(..., vyber=true)`), v záložkách
  poptávky/zakázky/firmy ne. Audit: čitelný sloupec „Změna“ (filtr `zmeny_auditu`), jména místo e-mailů (filtr
  `jmeno` ve všech šablonách). Výběr ze seznamu vyplní buňku, vstupy v číselných sloupcích vpravo, jednotka na
  řádku, telefony bez zalamování (`.tel`), odstup tlačítek pod formulářem, dlaždice KPI a faktur v jedné řadě,
  podtržené nadpisy karet, mobil (hlavička, svislé záložky, řádky formulářů, tabulky s posunem), české tvary
  počtů, ikony „+“ u tlačítek Nový/Nová, odstraněné zdvojené počty záznamů.
- 1.12.0: KLIENT A OBCHODNÍ PŘÍPAD V SOUVISLOSTECH. Karta firmy → Komunikace → „Vše u klienta“ (`app/casova_osa.py`):
  časová osa ze všech modulů (e-maily vč. textu, SMS, chaty, úkoly založené/splněné, události poptávek, nabídky, události
  zakázek, smlouvy, protokoly, montáže, reklamace/servis, faktury, audit karty), každý zdroj podle práva čtení, filtr
  kategorií a hledání, rozbalení s podrobnostmi a odkazem; 400 položek, „Zobrazit starší“ (`?osa=vse`). Pravý panel
  (`souvislosti.py`): `pripad()` najde obchodní případ záznamu (i úkolu přes vazby), `_retez()` = zakázka → nabídky →
  kalkulace → poptávka → smlouvy, protokoly, montáže, reklamace, servis, faktury, přepravy, úkoly, e-maily; u úkolu
  nahoře „Navázáno na“; `bez_opakovani` (každý odkaz jednou, ne na sebe); „Úkol k tomuto záznamu“ (`novy_ukol`).
  Vazby úkolů nově i na nabídku, smlouvu, montáž, reklamaci, servis (`aktivity.VAZBY`, výběry, `pripad_vazby` doplní
  poptávku/zakázku/firmu). Pravidlo `ozvat_se_po_nabidce` (Platí, 5 prac. dnů): po odeslání nabídky úkol vlastníkovi
  poptávky navázaný na nabídku, firmu a osobu (`kalkulace.ukol_ozvat_se`).

## Vzhled a jeho nastavení (v1.20.0, převzato z CRM DEV Stavby 0.36)
- Pozadí stránky je bílé, světle šedě jsou podbarvené jen formuláře, karty a panely. Vstupní pole zůstávají bílá s výraznějším rámečkem.
- Mřížky (`table.seznam`) mají šedé záhlaví, každý druhý řádek podbarvený, menší písmo (13 px) a výraznější linky.
- Šířku sloupce mřížky jde změnit tažením za pravý okraj záhlaví, dvojklikem se vrátí. Spolu se skrytými sloupci
  (tlačítko Sloupce) si ji pamatuje prohlížeč pro danou stránku; „Výchozí sloupce a šířky“ vrátí obojí.
- **Správa → Vzhled aplikace** (`/nastaveni/vzhled`, právo správa): barvy ploch, velikost a barva nadpisu stránky,
  nadpisu formuláře, nadpisu sekce, popisků polí, písmo a barvy mřížek. Náhled se mění hned při psaní; po uložení platí
  pro všechny (do 30 s na všech instancích). Hodnoty jsou v `nastaveni` pod klíčem `vzhled`, do stránek (i portálu čet)
  se vkládají jako proměnné CSS `--v-…` (`app/vzhled.py`, stejné názvy ve všech aplikacích Comfort group), výchozí hodnoty má `styl.css`.

## Vzhled (v0.43.0)

- **Tlačítka**: Uložit / Založit / Přidat / Schválit zeleně (`btn ulozit`), Smazat / Odebrat / Vyřadit červeně
  (`btn smazat`, dříve `cerveny`), zrušení objektu červeně obrysem (`btn smazat jemne`); všechna mají hover (ztmavení,
  stín, mírné nadzvednutí). Nové tlačítko uložení = třída `ulozit`, smazání = `smazat`.
- **Drobečková navigace** v `base.html` nad každou stránkou: Přehled › modul › (podmodul) › stránka. Vlastní mezikroky
  stránka dává blokem `{% block drobky %}<a href="/poptavky">Poptávky</a> › <a …>P-26-0001</a>{% endblock %}`
  (bez koncového ›, název stránky se doplní z bloku `titulek`).
- **Linky**: nadpisy sekcí v kartách oddělené tenkou linkou, ve formulářích oddíly `<div class="oddil-nadpis">…</div>`
  uvnitř `.mrizka` (karta firmy, přeprava), `hr` / `.oddel`, `.tlacitka-formulare` s linkou nad tlačítky.
- **Svislé záložky** `.svisle` (seznam vlevo, obsah vpravo, na mobilu vodorovný posuvný pruh): Nastavení (Obecné,
  Výrobky, Další nastavení – odkazy na Pravidla, Šablony nabídek, Šablony sestav, Střediska, Číselníky kategorií),
  Šablony nabídek (výrobky), Pravidla (oblasti), Šablony sestav (kde se generuje).
- Karty s jemným stínem, záhlaví tabulek podbarvené, zvýraznění řádku pod myší.
- v0.43.1 **karta firmy**: 6 hlavních záložek se podzáložkami (`SKUPINY` v `app/firmy_web.py`) – Základ (Základ, Osoby,
  Adresy), Obchod (Obchod, Nákup, Kredit a platby, Ceník), Komunikace (Komunikace a úkoly, Historie), Reklamace, Servis,
  Dokumenty; `?tab=` zůstává podle podzáložky, počty se u hlavní záložky sčítají.

## Konec Raynetu (v0.42.0)

- Aplikace už do Raynetu nic neposílá (smazán `app/raynet.py`, tlačítko přenosu, synchronizace stavu
  `/api/raynet/synchronizace`, `/api/raynet/vystup`, Raynet ID uživatelů / firem / osob ve formulářích, pravidlo
  „nabídka až po přenosu do Raynetu“). Sloupce `raynet_id` v DB zůstávají jen jako historie převodu.
- Při schválení kalkulace `app/obchodni_pripad.py`: kód **OWF-RR-NNNN** (tabulka `op_rada`, navazuje na nejvyšší
  použitý kód roku), úkol obchodníkovi „odeslat nabídku“ (bez obchodníka výchozí z Nastavení → Firma), složka OP
  na Disku. Pole výrobků (dříve vlastní pole OP) jsou v `app/pole_vyrobku.py` + `app/pole_op.py` – vychází z nich
  texty nabídek.
- Úkoly z poptávek: nová poptávka z formuláře → úkol pro řešitele poptávek (Nastavení → Firma, výchozí Petra
  Čejková) podle úplnosti; **chat z webu** `POST /api/chat/web` (x-wfk-token, pole webhooku chatu) → klient,
  přepis chatu na kartě firmy (Komunikace) a v seznamu Firmy → Chaty z webu, úkol kontaktovat klienta
  (`app/chat_z_webu.py`, tabulka `chat_web`).
- Jednorázový **převod z Raynetu** (proběhl 11. 12. 2026, pak stránka i `app/raynet_import.py` odstraněny, z nasazení
  odebrány RAYNET_* a klíč `wfk-raynet-klic` – v Secret Manageru zůstal, jde smazat): firmy mimo
  kategorii Klient (Architekt → Projektant / architekt, Interiérový designer, Stavební firma), sídlo, kontakty,
  poznámka, splatnost a prověrka B2B, štítky jako skupiny; OP Holubec a Raven jako poptávky s parametry,
  kalkulací V1 a úkolem Petře na 11. 1. 2027.
- **API pro Make** (x-wfk-token, form i JSON): `POST /api/crm/klient` (najde podle IČO / e-mailu / telefonu, jinak
  založí; `vztah` může být víc kódů oddělených čárkou, např. `b2b,stavebni_firma`; volitelně kontaktní osoba,
  kredit_poznamka, splatnost) a `POST /api/crm/ukol` (řešitel e-mail nebo `resitel_poptavek` / `obchodnik` /
  `planovac`; vazba přes firma_id, kod_op, poptávku, zakázku, IČO nebo e-mail).
- Make přepojené na aplikaci: chat WF, neúplná poptávka, Poptávka RD, B2B spolupráce (ARES prověrka zůstává,
  výsledek jde do kredit_poznamka firmy), iDoklad denní kontrola, Statika – nový projekt. Pozastavené: synchronizace
  stavu z Raynetu, B2B kontrola partnerů, staré „Integrace Wood Forte – Krovy / Pergola / Carporty / B2B“
  (posílaly WF poptávky do Raynetu CGCZ), pomocník Raynet GET. Raynet CGCZ dál používají jen PA / SL / legalizace.

## Zálohy a obnova databáze

- Nastavení (jednou, Google Cloud Shell): `bash skripty/zalohy_nastav.sh` – denní automatické zálohy Cloud SQL
  `wfk-db` (30 dní), obnova k libovolné minutě (PITR, 7 dní), ochrana instance proti smazání a každou neděli
  ve 2:30 export SQL do úložiště `gs://<projekt>-wfk-zalohy` (verzované, starší verze se mažou po roce).
- Aplikace samotná se obnoví z GitHubu (push do main = nové nasazení) a obrazů v Artifact Registry; soubory
  zakázek jsou na Google Disku, tajné údaje v Secret Manageru.
- **Obnova** (vždy nejdřív do kopie, ne přes ostrou DB):
  - k času: `gcloud sql instances clone wfk-db wfk-db-obnova --point-in-time=2026-12-11T18:00:00Z`
  - z denní zálohy: `gcloud sql backups list --instance=wfk-db`, pak
    `gcloud sql backups restore <ID> --restore-instance=wfk-db-obnova --backup-instance=wfk-db`
  - z týdenního exportu: `gcloud sql import sql wfk-db-obnova gs://<projekt>-wfk-zalohy/wfk-db-tydenni.sql.gz
    --database=<db>` (starší verze: `gcloud storage ls -a gs://<projekt>-wfk-zalohy/`)
  - po kontrole přepnout aplikaci: v Secret Manageru nová verze `wfk-database-url` na obnovenou instanci a
    v `nasazeni.yml` `SQL_INSTANCE`, prázdný commit = nasazení. Kopii po skončení smazat (účtuje se).

## Nabídky ze šablon výrobků (v0.41.0)

- U schválené kalkulace **Připravit nabídku** → `/nabidky/<NWF-RR-NNNN>` (řada od 1, migrace 032 `nabidka`,
  `nabidka_rada`, `nabidka_sablona`). Texty jako dřív vlastní pole nabídky v Raynetu – parametry, v ceně, není
  v ceně, termín, platby, DPH – počítá `app/nabidka_texty.py` (převzato 1 : 1 ze scénářů Make „Nabídka … –
  vygenerovat nabídku z OP“, vstupem jsou stejná pole OP z `raynet.vlastni_pole` a list Výstup kalkulace);
  oslovení, úvod a popis řešení píše Claude podle pravidel výrobku (výchozí z listu AI_Nabídka, úprava
  Správa → Šablony nabídek). Texty jdou upravit, pak **PDF** a **Word** ze šablony výrobku.
- Šablony `app/sablony_nabidek/<výrobek>.docx` (výchozí WOOD FORTE), vlastní nahrání v Nastavení; značky jako
  Raynet / docxtemplater (`{code}`, `{companyName}`, `{NAB_…}`, `{#items}…{/items}`, `{#hasVatBreakdown}`,
  `{~~description}`) vyplňuje `app/docx_sablona.py`; PDF dělá LibreOffice v kontejneru (`soffice`, Liberation
  místo Arial; Cloud Run 1 GiB).
- „Odesláno klientovi“ uloží k přílohám PDF nabídky ze šablony (je-li připravená) a nabídku uzamkne;
  „Klient přijal“ ji označí přijatou. Seznam Kalkulace → Nabídky. Scénáře Nabídka v Make jsou pozastavené.

## Faktury jen z aplikace (v0.40.1)

- Synchronizace s iDokladem aktualizuje jen doklady vystavené z aplikace (záloha, doplatek, daňový doklad –
  `faktura.vystavil`); ostatní faktury z iDokladu se nenačítají. Migrace 031 odstranila doklady načtené první
  synchronizací (v iDokladu zůstávají). Zálohy vystavené ručně v iDokladu dál hlásí Make (`/api/zakazky/zaloha`).

## Logistika (v0.40.0)

- Modul **Logistika** (`/logistika`, `app/logistika.py`, migrace 030 `preprava`, `preprava_nabidka`, `preprava_udalost`,
  právo `logistika`): přepravy typu expedice zakázky, dovoz materiálu, přesun mezi sklady, jiná. Stavy koncept →
  poptáno → nabídky → objednáno → naloženo → doručeno (zrušeno, obnovit jako koncept).
- **Nová přeprava** ze zakázky (`?zakazka=`: odkud = výrobní středisko, kam = místo realizace, termín expedice) nebo
  z objednávky materiálu (`?objednavka=`: od dodavatele na cílový sklad); zadání: okno nakládky, vykládka, náklad,
  hmotnost, palety, nejdelší kus, požadavky (hydraulická ruka, plachta, návěs…), kontakty, poznámka.
- **Poptávka více dopravcům**: dopravce = firma v CRM se vztahem „Dopravce“ (`/logistika/dopravci`). E-maily
  odchází přes Microsoft 365 (`brany.email_odesli`), bez něj odkazy mailto k ručnímu odeslání. Nabídky (cena,
  měna, termín, poznámka, odmítl) se zapisují k dopravci, nejlevnější je označená; **Vybrat a objednat** nastaví
  dopravce a sjednanou cenu, ostatní nabídky „nevybrán“ a pošle objednávku s PDF sestavou „Objednávka přepravy“.
- Doručení se skutečnou cenou; sekce **Doprava** na zakázce a objednávce sčítá náklady (skutečná, jinak sjednaná
  cena, po měnách). Seznam: dlaždice (k poptání, čeká na nabídky, nakládka do 7 dnů, po termínu, náklady měsíce),
  mřížka s hromadným zrušením a exportem, sestava „Přehled přeprav“ (PDF / Excel).

## Šablony sestav (v0.39.0)

- Správa → **Šablony sestav** (`/nastaveni/sestavy`, `app/sestavy.py`, migrace 029 `sestava_nastaveni`): seznam
  sestav podle kontextu (kalkulace, zakázka, seznam zakázek, výroba, produkt, ceník, skladová karta, sklad,
  objednávka, faktura, faktury) – zapnout / vypnout (i hromadně), vlastní název, formáty PDF / Excel, text pod
  hlavičkou, zápatí, orientace, barva, logo; „Ukázka“ na posledním záznamu.
- Navržené sestavy („dokument“): zakázkový list, seznam zakázek, plán výroby, produktový list, skladová karta,
  výpis skladu, neuhrazené faktury – generátor vrací strukturu bloků (údaje, tabulka se součty, text, obrázek),
  `app/sestavy_render.py` ji vykreslí do PDF (DejaVu, logo, barva, zápatí, číslo strany) nebo Excelu.
  Stávající výstupy („odkaz“): nabídka čistá / grafická, ekonomické zhodnocení, ceník PDF / Excel, objednávka,
  faktura z iDokladu – v nastavení jde zapnout / vypnout a přejmenovat.
- V modulech tlačítko **Tisk a sestavy** (`_sestavy.html` → `sestavy_menu(sestavy_pro(u, kontext, id=…))`);
  `GET /sestavy/<kód>.<pdf|xlsx>?id=…` (právo modulu + Tisk / Export). Nová sestava = položka v `SESTAVY`.

## Faktury z iDokladu (v0.38.0)

- `app/idoklad.py` (API v3, OAuth client credentials: IDOKLAD_CLIENT_ID + IDOKLAD_APPLICATION_ID v proměnných
  repozitáře, IDOKLAD_CLIENT_SECRET = Secret Manager `wfk-idoklad-secret1`, zapíná IDOKLAD_ZAPNUTO=1),
  `app/faktury.py`, `/faktury`, migrace 028 (`faktura`, `faktura_synchronizace`), modul práv `faktury`.
- Synchronizace: tlačítko na /faktury nebo `POST /api/faktury/synchronizace` (x-wfk-token, Make každou hodinu);
  zálohové, vydané faktury a dobropisy změněné od poslední synchronizace (poprvé od 1. 1. loňského roku).
  Párování: kód OWF / číslo zakázky / poptávky v čísle objednávky, popisu, poznámce nebo VS → zakázka; IČO → firma;
  ruční přiřazení synchronizace nepřepíše. Uhrazená zálohová faktura u zakázky zapíše zálohu (brána zálohy).
- U zakázky sekce Fakturace: cena, zálohy (uhrazené), vyfakturováno, zbývá; „Vystavit zálohovou fakturu“
  (procento z ceny, výchozí záloha % firmy, jinak 50 %), „Vystavit doplatek“ (zbývající částka), u uhrazené
  zálohy „daňový doklad“ (PUT ProformaInvoices/{id}/Account). Odběratel se v iDokladu najde podle IČO / e-mailu /
  názvu, jinak se založí. Faktury firmy na kartě firmy → Kredit a platby.

## Úkoly, kalendář a přehled z widgetů (v0.37.0)

- **Vazby úkolu / události** (migrace 027, `aktivita_vazba`): klient (firma) a osoba + libovolný počet vazeb typu
  poptávka, zakázka, objednávka, produkt, skladová karta, dodavatel, marketingová akce, prodejní ceník, zdroj
  (výběr typu → okno se seznamem záznamů, `app/vybery.py`). První poptávka / zakázka se propíše do sloupců
  (přehledy na poptávce a zakázce). `/ukoly?vazba=karta:12`, `/aktivity/nova?vazba=typ:id`.
- **Popis** = formátovaný text (`static/editor.js` na `<textarea data-editor>`: tučné, kurzíva, podtržení, barva,
  odkaz, zarovnání, odrážky, nadpis); server ho čistí (`nh3`, `aktivity.cisty_html`).
- **Úkol už splněný / událost už proběhla** při založení; **soukromá aktivita** – vidí ji řešitel, zakladatel
  a účastníci, ostatním v kalendáři jen „Soukromé“.
- **Místo konání** s návrhy z map (`GET /api/misto`, `mapy.hledej_misto`): Google Maps (Places API (New) Text
  Search, jinak Geocoding API; klíč wfk-maps-key) nebo Mapy.cz (`/v1/suggest`, klíč wfk-mapycz-key, proměnná
  MAPYCZ_ZAPNUTO=1) podle pravidla **Mapy pro místa a adresy** (Správa → Pravidla → Obecné). Ukládá souřadnice,
  typ lokality a zdroj; „Otevřít v mapě“.
- **Kalendář**: den / týden (5 dní) / týden (7 dní) / měsíc, pole data, zobrazení si pamatuje (cookie).
- **Přehled z widgetů** (`app/prehled.py`, `uzivatel.prehled`): úkoly po termínu, nadcházející, schůzky a události,
  delegované, čeká na vás, obchodní souhrn (měsíc / rok: nové poptávky, odeslané nabídky, vyhrané zakázky a obrat,
  úspěšnost; částky s právem „ceny“), graf obratu za 12 měsíců (SVG), moje poptávky, moduly, administrace.
  „Upravit plochu“: přetažení, velikost malý / střední / široký, pastelová barva, skrýt; `POST /prehled/rozlozeni`.

## Střediska a skladová karta (v0.27.0)

- **Střediska** (`/strediska`, `app/strediska.py`, migrace 018): provoz = středisko (Rýmařov CZ/CZK, Snina SK/EUR,
  další kdykoli – nové středisko si rovnou založí sklad). Pod středisko patří sklady, zdroje výroby (svátky podle
  země střediska), fronta (pohled), nákup na jeho sklady a zakázky (hlavní středisko; operace mohou běžet na
  zdrojích jiného střediska). Společné: skladové karty, dodavatelé, obchod, číselníky kategorií.
- **Přístup**: uživatel má přiřazená střediska (Uživatelé), admin vidí všechna; bez přiřazení zatím všechna
  („bez omezení“). **Přepínač** v záhlaví (cookie `wfk_stredisko`): jedno středisko nebo „všechna“; filtruje
  sklad (sloupce skladů, pohyby), zakázky (hlavní středisko nebo operace na jeho zdrojích), výrobu (fronta,
  vytížení, zdroje), nákup (potřeba, objednávky). Zápisy do nepřístupného skladu / střediska = 403.
- **Fronta** zůstává jedna společná priorita; v pohledu střediska se ↑ ↓ posouvá vůči sousední zobrazené zakázce.
- **Skladová karta v záložkách** (migrace 019): Základ (kód, kategorie z číselníku s tlačítkem +, rozměry,
  nákupní jednotka, váha kusu a nákupní jednotky – prázdná = kusy × váha), Dodavatel (lhůta se propíše
  z dodavatele, obchodní zástupce dodavatele), Web a obrázek (URL produktu, obrázek ≤ 10 MB, zmenšený na
  1600 px v DB), Výrobky (ikony, klíče výrobků), Sklady a minima.
- **Číselníky kategorií** (`app/kategorie.py`, tabulka `ciselnik_hodnota`): hodnota se přidá z formuláře
  (`POST /api/ciselnik/<číselník>`, komponenta `_ciselnik.html` + `static/ciselnik.js`), správa v Správa →
  Číselníky kategorií; nový číselník = řádek v `kategorie.CISELNIKY`.

## Etapa 3d – nákup (v0.26.0)

- **Dodavatelé** (`/nakup/dodavatele`): název, IČO, e-mail pro objednávky, telefon, kontakt, výchozí dodací lhůta.
  Na skladové kartě se dodavatel píše názvem; neznámý se založí sám (migrace 017 převedla dosavadní texty).
- **Co objednat** (`/nakup`, `app/nakup.py`): po kartě a skladu časová osa – stav skladu, otevřené objednávky (k
  potvrzenému / požadovanému termínu, jinak za dodací lhůtu), rezervace zakázek (k „potřeba do“, jinak
  k plánovanému začátku výroby z fronty, jinak k termínu výroby). Chybí = nejhlubší propad pod nulu, nebo do
  minimální zásoby. „Objednat do“ = potřeba od − lhůta (karta, jinak dodavatel); po termínu červeně „pozdě“.
  Návrh na celé nákupní jednotky.
- **Objednávky** (`/nakup/objednavky`, OBJ-RR-NNNN): z vybraných řádků jedna objednávka na dodavatele a cílový
  sklad (návrh se už počítá jako objednané). Stavy návrh → odeslaná → potvrzená (potvrzený termín) → částečně
  přijatá → přijatá; zrušení, uzavření zbytku. Tisk / PDF (`…/tisk`) a e-mail dodavateli (mailto).
- **Příjem proti objednávce**: po položce, v MJ nebo kusech, i částečně; přepis kusů na paletu, cena za MJ
  (jinak z objednávky), EUR kurzem ČNB; pohyb nese číslo objednávky a dodací list (`pohyb.objednavka_polozka_id`).
- Sklad ukazuje u karty sloupec Objednáno. Role: sklad = objednávky, příjem, dodavatelé; nákup vidí sklad,
  plánovač, technik, obchodník, čtenář, správce cen (výroba ne – ceny).

## Etapa 3c – zdroje, fronta a plán výroby (v0.25.0)

- **Zdroje** (`/zdroje`): stroje, pracoviště a montážní čety v jednom číselníku. Stroj / pracoviště: operace, které
  dělá (formátování, CNC obrábění, broušení, povrchová úprava, balení, expedice), provoz (sklad), kapacita v hodinách
  za pracovní den, pracovní dny, státní svátky ČR, odstávky (i částečné). Četa: výchozí místo, e-mail, telefon
  (pro poptávku montáže v kroku 3e).
- **Operace zakázky** (detail zakázky, karta Výroba): hodiny na operaci a zdroj (prázdný = automaticky stroj
  s touto operací, přednostně ve výrobním skladu zakázky). Do importu XML kusovníku (3b) jde o odhad; dílce pak
  doplní operace s původem „kusovník“. Hotové operace označí výroba / plánovač a plán je už nepočítá.
- **Fronta** (`/vyroba`): zařadit jde jen zakázka v přípravě s uhrazenou zálohou (nebo výjimkou admina); stav
  Ve frontě / Ve výrobě = místo ve frontě, jiný stav (pozastaveno, expedováno, storno…) zakázku z fronty vyřadí.
  Posun ⇈ ↑ ↓ přepočítá termíny všech.
- **Plán** (`app/vyroba.py`, konečná kapacita): zakázky podle pořadí, operace za sebou, každá bere volné hodiny
  svého zdroje den po dni od dneška (ne dřív než „materiál k dispozici od“); další operace smí začít týž den.
  Plán se neukládá, počítá se při každém zobrazení. Upozornění: chybí časy / zdroj, chybí materiál, expedice po
  požadovaném termínu.
- **Vytížení** (`/vyroba/vytizeni`): hodiny / kapacita po týdnech (8–52 týdnů), barvy 75 % a 95 %.
- Role: plánovač = fronta a zdroje; technik + plánovač = časy operací; výroba + plánovač = hotové operace.
- v0.25.1: svátky podle země provozu (sklad.zeme: Rýmařov CZ, Snina SK; SR bez 1. 9. od 2024 a 17. 11. od 2025,
  8. 5. a 15. 9. jen v roce 2026 pracovní dny); výchozí pracoviště PR-01–PR-06 Rýmařov a PR-07–PR-12 Snina
  (jedna operace, 8 h/den) – založí se jen do prázdného číselníku, přejmenují se v aplikaci.

## Levé menu (v0.24.1)

Hlavní menu je v levém panelu: moduly s ikonami a rozbalovacími podmoduly (jako v Raynetu). Definice modulů,
podmodulů a rolí je v `app/menu.py` (nový podmodul = jeden řádek). Aktivní modul se rozbalí sám, další si uživatel
rozbalí šipkou (pamatuje si prohlížeč). Tlačítkem „Sbalit menu“ zůstanou jen ikony a podmoduly se ukážou po najetí myší.
Na tabletu a mobilu (pod 980 px) se menu otevírá tlačítkem vlevo nahoře.

## Etapa 3a – sklad a zakázky (v0.24.0)

- **Sklady** Rýmařov (Kč) a Snina (EUR). **Skladová karta** (`/sklad`): kód, druh sortimentu, rozměry, nákupní
  jednotka (paleta, balík) s ručně zadaným počtem kusů, dodavatel, dodací lhůta v týdnech, minimální zásoba po
  skladech, nepovinná vazba na ceník; jde založit i mimo ceník. Umístění v regálech je v datech připravené.
- **Pohyby v kusech** (`app/sklad.py`): počáteční stav, příjem (palety → kusy, počet kusů na paletu jde při příjmu
  přepsat), výdej (do zakázky nebo bez ní; nesáhne na rezervace jiných zakázek), převod mezi sklady, inventura.
  Ocenění v nákupních cenách (vážený průměr); EUR → Kč kurzem ČNB ke dni nákupu (stažený a uložený v tabulce
  `kurz`, jde zadat ručně). Stav = součet pohybů, volné = stav − nevydané rezervace.
- **Zakázky** (`/zakazky`, `app/zakazky.py`): Z-RR-NNNN vznikne z přijaté verze kalkulace (Klient přijal nebo
  výhra OP v Raynetu). **Brána zálohy:** dokud není uhrazená zálohová faktura, zakázku nejde posunout dál, zadat
  termíny ani rezervovat materiál; výjimku s důvodem smí jen administrátor. Úhradu hlásí iDoklad přes Make:
  `POST /api/zakazky/zaloha` (klíč jako příjem; `zakazka` / `kod_op` / `poptavka` / `raynet_op_id`, `datum`,
  `doklad`, `castka`) → zakázka přejde do přípravy výroby. Rezervace materiálu ukáže, kolik kusů chybí; výdej
  z rezervace, vydaný materiál v nákupních cenách, storno uvolní rezervace.
- Nové role **Sklad a nákup** a **Plánovač**; výroba vidí zakázky a sklad bez cen a vydává materiál.

## Přenos do Raynetu (v0.23.0)

- **Při schválení kalkulace** (a tlačítkem „Přenést do Raynetu“ u schválené verze) aplikace přímo přes Raynet API
  (`app/raynet.py`, uživatel `RAYNET_UZIVATEL`, klíč Secret Manager `wfk-raynet-klic`, zapíná `RAYNET_ZAPNUTO=1`):
  dohledá nebo založí klienta (Raynet ID → IČO → e-mail; firma s kontaktní osobou), založí obchodní případ
  (typ podle výrobku, zdroj „webový formulář“, vlastník = obchodník poptávky podle Raynet ID v Uživatelích, jinak
  Nastavení → Firma), zapíše parametry do vlastních polí výrobku (`app/raynet_pole.py`, vygenerováno
  z konfigurace polí Raynetu: KRO_, PER_, CAR_, SCH_, DVE_, STO_/STUL_/LAV_, POS_, AKU_) a cenu, verzi, kontrolu,
  vzdálenost, odkaz na kalkulaci. Položky OP = řádky nabídky schválené verze s DPH podle kalkulace.
- **Další verze** aktualizuje stejný OP: pole se přepíšou, položky se nahradí. OP založený dřív (ručně nebo starým
  scénářem v Make) se najde podle kódu OWF. Rekalkulace se dělají jen v aplikaci.
- Úkol v Raynetu pro obchodníka (jinak řešitel z Nastavení): odeslat nabídku Vn klientovi, další pracovní den 9:00.
- **Složka OP na Disku** (`app/disk.py`, `DISK_ZAPNUTO=1`, účet služby musí být členem sdíleného disku):
  Obchodní případy / rok / klient / „kód – výrobek“ / 01–03, PDF nabídky každé přenesené verze do 01 a přílohy
  poptávky do 02. Odkaz se uloží k poptávce i do popisu OP.
- Chyba přenosu nezastaví schválení: uloží se k poptávce (červeně u kalkulace) a do historie, přenos jde zopakovat.
- **Nabídky v Raynetu:** scénáře Make „Nabídka … – vygenerovat nabídku z OP“ berou hodnoty listu Výstup z aplikace
  (`GET /api/raynet/vystup?op=<id OP>`, stejný klíč, tvar odpovědi jako Google Sheets values:batchGet).
- **Stav zpět:** `POST /api/raynet/synchronizace` (stejný klíč jako příjem, volá Make každou hodinu) – výhra OP v
  Raynetu = poptávka vyhraná a přenesená verze přijatá; prohra / storno = poptávka prohraná / zrušená.

## Příjem poptávek z formulářů a vzdálenost z mapy (v0.22.0)

- **Tally → Make → aplikace:** scénář Make „WF Tally → kalkulační aplikace“ předá odpověď formuláře beze změny na
  `POST /api/prijem/tally` (hlavička `X-WFK-Token` = Secret Manager `wfk-prijem-token`, zapíná proměnná repozitáře
  `PRIJEM_ZAPNUTO=1`). Aplikace dohledá nebo založí zákazníka (IČO s ARES + kontaktní osoba, jinak e-mail), založí
  poptávku se zdrojem „formulář“, převede odpovědi na parametry (štítky polí = list Vstupy matic,
  `app/prijem_stitky.py`), stáhne soubory do Příloh, spočítá vzdálenost, Claude rozebere přílohy (doplní jen prázdné
  parametry, rozpory zapíše do historie) a spočítá kalkulaci V1. Stejná odpověď (responseId) se nezaloží dvakrát.
- Odpověď pro Make: odkaz na poptávku, předmět a HTML e-mailu Luďkovi a údaje pro e-mail klientovi s návodem v PDF
  (stav „poradit“ / „zaměření“ / „neúplná“ podle stejných pravidel jako dřívější scénáře). Do Raynetu se nic neposílá.
- **Vzdálenost z mapy** (`app/mapy.py`, Google Maps Distance Matrix API, klíč `wfk-maps-key`, `MAPY_ZAPNUTO=1`):
  jedna cesta po silnici z nejbližší provozovny (Nastavení → Firma → Provozovny, výchozí Praha 9 – Vinoř a Rýmařov).
  Počítá se při příjmu z formuláře, při změně místa realizace a tlačítkem u poptávky; vyplní parametr
  „Vzdálenost“ (zdroj „mapa“, ruční hodnotu technika nepřepíše).
- U krovu, pergoly a carportu se prázdný **nájezd čety** dopočítá ze vzdálenosti: denně tam a zpět, s ubytováním
  jednou za každý začatý týden montáže.

## Schodiště, dveře, stoly a lavice, postele, akustika (v0.21.0)

- Enginy `app/engine/schodiste.py`, `dvere.py`, `stoly.py`, `postele.py`, `akustika.py` = přepis šablon matic
  (listy Výpočet, Kalkulace, Nabídka, Výstup), parametry poptávky v `*_parametry.py`. Shoda na korunu se vzorovou
  poptávkou šablony: schodiště 187 680 Kč, dveře 101 020 Kč, stoly a lavice 54 450 Kč, postele 78 690 Kč,
  akustika 99 240 Kč (`tests/data/*_sablona_v1.json`, test i hodnot listu Výstup).
- Minimální zisk malé zakázky se u těchto výrobků řídí **náklady vlastní výroby** (bez dokumentace, dopravy
  a subdodávek), ne plochou; položky nabídky navyšují jen vybrané sekce (subdodávky ne), akustika dělí společné
  sekce mezi stěnu, strop a zavěšené lamely podle podílu ploch.
- Pravidlo aplikace: prázdná **vzdálenost** (vyplňuje technik) = doprava a ubytování se nepočítají, nabídka jde ke
  kontrole. Chybějící rozměry dosadí engine z Parametrů a pošle nabídku ke kontrole (jako matice).
- Import matice funguje pro všechny výrobky; Nastavení má záložku každého výrobku (úvod, závěr, fotka, kontrola
  číselníků). Číselníky → Import → Šablona kalkulace načte i tabulky Parametrů s více sloupci (tvar schodiště,
  provedení dveří, zárubně, typ postele).

## Pergoly a carporty (v0.20.0)

- **Nastavení po záložkách** (v0.20.1): Firma · Nabídka obecně (platnost, oslovení, obecný úvod, šablona, logo,
  výchozí fotka) · Krov · Pergola · Carport · Schodiště · Dveře · Stoly a lavice · Postele · Akustika. Záložka výrobku má vlastní úvod dopisu (prázdné = obecný), velké pole
  pro závěr nabídky s tlačítkem „vrátit výchozí text“ a vlastní fotku do grafické nabídky (bez ní se použije
  výchozí). Každá záložka ukládá jen svá pole. Nahoře je kontrola číselníků: počet parametrů výrobku a zkušební
  výpočet vzorové poptávky (chybějící parametry, ceny v ceníku nebo klíče pracnosti se ukážou červeně).

- **Engine pergoly** (`app/engine/pergola.py`) = přepis matice WF_Sablona_Kalkulace_Pergola (šablona v11);
  **engine carportu** (`app/engine/carport.py`) = přepis matice WF_Sablona_Kalkulace_Carport včetně listu Statika
  (předběžný návrh průřezů krokví, podélných, středních / hřebenových vaznic a příčlí: ohyb 1,35 g + 1,5 s, průhyb
  L/200, sníh dle oblasti, nejdřív materiál klienta, pak BSH GL24h). Společná část (řádky kalkulace, sekce,
  minimální zisk malé zakázky, položky nabídky) je v `app/engine/zaklad.py`, registr výrobků v `app/engine/produkty.py`.
- Shoda na korunu: carport OWF-26-0060 (157 990 Kč) a OWF-26-0061 (157 870 Kč), pergola – vzorová poptávka šablony
  v11 (215 300 Kč); statika carportu dává stejné průřezy jako testovací výpočty matice
  (`tests/test_engine_pc.py`, data `tests/data/carport_*.json`, `pergola_*.json`, generuje
  `nastaveni/test_z_matice_pc.py`).
- Carport ze šablony v3 přebírá blok AI (lešení, demontáž, svah, kotvy do zateplení – sekce M „Vedlejší práce“, řádek
  B10); doprava je podle logiky od 8. 12. 2026 (paušály za dodávky, celkový nájezd čety, ubytování ručně).
- Stejná pravidla jako u krovu: prázdní montážníci = bez prací na stavbě, prázdný nájezd = bez dopravy čety, krytina
  jen konkrétní typ. Návrh čety a km se ukáže jako nápověda.
- U poptávky záložka „Parametry pergoly / carportu“ podle formulářů Tally, Claude (e-mail, přílohy, chat) pracuje
  s parametry daného výrobku, import vyplněné matice funguje i pro pergoly a carporty, PDF nabídky mají bloky
  podle výrobku, výchozí závěr nabídky pro pergolu a carport je v Nastavení.
- **Před prvním použitím** naimportuje administrátor parametry: Číselníky → Import → Šablona kalkulace – list
  Parametry, produkt Pergola (WF_Sablona_Kalkulace_Pergola) a Carport (WF_Sablona_Kalkulace_Carport).

## Ekonomické zhodnocení a PDF v barvách (v0.19.0)

- **Ekonomické zhodnocení** (interní PDF, tlačítko u kalkulace, `/poptavky/{číslo}/kalkulace/{verze}/zhodnoceni.pdf`):
  zakázka a stav kalkulace, hlavní čísla (cena, náklady, hrubý zisk, marže a přirážka, cena/m², střecha, řezivo,
  montáž), struktura nákladů (materiál / vlastní práce / služby / doprava) s grafem, náklad × koeficient = cena po
  sekcích, vlastní práce v hodinách (dílna × stavba), **materiál jako podklad pro objednávku** (ceník ve verzi
  kalkulace, množství vč. prořezu, nákupní jednotky zaokrouhlené nahoru, dodavatel), služby a doprava, ruční zásahy
  s důvody a přehled všech verzí a variant poptávky. Neschválená kalkulace má vodoznak. B2B srovnání nákupu vidí jen
  role s přístupem k B2B cenám. Objednávky a zadání do výroby přijdou v etapě 3 (plánování výroby).
- **Čistá šablona nabídky** dostala modré akcenty (linka hlavičky, rámečky, nadpisy, bloky rozpisu, rekapitulace) –
  zůstává tisknutelná bez plných ploch; grafická šablona je modrá od 0.18.0.

## Vzhled, archiv a tablet (v0.18.0)

- **Barvy Comfort Group** – modrá z loga (`#0f70b7`), tyrkysová (`#12a19b`), studené šedé; stejné barvy v grafické
  šabloně PDF.
- **Horní menu s piktogramy** (Přehled, Poptávky, Kalkulace, Zákazníci, Číselníky, Správa ▾), zvýraznění aktivní
  stránky, iniciály uživatele; pod 980 px se menu schová pod tlačítko ☰.
- **Složky poptávek** Aktivní / Archiv / Koš (koš vidí jen administrátor). Archivovaná a smazaná poptávka se
  nepočítá do přehledů, front ani kalkulací; smazání je „měkké“ (koš), administrátor ji může obnovit.
- **Hromadné akce v gridu** – zaškrtávací sloupec, „vybrat vše“, tmavá lišta: Archivovat, Změnit stav, Přiřadit
  technika / obchodníka, Obnovit, Smazat (admin). Na detailu poptávky tlačítka Archivovat / Obnovit / Smazat.
- **Foto ze zaměření** – tlačítko „Vyfotit“ v hlavičce poptávky otevře na tabletu/telefonu fotoaparát; fotky se
  uloží do Příloh jako druh „Foto ze zaměření“. `static/fotky.js` je před odesláním zmenší (max. 2560 px, JPEG),
  takže projde i série fotek přes mobilní data a limit Cloud Run (32 MB). Pro Clauda se fotky dál zmenšují na 2000 px.
- Upozornění „čeká na technika“, „zkontrolovat a schválit“, štítek „Ke kontrole“ a hláška „Kontrola technikem“ jsou červeně (v0.18.1).
- Responzivita ověřena na 1280 / 820 (tablet) / 390 px; méně důležité sloupce gridu se na úzkém displeji skryjí.

## Nabídky dodavatelů – B2B ceny (v0.17.0)

- **Číselníky → Nabídky dodavatelů (B2B)** (`/cenik/b2b`, správce cen a administrátor).
- **Export poptávkové tabulky** (.xlsx) podle kategorií materiálu a/nebo ID: ID, název, kategorie, MJ, žlutý sloupec
  pro cenu dodavatele za MJ bez DPH, poznámka.
- **Import vyplněné tabulky** (stačí sloupce „ID“ a „cena“, volitelně „MJ“, „Poznámka“) s dodavatelem a platností →
  náhled: veřejná cena, B2B dosud, B2B nová, marže; upozornění na neznámé ID, jinou MJ, chybějící / nečíselnou cenu
  a nákupní cenu vyšší než veřejná. Uloží se vybrané řádky jako nová verze ceníku (zdroj „B2B nabídka …“).
- Mění se jen `b2b_cena_mj` a `b2b_dodavatel` („dodavatel · platí do … · datum“); veřejné ceny pro kalkulace
  zůstávají.

## Nabídka pro klienta (v0.15.0)

- **Pravidlo:** nabídka se klientovi posílá až po přenosu do Raynetu. „Odesláno klientovi“ a „Klient přijal“ jdou
  jen u poptávky s obchodním případem (do napojení Raynetu = vyplněný kód OP). Bez něj aplikace odeslání odmítne.
- **Nová čistá šablona PDF** (bez grafiky, obchodní dopis): hlavička dodavatele s číslem, datem a platností,
  rámečky Odběratel / Předmět nabídky, dopis, celková cena hned pod dopisem, rozpis po blocích s mezisoučty
  (krov: příprava a projekt, dřevěná konstrukce, střešní plášť, montáž, doprava – `SKUPINY_NABIDKY`), rekapitulace
  s DPH, oddíl Podmínky a stavební připravenost, podpis, patička „strana X z Y“.
- **Grafická šablona (v0.16.0):** modrý pruh (barva Comfort Group) s logem a údaji nabídky, kontakty firmy, úvodní fotografie realizace
  (oříznutá na široký pruh), celková cena v modrém rámečku, bloky s barevným nadpisem, tenký pruh na dalších stranách.
  Logo a fotku nahrává administrátor v Nastavení (logo ideálně světlé / bílé na průhledném pozadí). Výchozí šablonu
  pro odeslanou nabídku volí Nastavení → Nabídka; u kalkulace jdou stáhnout obě varianty.

## Přílohy poptávky (v0.14.0)

- Záložka **Přílohy** u poptávky: nahrání souborů (max. 25 MB), focení přímo z tabletu / telefonu, druh (výkres / PD,
  statika, fotka, e-mail, jiné – odhad podle souboru), popis, náhled (jen PDF a obrázky, ostatní se stahují), smazání
  (měkké, s historií a auditem). Stejný soubor se k poptávce neuloží dvakrát.
- Soubory z **Poptávky z e-mailu** se uloží a po potvrzení přiřadí poptávce; **Doplnit z příloh** ukládá nové soubory
  a umí rozebrat i už uložené přílohy (zaškrtnutím, bez nového nahrávání).
- **Odesláno klientovi** uloží PDF nabídky přesně v odeslané podobě (druh „Odeslaná nabídka“, nejde smazat).
- Úložiště: tabulka `priloha` v databázi (migrace 009); přístup k souborům jen přes `app/prilohy.py`, aby šel při
  napojení Google Disku vyměnit na jednom místě.

## Kalkulace, kontrola a životní cyklus nabídky (v0.13.0)

- **Modul Kalkulace** (`/kalkulace`, i v horní liště): všechny kalkulace napříč poptávkami – poslední verze každé
  poptávky, nebo všechny verze; filtr stav (i „rozpracované“), produkt, hledání, „jen moje“; cena, zisk, důvod kontroly.
- **Kontrola a schválení** (`/kontrola`): fronta posledních verzí otevřených poptávek – ke kontrole (s důvodem),
  koncepty ke schválení, schválené čekající na odeslání. Nejstarší nahoře.
- **Odesláno / přijato**: u schválené kalkulace tlačítka „Odesláno klientovi“ (poptávka → Nabídka odeslána) a
  „Klient přijal“ (kalkulace Přijato, poptávka Vyhráno; přijmout jde jen jedna verze). Kdo a kdy, historie, audit
  (migrace 008).
- **Přehled** (`/`): počty na kartách modulů (otevřené a nové poptávky, kalkulace, poptávky bez kalkulace, ke kontrole,
  koncepty, k odeslání, odeslané nabídky, platná verze ceníku), „Čeká na vás“ (technik: ke kontrole, obchodník:
  k odeslání) a moje otevřené poptávky s poslední kalkulací.

## Řádky vaznic, seznam poptávek, nová poptávka (v0.12.0)

- Řádek A03 je rozdělený: **A03 střední vaznice, A08 sloupky, A09 kleštiny, A10 pásky** – každý jde vypnout zvlášť
  a text nabídky se podle toho poskládá. Starší korekce A03 se převádějí automaticky (vypnutí platí pro všechny čtyři,
  ruční množství A03 zůstává na A03 a ostatní mají 0). Shoda s maticí: součet A03 + A08–A10 = A03 matice.
- **Seznam poptávek**: místo sloupce Místo je Raynet (kód OP / nepropojeno, filtr propojené / nepropojené),
  poslední kalkulace (cena, verze, stav), kdo poptávku řeší (obchodník, technik; „nepřiděleno“) a požadovaný termín.
- **Nová poptávka podle IČO nebo e-mailu**: nalezený zákazník se rovnou vybere; nenalezené IČO se založí jako firma
  s údaji z ARES, nenalezený e-mail jako osoba. Formulář poptávky pak vyzve k doplnění údajů (jméno / název, e-mail,
  telefon, kontaktní osoba), uloží se spolu s poptávkou. Hledání podle jména zůstává jako druhá možnost.
- Opraveno: úprava zákazníka s IČO i e-mailem hlásila duplicitu se sebou samým (závorky v dotazu).

## Kalkulace jen z toho, co klient poptává (v0.11.0)

- **Prázdný počet montážníků = bez montáže na stavbě**: montáž krovu a pláště (H, R), jeřáb, lešení, demontáž
  a odvoz, stravné, ubytování a doprava čety se nepočítají; DPH základní (dodávka bez montáže). Materiál a výroba
  zůstávají. Kontrola napíše „počet montážníků nevyplněn … (návrh N os.)“, návrh je i v poli formuláře.
- **Prázdný nájezd km = doprava čety se nepočítá** (kontrola s návrhem km).
- **Krytina jen konkrétní**: prázdná nebo „Zatím nevím“ = krytina, podklad pod ni, hřebenáče, pokládka a doprava
  krytiny se nepočítají (kontralatě a fólie podle rozsahu zůstávají). Souhrn částí ukazuje krytinu jen když je
  v dodávce. Plochá část bez zvolené krytiny nemá krytinu (dřív EPDM).
- Import matice převezme automatické hodnoty montážníků a km z matice (zdroj „import z matice“).
- **Claude** vyplňuje jen poptávaný rozsah: z PD bere rozměry a konstrukci, ale typ krytiny jen když klient krytinu
  poptává (kontroluje i server – bez r_krytina = 1 se krytina z podkladů neuloží); montážníky a km nevyplňuje.
- **Texty nabídky podle skutečného obsahu**: popis se skládá jen ze zahrnutých řádků (vypnutá vaznice / kleštiny,
  pozednice, hambalky, krytina… z textu zmizí). Ručně upravený text si pamatuje, z jakého automatického vznikl;
  změní-li se obsah položky, platí znovu automatický text a technik vidí upozornění s původní úpravou.

## Chat s Claudem (v0.10.0)

- Tlačítko **Claude** vpravo dole na detailu poptávky a kalkulace otevře panel chatu. Konverzace patří k poptávce
  (vidí ji celý tým, tabulka `chat_zprava`). Claude dostane zadání, parametry hlavní střechy a částí (se zdroji)
  a kalkulaci (na stránce kalkulace tu otevřenou, jinak poslední verzi): řádky, sekce, nabídku, kontroly.
- Claude radí a **navrhuje změny** (nástroj `navrhni_zmeny`): parametr hlavní střechy / části, nová část,
  korekce řádku (množství, cena, vypnutí), koeficient sekce, text položky nabídky. Návrh se ukáže s tlačítky
  Provést / Zamítnout; neplatné návrhy aplikace vyřadí a napíše proč.
- Provést smí ten, kdo by změnu směl udělat ručně: parametry a části obchodník i technik, korekce a koeficienty
  technik; jen u neschválené verze. Po změně parametru se poslední neschválená verze přepočítá. Vše jde do historie
  poptávky („Chat s Claudem – provedeno …“) a auditu. Čtenář chat vidí, ale nepíše.

## Vypínání řádků kalkulace (v0.9.1)

- Sloupec **Zahrnout** (Ano/Ne) v Kalkulaci (interní): „Ne“ = řádek se nepočítá (náklad 0, množství zůstává vidět).
  Vypnuté řezivo (A01–A06) se odečte z objemu krovu → klesne CNC výroba, pohledová úprava, impregnace, doprava
  a obal; vypnuté hambalky ruší i své svorníky. Vypnuté položky zmizí z textů nabídky. Vypnutí je ruční korekce
  (přežije přepočet a novou verzi, porovnání ho ukáže).

## Střecha po částech (v0.8.0)

- Parametry krovu platí pro **hlavní střechu** (část 1). Další části (garáž, zádveří, přístavek…) se přidávají
  v kartě *Části střechy* na detailu poptávky; každá má vlastní název, tvar, rozměry, sklon, přesahy, vikýře, okna,
  komíny a krytinu. Konstrukci, materiál, provedení, zateplení, rozsah dodávky a montáž přebírá z hlavní střechy.
- Engine spočítá každou část zvlášť (list Výpočet) a sečte plochy, metráže, kubatury, kusy a hodiny.
  Za celou střechu jednou: velikost čety (z celkové plochy), dny montáže (z celkových hodin), doprava a jízdy,
  řezivo z výpisu PD (přepočet celé střechy), prostupy pro technologie, příprava výroby, zaměření, projekt,
  statika, obal, minimální zisk malé zakázky a kontrolní důvody.
- Různé krytiny → řádky D02 (podklad) a D04 (krytina) se rozdělí: hlavní krytina zůstává `D02`/`D04`,
  další `D02.N`/`D04.N` (N = první část s touto krytinou). Korekce se na ně dají dělat jako na jiné řádky.
- Nový tvar **Plochá** (počítá se jako pultová se sklonem z parametru `sklon_plocha`, výchozí 3°, bez kontralatí
  a pojistné fólie) a krytina **EPDM / plochá fólie** (výchozí pro plochou část bez zvolené krytiny).
  Prázdná krytina u jiné části = krytina hlavní střechy.
- Bez dalších částí je výpočet beze změny (shoda s maticí OWF-26-0058 na korunu).

## Claude (v0.7.0)

- **Části střechy z PD (v0.9.0):** Claude zapíše do parametrů jen hlavní střechu a každou další střešní plochu
  (garáž, zádveří, plochá střecha přístavku, jiný tvar nad částí domu) navrhne jako část s rozměry, tvarem, sklonem,
  krytinou, jistotou a zdrojem. Předvybrané jsou části s rozměry a jistotou ≥ 60 %. Část se stejným názvem jako
  existující se doplní (ruční hodnoty technika zůstanou), jinak vznikne nová.
- Přílohy: max. 15 MB na soubor a 22 MB dohromady (base64 v požadavku na API musí zůstat pod 32 MB).
- Volání: `tool_choice` „auto“ s pokynem v promptu a jedním připomenutím (Opus 5.5 vynucený nástroj nepodporuje).

- **Poptávka z e-mailu** (`/poptavky/z-emailu`): text e-mailu + přílohy (PDF, JPG, PNG, WEBP) → návrh zákazníka
  (s kontrolou duplicit), poptávky a parametrů s jistotou a zdrojem (e-mail / PD / fotky), seznam chybějících údajů.
  Uloží se až po kontrole; do historie poptávky jde shrnutí Claude a původní e-mail.
- **Doplnit z příloh** (u parametrů poptávky): PD, výkresy, statika → návrh parametrů, kusovník a rozpory se
  známými hodnotami. Ručně zadané hodnoty se nepředvybírají; převezme se jen to, co technik zaškrtne.
- Parametry jen z příloh (zdroj AI) přidají kalkulaci důvod kontroly „hodnoty doplněné z příloh“ (jako matice).
- Zapnutí: klíč v Secret Manageru `wfk-anthropic-key` (runtime účet `wfk-run` s rolí Secret Accessor) a proměnná
  repozitáře `CLAUDE_ZAPNUTO=1`; model lze změnit proměnnou `CLAUDE_MODEL` (výchozí `claude-opus-5-5`).
  Přílohy se posílají jen ke zpracování, aplikace je zatím neukládá (Google Drive přijde později).

## Zákazníci a poptávky (`/zakaznici`, `/poptavky`)

- **Zákazník:** soukromá osoba („Příjmení Jméno“ jako v Raynetu) nebo firma s IČO (načtení z ARES), kontaktní
  osoby. Kontrola duplicit: stejné IČO nebo Raynet ID založení odmítne, stejný e-mail (i u kontaktní osoby)
  jen upozorní a nechá potvrdit.
- **Poptávka:** číslo aplikace `P-RR-NNNN` hned při založení; kód OP z Raynetu (`OWF-RR-NNNN`) se doplní, až OP
  existuje. Produkt, zdroj, kontaktní osoba, místo, termín, popis klienta, obchodník, technik, složka na Disku.
  Stavy: nová → v řešení → nabídka odeslána → vyhráno / prohráno / zrušeno.
- **Historie poptávky:** založení, každá změna údajů (stará → nová hodnota), změny stavu s důvodem, poznámky.
- **Hledání:** jméno, IČO, e-mail, telefon, kontaktní osoby, číslo poptávky, kód OP, místo, popis.
- **Kdo co smí:** obchodník a technik zakládají a upravují, čtenář čte.

## Číselníky (`/cenik`)

- **Verze ceníku:** každé uložení (ruční úprava nebo import) založí novou verzi. Řádek platí od verze `od_verze`
  do `do_verze` (výlučně), takže jde zobrazit stav ceníku k libovolné verzi a historii každé položky
  (kdo, kdy, proč, stará → nová hodnota). Kalkulace si budou ukládat číslo verze.
- **Materiál** (list Ceník): cena za nákupní jednotku ÷ množství = cena za MJ (počítá databáze).
  B2B nákupní ceny vidí jen administrátor, správce cen a čtenář.
- **Práce a sazby** (list Pracnost): ID PR-xxx, klíč, hodnota, jednotka, skupina.
- **Parametry a koeficienty** (list Parametry šablony produktu): koeficienty zisku, prořezy, četa, DPH…
  Řádky převodních tabulek mají klíč `tabulka.sloupec|volba`, např. `tvar_strechy.koef_plochy|Mansardová`.
- **Import:** tabulku stáhnout jako .xlsx (Soubor → Stáhnout → Microsoft Excel) a nahrát na `/cenik/import`.
  Náhled ukáže nové / změněné / chybějící položky a upozornění; uloží se až po potvrzení. Chybějící položky
  se nemažou.
- **Kdo co smí:** číst obchodník, technik, správce cen, čtenář; materiál a práci upravuje a importuje správce
  cen; parametry a koeficienty jen administrátor.

## Technologie

| Část | Volba |
|---|---|
| Aplikace | Python 3.12, FastAPI, šablony Jinja (serverem vykreslované stránky, responzivní pro tablet) |
| Databáze | Cloud SQL for PostgreSQL 16, migrace v `migrace/*.sql` (provádějí se při startu) |
| Hosting | Cloud Run, region europe-west1 (Belgie, EU) |
| Přihlášení | Google Identity Services, povolené jen firemní domény (`POVOLENE_DOMENY`), role v databázi |
| Tajné klíče | Secret Manager (`wfk-database-url`, `wfk-session-key`) |
| Nasazení | GitHub Actions → testy proti PostgreSQL → obraz → Cloud Run, bez hesel (Workload Identity Federation) |

Region europe-west1 místo Frankfurtu: Cloud Run umí namapovat vlastní doménu (intranet.comfort-group.cz)
bez load balanceru jen v některých regionech; europe-west1 mezi ně patří, europe-west3 ne. Data zůstávají v EU.

## SMS a marketing (v0.34.0)

Modul **SMS a marketing** (`/sms`, `/marketing`, migrace 025):

- **SMS přes GoSMS přímo z aplikace** (`app/brany.py`): odchozí fronta – čas odeslání podle pravidla (8–18,
  pracovní dny, svátky podle +420 / +421), doručenky, příchozí odpovědi (spárují se k firmě podle čísla),
  odpověď **STOP** odhlásí číslo z marketingu; šablony; historie a „Poslat SMS“ na kartě firmy; SMS připomínky
  úkolů na mobil uživatele (Uživatelé → Mobil).
- **Marketingové kampaně** – e-mail (newsletter) nebo SMS: příjemci podle vztahu firmy, skupin a ručního výběru,
  „komu ve firmě“ (hlavní kontakt / všechny osoby / obecný kontakt). **Oslovit lze jen kontakt se souhlasem nebo
  stávajícího zákazníka (má poptávku) a nikdy odhlášeného** (§ 7 zák. 480/2004 Sb.); výpočet ukáže, kdo a proč
  je vynechán.
- **Newsletter**: šablona WOOD FORTE (logo z Nastavení, modrý pruh, patička s identifikací firmy, označením
  „obchodní sdělení“, důvodem zaslání a odhlášením) + bloky (nadpis, text, obrázek, produkty z ceníku s obrázkem
  a cenou z hladiny, tlačítko, oddělovač, vlastní HTML), nebo celé hotové HTML (navrhuje Claude). Náhled počítač /
  mobil, testovací odeslání, odeslání hned nebo naplánované.
- **Doručitelnost**: každý příjemce dostane vlastní e-mail ze schránky Microsoft 365 (Graph, MIME) s hlavičkami
  `List-Unsubscribe` + `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (odhlášení jedním klikem v Gmailu
  a Outlooku), textovou i HTML verzí; odesílá se po dávkách 25 za minutu (limity Exchange). Doména musí mít SPF,
  DKIM a DMARC.
- **Statistiky**: odesláno, otevřeno (pixel), kliknuto (podepsané odkazy `/m/k/…`), odhlášeno, chyby;
  veřejné odkazy bez přihlášení: `/m/o/{token}` odhlášení, `/m/v/{token}` v prohlížeči, `/m/produkt/{id}`, `/m/logo`.
- **Fronta**: `POST /api/fronta/zpracuj` (klíč `x-wfk-token`) – volat každou minutu (Cloud Scheduler nebo Make);
  ručně tlačítko „Zpracovat frontu“. Zpracuje SMS, dávku kampaní, doručenky / odpovědi a připomínky úkolů.
- **Nastavení bran** (proměnné repozitáře a Secret Manager): `GOSMS_ZAPNUTO=1`, `GOSMS_KANAL`, tajemství
  `wfk-gosms-client-id`, `wfk-gosms-secret`; `GRAPH_ZAPNUTO=1`, `GRAPH_TENANT`, `GRAPH_CLIENT_ID`,
  `MARKETING_SCHRANKA`, tajemství `wfk-graph-secret`. Bez nich se nic neodesílá (fronta čeká).
- **Práva**: moduly „SMS“ (obchodník, technik, plánovač odesílají) a „Marketingové kampaně“ (obchodník připravuje
  a odesílá, admin ruší a spravuje odhlášení), čtenář čte.

## Prodej – produkty a ceníky (v0.33.0)

Modul **Prodej a ceníky** (`/produkty`, `/ceniky`, migrace 024; kalkulační ceník materiálu a práce zůstává zvlášť):

- **Produkt = skladová karta** (jedna karta) s prodejními údaji: krátký a dlouhý popis, prodejní jednotka,
  nákupní cena (prázdná = vážený průměr skladu), základní prodejní cena bez DPH v Kč a volitelně v EUR, DPH ČR
  (21 / 12 / 0 %) a SR (23 / 19 / 5 / 0 %), přepínače **skladová položka** (neskladová = služba, montáž, doprava –
  bez stavu, pohybů, rezervací a nákupu) a **prodává se**. Galerie obrázků (první = hlavní, tiskne se v ceníku).
- **Ceník**: měna CZK / EUR, DPH podle země, platnost od–do, kategorie (nic = všechny prodejní produkty), popis
  a podmínky do PDF. **Hladiny**: sleva % ze základní ceny, nebo přirážka % k nákupní ceně; zaokrouhlení.
  **Pravidla pro kategorie** v hladině a **pevné ceny** položek. Pořadí: pevná cena → kategorie → hladina.
  EUR bez ceny na kartě = přepočet kurzem ČNB. **Nová verze** ceníku zkopíruje vše a starou ukončí.
- **Výstupy**: PDF (logo, kategorie, volitelně obrázky a dlouhé popisy, podmínky) – zvláštní právo Tisk;
  Excel pro jednu hladinu nebo všechny hladiny (s nákupní cenou jen s právem Nákupní ceny) – právo Export.
- **Firma** dostane hladinu ceníku (karta firmy → Ceník) a dodatečnou slevu; PDF „pro firmu“ ji uplatní.
- **Pravidlo** „Upozornění na konec platnosti ceníku“ (výchozí 14 dní).
- **Práva**: modul „Produkty a prodejní ceníky“ – správce cen vše, obchodník, technik, sklad a čtenář čtou.

## Úkoly a kalendář (v0.32.0)

Modul **Úkoly a kalendář** (`/ukoly`, `/kalendar`, `/aktivity/{id}`, tabulka `aktivita`, migrace 023):

- **Úkol** – co, řešitel, termín (nepovinný), priorita, popis; splnění jedním klikem (s výsledkem), zrušení,
  znovu otevření. **Událost** – typ z číselníku (schůzka, zaměření, telefonát, prezentace, montáž, předání…),
  začátek a konec nebo celý den (i přes více dní), místo, účastníci.
- **Vazby** na firmu, osobu, poptávku a zakázku (zakázka doplní poptávku, poptávka firmu). Seznam s tlačítky
  „+ Úkol / + Událost“ je na kartě firmy (záložka Komunikace a úkoly), u poptávky (záložka Úkoly) a u zakázky.
- **Kalendář** po týdnech (můj / všech / konkrétního kolegy), **Přehled** ukazuje moje úkoly do zítřka
  a počet po termínu.
- **Práva** – modul „Úkoly a události“: obchodník, technik a plánovač vidí vše, ostatní jen svoje
  (řešitel, účastník, zakladatel); upravuje a ruší každý svoje, admin vše.
- **Připomenutí** (minut předem, e-mail / SMS) se ukládá; odesílání přijde s napojením Microsoft 365 a modulem
  SMS (`aktivity.k_pripomenuti`), SMS se bude řídit pravidlem času odesílání. Sloupec `outlook_id` je připravený
  pro synchronizaci s kalendářem Outlooku.

## CRM – firmy a osoby (v0.31.0)

**Firmy (CRM)** v levém menu (`/firmy`) nahrazují samostatné seznamy zákazníků a dodavatelů: jedna firma (nebo
soukromá osoba) má **vztahy** z číselníku (zákazník, dodavatel, B2B partner, projektant, subdodavatel, konkurence;
další přes +). Migrace `022_crm_firmy.sql` sloučila zákazníky a dodavatele podle IČO.

- **Karta firmy v záložkách** (`/firmy/{id}`): Základ (typ společnosti, IČO/DIČ, datum založení, datová schránka,
  účet a IBAN, web, správce, tlačítko „Doplnit z ARES“), Osoby, Adresy (sídlo, fakturační, doručovací, provozovna,
  kancelář, sklad, stavba…), Obchod (poptávky, kalkulace, zakázky), Nákup (dodavatelský profil, objednávky),
  Kredit a platby (úvěrový limit, splatnost, forma úhrady, záloha, blokace, lustrace CRIBIS), Ceník (cenová hladina,
  sleva), E-maily a SMS, Reklamace, Servis (připravuje se), Historie (audit), Dokumenty (smlouvy, výpisy).
- **Osoby u více firem** (`/osoby`): karta osoby s vazbami na firmy; vazba nese funkci, pracovní e-mail a telefon,
  hlavní kontakt. Tabulka `kontakt` = vazba osoba ↔ firma (starší kód dál funguje, osoba se dohledá / založí sama).
- **Dodavatel** = nákupní profil firmy (`dodavatel.firma_id`); název a IČO drží firma. Dodavatel založený v nákupu
  nebo na skladové kartě dostane firmu (podle IČO, jinak novou).
- **Kredit a ceník** mění jen uživatel se zvláštním právem „Kredit, platební podmínky a ceník firmy“ (výchozí jen admin).
- **Pravidlo** „Pravidelná kontrola firem (CRIBIS)“ – výchozí každých 90 dní; karta ukáže „kontrola po termínu“.
  Napojení API CRIBIS přijde, až bude přístup.
- `/zakaznici` a `/zakaznici/{id}` přesměrují na firmy.

## Pravidla (v0.30.0)

**Správa → Pravidla** (`/nastaveni/pravidla`, také záložka v Nastavení): pravidla, podle kterých se aplikace řídí,
po oblastech (SMS, obchod, zakázky, sklad, montáže). Definice je v `app/pravidla.py` (`PRAVIDLA`), v tabulce
`pravidlo` jen změny proti výchozím hodnotám; každá změna jde do auditu, instance ji převezme do 30 s.

- **Platí** – aplikace se pravidlem řídí: čas odesílání SMS (výchozí 8:00–18:00, jen pracovní dny, svátky
  ČR / SR), nabídka až po přenosu do Raynetu, brána zálohy (obojí jde vypnout).
- **Připraveno** – hodnota pro modul, který se staví: evidence zbytků od 20 % plochy, lhůta čety 2 prac. dny.
- **Pevné** – popis pravidla zabudovaného v programu (kalkulace jen z poptávaného, uzavřená schválená verze,
  kurz ČNB ke dni nákupu).

API pro Make: `GET /api/pravidla/sms-okno?telefon=…&cas=…` (klíč `x-wfk-token`) →
`{"smi": false, "nejdrive": "2026-12-14T08:00+01:00", "zeme": "CZ", "pravidlo_zapnuto": true}`.
Číslo +421 se řídí svátky Slovenska.

## Role a práva (v0.29.0)

Práva jsou v databázi a mění se v aplikaci (**Správa → Role a práva**, `/role`), bez nasazení:

- **Matice role:** moduly (poptávky, zákazníci, kalkulace, zakázky, sklad, nákup, dodavatelé, výroba, zdroje,
  ceník, parametry, číselníky kategorií, správa) × akce **čtení / zápis / úprava / mazání**. U každé akce rozsah
  **Vše**, **Středisko** (jen přiřazená střediska uživatele; bez přiřazení vidí všechna) nebo **Jen moje**
  (poptávky, kalkulace a zakázky, kde je obchodníkem, technikem nebo je založil). Co akce v modulu znamená,
  je napsané přímo pod buňkou.
- **Zvláštní práva:** schválení kalkulace, ruční korekce, odeslání nabídky / přenos do Raynetu, nákupní ceny
  a marže, B2B ceny, výjimka brány zálohy, export do Excelu, tisk a PDF, výdej materiálu, schválení výroby
  (zařazení do fronty) a schválení plánu (pořadí fronty).
- **Více rolí** se sčítá (platí širší rozsah). **Výjimky u uživatele** (`/role/uzivatel?email=…`, odkaz
  „Práva a výjimky“ v Uživatelích) právo konkrétnímu člověku přidají, zúží nebo odeberou.
- **Administrátor** má vždy vše (pojistka proti zamčení). Novou roli lze založit převzetím práv jiné role;
  systémovou nebo používanou roli nejde smazat. Mazání v aplikaci jde do koše a obnovuje se.
- Výchozí matice (`app/prava.py` → `VYCHOZI`, migrace `020_prava.sql`) odpovídá chování do v0.28.
  Každá změna role i výjimky se zapíše do auditu.

## Role

| Role | Klíč | Co smí (výchozí matice, upravitelné v `/role`) |
|---|---|---|
| Administrátor | `admin` | vše, včetně uživatelů a rolí |
| Obchodník | `obchodnik` | poptávky, zákazníci, kalkulace, odeslání do Raynetu |
| Technik | `technik` | parametry, ruční korekce, schválení kalkulace |
| Správce cen | `spravce_cen` | číselníky materiálu a práce, nákupní ceny |
| Výroba | `vyroba` | schválené zakázky, plánování výroby |
| Sklad a nákup | `sklad` | skladové karty, pohyby, objednávky, dodavatelé |
| Plánovač | `planovac` | fronta, plán výroby, zdroje |
| Čtenář | `ctenar` | přehledy, porovnání, marže |

Nový uživatel z povolené domény se přihlásí, ale bez role nic nevidí, dokud mu administrátor roli nepřidělí
(`/uzivatele`). Uživatele lze založit i předem s rolemi. E-maily v proměnné `ADMINI` dostanou roli
administrátora automaticky. Poslední aktivní administrátor nejde odebrat ani zablokovat.
Každá změna uživatele i každé přihlášení se zapíše do auditu (`/audit`).

## Založení a nasazení (jednou)

1. **Google Cloud projekt** – skript `nastaveni/zalozeni_gcp.sh` stáhněte z GitHubu (otevřít soubor →
   Download raw file), v [Cloud Shell](https://shell.cloud.google.com) ho nahrajte (menu ⋮ → Upload) a spusťte:
   ```bash
   bash zalozeni_gcp.sh
   ```
   Nezáleží na tom, který projekt má Cloud Shell nastavený (např. statika) – skript pracuje jen s novým
   projektem a výchozí nastavení Cloud Shellu nemění. Zeptá se na fakturační účet a založí projekt
   `wf-kalkulace` (jiné ID: `PROJECT_ID=... bash zalozeni_gcp.sh`), databázi, tajné klíče, servisní účty
   a propojení s GitHubem. Je opakovatelný. Na konci vypíše další kroky.
2. **Proměnné na GitHubu** – Settings → Secrets and variables → Actions → Variables:
   `GCP_PROJECT_ID`, `GCP_PROJECT_NUMBER`, `ADMINI` (váš e-mail), `POVOLENE_DOMENY` (`comfort-group.cz`,
   případně další domény oddělené čárkou). Pak Actions → „Testy a nasazení“ → Run workflow.
3. **OAuth klient pro přihlášení Googlem** – v Google Cloud Console (odkaz vypíše skript): Web application,
   Authorized JavaScript origins = adresa z Cloud Run a `https://intranet.comfort-group.cz`.
   Client ID uložte jako proměnnou `GOOGLE_CLIENT_ID` a workflow spusťte znovu.
4. **Adresa intranet.comfort-group.cz** – příkaz vypíše skript; po ověření domény přidat v DNS
   `CNAME intranet → ghs.googlehosted.com`.

Potom každý push do `main` spustí testy a při úspěchu nasadí novou verzi. Dokud na GitHubu není
`GCP_PROJECT_ID`, běží jen testy.

## Vývoj lokálně

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
# PostgreSQL 16 lokálně, prázdné databáze wfk a wfk_test
TEST_DATABASE_URL=postgresql://postgres@localhost/wfk_test python -m pytest -q
DATABASE_URL=postgresql://postgres@localhost/wfk SESSION_KEY=dev COOKIE_SECURE=0 \
  GOOGLE_CLIENT_ID=... uvicorn app.main:app --reload
```

## Struktura

```
app/
  main.py         stránky a endpointy
  auth.py         přihlášení Googlem, relace, kontrola rolí
  uzivatele.py    správa uživatelů (pozvat, role, blokace)
  audit.py        auditní záznam
  role.py         role a moduly podle specifikace
  cenik.py        číselníky s verzemi (materiál, práce, parametry)
  import_cenik.py import z .xlsx (společná DB, Parametry šablony)
  ciselniky_web.py stránky číselníků
  poptavky.py     zákazníci, kontaktní osoby, poptávky, ARES
  poptavky_web.py stránky zákazníků a poptávek
  engine/krov.py  kalkulační engine krovu (čistá funkce, bez databáze)
  engine/krov_parametry.py parametry poptávky krovu (průvodce)
  kalkulace.py    parametry poptávky, verze kalkulace, přepočet, schválení
  import_matice.py import vyplněné matice do poptávky
  kalkulace_web.py stránky kalkulace
  nabidka_pdf.py  PDF cenové nabídky
  ai.py, ai_web.py Claude – poptávka z e-mailu, analýza příloh
  db.py           připojení k PostgreSQL, migrace
  nastaveni.py    proměnné prostředí
  templates/      stránky
migrace/          SQL migrace (NNN_nazev.sql, jen přidávat, neměnit provedené)
nastaveni/        skript pro založení GCP projektu
tests/            testy proti skutečné PostgreSQL
```

## Proměnné prostředí

| Proměnná | Význam |
|---|---|
| `DATABASE_URL` | připojení k PostgreSQL (v Cloud Run ze Secret Manageru) |
| `SESSION_KEY` | klíč pro podpis cookie relace (Secret Manager) |
| `GOOGLE_CLIENT_ID` | OAuth Client ID pro přihlášení Googlem |
| `POVOLENE_DOMENY` | domény e-mailů, které se smí přihlásit (čárkou) |
| `ADMINI` | e-maily s automatickou rolí administrátora (čárkou); bez ní je administrátorem první přihlášený |
| `COOKIE_SECURE` | `0` jen pro lokální vývoj přes http |
