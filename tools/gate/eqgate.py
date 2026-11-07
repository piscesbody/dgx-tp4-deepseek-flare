#!/usr/bin/env python3
"""V7-G2 非思考 temp0 逐字黄金集（2026-11-01）。

依据：S2-lux §四.7——lux eqgate 实证「非思考 + temp=0」格子逐字可复现（跨靴 6/6，
含 599k needle）。我们的 thinking 门不可逐字（强制温度 1.0），但该格子可拿回位等门。

设计：
  capture <label>  : 跑 P 套高置信 prompt（非思考/temp0/top_k=1/固定 seed），N 次自对照，
                     逐字一致者入黄金集，落盘 golden-<label>.json
  verify <golden> [label2] : 新跑一次 vs 黄金集逐字比对（completion 全文 + completion_tokens）
门规则（提案，W3 起并入 run-gate-v2）：
  - 黄金集 ≥15 例且自对照 100% 逐字一致才有效
  - verify 逐字一致率 = 门判据（100% 为 PASS；任何分歧列 token 位置）
"""
import argparse, json, pathlib, re, sys, time, urllib.request


class InputInvalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InputInvalid(message)


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f'重复 JSON 字段: {key}')
        obj[key] = value
    return obj


def positive_int(value):
    return type(value) is int and value > 0


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())

import os as _os
API = _os.environ.get('TP4F_API_URL', 'http://127.0.0.1:8100')
URL = API + '/v1/chat/completions'
MODEL = 'deepseek-v4.1-flash'
_REPO = pathlib.Path(__file__).resolve().parent.parent.parent
ROOT = pathlib.Path(_os.environ.get('TP4F_RUNS_DIR', str(_REPO / 'runs')) + '/eqgate')
N = 3          # 自对照次数
MAXT = 96      # 与 lux eqgate 同长度档

PROMPTS = [
    ('st_count60', "Count from 1 to 60. Output only the numbers, separated by spaces. No other text."),
    ('st_primes30', "List the first 30 prime numbers, comma separated, nothing else."),
    ('st_alpha_rev', "Output the alphabet backwards, space separated, nothing else."),
    ('st_sq25', "List the squares of 1 through 25, comma separated, nothing else."),
    ('st_hex32', "Output the hexadecimal representation of 0 through 31, space separated, nothing else."),
    ('st_ascii_az', "Output the ASCII codes of the lowercase letters a through z, comma separated, nothing else."),
    ('st_binary8', "Output the binary representations of 0 through 15, comma separated, nothing else."),
    ('st_dow', "List the seven days of the week in English, comma separated, nothing else."),
    ('json_server', "Emit only a JSON object describing a server with keys host, port, tags (array of strings), and enabled (boolean). Use host example.com, port 8080, tags [web, prod], enabled true."),
    ('json_sq10', "Emit only a JSON array of the numbers 1 to 10 squared."),
    ('json_vowel', "Emit only a JSON object with keys vowels and consonants, each an integer, for the word 'programming'."),
    ('json_primes8', "Emit only a JSON array of the first 8 prime numbers."),
    ('code_pal_sig', "Write only the function signature in Python: a function named is_palindrome taking one string argument s and returning a bool. One line, nothing else."),
    ('code_rev_sig', "Write only the function signature in C: a function named reverse_list taking a pointer to a node struct and returning the same. One line, nothing else."),
    ('st_fib12', "List the first 12 Fibonacci numbers starting from 0, comma separated, nothing else."),
    ('st_pow2', "List the powers of 2 from 1 to 4096, comma separated, nothing else."),
    ('st_months', "List the twelve months in English, comma separated, nothing else."),
    ('st_colors', "Name the colors of the rainbow in order, comma separated, nothing else."),
    ('st_planets', "List the planets of the solar system in order from the sun, comma separated, nothing else."),
    ('st_elements10', "List the chemical symbols of the first 10 elements, comma separated, nothing else."),
]


