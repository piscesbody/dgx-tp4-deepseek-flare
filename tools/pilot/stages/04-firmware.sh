#!/usr/bin/env bash
# stage 4：固件（可选，默认 check-only）。判据：报告生成；版本低于锚才提示人工窗口。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
bash "$TP4F_REPO_ROOT/tools/system/firmware-check.sh" --check | tee "$TP4F_REPO_ROOT/deploy/firmware-report.txt"
echo "（可选阶段：版本≥锚即跳过；低于锚→docs/20 §20.2 人工窗口，BIOS 项需到场）"
