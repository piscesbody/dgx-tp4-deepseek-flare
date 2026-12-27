#!/usr/bin/env bash
# site.sh — 站点配置加载器（bash 侧）。所有 tools/**.sh 必须 source 本文件。
#
# 语义：
#   1. 读取 $TP4F_SITE（缺省 <repo>/site/site.env）；
#   2. 逐键校验必填项与占位符：出现 CHANGEME / <...> / RFC5737 文档地址即拒绝执行（fail-closed）；
#   3. 导出规范化变量 TP4F_* 供工具消费；派生 API_URL / 双权重（official | moss）前缀缓存 / 加密握手密钥路径 / FABRIC_TARGETS。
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

# RFC 5737 文档地址检测（MGMT_IPS / MASTER_IP / RENDEZVOUS_ADDR / 可选外部 URL）
if printf '%s\n' ${MGMT_IPS} ${MASTER_IP} ${RENDEZVOUS_ADDR:-} ${SPARKDASH_URL:-} ${SPARKTOP_HEALTH_URL:-} | grep -Eq '(^|://)(192\.0\.2|198\.51\.100|203\.0\.113)\.'; then
  fail "管理/rendezvous/外部服务地址仍为 RFC5737 文档地址，请填本站实际地址"
fi

# ---- 规范化导出 ----
export TP4F_NODES="$NODES"
export TP4F_SSH_USER="$SSH_USER"
export TP4F_MGMT_IPS="$MGMT_IPS"
export TP4F_MASTER_IP="$MASTER_IP"
export TP4F_SSH_HOP_ROUTES="${SSH_HOP_ROUTES:-}"
export TP4F_API_PORT="${API_PORT:-8100}"
export TP4F_API_URL="${API_URL:-http://${MASTER_IP}:${API_PORT:-8100}}"
export TP4F_NODE1_HOSTNAME="${NODE1_HOSTNAME:-}"
export TP4F_V2_ROOT="${V2_ROOT:-$NODE_WORKROOT/hyperflare-v2}"

export TP4F_DEPLOY_MODE="${DEPLOY_MODE:-official}"
case "$TP4F_DEPLOY_MODE" in
  official)
    export TP4F_ENABLED_WEIGHTS="official"
    export TP4F_ACTIVE_WEIGHT="${ACTIVE_WEIGHT:-official}"
    [[ "$TP4F_ACTIVE_WEIGHT" == "official" ]] || fail "DEPLOY_MODE=official 不允许 ACTIVE_WEIGHT=$TP4F_ACTIVE_WEIGHT"
    ;;
  moss)
    export TP4F_ENABLED_WEIGHTS="moss"
    export TP4F_ACTIVE_WEIGHT="${ACTIVE_WEIGHT:-moss}"
    [[ "$TP4F_ACTIVE_WEIGHT" == "moss" ]] || fail "DEPLOY_MODE=moss 不允许 ACTIVE_WEIGHT=$TP4F_ACTIVE_WEIGHT"
    ;;
  both)
    export TP4F_ENABLED_WEIGHTS="official moss"
    export TP4F_ACTIVE_WEIGHT="${ACTIVE_WEIGHT:-official}"
    case "$TP4F_ACTIVE_WEIGHT" in
      official|moss) ;;
      *) fail "ACTIVE_WEIGHT 仅支持 official 或 moss，收到：$TP4F_ACTIVE_WEIGHT" ;;
    esac
    ;;
  *)
    fail "DEPLOY_MODE 仅支持 official、moss 或 both，收到：$TP4F_DEPLOY_MODE"
    ;;
esac
export TP4F_OFFICIAL_CORE_NAME="${OFFICIAL_CORE_NAME:-}"
export TP4F_MOSS_CORE_NAME="${MOSS_CORE_NAME:-}"
export TP4F_OFFICIAL_MODEL_DIR="${OFFICIAL_MODEL_DIR:-$CHECKPOINT_DIR}"
if [[ -n "${MOSS_MODEL_DIR:-}" ]]; then
  export TP4F_MOSS_MODEL_DIR="$MOSS_MODEL_DIR"
elif [[ "$TP4F_DEPLOY_MODE" == "moss" ]]; then
  export TP4F_MOSS_MODEL_DIR="$CHECKPOINT_DIR"
else
  export TP4F_MOSS_MODEL_DIR=""
fi
export TP4F_PREFIX_CACHE_OFFICIAL="${PREFIX_CACHE_OFFICIAL:-$TP4F_V2_ROOT/prefix-cache-official}"
export TP4F_PREFIX_CACHE_MOSS="${PREFIX_CACHE_MOSS:-$TP4F_V2_ROOT/prefix-cache-moss}"
if [[ -n "${PREFIX_CACHE_DIR:-}" ]]; then
  export TP4F_PREFIX_CACHE_DIR="$PREFIX_CACHE_DIR"
elif [[ "$TP4F_ACTIVE_WEIGHT" == "moss" ]]; then
  export TP4F_PREFIX_CACHE_DIR="$TP4F_PREFIX_CACHE_MOSS"
else
  export TP4F_PREFIX_CACHE_DIR="$TP4F_PREFIX_CACHE_OFFICIAL"
fi

# v2.7.0 (94820e10) 多机强制加密握手密钥路径（缺省 $TP4F_V2_ROOT/config/rendezvous.key；显式设 none 禁用）
if [[ "${RENDEZVOUS_TOKEN_FILE:-}" == "none" ]]; then
  export TP4F_RENDEZVOUS_TOKEN_FILE=""
elif [[ -n "${RENDEZVOUS_TOKEN_FILE:-}" ]]; then
  export TP4F_RENDEZVOUS_TOKEN_FILE="$RENDEZVOUS_TOKEN_FILE"
else
  export TP4F_RENDEZVOUS_TOKEN_FILE="$TP4F_V2_ROOT/config/rendezvous.key"
fi

export TP4F_PREFIX_CACHE_LIMIT="${PREFIX_CACHE_LIMIT:-100G}"
export TP4F_PREFIX_CACHE_DRAIN="${PREFIX_CACHE_DRAIN:-90s}"
export TP4F_ENGRAM_CACHE_SIZE="${ENGRAM_CACHE_SIZE:-25GiB}"
export TP4F_MEMORY_LIMIT="${MEMORY_LIMIT:--10GiB}"
export TP4F_CORE_NAME="${CORE_NAME:-}"
export TP4F_PUBLISHER_FINGERPRINT="${PUBLISHER_FINGERPRINT:-}"
export TP4F_SPARKDASH_URL="${SPARKDASH_URL:-}"
export TP4F_SPARKTOP_HEALTH_URL="${SPARKTOP_HEALTH_URL:-}"
export TP4F_EVAL_WSL_DISTRO="${EVAL_WSL_DISTRO:-}"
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
