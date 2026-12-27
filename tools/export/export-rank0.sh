#!/usr/bin/env bash
# export-rank0.sh — Hyperflare v2.7.0 模型导出 rank0（node1 发起端）。
# 特性：canonical LCM MXFP4 + 16K prefill 分块 + 80 张投机图 + 闭环 ring_rsag_allreduce=True + flashinfer#745/#794 + recipes#743/#756 + 四前置护栏。
# 支持三模式（DEPLOY_MODE=official|moss|both）：
#   bash tools/export/export-rank0.sh [--weight official|moss] [--model-source <path_or_repo>] [extra export args...]
# 用法：先在 node2..node4 启动 export-join.sh 1/2/3，再在 node1 执行本脚本。
set -euo pipefail
umask 077

LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

V2="$TP4F_V2_ROOT"
RECIPES_DIR="$V2/src/recipes"
CONFIG_TOML="$V2/config/config.toml"
RUNNER="$TP4F_REPO_ROOT/tools/export/export_runner.py"

WEIGHT="$TP4F_ACTIVE_WEIGHT"
MODEL_SOURCE=""
EXTRA_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --weight) WEIGHT="${2:?--weight requires official|moss}"; shift 2 ;;
    --model-source) MODEL_SOURCE="${2:?--model-source requires path or repo_id}"; shift 2 ;;
    *) EXTRA_ARGS+=("$1"); shift ;;
  esac
done

case " $TP4F_ENABLED_WEIGHTS " in
  *" $WEIGHT "*) ;;
  *) echo "EXPORT-REFUSED: 权重 '$WEIGHT' 未在当前 DEPLOY_MODE=$TP4F_DEPLOY_MODE 中启用（允许：$TP4F_ENABLED_WEIGHTS）" >&2; exit 2 ;;
esac

if [[ -z "$MODEL_SOURCE" ]]; then
  case "$WEIGHT" in
    official)
      MODEL_SOURCE="$MODEL_REPO_ID"
      ;;
    moss)
      if [[ -n "$TP4F_MOSS_MODEL_DIR" ]]; then
        MODEL_SOURCE="$TP4F_MOSS_MODEL_DIR"
      else
        MODEL_SOURCE="$MOSS_REPO_ID"
      fi
      ;;
  esac
fi

echo "== Hyperflare v2.7.0 rank0 导出：mode=$TP4F_DEPLOY_MODE weight=$WEIGHT source=$MODEL_SOURCE =="

[[ -d "$RECIPES_DIR/.venv" ]] || { echo "EXPORT-REFUSED: 未找到 $RECIPES_DIR/.venv（先运行 build-hyperflare-runtime.sh）" >&2; exit 2; }
[[ -f "$CONFIG_TOML" ]] || { echo "EXPORT-REFUSED: 未找到 $CONFIG_TOML" >&2; exit 2; }

# ---- 前置四断言（历史坑→护栏；任一失败拒绝导出）----
# A1 内存门：UMA 下 OOM=整机断电级（docs/70 §70.5.3）
AVAIL_KIB=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
[[ "$AVAIL_KIB" -ge $((KV_MEM_GATE_GIB * 1024 * 1024)) ]] || {
  echo "EXPORT-REFUSED: MemAvailable $((AVAIL_KIB/1024/1024)) GiB < ${KV_MEM_GATE_GIB} GiB（先停旧组/查占用）" >&2
  exit 2
}
# A2 磁盘门：canonical LCM 核心导出与临时缓存预留 >= 600G
AVAIL_G=$(df --output=avail -BG "$TP4F_NODE_WORKROOT" | tail -1 | tr -dc '0-9')
[[ "$AVAIL_G" -ge 600 ]] || {
  echo "EXPORT-REFUSED: NODE_WORKROOT 可用 ${AVAIL_G}G < 600G（清理旧核心指引见 docs/40）" >&2
  exit 2
}
# A3 僵尸 rank 占卡：任一 GPU 已用 >10MiB 即拒（须先整组停净）
GPU_USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | sort -rn | head -1)
[[ "${GPU_USED:-0}" -le 10 ]] || {
  echo "EXPORT-REFUSED: GPU 已用 ${GPU_USED}MiB（疑似僵尸 rank/残留进程；请整组停净后重试）" >&2
  exit 2
}
# A4 服务不在线：health 200 说明现役组在跑，导出必须先停服
if curl -s -o /dev/null -m 3 "$TP4F_API_URL/health"; then
  echo "EXPORT-REFUSED: $TP4F_API_URL/health 有响应——服务在线时禁止导出" >&2
  exit 2
fi

export PATH="$V2/bin:$RECIPES_DIR/.venv/bin:/usr/local/cuda/bin:$PATH"
export TMPDIR="${TMPDIR:-/var/tmp/hyperflare-export}"
mkdir -p -m 700 "$TMPDIR"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export GLOO_SOCKET_IFNAME="$TP4F_FABRIC_IFACES"
export B12X_ROCE_GID_INDEX="$TP4F_ROCE_GID_INDEX"
export OMP_NUM_THREADS=2
export OPENBLAS_NUM_THREADS=2
export PYTHONMALLOC=malloc_debug
export HF_SITE_RING_RSAG_ALLREDUCE="${EXPORT_RING_RSAG_ALLREDUCE:-1}"
unset HF_SITE_RING_FP32_REDUCE || true

cd "$RECIPES_DIR"
# shellcheck disable=SC2086
exec "$RECIPES_DIR/.venv/bin/python" -B "$RUNNER" export \
  --config "$CONFIG_TOML" \
  "$MODEL_SOURCE" \
  --rendezvous "${TP4F_RENDEZVOUS_ADDR}:${TP4F_EXPORT_RENDEZVOUS_PORT}" \
  $EXPORT_FLAGS "${EXTRA_ARGS[@]}"
