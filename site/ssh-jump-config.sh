#!/usr/bin/env bash
# ssh-jump-config.sh — 从 site.env 生成 ~/.ssh/config 跳板配置（管理机执行）。
# 拓扑（docs/10 §10.1.1）：node1 直连；node2/4 经 node1 一跳；node3 经 node1→node2 两跳。
# 产物只打印（--write 才追加到 ~/.ssh/config；幂等标记防重复）。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../tools/lib/site.sh"

M1=$(echo "$TP4F_MGMT_IPS" | awk '{print $1}')
M2=$(echo "$TP4F_MGMT_IPS" | awk '{print $2}')
M3=$(echo "$TP4F_MGMT_IPS" | awk '{print $3}')
M4=$(echo "$TP4F_MGMT_IPS" | awk '{print $4}')

BLOCK="# >>> dgx-tp4-deepseek-flare >>>
Host node1
  HostName $M1
  User $TP4F_SSH_USER
Host node2
  HostName $M2
  User $TP4F_SSH_USER
  ProxyJump node1
Host node3
  HostName $M3
  User $TP4F_SSH_USER
  ProxyJump node2
Host node4
  HostName $M4
  User $TP4F_SSH_USER
  ProxyJump node1
# <<< dgx-tp4-deepseek-flare <<<"

if [[ "${1:-}" == "--write" ]]; then
  CFG="$HOME/.ssh/config"
  touch "$CFG"
  if grep -q "dgx-tp4-deepseek-flare" "$CFG"; then
    echo "[ok] 已存在（如需更新先手动删除旧块）"; exit 0
  fi
  printf '\n%s\n' "$BLOCK" >> "$CFG"
  echo "[ok] 已追加到 $CFG；测试：ssh node4 uname -r"
else
  printf '%s\n' "$BLOCK"
  echo "#（干跑；加 --write 追加到 ~/.ssh/config）" >&2
fi
