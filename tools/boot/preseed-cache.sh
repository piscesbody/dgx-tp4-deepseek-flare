#!/usr/bin/env bash
# preseed-cache.sh — 起服缓存硬链预置（sending 185→0、起服 16min→50s 的源集群实证件）。
# 机制（PEER-DIST-PROBE §二/§四）：起服分发的缓存目录名完全可预测——
#   <deployment id>-<model.safetensors 字节数>
# 提前对四机做 cp -alT 硬链预置，让 orbit 分发阶段全部命中本地。
# 坑（源集群实录）：①dirname $0 相对路径在隔离 boot 下失效——本脚本用绝对路径；
#   ②health 200≠全组就绪（SETTLE 由 wait_health.sh 负责）。
# 用法（node1）：preseed-cache.sh   # 四机同路径布局下逐机执行亦可
# 退出码：0=预置完成；2=前置错误。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../lib/site.sh"

PKG="$TP4F_NODE_WORKROOT/package-current"
[[ -f "$PKG/model.safetensors" ]] || { echo "REFUSED: 先跑 promote-pkg.sh（$PKG/model.safetensors 不存在）" >&2; exit 2; }

BYTES=$(stat -c %s "$PKG/model.safetensors")
# deployment id 从包内 deployments 目录名取（源集群布局：deployments/<id>.json）
DEPLOY_ID=$(ls "$PKG/deployments" 2>/dev/null | head -1 | sed 's/\..*//')
[[ -n "$DEPLOY_ID" ]] || { echo "REFUSED: 包内 deployments/ 无 deployment 条目" >&2; exit 2; }

CACHE_NAME="${DEPLOY_ID}-${BYTES}"
echo "[info] 预测缓存目录名：$CACHE_NAME（字节数=$BYTES）"

for HOST in ${TP4F_NODES}; do
  CACHE_BASE="$HOME/.cache/flare/packages/cache"
  TARGET="$CACHE_BASE/$CACHE_NAME"
  if ssh "$HOST" "[ -d '$TARGET' ]"; then
    echo "[ok] $HOST 已有 $CACHE_NAME（跳过）"
    continue
  fi
  echo "[..] $HOST 预置 $CACHE_NAME"
  ssh "$HOST" "mkdir -p '$CACHE_BASE' && cp -alT '$PKG' '$TARGET'" \
    || echo "[warn] $HOST 预置失败（跨机硬链不可用？可退化为 rsync -a --link-dest；起服将走全量分发=慢但可用）"
done
echo "[done] preseed 完成；后续起服的分发阶段应全部本地命中"
