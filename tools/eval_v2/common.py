"""报告、三态裁决和只写一次的产物。仅依赖 Python 标准库。

来源：dgx-spark-ops/bench/eval_v2/common.py @ a77afb4 (v2.7.0)
脱敏改造：FIXTURES/BASELINES 指向本仓 tools/eval_v2/{fixtures,perf_baselines}，支持现役 official/moss 及历史归档权重，原三态裁决与口径未动。
"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURES = HERE / "fixtures"
BASELINES = HERE / "perf_baselines"
WEIGHTS = ("official", "moss", "ressl", "moonmath")
MODEL = "deepseek-v4.1-flash"
SAMPLING = {"temperature": 1.0, "top_p": 1.0}
EXIT = {"PASS": 0, "WARN": 10, "FAIL": 2}
IDENTITY = ("weight", "coreId", "entrySha256", "rankEntryPaths", "flareSha256",
            "prefixCacheDir", "runtimeHead", "argvHash", "sampling")
SCHEMA = "eval_v2/1"


class Invalid(Exception):
    """可安全写入收据的固定错误信息，不传入原始异常或模型输出。"""


def require(ok, reason):
    if not ok:
        raise Invalid(reason)


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def digest(data):
    return sha256(data if isinstance(data, bytes) else data.encode("utf8")).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def label(value):
    require(re.fullmatch(r"[A-Za-z0-9][\w.-]{0,79}", value, re.ASCII)
            and not value.endswith(".")
            and not re.fullmatch(r"(?i:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", value), "标签非法")
    return value


def encode(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write_once(path, data):
    with path.open("x", encoding="utf8", newline="\n") as f:
        f.write(data)


def report(suite, tag):
    return dict(schema=SCHEMA, suite=suite, tag=label(tag), startedAt=now(),
                metadata=dict.fromkeys(IDENTITY), verdict="PASS", exitCode=0, failures=[],
                warnings=[], skipped={}, metrics={}, checks={})


def flag(doc, verdict, message):
    if verdict == "PASS":
        return
    doc["failures" if verdict == "FAIL" else "warnings"].append(message)
    if verdict == "FAIL" or doc["verdict"] == "PASS":
        doc.update(verdict=verdict, exitCode=EXIT[verdict])


def failure(doc, exc):
    # HTTP 库、SSH、判题器的异常可能附带参数、路径或响应。只允许受控文案。
    flag(doc, "FAIL", str(exc) if isinstance(exc, Invalid) else type(exc).__name__)


def display(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value).replace("|", r"\|").replace("\n", " ")


def summary(doc):
    meta = doc["metadata"]
    lines = [f"# {doc['suite']} · {doc['tag']} · {doc['verdict']}（退出 {doc['exitCode']}）", "",
             f"{doc['startedAt']} → {doc['endedAt']}", ""]
    if doc["suite"] != "compare":
        for key in IDENTITY:
            lines.append(f"- {key} `{display(meta[key])}`")
    for field, title in (("failures", "FAIL"), ("warnings", "WARN")):
        lines.extend(f"- **{title}** {display(x)}" for x in doc[field])
    lines.extend(f"- SKIP {k} · {v}" for k, v in doc["skipped"].items())
    if doc["suite"] == "smoke" and doc.get("requests"):
        lines += ["", "## L0 请求", "", "| 项目 | HTTP | 结束 | 输入 | 命中 | 生成 | 思考字符 | SSE 帧 | TTFT ms |",
                  "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
        fields = ("case", "http", "finish", "promptTokens", "cachedTokens", "completionTokens",
                  "reasoningChars", "frames", "ttftMs")
        for row in doc["requests"]:
            lines.append("| " + " | ".join(display(row.get(key)) for key in fields) + " |")
    if doc["suite"] == "quality" and doc["checks"].get("qeval"):
        lines += ["", "## 配对统计", "", "| 任务 | 样本 | 本地 | 云端 | Δ | 95% CI | 检验 | p | 裁决 |",
                  "|---|---:|---:|---:|---:|---|---|---:|---|"]
        for task in ("qeval", "gsm8k"):
            for stage, row in doc["checks"].get(task, {}).items():
                if "bootstrap95" not in row:
                    continue
                low, high = row["bootstrap95"]
                lines.append(f"| {task}/{stage} | {row['samples']} | {row['local']} | {row['cloud']} | "
                             f"{row['delta']:+.2%} | [{low:+.2%}, {high:+.2%}] | {row['test']} | "
                             f"{row['pExact']:.5g} | {row['verdict']} |")
    if doc.get("clampDelta"):
        lines += ["", "## 采样钳位增量", "", *[f"- {k} {v:+}" for k, v in doc["clampDelta"].items()]]
    if doc.get("healthDelta"):
        lines += ["", "## 四秩健康增量", "", "| 节点 | Xid | OOM | Swap 页入 / 出 | ring 超时 | compact_fail | lane |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for r in doc["healthDelta"]:
            lines.append(f"| {r['host']} | {r['xid']} | {r['oom_kill']} | {r['pswpin']} / {r['pswpout']} "
                         f"| {r['ringTimeouts']} | {r['compact_fail']} | {sum(r['lanes'].values())} |")
    if doc["metrics"]:
        lines += ["", "## 指标", "", "| 指标 | 结果 |", "|---|---:|",
                  *[f"| {k} | {display(v)} |" for k, v in doc["metrics"].items()]]
    if doc.get("comparison"):
        from .compare import render
        lines += ["", render(doc["comparison"])]
    return "\n".join(lines).rstrip() + "\n"
