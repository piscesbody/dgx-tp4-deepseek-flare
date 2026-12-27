#!/usr/bin/env bash
# build-hyperflare-runtime.sh — Hyperflare v2.7.0 三仓拉取、固定 PR 抢跑（零业务改动）、Rust 编译与 recipes 环境搭建。
# 用法：在 node1 上执行（停服状态下运行，UMA 红线 MemAvailable >= 30 GiB）。
#   bash tools/export/build-hyperflare-runtime.sh [--skip-sync] [--skip-tests]
set -euo pipefail

LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../lib" && pwd)"
source "$LIB/site.sh"
# shellcheck source=../../config/recipe.env
source "$TP4F_REPO_ROOT/config/recipe.env"

SKIP_SYNC=0
SKIP_TESTS=0
for arg in "$@"; do
  case "$arg" in
    --skip-sync)  SKIP_SYNC=1 ;;
    --skip-tests) SKIP_TESTS=1 ;;
    *) echo "用法: $0 [--skip-sync] [--skip-tests]" >&2; exit 2 ;;
  esac
done

# ---- UMA 内存门（服务在线禁止构建）----
AVAIL_KIB=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
if [[ "$AVAIL_KIB" -lt $((KV_MEM_GATE_GIB * 1024 * 1024)) ]]; then
  echo "BUILD-REFUSED: MemAvailable $((AVAIL_KIB/1024/1024)) GiB < ${KV_MEM_GATE_GIB} GiB（请先停服释放 UMA 内存）" >&2
  exit 2
fi

V2="$TP4F_V2_ROOT"
mkdir -p "$V2/src" "$V2/bin" "$V2/config" "$V2/cores" "$V2/logs" "$V2/scripts" \
         "$TP4F_PREFIX_CACHE_OFFICIAL" "$TP4F_PREFIX_CACHE_MOSS"

clone_pin_and_prs() {
  local url="$1" dir="$2" sha="$3" prs="${4:-}" pr_commits="${5:-}"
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
      read -r -a pr_arr <<< "$prs"
      read -r -a commit_arr <<< "$pr_commits"
      for i in "${!pr_arr[@]}"; do
        pr="${pr_arr[$i]}"
        pinned="${commit_arr[$i]:-}"
        echo "  [pr] fetching #$pr into $(basename "$dir")"
        git fetch --no-tags origin "pull/${pr}/head"
        local target="${pinned:-FETCH_HEAD}"
        if [[ -n "$pinned" ]]; then
          if ! git cat-file -e "${pinned}^{commit}" 2>/dev/null; then
            echo "BUILD-REFUSED: PR #$pr 期望提交 $pinned 不在拉取历史中（上游 head 可能已漂移，请人工审阅后再更新）" >&2
            exit 2
          fi
        fi
        if git cherry-pick --no-edit "$target" 2>/dev/null; then
          continue
        fi
        # 处理 v2.7.0 唯一已知邻接冲突：runtime PR #1233 叠加在 #1503 之上时 selene/src/composite.rs 有 2 处邻接行
        if [[ "$(basename "$dir")" == "runtime" && "$pr" == "1233" ]]; then
          local unmerged
          unmerged="$(git diff --name-only --diff-filter=U)"
          if [[ "$unmerged" == "selene/src/composite.rs" ]]; then
            local union_patch="$TP4F_REPO_ROOT/patches/v2.7/01-selene-composite-pr1233-on-pr1503.patch"
            [[ -f "$union_patch" ]] || { echo "BUILD-REFUSED: 缺少合并参考补丁 $union_patch" >&2; exit 2; }
            echo "  [pr] resolving known 2-hunk adjacent union on selene/src/composite.rs via $(basename "$union_patch")"
            git checkout --ours -- selene/src/composite.rs
            git apply "$union_patch"
            git add selene/src/composite.rs
            git cherry-pick --continue --no-edit
            continue
          fi
        fi
        git cherry-pick --abort 2>/dev/null || true
        git merge --no-edit -m "v2.7.0: merge PR #${pr} (${target:0:12})" "$target"
      done
    fi
  )
}

