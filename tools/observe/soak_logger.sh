#!/usr/bin/env bash
# Soak logger for S0: health/KV/uptime every 60s; probe request + rank-state
# check every 5 minutes. Stops when $STOP file appears. No service changes.
# Usage: soak_logger.sh <label>
# 源：ops/changes/20261106-flare-ds-quality-perf-plan/tools/soak_logger.sh（2026-11-07 脱敏改造）
# 改造面：路径/URL/集群名 → site.env；探针语义与 CSV 列不变。
set -uo pipefail
LABEL="${1:?label}"
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
R="${TP4F_RUNS_DIR:-$TP4F_NODE_WORKROOT/runs}"
DIR="$R/soak/$LABEL"
mkdir -p "$DIR"
STOP="$DIR/STOP"
CSV="$DIR/soak.csv"
PROBE="$DIR/probe.jsonl"
BIN="$TP4F_NODE_WORKROOT/dist-current/flare"
URL="$TP4F_API_URL"
echo "pid=$$ label=$LABEL start=$(date '+%F %T')" > "$DIR/owner.txt"
[ -f "$CSV" ] || echo "ts,health,active,kv,uptime,group" > "$CSV"

tick=0
while [ ! -f "$STOP" ]; do
  tick=$((tick+1))
  ts=$(date '+%F %T')
  health=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$URL/health" 2>/dev/null || echo 000)
  m=$(curl -s --max-time 5 "$URL/metrics" 2>/dev/null || true)
  act=$(printf '%s\n' "$m" | awk '/^flare_active_requests /{print $2; exit}')
  kv=$(printf '%s\n' "$m" | awk '/^flare_total_kv_tokens /{print $2; exit}')
  up=$(printf '%s\n' "$m" | awk '/^flare_uptime_seconds /{print $2; exit}')
  if [ $((tick % 5)) -eq 1 ]; then
    grp=$("$BIN" orbit status --cluster "$TP4F_ORBIT_CLUSTER" 2>/dev/null | grep -oE 'held by [^ ]+' | sort -u | tr '\n' ' ' || true)
    exited=$("$BIN" orbit status --cluster "$TP4F_ORBIT_CLUSTER" 2>/dev/null | grep -c 'exited with status' || true)
    code=$(curl -s -o "$DIR/.probe.tmp" -w '%{http_code}' --max-time 120 -X POST "$URL/v1/chat/completions" \
      -H 'Content-Type: application/json' \
      -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply with the single word OK."}],"max_tokens":16,"temperature":0,"stream":false,"chat_template_kwargs":{"enable_thinking":false}}' 2>/dev/null || echo 000)
    text=$(python3 - "$DIR/.probe.tmp" <<'PY' 2>/dev/null || true
import json,sys
try:
    o=json.load(open(sys.argv[1],encoding="utf-8"))
    print((o["choices"][0]["message"].get("content") or "").strip()[:40])
except Exception:
    print("")
PY
)
    rm -f "$DIR/.probe.tmp"
    printf '{"ts":"%s","http":%s,"text":"%s","exited":%s}\n' "$ts" "$code" "$text" "${exited:-?}" >> "$PROBE"
    printf '%s,%s,%s,%s,%s,%s\n' "$ts" "$health" "${act:-}" "${kv:-}" "${up:-}" "${grp:-}" >> "$CSV"
  else
    printf '%s,%s,%s,%s,%s,\n' "$ts" "$health" "${act:-}" "${kv:-}" "${up:-}" >> "$CSV"
  fi
  sleep 60
done
echo "stop=$(date '+%F %T') ticks=$tick" >> "$DIR/owner.txt"