def ask(pid, prompt):
    body = {'model': MODEL, 'messages': [{'role': 'user', 'content': prompt}],
            'max_tokens': MAXT, 'temperature': 0.0, 'top_p': 1.0, 'top_k': 1,
            'seed': 20261101, 'stream': False,
            'chat_template_kwargs': {'enable_thinking': False}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=600) as r:
        require(r.status == 200, f'{pid}: HTTP 非 200')
        o = json.loads(r.read().decode(), object_pairs_hook=unique_object)
    require(isinstance(o, dict) and 'error' not in o, f'{pid}: 响应对象无效或含 error')
    choices = o.get('choices')
    require(isinstance(choices, list) and len(choices) == 1
            and isinstance(choices[0], dict), f'{pid}: choices 必须恰有一项')
    ch = choices[0]
    msg, usage = ch.get('message'), o.get('usage')
    require(isinstance(msg, dict) and nonempty_text(msg.get('content'))
            and not msg.get('tool_calls') and not msg.get('function_call'),
            f'{pid}: completion 文本为空或响应类型异常')
    require(isinstance(usage, dict) and positive_int(usage.get('completion_tokens')),
            f'{pid}: usage.completion_tokens 必须为非空正整数')
    # 固定 MAXT 的黄金集允许 length 截断，但必须显式记录并逐次一致。
    require(ch.get('finish_reason') in ('stop', 'length'), f'{pid}: finish_reason 异常')
    return {'text': msg['content'], 'ct': usage['completion_tokens'],
            'finish': ch['finish_reason']}


def load_golden(golden_path):
    try:
        g = json.loads(pathlib.Path(golden_path).read_text(encoding='utf-8'),
                       object_pairs_hook=unique_object)
        require(isinstance(g, dict), '黄金集必须为对象')
        require(set(g) == {'label', 'at', 'N', 'MAXT', 'n_stable', 'n_total', 'golden', 'audit'},
                '黄金集元数据字段不匹配')
        require(nonempty_text(g['label']) and nonempty_text(g['at']), '黄金集 label/at 为空')
        require(type(g['N']) is int and g['N'] == N
                and type(g['MAXT']) is int and g['MAXT'] == MAXT, '黄金集 N/MAXT 不匹配')
        require(type(g['n_total']) is int and g['n_total'] == len(PROMPTS), 'n_total 不匹配')
        golden, audit = g['golden'], g['audit']
        require(isinstance(golden, dict) and isinstance(audit, dict), 'golden/audit 必须为对象')
        require(type(g['n_stable']) is int and g['n_stable'] == len(golden)
                and 15 <= len(golden) <= len(PROMPTS), '黄金集数量无效（需至少 15 例）')
        require(set(audit) == set(dict(PROMPTS)) and set(golden) <= set(audit), 'prompt ID 不匹配')
        stable_ids = set()
        for pid, row in audit.items():
            require(isinstance(row, dict) and set(row) == {
                'n_runs', 'same_text', 'same_ct', 'same_finish', 'text', 'ct', 'finish', 'variants'},
                f'{pid}: audit 字段不匹配')
            require(type(row['n_runs']) is int and row['n_runs'] == N, f'{pid}: n_runs 不匹配')
            require(all(type(row[k]) is bool for k in ('same_text', 'same_ct', 'same_finish')),
                    f'{pid}: 稳定标记必须为布尔值')
            require(type(row['variants']) is int and 1 <= row['variants'] <= N
                    and row['same_text'] == (row['variants'] == 1), f'{pid}: variants 不匹配')
            for flag, key, valid in (('same_text', 'text', nonempty_text),
                                     ('same_ct', 'ct', positive_int),
                                     ('same_finish', 'finish', lambda x: x in ('stop', 'length'))):
                require(valid(row[key]) if row[flag] else row[key] is None,
                        f'{pid}: audit {key} 无效')
            if row['same_text'] and row['same_ct'] and row['same_finish']:
                stable_ids.add(pid)
        require(set(golden) == stable_ids, '黄金集与 audit 稳定条目不一致')
        for pid, entry in golden.items():
            require(isinstance(entry, dict) and set(entry) == {'text', 'ct', 'finish'},
                    f'{pid}: 黄金条目字段不匹配')
            require(nonempty_text(entry['text']) and positive_int(entry['ct'])
                    and entry['finish'] in ('stop', 'length'), f'{pid}: 黄金条目无效（含 ct=null）')
            require(all(entry[k] == audit[pid][k] for k in entry), f'{pid}: 黄金条目与 audit 不一致')
        return g
    except (InputInvalid, OSError, UnicodeError, ValueError) as exc:
        raise InputInvalid(f'{exc}；黄金集需使用修复后的 capture 重新采集，禁止补造旧 ct/finish') from exc


