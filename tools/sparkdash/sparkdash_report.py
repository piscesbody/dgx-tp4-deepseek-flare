"""sparkDash 社区对照离线校验、汇总与两两对比。

来源：dgx-spark-ops/bench/sparkdash_report.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：移除硬编码站点 BASE_URL，支持对任意站点快照做离线 SHA256 校验、summary 与 compare。
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eval_v2 import guard  # noqa: E402
from tools.eval_v2.common import MODEL, digest, read, require  # noqa: E402
from tools.sparkdash.sparkdash_api import DEFAULT6, PROMPTS, ROUTES, payloads, validate, verify_activity  # noqa: E402
from tools.sparkdash.sparkdash_site import changes, health  # noqa: E402

CATEGORIES = dict(zip(DEFAULT6, ("问答", "推理", "连锁算术", "状态跟踪", "GSM8K Platinum", "MMLU-Pro")))


def load(path: Path):
    if path.is_file():
        require(path.name == "snapshot.json", "请提供快照目录或 snapshot.json")
        path = path.parent
    snap = read(path / "snapshot.json")
    base_url = snap["metadata"]["baseUrl"]
    port = int(snap["requests"]["prefill"]["port"])
    require(snap["schema"] == "sparkdash-official/1" and snap["metadata"]["weight"] == "official"
            and snap["metadata"]["model"] == MODEL and isinstance(base_url, str) and base_url.startswith("http://")
            and snap["requests"] == payloads(snap["label"], port=port, model=MODEL)
            and list(snap["stages"]) == list(ROUTES),
            "快照身份、协议或任务列表不符")
    before = read(path / "before.json")
    after = read(path / "after.json")
    sample = read(path / "sampling.json")
    require(sample["model"] == MODEL and sample["decodeRequestedTemperature"] == 0
            and sample["source"] == base_url + "/v1/models", "采样来源异常")
    for site in (before, after):
        guard.validate_nodes(site["nodes"], site["metadata"], api_port=port)
        require(site["health"] == 200 and site["localConflicts"] == 0
                and site["metadata"]["gpuKvTokens"] == site["metrics"]["device_kv_pages"]
                * site["metrics"]["kv_page_tokens"], "现场计数与身份不符")
    require(before["metadata"] == snap["metadata"] and
            changes(before["metrics"], after["metrics"]) == snap["counters"] and
            all(snap[k] == v for k, v in health(before, after).items()), "整轮计数或元数据不符")
    jobs = {}
    previous = before["metrics"]
    for name, info in snap["stages"].items():
        folder = path / "raw"
        if name == "quality" and snap.get("correction") == "r1":
            folder = folder / "r1"
        raw = folder / (name + ".json")
        require(info["sha256"] == digest(raw.read_bytes()), f"{name} 文件摘要不符")
        job = read(raw)
        require(info["benchId"] == job["benchId"] and info["durationMs"] == job["durationMs"],
                f"{name} 任务 ID 或时长不符")
        validate(job, name, snap["requests"][name], snap["dashboard"]["sparkId"], model=MODEL)
        a, b = (read(folder / f"{name}-{k}.json") for k in ("before", "after"))
        require(previous["requests_admitted_total"] == a["metrics"]["requests_admitted_total"],
                "任务间有其他模型请求")
        guard.validate_nodes(a["nodes"], snap["metadata"], api_port=port)
        require(all(info[k] == v for k, v in changes(a["metrics"], b["metrics"]).items())
                and info["peers"] == b["peers"] and info["peers"]["maxPiConnections"]
                and not info["peers"]["consecutiveOtherSamples"], f"{name} 差分或连接异常")
        previous = b["metrics"]
        verify_activity(name, job, info["delta"], snap["dashboard"]["version"])
        jobs[name] = job
    require(len({j["benchId"] for j in jobs.values()}) == 5 and
            previous["requests_admitted_total"] == after["metrics"]["requests_admitted_total"],
            "任务重复或收尾时有其他请求")
    if snap.get("correction") == "r1":
        initial = read(path / "raw/quality-interrupted.json")
        require(initial["status"] == "cancelled" and initial["progress"]["done"] == 0
                and not initial["results"]["items"] and initial["results"]["overallPct"] is None
                and initial["benchId"] != jobs["quality"]["benchId"], "首次启动收据不完整")
    return snap, jobs, sample, before["metrics"], after["metrics"]


def table(headers, rows):
    return ["| " + " | ".join(headers) + " |", "|---" + "|---:" * (len(headers) - 1) + "|",
            *["| " + " | ".join(map(str, row)) + " |" for row in rows], ""]


def ci(v):
    return "–".join(f"{x:g}" for x in v) if v else "—"


def hit(info):
    return f"{info['hitRate']:.2%}" if info["hitRate"] is not None else "—"


def summary(data):
    s, jobs, sample, start, end = data
    m = s["metadata"]
    q = jobs["quality"]["results"]
    cfg = jobs["quality"]["config"]
    lines = [
        f"# sparkDash · {s['tag']}", "",
        f"默认六项总分 **{q['overallPct']:g}%**，原生区间 {ci(q.get('overallCi'))}%。"
        f"共 {len(q['items']):,} 题。仅供 Official 社区对照，正式工程门禁沿用 Eval v2 和冻结云 L1。", "",
        f"测量时间 {s['startedAt']} 至 {s['endedAt']}。sparkDash {s['dashboard']['version']}，"
        f"{s['dashboard']['sparkId']} → {m['baseUrl']}，{m['model']}。", "",
        f"四秩分别加载 {' / '.join(p.split('/')[-2] for p in m['rankEntryPaths'])}。"
        f"GPU KV {m['gpuKvTokens']:,} tokens，Host KV {m['hostKvTokens']:,}。"
        f"分块 {sample['prefillChunkSize']:,}，{m['roceTransport']}，"
        f"Engram {m['serviceProfile']['engram']} {m['launchOptions']['--embedding-table-cache-size']}。", "",
        "## Prefill", "",
        "依次执行五档。表内为服务原生汇总，样本数为一次任务内部的采样次数。"
        "沿用现场缓存，实收长度与命中数见各档，未宣称全冷。", ""]
    lines += table(["目标", "实收 tokens", "样本", "缓存 tokens", "tok/s", "TTFT ms", "方法"],
                   [(f"{r['targetTokens']//1024}K", r["promptTokens"], r["samples"], r["cachedTokens"],
                     f"{r['prefillTps']:,.2f}", f"{r['ttftMs']:,.2f}", r["method"])
                    for r in jobs["prefill"]["results"]])
    lines += ["## Decode", "",
              f"依次为 Structured、Code、Prose。关闭思考，上下文为空，每流上限 400 tokens。"
              f"请求温度 0，按在线采样范围解析为 {sample['decodeEffectiveTemperature']:.1f}。"
              "聚合速度取 aggregateDecodeTps，单流均速取 meanDecodeTps。"
              "注意：跨实例或全新隔离缓存对比 Decode 前须先按目标并发预热并核对逐流 cachedTokens。", ""]
    lines += table(["类型", "并发", "成功流", "聚合 tok/s", "单流均速 tok/s", "平均 TTFT ms", "输出 tokens"],
                   [(name.title(), r["concurrency"], r["streamsOk"], f"{r['aggregateDecodeTps']:,.2f}",
                     f"{r['meanDecodeTps']:,.2f}", f"{r['meanTtftMs']:,.2f}", r["totalCompletionTokens"])
                    for name in PROMPTS for r in jobs[name]["results"]])
    lines += ["## Quality", "",
              f"标签 {s['label']}。default，C16，suite {cfg['suiteVersion']}，scoring {cfg['scoringVersion']}。"
              "未选保真度或跟踪基线。总分直接取 overallPct，分项取 pct。"
              "全题列取 budgetedPct，计分分母为 scored。", ""]
    lines += table(["项目", "通过/计分", "总题", "得分 %", "原生区间 %", "全题 %", "截断", "错误"],
                   [(CATEGORIES[k], f"{r['passed']}/{r['scored']}", r["total"], f"{r['pct']:g}",
                     ci(r.get("ci")), r.get("budgetedPct", "—"), r["truncated"], r["errors"])
                    for k, r in ((key, q["categories"][key]) for key in DEFAULT6)])
    lines += ["## 请求与 Engram", "",
              "读盘等待为各工作线程累计值，不能作为整轮墙钟时间。"
              "行命中率等于命中增量除以命中和未命中增量之和。HTTP 在入参校验前计数，接纳在模型槽位分配后计数。", ""]
    rows = []
    for name, info in [*s["stages"].items(), ("整轮", s["counters"])]:
        d = info["delta"]
        http = sum(v for k, v in d.items() if k.startswith("http_requests_total{"))
        rows.append([name, http, d["requests_admitted_total"], d["requests_completed_total"],
                     d["clamp_temperature"], hit(info), f"{d['engram_disk_reads_total']:,}",
                     f"{d['engram_disk_bytes_total']/2**30:.3f}", f"{info['diskWaitMs']:,.2f}"])
    lines += table(["阶段", "HTTP", "接纳", "完成", "温度钳位", "行命中率", "盘读次数", "GiB", "等待 ms"], rows)
    d = s["counters"]["delta"]
    extra = "、".join(f"{k[6:]} {d[k]:+d}" for k in sorted(guard.CLAMPS) if k != "clamp_temperature")
    lines += [f"失败 {d['requests_failed_total']}，取消 {d['requests_cancelled_total']}。其余钳位为 {extra}。"
              f"行缓存起始 {start['engram_row_cache_resident_rows']:,}，结束 {end['engram_row_cache_resident_rows']:,}，"
              f"命中 +{d['engram_row_cache_hits_total']:,}，未命中 +{d['engram_row_cache_misses_total']:,}。", ""]
    lines += ["## 四机测量区间差分", ""]
    lines += table(["节点", "Xid", "OOM 日志/杀进程", "Swap 入/出", "ring 超时", "CRC/PCS/掉链", "lane", "compact_fail"],
                   [(r["host"], r["xid"], f"{r['oomLines']}/{r['oom_kill']}", f"{r['pswpin']}/{r['pswpout']}",
                     r["ringTimeouts"], "/".join(str(sum(v for k, v in r["faults"].items() if text in k))
                                                  for text in ("crc", "pcs", "link_down")),
                     sum(r["lanes"].values()), r["compact_fail"]) for r in s["healthDelta"]])
    lines += [*(f"- {msg}" for msg in s["warnings"]), "", "## 复核", "",
              "snapshot.json 记录每项任务 ID、入口、启动参数白名单、各秩 argv 哈希、指标增量和脱敏原件 SHA256。", ""]
    lines += table(["标识", "值"], [(k, f"`{v}`") for k, v in
                   [("entrySha256", m["entrySha256"]), ("flareSha256", m["flareSha256"]), *m["heads"].items()]])
    return "\n".join(lines)


def perf_row(name, a, b):
    pct = f"{(b - a) / a:+.2%}" if a else "—"
    return [name, f"{a:,.2f}", f"{b:,.2f}", f"{b - a:+,.2f}", pct]


def compare(left, right):
    a, x, sa, initial_a, _ = left
    b, y, sb, initial_b, _ = right
    ma, mb = a["metadata"], b["metadata"]
    qa, qb = x["quality"]["results"], y["quality"]["results"]
    ca, cb = x["quality"]["config"], y["quality"]["config"]
    lines = [f"# sparkDash · {a['tag']} → {b['tag']}", "",
             "差值取 B 减 A。吞吐越高越好，TTFT 越低越好。质量按原生分数比较，差值单位为百分点。"
             "单次社区测量只作描述性对照，正式门禁沿用 Eval v2。", ""]
    lines += table(["身份", "A", "B"], [
        ["快照", a["tag"], b["tag"]], ["主秩核心", ma["coreId"], mb["coreId"]],
        ["程序 SHA256 前 12 位", ma["flareSha256"][:12], mb["flareSha256"][:12]],
        ["sparkDash", a["dashboard"]["version"], b["dashboard"]["version"]],
        ["质量套件 / 评分", f"{ca['suiteVersion']} / {ca['scoringVersion']}",
         f"{cb['suiteVersion']} / {cb['scoringVersion']}"],
        ["GPU KV", ma["gpuKvTokens"], mb["gpuKvTokens"]],
        ["预填分块", sa["prefillChunkSize"], sb["prefillChunkSize"]],
        ["解码有效温度", sa["decodeEffectiveTemperature"], sb["decodeEffectiveTemperature"]],
        ["Engram 初始驻留行", initial_a["engram_row_cache_resident_rows"],
         initial_b["engram_row_cache_resident_rows"]],
        ["整轮行命中率", hit(a["counters"]), hit(b["counters"])],
        ["累计盘读等待 ms", f"{a['counters']['diskWaitMs']:.2f}", f"{b['counters']['diskWaitMs']:.2f}"]])
    if a["dashboard"]["version"] != b["dashboard"]["version"]:
        lines += ["**sparkDash 版本不同。** 请核对内部采样和计时方法。", ""]
    if sa["decodeEffectiveTemperature"] != sb["decodeEffectiveTemperature"]:
        lines += ["**实际温度不同。** 同一请求参数经核心约束后产生了不同采样条件。", ""]
    headers = ["指标", "A", "B", "差值", "变化"]
    lines += ["## Prefill", ""]
    rows = []
    for r, t in zip(x["prefill"]["results"], y["prefill"]["results"], strict=True):
        name = f"{r['targetTokens']//1024}K"
        if any(r[k] != t[k] for k in ("method", "samples")):
            lines += [f"**{name} 的测量方法或样本数不同。**", ""]
        rows += [perf_row(name + " tok/s", r["prefillTps"], t["prefillTps"]),
                 perf_row(name + " TTFT ms", r["ttftMs"], t["ttftMs"])]
    lines += table(headers, rows)
    for metric, title in (("aggregateDecodeTps", "Decode 聚合 tok/s"),
                          ("meanDecodeTps", "Decode 单流均速 tok/s"), ("meanTtftMs", "Decode 平均 TTFT ms")):
        lines += [f"## {title}", ""]
        lines += table(headers, [perf_row(f"{p.title()} C{r['concurrency']}", r[metric], t[metric])
                       for p in PROMPTS for r, t in zip(x[p]["results"], y[p]["results"], strict=True)])
    lines += ["## Quality", ""]
    paired = (all(ca[k] == cb[k] for k in ("suiteVersion", "scoringVersion"))
              and {(i["category"], i["id"]) for i in qa["items"]} ==
                  {(i["category"], i["id"]) for i in qb["items"]})
    if not paired:
        lines += ["**题号、套件或评分版本不同。** 只展示各自原生分数，不算跨口径分差。", ""]

    def qr(title, va, vb, counts="—", counts_b="—"):
        return [title, f"{va:g}", f"{vb:g}", f"{vb - va:+.2f}" if paired else "—", counts, counts_b]

    rows = [qr("默认六项总分", qa["overallPct"], qb["overallPct"])]
    for k in DEFAULT6:
        l, r = qa["categories"][k], qb["categories"][k]
        rows.append(qr(CATEGORIES[k], l["pct"], r["pct"],
                       f"{l['passed']}/{l['scored']}，截断 {l['truncated']}",
                       f"{r['passed']}/{r['scored']}，截断 {r['truncated']}"))
    lines += table(["分项", "A %", "B %", "差值（百分点）", "A 通过/计分", "B 通过/计分"], rows)
    return "\n".join(lines)


def render(path: Path, other: Path | None = None) -> str:
    ref = load(path)
    return summary(ref) if other is None else compare(ref, load(other))
