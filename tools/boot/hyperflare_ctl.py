#!/usr/bin/env python3
"""Hyperflare v2.7 TP4 单端口双权重生命周期与切换控制器（:8100, deepseek-v4.1-flash）。

—— dgx-tp4 复刻仓脱敏改造说明 ——
源文件：dgx-spark-ops/control/hyperflare_prod.py @ a77afb4 (v2.7.0)
改造范围：
  1. 彻底移除源集群私有 IP、主机名、账户名、绝对路径与 STATE.json 强耦合；
  2. 一律通过 tools/lib/site.py 加载 site/site.env + config/recipe.env + 可选 deploy/state.json；
  3. 保留完整 v2.7 控制面逻辑：主秩先排空停服、--stage-only --tensor-parallel 4 预分发、
     逐秩 --prestaged 验签加载、94820e10 多机强制加密握手（四机一致 0600 非软链密钥文件）、
     两阶段空闲 UMA 整理、#1147 disk 25GiB 适配、#1233+#1503 满容盘缓安全淘汰契约、
     双权重（official / moss）各自独占 100G NVMe 前缀缓存与切流后 T=1.0 冒烟验收。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import sys
import time
import urllib.request

def _load_site_lib():
    mod = sys.modules.get("tp4f_site")
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location("tp4f_site", Path(__file__).resolve().parents[1] / "lib" / "site.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["tp4f_site"] = mod
    spec.loader.exec_module(mod)
    return mod

_site = _load_site_lib()
WEIGHTS = _site.PRODUCTION_WEIGHTS
four_ranks = _site.four_ranks
load_recipe = _site.load_recipe
load_site = _site.load_site
remote_exec = _site.remote_exec
repo_root = _site.repo_root

SERVICE_UNIT = "hyperflare-tp4.service"
GUARD_UNIT = "hyperflare-tp4-memguard.service"
CORE_FOLDERS = {
    "official": "deepseek-ai_2FDeepSeek-V4.1-Flash-1214",
    "moss": "moss-1214",
}

IDLE_SCRIPT = r"""
set -euo pipefail
hostname
s1=$(systemctl --user is-active hyperflare-tp4.service 2>/dev/null || true); echo "${s1:-inactive}"
s2=$(systemctl --user is-active hyperflare-tp4-memguard.service 2>/dev/null || true); echo "${s2:-inactive}"
nvidia-smi --query-compute-apps=pid --format=csv,noheader | awk '/^[0-9]+$/ {n++} END{print n+0}'
ss -H -ltn '( sport = :__API_PORT__ or sport = :__RDV_PORT__ or sport = :__EXP_PORT__ )' | wc -l
awk '/^MemAvailable:/ {printf "%.2f\n", $2 / 1048576}' /proc/meminfo
rdma res show qp | awk '/[vV][lL][lL][mM]|flare/ {n++} END{print n+0}'
"""


def _load_deploy_state() -> dict:
    p = repo_root() / "deploy" / "state.json"
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def resolve_weight(cfg: dict, recipe: dict, weight: str) -> dict:
    if weight not in WEIGHTS:
        raise ValueError(f"Unsupported weight '{weight}'; choose from {WEIGHTS}")
    enabled = cfg.get("enabled_weights") or WEIGHTS
    if weight not in enabled:
        raise ValueError(
            f"权重 '{weight}' 未在当前 DEPLOY_MODE={cfg.get('deploy_mode', 'official')} 中启用（允许：{enabled}）"
        )
    deploy_state = _load_deploy_state()
    weight_state = (deploy_state.get("weights") or {}).get(weight) or {}
    base = cfg["v2_root"]
    prefix_dir = cfg["prefix_cache_by_weight"][weight]
    if weight == "official":
        core_id = weight_state.get("coreId") or cfg["official_core_name"] or cfg["core_name"] or recipe["PACKAGE_NAME"]
        folder = recipe.get("CORE_MODEL_SLUG", CORE_FOLDERS["official"])
    else:
        core_id = weight_state.get("coreId") or cfg["moss_core_name"] or cfg["core_name"] or recipe["MOSS_PACKAGE_NAME"]
        folder = recipe.get("MOSS_MODEL_SLUG", CORE_FOLDERS["moss"])

    directory = PurePosixPath(base, "cores/models", folder)
    entry = weight_state.get("entryPath") or str(directory / core_id / "model.safetensors")
    rank_paths = weight_state.get("rankEntryPaths")
    if rank_paths is not None:
        if not (isinstance(rank_paths, list) and len(rank_paths) == 4 and rank_paths[0] == entry):
            raise ValueError("deploy/state.json 中预分发入口清单 rankEntryPaths 不完整或与主秩不符")
        for raw in rank_paths:
            path = PurePosixPath(raw)
            if path.parent.parent != directory or str(path) != raw or path.name != "model.safetensors":
                raise ValueError(f"预分发入口不属于目标权重目录：{raw}")

    cache_size = cfg["engram_cache_size"] or recipe.get("ENGRAM_CACHE_SIZE", "25GiB")
    if not re.fullmatch(r"\d+GiB", str(cache_size)):
        raise ValueError(f"Engram 缓存容量配置非法：{cache_size}")

    rv_token = cfg.get("rendezvous_token_file", "")
    if rv_token:
        p_rv = PurePosixPath(rv_token)
        if not p_rv.is_absolute() or str(p_rv) != rv_token:
            raise ValueError(f"多机加密握手密钥路径必须为规范绝对路径：{rv_token}")

    return {
        "weight": weight,
        "coreId": core_id,
        "entryPath": entry,
        "rankEntryPaths": rank_paths,
        "entrySha256": weight_state.get("entrySha256", ""),
        "publisherFingerprint": cfg["publisher_fingerprint"] or deploy_state.get("publisherFingerprint", ""),
        "flareBinarySha256": deploy_state.get("selfBuiltRuntimeSHA256", ""),
        "prefixDir": prefix_dir,
        "rendezvousTokenFile": rv_token,
        "engramStorage": recipe.get("ENGRAM_STORAGE", "disk"),
        "engramCacheSize": cache_size,
        "engramWorkers": str(recipe.get("ENGRAM_WORKERS", "8")),
        "model": recipe.get("MODEL_NAME", "deepseek-v4.1-flash"),
    }


def build_flare_args(cfg: dict, spec: dict, rank: int, *, host: str = "0.0.0.0", stage_only: bool = False) -> list[str]:
    base = cfg["v2_root"]
    args = [
        f"{base}/bin/flare",
        "--config", f"{base}/config/config.toml",
        "run",
    ]
    if not stage_only and spec.get("rankEntryPaths"):
        args.extend([spec["rankEntryPaths"][rank], "--prestaged"])
    elif rank == 0:
        args.append(spec["entryPath"])

    args += [
        "--rank", str(rank),
        "--rendezvous", f"{cfg['rendezvous_addr']}:{cfg['rendezvous_port']}",
        "--roce-ring",
        "--roce-proxy",
        "--gpus", "0",
        "--core-cache", f"{base}/cores",
        f"--memory-limit={cfg['memory_limit']}",
        "--max-concurrency", "32",
        "--mtp-draft-tokens", "7",
        "--mtp-adaptive-verification",
        "--embedding-table-storage", spec["engramStorage"],
        "--embedding-table-workers", spec["engramWorkers"],
        "--embedding-table-resident-scales",
        "--embedding-table-cache-size", spec["engramCacheSize"],
    ]
    if spec.get("publisherFingerprint"):
        args += [
            "--publisher-keys", f"{base}/config/development-publisher.json",
            "--trust-store", f"{base}/config/trust.toml",
            "--dangerously-accept-publisher", "local-development",
            "--dangerously-approve-key", spec["publisherFingerprint"],
        ]
    args += [
        "--prefix-cache-disk", spec["prefixDir"],
        "--prefix-cache-disk-limit", cfg["prefix_cache_limit"],
        "--prefix-cache-memory", "0",
        "--lossless-kv-compression", "off",
        f"--prefix-cache-drain-on-shutdown={cfg['prefix_cache_drain']}",
    ]
    if not stage_only and spec.get("rendezvousTokenFile"):
        args.extend(["--rendezvous-token-file", spec["rendezvousTokenFile"]])
    if rank == 0:
        args += [
            "--transfer-streams", "8",
            "--host", host,
            "--port", str(cfg["api_port"]),
            "--served-model-name", spec["model"],
            "--no-advertise",
        ]
    if stage_only:
        args += ["--stage-only", "--tensor-parallel", "4"]
    return args


def verify_rendezvous_key(cfg: dict, spec: dict) -> None:
    """核验四机多机加密握手密钥（94820e10）：存在、常规非软链、0600、>=32B 且四机 SHA256 一致。"""
    rv_key = spec.get("rendezvousTokenFile")
    if not rv_key:
        return
    qrv = shlex.quote(rv_key)
    script = f"""
