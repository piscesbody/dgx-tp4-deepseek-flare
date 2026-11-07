#!/usr/bin/env bash
# stage 3：内核 64k（必选）。高危：逐机 reboot 需 CONFIRM_HUMAN=<nodeN>。
# 动作：check → 每机 install → reboot（确认门）→ verify → 全过后设 GRUB 默认。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
K="$TP4F_REPO_ROOT/tools/system/install-kernel64k.sh"
for N in node4 node3 node2 node1; do   # 串行，node1 最后
  bash "$K" --check | tee -a "$PILOT_LOG"
  bash "$K" --install --node "$N"
  bash "$K" --reboot --node "$N"     # 无 CONFIRM_HUMAN 时 exit 3 → pilot 置 blocked
  bash "$K" --verify --node "$N" || die "$N 验证失败（回滚：grub-reboot 旧内核项）"
done
echo "四机 64k 就绪。设 GRUB 默认（各机）：grub-set-default 后 update-grub——人工执行（保守项）"
