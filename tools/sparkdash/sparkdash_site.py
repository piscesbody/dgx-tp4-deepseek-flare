"""sparkDash 只读站点校验与采样/指标采集。不切换、不改缓存、不触发 Eval。

来源：dgx-spark-ops/bench/sparkdash_site.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：
  1. 目标节点、端口、sparkDash 地址、SSH 账户与远程路径全部由 tools/lib/site.py(site/site.env) 动态注入；
  2. 支持 Linux 与 Windows 跨平台单写入者检查与 SSH 连接计数探针；
  3. 保留完整指标对账（请求闭合、7 项 clamp、Engram 行命中与盘读等待、GPU KV >= 3M、Host KV == 0）。
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.boot import hyperflare_ctl as ctl  # noqa: E402
from tools.eval_v2 import guard  # noqa: E402
from tools.eval_v2.common import MODEL, now, require  # noqa: E402
from tools.eval_v2.site_adapter import (  # noqa: E402
    SSH_OPTS,
    build_runtime_state,
    load_recipe,
    load_site,
    remote_exec,
    ssh_binary,
)

SOURCES = ("runtime", "flashinfer", "recipes")
SPECIAL = {"host_kv_pages", "swapped_requests", "device_kv_pages_demoted_total",
           "device_kv_pages_promoted_total", "prefill_tokens_total", "generated_tokens_total",
           "cache_reused_tokens_total", "http_inflight_requests"}
ENGRAM = ("row_cache_hits", "row_cache_misses", "disk_wait_nanoseconds",
          "disk_reads", "disk_bytes", "prefetch_errors")


def site_endpoints(cfg: dict | None = None) -> dict:
    """从 site/site.env 或环境变量解析目标推理节点与 sparkDash 面板地址。"""
    cfg = cfg or load_site()
    dash_url = os.environ.get("SPARKDASH_URL") or cfg.get("sparkdash_url") or ""
    dash_host = dash_port = None
    if dash_url:
        p = urlparse(dash_url)
        require(p.scheme == "http" and p.hostname and p.port, "SPARKDASH_URL 必须为 http://<host>:<port>")
        dash_host, dash_port = p.hostname, p.port
    return {
        "target": cfg["master_ip"],
        "port": cfg["api_port"],
        "base_url": cfg["api_url"],
        "model": MODEL,
        "dash_host": dash_host,
        "dash_port": dash_port,
        "cfg": cfg,
    }


def direct(path: str, *, target: str, port: int) -> bytes:
    c = http.client.HTTPConnection(target, port, timeout=8)
    try:
        c.request("GET", path)
        r = c.getresponse()
        require(r.status == 200, f"{path} HTTP {r.status}")
        return r.read()
    finally:
        c.close()


def sampling(ep: dict) -> dict:
    """读取在线公开 /v1/models 契约并解析请求温度 0 对应的有效温度。"""
    model, = json.loads(direct("/v1/models", target=ep["target"], port=ep["port"]))["data"]
    require(model["id"] == MODEL, "非目标模型")
    public = model["flare"]
    keys = sorted(k.removeprefix("clamp_") for k in guard.CLAMPS)
    defaults = {k: public["sampling_defaults"][k] for k in keys}
    ranges = {k: public["sampling_ranges"][k] for k in keys}
    for key in keys:
        bounds = ranges[key]
        require(type(defaults[key]) in (int, float) and
                (bounds is None or (set(bounds) == {"min", "max"} and
                                    bounds["min"] <= defaults[key] <= bounds["max"])),
                "采样参数声明异常")
    bounds = ranges["temperature"]
    effective = defaults["temperature"] if bounds is None else min(bounds["max"], max(0, bounds["min"]))
    return dict(at=now(), source=ep["base_url"] + "/v1/models", model=MODEL, defaults=defaults,
                ranges=ranges, prefillChunkSize=public["prefill_chunk_size"],
                maxConcurrency=public["max_concurrency"], decodeRequestedTemperature=0,
                decodeEffectiveTemperature=effective)


def metrics(ep: dict) -> dict[str, int]:
    raw = direct("/metrics", target=ep["target"], port=ep["port"])
    m = guard.parse_metrics(raw)
    for line in raw.decode().splitlines():
        if not line.startswith("flare_"):
            continue
        key, value = line[6:].split(maxsplit=1)
        if key in SPECIAL or key.startswith(("engram_", "http_requests_total{", "requests_finished_total{")):
            require(key not in m and re.fullmatch(r"\d+", value), "重复或异常的指标")
            m[key] = int(value)
    needed = SPECIAL | {"device_kv_pages", "kv_page_tokens", 'http_requests_total{api="chat"}'}
    needed.update(f"engram_{k}_total" for k in ENGRAM)
    require(needed <= m.keys(), "缺少 KV、请求或 Engram 计数")
    return m


def idle(m: dict) -> None:
    require(m["active_requests"] == m["pending_requests"] == m["http_inflight_requests"] == 0,
            "请求未排空")
    require(m["device_kv_pages"] * m["kv_page_tokens"] >= 3_000_000, "GPU KV 不足 3,000,000")
    require(m["host_kv_pages"] == m["swapped_requests"] == 0, "Host KV 或换出非零")


# Read only socket metadata on API port. Never read traffic or emit client addresses.
PEER_SAMPLE = """
import json, select, socket, sys
pi = socket.inet_aton(sys.argv[1])[::-1].hex().upper()
port_hex = f":{int(sys.argv[2]):04X}"
before, samples, peak, other, persistent = set(), 0, 0, 0, 0
def sample():
    peers = set()
    for path in ('/proc/net/tcp', '/proc/net/tcp6'):
        with open(path) as f:
            next(f)
            for line in f:
                cols = line.split()
                if cols[3] == '01' and cols[1].endswith(port_hex):
                    peers.add(cols[2])
    return peers
