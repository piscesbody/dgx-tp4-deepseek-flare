#!/usr/bin/env bash
# render-systemd-units.sh — 为四节点生成并安装 Hyperflare v2.7.0 单端口双权重 systemd user units。
# 适配：
#   - 上游 94820e10：多机强制加密握手 --rendezvous-token-file（四机一致 0600 常规非软链文件）
#   - 上游 #1147：--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales --embedding-table-workers 8
#   - 上游 #1233 + #1503：多机盘缓满容批量淘汰限流修复（2G 7.60x 换血压测 PASS），双权重统一安心启用 100G 盘缓
#   - 双权重隔离：Official 与 MOSS 共享 :8100 与 deepseek-v4.1-flash，各自独占 prefix-cache-{official,moss}
#   - 支持 --prestaged（逐秩加载已预分发并验签的本地入口）
#
# 用法：
#   bash tools/boot/render-systemd-units.sh --install [--weight official|moss] [--prestaged]
#   bash tools/boot/render-systemd-units.sh --dry-run [rank] [--weight official|moss] [--prestaged]
set -euo pipefail

LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

MODE="--install"
DRY_RANK="0"
WEIGHT="$TP4F_ACTIVE_WEIGHT"
PRESTAGED=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --install) MODE="--install"; shift ;;
    --dry-run)
      MODE="--dry-run"
      shift
      if [[ $# -gt 0 && "$1" =~ ^[0-3]$ ]]; then
        DRY_RANK="$1"; shift
      fi
      ;;
    --weight) WEIGHT="${2:?--weight requires official|moss}"; shift 2 ;;
    --prestaged) PRESTAGED=1; shift ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done

case " $TP4F_ENABLED_WEIGHTS " in
  *" $WEIGHT "*) ;;
  *)
    echo "RENDER-REFUSED: 权重 '$WEIGHT' 未在当前 DEPLOY_MODE=$TP4F_DEPLOY_MODE 中启用（允许：$TP4F_ENABLED_WEIGHTS）" >&2
    exit 2
    ;;
esac

V2="$TP4F_V2_ROOT"
case "$WEIGHT" in
  official)
    SLUG="$CORE_MODEL_SLUG"
    CORE_NAME="${TP4F_OFFICIAL_CORE_NAME:-${TP4F_CORE_NAME:-$PACKAGE_NAME}}"
    PREFIX_DIR="$TP4F_PREFIX_CACHE_OFFICIAL"
    ;;
  moss)
    SLUG="$MOSS_MODEL_SLUG"
    CORE_NAME="${TP4F_MOSS_CORE_NAME:-${TP4F_CORE_NAME:-$MOSS_PACKAGE_NAME}}"
    PREFIX_DIR="$TP4F_PREFIX_CACHE_MOSS"
    ;;
  *)
    echo "RENDER-REFUSED: 不支持的权重 '$WEIGHT'（仅支持 official|moss）" >&2
    exit 2
    ;;
esac

CORE_ENTRY="$V2/cores/models/$SLUG/$CORE_NAME/model.safetensors"
FLARE_BIN="$V2/bin/flare"
MEMGUARD_DST="$V2/scripts/prod_memguard.sh"

