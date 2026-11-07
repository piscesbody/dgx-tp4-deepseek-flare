#!/usr/bin/env bash
# stage 10：浸泡（可选，24h）。判据：soak 报告 + 作废条件未触发（PREREG-SOAK）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
echo "启动 soak（tools/observe/soak_logger.sh <label>；24h 达标点后人工/AI 复核 owner.txt+soak.csv）"
echo "作废条件（预注册）：health 连续 3 次非 200 / probe 连续 2 败 / rank exit / NaN / 重启——详见 docs/60 §60.8"
nohup bash "$TP4F_REPO_ROOT/tools/observe/soak_logger.sh" "soak-$(date +%Y%m%dT%H%M)" >/dev/null 2>&1 &
echo "soak-STARTED（这阶段 24h 后 verify：tail soak.csv + probe.jsonl）"