set -euo pipefail
test -f {qrv} && test ! -L {qrv} || exit 1
test "$(realpath -e {qrv})" = {qrv}
test "$(stat -c %a {qrv})" = "600"
test "$(stat -c %s {qrv})" -ge 32
sha256sum {qrv} | cut -c1-64
"""
    hashes = four_ranks(
        lambda r: remote_exec(cfg, r, "bash -s", script.encode("utf-8"), timeout=25).stdout.decode("utf-8", "replace").strip()
    )
    if len(set(hashes)) != 1 or not re.fullmatch(r"[0-9a-f]{64}", hashes[0] or ""):
        raise ValueError("四机多机加密握手密钥内容不一致或权限校验失败（须四机一致 0600 非软链 >=32B）")


def get_api(cfg: dict, route: str, isolated: bool = False) -> tuple[int, bytes]:
    if isolated:
        url = f"http://127.0.0.1:{cfg['api_port']}{route}"
        reply = remote_exec(
            cfg,
            0,
            shlex.join(["curl", "-fsS", "--max-time", "10", "-w", "\n%{http_code}", url]),
            timeout=20,
        )
        payload, status = reply.stdout.rsplit(b"\n", 1)
        return int(status), payload
    with urllib.request.urlopen(cfg["api_url"] + route, timeout=10) as response:
        return response.status, response.read()


def check_idle(cfg: dict, min_mem_gib: float = 110.0, wait_seconds: int = 0) -> list[dict]:
    script = (
        IDLE_SCRIPT
        .replace("__API_PORT__", str(cfg["api_port"]))
        .replace("__RDV_PORT__", str(cfg["rendezvous_port"]))
        .replace("__EXP_PORT__", str(cfg["export_rendezvous_port"]))
    )
    deadline = time.monotonic() + max(0, wait_seconds)
    while True:
        try:
            def one(rank: int) -> dict:
                lines = remote_exec(cfg, rank, "bash -s", script.encode("utf-8"), timeout=25).stdout.decode().splitlines()
                host, svc, guard, gpu, ports, mem, qp = lines
                row = {
                    "rank": rank,
                    "host": host,
                    "service": svc,
                    "memguard": guard,
                    "gpu_procs": int(gpu),
                    "ports": int(ports),
                    "mem_avail_gib": float(mem),
                    "rdma_qps": int(qp),
                }
                if svc not in ("inactive", "failed", "dead") or guard not in ("inactive", "failed", "dead"):
                    raise RuntimeError(f"rank {rank} 服务尚未停净：{row}")
                if row["gpu_procs"] or row["ports"] or row["rdma_qps"]:
                    raise RuntimeError(f"rank {rank} 存在残留 GPU/端口/QP：{row}")
                if row["mem_avail_gib"] < min_mem_gib:
                    raise RuntimeError(f"rank {rank} MemAvailable {row['mem_avail_gib']:.2f} < {min_mem_gib} GiB")
                return row

            rows = four_ranks(one)
            break
        except Exception:
            if time.monotonic() >= deadline:
                raise
            time.sleep(3)
    for r in rows:
        print(
            f"  rank {r['rank']} ({r['host']}): idle svc={r['service']} GPU/port/QP=0 "
            f"MemAvailable={r['mem_avail_gib']:.2f}GiB",
            flush=True,
        )
    return rows


def prestart_uma_defrag(cfg: dict) -> None:
    sh = r"""
