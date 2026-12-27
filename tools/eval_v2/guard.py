"""每次运行在首个请求前和最后一个请求后做同一组校验。

来源：dgx-spark-ops/bench/eval_v2/guard.py @ a77afb4 (v2.7.0)
脱敏改造：移除硬编码主机名/IP/绝对路径；由 site_adapter 注入站点节点与路径；支持 Linux 与 Windows 单写入者守卫；同步 prefixDiskLimit 校验（0 对应 ownFDs==0，非 0 对应 ownFDs>0）。
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess

from .common import HERE, MODEL, SAMPLING, flag, require
from .site_adapter import PRODUCTION_WEIGHTS, four_ranks, remote_exec

CLAMPS = {"clamp_" + k for k in ("temperature", "top_p", "top_k", "min_p",
                                "repetition_penalty", "presence_penalty", "frequency_penalty")}
COUNTERS = ("requests_admitted_total", "requests_completed_total",
            "requests_cancelled_total", "requests_failed_total")
MTP = ("accepted_draft_tokens_total", "draft_request_rounds_total", "verification_draft_tokens_total")
HEALTH = ("xid", "oomLines", "oom_kill", "pswpin", "pswpout", "ringTimeouts", "compact_fail")


def local_guard(master_ip: str = "") -> None:
    """检查本机无其他控制/压测主控进程（仅计冲突数，不输出其他进程命令行）。"""
    if os.name == "nt":
        extra = f"|{re.escape(master_ip)}" if master_ip else ""
        ps = rf"""
