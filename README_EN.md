<div align="center">

[简体中文](README.md) · **English**

# ⚡ dgx-tp4-deepseek-flare

**Four Deskside Boxes · Four DAC Cables · Zero Switches · Zero Production Site Patches · Encrypted Rendezvous · MOSS-AI 3-Mode**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 × Hyperflare v2.7.0 TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.7.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Deploy Modes](https://img.shields.io/badge/modes-official%20%7C%20moss%20%7C%20both-FF4081?style=flat-square&labelColor=0D1117)](AI-RUNBOOK.md)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Encrypted%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Bench](https://img.shields.io/badge/sparkDash%20%7C%20Prefill-97.4%25%20%7C%2015.94K%20tok%2Fs-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json)
[![Kernel Lock](https://img.shields.io/badge/kernel-7.0.0--1019--nvidia--64k%20LOCKED-FFAB00?style=flat-square&labelColor=0D1117)](docs/20-host-platform.md)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[3-Mode AI Autopilot](#-quickstart--ai-pilot-autopilot-3-modes) · [Scoreboard](#-verified-scoreboard-v270) · [9.170 GB MOSS Delta](#-three-deployment-modes--safetensors-delta-download-9170-gb) · [Engineering Decisions](#-six-engineering-decisions-that-made-it-fly) · [10-Step Roadmap](#️-ten-step-replication-roadmap) · [Receipt](releases/CURRENT.json)

</div>

---

> **The `v2.7.0` elevator pitch**: Three upstream repos advance to audited 2026-12-27 anchors with **zero production-line site patches** — `flashinfer#745` (SM121 hierarchical MXFP4 DSA indexer) + **mandatory rescue PR `#794`** (fixing `#784` Vision AOT `SymInt` export crash), `recipes#743/#756` (RoCE ABI-15 fused mHC + shared TP4 decode `wq_b/wo_a` saving `371.25 MiB/GPU`), and `runtime#1503/#1233/#1292/#1504/#1203` (zero-patch native Rust BPE + **`#1503/#1233` verified by a 4-node 2G `7.60×` turnover / `5,291`-eviction overflow stress PASS closing `#1232`**), plus **`94820e10` mandatory encrypted multi-host rendezvous**. Optional uncensored serving transitions from retired MoonMath to **MOSS-AI** (`12b18ae3`), reconstructed across 48 shards in **`9.170 GB`** total public download. Gains vs `v2.6.0`: `-0.86 GiB/GPU` footprint, MOSS cold-reboot **`5.02M` KV** (`+38.56%`), Eval v2 Prefill **`14.66K`** (`+5.14%`), sparkDash Prefill **`15.94K`** (`+6.13%–+8.92%`) & Default-6 **`97.4%`** (`+0.6 pp`), `project-8k C32` **`620.3`**, `mixed20` **`39.09 s`** (`-4.12%`), and MOSS **9/9 uncensored (0 truncations)** + C1 **`79.04 tok/s`** (`+4.71%`).
>
> **🚨 Host Platform Warning**: Lock all 4 nodes to **Kernel `7.0.0-1019-nvidia-64k`** + Driver `580.178.04` + CX7 `28.50.1002`. **DO NOT `apt upgrade` to `7.0.0-1024` (widespread spontaneous hard reboots / Xid 13) or `7.0.0-1025` (memory corruption)** — see [docs/20](docs/20-host-platform.md) & [docs/70 §70.11.1](docs/70-troubleshooting.md).

```text
                ┌────────────────────────────────────────────────┐
                │  Switchless 4×200G ConnectX-7 DAC Closed Ring  │
                │  MTU 9000 · RoCEv2 GID 3 · 16 QP · 94820e10 Enc│
                └────────────────────────────────────────────────┘

        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 1 (Rank 0 · Lead)  │◄────────────►│  Node 2 (Rank 1)         │
        │  :8100 deepseek-v4.1-flash              │  100G NVMe Cache/Weight  │
        │  official | moss | both                 │  #1233+#1503 Overflow OK │
        │  Raw Weights Only Here   │              │  0 B Raw Weights Stored  │
        │  3.82M/5.02M KV · MemGuard              │  --prestaged + 0600 Key  │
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

## ⚡ Headline Telemetry (`v2.7.0` · Frozen 2026-12-27)

| sparkDash Prefill (`16K–256K`) | Eval v2 Cold Prefill (`32K / 128K`) | Peak Decode (`project-8k` / `code C32`) | Eval v2 L1 (`0 Cloud Calls`) | sparkDash (`Default-6`) & Stress | VRAM & Cold-Reboot KV |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`15.01K – 15.94K tok/s`**<br><sub>`+6.13% ~ +8.92%` vs v2.6.0</sub> | **`14,569 / 14,664 tok/s`**<br><sub>`+5.17% / +5.14%` vs v2.6.0</sub> | **`620.3 / 722.7 tok/s`**<br><sub>`mixed20 39.09s` (`-4.12%`)</sub> | **`141/150` · `967/1000`**<br><sub>Merged dual PASS · beats v2.6 qeval</sub> | **`97.4%`** <sub>(`+0.6 pp`)</sub><br><sub>2G `7.60×` eviction stress PASS</sub> | **`102.94 GiB` · `5.02M KV`**<br><sub>`-0.86 GiB/GPU` · reboot `+38.56%`</sub> |

---

## 🧬 Production Fingerprint

<details open>
<summary><b>Expand / collapse exact provenance anchors (mirrors <code>config/recipe.env</code> &amp; <code>releases/CURRENT.json</code>)</b></summary>

| Component | Frozen Anchor |
|---|---|
| **Release & Receipt** | **`v2.7.0`** (tier C frozen · [receipt.json](releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json) · [CHANGELOG](CHANGELOG.md)) |
| **Weights (3 Modes)** | Default official: **`deepseek-ai/DeepSeek-V4.1-Flash-1214`** (`8108c1f4`)<br>Optional uncensored: **`MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`** (`12b18ae3`, replacing retired MoonMath — 22 symlinked shards + `1.237 GB` delta for 23 backbone shards + `7.933 GB` for 3 fine-tuned MTP shards = **`9.170 GB`** total) |
| **Upstream 3-Repo Stack** | `NVIDIA/hyperflare-inference@4264e26a` + `#1503, #1233, #1292, #1504, #1203` (merged HEAD `9e4db4ff`)<br>`local-inference-lab/flashinfer@94cd1e3c` + `#745` + `#746` (0 graphs on TP4) + **mandatory `#794`** (merged HEAD `e0ef8e4d`)<br>`local-inference-lab/hyperflare-recipes@47494bda` + `#743` + `#756` (merged HEAD `e66db3c1`) |
| **Site Patches** | **0 production-line site patches**; `#1203` cleanly rebased upstream (retires v2.6's 1-line test patch); [patches/v2.7/](patches/v2.7/README.md) holds only the zero-behavior-change 2-hunk structural union for `#1233` on `#1503` in `selene/src/composite.rs` (`selene 848+4` / `helios 1,351` / `distribution 68` PASS) |
| **Build & Export Anchors** | `flare` SHA256 `7913f521…911d802` · 16K closed-ring + **80 speculative graphs** (135 graphs/rank, 4/4 double-read SASS verified: `#540` 272 nodes, `#459/#743` 47 graphs, `#969` 78,222 PDL edges, `#745` 50 symbols/95 graphs): Official `gb10-tp4-202612270755/0757` (`2,065.56 s` warm) · MOSS `gb10-tp4-202612271112/1114` (`1,519.8 s`, 80/80 cached) |
| **Single-Port & Encryption** | `0.0.0.0:8100` (`deepseek-v4.1-flash`), supporting `DEPLOY_MODE=official \| moss \| both`; **`94820e10` mandatory encrypted rendezvous** (`--rendezvous-token-file`, identical `0600` non-symlink key on all 4 nodes); [hyperflare_ctl.py](tools/boot/hyperflare_ctl.py) enforces rank-0-first `90s` drain, `--stage-only --tensor-parallel 4` & `--prestaged` boot |
| **Engram & 100G Cache** | Unified contract: **`25GiB` Engram (`disk` + `resident scales` + `8 workers`) + isolated `100G`/node NVMe prefix cache per weight** (`prefix-cache-{official,moss}`, validated safe by 2G `7.60×` overflow stress PASS) |
| **Guardrails & Locked OS** | 4× `systemd` (`Restart=no` · `TimeoutStopSec=120`) + `MemGuard` (4 GiB soft / 2.5 GiB hard) + **Kernel `7.0.0-1019-nvidia-64k` LOCKED** (**DO NOT upgrade to `1024/1025`**) · Driver `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 🔀 Three Deployment Modes & Safetensors Delta Download (`9.170 GB`)

**MOSS-AI** (`MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`) is the active **optional uncensored weight** (replacing retired MoonMath). Pick one mode in `site/site.env` (`DEPLOY_MODE`) and every export, boot, switch, and verification script adapts automatically:

| `DEPLOY_MODE` | Best For | Node 1 Raw Weight Prep | Exported Cores & Prefix Cache | Verification Track |
|---|---|---|---|---|
| **`official`** *(default)* | Official baseline & standard production | Standard pull of Official 1214 (48 shards, ~475 GiB) | Official core only + `prefix-cache-official` | Eval v2 **L0 → L1 → L2 → L3** (+ optional sparkDash) |
| **`moss`** | Uncensored-only single weight on `:8100` | Standard pull of MOSS 48 shards (or delta if Official exists) | MOSS core only + `prefix-cache-moss` | Eval v2 **L0 → `uncensored` 62q** + 9/9 check & C1 |
| **`both`** | Lossless single-port `:8100` switching | Official 48-shard base + **[docs/45](docs/45-weight-delta-download.md) Safetensors delta download** (22 symlinks + `1.237 GB` backbone delta + `7.933 GB` 3 MTP shards = **`9.170 GB`**) | Both cores prestaged with strictly isolated `100G`/node NVMe caches | Official L0–L3 + MOSS L0/uncensored/C1 + round-trip switch |

> **💡 Verified MOSS-AI 48-Shard Delta Reconstruction (see [docs/45 — Safetensors Delta Download Guide](docs/45-weight-delta-download.md))**
> Against Official `8108c1f4`, MOSS `12b18ae3` has **22 byte-identical shards** (0-byte read-only symlinks), **23 modified backbone shards (`170.55 GB`)** reconstructed via HTTP `Range` over 92 changed tensors in just **`1.237 GB`** (`60.2 s` on `node1`, 0 full-shard fallbacks), plus **3 fine-tuned MTP full shards (`7.933 GB`)** — **`9.170 GB`** total public transfer (`108.8 s` across 24 streams), **48/48 full-shard SHA256 + 96,085 tensor ownership + 0 broken symlinks verified**.

---

## 📊 Verified Scoreboard (`v2.7.0`)

> Engineering gates run under **[Eval v2](tools/eval_v2/README.md)** (fixed `T=1.0, top_p=1.0`, `top_k` omitted, **0 cloud API calls**, all 7 `clamp_*` deltas = `0`, zero hardware errors), complemented by the 5-stage **[sparkDash](tools/sparkdash/baselines/v2.7-official/SUMMARY.md)** community suite and **2G full-capacity prefix-cache stress test**. Every figure matches [receipt.json](releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json).

### 1. Eval v2 Official · Cold Prefill, Concurrent Decode & Mixed Stress (`v2.7.0` vs `v2.6.0`)

#### Cold Prefill Throughput (tok/s) & Cold/Hot Prefix TTFT (hitRate `1.0`)
| Metric | `v2.4.1` Baseline | `v2.6.0` | **`v2.7.0` (`#745` + `#743/#756`)** | vs `v2.6.0` |
|---|---:|---:|---:|---:|
| **Cold Prefill `8K`** | 10,006.4 | 11,422.3 | **`11,830.0 tok/s`** | **`+3.57%`** |
| **Cold Prefill `32K`** | 12,724.3 | 13,853.3 | **`14,569.3 tok/s`** | **`+5.17%`** |
| **Cold Prefill `128K`** | 13,438.2 | 13,947.0 | **`14,664.3 tok/s`** | **`+5.14%`** |
| **Cold Prefix TTFT `32K` / `128K`** | — | `2,592.6 / 9,471.1 ms` | **`2,502.9 / 8,946.9 ms`** | **`-3.46% / -5.54%`** |
| **Hot Prefix TTFT `32K` (Honest Split Note)** | `28.48 ms` | `17.50 ms` | Client LAN `38.57 ms`\*<br>**Server `7.09–11.73 ms` · node1 loopback median `11.12 ms`** | See note\* |
| **Hot Prefix TTFT `128K`** | `56.24 ms` | `32.12 ms` | **`36.00 ms`** (`-35.99%` vs v2.4.1) | `+12.07%` |

> \* **Honest Native L3 Verdict Note (unmodified)**: Native Eval v2 L3 exited `FAIL (2)` **solely** from single-sample Windows LAN `prefix32768/hotTtftMs = 38.57 ms`. Dedicated RCA ([eval-v2-l0-l4.json](releases/2026-12-27-v2.7-hyperflare-tp4/evidence/eval-v2-l0-l4.json)) isolated server Prometheus TTFT to **`7.095–11.729 ms`** (`queue 0.56–0.87 ms`) and `node1` localhost loopback end-to-end to **`10.85–14.77 ms` (median `11.12 ms`)**; the extra ~20 ms came from Windows `vEthernet` short-lived TCP sending 140 KB JSON (`send 12.28–13.47 ms`).

#### Concurrent Decode Throughput (tok/s · Common Window · Delta vs `v2.6.0` & `TPOT P99` below)
| Workload | `C=1` | `C=4` | `C=16` | `C=32` | Highlights |
|---|---:|---:|---:|---:|---|
| **`project-8k` (8K Thinking)** | **`108.96`**<br><sub>`+5.17%` · `9.42 ms`</sub> | **`216.02`**<br><sub>`+4.85%` · `19.65 ms`</sub> | **`415.78`**<br><sub>`+1.47%` · `40.46 ms`</sub> | **`620.28`**<br><sub>`+1.78%` · `55.27 ms`</sub> | **New all-time highs across all 4 concurrency tiers** |
| **`local-code` (Non-Thinking)** | **`116.12`**<br><sub>`-3.15%`\* · `8.76 ms`</sub> | **`242.36`**<br><sub>`+1.01%` · `17.19 ms`</sub> | **`503.70`**<br><sub>`+4.11%` · `34.41 ms`</sub> | **`722.68`**<br><sub>`+0.21%` · `46.27 ms`</sub> | C4/C16/C32 all up; \*C1 reflects random MTP acceptance (`3.08 vs 3.56`), still `+1.30%` vs v2.4.1 |
| **`local-prose` (Non-Thinking)** | **`67.05`**<br><sub>`+4.30%` · `15.19 ms`</sub> | **`147.81`**<br><sub>`+3.21%` · `27.96 ms`</sub> | **`291.84`**<br><sub>`+1.27%` · `55.93 ms`</sub> | **`427.00`**<br><sub>`+2.55%` · `77.10 ms`</sub> | **All 4 tiers up**; MTP **`2.3991`** (`+1.28%`) · `mixed20` **20/20 (`39.09 s`, `-4.12%`)** |

### 2. sparkDash Community Suite · Prefill (16K–256K) & Decode (C1–C32) Breakdown

> Both Official runs (`v2.6.0 1150` vs `v2.7.0 0755`) used the **exact same fresh isolated 100G prefix-cache regime** across all 5 stages (1,446/1,446 zero failures; see [v2.7 SUMMARY.md](tools/sparkdash/baselines/v2.7-official/SUMMARY.md) & [sparkdash-v27-official.json](releases/2026-12-27-v2.7-hyperflare-tp4/evidence/sparkdash-v27-official.json)). Because the cache starts empty, `C2–C32` have `C/2` cold streams per level hitting `terminal_prefill`, making high-concurrency figures lower than warmed steady-state caches.

#### sparkDash Prefill (`16K–256K`, `cachedTokens = 1`, `method = server`)
| Target Length | `v2.6.0` Official TPS | **`v2.7.0` Official TPS** | vs `v2.6.0` | **`v2.7.0` TTFT** |
|---:|---:|---:|---:|---:|
| **16K** | `13,782.83 tok/s` | **`15,011.96 tok/s`** | **`+8.92%`** | **`1,104.62 ms`** |
| **32K** | `14,262.81 tok/s` | **`15,289.84 tok/s`** | **`+7.20%`** | **`2,158.37 ms`** |
| **64K** | `14,887.35 tok/s` | **`15,799.32 tok/s`** | **`+6.13%`** | **`4,170.17 ms`** |
| **128K** | `14,916.17 tok/s` | **`15,939.57 tok/s`** | **`+6.86%`** | **`8,249.62 ms`** |
| **256K** | `14,887.00 tok/s` | **`15,862.32 tok/s`** | **`+6.55%`** | **`16,567.81 ms`** |

#### sparkDash Decode (`Structured / Code / Prose` × `C1–C32`, `maxTokens = 400`, Fresh Isolated Half-Cold Regime)
| Prompt Type | Conc | `v2.6.0` Official (Fresh Isolated)<br>Agg / Mean Per-Stream / Mean TTFT | **`v2.7.0` Official (Fresh Isolated)**<br>Agg / Mean Per-Stream / Mean TTFT |
|---|---:|---:|---:|
| **Structured** | `C=1` | `173.63` / `173.63 tok/s` · `9.39 ms` | **`179.09`** / `179.09 tok/s` · **`8.80 ms`** |
| **Structured** | `C=2` | `260.62` / `132.68 tok/s` · `170.40 ms` | **`287.03`** / `146.43 tok/s` · `195.54 ms` |
| **Structured** | `C=4` | `379.21` / `102.00 tok/s` · `156.95 ms` | `371.46` / `100.59 tok/s` · `190.28 ms` |
| **Structured** | `C=8` | `506.14` / `68.22 tok/s` · `294.12 ms` | **`532.95`** / `78.08 tok/s` · `439.20 ms` |
| **Structured** | `C=16` | `764.00` / `52.64 tok/s` · `501.19 ms` | **`775.75`** / `57.45 tok/s` · `731.43 ms` |
| **Structured** | `C=32` | `1,220.11` / `42.70 tok/s` · `800.18 ms` | `1,145.46` / `43.67 tok/s` · `1,197.41 ms` |
| **Code** | `C=1` | `155.09` / `155.09 tok/s` · `148.70 ms` | **`159.48`** / `159.48 tok/s` · **`138.74 ms`** |
| **Code** | `C=2` | `216.26` / `109.25 tok/s` · `140.74 ms` | **`220.45`** / `113.55 tok/s` · **`111.82 ms`** |
| **Code** | `C=4` | `275.47` / `71.81 tok/s` · `208.55 ms` | `262.12` / `70.69 tok/s` · **`198.85 ms`** |
| **Code** | `C=8` | `348.96` / `48.78 tok/s` · `325.89 ms` | `329.45` / `46.85 tok/s` · `366.09 ms` |
| **Code** | `C=16` | `470.46` / `34.55 tok/s` · `693.83 ms` | `461.08` / `33.84 tok/s` · **`679.32 ms`** |
| **Code** | `C=32` | `635.72` / `24.50 tok/s` · `1,118.76 ms` | `632.61` / `23.77 tok/s` · `1,226.10 ms` |
| **Prose** | `C=1` | `87.44` / `87.44 tok/s` · `9.28 ms` | **`89.41`** / `89.41 tok/s` · `9.80 ms` |
| **Prose** | `C=2` | `130.73` / `67.36 tok/s` · `188.58 ms` | **`131.37`** / `66.90 tok/s` · `192.91 ms` |
| **Prose** | `C=4` | `178.15` / `46.56 tok/s` · `114.13 ms` | **`182.45`** / `47.32 tok/s` · `150.19 ms` |
| **Prose** | `C=8` | `245.39` / `32.28 tok/s` · `251.08 ms` | **`249.08`** / `32.63 tok/s` · `281.30 ms` |
| **Prose** | `C=16` | `356.77` / `24.09 tok/s` · `451.12 ms` | `353.52` / `23.39 tok/s` · `465.94 ms` |
| **Prose** | `C=32` | `487.96` / `16.44 tok/s` · `836.41 ms` | **`497.46`** / `16.73 tok/s` · **`808.57 ms`** |

### 3. Quality Gates · 2G Overflow Stress · Optional MOSS-AI & Reboot Verification

| Track / Suite | Verdict | Verified Details |
|---|---|---|
| **Eval v2 L0 `smoke`** | **PASS (`0`)** · 10/10 | Official vision 3/3, `prefix 8K` `981.5 → 31.0 ms`; post-reboot MOSS `821.4 → 9.74 ms` (`cache_salt` fix verified) |
| **Eval v2 L1 `quality`** | **Merged Dual PASS** (0 cloud calls) | `qeval` **`141/150`** (Δ `+0.67%`, `p=1.0`, beats v2.6 `140/150`); `GSM8K` **`967/1000`** (Δ `-0.60%`, `p=0.383`); native single-round `gsm8k/round2` + FEC lane `WARN (10)` preserved |
| **Eval v2 L2 `agent-soak`** | **43/43 Functional PASS** | 32K–600K needle **12/12**; `prefix/leaks=0`; `lateMaxRepetition=0.0`; `prefix64k` cold **`4,667.5 ms`** (`-4.30%`) → hot `53.73 ms` (FEC lane +3 `WARN` only) |
| **sparkDash Quality (`Default-6`)** | **`97.4%`** (**`+0.6 pp`** vs v2.6) | 1,238 items, 0 err (CI `96.5–98.1%`: QA **`100%`** / Arith **`100%`** / Track **`100%`** / GSM8K Plat **`99.5%`** / Reason **`95.0%`** / MMLU-Pro **`89.8%`**) |
| **2G Overflow Eviction Stress (`#1232`)** | **PASS (0 errors / 0 poison / 0 corruption)** | Peak `100.0%` (`1,246` `.ckpt` = `19.6× BACKLOG`), **`7.60×` turnover**, **`5,291` evictions**, `+231` unlinks/250 ms, `3,561` `Retry(Budget)` + 24-stream concurrent NVMe `FETCH` (`24/24` checksum match) |
| **Optional MOSS-AI (Phase 2 + Reboot)** | **9/9 Uncensored PASS (0 truncations)** · C1 **`79.04`** | `thinking=off 6/6 + on 3/3`; C1 geomean **`+4.71%`** vs v2.6 MOSS; orderly reboot (`3→2→1→0`) lifted GPU KV to **`5,024,384` (`5.02M`)** (`+38.56%`, `hostKvPages=0`) |

---

## 🔥 Six Engineering Decisions That Made It Fly

1. **Closing `#1232` Under Fire: 4-Node 2G `7.60×` Turnover Overflow Stress PASS**
   By stacking `#1503` + `#1233` (`MAINTENANCE_IN_FLIGHT = shard::BACKLOG / 2 = 32`), we drove a 4-node 2G disk prefix cache to `100.0%` capacity across `7.60×` full turnover (`5,291` evictions, `+231` files/250 ms burst, `3,561` `Retry(Budget)` backoffs, and 24 concurrent NVMe `FETCH` streams) with **zero submit errors, zero `Sharded` disconnects, and zero corruption** — safely restoring unified `25GiB + 100G` caching across Official and MOSS ([docs/50 §50.4](docs/50-deploy.md)).
2. **Surgical 3-Repo PR Stack + Mandatory `flashinfer#794` Rescue PR (0 Production Site Patches)**
   `flashinfer#745` unlocks `+6.13%–+8.92%` sparkDash Prefill gains, while mandatory **`#794`** rescues Vision AOT export from `#784`'s `varlen_attention_out` `SymInt` crash (`42/42` tests PASS); `recipes#743/#756` restores ABI-15 fused mHC and saves `371.25 MiB/GPU`. The only cross-PR overlap (`#1233` on `#1503` in `selene/src/composite.rs`) is resolved as a zero-behavior-change union in [patches/v2.7/](patches/v2.7/README.md).
3. **Hard Kernel Lock at `7.0.0-1019-nvidia-64k` (Never Blindly `apt upgrade`)**
   Following widespread DGX Spark reports of spontaneous hard reboots / Xid 13 on `7.0.0-1024` and memory corruption on `7.0.0-1025`, this recipe locks `7.0.0-1019-nvidia-64k` + `580.178.04` + CX7 `28.50.1002` with explicit `apt-mark hold` guardrails ([docs/20](docs/20-host-platform.md), [docs/70 §70.11.1](docs/70-troubleshooting.md)).
4. **`94820e10` Encrypted Rendezvous & Tunable GPU KV (`3.82M – 14.25M` Verified)**
   All boot scripts enforce an identical `0600` non-symlink `rendezvous.key` across all 4 nodes. Default `25GiB + 100G` yields **`5.02M` KV** on cold-reboot MOSS (`3.82M` aged Official); zero-re-export KV scaling is verified at **`7.41M`** (`22GiB`) and **`14.25M` (`14,248,192` tok, `hostKvPages = 0`)** at **`16GiB + 0`** (keep `--memory-limit` at `-8GiB` or wider and never enable `--kv-cache-extend ram` on GB10 UMA; see [docs/50 §50.4.1](docs/50-deploy.md)).
5. **MOSS-AI Uncensored Handoff + `9.170 GB` Safetensors Delta Prep**
   Reusing Official's 48 shards on Node 1 cuts MOSS download to `9.170 GB` (`22` symlinks + `1.237 GB` backbone Ranges + `7.933 GB` 3 fine-tuned MTP shards, 48/48 SHA256 verified), warm-exports in `25m20s` (`80/80` cached `b12x`), and switches losslessly on `:8100` ([docs/45](docs/45-weight-delta-download.md)).
6. **Honest Verdicts & Post-Reboot L0 `cache_salt` Hygiene**
   `tools/eval_v2/suites/smoke.py` now assigns an exclusive `cache_salt` to every L0/L2/L3 `cache_trial()`, eliminating `prefix-cold cached=1` false positives after reloading persisted disk caches on cold reboot — while preserving native L1/L2/L3 verdicts unmodified alongside full server-vs-client RCA.

---

## 🚀 Quickstart / AI Pilot Autopilot (3 Modes)

### Option A: Hand It to Your AI Agent (Recommended — Pick 1 of 3 Prompts)

Point any coding agent (Claude Code / Codex / Antigravity / …) at this repository and copy one of the three prompts below. The agent follows [AI-RUNBOOK.md](AI-RUNBOOK.md) to configure `DEPLOY_MODE`, lock `7.0.0-1019`, choose standard vs delta weight prep, drive the 10-stage state machine, and pause at `exit 3` confirmation gates before reboots or firmware flashes:

1. **Official-only (default baseline)**:
   ```text
   Follow AI-RUNBOOK.md to deploy v2.7.0 Official-only (DEPLOY_MODE=official) on my 4 DGX Sparks through Eval v2 verification; lock kernel 7.0.0-1019 and ask me before any high-risk step.
   ```
2. **Uncensored-only (MOSS-AI on `:8100`)**:
   ```text
   Follow AI-RUNBOOK.md to deploy v2.7.0 Uncensored-only (DEPLOY_MODE=moss / MOSS-AI) on :8100; pull MOSS 48 shards directly and run L0 + uncensored verification.
   ```
3. **Dual-weight (`both` + `9.170 GB` delta download + single-port switching)**:
   ```text
   Follow AI-RUNBOOK.md to deploy v2.7.0 Dual-weight (DEPLOY_MODE=both) with default active weight moss (or official); after Official 48 shards are on node1, follow docs/45 delta download (9.170 GB) to build MOSS-AI, export & prestage both cores, and verify round-trip switching and gates.
   ```

### Option B: Three-Command Bare-Metal Start

```bash
cp site/site.env.example site/site.env                   # Set DEPLOY_MODE=official|moss|both & node details
bash tools/export/build-hyperflare-runtime.sh            # Cluster idle: 3-repo PR stack (incl. #794) + build + 0600 key + sync
python3 -B tools/boot/hyperflare_ctl.py status           # Inspect 4-node services / GPU KV / serviceQPs=16
```

Run offline unit tests for Eval v2, sparkDash, encrypted rendezvous, and 3-mode config validation (no cluster needed):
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
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | **Locked `7.0.0-1019-nvidia-64k`** (ban `1024/1025`), GPU clock cap & 64K UMA policy |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | `v2.7.0` 3-repo PR stack (incl. mandatory `flashinfer#794` & `#1503+#1233` union diff) |
| **45** | [docs/45-weight-delta-download.md](docs/45-weight-delta-download.md) | **Safetensors Byte-Range Delta Download Guide** (MOSS `9.170 GB`, 48/48 SHA256) |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | 16K + 80 speculative graph 3-mode export, `--stage-only --tensor-parallel 4` & SASS audit |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | Single-port `:8100` switching, `94820e10` encryption, 2G stress proof, KV tuning (`3.82M–14.25M`) & `MemGuard` |
| **60** | [docs/60-gates.md](docs/60-gates.md) | **Eval v2 (L0–L4 + 62q uncensored) + sparkDash community suite** + legacy gates |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | Field postmortems (**§70.11**: `1024/1025` ban, `#784/#794`, `#1232/#1233/#1503`, `#1287/#1292`, encryption, L0 `cache_salt`) |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | Zero-dependency 3-repo upstream release radar |

Versioning discipline: [docs/80-versioning.md](docs/80-versioning.md); receipt-chain check: `python tools/lib/check-release.py --require-strict`.

---

## 📦 Boundaries & License

- **Included**: 3-repo build & 16K+80-graph 3-mode export scripts, single-port dual-weight controller (`hyperflare_ctl.py` with `94820e10` key guard, `systemd`, `MemGuard`), zero-behavior-change `#1233`-on-`#1503` union diff (`patches/v2.7/`), full **Eval v2 (L0–L4 + L0 `cache_salt` fix + frozen cloud scoring archive + 62q uncensored bank + v2.4.1/v2.6/v2.7 baselines)** & **sparkDash benchmark kit**, legacy `tools/gate/` compatibility scripts, upstream radar, 13-chapter manual, and strict release receipt chain.
- **Excluded**: Raw model weights (Node 1 only — pull normally or rebuild MOSS via `docs/45`), exported `.core` artifacts (export per [docs/40](docs/40-build-export.md)), live `rendezvous.key` secrets, GSM8K raw prompt text (generate in 1 command via [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py); frozen cloud baseline omits `http.jsonl` for licensing hygiene).
- **Hygiene & Privacy**: Every committed file passes `bash tools/lib/selfcheck.sh` (syntax / LF / dual-layer secret & host-string denylist) and `python tools/lib/check-release.py --require-strict`.
- **Honest Scope**: Verified end-to-end on the source 4×DGX Spark production cluster; not yet independently replicated on a second bare-metal cluster.
- **License**: MIT (this repo); Apache-2.0 (upstream Hyperflare, 0 production patches); MIT (`qeval` tasks by knapcio).