set -euo pipefail
sync
if sudo -n true 2>/dev/null; then
    echo 3 | sudo -n tee /proc/sys/vm/drop_caches >/dev/null
    echo 1 | sudo -n tee /proc/sys/vm/compact_memory >/dev/null
fi
awk '/^(MemFree|MemAvailable|Cached):/ {printf "%s=%.1fGiB ", $1, $2/1048576}' /proc/meminfo
echo ""
"""
    print("Running 4-node UMA drop_caches + compact_memory...", flush=True)
    for rank, line in four_ranks(
        lambda r: (r, remote_exec(cfg, r, "bash -s", sh.encode("utf-8"), timeout=30).stdout.decode("utf-8", "replace").strip())
    ):
        print(f"  rank {rank} ({cfg['nodes'][rank]}): {line}", flush=True)


def render_service_unit(cfg: dict, spec: dict, rank: int, *, isolated: bool = False) -> str:
    host = "127.0.0.1" if isolated else "0.0.0.0"
    exec_start = shlex.join(build_flare_args(cfg, spec, rank, host=host, stage_only=False))
    base = cfg["v2_root"]
    return f"""[Unit]
Description=Hyperflare v2.7 TP4 DeepSeek-V4.1-Flash-1214 [{spec['weight']}:{spec['coreId']}] (rank {rank})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Restart=no
TimeoutStopSec=120
MemorySwapMax=0
LimitCORE=0
Environment=B12X_ROCE_GID_INDEX={cfg['roce_gid_index']}
StandardOutput=append:{base}/logs/hyperflare-tp4-rank{rank}.log
StandardError=inherit
ExecStart={exec_start}
"""


def render_guard_unit(cfg: dict, recipe: dict, rank: int) -> str:
    base = cfg["v2_root"]
    soft = recipe.get("MEMGUARD_SOFT_KIB", "4194304")
    hard = recipe.get("MEMGUARD_HARD_KIB", "2621440")
    return f"""[Unit]
