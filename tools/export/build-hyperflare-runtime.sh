#!/usr/bin/env bash
# build-hyperflare-runtime.sh — Hyperflare v2.1.0 三仓拉取、可选过审 PR 合并、补丁应用、Rust 编译与 recipes 环境搭建。
# 用法：在 node1 上执行（停服状态下运行，UMA 红线 MemAvailable >= 30 GiB）。
#   bash tools/export/build-hyperflare-runtime.sh [--skip-sync]
set -euo pipefail

LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

SKIP_SYNC=0
if [[ "${1:-}" == "--skip-sync" ]]; then
  SKIP_SYNC=1
fi

# ---- UMA 内存门（服务在线禁止构建）----
AVAIL_KIB=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
if [[ "$AVAIL_KIB" -lt $((KV_MEM_GATE_GIB * 1024 * 1024)) ]]; then
  echo "BUILD-REFUSED: MemAvailable $((AVAIL_KIB/1024/1024)) GiB < ${KV_MEM_GATE_GIB} GiB（请先停服释放 UMA 内存）" >&2
  exit 2
fi

V2="$TP4F_V2_ROOT"
mkdir -p "$V2/src" "$V2/bin" "$V2/config" "$V2/cores" "$V2/logs" "$V2/scripts" "$TP4F_PREFIX_CACHE_DIR"

clone_pin_and_prs() {
  local url="$1" dir="$2" sha="$3" prs="${4:-}"
  if [[ ! -d "$dir/.git" ]]; then
    git clone "$url" "$dir"
  fi
  (
    cd "$dir"
    git fetch --no-tags origin || true
    git checkout --detach "$sha"
    if [[ -n "$prs" ]]; then
      git config user.name  "${GIT_AUTHOR_NAME:-tp4-builder}"
      git config user.email "${GIT_AUTHOR_EMAIL:-tp4-builder@local}"
      for pr in $prs; do
        echo "  [pr] merging #$pr into $(basename "$dir")"
        git fetch --no-tags origin "pull/${pr}/head"
        git merge --no-edit -m "v2.1.0: merge PR #${pr}" FETCH_HEAD
      done
    fi
  )
}

echo "== 1/4 拉取并固定三仓 SHA（及已验证过审 PR）=="
clone_pin_and_prs "$UPSTREAM_RUNTIME_URL"    "$V2/src/runtime"    "$UPSTREAM_RUNTIME_SHA"    "${UPSTREAM_RUNTIME_PRS:-}"
clone_pin_and_prs "$UPSTREAM_FLASHINFER_URL" "$V2/src/flashinfer" "$UPSTREAM_FLASHINFER_SHA" "${UPSTREAM_FLASHINFER_PRS:-}"
clone_pin_and_prs "$UPSTREAM_RECIPES_URL"    "$V2/src/recipes"    "$UPSTREAM_RECIPES_SHA"    "${UPSTREAM_RECIPES_PRS:-}"

echo "== 2/4 对 hyperflare-inference 应用 patches/v2.1/*.patch（recipes / flashinfer 零补丁）=="
(
  cd "$V2/src/runtime"
  for p in \
    "$TP4F_REPO_ROOT/patches/v2.1/01-engram-io-depth-and-coop.patch" \
    "$TP4F_REPO_ROOT/patches/v2.1/02-tool-choice-named.patch" \
    "$TP4F_REPO_ROOT/patches/v2.1/03-dsml-tool-args-dedup.patch"; do
    [[ -f "$p" ]] || { echo "BUILD-REFUSED: 缺少补丁文件 $p" >&2; exit 2; }
    if git apply --reverse --check "$p" 2>/dev/null; then
      echo "  [skip] 已应用: $(basename "$p")"
    else
      git apply --check "$p"
      git apply "$p"
      echo "  [ok] 已应用: $(basename "$p")"
    fi
  done
  git diff --stat
)

echo "== 3/4 编译 flare 运行时（cargo release --locked --jobs 2）=="
(
  cd "$V2/src/runtime"
  cargo build --release --locked --jobs 2 -p flare-cli
  cp -f target/release/flare "$V2/bin/flare"
  chmod 755 "$V2/bin/flare"
)
FLARE_SHA="$(sha256sum "$V2/bin/flare" | awk '{print $1}')"
echo "self-built flare SHA256=$FLARE_SHA"

echo "== 4/4 初始化 hyperflare-recipes Python 环境（上游已移除 uv.lock，改用 pyproject.toml）=="
(
  cd "$V2/src/recipes"
  uv sync --extra test || uv sync
)

# 生成默认 config.toml（若尚未存在）
if [[ ! -f "$V2/config/config.toml" ]]; then
  cat > "$V2/config/config.toml" <<EOF
# Hyperflare v2.1.0 本地站点配置（由 build-hyperflare-runtime.sh 初始化）
[paths]
hub_cache = "$TP4F_CHECKPOINT_DIR"
core_cache = "$V2/cores"
kernel_cache = "$V2/kernels"
export_staging = "$V2/staging"

[server]
advertise = false
EOF
  echo "已生成默认 $V2/config/config.toml（首次导出会自动生成 development-publisher.json，请同步到四节点）"
fi

# 同步到 peer 节点（node2..node4）
if [[ "$SKIP_SYNC" -eq 0 ]]; then
  read -r -a NODE_ARR <<< "$TP4F_NODES"
  for idx in 1 2 3; do
    h="${NODE_ARR[$idx]:-}"
    [[ -n "$h" ]] || continue
    echo "== 同步二进制与导出环境到 peer: $h =="
    ssh "$h" "mkdir -p '$V2/bin' '$V2/config' '$V2/cores' '$V2/logs' '$V2/scripts' '$TP4F_PREFIX_CACHE_DIR'"
    rsync -a "$V2/bin/flare" "$h:$V2/bin/flare"
    rsync -a "$V2/config/" "$h:$V2/config/"
    rsync -a --exclude=.git "$V2/src/recipes/" "$h:$V2/src/recipes/"
    rsync -a --exclude=.git "$V2/src/flashinfer/" "$h:$V2/src/flashinfer/"
  done
fi

echo "build-hyperflare-runtime 完成（flare SHA256=${FLARE_SHA}）"
