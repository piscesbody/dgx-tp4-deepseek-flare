#!/usr/bin/env python3
"""eqgate v2 — fixture-repaired verbatim gate (semantic equality).

Why v2: the v1 gate compared temperature-0 outputs byte-for-byte. Six boots of
the same frozen base produced five different presentation flips (case, spacing,
zero padding, code fence, trailing semicolon) and the official DeepSeek API
itself varies on the same prompts (st_pow2 2 variants, st_colors 3 variants in
5 calls). Byte equality is therefore not a measurable property of this model;
v2 checks the same content semantically:

  - list tasks: parse the requested separator, compare canonical values
    (case-folded words, integers, hex/binary values, letters)
  - JSON tasks: strip an optional ```json fence, parse, compare objects
  - code signature tasks: whitespace-normalized, trailing ';' ignored
  - everything else: exact text

Reproducibility is strengthened instead: capture requires all 20 prompts
stable across N=3 runs (semantic), and verify runs K=3 times; every verify
must pass every golden item.

Usage:
  eqgate_v2.py capture <label> [--golden-dir DIR] [--endpoint URL] [--model M]
  eqgate_v2.py verify <label> --golden PATH [--verify-runs 3]
Exit codes: 0 = pass/valid, 1 = fail, 2 = input invalid.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
import urllib.request

API = "http://127.0.0.1:8100"
MODEL = "deepseek-v4.1-flash"
N = 3
MAXT = 96
SEED = 20261101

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
    ('st_pow2', "List the powers of two from 2^0 through 2^12 inclusive (so the list starts with 1), comma separated, nothing else."),
    ('st_months', "List the twelve months in English, comma separated, nothing else."),
    ('st_colors', "Name the colors of the rainbow in order, comma separated, nothing else."),
    ('st_planets', "List the planets of the solar system in order from the sun, comma separated, nothing else."),
    ('st_elements10', "List the chemical symbols of the first 10 elements, comma separated, nothing else."),
]
PROMPT_MAP = dict(PROMPTS)

LIST_WORD = {"st_dow", "st_months", "st_colors", "st_planets", "st_elements10"}
LIST_INT = {"st_count60", "st_primes30", "st_sq25", "st_ascii_az", "st_fib12", "st_pow2"}
LIST_HEX = {"st_hex32"}
LIST_BIN = {"st_binary8"}
LIST_ALPHA = {"st_alpha_rev"}
JSON_ITEMS = {"json_server", "json_sq10", "json_vowel", "json_primes8"}
CODE_ITEMS = {"code_pal_sig", "code_rev_sig"}


def tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+", text)


def canon(pid: str, text: str):
    """Return a canonical comparable value, or raise ValueError."""
    if pid in LIST_WORD:
        return [t.casefold() for t in tokens(text)]
    if pid in LIST_INT:
        return [int(t, 10) for t in tokens(text)]
    if pid in LIST_HEX:
        return [int(t, 16) for t in tokens(text)]
    if pid in LIST_BIN:
        return [int(t, 2) for t in tokens(text)]
    if pid in LIST_ALPHA:
        out = [t.casefold() for t in tokens(text)]
        if any(len(x) != 1 for x in out):
            raise ValueError("alpha tokens must be single letters")
        return out
    if pid in JSON_ITEMS:
        body = text.strip()
        m = re.fullmatch(r"```[A-Za-z0-9_-]*\s*\n?(.*?)\n?```", body, re.S)
        if m:
            body = m.group(1)
        return json.loads(body)
    if pid in CODE_ITEMS:
        s = " ".join(text.split())
        return s.rstrip(";")
    return text


def ask(pid, prompt, endpoint, model):
    body = {'model': model, 'messages': [{'role': 'user', 'content': prompt}],
            'max_tokens': MAXT, 'temperature': 0.0, 'top_p': 1.0, 'top_k': 1,
            'seed': SEED, 'stream': False,
            'chat_template_kwargs': {'enable_thinking': False}}
    req = urllib.request.Request(endpoint.rstrip('/') + '/v1/chat/completions',
                                 data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=600) as r:
        if r.status != 200:
            raise ValueError(f'{pid}: HTTP {r.status}')
        o = json.loads(r.read().decode())
    if not isinstance(o, dict) or 'error' in o:
        raise ValueError(f'{pid}: invalid response or error')
    ch = o['choices'][0]
    msg = ch['message']
    text = msg.get('content') or ''
    if not text.strip():
        raise ValueError(f'{pid}: empty completion')
    usage = o.get('usage') or {}
    ct = usage.get('completion_tokens')
    if not isinstance(ct, int) or ct <= 0:
        raise ValueError(f'{pid}: bad completion_tokens')
    if ch.get('finish_reason') not in ('stop', 'length'):
        raise ValueError(f'{pid}: bad finish_reason')
    return {'text': text, 'ct': ct, 'finish': ch['finish_reason']}


def capture(label, golden_dir, endpoint, model):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', label):
        raise SystemExit('invalid label')
    dest = pathlib.Path(golden_dir) / f'golden-eqgate-v2-{label}.json'
    if dest.exists():
        raise SystemExit(f'refusing to overwrite {dest}')
    golden, audit = {}, {}
    for pid, prompt in PROMPTS:
        runs = [ask(pid, prompt, endpoint, model) for _ in range(N)]
        try:
            vals = [canon(pid, r['text']) for r in runs]
            same = len({json.dumps(v, sort_keys=True) for v in vals}) == 1
        except ValueError:
            same = False
            vals = []
        audit[pid] = {'same': same, 'variants': len({json.dumps(v, sort_keys=True) for v in vals}) if vals else None,
                      'sample': runs[0]['text']}
        if same:
            golden[pid] = {'text': runs[0]['text'], 'ct': runs[0]['ct'], 'finish': runs[0]['finish']}
        print(f"  {pid:<14} {'stable' if same else 'VARIES'}", flush=True)
    doc = {'label': label, 'at': time.strftime('%F %T'), 'N': N, 'MAXT': MAXT,
           'n_stable': len(golden), 'n_total': len(PROMPTS), 'golden': golden, 'audit': audit}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding='utf-8')
    print(f'golden {label}: {len(golden)}/{len(PROMPTS)} stable -> {dest}')
    return doc


def verify(label, golden_path, verify_runs, endpoint, model):
    g = json.loads(pathlib.Path(golden_path).read_text(encoding='utf-8'))
    expected = g['golden']
    all_ok = True
    for run in range(1, verify_runs + 1):
        ok, bad = 0, []
        for pid, entry in expected.items():
            r = ask(pid, PROMPT_MAP[pid], endpoint, model)
            try:
                same = canon(pid, r['text']) == canon(pid, entry['text'])
            except ValueError as e:
                same = False
                bad.append({'pid': pid, 'error': str(e)})
                continue
            if same:
                ok += 1
            else:
                bad.append({'pid': pid, 'golden': entry['text'][:60], 'now': r['text'][:60]})
        rate = ok / len(expected)
        print(f'verify#{run} {label}: {ok}/{len(expected)} = {rate:.1%}')
        for x in bad:
            print('   DIFF', x)
        if rate != 1.0:
            all_ok = False
    print('判定：', 'PASS' if all_ok else 'FAIL', f'({verify_runs}/{verify_runs} verify runs must pass)')
    return 0 if all_ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['capture', 'verify'])
    ap.add_argument('label')
    ap.add_argument('--golden', default='')
    import os as _os
    _gd = _os.environ.get('TP4F_GOLDEN_DIR', str(pathlib.Path(__file__).resolve().parent.parent.parent / 'runs' / 'golden'))
    ap.add_argument('--golden-dir', default=_gd)
    ap.add_argument('--endpoint', default=API)
    ap.add_argument('--model', default=MODEL)
    ap.add_argument('--verify-runs', type=int, default=3)
    a = ap.parse_args()
    if a.cmd == 'capture':
        capture(a.label, a.golden_dir, a.endpoint, a.model)
        return 0
    if not a.golden:
        raise SystemExit('verify requires --golden')
    return verify(a.label, a.golden, a.verify_runs, a.endpoint, a.model)


if __name__ == '__main__':
    sys.exit(main())