Description=Hyperflare TP4 UMA MemGuard (rank {rank})
BindsTo={SERVICE_UNIT}
After={SERVICE_UNIT}
PartOf={SERVICE_UNIT}

[Service]
Type=simple
MemoryMax=64M
Restart=on-failure
RestartSec=2
StandardOutput=append:{base}/logs/hyperflare-tp4-memguard-rank{rank}.log
StandardError=inherit
ExecStart=/bin/bash {base}/scripts/prod_memguard.sh hyperflare-tp4 {soft} {hard}
"""


def cmd_install(cfg: dict, recipe: dict, weight: str, isolated: bool = False) -> None:
    spec = resolve_weight(cfg, recipe, weight)
    verify_rendezvous_key(cfg, spec)
    guard_sh = (repo_root() / "tools" / "boot" / "prod_memguard.sh").read_text(encoding="utf-8")
    base = cfg["v2_root"]
    print(f"Installing systemd user units on 4 nodes for weight={weight} ({spec['coreId']}, isolated={isolated})...", flush=True)

    def one(rank: int) -> None:
        svc_body = render_service_unit(cfg, spec, rank, isolated=isolated)
        grd_body = render_guard_unit(cfg, recipe, rank)
        script = f"""
set -euo pipefail
umask 077
mkdir -p ~/.config/systemd/user {shlex.quote(base)}/scripts {shlex.quote(base)}/logs {shlex.quote(spec['prefixDir'])}
cat > {shlex.quote(base)}/scripts/prod_memguard.sh <<'EOF_GUARD_SH'
{guard_sh}
EOF_GUARD_SH
chmod 700 {shlex.quote(base)}/scripts/prod_memguard.sh
cat > ~/.config/systemd/user/{SERVICE_UNIT} <<'EOF_SVC'
{svc_body}
EOF_SVC
cat > ~/.config/systemd/user/{GUARD_UNIT} <<'EOF_GRD'
{grd_body}
EOF_GRD
systemctl --user daemon-reload
"""
        remote_exec(cfg, rank, "bash -s", script.encode("utf-8"), timeout=30)

    four_ranks(one)
    print("Install complete.", flush=True)


def cmd_stop(cfg: dict) -> None:
    print("Stopping hyperflare-tp4 across all 4 nodes (rank 0 drains first)...", flush=True)

    def one(rank: int) -> None:
        cmd = f"""
