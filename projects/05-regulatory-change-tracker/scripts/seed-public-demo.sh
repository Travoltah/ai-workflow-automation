#!/usr/bin/env bash
# Fills a demo install with one day of fictional changes, briefs and a decision, for the public read-only demo.
# Runs on the server, against the local ports. Uses whichever AI provider the demo's settings name
# (NVIDIA's free tier works). RESETS the tracker's data: demo installs only.
#
#   ./scripts/seed-public-demo.sh              # reads .env in the current folder
#   ./scripts/seed-public-demo.sh --nvidia     # switch the AI provider to NVIDIA (free tier) first
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

N8N="http://127.0.0.1:${N8N_PORT:-5678}/webhook"
MOCK="http://127.0.0.1:${MOCK_REGULATORS_PORT:-8090}"
PUBLIC="${DEMO_PUBLIC_URL:?Set DEMO_PUBLIC_URL in .env, e.g. https://demo.example.com}"
psql() { docker exec -i reg-postgres psql -U "$POSTGRES_USER" -d reg_tracker -v ON_ERROR_STOP=1 -q "$@"; }
run() { curl -fsS -X POST "$N8N/reg/run" -H 'Content-Type: application/json' -d "{\"trigger\":\"$1\",\"force\":true}" >/dev/null; }

echo "1/5 reset to the demo data"
psql < evaluation/reset.sql
psql -c "UPDATE reg.settings SET public_url = '$PUBLIC'"
if [ "${1:-}" = "--nvidia" ]; then
  psql -c "UPDATE reg.settings SET llm_provider = 'nvidia', triage_model = 'nvidia/nemotron-3-ultra-550b-a55b', analysis_model = 'nvidia/nemotron-3-ultra-550b-a55b'"
fi
curl -fsS "$MOCK/_scenario?name=day1" >/dev/null

echo "2/5 day 1: baseline (no AI)"
run demo-day1

echo "3/5 day 2: the fictional regulators publish changes"
curl -fsS "$MOCK/_scenario?name=day2" >/dev/null
run demo-day2

echo "4/5 one decision, so the report shows a Jira task"
id=$(psql -At -c "SELECT change_id FROM reg.changes WHERE status = 'analysed' ORDER BY priority = 'high' DESC, change_id LIMIT 1")
if [ -n "$id" ]; then
  curl -fsS -X POST "$N8N/reg/decide" -H 'Content-Type: application/json' \
    -d "{\"change_id\":$id,\"decision\":\"approve\",\"reviewer\":\"Demo reviewer\",\"note\":\"Example decision\",\"useful\":\"yes\"}" >/dev/null
fi

echo "5/5 done"
psql -At -c "SELECT format('%s briefs waiting for review, %s approved', count(*) FILTER (WHERE status IN ('analysed','flagged')), count(*) FILTER (WHERE status = 'approved')) FROM reg.changes"
echo "Open $PUBLIC"
