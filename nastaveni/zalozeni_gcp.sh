#!/usr/bin/env bash
# Založení Google Cloud projektu pro kalkulační aplikaci WOOD FORTE.
#
# Spouští se jednou v Google Cloud Shell (https://shell.cloud.google.com) účtem s právem zakládat projekty
# a přiřadit fakturační účet. Nezáleží na tom, který projekt má Cloud Shell nastavený jako výchozí –
# skript pracuje jen s novým projektem a výchozí nastavení nemění. Je opakovatelný: co už existuje, přeskočí.
#
#   bash zalozeni_gcp.sh
#
# Hodnoty níže lze přepsat proměnnými prostředí, např.  PROJECT_ID=wf-kalkulace-2 bash nastaveni/zalozeni_gcp.sh
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-wf-kalkulace}"                    # musí být v celém Google Cloudu unikátní
PROJECT_NAME="${PROJECT_NAME:-WF Kalkulace}"
BILLING_ACCOUNT="${BILLING_ACCOUNT:-}"                       # ID fakturačního účtu, např. 0123AB-4567CD-89EF01
REGION="${REGION:-europe-west1}"                             # Belgie; podporuje mapování vlastní domény
GITHUB_REPO="${GITHUB_REPO:-ludeklostak-cgcz/WF-Kalkulace}"  # přesně jak je na GitHubu (velikost písmen!)
SERVICE=wfk
SQL_INSTANCE=wfk-db
DB_NAME=wfk
DB_USER=wfk_app

krok() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

if [[ -z "$BILLING_ACCOUNT" ]]; then
  echo "Dostupné fakturační účty:"
  gcloud billing accounts list --format="table(name.basename():label=ID,displayName:label=NAZEV,open:label=OTEVRENY)"
  read -r -p "ID fakturačního účtu: " BILLING_ACCOUNT
fi

krok "Projekt $PROJECT_ID"
if ! gcloud projects describe "$PROJECT_ID" >/dev/null 2>&1; then
  gcloud projects create "$PROJECT_ID" --name="$PROJECT_NAME"
fi
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING_ACCOUNT" >/dev/null
# Všechny další příkazy jdou do nového projektu jen v rámci tohoto skriptu. Výchozí projekt
# v Cloud Shellu (např. statika) se nemění.
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')

krok "Zapnutí služeb (API)"
gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  cloudresourcemanager.googleapis.com

krok "Úložiště obrazů (Artifact Registry)"
if ! gcloud artifacts repositories describe "$SERVICE" --location="$REGION" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$SERVICE" --repository-format=docker --location="$REGION" \
    --description="Obrazy kalkulační aplikace"
fi

krok "Databáze Cloud SQL for PostgreSQL ($SQL_INSTANCE) – založení trvá 5–10 minut"
if ! gcloud sql instances describe "$SQL_INSTANCE" >/dev/null 2>&1; then
  gcloud sql instances create "$SQL_INSTANCE" --database-version=POSTGRES_16 --edition=ENTERPRISE \
    --tier=db-f1-micro --region="$REGION" --storage-type=SSD --storage-size=10 --storage-auto-increase \
    --backup-start-time=01:00 --enable-point-in-time-recovery --retained-backups-count=14 \
    --maintenance-window-day=SUN --maintenance-window-hour=3
fi
if ! gcloud sql databases describe "$DB_NAME" --instance="$SQL_INSTANCE" >/dev/null 2>&1; then
  gcloud sql databases create "$DB_NAME" --instance="$SQL_INSTANCE"
fi
SQL_CONNECTION=$(gcloud sql instances describe "$SQL_INSTANCE" --format='value(connectionName)')

krok "Tajné klíče (Secret Manager)"
if ! gcloud secrets describe wfk-database-url >/dev/null 2>&1; then
  DB_PASSWORD=$(openssl rand -hex 24)
  if gcloud sql users list --instance="$SQL_INSTANCE" --format='value(name)' | grep -qx "$DB_USER"; then
    gcloud sql users set-password "$DB_USER" --instance="$SQL_INSTANCE" --password="$DB_PASSWORD"
  else
    gcloud sql users create "$DB_USER" --instance="$SQL_INSTANCE" --password="$DB_PASSWORD"
  fi
  printf 'postgresql://%s:%s@/%s?host=/cloudsql/%s' "$DB_USER" "$DB_PASSWORD" "$DB_NAME" "$SQL_CONNECTION" \
    | gcloud secrets create wfk-database-url --replication-policy=user-managed --locations="$REGION" --data-file=-
  unset DB_PASSWORD
