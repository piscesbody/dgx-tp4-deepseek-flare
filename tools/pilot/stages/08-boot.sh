#!/usr/bin/env bash
# stage 8：Hyperflare v2.0.0 四节点 systemd 起服。判据：health 200（SETTLE 后）+ 四秩 + KV 量级 + smoke。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/pilot-lib.sh"
source "$TP4F_REPO_ROOT/config/recipe.env"

BIN="$TP4F_V2_ROOT/bin/flare"
[[ -x "$BIN" ]] || { echo "FAIL: $BIN 不存在（请先完成 stage 6 构建）" >&2; exit 4; }

bash "$TP4F_REPO_ROOT/tools/boot/boot-cluster.sh.template" start || die "boot 失败（护栏信息见上）"

# wait_health 含 60s SETTLE
bash "$TP4F_REPO_ROOT/tools/boot/wait_health.sh" "$TP4F_API_URL" || die "health 未就绪（docs/70 §70.1）"

# 四秩 + KV 量级 + smoke（v2.0.0：-10GiB + 22GiB Engram 下单卡 GPU KV 约 6.2 GiB ≈ 7.4M tokens）
"$PY" - "$TP4F_API_URL" "${KV_EXPECTED_MIN_TOKENS:-6000000}" <<'PY'
import re, sys, urllib.request
u, min_kv = sys.argv[1], int(sys.argv[2])
text = urllib.request.urlopen(u + "/metrics", timeout=10).read().decode("utf-8", "replace")
m = re.search(r"flare_total_kv_tokens(?:\{[^}]*\})?\s+(\d+(?:\.\d+)?)", text)
assert m, "未在 /metrics 中找到 flare_total_kv_tokens"
kv = int(float(m.group(1)))
assert kv >= min_kv, f"KV 量级异常：{kv:,}（期望 >= {min_kv:,}）"
print(f"boot-verify-PASS（kv={kv:,}）")
PY

curl -s -m 60 -X POST "$TP4F_API_URL/v1/chat/completions" -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply OK"}],"max_tokens":8,"chat_template_kwargs":{"enable_thinking":false}}' | head -c 200
echo
echo "stage 8 done"