set -u
systemctl --user stop {GUARD_UNIT} 2>/dev/null || true
systemctl --user stop {SERVICE_UNIT} 2>/dev/null || true
"""
        remote_exec(cfg, rank, "bash -s", cmd.encode("utf-8"), timeout=140, check=False)

    # 永远主秩 rank 0 先排空并等待完成，再停 peers，避免提前断开控制通道导致 native replay did not drain。
    one(0)
    four_ranks(lambda rank: one(rank) if rank else None)
    check_idle(cfg, min_mem_gib=110.0, wait_seconds=45)
    print("All 4 nodes stopped and idle.", flush=True)


def cmd_prestage(cfg: dict, recipe: dict, weight: str) -> None:
    spec = resolve_weight(cfg, recipe, weight)
    check_idle(cfg, min_mem_gib=110.0)
    prestart_uma_defrag(cfg)
    print(f"Pre-staging weight={weight} ({spec['coreId']}) across 4 nodes via --stage-only --tensor-parallel 4...", flush=True)

    def one(rank: int) -> tuple[int, float]:
        argv = build_flare_args(cfg, spec, rank, host="127.0.0.1", stage_only=True)
        unit = f"hf-prestage-{weight}-r{rank}"
        log = f"{cfg['v2_root']}/logs/{unit}.log"
        if rank > 0:
            time.sleep(2)
        cmd = [
            "systemd-run", "--user", "--quiet", "--wait", f"--unit={unit}",
            "-p", "Restart=no", "-p", "MemoryMax=18G", "-p", "MemorySwapMax=0",
            "-p", "RuntimeMaxSec=240", "-p", "LimitCORE=0", "-p", "TimeoutStopSec=15",
            "-p", f"StandardOutput=append:{log}", "-p", "StandardError=inherit",
            *argv,
        ]
        t0 = time.monotonic()
        remote_exec(cfg, rank, "bash -s", f"set -euo pipefail\n{shlex.join(cmd)}\n".encode("utf-8"), timeout=260)
        return rank, round(time.monotonic() - t0, 1)

    for rank, dt in four_ranks(one):
        print(f"  rank {rank} ({cfg['nodes'][rank]}): prestaged in {dt}s", flush=True)
    prestart_uma_defrag(cfg)
    check_idle(cfg, min_mem_gib=110.0, wait_seconds=20)
    print(f"Pre-stage complete for weight={weight}.", flush=True)


def cmd_start(cfg: dict, recipe: dict, weight: str, isolated: bool = False, ready_timeout: int = 240) -> None:
    spec = resolve_weight(cfg, recipe, weight)
    check_idle(cfg, min_mem_gib=110.0)
    cmd_install(cfg, recipe, weight, isolated=isolated)
    prestart_uma_defrag(cfg)
    print(f"Starting {SERVICE_UNIT} + {GUARD_UNIT} on all 4 nodes (weight={weight})...", flush=True)

    def one(rank: int) -> None:
        if rank > 0:
            time.sleep(1.5)
        remote_exec(cfg, rank, f"systemctl --user start {SERVICE_UNIT} && systemctl --user start {GUARD_UNIT}", timeout=30)

    four_ranks(one)
    deadline = time.monotonic() + ready_timeout
    while time.monotonic() < deadline:
        try:
            code, _ = get_api(cfg, "/health", isolated=isolated)
            if code == 200:
                code_m, body_m = get_api(cfg, "/v1/models", isolated=isolated)
                if code_m == 200:
                    models = [m["id"] for m in json.loads(body_m)["data"]]
                    if models != [spec["model"]]:
                        raise RuntimeError(f"Unexpected served model IDs: {models}")
                    print(f"READY: weight={weight} core={spec['coreId']} model={models[0]} health=200", flush=True)
                    return
        except Exception:
            pass
        time.sleep(3)
    raise TimeoutError(f"Service did not become healthy within {ready_timeout}s")


def cmd_status(cfg: dict, recipe: dict) -> None:
    sh = r"""
