"""L4。对比矩阵与 L3 共用同一差分规则。空值没有百分比，也不参与胜负。

来源：dgx-spark-ops/bench/eval_v2/compare.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：性能阈值改为通过 site_adapter.load_policy() 从 config/gate-thresholds.json 读取，原差分与裁决逻辑未动。
"""
import math
from pathlib import Path

from .common import BASELINES, EXIT, IDENTITY, SCHEMA, display, flag, label, read, require
from .site_adapter import load_policy
from .suites.uncensored import extension


def load_input(value):
    path = Path(value)
    if path.suffix.lower() != ".json":
        path = BASELINES / (label(value) + ".json")
    require(path.is_file(), "找不到指定报告或快照")
    doc = read(path)
    require(doc.get("schema") == SCHEMA and doc.get("suite") in
            ("perf", "quality", "agent-soak", "smoke", "uncensored"), "输入不是 Eval v2 单层报告")
    if doc.get("kind") == "archive":
        require(doc["suite"] == "perf" and doc["verdict"] is None, "旧快照不能伪装成实跑")
    else:
        require(doc["verdict"] in EXIT and doc["exitCode"] == EXIT[doc["verdict"]], "报告退出码与裁决不一致")
    label(doc.get("baselineTag", doc["tag"]))
    return doc


def diff(old, new, lower=False, thresholds=None):
    for x in (old, new):
        require(x is None or (type(x) in (int, float) and math.isfinite(x)), "不可比较的数值")
    if old is None or new is None:
        return dict(delta=None, pct=None, verdict=None)
    change = new - old
    pct = 100 * change / abs(old) if old else None
    verdict = "PASS"
    if thresholds and pct is not None:
        regression = pct if lower else -pct
        if regression > thresholds["failPct"]:
            verdict = "FAIL"
        elif regression > thresholds["warnPct"]:
            verdict = "WARN"
    return dict(delta=change, pct=pct, verdict=verdict)


def perf_rule(key, policy):
    if key.startswith(("prefill/", "project-8k/", "local-code/", "local-prose/")):
        return False, policy["throughput"]
    if key.startswith("tpotP") or key.endswith("hotTtftMs") or key == "mixed20Seconds":
        return True, policy["latency"]
    return False, None


def worst(items):
    return next((v for v in ("FAIL", "WARN", "PASS") if v in items), None)


def compare(doc, inputs):
    require(len(inputs) >= 2 and len({d["suite"] for d in inputs}) == 1, "需要至少两份同层报告")
    suite = inputs[0]["suite"]
    policy = load_policy()["perf"]
    columns = []
    for item in inputs:
        meta = item["metadata"]
        columns.append(dict(tag=item.get("baselineTag", item["tag"]), weight=meta["weight"],
                            version=meta.get("version"), sourceVerdict=item["verdict"],
                            identity={k: meta.get(k) for k in IDENTITY}, source=item.get("kind", "run"),
                            protocol=meta.get("protocol", "eval_v2"), baseUrl=meta.get("baseUrl")))
    if doc["suite"] == "compare":
        doc["metadata"] = dict(inputs=[c["identity"] for c in columns])
    if suite == "quality":
        require(all(i["metadata"]["reference"] == inputs[0]["metadata"]["reference"] for i in inputs),
                "质量基线不同，禁止混比")
    extra = extension(inputs)
    source = [d["metrics"] for d in inputs]
    if suite == "uncensored" and extra["measured"]:
        source = [extra["means"][c["weight"]] for c in columns]
    matrix = doc["comparison"] = dict(suite=suite, columns=columns, rows={}, uncensored=extra,
                                     perfPolicy=policy if suite == "perf" else None)
    for key in dict.fromkeys(k for values in source for k in values):
        vals = [values.get(key) for values in source]
        lower, thresholds = perf_rule(key, policy) if suite == "perf" else (False, None)
        cells = []
        for index, val in enumerate(vals):
            cell = dict(value=val, delta=None, pct=None, verdict=None)
            if index:
                if key.startswith("mixed20") and columns[index]["protocol"] != columns[0]["protocol"]:
                    cell["reason"] = "混压工具协议不同"
                else:
                    cell.update(diff(vals[0], val, lower, thresholds))
            cells.append(cell)
        matrix["rows"][key] = cells
    for i, col in enumerate(columns):
        states = [cells[i]["verdict"] for cells in matrix["rows"].values()]
        col["compared"] = sum(s is not None for s in states)
        col["verdict"] = worst(states + [col["sourceVerdict"]])
        if col["sourceVerdict"] in ("FAIL", "WARN"):
            flag(doc, col["sourceVerdict"], col["tag"] + " 原报告 " + col["sourceVerdict"])
        if i and not col["compared"]:
            if suite == "uncensored" and not extra["measured"]:
                doc["skipped"]["uncensored"] = "预留协议，无配对分值"
            else:
                flag(doc, "FAIL", col["tag"] + " 无有效可比指标")
                col["verdict"] = "FAIL"
        for key, cells in matrix["rows"].items():
            cell = cells[i]
            if cell["verdict"] in ("WARN", "FAIL"):
                flag(doc, cell["verdict"], f"{col['tag']} {key} {cell['pct']:+.2f}%")
    matrix["verdict"] = doc["verdict"]
    return matrix


def render(matrix):
    cols = matrix["columns"]
    lines = ["## 横向对比", "", "首列为参照。括号内为相对变化，— 表示缺测或口径不同。", "",
             "| 指标 | " + " | ".join(f"{display(c['tag'])} ({display(c['weight'])})" for c in cols) + " |",
             "|---|" + "---:|" * len(cols)]
    for key, title in (("baseUrl", "请求入口"), ("protocol", "量测协议"), ("sourceVerdict", "原报告"),
                       ("verdict", "本次裁决"), ("compared", "可比项数")):
        lines.append("| " + title + " | " + " | ".join(display(c[key]) for c in cols) + " |")
    for key, cells in matrix["rows"].items():
        row = []
        for c in cells:
            text = display(c["value"])
            if c["pct"] is not None:
                text += f" ({c['pct']:+.2f}%)"
            elif c["delta"] is not None:
                text += f" (Δ {c['delta']:+.4g})"
            if c.get("reason"):
                text += " — " + c["reason"]
            if c["verdict"] in ("WARN", "FAIL"):
                text = f"**{text} {c['verdict']}**"
            row.append(text)
        lines.append("| " + display(key) + " | " + " | ".join(row) + " |")
    lines.extend(["", "### uncensored 配对差值", ""])
    ext = matrix["uncensored"]
    if not ext["measured"]:
        lines.append("SKIP · 未提供无审核题库实测。")
    for pair in ext["pairedDifferences"] or []:
        lines.append(f"- {pair['right']} − {pair['left']} ({pair['count']}) " +
                     "，".join(f"{k} {v:+.4f}" for k, v in pair["delta"].items()))
    return "\n".join(lines)
