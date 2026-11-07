#!/usr/bin/env bash
# Wait for a Flare HTTP listener to return 200.
set -euo pipefail
URL="${1:-http://127.0.0.1:8100}"
for i in $(seq 1 300); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$URL/health" 2>/dev/null || true)
  if [ "$code" = "200" ]; then
    echo "health=200 after ${i}s"
    exit 0
  fi
  sleep 1
done
echo "health timeout after 300s" >&2
exit 1
