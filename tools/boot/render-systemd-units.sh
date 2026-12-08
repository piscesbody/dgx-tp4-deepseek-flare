#!/usr/bin/env bash
# render-systemd-units.sh — 为四节点生成并安装 Hyperflare v2.0.0 systemd user units。
# 用法：
#   bash tools/boot/render-systemd-units.sh --install    # 渲染并安装到四节点 ~/.config/systemd/user/
#   bash tools/boot/render-systemd-units.sh --dry-run 0  # 仅在标准输出打印 rank 0 的 unit 内容
set -euo pipefail

LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

MODE="${1:---install}"
DRY_RANK="${2:-0}"

V2="$TP4F_V2_ROOT"
CORE_NAME="${TP4F_CORE_NAME:-$PACKAGE_NAME}"
CORE_ENTRY="$V2/cores/models/$CORE_MODEL_SLUG/$CORE_NAME/model.safetensors"
FLARE_BIN="$V2/bin/flare"
MEMGUARD_DST="$V2/scripts/prod_memguard.sh"

render_service() {
  local rank="$1"
  local extra_entry=""
  local extra_rank0=""
  local extra_trust=""

  if [[ "$rank" -eq 0 ]]; then
    extra_entry=" $CORE_ENTRY"
    extra_rank0=" --transfer-streams $TRANSFER_STREAMS --host 0.0.0.0 --port $TP4F_API_PORT --served-model-name $MODEL_NAME --no-advertise"
  fi
  if [[ -n "$TP4F_PUBLISHER_FINGERPRINT" ]]; then
    extra_trust=" --publisher-keys $V2/config/development-publisher.json --trust-store $V2/config/trust.toml --dangerously-accept-publisher local-development --dangerously-approve-key $TP4F_PUBLISHER_FINGERPRINT"
  fi

  cat <<EOF
[Unit]
Description=Hyperflare TP4 DeepSeek-V4.1-Flash-1017 (rank ${rank})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Restart=no
TimeoutStopSec=120
MemorySwapMax=0
LimitCORE=0
Environment=B12X_ROCE_GID_INDEX=${TP4F_ROCE_GID_INDEX}
Environment=FLARE_ENGRAM_IO_DEPTH=${FLARE_ENGRAM_IO_DEPTH}
Environment=FLARE_ENGRAM_IO_WAIT_MIN=${FLARE_ENGRAM_IO_WAIT_MIN}
Environment=FLARE_ENGRAM_IO_COOP=${FLARE_ENGRAM_IO_COOP}
Environment=FLARE_ENGRAM_PRIORITY_GATE=${FLARE_ENGRAM_PRIORITY_GATE}
Environment=FLARE_ENGRAM_WARM_BATCH=${FLARE_ENGRAM_WARM_BATCH}
Environment=FLARE_ENGRAM_WARM_LANES=${FLARE_ENGRAM_WARM_LANES}
StandardOutput=append:${V2}/logs/hyperflare-tp4-rank${rank}.log
StandardError=inherit
ExecStart=${FLARE_BIN} --config ${V2}/config/config.toml run${extra_entry} --rank ${rank} --rendezvous ${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT} --roce-ring --roce-proxy --gpus 0 --core-cache ${V2}/cores --memory-limit=${TP4F_MEMORY_LIMIT} --max-concurrency 32 --mtp-draft-tokens ${MTP_DRAFT_TOKENS} --mtp-adaptive-verification --mtp-adaptive-verification-alpha ${MTP_ADAPTIVE_ALPHA} --embedding-table-storage disk --embedding-table-workers ${ENGRAM_WORKERS} --embedding-table-resident-scales --embedding-table-cache-size ${TP4F_ENGRAM_CACHE_SIZE}${extra_trust} --prefix-cache-disk ${TP4F_PREFIX_CACHE_DIR} --prefix-cache-disk-limit ${TP4F_PREFIX_CACHE_LIMIT} --prefix-cache-memory ${PREFIX_CACHE_MEMORY} --lossless-kv-compression off --prefix-cache-drain-on-shutdown=${TP4F_PREFIX_CACHE_DRAIN}${extra_rank0}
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
  echo "===== hyperflare-tp4.service (rank $DRY_RANK) ====="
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
  echo "== 安装 systemd user units 到 rank $rank ($host) =="
  ssh "$host" "umask 077 && mkdir -p -m 700 '$V2/logs' '$V2/scripts' '$TP4F_PREFIX_CACHE_DIR' ~/.config/systemd/user"
  ssh "$host" "cat > '$MEMGUARD_DST' && chmod 700 '$MEMGUARD_DST'" < "$TP4F_REPO_ROOT/tools/boot/prod_memguard.sh"
  render_service "$rank" | ssh "$host" "cat > ~/.config/systemd/user/hyperflare-tp4.service && chmod 644 ~/.config/systemd/user/hyperflare-tp4.service"
  render_guard "$rank"   | ssh "$host" "cat > ~/.config/systemd/user/hyperflare-tp4-memguard.service && chmod 644 ~/.config/systemd/user/hyperflare-tp4-memguard.service"
  ssh "$host" "systemctl --user daemon-reload && systemctl --user reset-failed hyperflare-tp4.service hyperflare-tp4-memguard.service 2>/dev/null || true"
done

echo "systemd user units 安装完成（四机 Restart=no + MemGuard soft=4GiB / hard=2.5GiB）"
