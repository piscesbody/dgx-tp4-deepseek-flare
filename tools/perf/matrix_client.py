#!/usr/bin/env python3
"""性能门全矩阵：c1/c2/c4/c8/c16 × {prose, code} + prefill 阶梯。

口径（与 sd_bench / lux 合同一致，不得改）：
  DE  agg = sum(completion-1) / (max(t_last) - min(t_first))，每档取 runs 次中位
  PR  tok/s = usage.prompt_tokens / (t_first - t_req)，每档 fresh salt

每次突发同时抓 /metrics 前后差值，便于把吞吐拆成「每轮 GPU 时间」与「每轮 token 数」。
只发请求、只读指标；不重启、不改服务。
"""
import argparse, concurrent.futures, importlib.util, json, pathlib, statistics, time, uuid
import requests

_REPO = pathlib.Path(__file__).resolve().parent.parent.parent
import os as _os
ROOT = pathlib.Path(_os.environ.get('TP4F_RUNS_DIR', str(_REPO / 'runs')))
SD = _os.environ.get('TP4F_SD_BENCH', '')
if not SD:
    raise SystemExit('需设置 TP4F_SD_BENCH 指向 sd_bench_v019.py（DE/PR 口径基准；获取见 docs/90 待获取清单）')
sp = importlib.util.spec_from_file_location('sd', SD)
S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)

URL = 'http://127.0.0.1:8100'


def metrics():
    t = requests.get(URL + '/metrics', timeout=15).text
    d = {}
    for ln in t.splitlines():
        if ln.startswith('flare_'):
            try:
                k, v = ln.rsplit(' ', 1)
                d[k] = float(v)
            except ValueError:
                pass
    return d


def agg_metric(d, prefix):
    return sum(v for k, v in d.items() if k.startswith(prefix + '{') or k == prefix)


KEYS = ['flare_speculative_rounds_total', 'flare_speculative_emitted_tokens_total',
        'flare_speculative_accepted_drafts_total', 'flare_speculative_offered_drafts_total',
        'flare_speculative_gpu_nanoseconds_total', 'flare_replay_gpu_nanoseconds_total',
        'flare_replay_readiness_wait_nanoseconds_total', 'flare_engram_disk_wait_nanoseconds_total',
        'flare_requests_admitted_total', 'flare_prefill_tokens_total']


def delta(before, after):
    return {k: round(agg_metric(after, k) - agg_metric(before, k), 3) for k in KEYS}


def stream(prompt, think, cap):
    body = {'model': 'deepseek-v4.1-flash',
            'messages': [{'role': 'user', 'content': prompt}],
            'temperature': 0., 'top_p': 1., 'max_tokens': cap,
            'chat_template_kwargs': {'enable_thinking': think},
            'stream': True, 'stream_options': {'include_usage': True}}
    t_req = time.perf_counter()
    first = last = None; usage = {}; finish = None
    with requests.post(URL + '/v1/chat/completions', json=body, stream=True, timeout=1200) as r:
        r.raise_for_status()
        for line in r.iter_lines(chunk_size=1):
            if not line.startswith(b'data:'):
                continue
            b = line[5:].strip()
            if b == b'[DONE]':
                break
            obj = json.loads(b)
            if obj.get('usage'):
                usage = obj['usage']
            for ch in obj.get('choices', []):
                d = ch.get('delta') or {}
                if d.get('content') or d.get('reasoning_content'):
                    last = time.perf_counter()
                    if first is None:
                        first = last
                finish = ch.get('finish_reason') or finish
    if first is None:
        raise ValueError('missing stream timing')
    if last is None:
        last = first
    return {'completion': usage.get('completion_tokens', 0),
            'prompt_tokens': usage.get('prompt_tokens', 0),
            'cached_tokens': (usage.get('prompt_tokens_details') or {}).get('cached_tokens'),
            't_req': t_req, 't_first': first, 't_last': last,
            'ttft': first - t_req, 'finish': finish}