def capture(label):
    require(isinstance(label, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', label),
            'capture label 无效')
    destination = ROOT / f'golden-{label}.json'
    require(not destination.exists(), '黄金集已存在，请使用新 label，禁止覆盖')
    out, stable = {}, {}
    for pid, prompt in PROMPTS:
        runs = [ask(pid, prompt) for _ in range(N)]
        texts = [r['text'] for r in runs]
        cts = [r['ct'] for r in runs]
        finishes = [r['finish'] for r in runs]
        same_text = len(set(texts)) == 1
        same_ct = len(set(cts)) == 1
        same_finish = len(set(finishes)) == 1
        out[pid] = {'n_runs': len(runs), 'same_text': same_text, 'same_ct': same_ct,
                    'same_finish': same_finish,
                    'text': texts[0] if same_text else None, 'ct': cts[0] if same_ct else None,
                    'finish': finishes[0] if same_finish else None, 'variants': len(set(texts))}
        if same_text and same_ct and same_finish:
            stable[pid] = {'text': texts[0], 'ct': cts[0], 'finish': finishes[0]}
        print(f'  {pid:<14} {"逐字稳定" if pid in stable else f"{len(set(texts))} 文本变体或计数/finish 不稳定"}', flush=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    doc = {'label': label, 'at': time.strftime('%F %T'), 'N': N, 'MAXT': MAXT,
           'n_stable': len(stable), 'n_total': len(PROMPTS), 'golden': stable, 'audit': out}
    with destination.open('x', encoding='utf-8') as handle:
        handle.write(json.dumps(doc, indent=1, ensure_ascii=False))
    print(f'\n黄金集 {label}: {len(stable)}/{len(PROMPTS)} 例逐字稳定 → {ROOT / f"golden-{label}.json"}')
    print('门规则：≥15 例稳定才有效。' + ('当前达标。' if len(stable) >= 15 else '当前不足，需换 prompt 池。'))
    return doc


def verify(golden_path, run_label):
    g = load_golden(golden_path)
    ok, bad = 0, []
    for pid, entry in g['golden'].items():
        prompt = dict(PROMPTS)[pid]
        r = ask(pid, prompt)
        if r == entry:
            ok += 1
        else:
            # 找第一个分歧位置
            a, b = entry['text'], r['text']
            i = next((j for j in range(min(len(a), len(b))) if a[j] != b[j]), min(len(a), len(b)))
            bad.append({'pid': pid, 'at_char': i, 'golden_head': a[max(0, i-8):i+8],
                        'now_head': b[max(0, i-8):i+8], 'golden_ct': entry['ct'], 'now_ct': r['ct'],
                        'golden_finish': entry['finish'], 'now_finish': r['finish']})
    rate = ok / len(g['golden'])
    print(f'verify {run_label} vs {golden_path}: {ok}/{len(g["golden"])} 逐字一致 = {rate:.1%}')
    for x in bad:
        print(f"  DIFF {x['pid']} @char{x['at_char']}: {x['golden_head']!r} vs {x['now_head']!r} (ct {x['golden_ct']}→{x['now_ct']}; finish {x['golden_finish']}→{x['now_finish']})")
    print('判定：', 'PASS' if rate == 1.0 else 'FAIL')
    return rate == 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['capture', 'verify', 'validate'])
    ap.add_argument('label')
    ap.add_argument('--golden', default=None)
    a = ap.parse_args()
    try:
        if a.cmd == 'capture':
            return 0 if capture(a.label)['n_stable'] >= 15 else 1
        gp = a.golden or str(ROOT / f'golden-{a.label}.json')
        if a.cmd == 'validate':
            load_golden(gp)  # 离线前置门，不触发推理
            print('黄金集输入有效')
            return 0
        return 0 if verify(gp, a.label + '-verify') else 1
    except (InputInvalid, OSError, UnicodeError, ValueError) as exc:
        print(f'判定：INPUT_INVALID: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
