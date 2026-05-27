#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

stopped=0
for f in .webui.pid .mlx.pid; do
  if [[ -f "$f" ]]; then
    pid=$(cat "$f")
    if kill "$pid" 2>/dev/null; then
      echo "Stopped PID $pid ($f)"
      stopped=1
    fi
    rm -f "$f"
  fi
done

if [[ "$stopped" -eq 0 ]]; then
  echo "Nothing to stop."
fi
