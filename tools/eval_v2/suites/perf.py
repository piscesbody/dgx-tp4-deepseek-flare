"""L3。吞吐只计所有请求共同解码的时间段。TPOT 取各请求首末 token 间的平均耗时。

来源：dgx-spark-ops/bench/eval_v2/suites/perf.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：冻结题面统一采用仓库规范 LF 行尾（project-8k.txt LF SHA=96ba2d0f...，原 Windows CRLF SHA=654e47b6...，
Python read_text 读入内容完全一致），保障 Linux 与 Windows 跨平台一致性；全部 74 项指标与采样口径未动。
"""
from concurrent.futures import ThreadPoolExecutor
import random
import statistics
import threading
import time

from ..client import user
from ..common import FIXTURES, digest, read, require
from ..guard import COUNTERS, MTP
from ..stats import percentile
from .agent_soak import archive
from .smoke import TIME, cache_trial, tool_calls

MANIFEST_PIN = "bbe2ddcabe6439caf17bbb1cdc6163ff081a950c7c04044e4bacda642565f344"

LOADS = {"project-8k": (8192, 4096, True), "local-code": (45, 1024, False),
         "local-prose": (43, 1024, False)}
CONCURRENCY = (1, 4, 16, 32)
PREFILL = (8192, 32768, 131072)
HOT = (32768, 131072)
PERCENTILES = (50, 95, 99)


def empty_metrics():
    values = {f"prefill/{n}": None for n in PREFILL}
    for n in HOT:
        for metric in ("coldTtftMs", "hotTtftMs", "hitRate", "faithful"):
            values[f"prefix{n}/{metric}"] = None
    for name in LOADS:
        for count in CONCURRENCY:
            key = f"{name}/{count}"
            values[key] = values[f"mtp/{key}"] = None
            for p in PERCENTILES:
                values[f"tpotP{p}Ms/{key}"] = None
    values.update(mtpAcceptedPerDraftRound=None, mixed20Seconds=None, mixed20Passed=None)
    return values


def aggregate(key, runs):
    return (statistics.mean if key.startswith("project-8k/") else statistics.median)(runs)


def accepted(deltas):
    tokens, rounds, verified = (sum(r[k] for r in deltas) for k in MTP)
    require(0 <= tokens <= verified and rounds > 0, "MTP 计数器缺失或异常")
    return tokens / rounds


def synchronized(count, fn):
    gate = threading.Barrier(count, timeout=20)

    def lane(index):
        gate.wait()
        return fn(index)

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(lane, range(count)))


def decode_sample(replies):
    traces = [[(r.started + t, n) for t, n in r.events] for r in replies]
    require(all(len(t) >= 2 for t in traces), "缺少解码事件")
    start, end = max(t[0][0] for t in traces), min(t[-1][0] for t in traces)
    require(end > start, "无共同解码区间")
    total, tpots = 0, []
    for trace in traces:
        n0 = max(n for t, n in trace if t <= start)
        n1 = max(n for t, n in trace if t <= end)
        total += n1 - n0
        tpots.append(1000 * (trace[-1][0] - trace[0][0]) / (trace[-1][1] - trace[0][1]))
    require(total > 0, "无共同解码 token")
    return dict(commonSeconds=end - start, commonTokens=total, tokPerSec=total / (end - start), tpotMs=tpots)