render_service() {
  local rank="$1"
  local extra_entry=""
  local extra_rank0=""
  local extra_trust=""
  local extra_rv_token=""

  if [[ "$PRESTAGED" -eq 1 ]]; then
    extra_entry=" ${CORE_ENTRY} --prestaged"
  elif [[ "$rank" -eq 0 ]]; then
    extra_entry=" ${CORE_ENTRY}"
  fi
  if [[ "$rank" -eq 0 ]]; then
    extra_rank0=" --transfer-streams ${TRANSFER_STREAMS} --host 0.0.0.0 --port ${TP4F_API_PORT} --served-model-name ${MODEL_NAME} --no-advertise"
  fi
  if [[ -n "$TP4F_PUBLISHER_FINGERPRINT" ]]; then
    extra_trust=" --publisher-keys ${V2}/config/development-publisher.json --trust-store ${V2}/config/trust.toml --dangerously-accept-publisher local-development --dangerously-approve-key ${TP4F_PUBLISHER_FINGERPRINT}"
  fi
  if [[ -n "${TP4F_RENDEZVOUS_TOKEN_FILE:-}" ]]; then
    extra_rv_token=" --rendezvous-token-file ${TP4F_RENDEZVOUS_TOKEN_FILE}"
  fi

  cat <<EOF
[Unit]
Description=Hyperflare v2.7 TP4 DeepSeek-V4.1-Flash-1214 [${WEIGHT}:${CORE_NAME}] (rank ${rank})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Restart=no
TimeoutStopSec=120
MemorySwapMax=0
LimitCORE=0
Environment=B12X_ROCE_GID_INDEX=${TP4F_ROCE_GID_INDEX}
StandardOutput=append:${V2}/logs/hyperflare-tp4-rank${rank}.log
StandardError=inherit
ExecStart=${FLARE_BIN} --config ${V2}/config/config.toml run${extra_entry} --rank ${rank} --rendezvous ${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT} --roce-ring --roce-proxy --gpus 0 --core-cache ${V2}/cores --memory-limit=${TP4F_MEMORY_LIMIT} --max-concurrency 32 --mtp-draft-tokens ${MTP_DRAFT_TOKENS} --mtp-adaptive-verification --embedding-table-storage ${ENGRAM_STORAGE:-disk} --embedding-table-workers ${ENGRAM_WORKERS} --embedding-table-resident-scales --embedding-table-cache-size ${TP4F_ENGRAM_CACHE_SIZE}${extra_trust} --prefix-cache-disk ${PREFIX_DIR} --prefix-cache-disk-limit ${TP4F_PREFIX_CACHE_LIMIT} --prefix-cache-memory ${PREFIX_CACHE_MEMORY} --lossless-kv-compression off --prefix-cache-drain-on-shutdown=${TP4F_PREFIX_CACHE_DRAIN}${extra_rv_token}${extra_rank0}
EOF
}

render_guard() {
  local rank="$1"
  cat <<EOF
[Unit]
Description=Hyperflare TP4 UMA MemGuard (rank ${rank})
BindsTo=hyperflare-tp4.service
After=hyperflare-tp4.service
PartOf=hyperflare-tp4.service

[Service]
Type=simple
MemoryMax=64M
Restart=on-failure
RestartSec=2
StandardOutput=append:${V2}/logs/hyperflare-tp4-memguard-rank${rank}.log
StandardError=inherit
ExecStart=/bin/bash ${MEMGUARD_DST} hyperflare-tp4 ${MEMGUARD_SOFT_KIB} ${MEMGUARD_HARD_KIB}
EOF
}

if [[ "$MODE" == "--dry-run" ]]; then
  echo "===== hyperflare-tp4.service (weight=$WEIGHT, rank $DRY_RANK) ====="
  render_service "$DRY_RANK"
  echo "===== hyperflare-tp4-memguard.service (rank $DRY_RANK) ====="
  render_guard "$DRY_RANK"
  exit 0
fi

read -r -a NODE_ARR <<< "$TP4F_NODES"
if [[ "${#NODE_ARR[@]}" -ne 4 ]]; then
  echo "RENDER-REFUSED: NODES 必须包含 4 个节点，当前=${#NODE_ARR[@]}" >&2
  exit 2
fi

for rank in 0 1 2 3; do
  host="${NODE_ARR[$rank]}"
  echo "== 安装 systemd user units 到 rank $rank ($host) [weight=$WEIGHT] =="
  ssh "$host" "umask 077 && mkdir -p -m 700 '$V2/logs' '$V2/scripts' '$PREFIX_DIR' ~/.config/systemd/user"
  ssh "$host" "cat > '$MEMGUARD_DST' && chmod 700 '$MEMGUARD_DST'" < "$TP4F_REPO_ROOT/tools/boot/prod_memguard.sh"
  render_service "$rank" | ssh "$host" "cat > ~/.config/systemd/user/hyperflare-tp4.service && chmod 644 ~/.config/systemd/user/hyperflare-tp4.service"
  render_guard "$rank"   | ssh "$host" "cat > ~/.config/systemd/user/hyperflare-tp4-memguard.service && chmod 644 ~/.config/systemd/user/hyperflare-tp4-memguard.service"
  ssh "$host" "systemctl --user daemon-reload && systemctl --user reset-failed hyperflare-tp4.service hyperflare-tp4-memguard.service 2>/dev/null || true"
done

echo "systemd user units 安装完成（v2.7.0 weight=${WEIGHT} Restart=no + 加密握手 + MemGuard soft=4GiB / hard=2.5GiB）"
