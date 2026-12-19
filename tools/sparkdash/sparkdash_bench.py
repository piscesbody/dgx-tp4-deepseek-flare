"""Official sparkDash 社区同口径评测驱动。不切换权重、不自动晋升、不替代 Eval v2 正式门禁。

来源：dgx-spark-ops/bench/sparkdash_bench.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：通过 tools/lib/site.py 读取站点 API 与 SPARKDASH_URL；快照落盘 tools/sparkdash/out/<tag>/（gitignored）。
注意：全新隔离缓存首次运行 sparkDash 时 C2–C32 会有一半冷流触发 terminal_prefill，横向比较前务必预热并核对逐流 cachedTokens。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import http.client
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eval_v2.common import Invalid, digest, encode, label, now, require, write_once  # noqa: E402
from tools.sparkdash.sparkdash_api import (  # noqa: E402
    ID,
    PROMPTS,
    Dashboard,
    check_config,
    payloads,
    sanitized,
    validate,
    verify_activity,
)
from tools.sparkdash.sparkdash_site import (  # noqa: E402
    changes,
    health,
    metrics,
    peer_observer,
    sampling,
    site_endpoints,
    snapshot,
)

LIBRARY = Path(__file__).resolve().parent / "out"


def save(path: Path, data) -> None:
    write_once(path, encode(data))


def reason(exc: BaseException) -> str:
    return str(exc) if isinstance(exc, Invalid) else type(exc).__name__


def log(text: str) -> None:
    print(now(), text, flush=True)


def until(value: str) -> float:
    dt = datetime.fromisoformat(value)
    require(dt.tzinfo is not None and dt.timestamp() > time.time(), "需要未来的带时区测量截止时间")
    return dt.timestamp()


def current(a: dict, b: dict) -> None:
    """Zero traffic while no sparkDash job is expected."""
    d = changes(a, b)["delta"]
    require(not d["requests_admitted_total"] and not any(v for k, v in d.items()
                if k.startswith("http_requests_total{")), "任务间有其他请求")


def collect_job(ep: dict, dash: Dashboard, name: str, body: dict, deadline: float, start: dict, out: Path) -> dict:
    path = dash.route(name)
    t0 = time.monotonic()
    row = dash.request(path, "POST", body)
    job = row["benchId"]
    require(ID.fullmatch(job) and row["sparkId"] == dash.spark, "无法确认新任务归属")
    path = dash.route(name, job)
    log(f"{name} {job} 已创建")
    last_print = -90.0
    samples, last_done = [], None
    try:
        save(out / (name + "-start.json"), sanitized(row))
        check_config(row, name, body, dash.spark)
        while row["status"] == "running":
            require(time.time() < deadline, "到达测量截止时间")
            p = row["progress"]
            total = p.get("total", p.get("totalLevels"))
            done = p.get("done", p.get("completedLevels"))
            elapsed = round(time.monotonic() - t0, 2)
            m = metrics(ep)
            count = m["requests_admitted_total"] - start["requests_admitted_total"]
            require(m["uptime_seconds"] >= start["uptime_seconds"]
                    and m["requests_failed_total"] == start["requests_failed_total"]
                    and m["requests_cancelled_total"] == start["requests_cancelled_total"]
                    and m["swapped_requests"] == m["host_kv_pages"] == 0, "测中请求、服务或 KV 异常")
            limit = 16 if name == "quality" else 32 if name in PROMPTS else 1
            require(m["active_requests"] + m["pending_requests"] <= limit, "超出本项并发上限")
            if done != last_done or elapsed - last_print >= 50:
                samples.append(dict(seconds=elapsed, done=done, total=total, admitted=count,
                                    active=m["active_requests"], pending=m["pending_requests"],
                                    temperatureClamps=m["clamp_temperature"] - start["clamp_temperature"]))
                last_done = done
            if elapsed - last_print >= 50 or (name != "quality" and samples[-1]["seconds"] == elapsed):
                log(f"{name} {done}/{total} · admitted {count} · active {m['active_requests']}")
                last_print = elapsed
            time.sleep(min(5 if name == "quality" else 1, max(0, deadline - time.time())))
            for attempt in range(3):
                try:
                    row = dash.request(path)
                    break
                except (OSError, http.client.HTTPException):
                    if attempt == 2:
                        raise
                    time.sleep(2)
            require(row["benchId"] == job and row["sparkId"] == dash.spark, "轮询身份变化")
    except BaseException:
        latest = dash.request(path)
        if (latest["benchId"] == job and latest["sparkId"] == dash.spark
                and latest["status"] == "running"):
            dash.request(path, "DELETE")
            latest = dash.request(path)
        save(out / (name + "-interrupted.json"), sanitized(latest))
        raise
    finally:
        save(out / (name + "-progress.json"), samples)
    raw = sanitized(row)
    save(out / (name + ".json"), raw)
    return raw


def run(args) -> None:
    deadline = until(args.until)
    tag, run_label = label(args.tag), label(args.label)
    out = LIBRARY / tag
    require(not out.exists(), "目录已存在，禁止覆盖或重跑旧标签")
    ep = site_endpoints()
    require(ep["dash_host"] and ep["dash_port"], "未配置 SPARKDASH_URL（请在 site/site.env 或环境变量中设置）")
    dash = Dashboard(ep["dash_host"], ep["dash_port"], target_host=ep["target"], target_port=ep["port"])
    contract = dash.check()
    first = snapshot(ep, "official")
    require(time.time() < deadline, "已超时")
    out.mkdir(parents=True, exist_ok=False)
    raw = out / "raw"
    raw.mkdir()
    spec = payloads(run_label, port=ep["port"], model=ep["model"])
    manifest = dict(schema="sparkdash-official/1", tag=tag, label=run_label, startedAt=first["at"],
                    until=args.until, dashboard=contract, metadata=first["metadata"],
                    requests=spec, stages={})
    save(out / "before.json", first)
    save(out / "protocol.json", manifest)
    save(out / "sampling.json", sampling(ep))
    sequence(ep, out, raw, dash, manifest, first, first, spec, deadline)


def sequence(ep: dict, out: Path, raw: Path, dash: Dashboard, manifest: dict, first: dict, prev: dict, spec: dict, deadline: float) -> None:
    contract = manifest["dashboard"]
    tag = manifest["tag"]
    stage = "preflight"
    try:
        for name, body in spec.items():
            stage = name
            before = first if name == "prefill" else snapshot(ep, "official")
            require(dash.check() == contract, "sparkDash 身份或预设变化")
            health(first, before)
            current(prev["metrics"], before["metrics"])
            start = metrics(ep)
            current(before["metrics"], start)
            require(time.time() < deadline, "已超时")
            save(raw / (name + "-before.json"), dict(at=now(), metrics=start, nodes=before["nodes"]))
            with peer_observer(ep, dash.host) as peers:
                current(start, metrics(ep))
                require(time.time() < deadline, "已超时")
                result = collect_job(ep, dash, name, body, deadline, start, raw)
            end = metrics(ep)
            save(raw / (name + "-after.json"), dict(at=now(), metrics=end, peers=peers))
            require(peers["maxPiConnections"] and not peers["consecutiveOtherSamples"],
                    "发现持续的非 sparkDash 连接或未观察到面板采集端")
            validate(result, name, body, dash.spark, model=ep["model"])
            delta = changes(start, end)
            d = delta["delta"]
            verify_activity(name, result, d, contract["version"])
            info = dict(benchId=result["benchId"], sha256=digest((raw / (name + ".json")).read_bytes()),
                        durationMs=result["durationMs"], peers=peers, **delta)
            manifest["stages"][name] = info
            log(f"{name} {result['status']} · {d['requests_admitted_total']} 请求 · "
                f"temperature +{d['clamp_temperature']} · 等待读盘 {delta['diskWaitMs']:.2f} ms · {peers}")
            if name == "quality":
                log(f"overallPct {result['results']['overallPct']}")
            prev = {"metrics": end}
        stage = "postflight"
        last = snapshot(ep, "official")
        save(out / "after.json", last)
        current(prev["metrics"], last["metrics"])
        require(dash.check() == contract, "sparkDash 结束状态异常")
        manifest.update(health(first, last), endedAt=last["at"], counters=changes(first["metrics"], last["metrics"]))
        save(out / "snapshot.json", manifest)
    except BaseException as exc:
        save(raw / "stopped.json", dict(at=now(), stage=stage, reason=reason(exc), stages=manifest["stages"]))
        raise
    from tools.sparkdash.sparkdash_report import render
    write_once(out / "SUMMARY.md", render(out))
    log(f"{tag} 社区采集完成")


def site_check(args) -> None:
    ep = site_endpoints()
    require(ep["dash_host"] and ep["dash_port"], "未配置 SPARKDASH_URL")
    dash = Dashboard(ep["dash_host"], ep["dash_port"], target_host=ep["target"], target_port=ep["port"])
    check = dash.check()
    s = snapshot(ep, args.weight)
    s["dashboard"] = check
    require(dash.check() == check, "sparkDash 状态变化")
    m = metrics(ep)
    current(s["metrics"], m)
    s["metrics"] = m
    s["at"] = now()
    save(args.out, s)
    log(f"{args.weight} {s['metadata']['coreId']} health=200 GPU KV {s['metadata']['gpuKvTokens']}, "
        f"foreignFDs {sum(x['foreignFDs'] for x in s['nodes'])}, active/pending 0/0")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    live = sub.add_parser("run", help="仅限当轮授权且已在线空闲的 official（跨缓存对比前请先预热并核对逐流 cachedTokens）")
    live.add_argument("--tag", required=True)
    live.add_argument("--label", required=True)
    live.add_argument("--until", required=True, help="带时区的测量截止时间，另留恢复和审计余量")
    site = sub.add_parser("site", help="只读复核权重、健康、临时单元和空闲")
    site.add_argument("--weight", choices=("official", "moonmath"), required=True)
    site.add_argument("--out", type=Path, required=True)
    for cmd, count in (("summary", 1), ("compare", 2)):
        offline = sub.add_parser(cmd, help="仅离线读快照")
        offline.add_argument("snapshots", nargs=count)
        offline.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    if args.cmd == "run":
        run(args)
    elif args.cmd == "site":
        site_check(args)
    else:
        from tools.sparkdash.sparkdash_report import render
        paths = [Path(s) if Path(s).exists() else LIBRARY / label(s) for s in args.snapshots]
        md = render(*paths)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            write_once(args.out, md)
        else:
            print(md, end="")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("停止", reason(exc), file=sys.stderr)
        sys.exit(2)
