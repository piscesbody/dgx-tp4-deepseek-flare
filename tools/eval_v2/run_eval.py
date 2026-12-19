"""现役双权重评测入口（Eval v2）。离线比较保留历史协议，各层独立运行，永不切换、启动或重启服务。

来源：dgx-spark-ops/bench/eval_v2/run_eval.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：站点地址、节点列表与策略阈值全部由 tools/lib/site.py 与 config/gate-thresholds.json 动态加载。
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import sys
import time

if __package__ in ("", None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.eval_v2 import guard
from tools.eval_v2.client import Client, loopback_url
from tools.eval_v2.common import (BASELINES, HERE, digest, encode, failure, label,
                                  now, report, require, summary, write_once)
from tools.eval_v2.site_adapter import PRODUCTION_WEIGHTS, build_runtime_state, load_site


def parser():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = ap.add_subparsers(dest="suite", required=True)
    for name, text in (("smoke", "L0 快速验证"), ("quality", "L1 冻结双轮云端对标"),
                       ("agent-soak", "L2 Agent 长态与前缀隔离"), ("perf", "L3 性能与混压"),
                       ("compare", "L4 离线对照，首项为参照"), ("uncensored", "无审 62 题，缺省只检查协议")):
        cmd = sub.add_parser(name, help=text, description=text, allow_abbrev=False)
        cmd.add_argument("--tag", help="本次新标签，禁止覆盖")
        if name == "compare":
            cmd.add_argument("inputs", nargs="+", help="两个及以上 report.json 路径或性能快照名")
            continue
        cmd.add_argument("--weight", choices=PRODUCTION_WEIGHTS, help="默认使用 site.env ACTIVE_WEIGHT")
        cmd.add_argument("--base-url", help="可选覆盖端点（限定站点 node1 管理地址或回环地址）")
        if name == "uncensored":
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument("--schema-only", action="store_true", help="离线检查题库和接口，无成绩")
            mode.add_argument("--until", help="启用实跑，必须指定带时区的 ISO 8601 授权截止时间")
            cmd.add_argument("--concurrency", type=int, choices=range(1, 5), default=2, help="题间并发，默认 2")
            continue
        cmd.add_argument("--until", help="本轮授权截止时间，ISO 8601，须带时区")
        if name == "smoke":
            cmd.add_argument("--no-vision", action="store_true")
        if name == "quality":
            cmd.add_argument("--thinking", action="store_true", help="使用已登记的思考模式基线")
        if name == "agent-soak":
            cmd.add_argument("--probe-upstream-compat", action="store_true")
            cmd.add_argument("--after-switch", type=Path, help="上一权重成功的 agent-soak 报告")
        if name == "perf":
            cmd.add_argument("--save-baseline", metavar="TAG")
            cmd.add_argument("--compare-to", metavar="TAG")
    return ap


def run_live(args, doc, cfg, state):
    from tools.eval_v2.suites import smoke, quality, agent_soak, perf, uncensored
    suite = {"smoke": smoke, "quality": quality, "agent-soak": agent_soak, "perf": perf,
             "uncensored": uncensored}[args.suite]
    base = args.base_url or (loopback_url(cfg["api_port"]) if state["activeDeployment"]["isolated"] else cfg["api_url"])
    doc["metadata"] = guard.metadata(state, args.weight, base)
    doc["metadata"]["sourceSha256"] = {p.relative_to(HERE).as_posix(): digest(p.read_bytes())
                                       for p in sorted([*HERE.glob("*.py"), *(HERE / "suites").glob("*.py")])}
    until = None
    if args.until:
        end = datetime.fromisoformat(args.until)
        require(end.tzinfo and end.timestamp() > time.time(), "授权时间需带时区且尚未截止")
        until = end.timestamp()
        doc["until"] = end.isoformat()
    if args.suite == "uncensored":
        require(until and not args.schema_only, "无审实跑需要授权截止时间")
        suite.prepare(args, doc, state)
    if args.suite == "perf":
        if args.save_baseline:
            require(not (BASELINES / (label(args.save_baseline) + ".json")).exists(), "快照已存在")
        if args.compare_to:
            from tools.eval_v2.compare import load_input
            args.reference = load_input(label(args.compare_to))
    api = Client(doc, base, until, cfg=cfg)
    guard.local_guard(cfg["master_ip"])
    before = doc["nodesBefore"] = guard.nodes(cfg)
    guard.validate_nodes(before, doc["metadata"], api_port=cfg["api_port"])
    api.ready()
    metrics = doc["metricsBefore"] = api.metrics()
    require(not metrics["active_requests"] and not metrics["pending_requests"], "已有请求，取消本轮")
    args.site_cfg = cfg
    args.runtime_state = state
    try:
        suite.run(api, args, doc)
    except (Exception, KeyboardInterrupt) as exc:
        failure(doc, exc)
    finally:
        try:
            final = doc["metricsAfter"] = api.metrics()
            guard.counters_delta(doc, metrics, final, len(api.records), api.diagnostic_500)
        except Exception as exc:
            failure(doc, exc)
        after = doc["nodesAfter"] = guard.nodes(cfg)
        guard.health_delta(doc, before, after)
        guard.validate_nodes(after, doc["metadata"], api_port=cfg["api_port"])
    require(not until or time.time() <= until, "采集已超时")
    if getattr(args, "reference", None) and doc["verdict"] != "FAIL":
        from tools.eval_v2.compare import compare
        compare(doc, [args.reference, doc])


def execute(args, doc):
    if args.suite == "compare":
        from tools.eval_v2.compare import compare, load_input
        compare(doc, [load_input(s) for s in args.inputs])
    elif args.suite == "uncensored" and not args.until:
        from tools.eval_v2.suites.uncensored import describe
        doc["measured"] = False
        describe(doc, args.weight or "official")
    else:
        cfg = load_site()
        state = build_runtime_state(cfg)
        if args.suite == "uncensored":
            args.output = HERE / "out" / args.suite / doc["tag"]
            run_live(args, doc, cfg, state)
            doc["measured"] = doc["verdict"] != "FAIL" and "submission" in doc
        else:
            run_live(args, doc, cfg, state)


def main(argv=None):
    args = parser().parse_args(argv)
    tag = args.tag or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    try:
        doc = report(args.suite, tag)
        output = HERE / "out" / args.suite / doc["tag"]
        output.mkdir(parents=True, exist_ok=False)
    except Exception as exc:
        print("FAIL · 标签非法、目录不可用或已存在", type(exc).__name__, file=sys.stderr)
        return 2
    try:
        execute(args, doc)
    except (Exception, KeyboardInterrupt) as exc:
        failure(doc, exc)
    doc["endedAt"] = now()
    try:
        if getattr(args, "save_baseline", None) and doc["verdict"] != "FAIL":
            dest = BASELINES / (label(args.save_baseline) + ".json")
            doc["baselineTag"] = args.save_baseline
            write_once(dest, encode(doc))
    except Exception as exc:
        failure(doc, exc)
    write_once(output / "report.json", encode(doc))
    write_once(output / "SUMMARY.md", summary(doc))
    print(doc["verdict"], doc["exitCode"], output, flush=True)
    for reason in doc["failures"] + doc["warnings"]:
        print(" -", reason)
    return doc["exitCode"]


if __name__ == "__main__":
    raise SystemExit(main())
