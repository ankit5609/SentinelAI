#!/bin/sh
set -eu
cd "$(dirname "$0")"
(cd frontend && npm run build)
cd backend
export STATIC_DIR="$PWD/../frontend/dist" ARTIFACTS_DIR="$PWD/demo-artifacts"
export OPENROUTER_API_KEY="" REDIS_URL=redis://127.0.0.1:63999/0
export INCIDENT_DB="$ARTIFACTS_DIR/incidents.sqlite3"
export OMP_NUM_THREADS=2
mkdir -p "$ARTIFACTS_DIR"
for name in DASHBOARD_KEY INGEST_KEY; do
  if [ ! -f "$ARTIFACTS_DIR/$name" ]; then
    (umask 077; .venv/bin/python -c 'import secrets;print(secrets.token_urlsafe(36))' > "$ARTIFACTS_DIR/$name")
  fi
  export "$name=$(cat "$ARTIFACTS_DIR/$name")"
done
if [ ! -f "$ARTIFACTS_DIR/eval_anomaly_report.json" ]; then
  .venv/bin/python -m evaluation.eval_anomaly --synthetic
fi
cp artifacts/eval_rag_report.json "$ARTIFACTS_DIR/"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8158
