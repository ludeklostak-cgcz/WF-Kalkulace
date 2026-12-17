---
klic: sprava
nazev: Správa aplikace
poradi: 120
stranky: /uzivatele*, /role*, /strediska*, /nastaveni, /nastaveni/pravidla*, /nastaveni/sestavy*, /nastaveni/nabidky*, /schranky, /audit
---
| Stránka | K čemu je |
|---|---|
| **Uživatelé** | pozvánka e-mailem, role, střediska, výjimky v právech; jméno, funkce, mobil, fotka do nabídek a podpis v e-mailech; přihlášení Google účtem nebo e-mailem a heslem (pro lidi bez Google účtu) |
| **Role a práva** | matice modul × čtení/zápis/úprava/mazání s rozsahem a zvláštní práva |
| **Střediska** | provozy (Rýmařov CZ, Snina SK) a jejich sklady |
| **Nastavení** | údaje firmy do nabídek a smluv, **výchozí obchodník**, řešitel poptávek, provozovny pro vzdálenost; texty nabídky a závěry po výrobcích, logo a fotky |
| **Pravidla** | čas odesílání SMS, podpis SMS, brána zálohy, kontrola firem (CRIBIS, i automatická lustrace s denním stropem), konec platnosti ceníku, mapy pro adresy… |
| **CRIBIS (lustrace firem)** | stav napojení na CRIBIS Connected, ověření spojení a zbývajícího kreditu, počet firem zařazených do automatického prověřování (volba Lustrace na kartě firmy), posledních 30 lustrací |
| **Šablony sestav** | tiskové sestavy (PDF/Excel) – záhlaví, zápatí, logo, barva |
| **Šablony nabídek** | Word šablony výrobků a pravidla pro Clauda |
| **Návod k aplikaci** | kapitoly tohoto návodu: úpravy, obrázky, stránky pro F1, načtení aktualizovaného návodu |
| **Google Disk** | zapnutí ukládání souborů na Disk, účet aplikace, sdílené disky, názvy podsložek, test a přesun souborů |
| **Pošta a kalendář (M365)** | které schránky se načítají a synchronizují |
| **Auditní záznam** | každá změna dat: kdo, kdy, co |

## Návod k aplikaci

- Kapitola má **název**, místo ve stromu (pod kapitolu, pořadí), **stránky pro F1** a text v Markdownu s náhledem; obrázky vložíte tlačítkem **Vložit obrázek**.
- S novou verzí aplikace se objeví **Aktualizovaný návod k načtení** – nové a nezměněné kapitoly se převezmou; u kapitol, které jste upravili, volíte *ponechat moji* nebo *převzít novou*.


## Google Disk

Soubory se ukládají na sdílené disky Google:

- **007_WOOD_FORTE / složka výrobku / „Klient – OWF-26-0001“** – vše k obchodnímu případu, v podsložkách
  *01 Poptávka a podklady klienta*, *02 Projektová dokumentace*, *03 Nabídky a kalkulace*, *04 Smlouvy a protokoly*,
  *05 Výroba a montáž*, *06 Reklamace a servis*, *07 Data ze zaměření*.
- **000_CG_APLIKACE / Wood-Forte / Firmy / „Název (IČO)“** – dokumenty firem, rámcové smlouvy, reklamace bez zakázky.

!!! auto "Aplikace udělá sama"
    Složku případu založí s prvním souborem nebo při schválení kalkulace. Dokud poptávka nemá kód OP, jmenuje se
    „Klient – P-26-…“, po přidělení kódu ji přejmenuje. Soubor nahraje na pozadí a z databáze ho smaže; v aplikaci
    ho otevřete jako dřív (načte se z Disku).

!!! warning "Pozor"
    Účet aplikace (je vidět ve Správa → Google Disk) musí mít na obou sdílených discích roli **Správce obsahu**.
    Ukládání zapněte, až test připojení ukáže u obou disků „OK“. Soubory uložené dřív přesunete tlačítkem
    *Přesunout soubory z databáze na Disk*. Na sdílených discích nechte jen správce a účet aplikace – uživatelé
    pracují se soubory přes modul **Data** (kapitola *Data zakázek a nahrávání souborů*).
