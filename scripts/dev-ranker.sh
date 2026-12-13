#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# This separate loopback workspace deliberately skips the project's hosted .env.
export BURROW_EMBEDDING_PATH=.burrow/models/minilm
export BURROW_BRANCH_MODEL=.burrow/models/wikiqa.pt
if [[ ! -s "$BURROW_BRANCH_MODEL" || ! -s "$BURROW_EMBEDDING_PATH/model.safetensors" || ! -s .burrow/data/wikiqa-test.json ]]; then
  echo "Train the WikiQA ranker first. See BENCHMARKS.md."
  exit 1
fi
export BURROW_DATA=.burrow/ranker-state
export BURROW_ORIGINS=http://127.0.0.1:5177
export BURROW_ALLOW_PAID=0 BURROW_PUBLIC=0 BURROW_INFERENCE=extractive BURROW_SOURCE=wikipedia
export SUPABASE_URL="" SUPABASE_PUBLISHABLE_KEY="" DATABASE_URL=""
export VITE_SUPABASE_URL="" VITE_SUPABASE_PUBLISHABLE_KEY="" VITE_PUBLIC_DEMO=0
export VITE_API_URL=http://127.0.0.1:8027 VITE_BRANCH_LAB=1 HF_HUB_OFFLINE=1
.venv/bin/uvicorn burrow.app:app --app-dir apps/api --host 127.0.0.1 --port 8027 --no-access-log &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true' EXIT
npm run dev -w apps/web -- --port 5177 --bypass-lock
