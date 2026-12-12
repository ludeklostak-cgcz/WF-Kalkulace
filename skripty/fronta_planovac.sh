#!/usr/bin/env bash
# Plánovač fronty aplikace WOOD FORTE ERP: každých 5 minut zavolá POST /api/fronta/zpracuj
# (odešle SMS z fronty podle pravidla času, doručenky a odpovědi SMS, e-maily kampaní, připomínky úkolů).
# Spustit jednou v Google Cloud Shell s vybraným projektem aplikace. Lze pustit opakovaně (úloha se přepíše).
# Klíč x-wfk-token se vezme ze Secret Manageru (wfk-prijem-token) – nikde se nevypisuje.
set -u
P=$(gcloud config get-value project 2>/dev/null)
R=europe-west1
JOB=wfk-fronta
URL=https://intranet.comfort-group.cz/api/fronta/zpracuj
echo "Projekt: $P"

echo "1/3 Klíč ze Secret Manageru"
TOKEN=$(gcloud secrets versions access latest --secret=wfk-prijem-token 2>/dev/null | tr -d '\r\n')
if [ -z "$TOKEN" ]; then echo "  CHYBA: nepodařilo se přečíst wfk-prijem-token"; exit 1; fi
echo "  klíč načten (${#TOKEN} znaků)"

echo "2/3 Úloha $JOB – každých 5 minut"
gcloud services enable cloudscheduler.googleapis.com >/dev/null
gcloud scheduler jobs delete $JOB --location=$R --quiet 2>/dev/null
gcloud scheduler jobs create http $JOB --location=$R --schedule="*/5 * * * *" --time-zone=Europe/Prague \
  --uri="$URL" --http-method=POST --headers="x-wfk-token=$TOKEN,Content-Type=application/json" --message-body='{}' \
  --attempt-deadline=120s --description="WOOD FORTE ERP – zpracování fronty SMS, kampaní a připomínek" >/dev/null \
  && echo "  úloha vytvořena"

echo "3/3 Zkušební spuštění"
gcloud scheduler jobs run $JOB --location=$R
sleep 20
gcloud scheduler jobs describe $JOB --location=$R --format='value(state,lastAttemptTime,status.code)' \
  | awk '{print "  stav: "$1"  poslední běh: "$2"  "($3==""?"výsledek: OK":"CHYBA kód "$3)}'
echo "Hotovo. Plánovač: console.cloud.google.com/cloudscheduler?project=$P"
