#!/usr/bin/env bash
set -euo pipefail

if ! command -v ollama >/dev/null 2>&1; then
  echo "Error: 'ollama' not found. Install/start Ollama first." >&2
  exit 1
fi

models=(
  "qwen2.5:1.5b"
  "gemma2:2b"
  "llama3.2:1b"
  "smollm2:1.7b"
  "tinyllama:1.1b"
)

for m in "${models[@]}"; do
  echo "Pulling $m ..."
  ollama pull "$m"
done

echo "Done. Models are stored in Ollama's data dir (e.g. ~/.ollama/models on macOS)."
