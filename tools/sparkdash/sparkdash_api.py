"""sparkDash 社区对榜 API 客户端与固定 Official 预设。

来源：dgx-spark-ops/bench/sparkdash_api.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：面板地址、端口与被测节点地址全部通过参数/site.env 动态注入，零硬编码内网 IP；
保留完整官方预设（16K–256K Prefill、Structured/Code/Prose C1–C32、Default-6 C16）、响应脱敏与计数闭合校验。
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eval_v2.common import MODEL, require  # noqa: E402

SIZES = [16384, 32768, 65536, 131072, 262144]
CONCURRENCY = [1, 2, 4, 8, 16, 32]
PROMPTS = ("structured", "code", "prose")
DEFAULT6 = ["qa", "reason", "arith", "track", "gsm8k", "mmlupro"]
ROUTES = dict(prefill="prefill-bench", **dict.fromkeys(PROMPTS, "bench"), quality="quality-bench")
ID = re.compile(r"[A-Za-z0-9_-]{1,100}")


def payloads(label: str, *, port: int = 8100, model: str = MODEL) -> dict:
    common = dict(port=port, modelId=model)
    return {
        "prefill": dict(**common, contextSizes=SIZES),
        # The dashboard omits contextTokens for an empty initial context.
        **{p: dict(**common, promptType=p, concurrencies=CONCURRENCY, maxTokens=400,
                   temperature=0, thinking=False) for p in PROMPTS},
        # No long-context controls: the server normalizes disabled longSizes to [].
        "quality": dict(**common, categories=DEFAULT6, concurrency=16, label=label, noiseFloor=False),
    }


def credential() -> str:
    value = os.environ.get("SPARKDASH_TOKEN", "").strip()
    if not value:
        key = ROOT / "scratch/sparkdash.key"
        if key.is_file() and key.resolve() == key and subprocess.run(
                ["git", "check-ignore", "-q", "scratch/sparkdash.key"], cwd=ROOT).returncode == 0:
            value = key.read_text("utf-8-sig").strip()
    require(value and value.isascii() and not re.search(r"[\x00-\x20\x7f]", value),
            "sparkDash 要求鉴权，请设置 SPARKDASH_TOKEN 或将有效凭据放入 gitignored 的 scratch/sparkdash.key")
    return value


class Dashboard:
    def __init__(self, host: str, port: int, *, target_host: str, target_port: int = 8100):
        require(host and port and target_host and target_port, "缺少 sparkDash 面板地址或目标推理端点配置")
        self.host = host
        self.port = int(port)
        self.target = target_host
        self.target_port = int(target_port)
        self.auth = False
        self.spark = ""
        self.root = ""

    def request(self, path: str, method: str = "GET", payload=None) -> dict:
        """No redirects, environment proxies or body logging. Never retry ambiguous writes."""
        headers = {"Accept": "application/json"}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        c = http.client.HTTPConnection(self.host, self.port, timeout=12)
        try:
            if self.auth:
                headers["Authorization"] = "Bearer " + credential()
            c.request(method, path, body, headers)
            r = c.getresponse()
            if r.status in (401, 403) and not self.auth:
                self.auth = True
                return self.request(path, method, payload)
            require(200 <= r.status < 300, f"sparkDash {method} HTTP {r.status}")
            data = r.read()
            return json.loads(data) if data else {}
        finally:
            headers.clear()
            c.close()

    def check(self) -> dict:
        version = self.request("/api/health")
        require(version["ok"] is True and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version["version"]),
                "sparkDash 健康或版本异常")
        sparks = self.request("/api/sparks")["sparks"]
        matches = [s["id"] for s in sparks if (s.get("llmHost") or s.get("lanIp")) == self.target
                   and self.target_port in s["llmPorts"]]
        require(len(matches) == 1 and ID.fullmatch(matches[0]), "目标不存在或不唯一")
        self.spark = matches[0]
        self.root = "/api/sparks/" + self.spark + "/llm/"
        for route in dict.fromkeys(ROUTES.values()):
            state = self.request(self.root + route + f"?port={self.target_port}")
            require(state["active"] is None, "sparkDash 已有活动任务")
            cfg = state["defaults"]
            if route == "prefill-bench":
                require(set(SIZES) <= set(cfg["allowedContextSizes"]), "预填档位不兼容")
            elif route == "bench":
                require(set(CONCURRENCY) <= set(cfg["allowedConcurrencies"])
                        and set(PROMPTS) <= set(cfg["promptTypes"])
                        and cfg["minMaxTokens"] <= 400 <= cfg["maxMaxTokens"]
                        and cfg["minTemperature"] <= 0 <= cfg["maxTemperature"], "解码参数不兼容")
            else:
                require(cfg["defaultCategories"] == DEFAULT6 and cfg["maxConcurrency"] >= 16,
                        "默认六项或并发上限变化")
        return dict(version=version["version"], sparkId=self.spark, target=f"http://{self.target}:{self.target_port}",
                    dashboard=f"http://{self.host}:{self.port}", authenticated=self.auth,
                    defaultCategories=DEFAULT6, activeJobs=0)

    def route(self, name: str, job: str | None = None) -> str:
        path = self.root + ROUTES[name]
        if job is not None:
            require(ID.fullmatch(job), "任务 ID 格式异常")
            path += "/" + job
        return path


def check_config(item: dict, name: str, payload: dict, spark: str) -> None:
    require(item["sparkId"] == spark and ID.fullmatch(item["benchId"]), "sparkDash 任务归属异常")
    cfg = item["config"]
    for k, v in payload.items():
        require(k in cfg and cfg[k] == v and isinstance(cfg[k], bool) == isinstance(v, bool),
                f"{name} 配置不符 {k}")
    if name in PROMPTS:
        require(cfg.get("contextTokens") in (None, 0), "解码起始上下文非空")
    if name == "quality":
        require(cfg["profile"] == "default" and not cfg.get("longSizes"),
                "未使用 sparkDash 默认六项预设")


def verify_activity(name: str, job: dict, delta: dict, version: str) -> None:
    """Reconcile model slots and output tokens, independently of pre-validation HTTP attempts."""
    r = job["results"]
    if name == "quality":
        count = len(r["items"])
        tokens = sum(x["completionTokens"] for x in r["items"])
    elif version != "2.91.0":
        return
    elif name == "prefill":
        samples = [x for row in r for x in row["sampleMeasurements"]]
        count = len(samples) + 5
        tokens = sum(x["completionTokens"] for x in samples) + 10
    else:
        streams = [x for row in r for x in row["streams"]]
        count = len(streams) + 1
        tokens = sum(x["completionTokens"] for x in streams) + 32
    require(delta["requests_admitted_total"] == count and delta["generated_tokens_total"] == tokens,
            f"{name} 接纳数或生成 token 与基准不符")


def sanitized(job: dict) -> dict:
    """Copy native measurements. Remove arbitrary text, telemetry identity and host configuration."""
    excluded = {"owner", "unit", "message", "reply", "reasoning", "excerpt", "detail",
                "prompt", "answer", "headers", "host", "url", "apiKey", "authorization", "cookie"}
    allowed = {"benchId", "sparkId", "status", "startedAt", "completedAt", "config", "progress",
               "results", "error", "durationMs", "paused", "pausedAt", "pausedMs", "resumable", "cost"}
    identifiers = {"benchId", "sparkId", "status", "label", "profile", "promptType", "categories",
                   "modelId", "model", "method", "category", "id", "hash", "finishReason",
                   "currentCategory", "suiteVersion", "scoringVersion", "backend", "engineVersion"}

    def clean(value, field):
        if isinstance(value, dict):
            return {k: clean(v, k) for k, v in value.items() if k not in excluded
                    and re.fullmatch(r"[\w.-]+", k, re.ASCII)
                    and not re.search("secret|password|credential|bearer|^token$|key$|auth|cookie", k, re.I)}
        if isinstance(value, list):
            return [clean(v, field) for v in value]
        if not isinstance(value, str):
            return value
        if field in identifiers and re.fullmatch(r"[\w.:-]{1,160}", value, re.ASCII):
            return value
        return {"redacted": True, "sha256": hashlib.sha256(value.encode()).hexdigest()}

    result = {k: clean(v, k) for k, v in job.items() if k in allowed}
    if isinstance(job.get("engine"), dict):
        engine = job["engine"]
        record = engine.get("record") or {}
        result["engine"] = clean(dict(modelsReachable=engine.get("modelsReachable"),
                                      probedAt=engine.get("probedAt"),
                                      record={k: record[k] for k in ("modelId", "backend", "engineVersion",
                                              "contextLength", "tensorParallel") if k in record}), "engine")
    return result


def validate(item: dict, name: str, payload: dict, spark: str, *, model: str = MODEL) -> None:
    check_config(item, name, payload, spark)
    require(item["status"] == "completed" and not item["error"], f"{name} 未正常结束")
    r = item["results"]
    if name == "quality":
        prog = item["progress"]
        require(set(r["categories"]) == set(DEFAULT6) and
                prog["total"] == prog["done"] == len(r["items"]) > 0 and
                len({(i["category"], i["id"]) for i in r["items"]}) == len(r["items"]) and
                not any(i["error"] for i in r["items"]), "六项题目不全、重复或有接口错误")
        for cat in DEFAULT6:
            sub = r["categories"][cat]
            require(sub["total"] == sum(i["category"] == cat for i in r["items"]) > 0
                    and not sub["errors"] and sub["pct"] is not None, "分项成绩不完整")
        require(type(r["overallPct"]) in (int, float) and 0 <= r["overallPct"] <= 100,
                "缺少 sparkDash 原生总分")
    elif name == "prefill":
        require([i["targetTokens"] for i in r] == SIZES and
                all(i["model"] == model and not i["error"] and i["prefillTps"] > 0 and
                    i["samples"] == i["samplesRequested"] == len(i["sampleMeasurements"]) > 0 for i in r),
                "Prefill 档位或样本不全")
    else:
        require([i["concurrency"] for i in r] == CONCURRENCY and
                all(i["model"] == model and not i["error"] and i["aggregateDecodeTps"] > 0
                    and not i["streamsFailed"] and i["streamsOk"] == len(i["streams"]) == i["concurrency"]
                    and not any(s["error"] for s in i["streams"]) for i in r), f"{name} 流不完整")
