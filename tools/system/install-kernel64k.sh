#!/usr/bin/env bash
# install-kernel64k.sh — 内核 7.0.0-1019-nvidia-64k 安装与持久化（五步可执行化）。
# 源集群纪律（kernel64k-window + 十月固件工单）：换核串行 node4→3→2→1（node1 最后）、
# GRUB 默认先保持回滚内核直到验证靴、kho=off、目标包 apt hold、reboot 后必查 uname/pageSize/show_gids。
#
# ⚠️ 危险档=高（reboot）。默认 --check 只读报告；--install 进入安装；每机 reboot 需
#    --confirm-human <nodeN> 显式确认令牌（AI 必须问人）。回滚锚=旧内核项 grub-reboot。
#
# 用法（管理机，SSH 分发）：
#   install-kernel64k.sh --check                     # 四机只读体检（版本/GRUB/GID 现状表）
#   install-kernel64k.sh --install --node node4      # 安装内核包+hold+GRUB（不 reboot）
#   install-kernel64k.sh --reboot --node node4 --confirm-human node4   # 重启该机（人工确认）
#   install-kernel64k.sh --verify --node node4       # 重启回连后复核（uname/page/GID/GRUB 默认）
# 退出码：0=成功；2=前置/参数错误；3=需人工确认；4=设备侧失败。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib/site.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"

MODE="${1:?--check|--install|--reboot|--verify}"
NODE="${NODE_ARG:-}"
CONFIRM=""

parse() { while [[ $# -gt 0 ]]; do case "$1" in
  --node) NODE="$2"; shift 2;;
  --confirm-human) CONFIRM="$2"; shift 2;;
  *) echo "未知参数 $1" >&2; exit 2;;
esac; done; }
parse "$@"

KVER="$KERNEL_VERSION"          # 7.0.0-1019-nvidia-64k
KERNEL_PKGS=( "linux-image-${KVER}" "linux-modules-${KVER}" "linux-headers-${KVER}" "linux-modules-nvidia-580-open-${KVER}" )

ssh_node() { ssh "${1}" "${2}"; }

cmd_check() {
  echo "===== 四机内核现状（只读） ====="
  for N in ${TP4F_NODES}; do
    echo "--- $N ---"
    ssh_node "$N" "uname -r; getconf PAGESIZE; \
      grep -m1 '^GRUB_DEFAULT' /etc/default/grub || echo 'no-GRUB_DEFAULT'; \
      apt-mark showhold | grep -c linux || true; \
      show_gids 2>/dev/null | grep -c 'RoCE.*v2' || echo 'show_gids-NA(apt install mstflint)'" 2>&1 | sed "s/^/  /"
  done
  echo "目标：$KVER / PAGESIZE 65536 / kho=off / hold 4 件/机 / GID 四口 RoCEv2"
}

cmd_install() {
  [[ -n "$NODE" ]] || { echo "--install 需 --node" >&2; exit 2; }
  echo "===== $NODE 安装 $KVER（不 reboot） ====="
  ssh_node "$NODE" "set -e
    # 1) 官方 nvidia-spark apt 源探测（十月工单：nvidia-spark-repo 1.1-1）
    apt-cache policy linux-image-${KVER} 2>/dev/null | grep -q Candidate || {
      echo 'PKG-NOT-FOUND: 内核包不在已配源里。安装 nvidia-spark-repo（见 docs/20 §20.2 官方源接入）后重试' >&2; exit 4; }
    # 2) 安装四包
    sudo apt-get install -y ${KERNEL_PKGS[*]}
    # 3) kho=off 内核参数（KHO scratch + CMA ENOMEM 历史坑）
    grep -q 'kho=off' /etc/default/grub || sudo sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=\"/&kho=off /' /etc/default/grub
    # 4) THP=never（64k 页下按源集群基线）
    echo 'never' | sudo tee /sys/kernel/mm/transparent_hugepage/enabled >/dev/null 2>&1 || true
    # 5) hold + GRUB 更新（默认暂不动——验证靴用 grub-reboot 一次性引导，成功后才设默认）
    sudo apt-mark hold ${KERNEL_PKGS[*]}
    sudo update-grub
    echo INSTALL-OK（reboot 前请先 --check 其他三机是否已就绪；串行顺序 node4→3→2→1）"
}

cmd_reboot() {
  [[ -n "$NODE" ]] || { echo "--reboot 需 --node" >&2; exit 2; }
  if [[ "$CONFIRM" != "$NODE" ]]; then
    echo "CONFIRM-REQUIRED: reboot $NODE 是高危动作（服务中断~1-2 分钟）。" >&2
    echo "人工确认请传：--confirm-human $NODE" >&2
    exit 3
  fi
  echo "===== $NODE 一次性引导到 $KVER 并 reboot ====="
  ssh_node "$NODE" "set -e
    ENTRY=\$(awk -F\" '/menuentry /{i++} /submenu /{j++} END{}' /dev/null 2>/dev/null; grep -oP \"(?<=menuentry ')[^']+, with Linux ${KVER}\" /boot/grub/grub.cfg | head -1)
    [ -n \"\$ENTRY\" ] || { echo 'ENTRY-NOT-FOUND（update-grub 后重试）' >&2; exit 4; }
    sudo grub-reboot \"\$ENTRY\"
    sudo reboot" || echo "[warn] SSH 断开为预期（reboot）"
  echo "[..] 等待 $NODE 回连…"
  for i in $(seq 1 60); do sleep 10; ssh -o ConnectTimeout=5 "$NODE" true 2>/dev/null && { echo "[ok] $NODE 回连（跑 --verify 复核）"; exit 0; }; done
  echo "TIMEOUT: $NODE 10 分钟未回连——接显示器看 GRUB；回滚=再次 grub-reboot 旧内核项" >&2; exit 4
}

cmd_verify() {
  [[ -n "$NODE" ]] || { echo "--verify 需 --node" >&2; exit 2; }
  echo "===== $NODE 重启后复核 ====="
  ssh_node "$NODE" "set -e
    [ \"\$(uname -r)\" = \"${KVER}\" ] || { echo \"KERNEL-MISMATCH: \$(uname -r) != ${KVER}\" >&2; exit 4; }
    [ \"\$(getconf PAGESIZE)\" = \"65536\" ] || { echo 'PAGESIZE 非 64k' >&2; exit 4; }
    cat /sys/module/cma/parameters/cma 2>/dev/null | grep -q 0 && echo 'cma=0 ok' || echo '[warn] cma 非零'
    show_gids | awk '/RoCE v2/{n++} END{exit !(n>=4)}' || { echo 'GID-HOLE: 四口 RoCEv2 GID 不齐——docs/70 §70.2.1 修复法' >&2; exit 4; }
    echo VERIFY-OK（${KVER}/65536/GID 齐。全部四机过验后再把 GRUB 默认切 64k：sudo grub-set-default 0 && update-grub）"
}

case "$MODE" in
  --check) cmd_check;;
  --install) cmd_install;;
  --reboot) cmd_reboot;;
  --verify) cmd_verify;;
  *) echo "未知模式 $MODE" >&2; exit 2;;
esac
