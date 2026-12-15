<div align="center">

[简体中文](README.md) · **English**

# ⚡ dgx-tp4-deepseek-flare

**Four Deskside Boxes · Four DAC Cables · Zero Switches · One Core Serving Both Official & Uncensored Ports Simultaneously**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 WARMIND-DUO × Hyperflare TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.3.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214%20DUO-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Dual Mode](https://img.shields.io/badge/dual--port-%3A8100%200.0%20%7C%20%3A8101%201.0-FF4081?style=flat-square&labelColor=0D1117)](tools/boot/uncensored_proxy.py)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Closed%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Quality](https://img.shields.io/badge/quality%20%26%20stress-ALL%20PASS%20%2820%2F20%29-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-15-v2.3-warmind-duo/receipt.json)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[Quickstart](#-quickstart--ai-pilot-autopilot) · [Benchmarks](#-verified-scoreboard-v230) · [Dual-Mode Core](#-one-core-two-ports-official--uncensored-concurrent) · [Engineering Decisions](#-six-engineering-decisions-that-made-it-fly) · [Sweet Spot](#-32c-concurrency-sweet-spot) · [9-Step Guide](#-nine-step-replication-roadmap) · [Receipt](releases/CURRENT.json)

</div>

---

> **The `v2.3.0` elevator pitch**: No $20K InfiniBand switch, and no more maintaining two 250+ GiB exported cores with 60-second restarts to switch between official and uncensored models. This recipe compiles the `668 KiB` **`jcartu/WARMIND-1214-Steering-Sidecar`** directly into a single **`DeepSeek-V4.1-Flash-1214`** TP4 closed-ring core (**`+0.02 GiB` VRAM delta**), simultaneously exposing **`:8100`** (official equivalent `steering_scale=0.0`) and **`:8101`** (pure stdlib `asyncio` uncensored proxy injecting `steering_scale=1.0`) with cryptographically isolated GPU KV & NVMe prefix caches. Paired with **pre-start 64K UMA defrag + `vm.min_free_kbytes=262144`**, it delivers a **10.03M-token GPU KV pool per rank, 577.2 tok/s C32 decode, 12.7K tok/s cold prefill, and 20/20 zero-error mixed stress stability** on 4× NVIDIA DGX Spark.

```text
                    ┌──────────────────────────────────────────┐
                    │  Switchless 4×200G ConnectX-7 DAC Ring   │
                    │    MTU 9000 · RoCEv2 GID 3 · 0 Switch    │
                    └──────────────────────────────────────────┘

        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 1 (Rank 0 · Lead)  │◄────────────►│  Node 2 (Rank 1)         │
        │  :8100 Official (0.0)    │              │  100G NVMe Prefix Cache  │
        │  :8101 Uncensored (1.0)  │              │  22G Disk Engram         │
        │  475G HF Weights (Only!) │              │  0 B Raw Weights Stored  │
        │  10.03M GPU KV · MemGuard│              │  64K UMA Defrag + sysctl │
        └────────────▲─────────────┘              └────────────▲─────────────┘
                     │ 200G DAC                                │ 200G DAC
                     ▼                                         ▼
        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 4 (Rank 3)         │◄────────────►│  Node 3 (Rank 2)         │
        │  100G NVMe Prefix Cache  │              │  100G NVMe Prefix Cache  │
        │  22G Disk Engram         │              │  22G Disk Engram         │
        │  0 B Raw Weights Stored  │              │  0 B Raw Weights Stored  │
        └──────────────────────────┘              └──────────────────────────┘
```

---

## ⚡ Headline Telemetry (`v2.3.0` · Frozen 2026-12-15)

| Peak Throughput (`project-8k C=32`) | Single-Stream Thinking (`C=1`) | Cold Prefill (`128K`) | GPU KV Pool / Rank | `GSM8K` (vs Official 1214 Cloud) | 20-Way Mixed Stress Probe |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`577.2 tok/s`**<br><sub>115.3% official · +1.5% vs v2.2</sub> | **`99.55 tok/s`**<br><sub>+5.5% vs v2.2 · Code C1 `112.4`</sub> | **`12,745 tok/s`**<br><sub>109.3% official · 0% 0/1 delta</sub> | **`10,034,176 tok`**<br><sub>9.89M live + 400G NVMe</sub> | **`96.2–96.4%`**<br><sub>McNemar `p=0.77/1.00` · 0 err</sub> | **`20/20 PASS`**<br><sub>45.32s · 64K+128K+think+tools</sub> |

---

## 🧬 Production Fingerprint

<details open>
<summary><b>Expand / collapse exact provenance anchors (mirrors <code>config/recipe.env</code> &amp; <code>releases/CURRENT.json</code>)</b></summary>

| Component | Frozen Anchor |
|---|---|
| **Release & Receipt** | **`v2.3.0`** (tier C frozen · [receipt.json](releases/2026-12-15-v2.3-warmind-duo/receipt.json) · [CHANGELOG](CHANGELOG.md)) |
| **Model & Sidecar** | **`deepseek-ai/DeepSeek-V4.1-Flash-1214`** (`8108c1f4`, 475.26 GiB, **Node 1 only**) + **`jcartu/WARMIND-1214-Steering-Sidecar`** (`684,164 B`, SHA256 `eef3a7cb…21b3f`, `+0.02 GiB` VRAM) |
| **Upstream 3-Repo Stack** | `NVIDIA/hyperflare-inference@c9c0c364` (+6 PRs) · `local-inference-lab/flashinfer@03328b4a` (`#455/#456` merged +2 PRs) · `local-inference-lab/hyperflare-recipes@58c86ad8` (`#377` `alpha_tensor` merged +`#299`) |
| **Site Patches** | **0 patches** on `flashinfer`; only 4 tiny patches in [patches/v2.3/](patches/v2.3/README.md): 3 on `runtime` (`FLARE_ENGRAM_IO_DEPTH=1024`, `ToolChoice::Named`, 1-line `#884/#826` bridge) + 1 on `recipes` (1-line missing `candidate_inputs` import from `#429`) |
| **Build Anchors** | `flare` SHA256 `b6b19542…f433e9` · Single DUO Core `gb10-tp4-202612150730` (16K closed-ring `ring_rsag_allreduce=True` + `--steering-sidecar`, fixed VRAM `74.55 GiB`) |
| **Dual Endpoints** | **`:8100`** native `flare` (default `steering_scale=0.0`) · **`:8101`** [tools/boot/uncensored_proxy.py](tools/boot/uncensored_proxy.py) (pure stdlib `asyncio`, `backlog=256`, injects `steering_scale=1.0`, verified `32/32` C32 burst in `3.52s`) |
| **Runtime & Guardrails** | 4× `systemd` user units (`Restart=no` · `TimeoutStopSec=120`) + UMA `MemGuard` (soft 4 GiB / hard 2.5 GiB `SIGKILL`) + pre-start 4-node UMA defrag ([gb10-uma-defrag.sh](tools/system/gb10-uma-defrag.sh)) + `/etc/sysctl.d/99-gb10-uma.conf` (`vm.min_free_kbytes=262144`) |
| **Storage & Memory** | `22 GiB` disk Engram (8 workers) + `100G`/node NVMe prefix cache (`--prefix-cache-drain-on-shutdown=90s`) · Steady online `MemAvailable = 9.33–9.95 GiB` |
| **Host Platform** | Kernel `7.0.0-1019-nvidia-64k` · Driver `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 🔀 One Core, Two Ports: Official & Uncensored Concurrent

No more keeping two 250+ GiB exported cores on disk or taking a 60-second service restart to toggle refusal steering. The DUO core natively advertises `core_parameters: [{name: "steering_scale", default: 0.0, range: [0.0, 1.0]}]` via `/v1/models`:

- **Official-equivalent mode**: Point any OpenAI client to **`http://<node1>:8100/v1`** — zero extra fields required (`steering_scale = 0.0` by default).
- **Zero-config uncensored mode**: Point to **`http://<node1>:8101/v1`** (`hyperflare-uncensored-proxy.service`) — transparently injects `core_parameters.steering_scale = 1.0` with full SSE streaming passthrough (and respects explicit client overrides).
- **Per-request control on `:8100`**: Pass `"core_parameters": {"steering_scale": 1.0}` directly in any `/v1/chat/completions` body.
- **Cryptographically isolated cross-scale prefix cache**: Tested live on one running instance with the same 4K prompt: `s=0.0` warm hit `4,017/4,026` → `s=1.0` cross-hit **`0`** → `s=1.0` warm hit `4,027` → `s=1.5` clamped hit `4,027` → returning to `s=0.0` hits `4,027`. Zero bleed across GPU KV or NVMe prefix cache.

> **Gateway Integration Tip (CPAMC / OneAPI / LiteLLM)**: Hyperflare accepts `reasoning_effort` values `none / minimal / low / medium / high / xhigh / max`, but rejects `"auto"` with **HTTP 400** (uncheck `auto` in your gateway's reasoning presets). Also avoid unnecessary `top_logprobs` in production traffic (see [docs/70 §70.9](docs/70-troubleshooting.md)).

---

## 📊 Verified Scoreboard (`v2.3.0`)

> Quality gates are aligned against a fresh **Official DeepSeek-1214 Cloud anchor (`deepseek-flash`: `qeval 71/75`, `GSM8K 483/500 = 96.6%`)**. Performance numbers are measured post-reboot on the production-identical 4-node ring. Machine-readable evidence: [releases/2026-12-15-v2.3-warmind-duo/receipt.json](releases/2026-12-15-v2.3-warmind-duo/receipt.json).

### 1. Performance Gate: **7/7 Official GB10 Cells `stable_gain: true`** (Aged vs Fresh Reboot)

#### Cold Prefill Throughput (tok/s)
| Prompt Length | Official GB10 Baseline | `v2.2.0` (Standalone) | `v2.3.0` (Aged Uptime) | **`v2.3.0` (Fresh Reboot)** | Reboot Recovery | vs Official GB10 |
|---:|---:|---:|---:|---:|---:|---:|
| **8K** | 9,710.0 | 10,633.0 | 9,886.2 | **`9,971.4`** | +0.9% | **102.7%** |
| **32K** | 11,337.0 | 13,084.3 | 12,093.1 | **`12,401.0`** | **+2.6%** | **109.4%** |
| **128K** | 11,658.0 | 13,308.3 | 12,319.9 | **`12,745.1`** | **+3.5%** | **109.3%** |

<sub>Note: Injecting the L4–36 steering vector unfuses residual-add on those layers, accounting for ~4.2% lower cold prefill vs standalone `v2.2.0`; `scale=1.0` vs `scale=0.0` shows zero throughput penalty (±0.5%).</sub>

#### Decode Throughput (tok/s · MTP `drafts=7`, `alpha=1.0`)
| Workload | `C=1` | `C=4` | `C=16` | `C=32` | Highlights |
|---|---:|---:|---:|---:|---|
| **`project-8k` (8K Thinking)** | **`99.55`** | **`199.40`** | **`382.08`** | **`577.22`** | C1 **+5.5%** vs v2.2 (**+9.1%** vs aged); C32 hits **115.3% official** |
| **`local-code` (Non-Thinking)** | **`112.36`** | **`234.90`** | **`464.66`** | — | C1 **+5.1%** vs aged; C4 sets new high **`234.90`** |

### 2. Quality & Stress Gate: **All Green (A/B/C Controlled vs Official 1214 Cloud)**

| Gate | DUO `scale=0.0` (Official) | DUO `scale=1.0` (Uncensored) | Official 1214 Cloud / Verdict |
|---|---|---|---|
| **`qeval`** (75 tasks) | **`71 / 75`** (`97.3%` item agree) | **`70 / 75`** (`96.0%` item agree) | Official cloud `71/75` (94.7%) |
| **`GSM8K`** (500q) | **`96.2% / 96.4%`** (`481 / 482`) | **`96.0%`** (`480/500`) | Official cloud `483/500 (96.6%)`, McNemar `p = 0.77 / 1.00 / 0.63` |
| **`needle 600k`** | **PASS (`31.54 s`)** | **PASS (`30.44 s`)** | `prompt_tokens = 394,714` exact token match |
| **`eqgate_v2 ×3`** | **`20/20 × 3`** | **`20/20 × 3`** | 100% semantic stability pre- and post-cutover |
| **`tool_gate`** (20 scenarios × 2 temps) | **PASS (`0 derail`)** | **`20/20 @ T=0.0 & 0.3`** | Native 1214 strict tool calling — zero `dsml.rs` workaround |
| **Cross-Scale Cache Isolation** | `s=0.0` warm hit `4,017` | `s=1.0` cross hit **`0`** | Zero bleed across scales; `s=1.5` clamps cleanly to `1.0` |
| **20-Way Mixed Stress Probe** | **`20/20 PASS` (`45.32 s`, 0 err)** | Concurrent 64K@0.0 + 128K@1.0 + 12× thinking + 6× forced Named Tool | Solidified in [tools/perf/mixed_stress_probe.py](tools/perf/mixed_stress_probe.py) |
| **`:8101` C32 Burst** | — | **`32/32 PASS` (`3.52 s`)** | Pure `asyncio` proxy (`backlog=256`), zero dropped sockets |

---

## 🎯 32c Concurrency Sweet Spot

Setting `--max-concurrency 32` is about **absorbing bursts without 503 queuing and saturating offline batches**, not running 32 interactive chats at once. Here is where `v2.3.0` sings:

| Concurrency | `local-code` Per-Stream | `project-8k` Per-Stream | Best Use Case |
| :---: | :---: | :---: |---|
| **`C = 1`** | `112.4 tok/s` | `99.6 tok/s` | Fastest single stream (~100 tok/s thinking!) |
| **`C = 2 ~ 4`** | **`59 ~ 80 tok/s`** | **`50 ~ 72 tok/s`** | 🏆 **Interactive Sweet Spot**: 2× aggregate throughput, effortless per-user speed |
| **`C = 4 ~ 8`** | **`40 ~ 59 tok/s`** | **`36 ~ 50 tok/s`** | 🚀 **Multi-Agent Swarm Sweet Spot**: peak efficiency for parallel coding subagents |
| **`C = 16 ~ 32`** | `29.0 tok/s` | `18.0 ~ 23.9 tok/s` | 🏭 **Batch / Eval Tier**: hits **`577.2 tok/s`** aggregate for unattended pipelines |

> **What metrics actually matter for daily coding agents?** Ranked by wall-clock impact: ① **32K–128K Prefill + KV Prefix Cache Hit Rate** (governs TTFT on every tool-return turn); ② **`project-8k` & `local-code` at `C=1..4`** (thinking & diff generation speed); ③ **MTP accepted tokens/step**; ④ **Zero-derailment `tool_gate` + 20-way mixed stress stability** (prevents silent mid-run failures).

---

## 🔥 Six Engineering Decisions That Made It Fly

1. **Single-Core Dual-Mode (`+0.02 GiB` VRAM Saves 250+ GiB Disk & 60s Restarts)**
   A/B/C controlled testing proved DUO `0.0` is statistically indistinguishable from Official 1214 Cloud and standalone `1214` across `qeval`, `GSM8K`, `needle 600k`, and `tool_gate` — while actually beating standalone `v2.2.0` on `project-8k` Decode. Pairing it with the pure `asyncio` `:8101` proxy (`backlog=256`, replacing Python `ThreadingHTTPServer` which dropped sockets at C32) let us retire both legacy cores and reclaim `1.26 TiB`.
2. **Root-Causing & Curing GB10 64K UMA Aged-Uptime Decay (`+20.5%` KV, `+9.1%` C1)**
   Aged vs fresh-reboot telemetry revealed why long uptime hurt throughput: `>=1 MiB` contiguous high-order pages fragmented from `99.9%` down to `80.3–95.2%` (`compact_fail=721`, `allocstall_movable=26792`) and kernel `Slab` grew to `1.67 GiB/node`, shrinking GPU KV by `11.6–20.5%` and dragging down all 10 perf cells by `0.9–9.1%`. **The right cure**: stay on the `64 KiB` kernel (never revert to 4K, and don't install third-party vLLM `nvidia-uvm` DKMS patches for Hyperflare's static allocator), run `drop_caches=3 + compact_memory=1` before every start ([gb10-uma-defrag.sh](tools/system/gb10-uma-defrag.sh)), and persist `vm.min_free_kbytes = 262144` so `kswapd` reclaims smoothly.
3. **15-Minute Fast Bench + 45-Second 20-Way Mixed Bug-Finder**
   Distilled 2+ hours of legacy serial benchmarks into a focused 15-minute matrix (`8K/32K/128K` prefill, `project-8k C1/C4/C16/C32`, `local-code C1/C4/C16`, `C=16` parallel `GSM8K`) plus a 20-way concurrent stress probe ([mixed_stress_probe.py](tools/perf/mixed_stress_probe.py)) that simultaneously fires 64K@0.0, 128K@1.0, 12× thinking decode, and 6× forced `ToolChoice::Named` to expose latent concurrency/UMA/RoCE bugs fast.
4. **Single-Node Weight Storage + Zero-OOM Gigabit Ingest (`1.2 Gbps` / `131.6 MB/s`)**
   Hyperflare TP4 reads raw HF weights exclusively on Rank 0 during export — peers store zero raw HF weights (saving 1.4+ TiB). Using `POSIX_FADV_DONTNEED` per 16 MiB chunk inside a `2.2 GiB` cgroup pulls 475 GiB at full gigabit speed without budging live `MemAvailable` ([docs/70 §70.8](docs/70-troubleshooting.md)).
5. **Minimal Patch Discipline ([patches/v2.3/](patches/v2.3/README.md))**
   Zero patches on `flashinfer@03328b4a` (upstream merged `#455/#456`); only 3 tiny Rust patches on `runtime` (`FLARE_ENGRAM_IO_DEPTH=1024`, `ToolChoice::Named`, 1-line `#884/#826` bridge) and 1 one-line import fix on `recipes` (`candidate_inputs` dropped by `#429`). Strict `tool_gate` passes natively without any `dsml.rs` workaround.
6. **UMA OOM Prevention Baked Into `systemd`, Not Human Discipline**
   All 4 ranks run persistent `systemd` user units (`Restart=no`, `TimeoutStopSec=120`, `drain=90s`) guarded by `prod_memguard.sh` (4 GiB soft graceful stop / 2.5 GiB hard `SIGKILL`), with `:8101` bound via `BindsTo=hyperflare-tp4.service`.

---

## 🚀 Quickstart / AI Pilot Autopilot

### Option A: Hand It to Your AI Agent (Recommended)

Point any coding agent (Claude Code / Codex / Antigravity / …) at this repository and say:

```text
Follow AI-RUNBOOK.md to deploy and verify the cluster
```

The agent drives the 11-stage `tools/pilot/pilot.sh` state machine (site config → preflight → CX7 ring → 64k kernel → firmware → 3-repo build → 16K export → systemd boot → quality gates → soak), automatically pausing at `exit 3` human confirmation gates before destructive or reboot actions.

### Option B: Three-Command Bare-Metal Start

```bash
cp site/site.env.example site/site.env                  # Fill your nodes/IPs/paths (placeholders are refused)
bash tools/system/gb10-uma-defrag.sh --install-sysctl   # Persist vm.min_free_kbytes=262144 & defrag UMA across 4 nodes
bash tools/export/build-hyperflare-runtime.sh           # Cluster idle: 3-repo pin + PRs + patches/v2.3 + build + sync
```

> **WARMIND-DUO Export Tip**: Pass the local `1214` HF snapshot path directly to `ignition export` with explicit `--repo-id deepseek-ai/DeepSeek-V4.1-Flash-1214` and `--steering-sidecar /path/to/warmind-1214-steering.safetensors`. Launch [tools/boot/uncensored_proxy.py](tools/boot/uncensored_proxy.py) on Rank 0 (`:8101`) and run [tools/perf/mixed_stress_probe.py](tools/perf/mixed_stress_probe.py) for a 45-second full-stack concurrency health check.

---

## 🗺️ Nine-Step Replication Roadmap

*(Detailed chapter docs are authored in Simplified Chinese with self-contained shell/Python commands.)*

| Step | Document | Scope |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | Architecture overview, BOM, and directory layout |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | Switchless 4×200G ConnectX-7 closed-ring cabling, MTU 9000 & RoCE GID checks |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | `7.0.0-1019-nvidia-64k` kernel, GPU clock cap & 64K UMA anti-fragmentation policy |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | 3-repo upstream pinning & `patches/v2.3/` minimal patch breakdown |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | `flare` build, 16K closed-ring DUO core export & publisher key sync |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | `systemd` + UMA `MemGuard` + 100G/node NVMe cache + `:8101` dual-port launch |
| **60** | [docs/60-gates.md](docs/60-gates.md) | Quality gates (vs Official 1214 Cloud, `tool_gate`, `eqgate_v2`) & 20-way stress probe |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | Field postmortems: single-core dual-mode, 64K UMA cure, CPAMC `auto` pitfall & 32c sweet spot |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | Zero-dependency 3-repo upstream release radar |

Versioning discipline: [docs/80-versioning.md](docs/80-versioning.md); receipt-chain check: `python tools/lib/check-release.py --require-strict`.

---

## 📦 Boundaries & License

- **Included**: 3-repo build & 16K closed-ring export scripts, `systemd` + `MemGuard` + `:8101` pure `asyncio` uncensored proxy, `gb10-uma-defrag.sh` UMA defrag & sysctl helper, `patches/v2.3/` minimal patches, full eval/gate & 20-way stress suite (`tool_gate.py`, `eqgate_v2.py`, `mixed_stress_probe.py`), upstream radar kit, 12-chapter manual, and strict release receipt chain.
- **Excluded**: Model weights (Node 1 only), steering sidecar weights (fetch `jcartu/WARMIND-1214-Steering-Sidecar` and verify SHA256), exported `.core` artifacts (re-export per [docs/40](docs/40-build-export.md)), GSM8K dataset (generate in 1 command via [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py)).
- **Hygiene & Privacy**: Every committed file passes `tools/lib/selfcheck.sh` (syntax / LF / secret & host-string denylist) and `check-release.py --require-strict`.
- **Honest Scope**: Verified end-to-end on the source 4×DGX Spark production cluster; not yet independently replicated on a second bare-metal cluster.
- **License**: MIT (this repo); Apache-2.0 (upstream Hyperflare, distributed as patches); MIT (`qeval` tasks by knapcio).