def decode(api, doc, name, prompt, count):
    key = f"{name}/{count}"
    ctx, cap, thinking = LOADS[name]
    samples = doc["samples"][key] = []
    for repeat in range(-1, 3):
        length = cap if repeat >= 0 else 128
        before = api.metrics()

        def request(lane):
            return api.chat(f"{key}-r{repeat}-{lane}", user(prompt), length, thinking=thinking, stream=True,
                            low=True, seed=1234 + repeat * 16 + lane, timeout=900)
        replies = synchronized(count, request)
        after = api.metrics()
        require(all(r.prompt == ctx and r.usage["completion_tokens"] == length and r.finish == "length"
                    for r in replies), key + " 解码形状或预算不符")
        require([after[k] - before[k] for k in COUNTERS] == [count, count, 0, 0], "解码计数偏差")
        if repeat == -1:
            continue
        sample = decode_sample(replies)
        sample["deltas"] = {k: after[k] - before[k] for k in MTP}
        require(all(v >= 0 for v in sample["deltas"].values()), "MTP 计数重置")
        samples.append(sample)
    metrics = doc["metrics"]
    metrics[key] = aggregate(key, [s["tokPerSec"] for s in samples])
    metrics[f"mtp/{key}"] = accepted([s["deltas"] for s in samples])
    tpots = [x for sample in samples for x in sample["tpotMs"]]
    for p in PERCENTILES:
        metrics[f"tpotP{p}Ms/{key}"] = percentile(tpots, p / 100)


def mixed(api, doc, seed):
    def one(i):
        name = f"mixed-{i}"
        if i < 2:
            size = (65536, 131072)[i]
            r = api.prefill(name, random.Random(seed + 77000 + i).choices(range(512, 8192), k=size), 100 + i)
            require(r.prompt == size, "混压长请求长度不符")
        elif i < 14:
            r = api.chat(name, user(f"Review a matrix multiplication implementation in detail. Include "
                         f"complexity, memory layout, a patch and regression tests. Case {i}."), 512,
                         seed=200 + i, thinking=True, stream=True, timeout=360)
            require(len(r.events) >= 2 and r.finish in ("length", "stop"), "混压流式中断")
        else:
            city = ("Bern", "Oslo", "Paris", "London", "Seoul", "Rome")[i - 14]
            r = api.chat(name, user(f"Call get_time exactly once with city {city}."), 512, tools=[TIME],
                         seed=200 + i, timeout=360)
            tool_calls(r, [("get_time", {"city": city})])
        return r.seconds

    start = time.perf_counter()
    rows = synchronized(20, one)
    doc["metrics"].update(mixed20Seconds=time.perf_counter() - start, mixed20Passed=len(rows))
    doc["checks"]["mixed20"] = dict(long=2, sse=12, autoTools=6, seconds=rows)


def run(api, args, doc):
    folder = FIXTURES / "frozen-measurement"
    manifest = folder / "manifest.json"
    require(digest(manifest.read_bytes()) == MANIFEST_PIN, "冻结性能清单哈希不符")
    pins = read(manifest)["sha256"]
    inputs = {}
    for name in LOADS:
        f = folder / (name + ".txt")
        require(digest(f.read_bytes()) == pins[f.name], "冻结性能题面哈希不符")
        inputs[name] = f.read_text(encoding="utf8")
    doc["metrics"] = empty_metrics()
    doc["samples"] = {}
    seed = int(digest(doc["startedAt"])[:12], 16)
    doc["metadata"].update(prefillSeed=seed, repeats=3, warmupTokens=128, fixturePins=pins,
                           decodeSeed="1234 + repeat * 16 + lane", protocol="eval_v2")
    for n in PREFILL:
        key = f"prefill/{n}"
        rates = doc["samples"][key] = []
        for rep in range(3):
            prompt = random.Random(seed + n * 4 + rep).choices(range(256, 8192), k=n)
            r = api.prefill(f"cold-{n}-{rep}", prompt, 1234 + rep)
            require(r.prompt == n and r.cached == 0, "冷预填充长度错误或命中缓存")
            rates.append(n / r.seconds)
        doc["metrics"][key] = aggregate(key, rates)
    for n in HOT:
        prompt = archive(api, n, digest(str(seed + n))[:24]) + "Output only the word READY."
        cache_trial(api, doc, f"prefix{n}", prompt, "READY", 0.90, n)
    for name in LOADS:
        for count in CONCURRENCY:
            decode(api, doc, name, inputs[name], count)
    doc["metrics"]["mtpAcceptedPerDraftRound"] = accepted([
        row["deltas"] for name in LOADS for c in CONCURRENCY for row in doc["samples"][f"{name}/{c}"]])
    mixed(api, doc, seed)
