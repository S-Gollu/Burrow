#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
model=.burrow/models/qwen-metal
if [[ ! -x .burrow/metal/bin/vllm || ! -s "$model/model.safetensors" ]]; then
  echo "Run scripts/setup-metal.sh on Apple Silicon first." >&2
  exit 1
fi
export HF_HUB_OFFLINE=1 VLLM_NO_USAGE_STATS=1
exec .burrow/metal/bin/vllm serve "$model" --served-model-name burrow-qwen --host 127.0.0.1 --port 8001 --max-model-len 4096 --max-num-seqs 4 --kv-cache-memory-bytes 536870912
