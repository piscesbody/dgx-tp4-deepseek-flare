#!/usr/bin/env bash
# 质量门 v2（TODOLIST-V6 P0-1，2026-10-31 W1 窗）：
#   与 v1 的唯一差异 = GSM8K 跑两遍（主跑 + 重复臂），align.py v2 用配对 McNemar 判，
#   重复臂作为当次零分布自检。qeval / needle 不变。needle 仍钉死 --seed。
# 用法：run-gate-v2.sh [label] [--golden PATH]；原黄金集不覆盖。
# 退出码：0=全部硬门通过 1=NOT-ALIGNED 2=INPUT_INVALID 3=UNSTABLE
#
# —— dgx-tp4 复刻仓改造说明（2026-11-07）——
# 仅路径/地址脱敏：设备绝对路径 → 本仓 tools/ 相对 + site.env 驱动；逻辑、口径注释、
# 退出码契约逐字未动。源文件：ops/changes/20261104-upstream-baseline/run-gate-v2.sh。
set -euo pipefail
LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
# shellcheck source=../lib/site.sh
source "$LIB/site.sh"
GATE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LABEL="${1:-v$(date +%Y%m%d%H%M%S)}"
if [[ $# -gt 0 ]]; then shift; fi
GOLDEN_ARG=
if [[ $# -gt 0 ]]; then
  if [[ $# -ne 2 || "$1" != --golden || -z "$2" ]]; then
    echo "INPUT_INVALID: 用法 label [--golden PATH]" >&2; exit 2
  fi
  GOLDEN_ARG="$2"
fi
if [[ ! "$LABEL" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "INPUT_INVALID: label 须以字母或数字开头，且只含字母、数字、点、下划线、连字符" >&2
  exit 2
fi
D="$GATE_DIR"                       # 量具与官方基线所在（baseline/ 子目录）
V2="$GATE_DIR"                      # align.py 与本脚本同目录
B="$GATE_DIR"                       # gsm8k runner 与题库
NEEDLE="$GATE_DIR/needle_local.py"
OUT="${TP4F_RUNS_DIR:-$TP4F_NODE_WORKROOT/runs}/gate/$LABEL"
URL="$TP4F_API_URL"
EQGATE="$GATE_DIR/eqgate.py"
# 黄金集缺省取 site.env GOLDEN_DIR；旧数据的 ct=null/缺 finish 必须另窗重新 capture，不得补造。
GOLDEN="${GOLDEN_ARG:-$TP4F_GOLDEN_DIR/golden-crossboot.json}"
RC_QE=0 RC_GSM=0 RC_REPEAT=0 RC_NEEDLE=0 RC_EQ=0 RC_TOOL=0 RC_ALIGN=0

if pgrep -f "qeval_runner\.py|gsm8k_runner\.py|needle_local\.py|needle_probe\.py|eqgate|tool_gate\.py" >/dev/null 2>&1; then
  echo "REFUSED: 已有测量进程在跑，请先按 PID 停干净："
  pgrep -af "qeval_runner\.py|gsm8k_runner\.py|needle_local\.py|needle_probe\.py|eqgate|tool_gate\.py" || true
  exit 3
fi

mkdir -p "${TP4F_RUNS_DIR:-$TP4F_NODE_WORKROOT/runs}/gate"
if ! mkdir -- "$OUT"; then
  echo "REFUSED: 输出目录已存在或不可创建，请使用全新 label: $OUT" >&2
  exit 3
fi
# 先离线核黄金集；旧数据无效时，不发 health 或推理请求。
python3 "$EQGATE" validate "$LABEL" --golden "$GOLDEN" 2>&1 | tee "$OUT/golden-validation.log" || exit 2
if ! HTTP_STATUS=$(curl -fsS -m5 -o "$OUT/health.json" -w '%{http_code}' "$URL/health"); then
  echo "REFUSED: health 请求失败" >&2
  exit 3
fi
if [[ "$HTTP_STATUS" != 200 ]]; then
  echo "REFUSED: health HTTP=$HTTP_STATUS，要求 200" >&2
  exit 3
fi
if ! python3 - "$OUT/health.json" <<'PY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        health = json.load(handle)
    ready = isinstance(health, dict) and health.get("status") == "ok"
except (OSError, ValueError):
    ready = False
sys.exit(0 if ready else 1)
PY
then
  echo "REFUSED: health 非就绪状态，见 $OUT/health.json" >&2
  exit 3
fi
echo "=== 质量门 v2 $LABEL 起跑 $(date '+%F %T')  health=200/ok ==="

echo "--- 1/5 qeval 75 ---"
python3 "$GATE_DIR/qeval_runner.py" --key-file /dev/null --out-dir "$OUT" \
  run "$LABEL" --url "$URL/v1/chat/completions" --concurrency 1 2>&1 | tee "$OUT/qeval.log" | tail -4 || RC_QE=$?

echo "--- 2/5 GSM8K 主跑 n500（8-shot / temp0.6 / mt1024 / c1）---"
python3 "$B/gsm8k_runner.py" --base "$URL" --model deepseek-v4.1-flash \
  --nq 500 --temperature 0.6 --max-tokens 1024 \
  --data "$TP4F_GSM8K_DATA" \
  --out-raw "$OUT/gsm8k-$LABEL.raw.jsonl" \
  --out-summary "$OUT/gsm8k-$LABEL.summary.json" 2>&1 | tee "$OUT/gsm8k.log" | tail -3 || RC_GSM=$?

echo "--- 3/5 GSM8K 重复臂（同配置第二遍，零分布）---"
python3 "$B/gsm8k_runner.py" --base "$URL" --model deepseek-v4.1-flash \
  --nq 500 --temperature 0.6 --max-tokens 1024 \
  --data "$TP4F_GSM8K_DATA" \
  --out-raw "$OUT/gsm8k-$LABEL-repeat.raw.jsonl" \
  --out-summary "$OUT/gsm8k-$LABEL-repeat.summary.json" 2>&1 | tee "$OUT/gsm8k-repeat.log" | tail -3 || RC_REPEAT=$?

echo "--- 4/5 needle 600k（R1 形，须关思维链）---"
python3 "$NEEDLE" --base "$URL" --model deepseek-v4.1-flash \
  --form r1 --sizes 600000 --depth 0.5 --seed needle-20261030 \
  --json-out "$OUT/needle600k-$LABEL.json" 2>&1 | tee "$OUT/needle.log" | tail -3 || RC_NEEDLE=$?

echo "--- 5/6 非思考 temp0 逐字黄金门（V7-G2，2026-11-01 新增）---"
python3 "$EQGATE" verify "$LABEL" --golden "$GOLDEN" 2>&1 | tee "$OUT/eqgate.log" || RC_EQ=$?

echo "--- 6/6 工具调用与 ToolChoice::Named 严格门（v2.0.0 新增：20 场景 × T=0.0/0.3）---"
python3 "$GATE_DIR/tool_gate.py" --base "$URL/v1" --models deepseek-v4.1-flash \
  --temperatures 0.0,0.3 --out "$OUT/tool_gate-$LABEL.json" 2>&1 | tee "$OUT/tool_gate.log" || RC_TOOL=$?

echo "--- 对齐判定（v2：配对 McNemar + 重复臂零分布）---"
python3 "$V2/align.py" \
  --baseline "$D/baseline" \
  --qeval "$OUT/qeval-$LABEL.json" \
  --gsm8k "$OUT/gsm8k-$LABEL.raw.jsonl" \
  --gsm8k-repeat "$OUT/gsm8k-$LABEL-repeat.raw.jsonl" \
  --needle "$OUT/needle600k-$LABEL.json" \
  --json-out "$OUT/align-$LABEL.json" 2>&1 | tee "$OUT/align.log" || RC_ALIGN=$?
# 所有执行硬门及 align 均必须成功，不能被最后的 align=0 覆盖。
RC=0
for STAGE_RC in "$RC_QE" "$RC_GSM" "$RC_REPEAT" "$RC_NEEDLE" "$RC_EQ" "$RC_TOOL" "$RC_ALIGN"; do
  if [[ "$STAGE_RC" -eq 2 ]]; then
    RC=2
  elif [[ "$STAGE_RC" -eq 3 && "$RC" -ne 2 ]]; then
    RC=3
  elif [[ "$STAGE_RC" -ne 0 && "$RC" -eq 0 ]]; then
    RC=1
  fi
done
echo "硬门退出码: qeval=$RC_QE gsm8k=$RC_GSM repeat=$RC_REPEAT needle=$RC_NEEDLE eqgate=$RC_EQ tool_gate=$RC_TOOL align=$RC_ALIGN"
case "$RC" in
  0) VERDICT=ALIGNED ;;
  2) VERDICT=INPUT_INVALID ;;
  3) VERDICT=UNSTABLE ;;
  *) VERDICT=NOT-ALIGNED ;;
esac
echo "=== 完成 $(date '+%F %T')  verdict=$VERDICT ==="
exit "$RC"
