#!/usr/bin/env bash
# stage 6：Hyperflare v2.7.0 三仓源码（runtime #1503/#1233/#1292/#1504/#1203; flashinfer #745/#746/#794; recipes #743/#756）+ Rust flare 构建 + recipes uv sync + 0600 加密握手密钥。
# 产物 SHA 写入本集群状态（自建锚）。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"

bash "$TP4F_REPO_ROOT/tools/export/build-hyperflare-runtime.sh"

SHA=$(sha256sum "$TP4F_V2_ROOT/bin/flare" | awk '{print $1}')
state_set_key selfBuiltRuntimeSHA256 "$SHA"
echo "self-built Hyperflare v2.7 runtime SHA=$SHA"
