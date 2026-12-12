#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/python -m pip install -r apps/api/ml.in
dest=.burrow/models/minilm
mkdir -p "$dest"
base=https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41
for file in model.safetensors config.json tokenizer.json tokenizer_config.json vocab.txt special_tokens_map.json; do
  curl --fail --location --silent --show-error --retry 2 "$base/$file" -o "$dest/$file.part"
  mv "$dest/$file.part" "$dest/$file"
done
