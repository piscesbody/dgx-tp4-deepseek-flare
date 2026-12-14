<div align="center">

[简体中文](README.md) · **English**

# ⚡ dgx-tp4-deepseek-flare

**Four Deskside Boxes · Four DAC Cables · Zero Switches · A 1M-Context Frontier Model Locked in a Closed Ring**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 × Hyperflare TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.2.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Closed%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Quality](https://img.shields.io/badge/quality%20gates-7%2F7%20PASS-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json)
[![Perf](https://img.shields.io/badge/official%20GB10-7%2F7%20stable__gain-FF4081?style=flat-square&labelColor=0D1117)](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[Quickstart](#-quickstart--ai-pilot-autopilot) · [Benchmarks](#-verified-scoreboard-v220) · [Engineering Decisions](#-five-engineering-decisions-that-made-it-fly) · [Sweet Spot](#-32c-concurrency-sweet-spot) · [9-Step Guide](#-nine-step-replication-roadmap) · [Receipt](releases/CURRENT.json)

</div>

---

> **The elevator pitch**: No $20K InfiniBand switch, and no "it technically boots" toy configs. This repository distills a battle-tested, production-frozen **`DeepSeek-V4.1-Flash-1214`** deployment on **4× NVIDIA DGX Spark (GB10 · 128 GiB UMA/node)** — verified across **7/7 quality gates** and **7/7 official GB10 performance gates**. From 64 KiB bare-metal kernel & switchless 4×200G ConnectX-7 closed-ring setup, to 3-repo upstream compilation with just **2 surgical Rust patches**, 16K closed-ring ABI 15 core export, `systemd` + UMA `MemGuard` guardrails, all the way to a **9.90M-token GPU KV pool, 13.4K tok/s cold prefill, and 568.8 tok/s high-concurrency decode**.

```text
                    ┌──────────────────────────────────────────┐
                    │  Switchless 4×200G ConnectX-7 DAC Ring   │
                    │    MTU 9000 · RoCEv2 GID 3 · 0 Switch    │
                    └──────────────────────────────────────────┘

        ┌─────────────────────────┐   200G DAC   ┌─────────────────────────┐
        │  Node 1 (Rank 0 · Lead) │◄────────────►│  Node 2 (Rank 1)        │
        │  :8100 OpenAI API       │              │  100G NVMe Prefix Cache │
        │  475G HF Weights (Only!)│              │  22G Disk Engram        │
        │  9.90M GPU KV · MemGuard│              │  0 B Raw Weights Stored │
        └────────────▲────────────┘              └────────────▲────────────┘
                     │ 200G DAC                               │ 200G DAC
                     ▼                                        ▼
        ┌─────────────────────────┐   200G DAC   ┌─────────────────────────┐
        │  Node 4 (Rank 3)        │◄────────────►│  Node 3 (Rank 2)        │
        │  100G NVMe Prefix Cache │              │  100G NVMe Prefix Cache │
        │  22G Disk Engram        │              │  22G Disk Engram        │
        │  0 B Raw Weights Stored │              │  0 B Raw Weights Stored │
        └─────────────────────────┘              └─────────────────────────┘
```

---

## ⚡ Headline Telemetry (`v2.2.0` · Frozen 2026-12-15)

| Peak Cold Prefill (`128K`) | Peak Throughput (`project-8k C=32`) | GPU KV Pool / Rank | `GSM8K` Accuracy | `needle 600K` | Strict `tool_gate` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`13,426 tok/s`**<br><sub>med 13,308 · 114.1% of official</sub> | **`568.8 tok/s`**<br><sub>peak 578.0 · 113.6% of official</sub> | **`9,903,104 tok`**<br><sub>+ 100G/node NVMe cache</sub> | **`97.2%`**<br><sub>486/500 · 0 err · Δ+5</sub> | **`29.37 s`**<br><sub>394,714 exact tok match</sub> | **`20/20 × 2`**<br><sub>0 derail · no workaround</sub> |

---

## 🧬 Production Fingerprint

<details open>
<summary><b>Expand / collapse exact provenance anchors (mirrors <code>config/recipe.env</code> &amp; <code>releases/CURRENT.json</code>)</b></summary>

| Component | Frozen Anchor |
|---|---|
| **Release & Receipt** | **`v2.2.0`** (tier C frozen · [receipt.json](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json) · [CHANGELOG](CHANGELOG.md)) |
| **Model Weights** | **`deepseek-ai/DeepSeek-V4.1-Flash-1214`** (`8108c1f4`, 475.26 GiB, **Node 1 only** — peers store zero raw HF weights) |
| **Upstream 3-Repo Stack** | `NVIDIA/hyperflare-inference@2b4676da` (+6 PRs) · `local-inference-lab/flashinfer@9c1dd0ac` (incl. `#469/#502` +4 PRs) · `local-inference-lab/hyperflare-recipes@07fa087d` (+`#299`) |
| **Site Patches** | **0 patches** on `recipes` & `flashinfer`; only **2 minimal Rust patches** on `runtime` ([patches/v2.2/](patches/v2.2/README.md)): ① `FLARE_ENGRAM_IO_DEPTH=1024` on `#929`; ② `ToolChoice::Named` |
| **Build Anchors** | `flare` SHA256 `e927c1e8…c1cae9` · Core `gb10-tp4-202612141540` (16K closed-ring `ring_rsag_allreduce=True` + canonical LCM MXFP4) |
| **Runtime & Guardrails** | 4× `systemd` user units (`Restart=no` · `TimeoutStopSec=120`) + UMA `MemGuard` (soft 4 GiB / hard 2.5 GiB `SIGKILL`) · `:8100` · `deepseek-v4.1-flash` |
| **Storage & Memory** | `22 GiB` disk Engram (8 workers) + `100G`/node NVMe prefix cache (`--prefix-cache-drain-on-shutdown=90s`) · Steady online `MemAvailable = 9.75–10.12 GiB` |
| **Host Platform** | Kernel `7.0.0-1019-nvidia-64k` · Driver `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 📊 Verified Scoreboard (`v2.2.0`)

> Measured on a clean post-reboot 4-node production-identical topology. Full machine-readable evidence in [releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json](releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json).

### 1. Performance Gate: **7/7 Official GB10 Cells `stable_gain: true`**

#### Cold Prefill Throughput (tok/s)
| Prompt Length | Official GB10 Baseline | `v2.1.0` (1017) | **`v2.2.0` (1214 Live)** | vs `v2.1.0` | vs Official GB10 |
|---:|---:|---:|---:|---:|---:|
| **2K** | — | 6,385.6 | **`7,225.9`** (peak `7,325.9`) | **+13.2%** | — |
| **8K** | 9,710.0 | 10,187.2 | **`10,633.0`** (peak `10,813.9`) | **+4.4%** | **109.5%** |
| **32K** | 11,337.0 | 12,583.9 | **`13,084.3`** (peak `13,154.0`) | **+4.0%** | **115.4%** |
| **64K** | — | 12,807.8 | **`13,317.9`** (peak **`13,423.4`**) | **+4.0%** | — |
| **128K** | 11,658.0 | 12,823.5 | **`13,308.3`** (peak **`13,426.3`**) | **+3.8%** | **114.1%** |

#### Decode Throughput (tok/s · MTP `drafts=7`, `alpha=1.0`)
| Workload | `C=1` | `C=2` | `C=4` | `C=8` | `C=16` | `C=32` | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| **`project-8k` (8K Thinking)** | **`94.34`** | — | **`196.39`** | — | **`382.40`** | **`568.80`** | C4 peak `204.68`; C32 peak **`577.98`** (113.6% official) |
| **`local-code` (Non-Thinking)** | **`112.07`** | **`160.86`** | **`232.69`** | **`313.66`** | **`466.21`** | — | C1 peak `120.36`; all-time highs at C4–C16 |
| **`local-prose`** | **`61.19`** | — | — | — | **`279.76`** | — | +4.8% high-concurrency gain over `v2.1.0` |

### 2. Quality Gate: **7/7 PASS (Native 1214 — Zero `dsml.rs` Workaround)**

| Gate | Measured Result | Verdict & Notes |
|---|---|---|
| **`qeval`** (75 tasks) | **`71 / 75`** | **`100.0%` (75/75)** per-question agreement with official cloud (`reason 16/16`, `prose 5/5`) |
| **`GSM8K ×2`** (2×500q) | **`97.2%` / `95.8%`** | `486/500` & `479/500`, **0 errors**, Δ+5 above official 1017 baseline, McNemar `p = 0.3323 / 0.8145` |
| **`needle 600k`** | **PASS (`29.37 s`)** | `prompt_tokens = 394,714` exact token-for-token match, fastest run on record |
| **`eqgate_v2 ×3`** | **`20/20 × 3`** | 100.0% semantic stability on both isolated loopback & public cutover |
| **`align.py`** | **`ALIGNED`** | All sub-gates green |
| **`tool_gate`** (20 scenarios × 2 temps) | **`20/20 @ T=0.0 & 0.3`** | **0 derailments** — `dsml.rs` dedup workaround removed, 1214 passes natively |
| **Public 60s Soak** | **`43.5 s` ready** | 12/12 `/health=200` (max `47 ms`), `MemAvailable = 9.75–10.12 GiB` |

---

## 🎯 32c Concurrency Sweet Spot

Setting `--max-concurrency 32` is about **absorbing bursts without 503 queuing and saturating offline batches**, not running 32 interactive chats at once. Here is where the cluster actually sings:

| Concurrency | `local-code` Per-Stream | `project-8k` Per-Stream | Best Use Case |
| :---: | :---: | :---: |---|
| **`C = 1`** | `112.1 tok/s` | `94.3 tok/s` | Fastest single stream (memory-bandwidth bound) |
| **`C = 2 ~ 4`** | **`58 ~ 80 tok/s`** | **`49 ~ 70 tok/s`** | 🏆 **Interactive Sweet Spot**: 2× aggregate throughput, effortless per-user speed |
| **`C = 4 ~ 8`** | **`39 ~ 58 tok/s`** | **`35 ~ 49 tok/s`** | 🚀 **Multi-Agent Swarm Sweet Spot**: peak efficiency for parallel coding subagents |
| **`C = 16 ~ 32`** | `29.1 tok/s` | `17.8 ~ 23.9 tok/s` | 🏭 **Batch / Eval Tier**: hits `568.8 tok/s` aggregate for unattended pipelines |

> **What metrics actually matter for daily coding agents?** Ranked by real-world wall-clock impact: ① **32K–128K Prefill + KV Prefix Cache Hit Rate** (governs TTFT on every tool-return turn); ② **`project-8k` & `local-code` at `C=1..4`** (thinking & diff generation speed); ③ **MTP accepted tokens/step**; ④ **Zero-derailment `tool_gate` & `needle 600K`** (prevents mid-run agent crashes).

---

## 🔥 Five Engineering Decisions That Made It Fly

1. **Single-Node Weight Storage + Zero-OOM Gigabit Ingest (`1.2 Gbps` / `131.6 MB/s`)**
   Hyperflare TP4 reads raw HF weights exclusively on Rank 0 during export and streams sharded rank cores over 200G CX7 to Ranks 1–3 — **peers store zero raw HF weights** (saving 1.4+ TiB across the cluster). Calling `POSIX_FADV_DONTNEED` per 16 MiB chunk inside a `2.2 GiB` cgroup lets Node 1 pull 475 GiB at full gigabit speed while verifying every shard's official HF SHA256, without budging live `MemAvailable` ([docs/70 §70.8](docs/70-troubleshooting.md)).
2. **`flashinfer@9c1dd0ac` Unlocks SM121 Small-M & High-M Decode**
   Pulling in upstream `#469` (SM121 dense MLA wave-aligned decode) and `#502` (packed NVFP4 W4A16 small-M CSF tuning) restored full-speed `C=4` (`196.4 / 232.7 tok/s`), pushed `C=32` to **`568.8 tok/s`**, and drove 32K–128K cold prefill past **`13.3K tok/s`**.
3. **Clean 4-Node Reboot Before Serving: Free `+2.0M Tokens` of GPU KV**
   After weeks of uptime and heavy builds, GB10 unified memory accumulates page fragmentation. A ring-ordered clean reboot (`rank 2 → 3 → 1 → 0`) jumped per-rank GPU KV capacity from `7.90M` to **`9,903,104 tokens` (+25.4%)**.
4. **Surgical 2-Patch Discipline (`patches/v2.2/`)**
   Zero patches on `flashinfer` and `hyperflare-recipes`; only 2 tiny Rust patches on `hyperflare-inference`: restoring `FLARE_ENGRAM_IO_DEPTH=1024` over `#929`'s hardcoded `DEPTH=128` (cutting 128K `wait_sum` by 40%) and `ToolChoice::Named`. With 1214 passing strict `tool_gate` 20/20 × 2 natively, the `dsml.rs` dedup workaround is now optional (retained in `patches/v2.1/` for 2-minute hot-patching without core re-export).
5. **UMA OOM Prevention Baked Into `systemd`, Not Human Discipline**
   An UMA OOM on GB10 hard-locks the host until power-cycled. All 4 ranks run persistent `systemd` user units (`Restart=no` to prevent single-rank ring corruption, `TimeoutStopSec=120` paired with `drain=90s` for clean NVMe prefix-cache flush) guarded by `prod_memguard.sh` (4 GiB soft graceful stop / 2.5 GiB hard `SIGKILL`).

---

## 🚀 Quickstart / AI Pilot Autopilot

### Option A: Hand It to Your AI Agent (Recommended)

Point any coding agent (Claude Code / Codex / Antigravity / …) at this repository and say:

```text
Follow AI-RUNBOOK.md to deploy and verify the cluster
```

The agent drives the 11-stage `tools/pilot/pilot.sh` state machine (site config → preflight → CX7 ring → 64k kernel → firmware → 3-repo build → 16K export → systemd boot → 6-step quality gate → soak), automatically pausing at `exit 3` human confirmation gates before destructive or reboot actions.

### Option B: Three-Command Bare-Metal Start

```bash
cp site/site.env.example site/site.env          # Fill your nodes/IPs/paths (placeholders are refused)
bash -c 'source tools/lib/site.sh && echo OK'   # Validate site config
bash tools/export/build-hyperflare-runtime.sh   # Cluster idle: 3-repo pin + PRs + patches/v2.2 + build + sync
```

> **1214 Export Tip**: Pass the local HF snapshot path directly to `ignition export` with explicit `--repo-id deepseek-ai/DeepSeek-V4.1-Flash-1214` (so the built-in `deepseek-v4.1-flash` alias doesn't look for legacy `1017`). Want dual-variant hot-switching (e.g., Official 1214 ↔ MoonMath)? Share `:8100` and `--served-model-name deepseek-v4.1-flash` and simply isolate `--prefix-cache-disk` per variant — zero downstream client changes.

---

## 🗺️ Nine-Step Replication Roadmap

*(Detailed chapter docs are currently authored in Simplified Chinese with self-contained shell/Python commands.)*

| Step | Document | Scope |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | Architecture overview, BOM, and directory layout |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | Switchless 4×200G ConnectX-7 closed-ring cabling, MTU 9000 & RoCE GID checks |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | `7.0.0-1019-nvidia-64k` kernel, GPU clock cap & 64 KiB host policy |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | 3-repo upstream pinning & `patches/v2.2/` surgical Rust patches |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | `flare` build, 16K closed-ring ABI 15 export & publisher key sync |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | `systemd` + UMA `MemGuard` + 100G/node NVMe prefix cache launch |
| **60** | [docs/60-gates.md](docs/60-gates.md) | Reproducible 7/7 quality (`tool_gate`, `eqgate_v2`) & performance gates |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | Field postmortems, gigabit zero-OOM ingest, reboot KV boost & 32c sweet spot |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | Zero-dependency 3-repo upstream release radar |

Versioning discipline: [docs/80-versioning.md](docs/80-versioning.md); receipt-chain check: `python tools/lib/check-release.py --require-strict`.

---

## 📦 Boundaries & License

- **Included**: 3-repo build & 16K closed-ring export scripts, `systemd` + `MemGuard` templates, `patches/v2.2/` surgical Rust patches, full eval/gate suite (`tool_gate.py`, `eqgate_v2.py`, official frozen baseline), upstream radar kit, 12-chapter manual, and strict release receipt chain.
- **Excluded**: Model weights (Node 1 only), exported `.core` artifacts (re-export per [docs/40](docs/40-build-export.md)), GSM8K dataset (generate in 1 command via [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py)).
- **Hygiene & Privacy**: Every committed file passes `tools/lib/selfcheck.sh` (syntax / LF / secret & host-string denylist) and `check-release.py --require-strict`.
- **Honest Scope**: Verified end-to-end on the source 4×DGX Spark production cluster; not yet independently replicated on a second bare-metal cluster.
- **License**: MIT (this repo); Apache-2.0 (upstream Hyperflare, distributed as patches); MIT (`qeval` tasks by knapcio).