print('ready', flush=True)
while True:
    peers = sample()
    diff = {p for p in peers if not p.split(':')[0].endswith(pi)}
    samples += 1
    peak = max(peak, len(peers)-len(diff))
    other += bool(diff)
    persistent += bool(before & diff)
    before = diff
    if select.select([sys.stdin], [], [], .25)[0]:
        break
print(json.dumps(dict(samples=samples, maxPiConnections=peak, otherSamples=other,
                      consecutiveOtherSamples=persistent)))
"""


@contextmanager
def peer_observer(ep: dict, dashboard_host: str):
    cfg = ep["cfg"]
    command = shlex.join(["python3", "-I", "-B", "-c", PEER_SAMPLE, dashboard_host, str(ep["port"])])
    report = {}
    target = f"{cfg['ssh_user']}@{cfg['master_ip']}"
    with subprocess.Popen([ssh_binary(), *SSH_OPTS, target, command],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        require(proc.stdout.readline().strip() == b"ready", "连接计数探针未启动")
        try:
            yield report
        finally:
            output, _ = proc.communicate(input=b"\n", timeout=12)
            require(proc.returncode == 0, "连接计数失败")
            report.update(json.loads(output))


def writer_check(ep: dict) -> None:
    guard.local_guard(ep["target"])


def runtime(ep: dict, weight: str, rows: list[dict]) -> tuple[dict, dict]:
    """核对控制器启动参数哈希与三仓 git HEAD，仅对外公开性能相关开关白名单。"""
    cfg = ep["cfg"]
    recipe = load_recipe()
    spec = ctl.resolve_weight(cfg, recipe, weight)
    params = {}
    for rank, row in enumerate(rows):
        argv = ctl.build_flare_args(cfg, spec, rank)
        sha = hashlib.sha256(("\0".join(argv) + "\0").encode()).hexdigest()
        require(sha == row["argvHash"], f"rank {rank} 启动参数偏离控制器")
        if rank == 0:
            for idx, arg in enumerate(argv):
                opt, _, value = arg.partition("=")
                if opt in ("--roce-ring", "--roce-proxy", "--prestaged", "--mtp-adaptive-verification",
                           "--embedding-table-resident-scales", "--no-advertise"):
                    params[opt] = True
                elif opt == "--rendezvous-token-file":
                    # 仅记录是否启用加密握手，不暴露站点私有密钥路径
                    params["--rendezvous-token-file"] = "<configured>"
                elif opt in ("--gpus", "--memory-limit", "--max-concurrency", "--mtp-draft-tokens",
                             "--embedding-table-storage", "--embedding-table-workers", "--embedding-table-cache-size",
                             "--prefix-cache-disk", "--prefix-cache-disk-limit", "--prefix-cache-memory",
                             "--lossless-kv-compression", "--prefix-cache-drain-on-shutdown", "--transfer-streams",
                             "--host", "--port", "--served-model-name"):
                    params[opt] = value or argv[idx + 1]
    base = shlex.quote(cfg["v2_root"])
    cmd = f'set -e; for src in runtime flashinfer recipes; do git -C {base}/src/"$src" rev-parse HEAD; done'
    heads = dict(zip(SOURCES, remote_exec(cfg, 0, cmd).stdout.decode().splitlines(), strict=True))
    require(heads["runtime"] == rows[0]["runtimeHead"] and
            all(re.fullmatch("[0-9a-f]{40}", v) for v in heads.values()), "源码 HEAD 不符")
    return params, heads


def snapshot(ep: dict, weight: str = "official") -> dict:
    writer_check(ep)
    cfg = ep["cfg"]
    state = build_runtime_state(cfg)
    meta = guard.metadata(state, weight, ep["base_url"])
    del meta["sampling"]
    rows = guard.nodes(cfg)
    guard.validate_nodes(rows, meta, api_port=ep["port"])
    params, heads = runtime(ep, weight, rows)
    core = state["activeDeployment"]["cores"][weight]
    direct("/health", target=ep["target"], port=ep["port"])
    require([row["id"] for row in json.loads(direct("/v1/models", target=ep["target"], port=ep["port"]))["data"]] == [MODEL],
            "模型 ID 不唯一或不符")
    m = metrics(ep)
    idle(m)
    meta.update(heads=heads, launchOptions=params,
                serviceProfile={"engram": params.get("--embedding-table-storage", "disk")},
                revision=core["revision"],
                gpuKvTokens=m["device_kv_pages"] * m["kv_page_tokens"],
                hostKvTokens=m["host_kv_pages"] * m["kv_page_tokens"])
    return dict(at=now(), health=200, localConflicts=0, metadata=meta, nodes=rows, metrics=m)


def health(before: dict, after: dict, *, switched: bool = False) -> dict:
    a, b = before["nodes"], after["nodes"]
    if not switched:
        require(before["metadata"] == after["metadata"], "测量期间服务身份或容量变化")
    doc = dict(verdict="PASS", failures=[], warnings=[])
    guard.health_delta(doc, a, b)
    if switched:
        for x, y in zip(a, b, strict=True):
            require(x["boot"] == y["boot"] and x["host"] == y["host"] and
                    x["runtimeHead"] == y["runtimeHead"] and x["logInode"] == y["logInode"]
                    and x["logBytes"] <= y["logBytes"], "回切时宿主、源码或日志变化")
        for row in doc["healthDelta"]:
            require(not any(row[k] for k in guard.HEALTH if k != "compact_fail")
                    and row["compact_fail"] >= 0 and not any(row["faults"].values())
                    and min(row["lanes"].values()) >= 0, "回切期间硬错或计数回退")
    else:
        require(not doc["failures"], "；".join(doc["failures"]))
    return dict(healthDelta=doc["healthDelta"], warnings=doc["warnings"])


def changes(a: dict, b: dict) -> dict:
    idle(a)
    idle(b)
    require(a.keys() == b.keys(), "指标集合变化")
    d = {k: b[k] - v for k, v in a.items()}
    for k, v in d.items():
        if k.startswith("clamp_") or k.endswith("_total") or "_total{" in k or k == "uptime_seconds":
            require(v >= 0, "计数器回退")
    require(not any(d[k] for k in ("requests_cancelled_total", "requests_failed_total",
                                   "device_kv_pages_demoted_total", "device_kv_pages_promoted_total",
                                   "engram_prefetch_errors_total")), "请求、KV 或 Engram 异常")
    require(d["requests_admitted_total"] == d["requests_completed_total"], "请求数未闭合")
    hits, misses = (d["engram_row_cache_" + k + "_total"] for k in ("hits", "misses"))
    return dict(delta=d, hitRate=hits / (hits + misses) if hits + misses else None,
                diskWaitMs=d["engram_disk_wait_nanoseconds_total"] / 1e6)
