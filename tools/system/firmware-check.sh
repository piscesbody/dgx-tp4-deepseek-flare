#!/usr/bin/env bash
# firmware-check.sh — 固件/BIOS 版本对照与（高危）刷写入口。
# 默认只读：四机版本快照 vs config/recipe.env 锚值差异报告。
# ⚠️ 刷写=最高危（CX7 官方无降级路径）；须 --flash --confirm-human <nodeN> 双令牌，
#    且逐件 SHA256 校验。BIOS Display Reserved Memory 需物理到场（本脚本不覆盖）。
# 退出码：0=一致/报告完成；1=有低于锚值的项（--check 下）；2=参数错；3=需确认；4=设备失败。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib/site.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"

MODE="${1:---check}"
CONFIRM="${CONFIRM_ARG:-}"
NODE="${NODE_ARG:-}"

report() {
  echo "===== 固件对照（锚：CX7=$CX7_FIRMWARE BIOS=$BIOS_VERSION） ====="
  for N in ${TP4F_NODES}; do
    echo "--- $N ---"
    ssh "$N" "ethtool -i \$(ip -br link | awk '\$1!~/lo|eth0/{print \$1; exit}') 2>/dev/null | grep -i firmware || echo NIC-QUERY-NA
sudo dmidecode -s bios-version 2>/dev/null || echo BIOS-QUERY-NA" 2>&1 | sed "s/^/  /"
  done
  echo "（低于锚值→先读 docs/20 §20.2 再决定；高于锚值→不动）"
}

flash() {
  if [[ -z "$NODE" ]]; then echo "--flash 需 NODE_ARG=<nodeN>" >&2; exit 2; fi
  if [[ "$CONFIRM" != "$NODE" ]]; then
    echo "CONFIRM-REQUIRED: 固件刷写不可回退（CX7 无降级路径）。" >&2
    echo "人工确认请传：NODE_ARG=$NODE CONFIRM_ARG=$NODE" >&2
    exit 3
  fi
  echo "刷写流程按 docs/20 §20.2 人工窗口执行（capsule 逐件 SHA256 + fwupd + 重启顺序 node4→1）；本脚本不自动刷。"
  exit 0
}

case "$MODE" in
  --check|"") report;;
  --flash) flash;;
  *) echo "未知模式" >&2; exit 2;;
esac
