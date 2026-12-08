#!/usr/bin/env bash
# stage 9：质量门。链：eqgate v1 capture（自建黄金集）→ run-gate-v2 六步（含 tool_gate）→ eqgate v2。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"
G="$TP4F_REPO_ROOT/tools/gate"
# 1) eqgate v1 黄金集自建（跨靴逐字稳定者入集；>=15 例才有效——脚本 docstring 判据）
ssh node1 "cd $TP4F_NODE_WORKROOT/replica-kit && python3 tools/gate/eqgate.py capture boot0 --out-dir '$TP4F_GOLDEN_DIR'" \
  || { echo "[提示] eqgate capture 需服务在线且人工核 N 次一致；流程 docs/60 §60.2.3" >&2; }
echo "== 2) 质量门 v2 六步（含 tool_gate；GSM8K 需 site.env GSM8K_DATA 就位）=="
bash "$G/run-gate-v2.sh" "deploy-$(date +%Y%m%dT%H%M%S)" || RC=$?
RC="${RC:-0}"
case $RC in
  0) echo "verdict=ALIGNED";;
  1) echo "verdict=NOT-ALIGNED（docs/70 §70.3 质量类排障后重跑）" >&2; exit 4;;
  *) echo "verdict=UNSTABLE/INVALID（rc=$RC）" >&2; exit 4;;
esac
echo "== 3) eqgate v2 capture/verify（P1-v2 晋升判据）=="
"$PY" "$G/eqgate_v2.py" capture "v2boot-$(date +%m%d)" && "$PY" "$G/eqgate_v2.py" verify "v2boot-$(date +%m%d)" || exit 4
echo "stage 9 PASSED（质量门全绿）"
