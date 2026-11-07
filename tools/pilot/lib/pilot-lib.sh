#!/usr/bin/env bash
# pilot-lib.sh — pilot 编排器共享库。
# 职责：状态机（deploy/state.json）、SSH 封装、人工确认门、远端长任务执行器、日志。
# 状态 schema：{"stage":N,"status":"pending|running|passed|failed|blocked",
#              "stages":{"0":{"status":..,"attempts":N,"at":..,"evidence":..},...},
#              "selfBuiltRuntimeSHA256":..,"selfBuiltPackageSHA256":..}
set -euo pipefail

# Python 解释器探测：优先 python3，退化 python（Windows 下 python3 可能是 Store stub）
PY=python3
python3 -c "import json" >/dev/null 2>&1 || PY=python

PILOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export TP4F_REPO_ROOT="$(cd "$PILOT_DIR/../.." && pwd)"
STATE_FILE="$TP4F_REPO_ROOT/deploy/state.json"
PILOT_LOG="$TP4F_REPO_ROOT/deploy/pilot.log"

STAGE_DEFS=(
  "0:site-config:低"
  "1:preflight:低"
  "2:fabric:中"
  "3:kernel64k:高"
  "4:firmware:高(可选)"
  "5:toolchain:低"
  "6:build:低"
  "7:export:低"
  "8:boot:中"
  "9:gates:低"
  "10:soak:低(可选)"
)

state_init() {
  mkdir -p "$TP4F_REPO_ROOT/deploy"
  if [[ ! -f "$STATE_FILE" ]]; then
    local TMPDEFS; TMPDEFS="$(mktemp)"
    printf '%s\n' "${STAGE_DEFS[@]}" > "$TMPDEFS"
    STAGE_DEFS_FILE="$TMPDEFS" STATE_OUT="$STATE_FILE" "$PY" <<'PY'
import json, os, datetime
defs = open(os.environ['STAGE_DEFS_FILE'], encoding='utf-8').read().splitlines()
st = {"stage": 0, "status": "pending", "stages": {}, "updatedAt": datetime.datetime.now().isoformat(timespec='seconds')}
for d in defs:
    n, name, danger = d.split(':')
    st["stages"][n] = {"name": name, "danger": danger, "status": "pending", "attempts": 0, "at": "", "evidence": ""}
json.dump(st, open(os.environ['STATE_OUT'], 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
PY
    rm -f "$TMPDEFS"
  fi
}

state_get() { STATE_F="$STATE_FILE" "$PY" -c "import json,os;print(json.load(open(os.environ['STATE_F'],encoding='utf-8'))$1)"; }
state_set_stage() {  # state_set_stage <N> <status> [evidence]
  STATE_F="$STATE_FILE" STAGE_N="$1" STAGE_S="$2" STAGE_EV="${3:-}" "$PY" <<'PY'
import json, os, datetime
sf, n, status, ev = os.environ['STATE_F'], os.environ['STAGE_N'], os.environ['STAGE_S'], os.environ['STAGE_EV']
st = json.load(open(sf, encoding='utf-8'))
st['stages'][n].update(status=status, at=datetime.datetime.now().isoformat(timespec='seconds'), evidence=ev or st['stages'][n].get('evidence',''))
if status == 'failed': st['stages'][n]['attempts'] += 1
if status == 'passed': st['stage'] = int(n) + 1; st['status'] = 'pending'
else: st['status'] = status
st['updatedAt'] = datetime.datetime.now().isoformat(timespec='seconds')
json.dump(st, open(sf, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
PY
}
state_set_key() {  # state_set_key <key> <value>
  STATE_F="$STATE_FILE" K="$1" V="$2" "$PY" -c "import json,os; sf=os.environ['STATE_F']; st=json.load(open(sf,encoding='utf-8')); st[os.environ['K']]=os.environ['V']; json.dump(st,open(sf,'w',encoding='utf-8'),ensure_ascii=False,indent=2)"
}

log() { echo "[$(date '+%F %T')] $*" | tee -a "$PILOT_LOG" >&2; }

# 人工确认门：exit 3 = AI 必须停下来问人
confirm_human() {  # confirm_human <what> <token-should-be>
  local WHAT="$1" TOKEN="$2" GOT="${CONFIRM_HUMAN:-}"
  if [[ "$GOT" != "$TOKEN" ]]; then
    log "CONFIRM-REQUIRED: $WHAT（高危）。请人类确认后带 CONFIRM_HUMAN=$TOKEN 重试"
    exit 3
  fi
}

# 远端长任务执行器（SIGHUP 连坐防护——源集群臂B导出崩于此）
remote_bg() {  # remote_bg <node> <logfile> <command...>
  local NODE="$1" LOGF="$2"; shift 2
  ssh "$NODE" "setsid nohup $* > '$LOGF' 2>&1 < /dev/null & echo started pid=\$!"
}

die() { log "FAIL: $*"; exit 4; }
