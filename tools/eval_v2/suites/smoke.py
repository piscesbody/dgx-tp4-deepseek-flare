"""L0。固定题面、工具参数和程序生成的 RGB 测试色块，推理仅在本地站点端口。

来源：dgx-spark-ops/bench/eval_v2/suites/smoke.py @ a77afb4 (v2.7.0)
脱敏改造：同步 L0 cache_trial() 独占 cache_salt 修复（防止冷启重载持久化盘缓导致 prefix-cold cached=1 假阳性），其余题面与协议零变更。
"""
import base64
import json
import secrets
import struct
import zlib

from ..client import user
from ..common import digest, flag, require


def tool(name, description, **fields):
    return dict(type="function", function=dict(name=name, description=description, parameters=dict(
        type="object", properties={k: {"type": v} for k, v in fields.items()}, required=list(fields))))


TIME = tool("get_time", "Look up the current local time for a city.", city="string")
WEATHER = tool("get_weather", "Look up the current weather for a city.", city="string")


def tool_calls(reply, expected):
    calls = reply.message.get("tool_calls") or []
    require(reply.finish == "tool_calls" and len(calls) == len(expected)
            and all(c.get("type") == "function" and c.get("id") for c in calls)
            and len({c["id"] for c in calls}) == len(calls), "工具调用数量、类型或 ID 错误")
    actual = [(c["function"]["name"], json.loads(c["function"]["arguments"])) for c in calls]
    for pair in expected:
        require(pair in actual, "工具名称或参数不符")
        actual.remove(pair)
    return calls


def auto_tools(api, doc):
    single = api.chat("auto-single", user("Please use get_time to check the current time in Bern. "
                                         "Pass exactly Bern as the city."), tools=[TIME])
    tool_calls(single, [("get_time", {"city": "Bern"})])
    doc["checks"]["autoSingle"] = True
    parallel = api.chat("auto-parallel", user("Please call get_time for Lisbon and get_weather for Oslo "
                        "in parallel in the same turn. Supply only the English city names Lisbon and Oslo "
                        "as the respective city arguments."), tools=[TIME, WEATHER], parallel=True)
    tool_calls(parallel, [("get_time", {"city": "Lisbon"}), ("get_weather", {"city": "Oslo"})])
    doc["checks"]["autoParallel"] = True


def rgb_png(rgb):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)))
    n = 224
    raw = (b"\0" + bytes(rgb) * n) * n
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", n, n, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def vision(api, doc, disabled):
    if disabled or not api.vision:
        doc["skipped"]["vision"] = "--no-vision" if disabled else "模型未声明图像输入能力"
        return
    tests = doc["checks"]["vision"] = []
    for index, (color, rgb) in enumerate((("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)))):
        png = rgb_png(rgb)
        url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        messages = user([{"type": "image_url", "image_url": {"url": url}},
                         {"type": "text", "text": "What color fills the entire image? "
                          "Reply with exactly one English word from red, green, blue."}])
        r = api.chat(f"vision-{index}", messages, 32)
        ok = r.finish == "stop" and r.text.strip(" \n\t.*").lower() == color
        tests.append(dict(imageSha256=digest(png), expected=color, correct=ok))
        if not ok:
            flag(doc, "FAIL", f"视觉题 {index + 1} 错误")
    doc["metrics"]["visionCorrect"] = sum(t["correct"] for t in tests)


def cache_trial(api, doc, name, prompt, expected, minimum=0, target=None):
    results = []
    # L0/L2/L3 所有冷热对均有相同的聊天模板。每个冷热对独占一个原生缓存空间，
    # 避免持久化盘缓中的单 token 公共前缀检查点污染冷测；普通对话与解码不传 salt，冷命中仍须逐 token 为零。
    salt = digest(f"eval_v2/{doc['tag']}/{doc['startedAt']}/{name}/{digest(prompt)}")
    for phase in ("cold", "hot"):
        r = api.chat(name + "-" + phase, user(prompt), 64, stream=True, seed=43, cache_salt=salt)
        results.append(r)
        doc["checks"][name + "-" + phase] = dict(promptTokens=r.prompt, cachedTokens=r.cached, ttftMs=r.ttft,
                                                  correct=r.finish == "stop" and r.text.strip() == expected)
    cold, hot = results
    require(cold.prompt == hot.prompt and (target is None or target <= cold.prompt <= target * 1.05),
            name + " 输入长度不符")
    require(cold.cached == 0 and type(hot.cached) is int and 0 <= hot.cached <= hot.prompt,
            name + " 冷测非零或缺少有效 cached_tokens")
    ratio = hot.cached / hot.prompt
    doc["metrics"].update({name + "/coldTtftMs": cold.ttft, name + "/hotTtftMs": hot.ttft,
                           name + "/hitRate": ratio, name + "/faithful": int(all(
                               r.text.strip() == expected and r.finish == "stop" for r in results))})
    require(ratio > minimum and hot.ttft < cold.ttft, name + " 热命中率或 TTFT 未达标")
    require(doc["metrics"][name + "/faithful"], name + " 冷热答卷不符")


def run(api, args, doc):
    off = api.chat("thinking-off", user("书架原有28本书，借走9本，又捐来4本。现在有几本？只回答阿拉伯数字。"), 64)
    require(off.finish == "stop" and off.text.strip() == "23", "关思考题错误")
    doc["checks"]["thinkingOff"] = True
    on = api.chat("thinking-on", user("剧场成人票30元，儿童票18元，今天一共卖出19张，收入462元。"
                                      "成人票卖了几张？最后只给阿拉伯数字。"), 1024, thinking=True)
    require(on.finish == "stop" and on.text.strip() == "10" and on.reasoning.strip(), "开思考题错误或缺少思考字段")
    doc["checks"]["thinkingOn"] = True
    text = api.chat("sse", user("给非技术同事写一段80字左右的中文解释，说明为什么备份后还要做恢复演练。"
                                "明确写出“恢复演练”四字，并举一个例子。"), 320, stream=True)
    require(text.finish == "stop" and "恢复演练" in text.text and len(text.events) >= 2, "流式文本不完整")
    doc["checks"]["sse"] = dict(done=True, tokens=text.events[-1][1], frames=text.frames)
    auto_tools(api, doc)
    prompt = (f"Batch {secrets.token_hex(12)}. Ignore the following archived status records.\n"
              + "".join(f"Record {i}: system status is normal.\n" for i in range(960))
              + "End of archive. Reply with only the uppercase word ORANGE, without punctuation.")
    cache_trial(api, doc, "prefix", prompt, "ORANGE")
    vision(api, doc, args.no_vision)
