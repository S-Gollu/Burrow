#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=apps/api
for concurrency in 1 4; do
  .venv/bin/python benchmarks/inference.py --concurrency "$concurrency" --out "benchmarks/results/${BURROW_BENCH_NAME:-local}-c$concurrency.json" "$@"
done
