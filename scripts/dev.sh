#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/uvicorn || ! -d node_modules ]]; then
  echo "Install the prerequisites in README.md first." >&2
  exit 1
fi
if [[ -f .env ]]; then
  # Node's env-file parser preserves settings supplied by the caller.
  while IFS= read -r -d '' entry; do
    export "$entry"
  done < <(node --env-file=.env -e '
    const { parseEnv } = require("node:util")
    const { readFileSync } = require("node:fs")
    for (const key of Object.keys(parseEnv(readFileSync(".env", "utf8")))) {
      process.stdout.write(key + "=" + process.env[key] + "\0")
    }')
fi
if [[ -z "${BURROW_EMBEDDING_PATH:-}" && -s .burrow/models/minilm/model.safetensors ]]; then
  export BURROW_EMBEDDING_PATH=.burrow/models/minilm
fi
if [[ -z "${BURROW_BRANCH_MODEL+x}" && -s .burrow/models/wikiqa.pt && -n "${BURROW_EMBEDDING_PATH:-}" &&
      "${BURROW_PUBLIC:-0}" != 1 && "${BURROW_ALLOW_PAID:-0}" != 1 ]]; then
  export BURROW_BRANCH_MODEL=.burrow/models/wikiqa.pt
fi
.venv/bin/uvicorn burrow.app:app --app-dir apps/api --host 127.0.0.1 --port 8000 --no-access-log &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true' EXIT
npm run dev
