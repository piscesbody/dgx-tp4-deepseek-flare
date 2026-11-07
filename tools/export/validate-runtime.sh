#!/usr/bin/env bash
# 972e28e4 runtime-only candidate: short validation (no GSM8K, no full gate).
# 源：ops/changes/20261106-upstream-rebase-2/validate-runtime.sh（2026-11-07 脱敏改造）
# 改造面：路径/URL → site.env + 本仓 tools；步骤与判定不变。
set -uo pipefail
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
GATE="$TP4F_REPO_ROOT/tools/gate"
R="${TP4F_RUNS_DIR:-$TP4F_NODE_WORKROOT/runs}"
D="$GATE"
V2="$GATE"
EQGATE="$GATE/eqgate.py"
NEEDLE="$GATE/needle_local.py"
GOLDEN18="$GATE/golden-kernel-crossboot-18.json"
QEVAL="$GATE/qeval_tasks.py"
LABEL="rt972-$(date +%Y%m%dT%H%M%S)"
OUT="$R/validation/$LABEL"
mkdir -p "$OUT"
echo "=== runtime short validation $LABEL $(date '+%F %T %z') ==="
curl -s -o /dev/null -w 'health_before=%{http_code}\n' "$TP4F_API_URL/health"

echo "--- 1/5 targeted ignore_eos ---"
python3 - "$OUT/ignore-eos.json" <<'PY'
import json, sys, urllib.request
payload=json.dumps({"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Say ok"}],
 "max_tokens":1,"temperature":0.0,"top_p":1.0,"ignore_eos":True,
 "chat_template_kwargs":{"enable_thinking":False},"stream":False}).encode()
req=urllib.request.Request(__import__("os").environ.get("TP4F_API_URL","http://127.0.0.1:8100")+"/v1/chat/completions",data=payload,
 headers={"Content-Type":"application/json"})
with urllib.request.urlopen(req,timeout=60) as resp:
    body=json.load(resp)
choice=body["choices"][0]
out={"finish_reason":choice.get("finish_reason"),"usage":body.get("usage"),
     "id":body.get("id"),"model":body.get("model")}
json.dump(out,open(sys.argv[1],"w"),indent=2)
print(json.dumps(out))
PY

echo "--- 2/5 qeval 75 ---"
python3 "$GATE_DIR/qeval_runner.py" --key-file /dev/null --out-dir "$OUT" \
  run "$LABEL" --url "$TP4F_API_URL/v1/chat/completions" --concurrency 1 2>&1 | tee "$OUT/qeval.log" | tail -6

echo "--- 3/5 eqgate 18 ---"
python3 "$EQGATE" verify "$LABEL" --golden "$GOLDEN18" 2>&1 | tee "$OUT/eqgate.log"

echo "--- 4/5 needle 600k ---"
python3 "$NEEDLE" --base "$TP4F_API_URL" --model deepseek-v4.1-flash \
  --form r1 --sizes 600000 --depth 0.5 --seed needle-20261030 \
  --json-out "$OUT/needle600k-$LABEL.json" 2>&1 | tee "$OUT/needle.log" | tail -3

echo "--- 5/5 golden v1.1 300 ---"
python3 "$GATE/golden/run_golden.py" \
  --golden "$TP4F_REPO_ROOT/evals/golden/golden-v1.1.jsonl" --endpoint "$TP4F_API_URL" \
  --run-id "$LABEL" --variant local --out "$OUT/golden-local.jsonl" --summary "$OUT/golden-local.summary.json"
python3 "$GATE/golden/score_golden.py" \
  --golden "$TP4F_REPO_ROOT/evals/golden/golden-v1.1.jsonl" --results "$OUT/golden-local.jsonl" \
  --qeval-tasks "$QEVAL" --qeval-compat \
  --out "$OUT/scored-local.jsonl" --summary "$OUT/scored-local.summary.json" | tail -20

echo "=== done $(date '+%F %T %z') label=$LABEL ==="
curl -s -o /dev/null -w 'health_after=%{http_code}\n' "$TP4F_API_URL/health"
