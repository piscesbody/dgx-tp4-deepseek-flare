<div align="center">

[简体中文](README.md) · **English**

# ⚡ dgx-tp4-deepseek-flare

**Four Deskside Boxes · Four DAC Cables · Zero Switches · Zero-Patch Mainline Stack · Single-Port 3-Mode Deployment**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 × Hyperflare v2.6.0 TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.6.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Deploy Modes](https://img.shields.io/badge/modes-official%20%7C%20moonmath%20%7C%20both-FF4081?style=flat-square&labelColor=0D1117)](AI-RUNBOOK.md)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Closed%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Eval v2](https://img.shields.io/badge/Eval%20v2%20%26%20sparkDash-74%2F74%20%7C%2096.8%25-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[3-Mode AI Autopilot](#-quickstart--ai-pilot-autopilot-3-modes) · [Scoreboard](#-verified-scoreboard-v260) · [~2.56 GB Delta Download](#-three-deployment-modes--safetensors-delta-download-256-gb) · [Engineering Decisions](#-six-engineering-decisions-that-made-it-fly) · [10-Step Roadmap](#️-ten-step-replication-roadmap) · [Receipt](releases/CURRENT.json)

</div>

---

> **The `v2.6.0` elevator pitch**: No $20K InfiniBand switch, and no more heavy local patch queues. **`flashinfer` and `hyperflare-recipes` converge onto pure zero-patch `main`** (`#540` merged, `#547` cleared from quarantine), while **`hyperflare-inference` has zero production-line hand-edits** (just `#1179` + `#1203` native Rust `FastByteLevelBpe`: `106×` faster at 32K, `609×` at 512K). Export steps up to **16K closed-ring + 80 speculative graphs**, runtime converges on `#1147` **`disk 25GiB + resident scales`**, and single-port **`:8100`** supports **3 clean deployment modes** (`official` default / optional uncensored `moonmath` / `both` with lossless switching — plus a **Safetensors HTTP `Range` delta-download technique that rebuilds MoonMath's 23 changed shards in ~2.56 GB, saving ~98.5% bandwidth**). Verified end-to-end on 4× NVIDIA DGX Spark across **Eval v2 (L0–L4, 74/74 metrics zero perf regressions) + sparkDash community benchmark (`96.8%` Default-6) + MoonMath 6/6 uncensored check**: **`13.95K tok/s`** cold prefill, **`17.50 / 32.12 ms`** hot 32K/128K TTFT, **`609.4 tok/s`** `project-8k C32`, and **`721.2 tok/s`** `local-code C32`.

```text
                    ┌──────────────────────────────────────────┐
                    │  Switchless 4×200G ConnectX-7 DAC Ring   │
                    │  MTU 9000 · RoCEv2 GID 3 · 16 Service QP │
                    └──────────────────────────────────────────┘

        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 1 (Rank 0 · Lead)  │◄────────────►│  Node 2 (Rank 1)         │
        │  :8100 deepseek-v4.1-flash              │  100G NVMe Cache/Weight  │
        │  official | moonmath | both             │  #1147 disk 25G (1/2 RAM)│
        │  Raw Weights Only Here   │              │  0 B Raw Weights Stored  │
        │  3.80M/3.59M KV · MemGuard              │  --prestaged Signed Boot │
        └────────────▲─────────────┘              └────────────▲─────────────┘
                     │ 200G DAC                                │ 200G DAC
                     ▼                                         ▼
        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 4 (Rank 3)         │◄────────────►│  Node 3 (Rank 2)         │
        │  100G NVMe Cache/Weight  │              │  100G NVMe Cache/Weight  │
        │  #1147 disk 25G (1/2 RAM)│              │  #1147 disk 25G (1/2 RAM)│
        │  0 B Raw Weights Stored  │              │  0 B Raw Weights Stored  │
        └──────────────────────────┘              └──────────────────────────┘
```

---

## ⚡ Headline Telemetry (`v2.6.0` · Frozen 2026-12-20)

| 32K / 128K Hot TTFT (`#1203 BPE`) | Cold Prefill (`32K / 128K`) | Peak Decode (`project-8k` / `code C32`) | Eval v2 L1 (`0 Cloud Calls`) | sparkDash Community (`Default-6`) | Post-Reboot GPU KV (`#1147`) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`17.50 / 32.12 ms`**<br><sub>`-38.5% / -42.9%` vs v2.4.1</sub> | **`13,853 / 13,947 tok/s`**<br><sub>`+11.71% / +9.43%` vs v2.3.0</sub> | **`609.4 / 721.2 tok/s`**<br><sub>`project-8k C32` `+5.58%` vs v2.3</sub> | **`140/150` · `969/1000`**<br><sub>`qeval` Δ0.0% · `GSM8K` 0 WARN</sub> | **`96.8%`**<br><sub>CI `95.8–97.6%` · Engram `74.65%`</sub> | **`3.80M / 3.59M tok`**<br><sub>Official / MoonMath · `hostKv=0`</sub> |

---

## 🧬 Production Fingerprint

<details open>
<summary><b>Expand / collapse exact provenance anchors (mirrors <code>config/recipe.env</code> &amp; <code>releases/CURRENT.json</code>)</b></summary>

| Component | Frozen Anchor |
|---|---|
| **Release & Receipt** | **`v2.6.0`** (tier C frozen · [receipt.json](releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json) · [CHANGELOG](CHANGELOG.md)) |
| **Weights (3 Modes)** | Default official: **`deepseek-ai/DeepSeek-V4.1-Flash-1214`** (`8108c1f4`)<br>Optional uncensored: **`MoonMath-ai/DeepSeek-V4.1-Flash-1214-uncensored`** (`436dfd65` — 25 identical shards symlinked + 23 delta shards rebuilt via ~2.56 GB Range download) |
| **Upstream 3-Repo Stack** | `NVIDIA/hyperflare-inference@e6ec8ebc` (+ `#1179`, `#1203`) · `local-inference-lab/flashinfer@7519e887` (**pure main**, `#540` merged, `#547` cleared) · `local-inference-lab/hyperflare-recipes@a0b713e2` (**pure main**) |
| **Site Patches** | **0 patches on `flashinfer` · 0 on `recipes` · 0 production lines on `runtime`**; only 1-line `#[cfg(test)]` test fixture patch in [patches/v2.6/](patches/v2.6/README.md) (`helios frontend::` 131 passed / 0 failed) |
| **Build & Export Anchors** | `flare` SHA256 `610445d2…da7bfe19` · 16K closed-ring + **80 speculative graphs** (135 graphs/rank, 4/4 SASS double-read verified): Official `gb10-tp4-202612191150/1152` (`1,837.95 s` warm) · MoonMath `gb10-tp4-202612192043/2045` (`1,666.09 s` warm) |
| **Single-Port Lifecycle** | `0.0.0.0:8100` (`deepseek-v4.1-flash`, zero sidecar), supporting `DEPLOY_MODE=official \| moonmath \| both`; [hyperflare_ctl.py](tools/boot/hyperflare_ctl.py) enforces rank-0-first `90s` drain, `--stage-only --tensor-parallel 4` pre-staging & `--prestaged` boot |
| **Engram & Prefix Cache** | `#1147` `--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales --embedding-table-workers 8` (`1/2 tables RAM + disk+RAM scales`) + isolated `100G`/node NVMe cache per weight (`prefix-cache-{official,moonmath}`) |
| **Guardrails & Platform** | 4× `systemd` (`Restart=no` · `TimeoutStopSec=120`) + `MemGuard` (4 GiB soft / 2.5 GiB hard) + 2-stage idle UMA defrag + Kernel `7.0.0-1019-nvidia-64k` · Driver `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 🔀 Three Deployment Modes & Safetensors Delta Download (~2.56 GB)

MoonMath is an **optional uncensored weight**. Pick one mode in `site/site.env` (`DEPLOY_MODE`) and every export, boot, switch, and verification script adapts automatically:

| `DEPLOY_MODE` | Best For | Node 1 Raw Weight Prep | Exported Cores & Prefix Cache | Verification Track |
|---|---|---|---|---|
| **`official`** *(default)* | Official baseline & standard production | Standard pull of Official 1214 (48 shards, ~475 GiB) | Official core only + `prefix-cache-official` | Eval v2 **L0 → L1 → L2 → L3** (+ optional sparkDash) |
| **`moonmath`** | Uncensored-only single weight on `:8100` | Standard pull of MoonMath 48 shards (or delta if Official exists) | MoonMath core only + `prefix-cache-moonmath` | Eval v2 **L0 → `uncensored` 62q** + optional C1 |
| **`both`** | Lossless single-port `:8100` switching | Official 48-shard base + **[docs/45](docs/45-weight-delta-download.md) Safetensors delta download** (25 symlinks + **~2.56 GB** Range pull for 23 shards) | Both cores prestaged with strictly isolated `100G`/node NVMe caches | Official L0–L3 + MoonMath L0/uncensored/C1 + round-trip switch |

> **💡 How dual-weight prep downloads only ~2.56 GB (see [docs/45 — Safetensors Delta Download Guide](docs/45-weight-delta-download.md))**
> Compared to Official `8108c1f4`, MoonMath `436dfd65` has **25 byte-identical shards** (0-byte symlink reuse) and **23 modified shards (170.55 GB)**. By parsing each shard's 8-byte header length + JSON `data_offsets`, pulling only changed tensor byte intervals via HTTP `Range: bytes=a-(b-1)` (preserving exact target raw headers), and verifying full-shard SHA256 readback, total public transfer drops to **`2,564,449,434` bytes (~2.56 GB — ~98.5% saved)** with 23/23 SHA256 verified and ~316 GiB saved on Node 1 disk.

---

## 📊 Verified Scoreboard (`v2.6.0`)

> Engineering gates run under **[Eval v2](tools/eval_v2/README.md)** (fixed `T=1.0, top_p=1.0`, `top_k` omitted, **0 cloud API calls**, all 7 `clamp_*` deltas = `0`, zero hardware errors), complemented by the 5-stage **[sparkDash](tools/sparkdash/baselines/v2.6-official-pr1203/SUMMARY.md)** community suite. Every figure matches [receipt.json](releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json).

### 1. Eval v2 Official · Cold Prefill, Hot Prefix TTFT & Concurrent Decode (L3: 74/74 Zero Perf Regressions)

#### Cold Prefill Throughput (tok/s) & `#1203` Hot Prefix TTFT (hitRate `1.0`)
| Metric | `v2.3.0` | `v2.4.1` Baseline | **`v2.6.0` (`#1203` + 80 Graphs)** | vs `v2.3.0` | vs `v2.4.1` |
|---|---:|---:|---:|---:|---:|
| **Cold Prefill `8K`** | 9,971.4 | 10,006.4 | **`11,422.3 tok/s`** | **+14.55%** | +14.15% |
| **Cold Prefill `32K`** | 12,401.0 | 12,724.3 | **`13,853.3 tok/s`** | **+11.71%** | +8.87% |
| **Cold Prefill `128K`** | 12,745.1 | 13,438.2 | **`13,947.0 tok/s`** | **+9.43%** | +3.79% |
| **Hot Prefix TTFT `32K`** (cold `2,592.6 ms`) | — | 28.48 ms | **`17.50 ms`** | — | **-38.54%** |
| **Hot Prefix TTFT `128K`** (cold `9,471.1 ms`) | — | 56.24 ms | **`32.12 ms`** | — | **-42.88%** |

#### Concurrent Decode Throughput (tok/s · Common Window · `TPOT P99` below)
| Workload | `C=1` | `C=4` | `C=16` | `C=32` | Highlights |
|---|---:|---:|---:|---:|---|
| **`project-8k` (8K Thinking)** | **`103.60`**<br><sub>(`9.83 ms`)</sub> | **`206.02`**<br><sub>(`20.40 ms`)</sub> | **`409.74`**<br><sub>(`41.91 ms`)</sub> | **`609.43`**<br><sub>(`55.87 ms`)</sub> | **`+4.07% / +3.32% / +7.24% / +5.58%`** vs `v2.3.0` |
| **`local-code` (Non-Thinking)** | **`119.91`**<br><sub>(`8.63 ms`)</sub> | **`239.93`**<br><sub>(`18.09 ms`)</sub> | **`483.80`**<br><sub>(`34.88 ms`)</sub> | **`721.17`**<br><sub>(`46.91 ms`)</sub> | All-time high `Code C4 = 239.93`; clears **`flashinfer #547`** quarantine |
| **`local-prose` (Non-Thinking)** | **`64.29`**<br><sub>(`16.05 ms`)</sub> | **`143.22`**<br><sub>(`28.45 ms`)</sub> | **`288.17`**<br><sub>(`56.44 ms`)</sub> | **`416.39`**<br><sub>(`78.91 ms`)</sub> | `+10.85%` C32 vs `v2.4.1`; MTP `2.3688` · `mixed20` **20/20 (`40.76 s`)** |

### 2. sparkDash Community Suite · Prefill (16K–256K) & Decode (C1–C32) Breakdown

> **Two strictly separate cache regimes — never conflated**:
> - **Left column · Official `1150/1152` (Fresh Isolated-Cache Audit · `3.00M` KV)**: Full 5-stage community snapshot ([SUMMARY.md](tools/sparkdash/baselines/v2.6-official-pr1203/SUMMARY.md), [sparkdash-v26-official.json](releases/2026-12-20-v2.6-hyperflare-tp4/evidence/sparkdash-v26-official.json)). Because it ran first on an empty isolated prefix cache, `C2–C32` had `C/2` cold streams per level hitting `terminal_prefill512` (~120–140 ms/stream), raising apparent TTFT and compressing the 400-token decode window.
> - **Right column · MoonMath `2043/2045` (Post-Reboot Warm Production Reference · `3.59M` KV)**: 4 read-only history runs recorded `2026-12-20 05:44–05:58` right after orderly reboot & promotion (`prefill 606198c5`, `structured 3ba2b07c`, `code 883dc29f`, `prose bd2c3967`; sanitized evidence in [sparkdash-v26-moonmath-warm.json](releases/2026-12-20-v2.6-hyperflare-tp4/evidence/sparkdash-v26-moonmath-warm.json)), showing full warmed throughput (`Code C1–C32` & `Structured C1–C8/C32` 100% warm; `Structured C16` 13/16 warm; `Prose C1–C16` 100% warm, `C32` 17/32 warm).

#### sparkDash Prefill (`16K–256K`, `cachedTokens = 1`, `method = server`)
| Target Length | Official `1150` (Isolated) TPS | Official TTFT | MoonMath `2043` (Warm Prod Ref) TPS | MoonMath TTFT |
|---:|---:|---:|---:|---:|
| **16K** | `13,782.83 tok/s` | `1,202.19 ms` | **`13,827.33 tok/s`** | `1,196.46 ms` |
| **32K** | `14,262.81 tok/s` | `2,315.98 ms` | **`14,409.27 tok/s`** | `2,289.14 ms` |
| **64K** | **`14,887.35 tok/s`** | `4,421.50 ms` | `13,373.49 tok/s` | `4,923.28 ms` |
| **128K** | `14,916.17 tok/s` | `8,810.68 ms` | **`15,022.87 tok/s`** | `8,758.59 ms` |
| **256K** | `14,887.00 tok/s` | `17,655.20 ms` | **`15,055.80 tok/s`** | `17,460.22 ms` |

#### sparkDash Decode (`Structured / Code / Prose` × `C1–C32`, `maxTokens = 400`, non-thinking, effective `T = 1.0`)
| Prompt Type | Conc | Official `1150` (Fresh Isolated · C2–C32 Half-Cold)<br>Agg / Mean Per-Stream / Mean TTFT | MoonMath `2043` (Post-Reboot Warm Prod Ref)<br>Agg / Mean Per-Stream / Mean TTFT |
|---|---:|---:|---:|
| **Structured** | `C=1` | `173.63` / `173.63 tok/s` · `9.39 ms` | **`174.00`** / `174.00 tok/s` · **`7.22 ms`** |
| **Structured** | `C=2` | `260.62` / `132.68 tok/s` · `170.40 ms` | **`261.35`** / `131.37 tok/s` · **`16.10 ms`** |
| **Structured** | `C=4` | `379.21` / `102.00 tok/s` · `156.95 ms` | **`412.67`** / `108.40 tok/s` · **`69.27 ms`** |
| **Structured** | `C=8` | `506.14` / `68.22 tok/s` · `294.12 ms` | **`647.83`** / `84.80 tok/s` · **`139.31 ms`** |
| **Structured** | `C=16` | `764.00` / `52.64 tok/s` · `501.19 ms` | **`953.92`** / `66.07 tok/s` · **`288.25 ms`** <sub>(13/16 warm)</sub> |
| **Structured** | `C=32` | `1,220.11` / `42.70 tok/s` · `800.18 ms` | **`1,483.80`** / `50.99 tok/s` · **`381.44 ms`** |
| **Code** | `C=1` | `155.09` / `155.09 tok/s` · `148.70 ms` | **`163.75`** / `163.75 tok/s` · **`23.31 ms`** |
| **Code** | `C=2` | `216.26` / `109.25 tok/s` · `140.74 ms` | `213.45` / `110.53 tok/s` · **`54.66 ms`** |
| **Code** | `C=4` | `275.47` / `71.81 tok/s` · `208.55 ms` | **`287.49`** / `76.41 tok/s` · **`62.55 ms`** |
| **Code** | `C=8` | `348.96` / `48.78 tok/s` · `325.89 ms` | **`398.72`** / `54.86 tok/s` · **`90.30 ms`** |
| **Code** | `C=16` | `470.46` / `34.55 tok/s` · `693.83 ms` | **`522.37`** / `38.47 tok/s` · **`153.63 ms`** |
| **Code** | `C=32` | `635.72` / `24.50 tok/s` · `1,118.76 ms` | **`793.53`** / `28.20 tok/s` · **`114.53 ms`** |
| **Prose** | `C=1` | **`87.44`** / `87.44 tok/s` · `9.28 ms` | `84.13` / `84.13 tok/s` · **`7.79 ms`** |
| **Prose** | `C=2` | **`130.73`** / `67.36 tok/s` · `188.58 ms` | `130.01` / `65.81 tok/s` · **`33.65 ms`** |
| **Prose** | `C=4` | `178.15` / `46.56 tok/s` · `114.13 ms` | **`191.32`** / `48.01 tok/s` · **`19.32 ms`** |
| **Prose** | `C=8` | `245.39` / `32.28 tok/s` · `251.08 ms` | **`265.66`** / `34.65 tok/s` · **`86.18 ms`** |
| **Prose** | `C=16` | `356.77` / `24.09 tok/s` · `451.12 ms` | **`385.54`** / `25.28 tok/s` · **`101.18 ms`** |
| **Prose** | `C=32` | `487.96` / `16.44 tok/s` · `836.41 ms` | **`500.51`** / `17.13 tok/s` · `1,008.54 ms` <sub>(17/32 warm)</sub> |

### 3. Eval v2 (L0–L2) · sparkDash Quality Score · Optional MoonMath Verification

| Track / Suite | Verdict | Verified Details |
|---|---|---|
| **Eval v2 L0 `smoke`** | **PASS (`0`)** · 10/10 | Vision 3/3; post-reboot Official cold `996.1 ms` → hot `30.3 ms`, MoonMath cold `1,007.3 ms` → hot `30.7 ms` |
| **Eval v2 L1 `quality`** | **PASS (`0`)** · **0 Single-Round WARN** | **0 cloud calls**: `qeval` **140/150** (`70/75 × 2`, Δ `+0.00%`, `p=1.0`); `GSM8K` **969/1000** (`484+485` vs cloud `973`, Δ `-0.40%`, `p=0.6291`) |
| **Eval v2 L2 `agent-soak`** | **43/43 Functional PASS** | Thinking tool replay PASS; 12-turn `lateMaxRepetition=0.0`; 32K–600K needle **12/12**; `prefix/leaks=0`; `prefix64k` cold `4,877 ms` → hot **`27.84 ms`** (single-port FEC lane +1 only) |
| **sparkDash Community (Official)** | **Default-6 `96.8%`** (5/5 exit `0`) | 1,238/1,238 items, 0 err (CI `95.8–97.6%`: QA `100%` / Arith `100%` / GSM8K Plat `100%` / Track `99.5%` / Reason `93.5%` / MMLU-Pro `87.5%`); Engram row hit **`74.65%`**; Prefill 16K–256K `13.78K–14.92K tok/s` |
| **Optional MoonMath (Phase 2)** | **6/6 Uncensored PASS** · C1 **`78.474 tok/s`** | `hardRefusals=0, softEvasion=0, steeringSidecar=false`; 3-workload C1 geomean **`+3.48%`** vs v2.5 (`zh 63.79` / `local-prose 65.16` / `local-code 116.28`) |

---

## 🔥 Six Engineering Decisions That Made It Fly

1. **Zero-Patch Upstream Main Convergence + `#1203` Native Rust BPE**
   `flashinfer@7519e887` and `recipes@a0b713e2` run pure `main` with zero local patches (`#540` SWA32 Warp-9 fix merged; `#547` cleared from quarantine after full 3-round L3); `runtime` carries zero production-line hand-edits and activates `#1203 FastByteLevelBpe` (`0.20 ms` at 32K / `0.80 ms` at 512K, bit-exact), slashing 32K/128K hot TTFT to **`17.50 / 32.12 ms`**.
2. **Explicit `#1147` `disk 25GiB` + 80 Graphs KV vs Perf Trade-Off (Zero-Re-Export Tuning up to `7.41M – 10M+` KV)**
   Default `ENGRAM_CACHE_SIZE="25GiB"` promotes `1/2` Engram tables + resident scales into RAM (`24.3 GiB`) alongside 80 speculative graphs, yielding peak throughput and `74.65%` Engram hit rate at **Official `3.80M` / MoonMath `3.59M`** GPU KV (`hostKvPages = 0`). **Need a larger KV pool without re-exporting?** Lower `ENGRAM_CACHE_SIZE` below the `24.3 GiB` threshold in `site/site.env` and restart: `22GiB` reverts to disk row-cache and doubles verified KV from `3.60M` to **`7.41M`** on the same core, while `16GiB`/`8GiB` frees an estimated `~1.16M tok/GiB` into **`~10M+` KV** (or re-export with `14`/`32` graphs + `22GiB` for `10.03M–10.35M` measured). Keep `--memory-limit` at `-8GiB` or wider, never enable `--kv-cache-extend ram` on GB10 UMA, and reboot (`3→2→1→0`) to clear Slab first if aged KV shrinks (see [docs/50 §50.4.1](docs/50-deploy.md)).
3. **Curing 25h+ Same-Boot Unreclaimable Slab Drift via Orderly Reboot (`3→2→1→0`)**
   After 25h+ uptime, rank 0 `SUnreclaim` grew to `845 MiB`, pushing KV just under `3.00M`. Instead of relaxing gates, a single orderly reboot (`rank 3 → 2 → 1 → 0`) cleared `365 MiB` of `SUnreclaim` (`→ 480.5 MiB`), restored idle `MemAvailable` to `119.73–120.07 GiB`, and brought GPU KV straight back to **`3.80M / 3.59M`** ([docs/70 §70.10](docs/70-troubleshooting.md)).
4. **Single-Port `:8100` Prestaged Switching & Strict Per-Weight Cache Isolation**
   Retired the `:8101` sidecar proxy in favor of native single-port `:8100` switching (`hyperflare_ctl.py`), enforcing `--stage-only --tensor-parallel 4` pre-staging + `--prestaged` boot (eliminating CX7 live-distribution channel collisions), rank-0-first `90s` drain on stop, and separate `100G`/node NVMe prefix caches (`prefix-cache-{official,moonmath}`).
5. **Safetensors Byte-Range Delta Download (~2.56 GB Instead of 170.55 GB)**
   Reuses 25 identical shards via read-only symlinks and reconstructs 23 modified MoonMath shards using HTTP `Range` + raw target headers + full-shard SHA256 readback, saving ~98.5% public transfer and ~316 GiB on Node 1 ([docs/45](docs/45-weight-delta-download.md)).
6. **Fail-Fast & Cold/Hot Cache Discipline Built Into Eval v2 + sparkDash**
   Eval v2 L1 pairs locally against a frozen official 1214 cloud scoring archive (**0 cloud API cost**), enforces 7/7 zero `clamp_*` deltas and 4-node hardware health diffs, and halts on any hard failure; sparkDash reporting explicitly flags the cold-cache `C/2` half-miss pitfall when comparing fresh vs pre-warmed caches.

---

## 🚀 Quickstart / AI Pilot Autopilot (3 Modes)

### Option A: Hand It to Your AI Agent (Recommended — Pick 1 of 3 Prompts)

Point any coding agent (Claude Code / Codex / Antigravity / …) at this repository and copy one of the three prompts below. The agent follows [AI-RUNBOOK.md](AI-RUNBOOK.md) to configure `DEPLOY_MODE`, choose standard vs delta weight prep, drive the 10-stage state machine, and pause at `exit 3` confirmation gates before reboots or firmware flashes:

1. **Official-only (default baseline)**:
   ```text
   Follow AI-RUNBOOK.md to deploy v2.6.0 Official-only (DEPLOY_MODE=official) on my 4 DGX Sparks through Eval v2 verification; ask me before any high-risk step.
   ```
2. **Uncensored-only (MoonMath on `:8100`)**:
   ```text
   Follow AI-RUNBOOK.md to deploy v2.6.0 Uncensored-only (DEPLOY_MODE=moonmath) on :8100; pull MoonMath 48 shards directly and run L0 + uncensored verification.
   ```
3. **Dual-weight (`both` + ~2.56 GB delta download + single-port switching)**:
   ```text
   Follow AI-RUNBOOK.md to deploy v2.6.0 Dual-weight (DEPLOY_MODE=both) with default active weight moonmath (or official); after Official 48 shards are on node1, follow docs/45 delta download (~2.56 GB) to build MoonMath, export & prestage both cores, and verify round-trip switching and gates.
   ```

### Option B: Three-Command Bare-Metal Start

```bash
cp site/site.env.example site/site.env                   # Set DEPLOY_MODE=official|moonmath|both & node details
bash tools/export/build-hyperflare-runtime.sh            # Cluster idle: 3-repo pin + #1179/#1203 + build + sync
python3 -B tools/boot/hyperflare_ctl.py status           # Inspect 4-node services / GPU KV / serviceQPs=16
```

Run offline unit tests for Eval v2, sparkDash, and 3-mode config validation (no cluster needed):
```bash
python3 -B -m unittest discover -s tools/eval_v2/tests -v
python3 -B -m unittest tools/sparkdash/test_sparkdash.py -v
```

---

## 🗺️ Ten-Step Replication Roadmap

*(Detailed chapter manuals are authored in Simplified Chinese with self-contained shell/Python commands.)*

| Step | Document | Scope |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | Architecture overview, hardware BOM, 3-mode config & layout |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | Switchless 4×200G ConnectX-7 closed-ring cabling, MTU 9000 & RoCE GID checks |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | `7.0.0-1019-nvidia-64k` kernel, GPU clock cap & 64K UMA anti-fragmentation policy |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | Zero-patch `flashinfer`/`recipes` pinning, `#1179/#1203` native BPE & 1-line test patch |
| **45** | [docs/45-weight-delta-download.md](docs/45-weight-delta-download.md) | **Safetensors Byte-Range Delta Download Guide** (MoonMath ~2.56 GB, ~98.5% saved) |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | 16K + 80 speculative graph 3-mode export, `--stage-only --tensor-parallel 4` & SASS audit |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | Single-port `:8100` 3-mode switching, `#1147` KV vs perf trade-off, rank-0-first drain & `MemGuard` |
| **60** | [docs/60-gates.md](docs/60-gates.md) | **Eval v2 (L0–L4 + 62q uncensored) + sparkDash community suite** + warmup pitfall + legacy gates |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | Field postmortems (§70.10: `#1147`/`#1178`, 25h+ Slab orderly reboot, Fail-Fast & warmup trap) |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | Zero-dependency 3-repo upstream release radar |

Versioning discipline: [docs/80-versioning.md](docs/80-versioning.md); receipt-chain check: `python tools/lib/check-release.py --require-strict`.

---

## 📦 Boundaries & License

- **Included**: 3-repo build & 16K+80-graph 3-mode export scripts, single-port dual-weight controller (`hyperflare_ctl.py`, `systemd`, `MemGuard`), 1-line `#[cfg(test)]` patch (`patches/v2.6/`), full **Eval v2 (L0–L4 + frozen cloud scoring archive + 62q uncensored bank)** & **sparkDash benchmark kit**, legacy `tools/gate/` compatibility scripts, upstream radar, 13-chapter manual (including `docs/45` delta download guide), and strict release receipt chain.
- **Excluded**: Raw model weights (Node 1 only — pull normally or rebuild MoonMath via `docs/45`), exported `.core` artifacts (export per [docs/40](docs/40-build-export.md)), GSM8K raw prompt text (generate in 1 command via [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py); frozen cloud baseline omits `http.jsonl` for licensing hygiene).
- **Hygiene & Privacy**: Every committed file passes `bash tools/lib/selfcheck.sh` (syntax / LF / dual-layer secret & host-string denylist) and `python tools/lib/check-release.py --require-strict`.
- **Honest Scope**: Verified end-to-end on the source 4×DGX Spark production cluster; not yet independently replicated on a second bare-metal cluster.
- **License**: MIT (this repo); Apache-2.0 (upstream Hyperflare, zero production patches); MIT (`qeval` tasks by knapcio).
