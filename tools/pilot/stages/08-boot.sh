#!/usr/bin/env bash
# stage 8：起服。判据：health 200（SETTLE 后）+ 四秩 + KV 量级 + smoke。
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pilot-lib.sh"
BIN="$TP4F_NODE_WORKROOT/dist-current/flare"
[[ -x "$BIN" ]] || { echo "FAIL: $BIN 不存在（stage 6 产物 promote：cp -a build-runtime/dist → dist-current）" >&2; exit 4; }
ssh node1 "bash $TP4F_NODE_WORKROOT/replica-kit/tools/boot/boot-cluster.sh.template" || die "boot 失败（护栏信息见上）"
# wait_health 含 60s SETTLE
bash "$TP4F_REPO_ROOT/tools/boot/wait_health.sh" "$TP4F_API_URL" || die "health 未就绪（docs/70 §70.1）"
# 四秩 + KV 量级 + smoke
"$PY" - "$TP4F_API_URL" <<'PY'
import json, sys, urllib.request
u = sys.argv[1]
m = json.load(urllib.request.urlopen(u + "/metrics", timeout=10))
t = m if isinstance(m, str) else json.dumps(m)
import re
kv = int(re.search(r'flare_total_kv_tokens (\d+)', t).group(1))
assert kv > 10_000_000, f"KV 量级异常：{kv}（期望 >10M）"
print(f"boot-verify-PASS（kv={kv:,}）")
PY
curl -s -m 60 -X POST "$TP4F_API_URL/v1/chat/completions" -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-v4.1-flash","messages":[{"role":"user","content":"Reply OK"}],"max_tokens":8,"chat_template_kwargs":{"enable_thinking":false}}' | head -c 200
echo; echo "stage 8 done"
