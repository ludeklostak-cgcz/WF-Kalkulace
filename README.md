# WOOD FORTE – kalkulační aplikace

Jediné místo pro poptávky, ceníky, pracnost a kalkulace. Do Raynetu jdou až schválené konečné kalkulace.
Specifikace a architektura: dokument „WOOD FORTE – kalkulační aplikace (specifikace a architektura)“.

**Stav: etapa 0 (příprava)** – kostra aplikace, přihlášení firemním Google účtem, role, správa uživatelů,
auditní záznam, databáze a automatické nasazení. Moduly etapy 1 jsou v přehledu vidět jako „připravuje se“.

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

## Role

| Role | Klíč | Co smí |
|---|---|---|
| Administrátor | `admin` | vše, včetně uživatelů a rolí |
| Obchodník | `obchodnik` | poptávky, zákazníci, kalkulace, odeslání do Raynetu |
| Technik | `technik` | parametry, ruční korekce, schválení kalkulace |
| Správce cen | `spravce_cen` | číselníky materiálu a práce, nákupní ceny |
| Výroba | `vyroba` | schválené zakázky, plánování výroby |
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