echo "== 1/4 拉取并固定三仓 SHA 与 v2.7.0 PR 栈（runtime #1503/#1233/#1292/#1504/#1203; flashinfer #745/#746/#794; recipes #743/#756）=="
clone_pin_and_prs "$UPSTREAM_RUNTIME_URL"    "$V2/src/runtime"    "$UPSTREAM_RUNTIME_SHA"    "${UPSTREAM_RUNTIME_PRS:-}"    "${UPSTREAM_RUNTIME_PR_COMMITS:-}"
clone_pin_and_prs "$UPSTREAM_FLASHINFER_URL" "$V2/src/flashinfer" "$UPSTREAM_FLASHINFER_SHA" "${UPSTREAM_FLASHINFER_PRS:-}" "${UPSTREAM_FLASHINFER_PR_COMMITS:-}"
clone_pin_and_prs "$UPSTREAM_RECIPES_URL"    "$V2/src/recipes"    "$UPSTREAM_RECIPES_SHA"    "${UPSTREAM_RECIPES_PRS:-}"    "${UPSTREAM_RECIPES_PR_COMMITS:-}"

echo "== 2/4 编译 flare 运行时（cargo release --locked --jobs 2，0 行站点业务魔改）并可选运行单测 =="
(
  cd "$V2/src/runtime"
  if [[ "$SKIP_TESTS" -eq 0 ]]; then
    cargo test --locked --release --manifest-path selene/Cargo.toml --features test-support -- --test-threads=4
    cargo test --locked --release --manifest-path helios/Cargo.toml --features server --lib -- frontend::
  fi
  cargo build --release --locked --jobs 2 -p flare-cli
  cp -f target/release/flare "$V2/bin/flare"
  chmod 755 "$V2/bin/flare"
)
FLARE_SHA="$(sha256sum "$V2/bin/flare" | awk '{print $1}')"
echo "self-built flare SHA256=$FLARE_SHA"

echo "== 3/4 初始化 hyperflare-recipes Python 环境（pyproject.toml + 本地 flashinfer 含 #745/#746/#794）=="
(
  cd "$V2/src/recipes"
  uv sync --extra test || uv sync
  uv pip install --no-build-isolation --no-deps -e "$V2/src/flashinfer"
)

# 生成默认 config.toml（若尚未存在）
if [[ ! -f "$V2/config/config.toml" ]]; then
  cat > "$V2/config/config.toml" <<EOF
# Hyperflare v2.7.0 本地站点配置（由 build-hyperflare-runtime.sh 初始化）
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

# 生成默认多机加密握手密钥（94820e10 强制要求：四机一致 0600 常规非软链文件，长度 >= 32 B）
if [[ -n "${TP4F_RENDEZVOUS_TOKEN_FILE:-}" && ! -f "$TP4F_RENDEZVOUS_TOKEN_FILE" ]]; then
  umask 077
  mkdir -p "$(dirname "$TP4F_RENDEZVOUS_TOKEN_FILE")"
  openssl rand -hex 32 > "$TP4F_RENDEZVOUS_TOKEN_FILE"
  chmod 600 "$TP4F_RENDEZVOUS_TOKEN_FILE"
  echo "已生成 0600 多机加密握手密钥：$TP4F_RENDEZVOUS_TOKEN_FILE（严禁提交至仓库）"
fi

echo "== 4/4 同步二进制、配置与导出环境到 peer 节点（node2..node4）=="
if [[ "$SKIP_SYNC" -eq 0 ]]; then
  read -r -a NODE_ARR <<< "$TP4F_NODES"
  for idx in 1 2 3; do
    h="${NODE_ARR[$idx]:-}"
    [[ -n "$h" ]] || continue
    echo "== 同步到 peer: $h =="
    ssh "$h" "umask 077 && mkdir -p '$V2/bin' '$V2/config' '$V2/cores' '$V2/logs' '$V2/scripts' '$TP4F_PREFIX_CACHE_OFFICIAL' '$TP4F_PREFIX_CACHE_MOSS'"
    rsync -a "$V2/bin/flare" "$h:$V2/bin/flare"
    rsync -a "$V2/config/" "$h:$V2/config/"
    if [[ -n "${TP4F_RENDEZVOUS_TOKEN_FILE:-}" && -f "$TP4F_RENDEZVOUS_TOKEN_FILE" ]]; then
      ssh "$h" "chmod 600 '$TP4F_RENDEZVOUS_TOKEN_FILE'"
    fi
    rsync -a --exclude=.git "$V2/src/recipes/" "$h:$V2/src/recipes/"
    rsync -a --exclude=.git "$V2/src/flashinfer/" "$h:$V2/src/flashinfer/"
  done
fi

echo "build-hyperflare-runtime 完成（v2.7.0 flare SHA256=${FLARE_SHA}）"
