"""L1。只读校验归档，绝不向云端请求补题。

来源：dgx-spark-ops/bench/eval_v2/suites/quality.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：
  1. GSM8K 数据路径由 site.env GSM8K_DATA 驱动（本地存在则直读，否则经 SSH 只读 cat node1）；
  2. 隔离代码判题器同时支持 Linux 原生运行与 Windows 指定 EVAL_WSL_DISTRO；
  3. 公开仓冻结云端归档（tools/eval_v2/baselines/official-1214-hf24-t1）依据 docs/90 省略含 GSM8K 原题文本的 http.jsonl，
     校验其余 6 份评分/哈希文件的 SHA256SUMS，保留完全一致的配对 McNemar + 聚类 bootstrap 裁决口径。
"""
import ast
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from types import SimpleNamespace

from ..client import user
from ..common import FIXTURES, HERE, ROOT, SAMPLING, digest, flag, read, require
from ..site_adapter import remote_exec
from ..stats import paired

PINS = dict(qeval="54719522d26996198c870264dfe5a93e2dd23f33436626c2477f1ac71206ffd2",
            gsm8k="d8686a0bad7bfd554496d4c840e686fcbeef3a91e135f95d7730309946062333",
            sandbox="a3f0c20f315cec4a3ef54d2b4c910d5ca783e07d50db7fe80a1328cf29159e77",
            data="3730d312f6e3440559ace48831e51066acaca737f6eabec99bccb9e4b3c39d14")


def fixtures(wsl_distro: str = ""):
    path = FIXTURES / "qeval_tasks.py"
    gsm = FIXTURES / "gsm8k_dsv41.py"
    require(digest(path.read_bytes()) == PINS["qeval"] and digest(gsm.read_bytes()) == PINS["gsm8k"],
            "评分器哈希不符")
    spec = importlib.util.spec_from_file_location("frozen_qeval", path)
    qt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qt)
    qt.run_python = lambda code, harness, timeout=20: sandbox(code, harness, timeout, wsl_distro=wsl_distro)
    module = ast.parse(gsm.read_text(encoding="utf8"))
    selected = [node for node in module.body if
                (isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "EXAMPLES")
                or (isinstance(node, ast.FunctionDef) and node.name in ("build_prompt", "last_num", "extract_marker"))]
    ns = {"re": re}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(gsm), "exec"), ns)
    require(len(ns["EXAMPLES"]) == 8, "八样例缺失")
    return qt.TASKS, SimpleNamespace(**ns)


def sandbox(code, harness, timeout=20, *, wsl_distro: str = ""):
    runner = FIXTURES / "grade_sandbox.sh"
    require(digest(runner.read_bytes()) == PINS["sandbox"], "沙箱哈希不符")
    item = dict(runner=runner.read_text(encoding="utf8"),
                program=code + "\n\n" + harness + "\nprint('HARNESS_OK')\n")
    grade_script = (HERE / "grade_wsl.py").read_text(encoding="utf8")
    if os.name == "nt":
        cmd = ["wsl.exe"]
        if wsl_distro:
            cmd += ["-d", wsl_distro]
        cmd += ["--exec", "/usr/bin/python3", "-I", "-B", "-c", grade_script]
    else:
        cmd = [sys.executable, "-I", "-B", "-c", grade_script]
    proc = subprocess.run(cmd, input=json.dumps(item).encode(), capture_output=True, timeout=timeout + 15)
    answer = proc.stdout.strip()
    require(not proc.returncode and answer in (b"pass", b"failed", b"timeout"), "隔离判题器不可用")
    return answer == b"pass", answer.decode()


def reference(state, thinking=False):
    ref = state["thinkingQualityReference" if thinking else "qualityReference"]
    require(ref, "未登记思考模式冻结基线")
    folder = (ROOT / ref["path"]).resolve()
    require(folder.is_relative_to((HERE / "baselines").resolve()), "基线必须位于归档内")
    manifest = (folder / "SHA256SUMS").read_bytes()
    require(digest(manifest) == ref["manifestSha256"], "云端基线清单哈希不符")
    required_files = {"config.json", "summary.json"} | {
        f"round-{i}/{name}" for i in (1, 2) for name in ("qeval.json", "gsm8k.raw.jsonl")
    }
    optional_files = {f"round-{i}/http.jsonl" for i in (1, 2)}
    seen = set()
    for line in manifest.decode().splitlines():
        if not line.strip():
            continue
        sha, name = line.split("  ")
        require(name in (required_files | optional_files) and digest((folder / name).read_bytes()) == sha,
                "云端归档内容变化")
        seen.add(name)
    require(required_files <= seen, "云端归档不完整")
    config = read(folder / "config.json")
    require(config["model"] == ref["model"] and config["rounds"] == 2 and not config["stream"]
            and config["thinking"]["type"] == ("enabled" if thinking else "disabled")
            and config["pins"] == PINS and all(config[k] == v for k, v in SAMPLING.items())
            and "top_k" not in config and config["qeval"] == dict(n=75, concurrency=8, mathLimit=1024)
            and config["gsm8k"] == dict(n=500, concurrency=16, max_tokens=1024, shots=8), "云端口径不符")
    refs = []
    for i in (1, 2):
        rnd = folder / f"round-{i}"
        q = read(rnd / "qeval.json")["results"]
        g = [json.loads(s) for s in (rnd / "gsm8k.raw.jsonl").read_bytes().splitlines()]
        cases = dict(qeval={r["id"]: r for r in q}, gsm8k={r["i"]: r for r in g})
        require(len(q) == len(cases["qeval"]) == 75 and len(g) == 500 and set(cases["gsm8k"]) == set(range(500)),
                "云端题目缺失或重复")
        refs.append(cases)
    return refs


