#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)-$(uname -m)" != Darwin-arm64 ]]; then echo "Apple Silicon Mac required" >&2; exit 1; fi
.venv/bin/python -m pip install uv==0.13.14
.venv/bin/python -m venv .burrow/metal
python_path=.burrow/metal/bin/python
.venv/bin/uv pip install --python "$python_path" 'https://github.com/vllm-project/vllm/releases/download/v0.35.0/vllm-0.35.0%2Bcpu-cp38-abi3-macosx_11_0_arm64.whl'
.venv/bin/uv pip install --python "$python_path" 'https://github.com/vllm-project/vllm-metal/releases/download/v0.35.0/vllm_metal-0.35.0-cp312-cp312-macosx_15_0_arm64.whl'
torch_reqs=$("$python_path" -c 'from importlib.metadata import distribution; print(distribution("vllm-metal").locate_file("vllm_metal/requirements-torch.txt"))')
.venv/bin/uv pip install --python "$python_path" -r "$torch_reqs"
dest=.burrow/models/qwen-metal
mkdir -p "$dest"
base=https://huggingface.co/mlx-community/Qwen2.5-1.5B-Instruct-4bit/resolve/8b403126fc14f14cfc99bb4cfa72ecbc129ea677
for file in config.json tokenizer.json tokenizer_config.json special_tokens_map.json model.safetensors.index.json merges.txt vocab.json added_tokens.json model.safetensors; do
  curl -fLsS --retry 2 "$base/$file" -o "$dest/$file.part"
  mv "$dest/$file.part" "$dest/$file"
done