$ErrorActionPreference='Stop'
$conflicts=Get-CimInstance Win32_Process | Where-Object {{
 $_.ProcessId -notin @($PID,{os.getpid()},{os.getppid()}) -and
 $_.Name -match '^(python(w|3(\.\d+)?)?|py|powershell|pwsh|cmd|bash|wsl|uv|ssh|plink|scp|rsync|flare)\.exe$' -and
 $_.CommandLine -match '(hyperflare_ctl|run_eval\.py|sparkdash_bench\.py|\bflare(\.exe)?\s+(run|export|join)|systemd-run{extra})'
}}
@($conflicts).Count
"""
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                                capture_output=True, check=True, timeout=20)
        require(result.stdout.strip() == b"0", "检测到本机控制或实验进程，停止采集")
        return

    my_pids = {os.getpid(), os.getppid()}
    pat = re.compile(r"(hyperflare_ctl|run_eval\.py|sparkdash_bench\.py|boot-cluster\.sh|\bflare\s+(run|export|join))")
    proc = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True, check=True, timeout=15)
    conflicts = 0
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        pid = int(parts[0])
        if pid in my_pids:
            continue
        if pat.search(parts[1]):
            conflicts += 1
    require(conflicts == 0, "检测到本机控制或实验进程，停止采集")


def nodes(cfg: dict) -> list[dict]:
    source = (HERE / "probe_node.py").read_bytes()
    v2_root = cfg["v2_root"]

    def one(i: int) -> dict:
        p = remote_exec(cfg, i, f"python3 -I -B - {i} {v2_root}", source, timeout=40, check=False)
        require(p.returncode == 0, f"rank {i} 只读探针失败，退出 {p.returncode}")
        return json.loads(p.stdout)

    return four_ranks(one)


def metadata(state: dict, weight: str | None, base: str) -> dict:
    dep = state["activeDeployment"]
    caches = state["unifiedNodeLayout"]["prefixCacheByWeight"]
    require(set(dep["cores"]) == set(caches) == set(PRODUCTION_WEIGHTS), "生产权重或缓存清单异常")
    require((weight or dep["activeWeight"]) in PRODUCTION_WEIGHTS, "权重未登记或已退役")
    if not weight:
        weight = dep["activeWeight"]
        require(dep["cores"][weight]["coreId"] == dep["activeCoreId"], "登记在线核心不一致")
    core = dep["cores"][weight]
    require(caches["official"] != caches["moss"], "双权重前缀缓存目录不可混用")
    require(core["prestaged"] and core["signatureVerified"] and len(core["rankEntryPaths"]) == 4
            and core["rankEntryPaths"][0] == core["entryPath"], "缺少验签或分发记录")
    return dict(weight=weight, version=dep["version"], coreId=core["coreId"], entrySha256=core.get("entrySha256"),
                rankEntryPaths=core["rankEntryPaths"], flareSha256=dep.get("flareBinarySha256"),
                prefixCacheDir=caches[weight], prefixDiskLimit=str(core.get("prefixCacheDiskLimit", "100G")),
                runtimeHead=None, argvHash=None, model=MODEL, baseUrl=base,
                sampling={**SAMPLING, "topKSent": False}, noVision=core["noVision"])


def validate_nodes(rows: list[dict], meta: dict, expected_hosts: tuple[str, ...] | list[str] | None = None, api_port: int = 8100) -> None:
    require(len(rows) == 4, "缺少四秩")
    head = rows[0]
    transport = head.get("roceTransport")
    require(transport in ("proxy", "hairpin"), "缺少明确的 RoCE 服务拓扑")
    expected_qps = 24 if transport == "hairpin" else 16
    require(meta.get("roceTransport", transport) == transport, "采样期间 RoCE 服务拓扑变化")
    require(head["port"] == api_port and head["model"] == MODEL and head["coreId"] == meta["coreId"],
            "在线 coreId、端口或模型不符")
    require(head["bind"] == "0.0.0.0" or
            (head["bind"] == "127.0.0.1" and meta["baseUrl"] == f"http://127.0.0.1:{api_port}"), "监听地址不符")
    require(re.fullmatch("[0-9a-f]{40}", head["runtimeHead"]), "缺少 runtime HEAD")
    # 首次观测未预填 entrySha256 / flareSha256 时，以现场四秩一致值锁锚，后续收尾严格比对防漂移
    if meta.get("entrySha256") is None:
        meta["entrySha256"] = head["entrySha256"]
    if meta.get("flareSha256") is None:
        meta["flareSha256"] = head["flareSha256"]
    for rank, row in enumerate(rows):
        at = f"rank {rank} "
        require(row["rank"] == rank, at + "秩号不匹配")
        if expected_hosts is not None:
            require(row["host"] == expected_hosts[rank], at + "主机不匹配")
        require(not row["userTransient"] and not row["systemTransient"], at + "存在临时单元")
        require(row["entryPath"] == meta["rankEntryPaths"][rank] and row["prestaged"]
                and row["entrySha256"] == meta["entrySha256"] and row["flareSha256"] == meta["flareSha256"]
                and row["runtimeHead"] == head["runtimeHead"] and re.fullmatch("[0-9a-f]{64}", row["argvHash"]),
                at + "入口、二进制或运行时不匹配")
        expected_limit = str(meta.get("prefixDiskLimit", "100G"))
        actual_limit = str(row.get("prefixDiskLimit", "100G"))
        require(actual_limit == expected_limit, at + "前缀缓存磁盘上限不符")
        fds_ok = (row["ownFDs"] == 0) if expected_limit == "0" else (row["ownFDs"] > 0)
        require(row["prefixCacheDir"] == meta["prefixCacheDir"] and fds_ok
                and row["foreignFDs"] == 0, at + "前缀目录或句柄串用")
        for name in ("service", "guard"):
            u = row[name]
            require(u["active"] and u["pid"] > 0 and not u["swapBytes"] and not u["restarts"],
                    at + name + " 运行异常")
        require(row["service"]["restart"] == "no" and row["memAvailableKiB"] >= 6 * 2**20,
                at + "重启策略异常或可用内存不足 6 GiB")
        require(not any(row[k] for k in (*HEALTH[:5], "swapKiB", "vmSwapKiB")), at + "Xid、OOM 或 Swap")
        require(len(row["ports"]) == 4 and set(row["ports"].values()) == {"ACTIVE"}
                and len(row["lanes"]) == 16 and len(row["faults"]) == 12
                and row.get("roceTransport") == transport
                and row["serviceQPs"] == expected_qps and row["otherQPs"] == 0, at + "RoCE 或 QP 异常")
    if meta["argvHash"] is None:
        meta.update(argvHash=head["argvHash"], runtimeHead=head["runtimeHead"], roceTransport=transport,
                    rankArgvHashes=[n["argvHash"] for n in rows])


def health_delta(doc: dict, before: list[dict], after: list[dict]) -> None:
    changes = doc["healthDelta"] = []
    for a, b in zip(before, after, strict=True):
        row = dict(host=a["host"], **{k: b[k] - a[k] for k in HEALTH})
        for group in ("lanes", "faults"):
            require(a[group].keys() == b[group].keys(), "网口计数器集合变化")
            row[group] = {k: b[group][k] - a[group][k] for k in a[group]}
        changes.append(row)
        for key in ("boot", "host", "service", "guard", "argvHash", "runtimeHead", "prefixInode", "logInode"):
            if a[key] != b[key]:
                flag(doc, "FAIL", a["host"] + " 运行身份变化 " + key)
        host = row["host"]
        if a["logBytes"] > b["logBytes"]:
            flag(doc, "FAIL", host + " 服务日志长度回退")
        for key in HEALTH:
            delta = row[key]
            if delta:
                level = "WARN" if key == "compact_fail" and delta > 0 else "FAIL"
                flag(doc, level, f"{host} {key} {delta:+d}")
        hard_fault = any(row["faults"].values())
        for key, delta in row["faults"].items():
            if delta:
                flag(doc, "FAIL", f"{host} {key} {delta:+d}")
        for key, delta in row["lanes"].items():
            if delta < 0:
                flag(doc, "FAIL", f"{host} {key} 计数回退 {delta:+d}")
            elif delta > 0 and not hard_fault:
                flag(doc, "WARN", f"{host} {key} {delta:+d}，CRC、PCS 与掉链无新增")


def parse_metrics(raw: bytes) -> dict[str, int]:
    result: dict[str, int] = {}
    for line in raw.decode().splitlines():
        if not line.startswith("flare_"):
            continue
        match = re.fullmatch(r'flare_sampling_parameter_clamped_total\{parameter="([a-z0-9_]+)"\}\s+(\S+)', line)
        if match:
            key, value = "clamp_" + match[1], match[2]
        else:
            m = re.fullmatch(r"flare_([a-z0-9_]+)\s+(\S+)", line)
            if not m:
                require(not line.startswith(("flare_sampling_parameter_clamped_total", "flare_clamp_")),
                        "无法解析钳位指标")
                continue
            key, value = m.groups()
        if key not in (*COUNTERS, *MTP, "active_requests", "pending_requests", "uptime_seconds",
                       "device_kv_pages", "kv_page_tokens") and not key.startswith("clamp_"):
            continue
        n = float(value)
        require(key not in result and math.isfinite(n) and n >= 0 and n.is_integer(), "计数器重复或非法")
        result[key] = int(n)
    require(CLAMPS.union(COUNTERS, ("active_requests", "pending_requests", "uptime_seconds")) <= result.keys(),
            "七项钳位或请求计数缺失")
    return result


def counters_delta(doc: dict, a: dict, b: dict, expected: int, diagnostic_500: int = 0) -> None:
    require(a.keys() == b.keys() and b["uptime_seconds"] >= a["uptime_seconds"], "指标集合变化或服务重启")
    delta = {k: b[k] - a[k] for k in a}
    doc["clampDelta"] = {k: delta[k] for k in sorted(delta) if k.startswith("clamp_")}
    doc["requestDelta"] = {k: delta[k] for k in COUNTERS}
    if not CLAMPS <= doc["clampDelta"].keys() or any(doc["clampDelta"].values()):
        flag(doc, "FAIL", "采样钳位有增量或重置")
    if any(b[k] or a[k] for k in ("active_requests", "pending_requests")):
        flag(doc, "FAIL", "采样边界存在在途请求")
    admitted, completed, cancelled, failed = (delta[k] for k in COUNTERS)
    if (admitted != expected or completed != expected - diagnostic_500
            or cancelled or failed != diagnostic_500):
        flag(doc, "FAIL", "请求失败、取消或混入其他流量")
