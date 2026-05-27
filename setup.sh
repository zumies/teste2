#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "Error: macOS only." >&2
  exit 1
fi

if [[ "$(uname -m)" != "arm64" ]]; then
  echo "Error: Apple Silicon (M1/M2/M3/M4) required for MLX." >&2
  exit 1
fi

PYTHON=""
for candidate in python3.12 python3.11; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON=$(command -v "$candidate")
    break
  fi
done

if [[ -z "$PYTHON" ]]; then
  echo "Error: Python 3.11+ not found." >&2
  echo "Install with: brew install python@3.12" >&2
  exit 1
fi

echo "Using $PYTHON"

if [[ ! -d .venv ]]; then
  echo "Creating virtual environment in .venv ..."
  "$PYTHON" -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "Installing dependencies (this can take a few minutes the first time) ..."
pip install --upgrade pip wheel
pip install -r requirements.txt

echo
echo "Setup complete."
echo
echo "Next:"
echo "  ./start.sh              # Default model (Qwen2.5-7B 4bit, ~4.5GB)"
echo "  MLX_MODEL=mlx-community/Llama-3.2-3B-Instruct-4bit ./start.sh   # lighter"
echo
echo "The first launch will download the model from Hugging Face."