fi
if ! gcloud secrets describe wfk-session-key >/dev/null 2>&1; then
  openssl rand -hex 32 | tr -d '\n' \
    | gcloud secrets create wfk-session-key --replication-policy=user-managed --locations="$REGION" --data-file=-
fi

krok "Servisní účty"
RUNTIME="wfk-run@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOYER="wfk-deployer@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$RUNTIME" >/dev/null 2>&1 \
  || gcloud iam service-accounts create wfk-run --display-name="Kalkulace – běh aplikace"
gcloud iam service-accounts describe "$DEPLOYER" >/dev/null 2>&1 \
  || gcloud iam service-accounts create wfk-deployer --display-name="Kalkulace – nasazení z GitHubu"
sleep 5   # nově založené účty se v IAM objeví se zpožděním

prirad() { gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" \
             --condition=None --quiet >/dev/null; }
prirad "$RUNTIME" roles/cloudsql.client
for s in wfk-database-url wfk-session-key; do
  gcloud secrets add-iam-policy-binding "$s" --member="serviceAccount:$RUNTIME" \
    --role=roles/secretmanager.secretAccessor --quiet >/dev/null
done
prirad "$DEPLOYER" roles/run.admin
prirad "$DEPLOYER" roles/artifactregistry.writer
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME" --member="serviceAccount:$DEPLOYER" \
  --role=roles/iam.serviceAccountUser --quiet >/dev/null

krok "Nasazení z GitHubu bez hesel (Workload Identity Federation)"
if ! gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub"
fi
if ! gcloud iam workload-identity-pools providers describe github-oidc --location=global \
     --workload-identity-pool=github >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc github-oidc --location=global \
    --workload-identity-pool=github --display-name="GitHub Actions" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository == '${GITHUB_REPO}'"
fi
gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${GITHUB_REPO}" \
  --quiet >/dev/null

krok "Hotovo"
# shellcheck disable=SC1111  # české uvozovky v textu jsou záměrné
cat <<EOF

Projekt je připravený. Zbývají tři ruční kroky (podrobně v README.md, část „Založení a nasazení“):

1) GitHub → repozitář ${GITHUB_REPO} → Settings → Secrets and variables → Actions → záložka Variables
   → přidejte proměnné:
      GCP_PROJECT_ID       = ${PROJECT_ID}
      GCP_PROJECT_NUMBER   = ${PROJECT_NUMBER}
      ADMINI               = (váš firemní e-mail, např. jmeno@comfort-group.cz)
      POVOLENE_DOMENY      = comfort-group.cz
   Pak v záložce Actions spusťte workflow „Testy a nasazení“ (Run workflow). Aplikace poběží na adrese,
   kterou workflow vypíše v kroku „Kontrola běhu“ (https://${SERVICE}-${PROJECT_NUMBER}.${REGION}.run.app).

2) Přihlášení Googlem – OAuth klient (gcloud ho založit neumí):
   https://console.cloud.google.com/auth/overview?project=${PROJECT_ID}
   - Branding: název „Kalkulace WOOD FORTE“, typ uživatelů Internal (účty v Google Workspace firmy)
   - Clients → Create client → Web application, Authorized JavaScript origins:
        https://${SERVICE}-${PROJECT_NUMBER}.${REGION}.run.app
        https://intranet.comfort-group.cz
   - Client ID vložte na GitHubu jako proměnnou GOOGLE_CLIENT_ID a workflow spusťte znovu.

3) Vlastní adresa https://intranet.comfort-group.cz (až aplikace běží):
      gcloud beta run domain-mappings create --service=${SERVICE} --domain=intranet.comfort-group.cz --region=${REGION}
   Doménu je nejdřív potřeba ověřit (příkaz vypíše odkaz do Google Search Console), pak u správce DNS
   přidat záznam CNAME  intranet → ghs.googlehosted.com.
EOF
