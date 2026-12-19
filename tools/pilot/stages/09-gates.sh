#!/usr/bin/env bash
# stage 9：质量门。v2.6.0 首推 Eval v2（L0 smoke → L1 quality → L2 agent-soak → L3 perf）；保留 legacy run-gate-v2.sh 兼容模式。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"

MODE="${GATE_MODE:-eval_v2}"
if [[ "$MODE" == "eval_v2" ]]; then
  EV="$TP4F_REPO_ROOT/tools/eval_v2/run_eval.py"
  STAMP="$(date +%Y%m%dT%H%M%S)"
  echo "== 1/3 Eval v2 L0 smoke（在线验真，weight=$TP4F_ACTIVE_WEIGHT）=="
  "$PY" -B "$EV" smoke --weight "$TP4F_ACTIVE_WEIGHT" --tag "deploy-l0-$STAMP" || exit 4
  if [[ "$TP4F_ACTIVE_WEIGHT" == "moonmath" ]]; then
    echo "== 2/2 无审核模式：跳过官方云对齐 L1，改跑 Eval v2 uncensored 62 题验收（另可在 both 模式下切至 official 跑 L1–L3 框架门）=="
    "$PY" -B "$EV" uncensored --weight moonmath --tag "deploy-u62-$STAMP" || {
      rc=$?
      if [[ "$rc" -eq 10 ]]; then
        echo "[WARN] uncensored 返回 WARN (10)，请用 tools/eval_v2/uncensored_review.py 审阅。"
      else
        exit 4
      fi
    }
    echo "stage 9 PASSED（MoonMath L0 + uncensored 完成；如需 C1 性能复验请按 docs/60 执行）"
    exit 0
  fi
  echo "== 2/3 Eval v2 L1 quality（冻结官方 1214 双轮配对对标，0 云端 API 调用）=="
  "$PY" -B "$EV" quality --weight "$TP4F_ACTIVE_WEIGHT" --tag "deploy-l1-$STAMP" || {
    rc=$?
    if [[ "$rc" -eq 10 ]]; then
      echo "[WARN] L1 返回 WARN (10)，请按 docs/60 人工审阅单轮/边界告警后继续。"
    else
      exit 4
    fi
  }
  echo "== 3/3 Eval v2 L2 agent-soak（思考工具链 + 12 轮轨迹 + 600K 针测 + 64K 冷热隔离）=="
  "$PY" -B "$EV" agent-soak --weight "$TP4F_ACTIVE_WEIGHT" --tag "deploy-l2-$STAMP" || {
    rc=$?
    if [[ "$rc" -eq 10 ]]; then
      echo "[WARN] L2 返回 WARN (10)，请核对健康差分与告警清单。"
    else
      exit 4
    fi
  }
  echo "stage 9 PASSED（Eval v2 L0–L2 完成；如需性能门与社区对榜请继续执行 L3 perf 与 tools/sparkdash/sparkdash_bench.py）"
  exit 0
fi

G="$TP4F_REPO_ROOT/tools/gate"
# legacy run-gate-v2 兼容路径
ssh node1 "cd $TP4F_NODE_WORKROOT/replica-kit && python3 tools/gate/eqgate.py capture boot0 --out-dir '$TP4F_GOLDEN_DIR'" \
  || { echo "[提示] eqgate capture 需服务在线且人工核 N 次一致；流程 docs/60 §60.2.3" >&2; }
echo "== 质量门 v2 六步（legacy 兼容模式；GSM8K 需 site.env GSM8K_DATA 就位）=="
bash "$G/run-gate-v2.sh" "deploy-$(date +%Y%m%dT%H%M%S)" || RC=$?
RC="${RC:-0}"
case $RC in
  0) echo "verdict=ALIGNED";;
  1) echo "verdict=NOT-ALIGNED（docs/70 §70.3 质量类排障后重跑）" >&2; exit 4;;
  *) echo "verdict=UNSTABLE/INVALID（rc=$RC）" >&2; exit 4;;
esac
echo "== eqgate v2 capture/verify（P1-v2 晋升判据）=="
"$PY" "$G/eqgate_v2.py" capture "v2boot-$(date +%m%d)" && "$PY" "$G/eqgate_v2.py" verify "v2boot-$(date +%m%d)" || exit 4
echo "stage 9 PASSED（质量门全绿）"
