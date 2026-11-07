#!/usr/bin/env bash
# Wait for a Flare HTTP listener to return 200, then hold a 60s SETTLE window.
# 源集群教训（PEER-DIST-PROBE §7.4）：health=200 ≠ 全组就绪——RoCE 握手期发推理请求
# 会毒化传输层；首个 200 后必须保持 60s 稳定期再放量。
# 源：ops/changes/20261106-flare-ds-quality-perf-plan/tools/wait_health.sh（2026-11-07 增补 SETTLE）
set -euo pipefail
URL="${1:-${TP4F_API_URL:-http://127.0.0.1:8100}}"
SETTLE="${SETTLE:-60}"
for i in $(seq 1 300); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$URL/health" 2>/dev/null || true)
  if [ "$code" = "200" ]; then
    echo "health=200 after ${i}s; holding ${SETTLE}s SETTLE window"
    sleep "$SETTLE"
    code2=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$URL/health" 2>/dev/null || true)
    if [ "$code2" = "200" ]; then
      echo "health=200 stable after SETTLE"
      exit 0
    fi
    echo "health flapped during SETTLE (now $code2)" >&2
    exit 2
  fi
  sleep 1
done
echo "health timeout after 300s" >&2
exit 1
