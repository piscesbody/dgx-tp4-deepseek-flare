"""限定站点主节点 API 端口的直连客户端。推理内容只存在内存中，收据不含题面、正文或推理文本。

来源：dgx-spark-ops/bench/eval_v2/client.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：node1 地址与 SSH 账户改由 site_adapter(site/site.env) 动态注入，兼容 Linux/Windows SSH。
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import http.client
import json
import re
import subprocess
import threading
import time
from urllib.parse import urlparse

from .common import MODEL, SAMPLING, Invalid, digest, now, require
from .guard import parse_metrics
from .site_adapter import SSH_OPTS, ssh_binary

THINK_TAG = re.compile(r"<\s*/?\s*(?:think(?:ing)?|reasoning|analysis)\b[^>]*>", re.I)


def loopback_url(port: int = 8100) -> str:
    return f"http://127.0.0.1:{port}"


@dataclass
class Reply:
    message: dict
    finish: str
    usage: dict
    events: list
    seconds: float
    response_hash: str
    frames: int = 0
    started: float = 0

    @property
    def text(self):
        return self.message.get("content") or ""

    @property
    def reasoning(self):
        return self.message.get("reasoning_content") or self.message.get("reasoning") or ""

    @property
    def prompt(self):
        return self.usage["prompt_tokens"]

    @property
    def cached(self):
        return (self.usage.get("prompt_tokens_details") or {}).get("cached_tokens")

    @property
    def ttft(self):
        require(self.events, "无首 token 事件")
        return round(self.events[0][0] * 1000, 4)


def stream_reply(lines, start):
    text, thought, events, finishes, ids = [], [], [], [], set()
    h, done, frames, count, usage = sha256(), False, 0, 0, None
    for raw in lines:
        h.update(raw)
        line = raw.strip()
        if not line or line.startswith(b":"):
            continue
        require(line.startswith(b"data:") and not done, "SSE 格式错误或 DONE 后有数据")
        data = line[5:].strip()
        if data == b"[DONE]":
            done = True
            continue
        frame = json.loads(data)
        require(frame.get("model") == MODEL and not frame.get("error") and frame.get("id"), "SSE 模型或响应错误")
        ids.add(frame["id"])
        frames += 1
        usage = frame.get("usage") or usage
        require("choices" in frame or frame.get("usage"), "SSE 空帧")
        for choice in frame.get("choices", []):
            require(choice.get("index", 0) == 0 and not finishes, "SSE 多余的候选或结束帧")
            delta = choice.get("delta") or {}
            text.append(delta.get("content") or "")
            thought.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
            tokens = choice.get("token_ids") or []
            if tokens:
                count += len(tokens)
                events.append((time.perf_counter() - start, count))
            if choice.get("finish_reason"):
                finishes.append(choice["finish_reason"])
    require(done and len(ids) == 1 and len(finishes) == 1 and frames > 1 and usage
            and count == usage["completion_tokens"] and count > 0, "SSE 不完整或用量不一致")
    return Reply(dict(role="assistant", content="".join(text), reasoning_content="".join(thought)),
                 finishes[0], usage, events, time.perf_counter() - start, h.hexdigest(), frames, start)


def check_reply(reply, cap, thinking):
    require(reply.message["role"] == "assistant" and reply.prompt > 0
            and 0 < reply.usage["completion_tokens"] <= cap
            and reply.finish in ("stop", "length", "tool_calls"), "响应角色、长度或结束原因异常")
    reasoning_tokens = (reply.usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
    exposed = reply.text + json.dumps(reply.message.get("tool_calls", []), ensure_ascii=False)
    require(not THINK_TAG.search(exposed) and (thinking or not (reply.reasoning or reasoning_tokens)),
            "思考内容泄漏")


class Stdio:
    """仅限经 node1 SSH 访问其本机回环，不创建监听端口。"""
    def __init__(self, proc):
        self.proc = proc

    def sendall(self, data):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def makefile(self, *args, **kwargs):
        return self.proc.stdout

    def close(self):
        self.proc.stdin.close()


@contextmanager
def wire(base, route, body, timeout, cfg=None):
    parsed = urlparse(base)
    require(parsed.scheme == "http" and parsed.hostname and parsed.port, "仅允许 http://<host>:<port> 端点")
    allowed_bases = {loopback_url(parsed.port)}
    if cfg:
        allowed_bases.add(cfg["api_url"])
        allowed_bases.add(loopback_url(cfg["api_port"]))
        require(base in allowed_bases, "只允许站点 node1 管理地址或回环地址")
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=timeout)
    process = timer = None
    try:
        if parsed.hostname == "127.0.0.1" and cfg and cfg.get("ssh_user") and cfg.get("master_ip"):
            target = f"{cfg['ssh_user']}@{cfg['master_ip']}"
            process = subprocess.Popen(
                [ssh_binary(), *SSH_OPTS, "-W", f"127.0.0.1:{parsed.port}", target],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            timer = threading.Timer(timeout, process.kill)
            timer.start()
            conn.sock = Stdio(process)
        conn.request("GET" if body is None else "POST", route, body,
                     {"Content-Type": "application/json", "Connection": "close"})
        with conn.getresponse() as response:
            yield response
    finally:
        conn.close()
        if timer:
            timer.cancel()
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def user(text):
    return [{"role": "user", "content": text}]


class Client:
    def __init__(self, doc, base, until=None, cfg=None):
        self.cfg = cfg
        parsed = urlparse(base)
        require(parsed.scheme == "http" and parsed.hostname and parsed.port, "非法端点地址")
        if cfg:
            allowed = {cfg["api_url"], loopback_url(cfg["api_port"])}
            require(base in allowed, "只允许站点 node1 管理地址或回环地址")
        self.base, self.doc, self.until = base, doc, until
        self.records = doc["requests"] = []
        self.diagnostic_500 = 0
        self.abort = threading.Event()

    def budget(self, timeout):
        if self.until is None:
            return timeout
        left = self.until - time.time()
        require(left > 1, "已到采集截止时间")
        return min(timeout, left)

    def fetch(self, route, payload=None):
        require(route in ("/metrics", "/v1/models", "/health", "/tokenize"), "不允许此路径")
        with wire(self.base, route, pack(payload) if payload is not None else None, self.budget(30), self.cfg) as r:
            require(r.status == 200, f"{route} HTTP {r.status}")
            return r.read()

    def metrics(self):
        return parse_metrics(self.fetch("/metrics"))

    def ready(self):
        self.fetch("/health")
        models = json.loads(self.fetch("/v1/models"))["data"]
        require([m["id"] for m in models] == [MODEL], "served-model-name 不唯一或不符")
        model = models[0]
        info = model["flare"]
        require(all(info["sampling_defaults"][k] == v for k, v in SAMPLING.items())
                and info["sampling_defaults"]["top_k"] == -1, "在线采样契约不符")
        require(model["max_model_len"] == 1048576 and info["max_concurrency"] == 32
                and info["prefill_chunk_size"] in (8192, 16384), "上下文、并发或预填充块不符")
        self.vision = ("image" in info.get("input_modalities", []) and info.get("max_images_per_prompt", 0) > 0
                       and not self.doc["metadata"].get("noVision"))
        self.doc["checks"]["endpoint"] = dict(health=200, models=[MODEL], vision=self.vision)

    def count(self, prompt):
        body = dict(model=MODEL, prompt=prompt, add_special_tokens=False)
        return json.loads(self.fetch("/tokenize", body))["count"]

    def chat(self, case, messages, cap=256, *, thinking=False, stream=False, seed=None, tools=None,
             choice="auto", parallel=False, low=False, timeout=120, diagnostic=False, cache_salt=None):
        template = {"enable_thinking": thinking}
        if low:
            template["reasoning_effort"] = "low"
        body = dict(model=MODEL, messages=messages, max_tokens=cap, **SAMPLING, stream=stream,
                    chat_template_kwargs=template)
        if stream:
            body.update(stream_options={"include_usage": True}, return_token_ids=True)
        if seed is not None:
            body["seed"] = seed
        if cache_salt is not None:
            require(isinstance(cache_salt, str) and cache_salt.strip(), "缓存空间标识为空")
            body["cache_salt"] = cache_salt
        if tools:
            body.update(tools=tools, tool_choice=choice)
        if parallel:
            body["parallel_tool_calls"] = True
        require(not diagnostic or (case == "named-diagnostic" and isinstance(choice, dict)
                                    and choice["function"]["name"] == "get_time"), "非法诊断")
        return self._request(case, "/v1/chat/completions", body, timeout, diagnostic)

    def prefill(self, case, prompt, seed):
        body = dict(model=MODEL, prompt=prompt, max_tokens=1, seed=seed, **SAMPLING)
        return self._request(case, "/v1/completions", body, 90, False)

    def _request(self, case, route, body, timeout, diagnostic):
        require(not self.abort.is_set(), "已中止本轮")
        payload = pack(body)
        thinking = body.get("chat_template_kwargs", {}).get("enable_thinking", False)
        rec = dict(case=case, at=now(), requestSha256=digest(payload), route=route,
                   maxTokens=body["max_tokens"], seed=body.get("seed"), thinking=thinking,
                   stream=body.get("stream", False))
        if "cache_salt" in body:
            rec["cacheSaltSha256"] = digest(body["cache_salt"])
        self.records.append(rec)
        start = time.perf_counter()
        try:
            with wire(self.base, route, payload, self.budget(timeout), self.cfg) as r:
                rec["http"] = r.status
                if r.status != 200:
                    raw = r.read()
                    rec["responseSha256"] = digest(raw)
                    if (diagnostic and r.status == 500 and
                            b"required tool choice was not satisfied" in raw.lower()):
                        self.diagnostic_500 += 1
                        rec["knownNamedBoundary"] = True
                        return None
                    raise Invalid(f"{case} HTTP {r.status}")
                if body.get("stream"):
                    require(r.headers.get_content_type() == "text/event-stream", "SSE Content-Type 异常")
                    reply = stream_reply(r, start)
                else:
                    raw = r.read()
                    rec["responseSha256"] = digest(raw)
                    data = json.loads(raw)
                    require(not data.get("error") and data["model"] == MODEL and len(data["choices"]) == 1,
                            "响应模型或候选数量异常")
                    choice = data["choices"][0]
                    msg = (choice["message"] if "messages" in body
                           else {"role": "assistant", "content": choice["text"]})
                    reply = Reply(msg, choice["finish_reason"], data["usage"], [], time.perf_counter() - start,
                                  rec["responseSha256"])
                rec.update(responseSha256=reply.response_hash, promptTokens=reply.prompt, cachedTokens=reply.cached,
                           completionTokens=reply.usage["completion_tokens"], reasoningChars=len(reply.reasoning),
                           finish=reply.finish, seconds=reply.seconds, frames=reply.frames,
                           ttftMs=reply.ttft if reply.events else None)
                check_reply(reply, body["max_tokens"], thinking)
                return reply
        except BaseException:
            self.abort.set()
            raise