set -u
hostname
echo "SVC=$(systemctl --user is-active hyperflare-tp4.service 2>/dev/null || echo inactive)"
echo "GRD=$(systemctl --user is-active hyperflare-tp4-memguard.service 2>/dev/null || echo inactive)"
echo "PID=$(systemctl --user show hyperflare-tp4.service -p MainPID --value 2>/dev/null || echo 0)"
echo "DESC=$(systemctl --user show hyperflare-tp4.service -p Description --value 2>/dev/null || echo none)"
echo "MEM=$(awk '/^MemAvailable:/ {printf "%.2f", $2/1048576}' /proc/meminfo)"
echo "GPU=$(nvidia-smi --query-gpu=temperature.gpu,clocks.sm,pstate --format=csv,noheader 2>/dev/null | tr -d '\n')"
rdma res show qp | awk '/state RTS/ {
    total++
    if (/type GSI/ && /ib_core/) kernel++
    else if (/comm flare/) svc++
} END {print "QPS=" total+0; print "SERVICE_QPS=" svc+0; print "KERNEL_QPS=" kernel+0}'
"""
    print("=== 4-Node Hyperflare v2.7 Status ===", flush=True)
    for rank, out in four_ranks(
        lambda r: (r, remote_exec(cfg, r, "bash -s", sh.encode("utf-8"), timeout=20).stdout.decode("utf-8", "replace"))
    ):
        kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        host = out.splitlines()[0] if out.splitlines() else cfg["nodes"][rank]
        print(
            f"  rank {rank} ({host}): svc={kv.get('SVC')} grd={kv.get('GRD')} pid={kv.get('PID')} "
            f"MemAvail={kv.get('MEM')}GiB GPU=({kv.get('GPU')}) service_RTS={kv.get('SERVICE_QPS')} kernel_RTS={kv.get('KERNEL_QPS')}"
        )
        if rank == 0:
            print(f"    unit: {kv.get('DESC')}")
    try:
        code, _ = get_api(cfg, "/health", isolated=False)
        _, body = get_api(cfg, "/v1/models", isolated=False)
        models = [m["id"] for m in json.loads(body)["data"]]
        _, metrics_b = get_api(cfg, "/metrics", isolated=False)
        device_pages = page_tokens = host_pages = None
        active_req = "?"
        for line in metrics_b.decode("utf-8", "replace").splitlines():
            if line.startswith("flare_device_kv_pages "):
                device_pages = int(line.split()[-1])
            elif line.startswith("flare_kv_page_tokens "):
                page_tokens = int(line.split()[-1])
            elif line.startswith("flare_host_kv_pages "):
                host_pages = int(line.split()[-1])
            elif line.startswith("flare_active_requests "):
                active_req = line.split()[-1]
        gpu_tokens = device_pages * page_tokens if device_pages and page_tokens else "?"
        print(f"  API {cfg['api_url']}: health={code} models={models} gpu_kv_tokens={gpu_tokens} host_kv_pages={host_pages} active={active_req}")
    except Exception as exc:
        print(f"  API {cfg['api_url']}: unreachable ({type(exc).__name__}: {exc})")
    if cfg.get("sparktop_health_url"):
        try:
            with urllib.request.urlopen(cfg["sparktop_health_url"], timeout=5) as r:
                sp = json.loads(r.read().decode("utf-8", "replace"))
                print(f"  sparktop: http={r.status} ok={sp.get('ok')} online={sp.get('online')}/{sp.get('nodes')}")
        except Exception as exc:
            print(f"  sparktop: unreachable ({type(exc).__name__})")


def cmd_switch(cfg: dict, recipe: dict, weight: str, force: bool = False) -> None:
    spec = resolve_weight(cfg, recipe, weight)
    if not force:
        try:
            _, mb = get_api(cfg, "/metrics", isolated=False)
        except Exception:
            check_idle(cfg)
        else:
            for key in (b"flare_active_requests", b"flare_pending_requests"):
                values = [line.split()[1:] for line in mb.splitlines() if line.split()[:1] == [key]]
                if len(values) != 1 or len(values[0]) != 1 or float(values[0][0]) != 0:
                    raise RuntimeError("请求尚未排空或缺少可靠的队列计数，停止切换")
    cmd_stop(cfg)
    # 两阶段空闲整理 UMA，待驱动释放连续物理页后再起服
    prestart_uma_defrag(cfg)
    time.sleep(15)
    check_idle(cfg, min_mem_gib=118.0)
    prestart_uma_defrag(cfg)
    time.sleep(8)
    check_idle(cfg, min_mem_gib=118.0)
    cmd_start(cfg, recipe, weight, isolated=False)

    payload = json.dumps({
        "model": spec["model"],
        "messages": [{"role": "user", "content": "Reply with exactly OK."}],
        "max_tokens": 8,
        "temperature": 1.0,
        "top_p": 1.0,
        "chat_template_kwargs": {"enable_thinking": False},
    }).encode("utf-8")
    req = urllib.request.Request(cfg["api_url"] + "/v1/chat/completions", data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status != 200:
            raise RuntimeError(f"切换后冒烟 HTTP {resp.status}")
        doc = json.loads(resp.read().decode("utf-8"))
        choice = doc["choices"][0]
        text = (choice["message"].get("content") or "").strip()
        if doc.get("model") != spec["model"] or choice.get("finish_reason") != "stop" or not text:
            raise RuntimeError("切换后冒烟响应的模型、结束原因或内容异常")
        print(f"SMOKE PASS ({weight} / {spec['coreId']}): reply={text!r}", flush=True)
    cmd_status(cfg, recipe)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Read-only 4-node & API status")
    sub.add_parser("stop", help="Drain rank 0 first, stop all 4 ranks, and verify idle")

    p_inst = sub.add_parser("install", help="Install systemd user units for weight")
    p_inst.add_argument("--weight", choices=WEIGHTS, default=None)
    p_inst.add_argument("--isolated", action="store_true")

    p_pre = sub.add_parser("prestage", help="Run --stage-only --tensor-parallel 4 across 4 idle nodes")
    p_pre.add_argument("--weight", choices=WEIGHTS, default=None)

    p_st = sub.add_parser("start", help="Defrag UMA and start weight on 4 nodes")
    p_st.add_argument("--weight", choices=WEIGHTS, default=None)
    p_st.add_argument("--isolated", action="store_true")

    p_sw = sub.add_parser("switch", help="Switch :8100 (deepseek-v4.1-flash) to target weight (requires DEPLOY_MODE=both)")
    p_sw.add_argument("--weight", choices=WEIGHTS, required=True)
    p_sw.add_argument("--force", action="store_true")

    args = ap.parse_args(argv)
    cfg = load_site()
    recipe = load_recipe()
    target_weight = getattr(args, "weight", None) or cfg["active_weight"]
    if args.cmd == "status":
        cmd_status(cfg, recipe)
    elif args.cmd == "stop":
        cmd_stop(cfg)
    elif args.cmd == "install":
        cmd_install(cfg, recipe, target_weight, isolated=args.isolated)
    elif args.cmd == "prestage":
        cmd_prestage(cfg, recipe, target_weight)
    elif args.cmd == "start":
        cmd_start(cfg, recipe, target_weight, isolated=args.isolated)
    elif args.cmd == "switch":
        if cfg.get("deploy_mode") != "both":
            raise SystemExit(
                f"SWITCH-REFUSED: 当前 DEPLOY_MODE={cfg.get('deploy_mode')} 仅启用单权重 {cfg.get('enabled_weights')}；"
                "双权重切换请先将 site/site.env 的 DEPLOY_MODE 设为 both 并完成两套核心导出与预分发。"
            )
        cmd_switch(cfg, recipe, target_weight, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
