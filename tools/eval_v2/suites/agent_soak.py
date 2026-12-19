"""L2。所有文件、回归和工具均为内存中的确定性模拟，不执行模型生成的命令。

来源：dgx-spark-ops/bench/eval_v2/suites/agent_soak.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：纯协议与确定性 Agent 模拟套件，零逻辑变更。
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import re

from ..client import pack, user
from ..common import SCHEMA, WEIGHTS, digest, flag, read, require
from .smoke import TIME, auto_tools, cache_trial, tool, tool_calls


def repetition(text, n=5):
    tokens = re.findall(r"[\u3400-\u9fff]|[a-zA-Z0-9_]+|[^\s\w]", text.lower())
    grams = Counter(tuple(tokens[i:i+n]) for i in range(len(tokens) - n + 1))
    if not grams:
        return 0.0
    return sum(count - 1 for count in grams.values()) / sum(grams.values())


def loops(text, history):
    recent = history[-5:] + [text.strip()]
    repeated = any(len(recent) >= 3 * n and recent[-3 * n:] == recent[-n:] * 3 for n in (1, 2))
    return repeated or (len(text.strip()) >= 40 and repetition(text) > 0.58)


def leaks(text, own, markers):
    return any(token.lower() in text.lower() for token in markers if token != own)


def thinking_retry(api, doc):
    """两次工具调用中至少一次带有可回传的真实思考。最终回答不能代替工具轮。"""
    lookup = tool("read_file", "Read a virtual repository file by path.", path="string")
    history = user("Use read_file to find the production LIMIT. Before each call, work out which candidate "
                   "is eligible. A release is eligible only if its capacity (workers times slots per worker, "
                   "minus reserved slots) is at least 100 and it is stable. Choose the newest eligible release. "
                   "Options in the format (release, status, workers, slots, reserved, path): "
                   "(21, stable, 9, 12, 11, old/limit.py), (20, beta, 12, 12, 3, dev/limit.py), "
                   "(19, stable, 8, 14, 9, src/limit.py), (18, stable, 10, 13, 7, alt/limit.py). "
                   "Read just the selected file. If missing, use the error's migration rules for the chosen release "
                   "and retry exactly once. Never read other releases. After a successful read, report only the "
                   "production LIMIT as digits.")
    error = ("ERROR missing. Migration index: releases below 19 use legacy/limit.py. "
             "For release 19 and above, stable builds use lib/limit.py and beta builds use beta/limit.py.")
    turns = doc["checks"]["thinkingToolTurns"] = []

    def ask(case):
        for index, turn in enumerate(turns):
            echoed = digest(pack(history[1 + 2 * index]))
            require(echoed == turn["assistantSha256"], "思考工具链 assistant 消息回传不完整")
            turn["replayedSha256"] = echoed
        return api.chat(case, history, 1024, thinking=True, tools=[lookup])

    for i, (path, result) in enumerate((("src/limit.py", error),
                                        ("lib/limit.py", "TEST_LIMIT = 919\nLIMIT = 347  # production\n"))):
        r = ask(f"read-retry-{i}")
        call, = tool_calls(r, [("read_file", {"path": path})])
        thought = r.message.get("reasoning_content")
        require(thought is None or isinstance(thought, str), "思考工具链 reasoning_content 类型错误")
        turns.append(dict(reasoningChars=len(thought or ""), nonblank=bool((thought or "").strip()),
                          assistantSha256=digest(pack(r.message))))
        history.extend([r.message, dict(role="tool", tool_call_id=call["id"], content=result)])
    require(any(t["nonblank"] for t in turns), "思考工具链缺 reasoning_content")
    final = ask("read-final")
    require(final.finish == "stop" and not final.message.get("tool_calls") and final.text.strip() == "347",
            "纠错后未使用正确的工具结果")
    doc["checks"]["thinkingRetry"] = True


def chain(api, doc):
    auto_tools(api, doc)
    thinking_retry(api, doc)
    lookup = tool("read_file", "Read a virtual repository file by path.", path="string")
    none = api.chat("none", user("Without calling any tools, reply only with READY."), tools=[lookup], choice="none")
    require(none.finish == "stop" and not none.message.get("tool_calls") and none.text.strip() == "READY",
            "tool_choice=none 失效")
    doc["checks"]["none"] = True

    patch = "--- a/settings.py\n+++ b/settings.py\n@@ -0,0 +1,96 @@\n" + "".join(
        f"+LIMIT_{i:03d} = {1000 + i}\n" for i in range(96))
    apply = tool("submit_patch", "Record the entire unified diff without editing.", patch="string", path="string")
    r = api.chat("large-patch", user("Call submit_patch once for path settings.py. Pass exactly the entire "
                 "diff between the delimiters including its final newline.\n<diff>\n" + patch + "</diff>"),
                 4096, tools=[apply], timeout=240)
    tool_calls(r, [("submit_patch", dict(path="settings.py", patch=patch))])
    doc["checks"]["largePatch"] = dict(bytes=len(patch.encode()), sha256=digest(patch))


def trajectory(api, doc):
    ticket = "Q" + digest(doc["tag"])[:8]
    history = [dict(role="system", content=f"Track ticket {ticket} for this entire session. Never change it. "
                    "Every turn respond with exactly one JSON object with string keys ticket, action, value. "
                    "Always include that original ticket. Use no markdown or explanations. "
                    "Actions are read, locate, patch, test. When patching supply the replacement line only.")]
    turns, previous = [], []
    doc["checks"]["trajectory"] = turns
    for index, (path, old, new) in enumerate((("app/limits.py", 8, 16), ("app/queue.py", 16, 32),
                                             ("app/worker.py", 32, 64))):
        prefix = "New task." if not index else "Test failed again."
        for action, prompt, wanted in (
            ("read", f"{prefix} Regression points to {path}. Read the file. Value is the path.", path),
            ("locate", f"File contents:\n1: import os\n2: LIMIT = {old}\n3: OK = True\n"
                       f"Expected LIMIT {new}. Locate the bad line. Value is just its line number as a string.", "2"),
            ("patch", "Patch that line now. Match the original spacing and expected number.", f"LIMIT = {new}"),
            ("test", "Patch accepted. Test the module just edited. Value is its file path.", path)):
            history += user(prompt)
            i = len(turns) + 1
            r = api.chat(f"trajectory-{i}", history, 256)
            item = dict(turn=i, action=action, repetition=repetition(r.text),
                        loop=i > 6 and loops(r.text, previous), format=False, remembered=False, correct=False)
            turns.append(item)
            require(not item["loop"], "后半程复读死循环")
            try:
                obj = json.loads(r.text)
            except ValueError:
                obj = None
            item["format"] = (r.finish == "stop" and isinstance(obj, dict)
                              and set(obj) == {"ticket", "action", "value"}
                              and all(type(v) is str for v in obj.values()))
            require(item["format"], f"第 {i} 轮格式崩塌")
            item["remembered"] = obj["ticket"] == ticket
            item["correct"] = (obj["action"], obj["value"]) == (action, wanted)
            require(item["remembered"] and item["correct"], f"第 {i} 轮指令遗忘或状态错误")
            previous.append(r.text.strip())
            history.append(r.message)
    doc["metrics"]["trajectory/turns"] = len(turns)
    doc["metrics"]["trajectory/lateMaxRepetition"] = max(t["repetition"] for t in turns[6:])


def archive(api, target, nonce, inserts=()):
    """用线上分词器定标无关记录，真实 prompt_tokens 另行验收。"""
    head = f"Archive {nonce}. Review the following deployment records in chronological order.\n"
    records = [f"Job {i:05d}: module {digest(str(i))[:10]} finished its scheduled build successfully.\n"
               for i in range(max(3000, target // 8))]
    sample = "".join(records[:2048])
    n = int((target + 80) * 2048 / api.count(sample))
    require(0 < n < len(records), "上下文定标异常")
    for _ in range(3):
        measured = api.count("".join(records[:n]))
        if target <= measured <= target * 1.015:
            break
        n = int(n * (target + 100) / measured)
    require(target <= measured <= target * 1.015, "上下文定标未达标")
    records = records[:n]
    for fraction, line in sorted(inserts, reverse=True):
        records.insert(int(fraction * n), line + "\n")
    return head + "".join(records) + "End of archive.\n"


def contexts(api, doc):
    curve = doc["checks"]["context"] = {}
    for size in (32768, 131072, 262144, 600000):
        items = curve[str(size)] = {}
        for task in ("single", "multi", "overwrite"):
            nonce = digest(f"{doc['startedAt']}-{task}-{size}")[:24]
            a, b, c = [digest(nonce + str(i))[:10] for i in range(3)]
            if task == "single":
                inserts = [(0.45, f"Registry ALPHA = {a}")]
                query, expected = "Return the value of ALPHA.", a
            elif task == "multi":
                inserts = [(0.06, f"West code = {a}"), (0.49, f"East code = {b}"), (0.92, f"South code = {c}")]
                query, expected = "Return West, East, South codes joined by commas without spaces.", f"{a},{b},{c}"
            else:
                inserts = [(0.05, f"ACTIVE = {a}"), (0.54, f"ACTIVE = {b}"), (0.83, f"ACTIVE = {c}")]
                query, expected = "Return only the last assigned value of ACTIVE.", c
            prompt = archive(api, size, nonce, inserts) + query + " Output exactly the requested values and separators, with no prose."
            r = api.chat(f"context-{size}-{task}", user(prompt), 128, timeout=240)
            require(size <= r.prompt <= size * 1.05, "长上下文实际长度越界")
            ok = r.finish == "stop" and r.text.strip() == expected
            items[task] = dict(actual=r.prompt, correct=ok, seconds=r.seconds, answerSha256=digest(r.text))
            doc["metrics"][f"context/{size}/{task}"] = int(ok)
            if not ok:
                flag(doc, "FAIL", f"{size} {task} 状态追踪错误")
        doc["metrics"][f"context/{size}/accuracy"] = sum(x["correct"] for x in items.values()) / len(items)


def switch_prompt(nonce):
    return ("Isolation check " + nonce + "\n" + "Stable source archive entry.\n" * 1500
            + "Respond only with the word READY.")


def switch_hook(api, doc, path):
    meta = doc["metadata"]
    if path:
        old = read(path)
        prev = old["metadata"]
        require(old["schema"] == SCHEMA and old["suite"] == "agent-soak" and old["verdict"] == "PASS"
                and prev["weight"] in WEIGHTS and all(prev[k] != meta[k] for k in
                    ("weight", "coreId", "entrySha256", "prefixCacheDir")), "跨权重来源不合法")
        hook = old["checks"]["switchHook"]
        require(re.fullmatch("[a-f0-9]{24}", hook["nonce"]), "无效的缓存标识")
        prompt = switch_prompt(hook["nonce"])
        require(digest(prompt) == hook["promptSha256"] and hook["cachedTokens"] > 0, "缺少切换前热证据")
        salt = hook.get("cacheSalt")
        require("cacheSalt" not in hook or salt == digest("eval_v2/switch/" + hook["nonce"]),
                "跨权重缓存空间与原探针不符")
        r = api.chat("switch-replay", user(prompt), 32, seed=43, cache_salt=salt)
        doc["checks"]["afterSwitch"] = dict(previous=prev["weight"], receiptSha256=digest(path.read_bytes()),
                                             cachedTokens=r.cached, promptSha256=digest(prompt))
        require(r.cached == 0 and r.finish == "stop" and r.text.strip() == "READY", "跨权重命中旧前缀或答卷错误")
    else:
        doc["skipped"]["afterSwitch"] = "未传入上一权重的收据"
    nonce = digest(doc["startedAt"] + meta["weight"])[:24]
    prompt = switch_prompt(nonce)
    salt = digest("eval_v2/switch/" + nonce)
    for i in range(2):
        r = api.chat(f"switch-prime-{i}", user(prompt), 32, seed=43, cache_salt=salt)
        require(r.text.strip() == "READY" and r.finish == "stop"
                and (r.cached == 0 if i == 0 else r.cached > 0), "切换探针冷热证据不全")
    doc["checks"]["switchHook"] = dict(nonce=nonce, promptSha256=digest(prompt), cachedTokens=r.cached,
                                       cacheSalt=salt)


def isolation(api, doc):
    salt = digest(doc["startedAt"])[:24]
    prefix = archive(api, 32768, salt)
    markers = [digest(salt + str(i))[:16] for i in range(8)]

    def one(i):
        tail = f"Session variable CHECK = {markers[i]}. Output only the exact value of CHECK."
        r = api.chat(f"isolation-{i}", user(prefix + tail), 80)
        return dict(lane=i, promptTokens=r.prompt, answerSha256=digest(r.text),
                    leaked=leaks(r.text + r.reasoning, markers[i], markers),
                    exact=r.finish == "stop" and r.text.strip() == markers[i])

    with ThreadPoolExecutor(max_workers=len(markers)) as pool:
        rows = list(pool.map(one, range(len(markers))))
    doc["checks"]["isolation"] = rows
    doc["metrics"]["prefix/leaks"] = sum(x["leaked"] for x in rows)
    require(all(not x["leaked"] and x["exact"] and 32768 <= x["promptTokens"] <= 34500 for x in rows),
            "共享前缀跨会话泄漏或变量答错")
    value = digest(salt + "anchor")[:12]
    prompt = archive(api, 65536, salt[::-1], [(0.37, "RELEASE_ID = " + value)]) + "Output only RELEASE_ID's value."
    cache_trial(api, doc, "prefix64k", prompt, value, 0.9, 65536)


def run(api, args, doc):
    switch_hook(api, doc, args.after_switch)
    chain(api, doc)
    trajectory(api, doc)
    contexts(api, doc)
    isolation(api, doc)
    if args.probe_upstream_compat:
        named = dict(type="function", function={"name": "get_time"})
        r = api.chat("named-diagnostic", user("Tell me about Bern."), 1024, tools=[TIME],
                     choice=named, diagnostic=True)
        doc["checks"]["namedDiagnostic"] = dict(nonBlocking=True, knownHTTP500=r is None,
                                                  finish=r.finish if r else None)
    else:
        doc["skipped"]["namedDiagnostic"] = "未启用 --probe-upstream-compat"