def judged(ok, finish):
    require(finish in ("length", "stop") and type(ok) is bool, "答卷无效")
    return finish == "stop" and ok


def aggregate(doc, task, records, margin):
    require(len(records) == 2, "双轮配对数据不完整")
    rounds, local_len, cloud_len = [], 0, 0
    stats = doc["checks"][task] = {}
    for idx, rows in enumerate(records):
        pairs = {r["id"]: (r["ok"], r["cloud"]) for r in rows}
        require(len(pairs) == len(rows), "重复题号")
        rounds.append(pairs)
        local_len += sum(r["length"] for r in rows)
        cloud_len += sum(r["cloudLength"] for r in rows)
        stats[f"round{idx + 1}"] = paired([pairs], margin)
    stats["merged"] = paired(rounds, margin)
    for name, s in stats.items():
        key = f"{task}/{name}"
        metrics = doc["metrics"]
        metrics[key + "/accuracy"] = s["local"] / s["samples"]
        for field in ("items", "samples", "local", "cloud", "wins", "losses", "delta", "pExact", "margin"):
            metrics[key + "/" + field] = s[field]
        metrics[key + "/ci95Low"], metrics[key + "/ci95High"] = s["bootstrap95"]
        reason = f"{key} Δ {s['delta']:+.2%}，p={s['pExact']:.5g}，95% CI {s['bootstrap95']}"
        if name == "merged":
            flag(doc, s["verdict"], reason)
        elif s["verdict"] != "PASS":
            flag(doc, "WARN", f"{reason}（单轮 {s['verdict']}，仅复核）")
    stats["truncations"] = dict(local=local_len, cloud=cloud_len)
    if local_len > cloud_len:
        flag(doc, "WARN", f"{task} 截断 {local_len}，云端 {cloud_len}，已按错题计入")


def _load_gsm8k_bytes(site_cfg: dict) -> bytes:
    path_str = site_cfg["gsm8k_data"]
    local = Path(path_str)
    if local.is_file():
        return local.read_bytes()
    return remote_exec(site_cfg, 0, f"cat {shlex.quote(path_str)}", timeout=30).stdout


def run(api, args, doc):
    state = args.runtime_state
    site_cfg = args.site_cfg
    refs = reference(state, args.thinking)
    cfg = state["evalPolicy"]["quality"]
    ref = state["thinkingQualityReference" if args.thinking else "qualityReference"]
    doc["metadata"]["sampling"].update(seeds=cfg["seeds"], thinking=args.thinking)
    doc["metadata"]["reference"] = {k: ref[k] for k in ("path", "manifestSha256")}
    wsl_distro = site_cfg.get("eval_wsl_distro", "")
    tasks, g8 = fixtures(wsl_distro=wsl_distro)
    data = _load_gsm8k_bytes(site_cfg)
    require(digest(data) == PINS["data"], "GSM8K 数据哈希不符（请用 evals/gsm8k_from_hf.py 生成）")
    questions = [json.loads(s) for s in data.splitlines()[:500]]
    require(len(questions) == 500 and len(tasks) == 75 and len(set(cfg["seeds"])) == len(cfg["seeds"]) == 2,
            "题量或双 seed 配置不完整")
    require(sandbox("x=7", "assert x == 7", wsl_distro=wsl_distro)[0]
            and not sandbox("x=6", "assert x == 7", wsl_distro=wsl_distro)[0], "隔离沙箱自检失败")
    cases = {"qeval": [(t["id"], t["prompt"], 1024 if t["category"] == "math" else t["max_tokens"], t)
                       for t in tasks],
             "gsm8k": [(i, g8.build_prompt(t["question"]), 1024, t) for i, t in enumerate(questions)]}
    doc["answers"] = {}
    for name, population in cases.items():
        records = doc["answers"][name] = []
        for seed, ref_round in zip(cfg["seeds"], refs, strict=True):
            reference_rows = ref_round[name]
            for key, prompt, cap, task in population:
                cloud = reference_rows[key]
                require(digest(prompt) == cloud["promptSHA"], "题面哈希不符")
                if name == "qeval":
                    require(task["category"] == cloud["category"] and cap == cloud["max_tokens"], "Qeval 预算不符")
                else:
                    require(g8.last_num(task["answer"]) == cloud["gold"], "GSM8K 标答不符")

            def ask(item):
                key, prompt, cap, _ = item
                return api.chat(f"{name}-{seed}-{key}", user(prompt), cap, seed=seed, thinking=args.thinking)

            def grade(item, reply):
                key, prompt, _, task = item
                cloud = reference_rows[key]
                ok = False
                if reply.finish == "stop":
                    if name == "qeval":
                        ok = bool(task["checker"](reply.text)[0])
                    else:
                        ok = g8.extract_marker(reply.text, "") == cloud["gold"]
                return dict(id=key, seed=seed, promptSha256=digest(prompt), answerSha256=digest(reply.text),
                            ok=judged(ok, reply.finish), length=reply.finish == "length",
                            cloud=judged(cloud["pass" if name == "qeval" else "ok_marker"], cloud["finish_reason"]),
                            cloudLength=cloud["finish_reason"] == "length")

            with ThreadPoolExecutor(max_workers=8 if name == "qeval" else 16) as pool:
                replies = list(pool.map(ask, population))
            records.append([grade(item, reply) for item, reply in zip(population, replies, strict=True)])
        aggregate(doc, name, records, cfg["margin"][name])
