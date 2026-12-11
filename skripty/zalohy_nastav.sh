#!/usr/bin/env bash
# Zálohy databáze aplikace WOOD FORTE (Cloud SQL wfk-db). Spustit jednou v Google Cloud Shell
# (console.cloud.google.com → vpravo nahoře ikona >_ ), s vybraným projektem aplikace.
# Skript lze pustit opakovaně – co už existuje, jen přeskočí nebo upraví.
set -u
P=$(gcloud config get-value project 2>/dev/null)
I=wfk-db
R=europe-west1
B=gs://$P-wfk-zalohy
SA_PLAN=wfk-zalohy@$P.iam.gserviceaccount.com
echo "Projekt: $P"

echo "1/5 Denní automatické zálohy (30 dní) + obnova k libovolné minutě (7 dní) + ochrana proti smazání"
gcloud sql instances patch $I --quiet --backup-start-time=01:00 --retained-backups-count=30 \
  --enable-point-in-time-recovery --retained-transaction-log-days=7 --deletion-protection

echo "2/5 Úložiště pro týdenní export (mimo databázi, verze 1 rok)"
gcloud storage buckets create $B --location=$R --uniform-bucket-level-access 2>/dev/null || echo "  úložiště už existuje"
gcloud storage buckets update $B --versioning
cat > /tmp/zivotnost.json <<'EOF'
{"rule": [{"action": {"type": "Delete"}, "condition": {"daysSinceNoncurrentTime": 365}}]}
EOF
gcloud storage buckets update $B --lifecycle-file=/tmp/zivotnost.json

echo "3/5 Databáze smí do úložiště zapisovat"
SA_DB=$(gcloud sql instances describe $I --format='value(serviceAccountEmailAddress)')
gcloud storage buckets add-iam-policy-binding $B --member="serviceAccount:$SA_DB" --role=roles/storage.objectAdmin >/dev/null

echo "4/5 Účet pro plánovač exportu"
gcloud services enable cloudscheduler.googleapis.com sqladmin.googleapis.com
gcloud iam service-accounts create wfk-zalohy --display-name="WFK – týdenní export DB" 2>/dev/null || echo "  účet už existuje"
gcloud projects add-iam-policy-binding $P --member="serviceAccount:$SA_PLAN" --role=roles/cloudsql.editor \
  --condition=None >/dev/null

echo "5/5 Každou neděli ve 2:30 export celé databáze do $B"
DB=$(gcloud sql databases list --instance=$I --format='value(name)' | grep -v '^postgres$' | head -1)
echo "  databáze: $DB"
TELO='{"exportContext":{"fileType":"SQL","uri":"'$B'/wfk-db-tydenni.sql.gz","databases":["'$DB'"],"offload":false}}'
gcloud scheduler jobs delete wfk-db-export --location=$R --quiet 2>/dev/null
gcloud scheduler jobs create http wfk-db-export --location=$R --schedule="30 2 * * 0" --time-zone=Europe/Prague \
  --uri="https://sqladmin.googleapis.com/v1/projects/$P/instances/$I/export" --http-method=POST \
  --headers=Content-Type=application/json --message-body="$TELO" \
  --oauth-service-account-email=$SA_PLAN --oauth-token-scope=https://www.googleapis.com/auth/cloud-platform

echo "Zkušební export teď:"
gcloud scheduler jobs run wfk-db-export --location=$R
sleep 90
gcloud storage ls -l $B
echo "HOTOVO – pošlete Claudovi posledních ~15 řádků výpisu."
