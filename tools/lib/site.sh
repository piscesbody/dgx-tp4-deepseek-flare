#!/usr/bin/env bash
# site.sh — 站点配置加载器（bash 侧）。所有 tools/**.sh 必须 source 本文件。
#
# 语义：
#   1. 读取 $TP4F_SITE（缺省 <repo>/site/site.env）；
#   2. 逐键校验必填项与占位符：出现 CHANGEME / <...> / RFC5737 文档地址即拒绝执行（fail-closed）；
#   3. 导出规范化变量 TP4F_* 供工具消费；派生 API_URL / FABRIC_TARGETS。
# 退出码：0=加载成功；2=配置缺失或占位符未替换。

set -euo pipefail

TP4F_REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export TP4F_REPO_ROOT

TP4F_SITE="${TP4F_SITE:-$TP4F_REPO_ROOT/site/site.env}"

fail() { echo "[site.sh] 错误：$*" >&2; exit 2; }

[[ -f "$TP4F_SITE" ]] || fail "未找到站点配置 $TP4F_SITE（先 cp site/site.env.example site/site.env 并填写）"

# Windows 编辑器常见坑：CRLF 行尾会让 source 报 $'\r': command not found——先剥离再 source
if grep -q $'\r' "$TP4F_SITE" 2>/dev/null; then
  TP4F_SITE_CLEAN="$(mktemp)"
  tr -d '\r' < "$TP4F_SITE" > "$TP4F_SITE_CLEAN"
  # shellcheck source=/dev/null
  source "$TP4F_SITE_CLEAN"
  rm -f "$TP4F_SITE_CLEAN"
else
  # shellcheck source=/dev/null
  source "$TP4F_SITE"
fi

# ---- 必填键与占位符检测 ----
_required="NODES SSH_USER MGMT_IPS MASTER_IP CHECKPOINT_DIR NODE_WORKROOT GSM8K_DATA"
for k in $_required; do
  v="${!k:-}"
  [[ -n "$v" ]] || fail "必填键 $k 未设置（$TP4F_SITE）"
  case "$v" in
    *CHANGEME*|*"<"*">"*|*example.com*) fail "键 $k 仍是占位符：$v";;
  esac
done

# RFC 5737 文档地址检测（MGMT_IPS / MASTER_IP / RENDEZVOUS_ADDR）
if printf '%s\n' ${MGMT_IPS} ${MASTER_IP} ${RENDEZVOUS_ADDR:-} | grep -Eq '^(192\.0\.2|198\.51\.100|203\.0\.113)\.'; then
  fail "管理/rendezvous 地址仍为 RFC5737 文档地址，请填本站实际地址"
fi

# ---- 规范化导出 ----
export TP4F_NODES="$NODES"
export TP4F_SSH_USER="$SSH_USER"
export TP4F_MGMT_IPS="$MGMT_IPS"
export TP4F_MASTER_IP="$MASTER_IP"
export TP4F_API_PORT="${API_PORT:-8100}"
export TP4F_API_URL="${API_URL:-http://${MASTER_IP}:${API_PORT:-8100}}"
export TP4F_NODE1_HOSTNAME="${NODE1_HOSTNAME:-}"
export TP4F_V2_ROOT="${V2_ROOT:-$NODE_WORKROOT/hyperflare-v2}"
export TP4F_PREFIX_CACHE_DIR="${PREFIX_CACHE_DIR:-$TP4F_V2_ROOT/prefix-cache}"
export TP4F_PREFIX_CACHE_LIMIT="${PREFIX_CACHE_LIMIT:-100G}"
export TP4F_PREFIX_CACHE_DRAIN="${PREFIX_CACHE_DRAIN:-90s}"
export TP4F_ENGRAM_CACHE_SIZE="${ENGRAM_CACHE_SIZE:-22GiB}"
export TP4F_MEMORY_LIMIT="${MEMORY_LIMIT:--10GiB}"
export TP4F_CORE_NAME="${CORE_NAME:-}"
export TP4F_PUBLISHER_FINGERPRINT="${PUBLISHER_FINGERPRINT:-}"
export TP4F_FABRIC_NET_BASE="${FABRIC_NET_BASE:-10.100}"
export TP4F_FABRIC_IFACES="${FABRIC_IFACES:-enp1s0f0np0,enp1s0f1np1}"
export TP4F_FABRIC_MTU="${FABRIC_MTU:-9000}"
export TP4F_ROCE_GID_INDEX="${ROCE_GID_INDEX:-3}"
export TP4F_RENDEZVOUS_ADDR="${RENDEZVOUS_ADDR:-10.100.4.1}"
export TP4F_RENDEZVOUS_PORT="${RENDEZVOUS_PORT:-29800}"
export TP4F_EXPORT_RENDEZVOUS_PORT="${EXPORT_RENDEZVOUS_PORT:-29630}"
export TP4F_ORBIT_CLUSTER="${ORBIT_CLUSTER:-tp4}"
export TP4F_CHECKPOINT_DIR="$CHECKPOINT_DIR"
export TP4F_NODE_WORKROOT="$NODE_WORKROOT"
export TP4F_GSM8K_DATA="$GSM8K_DATA"
export TP4F_GOLDEN_DIR="${GOLDEN_DIR:-$NODE_WORKROOT/runs/golden}"

# FABRIC_TARGETS：环网邻接（链路 i：node_i ↔ node_{i+1}，链路 4：node4 ↔ node1）
i=1
TP4F_FABRIC_LINKS=""
while [[ $i -le 4 ]]; do
  TP4F_FABRIC_LINKS+="${TP4F_FABRIC_NET_BASE}.${i}.0/24 "
  i=$((i+1))
done
export TP4F_FABRIC_LINKS
