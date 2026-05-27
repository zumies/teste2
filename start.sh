#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [[ ! -d .venv ]]; then
  echo "Error: .venv not found. Run ./setup.sh first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

MODEL="${MLX_MODEL:-mlx-community/Qwen2.5-7B-Instruct-4bit}"
MLX_PORT="${MLX_PORT:-8080}"
WEBUI_PORT="${WEBUI_PORT:-3000}"

MLX_PID=""
WEBUI_PID=""

cleanup() {
  echo
  echo "Shutting down ..."
  if [[ -n "$WEBUI_PID" ]]; then kill "$WEBUI_PID" 2>/dev/null || true; fi
  if [[ -n "$MLX_PID" ]];   then kill "$MLX_PID"   2>/dev/null || true; fi
  rm -f .mlx.pid .webui.pid
}
trap cleanup EXIT INT TERM

mkdir -p logs

echo "Starting MLX server -> http://127.0.0.1:$MLX_PORT  (model: $MODEL)"
mlx_lm.server \
  --model "$MODEL" \
  --host 127.0.0.1 \
  --port "$MLX_PORT" \
  >logs/mlx.log 2>&1 &
MLX_PID=$!
echo "$MLX_PID" > .mlx.pid

echo "Waiting for MLX server to load the model (downloads on first run) ..."
for i in $(seq 1 180); do
  if curl -fsS "http://127.0.0.1:$MLX_PORT/v1/models" >/dev/null 2>&1; then
    echo "MLX server is ready."
    break
  fi
  if ! kill -0 "$MLX_PID" 2>/dev/null; then
    echo "MLX server failed to start. Last log lines:" >&2
    tail -n 40 logs/mlx.log >&2 || true
    exit 1
  fi
  sleep 2
done

export OPENAI_API_BASE_URL="http://127.0.0.1:$MLX_PORT/v1"
export OPENAI_API_KEY="local-no-key-needed"
export WEBUI_AUTH=false
export ENABLE_OLLAMA_API=false
export DATA_DIR="$PWD/data/webui"
mkdir -p "$DATA_DIR"

echo "Starting Open WebUI -> http://localhost:$WEBUI_PORT"
open-webui serve --port "$WEBUI_PORT" >logs/webui.log 2>&1 &
WEBUI_PID=$!
echo "$WEBUI_PID" > .webui.pid

( sleep 6 && open "http://localhost:$WEBUI_PORT" >/dev/null 2>&1 ) &

echo
echo "Both servers are running. Press Ctrl+C to stop."
echo "Logs: logs/mlx.log, logs/webui.log"
wait