def run_de(kind, c, runs, cap=400, think=False):
    for _ in range(2):
        stream(S.de_warmup_prompt(kind), think, 32)
    rows = []
    for rep in range(runs):
        before = metrics()
        if before.get('flare_active_requests') != 0:
            raise RuntimeError('BUSY before burst')
        prompts = S.de_prompt(kind, c)
        with concurrent.futures.ThreadPoolExecutor(max_workers=c) as pool:
            outs = list(pool.map(lambda p: stream(p, think, cap), prompts))
        after = metrics()
        adm = after.get('flare_requests_admitted_total', 0) - before.get('flare_requests_admitted_total', 0)
        if adm != c:
            raise RuntimeError(f'CONTAMINATED admissions={adm} want {c}')
        agg = sum(o['completion'] - 1 for o in outs) / (max(o['t_last'] for o in outs) - min(o['t_first'] for o in outs))
        d = delta(before, after)
        rounds = d['flare_speculative_rounds_total']
        rows.append({'kind': kind, 'c': c, 'rep': rep, 'agg': round(agg, 2),
                     'think': think,
                     'cached_tokens': [o.get('cached_tokens') for o in outs],
                     'emitted': d['flare_speculative_emitted_tokens_total'],
                     'tokens_per_round': round(d['flare_speculative_emitted_tokens_total'] / rounds, 3) if rounds else None,
                     'gpu_ms_per_round': round(d['flare_speculative_gpu_nanoseconds_total'] / 1e6 / rounds, 3) if rounds else None,
                     'gpu_share': round(d['flare_replay_gpu_nanoseconds_total'] / 1e6 / (max(o['t_last'] for o in outs) - min(o['t_first'] for o in outs)) / 1000, 3),
                     'finish': sorted({o['finish'] for o in outs}),
                     'metrics': d})
        print(f"  {kind} c{c} rep{rep}: agg={agg:.2f}", flush=True)
    return rows


def run_pr(sizes, runs):
    stream(S.build_pr_prompt(512, uuid.uuid4().hex[:8]), False, 8)
    rows = []
    for n in sizes:
        for rep in range(runs):
            salt = uuid.uuid4().hex[:8]
            o = stream(S.build_pr_prompt(n, salt), False, 8)
            pt = o['prompt_tokens'] or n
            rows.append({'target': n, 'rep': rep, 'prompt_tokens': pt,
                         'cached_tokens': o.get('cached_tokens'),
                         'ttft_s': round(o['ttft'], 3),
                         'tok_s': round(pt / o['ttft'], 1) if o['ttft'] > 0 else None,
                         'finish': o['finish']})
            print(f"  pr {n} rep{rep}: {pt} tok / {o['ttft']:.3f}s = {pt/o['ttft']:.1f} tok/s", flush=True)
    return rows


def main():
    global URL
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True)
    ap.add_argument('--url', default=URL)
    ap.add_argument('--out-root', default=str(ROOT))
    ap.add_argument('--think', action='store_true')
    ap.add_argument('--runs', type=int, default=3)
    ap.add_argument('--conc', default='1,2,4,8,16')
    ap.add_argument('--kinds', default='prose,code')
    ap.add_argument('--pr', default='8192,32768,65536')
    ap.add_argument('--pr-runs', type=int, default=2)
    a = ap.parse_args()
    URL = a.url
    out = pathlib.Path(a.out_root) / a.label
    out.mkdir(parents=True, exist_ok=False)
    requests.get(URL + '/health', timeout=10).raise_for_status()

    m0 = metrics()
    meta = {'label': a.label, 'ts': time.strftime('%F %T'), 'runs': a.runs,
            'url': URL, 'think': a.think,
            'kv_tokens': m0.get('flare_total_kv_tokens'),
            'uptime_s': m0.get('flare_uptime_seconds')}

    de = []
    for kind in [k.strip() for k in a.kinds.split(',') if k.strip()]:
        for c in [int(x) for x in a.conc.split(',') if x.strip()]:
            de += run_de(kind, c, a.runs, think=a.think)

    pr = []
    if a.pr:
        pr = run_pr([int(x) for x in a.pr.split(',') if x.strip()], a.pr_runs)

    summ = {}
    for kind in {r['kind'] for r in de}:
        for c in {r['c'] for r in de}:
            xs = [r['agg'] for r in de if r['kind'] == kind and r['c'] == c]
            summ[f'{kind}/c{c}'] = {'median': round(statistics.median(xs), 2), 'min': min(xs), 'max': max(xs)}
    prs = {}
    for n in {r['target'] for r in pr}:
        xs = [r['tok_s'] for r in pr if r['target'] == n]
        prs[str(n)] = {'median': round(statistics.median(xs), 1), 'min': min(xs), 'max': max(xs)}

    (out / 'matrix.json').write_text(json.dumps({'meta': meta, 'de': de, 'pr': pr,
                                                 'summary': summ, 'prefill': prs}, indent=2))
    print(json.dumps({'summary': summ, 'prefill': prs}, indent=1), flush=True)


if __name__ == '__main__':
    main()
