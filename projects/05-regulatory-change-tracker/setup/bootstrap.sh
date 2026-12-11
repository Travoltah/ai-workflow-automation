#!/bin/sh
# Runs once on every `docker compose up`, before n8n starts:
#   1. creates or updates the n8n credentials from .env (database, Anthropic, NVIDIA, Jira)
#   2. imports the workflow and publishes it, so the schedule and the webhooks are live
# Set WORKFLOW_AUTO_IMPORT=false in .env to keep changes you made to the workflow in the n8n editor.
set -eu

echo "[setup] creating credentials from .env"
creds=/tmp/reg-credentials.json
trap 'rm -f "$creds"' EXIT
node /setup/make-credentials.js > "$creds"
n8n import:credentials --input="$creds"
rm -f "$creds"

if [ "${WORKFLOW_AUTO_IMPORT:-true}" = "true" ]; then
  echo "[setup] importing and publishing the workflow"
  n8n import:workflow --input=/workflows/01-regulatory-change-tracker.json
  n8n publish:workflow --id=regChangeTracker
else
  echo "[setup] WORKFLOW_AUTO_IMPORT=false: keeping the workflow as it is in n8n"
fi
echo "[setup] done"
