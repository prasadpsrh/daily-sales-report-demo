#!/usr/bin/env bash
# One-time setup + deploy to Google Cloud (Cloud Run Job + Cloud Scheduler).
# Run from the project root after `gcloud auth login`. Safe to re-run to redeploy code.
#
#   PROJECT_ID=my-project SERVICE_ACCOUNT=sales-report@my-project.iam.gserviceaccount.com \
#   SMTP_HOST=smtp-relay.brevo.com SMTP_USER=xxx ./deploy/deploy.sh
set -euo pipefail

: "${PROJECT_ID:?set PROJECT_ID}"
: "${SERVICE_ACCOUNT:?set SERVICE_ACCOUNT (the service account email shared on the sheets)}"
: "${SMTP_HOST:?set SMTP_HOST}"
: "${SMTP_USER:?set SMTP_USER}"
REGION="${REGION:-asia-south1}"              # Mumbai
JOB="${JOB:-daily-sales-report}"
BUCKET="${BUCKET:-${PROJECT_ID}-sales-report-state}"
SMTP_PORT="${SMTP_PORT:-587}"
SCHEDULE="${SCHEDULE:-0 8 * * *}"             # 8:00 every day
TIMEZONE="Asia/Kolkata"

gcloud config set project "$PROJECT_ID"

echo "== Enabling APIs"
gcloud services enable run.googleapis.com cloudscheduler.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com sheets.googleapis.com storage.googleapis.com

echo "== State bucket (stops duplicate emails on retries)"
gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1 || \
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$SERVICE_ACCOUNT" --role="roles/storage.objectAdmin" >/dev/null

echo "== SMTP password in Secret Manager"
if ! gcloud secrets describe smtp-password >/dev/null 2>&1; then
  read -rsp "SMTP password / API key (input hidden): " SMTP_PASSWORD; echo
  printf "%s" "$SMTP_PASSWORD" | gcloud secrets create smtp-password --data-file=-
fi
gcloud secrets add-iam-policy-binding smtp-password \
  --member="serviceAccount:$SERVICE_ACCOUNT" --role="roles/secretmanager.secretAccessor" >/dev/null

echo "== Building and deploying the Cloud Run Job"
gcloud run jobs deploy "$JOB" \
  --source . \
  --region "$REGION" \
  --service-account "$SERVICE_ACCOUNT" \
  --set-env-vars "SMTP_HOST=$SMTP_HOST,SMTP_PORT=$SMTP_PORT,SMTP_USER=$SMTP_USER,STATE_BUCKET=$BUCKET" \
  --set-secrets "SMTP_PASSWORD=smtp-password:latest" \
  --max-retries 1 \
  --task-timeout 300s \
  --memory 1Gi

echo "== Allowing the service account to start the job"
gcloud run jobs add-iam-policy-binding "$JOB" --region "$REGION" \
  --member="serviceAccount:$SERVICE_ACCOUNT" --role="roles/run.invoker" >/dev/null

echo "== Daily schedule: '$SCHEDULE' $TIMEZONE"
URI="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/$JOB:run"
if gcloud scheduler jobs describe "$JOB-daily" --location "$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$JOB-daily" --location "$REGION" \
    --schedule "$SCHEDULE" --time-zone "$TIMEZONE" --uri "$URI" --http-method POST \
    --oauth-service-account-email "$SERVICE_ACCOUNT"
else
  gcloud scheduler jobs create http "$JOB-daily" --location "$REGION" \
    --schedule "$SCHEDULE" --time-zone "$TIMEZONE" --uri "$URI" --http-method POST \
    --oauth-service-account-email "$SERVICE_ACCOUNT"
fi

echo
echo "Done. Test now with:  gcloud run jobs execute $JOB --region $REGION --wait"
