<div align="center">

**简体中文** · [English](README_EN.md)

# ⚡ dgx-tp4-deepseek-flare

**四台桌面机 · 四根铜缆 · 零交换机 · 生产零魔改 · 加密握手 · MOSS-AI 三模式可选无审**

*Production Bare-Metal Recipe for **DeepSeek-V4.1-Flash-1214 × Hyperflare v2.7.0 TP4** on 4× NVIDIA DGX Spark (GB10 / SM121)*

[![Release](https://img.shields.io/badge/release-v2.7.0-00E5FF?style=flat-square&labelColor=0D1117)](releases/CURRENT.json)
[![Model](https://img.shields.io/badge/model-DeepSeek--V4.1--Flash--1214-7C4DFF?style=flat-square&labelColor=0D1117)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)
[![Deploy Modes](https://img.shields.io/badge/modes-official%20%7C%20moss%20%7C%20both-FF4081?style=flat-square&labelColor=0D1117)](AI-RUNBOOK.md)
[![Fabric](https://img.shields.io/badge/fabric-4%C3%97200G%20CX7%20Encrypted%20Ring-00E676?style=flat-square&labelColor=0D1117)](docs/10-fabric.md)
[![Bench](https://img.shields.io/badge/sparkDash%20%7C%20Prefill-97.4%25%20%7C%2015.94K%20tok%2Fs-00E676?style=flat-square&labelColor=0D1117)](releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json)
[![Kernel Lock](https://img.shields.io/badge/kernel-7.0.0--1019--nvidia--64k%20LOCKED-FFAB00?style=flat-square&labelColor=0D1117)](docs/20-host-platform.md)
[![License](https://img.shields.io/badge/license-MIT-90A4AE?style=flat-square&labelColor=0D1117)](LICENSE)

[三模式与 AI 托管](#-三行起跑--ai-一键托管三模式直达) · [实测成绩](#-硬核成绩单v270) · [MOSS 9.17 GB 差量备料](#-三模式部署与-safetensors-差量备料9170-gb) · [工程决定](#-六个让桌面集群稳跑满血的工程决定) · [十步复刻路线](#️-十步复刻路线) · [版本收据](releases/CURRENT.json)

</div>

---

> **一句话说透 `v2.7.0`**：三仓同步至 2026-12-27 审定基座且**生产代码 0 行站点魔改**——`flashinfer#745`（SM121 分层 MXFP4 DSA 索引器）+ **必带救火 `#794`**（修 `#784` Vision AOT `SymInt` 导出崩溃）、`recipes#743/#756`（恢复 RoCE ABI-15 融合 mHC + TP4 共享 `wq_b/wo_a` 省 `371.25 MiB/卡`）、`runtime#1503/#1233/#1292/#1504/#1203`（`#1203` 原生 BPE 零补丁，**`#1503+#1233` 经四机 `2G` 盘缓 `7.60×` 换血 / `5,291` 条淘汰压测 PASS 彻底根治 `#1232`**），全面接入 **`94820e10` 多机强制加密握手**；可选无审核权重由 **MOSS-AI**（`12b18ae3`）接棒退役的 MoonMath，48 片差量重建公网总计仅拉 **`9.170 GB`**。较 `v2.6.0`：单卡常驻省 `0.86 GiB`、MOSS 冷启 **`5.02M` KV**（`+38.56%`）、Eval v2 Prefill **`14.66K`**（`+5.14%`）、sparkDash Prefill **`15.94K`**（`+6.13%~+8.92%`）& Default-6 **`97.4%`**（`+0.6 pp`）、`project-8k C32` **`620.3`**、`mixed20` **`39.09 s`**（`-4.12%`）、MOSS **9/9 无审 0 截断** & C1 **`79.04 tok/s`**（`+4.71%`）。
>
> **🚨 平台安全警告**：请务必锁死内核 **`7.0.0-1019-nvidia-64k`** + 驱动 `580.178.04` + CX7 `28.50.1002`，**严禁 `apt upgrade` 升至 `7.0.0-1024`（社区大面积无征兆硬重启/Xid 13）或 `7.0.0-1025`（内存损坏）**，详见 [docs/20](docs/20-host-platform.md) 与 [docs/70 §70.11.1](docs/70-troubleshooting.md)。

```text
                ┌────────────────────────────────────────────────┐
                │  Switchless 4×200G ConnectX-7 DAC Closed Ring  │
                │  MTU 9000 · RoCEv2 GID 3 · 16 QP · 94820e10 加密│
                └────────────────────────────────────────────────┘

        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 1 (Rank 0 · 主控)  │◄────────────►│  Node 2 (Rank 1)         │
        │  :8100 deepseek-v4.1-flash              │  100G NVMe/权重 独立盘缓 │
        │  official | moss | both                 │  #1233+#1503 满容防炸服  │
        │  仅此单存原始权重（可差量）│              │  零原始权重冗余           │
        │  3.82M/5.02M KV · MemGuard              │  --prestaged + 0600 密钥 │
        └────────────▲─────────────┘              └────────────▲─────────────┘
                     │ 200G DAC                                │ 200G DAC
                     ▼                                         ▼
        ┌──────────────────────────┐   200G DAC   ┌──────────────────────────┐
        │  Node 4 (Rank 3)         │◄────────────►│  Node 3 (Rank 2)         │
        │  100G NVMe/权重 独立盘缓 │              │  100G NVMe/权重 独立盘缓 │
        │  #1147 disk 25G (1/2 RAM)│              │  #1147 disk 25G (1/2 RAM)│
        │  零原始权重冗余           │              │  零原始权重冗余           │
        └──────────────────────────┘              └──────────────────────────┘
```

---

## ⚡ 核心仪表盘（`v2.7.0` · 2026-12-27 冻结定版）

| sparkDash Prefill (`16K–256K`) | Eval v2 冷 Prefill (`32K / 128K`) | 高并发 (`project-8k` / `code C32`) | Eval v2 L1 (`0 云端费用`) | sparkDash (`Default-6`) & 盘缓压测 | 单卡常驻显存 & GPU KV |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`15.01K – 15.94K tok/s`**<br><sub>较 v2.6.0 `+6.13% ~ +8.92%`</sub> | **`14,569 / 14,664 tok/s`**<br><sub>较 v2.6.0 `+5.17% / +5.14%`</sub> | **`620.3 / 722.7 tok/s`**<br><sub>`mixed20 39.09s` (`-4.12%`)</sub> | **`141/150` · `967/1000`**<br><sub>合并双 PASS · `qeval` 超 v2.6</sub> | **`97.4%`** <sub>(`+0.6 pp`)</sub><br><sub>2G `7.60×` 淘汰压测 PASS</sub> | **`102.94 GiB` · `5.02M KV`**<br><sub>`-0.86 GiB/卡` · 冷启 `+38.56%`</sub> |

---

## 🧬 当前生产配方指纹

<details open>
<summary><b>点击展开 / 折叠完整身份锚（与 <code>config/recipe.env</code>、<code>releases/CURRENT.json</code> 逐项对齐）</b></summary>

| 维度 | 冻结锚点 |
|---|---|
| **版本与收据** | **`v2.7.0`**（tier C 定版 · [receipt.json](releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json) · [CHANGELOG](CHANGELOG.md)） |
| **模型权重（三选一）** | 默认原版：**`deepseek-ai/DeepSeek-V4.1-Flash-1214`**（`8108c1f4`）<br>现役可选无审：**`MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`**（`12b18ae3`，接棒已退役 MoonMath；相对官方 22 片同哈希软链 + 23 骨干差异片仅拉 `1.237 GB` + 3 片 MTP 全片 `7.933 GB` = 公网总计仅 **`9.170 GB`**） |
| **上游三仓** | `NVIDIA/hyperflare-inference@4264e26a` + `#1503, #1233, #1292, #1504, #1203`（合并 HEAD `9e4db4ff`）<br>`local-inference-lab/flashinfer@94cd1e3c` + `#745` + `#746`（TP4 0 图）+ **必带救火 `#794`**（合并 HEAD `e0ef8e4d`）<br>`local-inference-lab/hyperflare-recipes@47494bda` + `#743` + `#756`（合并 HEAD `e66db3c1`） |
| **站点补丁** | **生产代码 0 行站点魔改**；`#1203` 上游干净 rebase 零补丁（退役 v2.6 1 行单测补丁）；[patches/v2.7/](patches/v2.7/README.md) 仅存 `#1233` 叠在 `#1503` 之上的 `selene/src/composite.rs` 2 处邻接并集参考 diff（`selene 848+4` / `helios 1,351` / `distribution 68` 全 PASS） |
| **构建与导出锚** | `flare` SHA256 `7913f521…911d802` · 16K 闭环 + **80 张投机图**（135 图/秩，4/4 双读 SASS 一致：`#540` 272 节点、`#459/#743` 47 图、`#969` 78,222 PDL 边、`#745` 50 符号/95 图）：Official `gb10-tp4-202612270755/0757`（热导 `2,065.56 s`）· MOSS `gb10-tp4-202612271112/1114`（热导 `1,519.8 s`，80/80 100% 命中） |
| **单端口与加密握手** | 单端口 `0.0.0.0:8100`（`deepseek-v4.1-flash`），支持 `DEPLOY_MODE=official \| moss \| both`；接入 **`94820e10` 多机强制加密握手**（`--rendezvous-token-file`，四机一致 `0600` 常规非软链文件）；[hyperflare_ctl.py](tools/boot/hyperflare_ctl.py) 强制主秩先排空 `90s`、`--stage-only --tensor-parallel 4` 预分发与 `--prestaged` 启动 |
| **Engram & 100G 盘缓** | 统一契约：**`25GiB` Engram（`disk` + `resident scales` + `8 workers`）+ 每权重独占 `100G`/机 NVMe 盘缓**（`prefix-cache-{official,moss}` 严禁混用；经 2G 满容 `7.60×` 换血压测 PASS 确认 `#1232` 根治） |
| **护栏与锁死底座** | 4× `systemd`（`Restart=no` · `TimeoutStopSec=120`）+ `MemGuard`（软 4 GiB / 硬 2.5 GiB）+ **锁死内核 `7.0.0-1019-nvidia-64k`**（**严禁升 `1024/1025`**）· 驱动 `580.178.04` · CX7 `28.50.1002` · BIOS `0ACUM028` · GPU `300–2500 MHz` |

</details>

---

## 🔀 三模式部署与 Safetensors 差量备料（`9.170 GB`）

**MOSS-AI**（`MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`）是 `v2.7.0` 现役**可选无审核权重**（接棒已退役的 MoonMath）。复刻者只需在 `site/site.env` 设置 `DEPLOY_MODE` 即可三选一，所有导出、起服、切换与验收脚本自动联动：

| 部署模式（`DEPLOY_MODE`） | 适合谁 | `node1` 原始权重备料方式 | 导出核心 & 前缀缓存 | 默认验收轨迹 |
|---|---|---|---|---|
| **`official`**（默认） | 只需官方原版基准与稳定生产 | 常规拉取官方 1214 48 片（~475 GiB） | 仅 Official 核心 + 独占 `prefix-cache-official` | Eval v2 **L0 → L1 → L2 → L3**（+ 可选 sparkDash） |
| **`moss`** | 只需无审核单权重上线 `:8100` | 无底本直接拉 MOSS 48 片；有官方底本走差量法 | 仅 MOSS 核心 + 独占 `prefix-cache-moss` | Eval v2 **L0 → `uncensored` 62 题** + 9/9 无审 & C1 |
| **`both`** | 需要单端口 `:8100` 原版 ↔ 无审无损切换 | 官方 48 片底本 + **[docs/45](docs/45-weight-delta-download.md) Safetensors 差量重建**（22 片软链 + `1.237 GB` 骨干差量 + `7.933 GB` 3 片 MTP = 公网总计仅 **`9.170 GB`**） | 两套核心均预分发，各自独占 `100G`/机 NVMe 盘缓（严禁混用） | Official L0–L3 + MOSS L0/无审/C1 + 单端口往返切换 |

> **💡 MOSS-AI 48 片差量重建实测账单（详见 [docs/45 — Safetensors 权重差量下载指南](docs/45-weight-delta-download.md)）**
> 相对官方 `8108c1f4` 的 48 片：MOSS `12b18ae3` 有 **22 片 SHA256 逐字节相同**（零下载只读软链复用）；**23 片骨干差异片（`170.55 GB`）**经解析 Safetensors 8 字节头与 JSON `data_offsets`、仅通过 HTTP `Range` 拉取 92 个变化张量仅需 **`1.237 GB`**（`node1` 耗时 `60.2 s`，0 全片回退）；叠加 **3 片精调 MTP 全片（`7.933 GB`）**，公网总计仅下载 **`9.170 GB`**（24 并发 `108.8 s`），**48/48 整片回读 SHA256 + 96,085 张量归属 + 0 断链全绿**。

---

## 📊 硬核成绩单（`v2.7.0`）

> 正式工程门禁执行 **[Eval v2](tools/eval_v2/README.md)**（固定 `T=1.0, top_p=1.0`、省略 `top_k`、**0 云端 API 调用**、7 项 `clamp_*` 增量全 `+0`、四机零硬错），并辅以 **[sparkDash](tools/sparkdash/baselines/v2.7-official/SUMMARY.md)** 社区 5 阶段对照与 **2G 盘缓满容淘汰压测**。全部数字与不可变收据 [receipt.json](releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json) 逐项一致。

### 1. Eval v2 Official · 冷预填、并发解码与混压（`v2.7.0` vs `v2.6.0`）

#### 冷 Prefill 吞吐（tok/s）与冷/热前缀 TTFT（hitRate `1.0`）
| 指标 | `v2.4.1` 冻结基线 | `v2.6.0` | **`v2.7.0`（`#745` + `#743/#756`）** | 较 `v2.6.0` |
|---|---:|---:|---:|---:|
| **冷 Prefill `8K`** | 10,006.4 | 11,422.3 | **`11,830.0 tok/s`** | **`+3.57%`** |
| **冷 Prefill `32K`** | 12,724.3 | 13,853.3 | **`14,569.3 tok/s`** | **`+5.17%`** |
| **冷 Prefill `128K`** | 13,438.2 | 13,947.0 | **`14,664.3 tok/s`** | **`+5.14%`** |
| **冷前缀 TTFT `32K` / `128K`** | — | `2,592.6 / 9,471.1 ms` | **`2,502.9 / 8,946.9 ms`** | **`-3.46% / -5.54%`** |
| **热前缀 TTFT `32K`（诚实分离附注）** | `28.48 ms` | `17.50 ms` | 客户端 LAN `38.57 ms`\*<br>**服务端 `7.09–11.73 ms` · node1 回环中位 `11.12 ms`** | 见下方注\* |
| **热前缀 TTFT `128K`** | `56.24 ms` | `32.12 ms` | **`36.00 ms`**（较 v2.4.1 **`-35.99%`**） | `+12.07%` |

> \* **原生 L3 裁决诚实说明（绝不篡改原始报告）**：`v2.7.0` 原生 Eval v2 L3 返回 `FAIL (2)` **唯一原因**是单样本 Windows 控制机局域网测得的 `prefix32768/hotTtftMs = 38.57 ms`。RCA 专项分离取证（[eval-v2-l0-l4.json](releases/2026-12-27-v2.7-hyperflare-tp4/evidence/eval-v2-l0-l4.json)）证实：服务端 Prometheus TTFT 仅 **`7.095–11.729 ms`**（队列 `0.56–0.87 ms`），`node1` 本机回环端到端仅 **`10.85–14.77 ms`（中位 `11.12 ms`）**，额外 ~20 ms 源自 Windows `vEthernet` 短连接发送 140 KB JSON 的网络栈抖动（`send 12.28–13.47 ms`）。

#### 并发 Decode 吞吐（tok/s，共同解码窗 · 括号内为较 `v2.6.0` 与 `TPOT P99`）
| 负载场景 | `C=1` | `C=4` | `C=16` | `C=32` | 亮点与对比 |
|---|---:|---:|---:|---:|---|
| **`project-8k`（8K 思考）** | **`108.96`**<br><sub>`+5.17%` · `9.42 ms`</sub> | **`216.02`**<br><sub>`+4.85%` · `19.65 ms`</sub> | **`415.78`**<br><sub>`+1.47%` · `40.46 ms`</sub> | **`620.28`**<br><sub>`+1.78%` · `55.27 ms`</sub> | **全 4 档刷新历史新高** |
| **`local-code`（非思考代码）** | **`116.12`**<br><sub>`-3.15%`\* · `8.76 ms`</sub> | **`242.36`**<br><sub>`+1.01%` · `17.19 ms`</sub> | **`503.70`**<br><sub>`+4.11%` · `34.41 ms`</sub> | **`722.68`**<br><sub>`+0.21%` · `46.27 ms`</sub> | C4/C16/C32 全面领先；\*C1 为 MTP 接受率随机波动（`3.08 vs 3.56`），仍优于 v2.4.1 `+1.30%` |
| **`local-prose`（非思考长文）** | **`67.05`**<br><sub>`+4.30%` · `15.19 ms`</sub> | **`147.81`**<br><sub>`+3.21%` · `27.96 ms`</sub> | **`291.84`**<br><sub>`+1.27%` · `55.93 ms`</sub> | **`427.00`**<br><sub>`+2.55%` · `77.10 ms`</sub> | **全 4 档领先**；MTP **`2.3991`**（`+1.28%`）· `mixed20` **20/20 (`39.09 s`, `-4.12%`)** |

### 2. sparkDash 社区对榜 · Prefill（16K–256K）与 Decode（C1–C32）实测明细

> 两代 Official（`v2.6.0 1150` vs `v2.7.0 0755`）均在**完全相同的全新空白隔离 100G 盘缓口径**下完成 5 阶段采集（1,446/1,446 零失败；详见 [v2.7 SUMMARY.md](tools/sparkdash/baselines/v2.7-official/SUMMARY.md) 与 [sparkdash-v27-official.json](releases/2026-12-27-v2.7-hyperflare-tp4/evidence/sparkdash-v27-official.json)）。因首次运行于空白隔离缓存，Decode `C2–C32` 每档有半数（`C/2`）流首次冷启并经过 `terminal_prefill`，高并发读数天然低于热缓存常驻态。

#### sparkDash Prefill（`16K–256K`，`cachedTokens = 1`，`method = server`）
| 目标长度 | `v2.6.0` Official 吞吐 | **`v2.7.0` Official 吞吐** | 较 `v2.6.0` | **`v2.7.0` TTFT** |
|---:|---:|---:|---:|---:|
| **16K** | `13,782.83 tok/s` | **`15,011.96 tok/s`** | **`+8.92%`** | **`1,104.62 ms`** |
| **32K** | `14,262.81 tok/s` | **`15,289.84 tok/s`** | **`+7.20%`** | **`2,158.37 ms`** |
| **64K** | `14,887.35 tok/s` | **`15,799.32 tok/s`** | **`+6.13%`** | **`4,170.17 ms`** |
| **128K** | `14,916.17 tok/s` | **`15,939.57 tok/s`** | **`+6.86%`** | **`8,249.62 ms`** |
| **256K** | `14,887.00 tok/s` | **`15,862.32 tok/s`** | **`+6.55%`** | **`16,567.81 ms`** |

#### sparkDash Decode（`Structured / Code / Prose` × `C1–C32`，`maxTokens = 400`，空白隔离半冷同口径）
| 负载类型 | 并发 | `v2.6.0` Official（空白隔离）<br>聚合 / 单流均速 / 平均 TTFT | **`v2.7.0` Official（空白隔离）**<br>聚合 / 单流均速 / 平均 TTFT |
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

### 3. 质量门 · 2G 满容压测 · MOSS-AI 无审与冷启实测

| 轨道 / 套件 | 实测结果 | 关键明细与口径 |
|---|---|---|
| **Eval v2 L0 `smoke`** | **PASS (`0`)** · 10/10 | Official 视觉 3/3、`prefix 8K` `981.5 → 31.0 ms`；MOSS 冷启 `821.4 → 9.74 ms`（`cache_salt` 修复生效） |
| **Eval v2 L1 `quality`** | **合并双 PASS**（0 云端费用） | `qeval` **`141/150`**（Δ `+0.67%`, `p=1.0`，超 v2.6 `140/150`）；`GSM8K` **`967/1000`**（Δ `-0.60%`, `p=0.383`）；原生单轮 `gsm8k/round2` + FEC lane 标 `WARN (10)` 如实保留 |
| **Eval v2 L2 `agent-soak`** | **43/43 功能全过** | 32K–600K 针测 **12/12**；`prefix/leaks=0`；`lateMaxRepetition=0.0`；`prefix64k` 冷 **`4,667.5 ms`** (`-4.30%`) → 热 `53.73 ms`（仅 FEC lane +3 标 `WARN`） |
| **sparkDash Quality (`Default-6`)** | **`97.4%`**（**`+0.6 pp`** vs v2.6） | 1,238 题 0 错（CI `96.5–98.1%`：QA **`100%`** / Arith **`100%`** / Track **`100%`** / GSM8K Plat **`99.5%`** / Reason **`95.0%`** / MMLU-Pro **`89.8%`**） |
| **2G 盘缓满容淘汰压测 (`#1232`)** | **PASS（0 错 0 断链 0 损坏）** | 峰值 `100.0%`（`1,246` `.ckpt` = `19.6× BACKLOG`）、**`7.60×` 换血**、**`5,291` 淘汰**、250 ms `+231` 文件、`3,561` `Retry(Budget)` + 24 路 NVMe 回载（`24/24` 校验一致） |
| **可选无审 MOSS-AI（Phase 2 + 冷启）** | **9/9 无审 PASS（0 截断）** · C1 **`79.04`** | `thinking=off 6/6 + on 3/3`；C1 几何均速较 v2.6 MOSS **`+4.71%`**；冷启（`3→2→1→0`）GPU KV 达 **`5,024,384`（`5.02M`）**（`+38.56%`，`hostKvPages=0`） |

---

## 🔥 六个让桌面集群稳跑满血的工程决定

1. **`#1503 + #1233` 满容淘汰压测闭环：彻底根治 `#1232`，安心开启 `100G` 盘缓**
   在 `2G` 极限限额下把四机盘缓写满到 `100.0%` 并持续 `7.60×` 换血（`5,291` 条淘汰、瞬时 `250 ms` `+231` 文件 + 24 路并发 NVMe 回载），`MAINTENANCE_IN_FLIGHT = 32` 限流与 `Retry(Budget)` 退让全程实现 **`0` 提交错、`0` `Sharded` 断链毒化、`0` 损坏**——Official 与 MOSS 均恢复统一 `25GiB + 100G` 盘缓契约（[docs/50 §50.4](docs/50-deploy.md)）。
2. **三仓精准抢跑 + 必带救火 PR `#794`（生产 0 魔改）**
   `flashinfer#745` 带来 16K–256K Prefill **`+6.13% ~ +8.92%`** 提速，但基准 `94cd1e3c` 含 `#784` 会让 Vision AOT 导出在 `varlen_attention_out` 报 `SymInt` 崩溃——本配方钉入必带救火 **`#794`**（`42/42 PASS`）与 `recipes#743/#756`（实省 `371.25 MiB/卡`），并将 `#1233` on `#1503` 的 2 处邻接冲突做成零业务改动并集由脚本自动合入（[docs/30](docs/30-upstream-patches.md)）。
3. **锁死 `7.0.0-1019-nvidia-64k` 底座红线，绝不盲目 `apt upgrade`**
   DGX Spark 社区已验证 `7.0.0-1024` 存在大面积无征兆硬重启 / Xid 13、`7.0.0-1025` 存在内存损坏；本仓在 [docs/20](docs/20-host-platform.md) 与 [docs/70 §70.11.1](docs/70-troubleshooting.md) 明确锁定 `7.0.0-1019-nvidia-64k` + `580.178.04` + `28.50.1002` 并给出 `apt-mark hold` 命令。
4. **`94820e10` 多机加密握手 + 按需调节 GPU KV（`3.82M – 14.25M` 实测全覆盖）**
   所有启停脚本内置 G5 护栏，强制校验四机一致的 `0600` 非软链 `rendezvous.key`。默认 `25GiB + 100G` 在冷启后即可给出 **`5.02M` KV**（Official 7.5d 久跑 `3.82M`）；若需超大并发上下文，免重导改 `site/site.env` 即可切换：`22GiB` 同核实测 **`7.41M` KV**，**`16GiB + 0`（关盘缓）源集群实测达 `14.25M` KV（`14,248,192` tok，`hostKvPages = 0`）**（红线：`--memory-limit` 不薄于 `-8GiB`、严禁 `--kv-cache-extend ram`，详见 [docs/50 §50.4.1](docs/50-deploy.md)）。
5. **MOSS-AI 无审核接棒 + `9.170 GB` 差量备料（省 ~98% 流量与 309 GiB 盘）**
   从官方 48 片只读底本出发，22 片软链复用 + 23 骨干片 `Range` 仅拉 `1.237 GB` + 3 片精调 MTP `7.933 GB`，108.8 秒备齐 48/48 SHA256 全验的 MOSS 权重，热 `b12x` 复用 25 分钟完成核心导出，单端口 `:8100` 无损往返切换（[docs/45](docs/45-weight-delta-download.md)）。
6. **把诚实评测与冷启防误报写进工具链（Eval v2 L0 `cache_salt` 修复）**
   同步 `smoke.py` 为 L0/L2/L3 所有 `cache_trial()` 生成独占 `cache_salt`，根治冷启重载持久化盘缓后的 `prefix-cold cached=1` 假阳性；同时坚持**绝不篡改原生 L1/L2/L3 退出码**，将 Windows LAN 单样本 32K 热首字抖动与服务端 `7.09–11.73 ms` / 本机回环 `11.12 ms` 实证分开归档。

---

## 🚀 三行起跑 / AI 一键托管（三模式直达）

### 方式 A：交给 AI Agent 全自动部署（推荐，三选一直接复制）

把本仓库交给任意 AI Agent（Claude Code / Codex / Antigravity / …），按你的目标直接复制对应一句话，AI 会依据 [AI-RUNBOOK.md](AI-RUNBOOK.md) 自动设置 `DEPLOY_MODE`、锁死 `7.0.0-1019` 内核、规划备料、跑通 10 阶段状态机并在重启/刷固件等高危步骤停在 `exit 3` 等你确认：

1. **仅部署官方原版（默认推荐）**：
   ```text
   照 AI-RUNBOOK.md 在我的 4 台 DGX Spark 上部署 v2.7.0 官方原版（DEPLOY_MODE=official）到 Eval v2 验收，锁死 7.0.0-1019 内核，高危步骤停下来问我。
   ```
2. **仅部署无审核版（MOSS-AI，单权重上线 `:8100`）**：
   ```text
   照 AI-RUNBOOK.md 只部署 v2.7.0 无审核版（DEPLOY_MODE=moss / MOSS-AI）上线 :8100，没有官方底本请常规拉取 MOSS 48 片并跑到 L0 + uncensored 验收。
   ```
3. **双权重都部署（MOSS 差量备料仅拉 `9.170 GB` + 单端口无损切换）**：
   ```text
   照 AI-RUNBOOK.md 部署 v2.7.0 双权重（DEPLOY_MODE=both），默认在线 moss（或 official）；node1 备好官方 48 片底本后按 docs/45 用差量法仅拉 9.170 GB 组装 MOSS-AI，两套核心都导出预分发并跑通往返切换与验收。
   ```

### 方式 B：手动三行起跑

```bash
cp site/site.env.example site/site.env                   # 设定 DEPLOY_MODE=official|moss|both 与节点信息
bash tools/export/build-hyperflare-runtime.sh            # 停服态：三仓 PR 栈（含 #794）+ 编译 + 生成 0600 密钥 + 同步四机
python3 -B tools/boot/hyperflare_ctl.py status           # 查看四机服务态 / GPU KV / serviceQPs=16
```

离线验证全部评测框架、加密握手与三模式配置（无需集群在线）：
```bash
python3 -B -m unittest discover -s tools/eval_v2/tests -v
python3 -B -m unittest tools/sparkdash/test_sparkdash.py -v
```

---

## 🗺️ 十步复刻路线

| 阶段 | 文档 | 核心内容 |
| :---: |---|---|
| **00** | [docs/00-overview.md](docs/00-overview.md) | 架构全景、硬件清单、三模式配置与目录约定 |
| **10** | [docs/10-fabric.md](docs/10-fabric.md) | 无交换机 4×200G ConnectX-7 闭环布线、MTU 9000 与 RoCE GID 核验 |
| **20** | [docs/20-host-platform.md](docs/20-host-platform.md) | **锁死 `7.0.0-1019-nvidia-64k`**（严禁升 `1024/1025`）、时钟上限与 64K UMA 策略 |
| **30** | [docs/30-upstream-patches.md](docs/30-upstream-patches.md) | `v2.7.0` 三仓 PR 栈（含必带 `flashinfer#794`、`#1503+#1233` 2 处邻接并集参考） |
| **45** | [docs/45-weight-delta-download.md](docs/45-weight-delta-download.md) | **Safetensors 权重差量下载与字节区间重建指南**（MOSS 仅拉 `9.170 GB`，48/48 SHA256） |
| **40** | [docs/40-build-export.md](docs/40-build-export.md) | 16K 闭环 + 80 图三模式导出、`--stage-only --tensor-parallel 4` 预分发与双读 SASS 审计 |
| **50** | [docs/50-deploy.md](docs/50-deploy.md) | 单端口 `:8100` 切换、`94820e10` 加密握手、2G 满容压测实证、KV 调优（`3.82M–14.25M`）与 `MemGuard` |
| **60** | [docs/60-gates.md](docs/60-gates.md) | **Eval v2（L0–L4 + 无审 62 题）+ sparkDash 社区对榜** + 传统门兼容 |
| **70** | [docs/70-troubleshooting.md](docs/70-troubleshooting.md) | 实战排障档案（**§70.11**：`1024/1025` 禁升、`#784/#794`、`#1232/#1233/#1503`、`#1287/#1292`、加密握手与 L0 `cache_salt`） |
| **85** | [docs/85-upstream-radar.md](docs/85-upstream-radar.md) | 零依赖上游三仓版本雷达（绿灯静默、红灯精准推送升级窗口） |

版本定版规范见 [docs/80-versioning.md](docs/80-versioning.md)；收据链校验用 `python tools/lib/check-release.py --require-strict`。

---

## 📦 仓库边界与许可

- **包含**：三仓构建与 16K+80 图三模式导出脚本、单端口双权重控制器（`hyperflare_ctl.py` 含 `94820e10` 加密握手校验 + `systemd` + `MemGuard`）、`patches/v2.7/` 零业务改动并集参考 diff、完整 **Eval v2（L0–L4 + L0 `cache_salt` 修复 + 冻结官方云评分归档 + 62 题无审库 + v2.4.1/v2.6/v2.7 性能归档）** 与 **sparkDash 对榜工具**、传统 `tools/gate/` 兼容套件、上游雷达、十三章中文手册（含 `docs/45` 差量下载指南）、strict 版本收据链。
- **不含**：模型权重（仅放 `node1`，按需常规拉取或走 `docs/45` 差量重建）、导出核心（按 [docs/40](docs/40-build-export.md) 自行导出）、多机握手真实密钥 `rendezvous.key`、GSM8K 原题文本（用 [evals/gsm8k_from_hf.py](evals/gsm8k_from_hf.py) 一键自转；云端评分归档已剔除含原题文本的 `http.jsonl`）。
- **质量与隐私承诺**：所有入库文件均通过 `bash tools/lib/selfcheck.sh`（语法 / LF / 双层脱敏黑名单）与 `python tools/lib/check-release.py --require-strict` 强校验。
- **诚实声明**：本配方在源 4×DGX Spark 生产集群全链实测通过，尚未在第二套独立裸机集群从零复验（各章均标明可信级别）。
- **许可**：本仓 MIT；上游 Hyperflare Apache-2.0（生产 0 魔改）；`qeval` 题库 MIT（knapcio）。
