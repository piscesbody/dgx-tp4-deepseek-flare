# 00 — 总览与复刻路线图（Hyperflare v2.7.0）

> **可信级别**：✅ `v2.7.0`（Hyperflare TP4 三仓推进 + `flashinfer#745/#794` + `recipes#743/#756` + `runtime#1503/#1233/#1292/#1504/#1203` + `94820e10` 多机强制加密握手 + MOSS-AI 接棒无审核 + 2G 盘缓满容压测 PASS + 四机冷启 `5.02M` KV）身份、Eval v2（L0–L4）全部 74 项指标、sparkDash 社区对照、满容淘汰压测与双权重往返已在源集群全链实测封板（2026-12-27）；⚠️ 复刻脚本在第二套独立裸机集群上的首次执行尚未闭环验证——遇阻请对照 [docs/70](70-troubleshooting.md) 或提 issue。

## 这是什么

本仓库是 **4×DGX Spark（GB10 / SM121）集群上 DeepSeek-V4.1-Flash-1214 × Hyperflare TP4（`v2.7.0`）推理部署的完整复刻配方**：覆盖裸机底座（无交换机 QSFP 环网 / 锁死 `7.0.0-1019-nvidia-64k` / CX7 固件 / GPU 锁频）、生产零魔改的三仓源码构建、可选三模式权重备料（**仅原版 `official` / 仅无审核 `moss` / 双权重 `both` + MOSS Safetensors 差量重建公网总计仅拉 `9.170 GB`**）、16K 闭环 + 80 张投机图导出、`--stage-only --tensor-parallel 4` 预分发验签、单端口 `:8100` + `94820e10` 加密握手 + `systemd` + UMA `MemGuard` 部署、**Eval v2（L0–L4）+ sparkDash 社区对榜**验收，以及上游版本雷达巡检。

### 源集群定版基座（`v2.7.0`，2026-12-27 封板）

| 项 | 值 |
|---|---|
| 上游三仓 | `NVIDIA/hyperflare-inference@4264e26a` + `#1503/#1233/#1292/#1504/#1203`（合并 HEAD `9e4db4ff`）；`local-inference-lab/flashinfer@94cd1e3c` + `#745` + `#746`（注：TP4 0 图）+ **必带救火 `#794`**（合并 HEAD `e0ef8e4d`）；`local-inference-lab/hyperflare-recipes@47494bda` + `#743` + `#756`（合并 HEAD `e66db3c1`） |
| 站点补丁 | **生产代码 0 行站点魔改**；`#1203` 已上游干净 rebase（零补丁）；`patches/v2.7/` 仅存 `#1233` 叠加 `#1503` 时 `selene/src/composite.rs` 2 处邻接行的零业务改动并集参考 diff |
| runtime 二进制 | `flare` SHA256 `7913f5212d1e3b33…911d802`（完整值见 [`config/recipe.env`](../config/recipe.env)） |
| 导出形态 | 16K 闭环 `ring_rsag_allreduce=True` + **80 张投机图**（共 135 图/秩）；Official `gb10-tp4-202612270755/0757`（可选无审核 **MOSS-AI** `gb10-tp4-202612271112/1114`，接棒退役的 MoonMath） |
| 服务形态 | 4× `systemd` user units（`Restart=no` + `TimeoutStopSec=120`）+ UMA `MemGuard` + **`94820e10` 强制加密握手**（`--rendezvous-token-file` 四机一致 `0600` 非软链密钥）· 单端口 `0.0.0.0:8100` · 统一模型 ID `deepseek-v4.1-flash` · 支持 `DEPLOY_MODE=official \| moss \| both` |
| Engram & 前缀缓存 | `#1147` 统一 `disk 25GiB + resident scales + 8 workers` + 每权重独占 **`100G`/节点本地 NVMe 盘缓**（`drain=90s`，经 `#1233+#1503` 四机 `2G` 满容 `7.60×` 换血 / `5,291` 条淘汰压测 PASS 根治 `#1232`） |
| 显存 & GPU KV | 单卡常驻 `103.80 → 102.94 GiB`（**`-0.86 GiB/卡`**，`#756` 实省 `371.25 MiB/卡`）；Official 7.5d 久跑 **`3,824,128`** / MOSS 冷启 **`5,024,384`（`5.02M`）**（`hostKvPages = 0`，底线 `>= 3,000,000`） |
| 平台底座（⚠️ 锁死） | **锁死 `7.0.0-1019-nvidia-64k`** / 驱动 `580.178.04` / CX7 固件 `28.50.1002` / BIOS `0ACUM028` / GPU `300,2500` MHz（**严禁 `apt upgrade` 升至 `7.0.0-1024/1025`**，见 [docs/20](20-host-platform.md)） |

### 定版成果摘要（详见 [README](../README.md) 与 [v2.7.0 收据](../releases/2026-12-27-v2.7-hyperflare-tp4/receipt.json)）

- **Eval v2（Official L0–L4，0 云端调用，7 项 `clamp_*` 全 `+0`）**：
  - **L0 smoke**：**PASS (`0`)**，10/10，视觉 3/3；`prefix 8K` `981.54 → 30.98 ms`（MOSS 冷启后 `821.43 → 9.74 ms`）；
  - **L1 quality**：合并双 PASS（`qeval` **141/150** Δ `+0.67%` 超 `v2.6.0` `140/150`，`gsm8k` **967/1000** Δ `-0.60%` `p=0.383`；原生单轮 `gsm8k/round2` 480/500 + FEC lane 标 `WARN (10)` 如实保留）；
  - **L2 agent-soak**：43/43 功能全过（32K–600K 针测 **12/12**、`prefix/leaks = 0`、`lateMaxRepetition = 0.0`、`prefix64k` 冷 `4,667.49 ms` **`-4.30%`** → 热 `53.73 ms`；仅 FEC lane +3 标 `WARN`）；
  - **L3 perf（669/669）**：冷 Prefill 8K/32K/128K = **`11,830.0 / 14,569.3 / 14,664.3` tok/s**（较 `v2.6.0` **`+3.57% / +5.17% / +5.14%`**）；`project-8k` C1/C4/C16/C32 = **`109.0 / 216.0 / 415.8 / 620.3` tok/s**（**`+5.17% / +4.85% / +1.47% / +1.78%`**）；`local-prose` 全档 **`+1.27% ~ +4.30%`**；`local-code` C4/C16/C32 = **`242.4 / 503.7 / 722.7`**（`+1.01% / +4.11% / +0.21%`，C1 `116.1` `-3.15%` 属 MTP 随机接受率波动）；`mixed20` **20/20 PASS (`39.09 s`，`-4.12%`)**。（注：原生 L3 `FAIL (2)` 唯一源自单样本 Windows LAN `prefix32768/hotTtftMs = 38.57 ms`，RCA 已实证服务端 Prometheus TTFT 仅 **`7.09–11.73 ms`**、node1 本机回环中位 **`11.12 ms`**。）
- **sparkDash 社区对照（Official，1,446/1,446 零失败）**：16K–256K Prefill **`15.01K / 15.29K / 15.80K / 15.94K / 15.86K` tok/s**（较 `v2.6.0` **`+6.13% ~ +8.92%`**）；Default-6 质量总分 **`97.4%`**（CI `96.5–98.1%`，**`+0.6 pp`**，QA/Arith/Track 全 `100%`）。
- **2G 盘缓满容淘汰防崩溃压测**：峰值 `100.0%`、`7.60×` 换血、`5,291` 条淘汰、250 ms 瞬时 `+231` 文件、`3,561` 次 `Retry(Budget)` 退让 + 24 路并发 NVMe 回载，**0 报错 / 0 断链 / 0 损坏 PASS**。
- **可选无审核 MOSS-AI（Phase 2 + 冷启验收）**：无审抽检 **9/9 PASS（0 截断）**，3 负载 C1 几何均速 **`79.04 tok/s`**（较 v2.6 MOSS **`+4.71%`**），有序冷重启（`3→2→1→0`）后 GPU KV 达 **`5.02M`**（较重启前 **`+38.56%`**）。

---

## 硬件与前提

- 4× NVIDIA DGX Spark（GB10 / SM121，128 GiB UMA/台），本地 NVMe 建议可用空间：
  - 单权重模式（`official` 或 `moss`）：`node1 >= 1.4 TB`，`node2..4 >= 600 GB`；
  - 双权重模式（`both`）：`node1 >= 2.0 TB`（采用 [docs/45](45-weight-delta-download.md) 22 片软链 + 1.237 GB 骨干差量 + 3 片 MTP 全片，公网总计仅拉 `9.170 GB` 并省 ~290+ GiB 磁盘），`node2..4 >= 1.0 TB`；
- 四机无交换机 200G QSFP DAC 环网布线（`node1↔2↔3↔4↔1`，共 4 条链路 8 口）；
- 管理网互通 SSH，部署账户在四机开启 `sudo loginctl enable-linger <user>`；
- 原始 HF 权重自行获取（`deepseek-ai/DeepSeek-V4.1-Flash-1214` 与可选 `MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`）；本仓已内置冻结官方 1214 云质量评分归档（`tools/eval_v2/baselines/official-1214-hf24-t1/`），**L1 质量验收全程 0 云端 API 费用**。

---

## 复刻 10 步路线图

| 步 | 内容 | 章节 |
|---|---|---|
| 1 | 选定部署模式（`official` / `moss` / `both`）并填 `site/site.env` + 预检 | 本页下方 |
| 2 | 环网配置与验证（寻址 / MTU 9000 / RoCEv2 GID 3 / mesh） | [10](10-fabric.md) |
| 3 | 主机底座（**锁死内核 `7.0.0-1019-nvidia-64k`** / CX7 固件 / BIOS / GPU 锁频） | [20](20-host-platform.md) |
| 4 | 上游三仓源码与固定 PR 栈（含 `flashinfer#794` 必带救火 PR）编译、`uv sync` 与生成 `0600` 加密握手密钥 | [30](30-upstream-patches.md) |
| 5 | 原始权重备料（单权重常规拉取，或双权重按 **Safetensors 差量法仅拉 `9.170 GB`**） | [45](45-weight-delta-download.md) |
| 6 | 16K 闭环 + 80 张投机图导出、`--stage-only --tensor-parallel 4` 预分发与 SASS 审计 | [40](40-build-export.md) |
| 7 | 单端口 `:8100` + `94820e10` 加密握手 + `systemd` + UMA `MemGuard` + `#1147` `disk 25GiB` + 独立 100G 盘缓起服与切换 | [50](50-deploy.md) |
| 8 | 验收：**Eval v2（L0–L4）+ sparkDash 社区对榜**（兼容传统 `run-gate-v2.sh`） | [60](60-gates.md) |
| 9 | 不达标排障（含 `7.0.0-1024/1025` 禁升、`flashinfer#784/#794`、`#1232/#1233/#1503`、`#1287/#1292` 与 Slab 重启） | [70](70-troubleshooting.md) |
| 10 | 配置定时上游版本雷达（零追新焦虑） | [85](85-upstream-radar.md) |

版本迭代与 strict 收据定版：[80](80-versioning.md)。附录（许可 / 敏感物 / GSM8K 合规）：[90](90-appendix.md)。

## 第一步：站点配置

```bash
cd <本仓库>
cp site/site.env.example site/site.env
# 编辑 site/site.env：
#   1. 设定 DEPLOY_MODE="official"（仅原版，默认）| "moss"（仅无审核 MOSS-AI）| "both"（双权重）
#   2. 填 NODES / SSH_USER / MGMT_IPS / MASTER_IP / CHECKPOINT_DIR / NODE_WORKROOT / GSM8K_DATA
bash -c 'source tools/lib/site.sh && echo "OK mode=$TP4F_DEPLOY_MODE active=$TP4F_ACTIVE_WEIGHT rv_key=$TP4F_RENDEZVOUS_TOKEN_FILE"'
```

## 仓库结构导览

```text
site/       唯一站点配置模板（site.env.example，含 DEPLOY_MODE 三选一与加密握手密钥路径）+ netplan 渲染 + 预检
config/     配方锚（recipe.env v2.7.0）+ 双轨门禁阈值（gate-thresholds.json）+ 脱敏黑名单
patches/
  v2.7/     生产 0 魔改；仅存 runtime #1233 叠加 #1503 的 selene/src/composite.rs 2 处邻接并集参考 diff
  v2* / legacy-v1/  历史版本补丁归档（v2.7.0 不使用）
tools/
  export/   三仓构建（含 PR 栈与 0600 rendezvous.key 初始化）、16K+80 图三模式导出与 export_runner.py
  boot/     单端口双权重控制器（hyperflare_ctl.py，含加密握手校验）、boot-cluster.sh.template、systemd 渲染与 MemGuard
  eval_v2/  Eval v2 完整套件（L0–L4 + L0 cache_salt 修复 + 无审 62 题 + 冻结官方云基线 + v2.4.1/v2.6/v2.7 性能归档 + 单测）
  sparkdash/ sparkDash 社区对榜客户端、离线 SHA256 验真与对比工具 + v2.6/v2.7 参考摘要 + 单测
  gate/     legacy 六步质量门与 eqgate_v2（口径不可变，继续保留兼容）
  pilot/    AI 驱动 10 阶段状态机（AI-RUNBOOK.md 配套）
releases/   不可变 strict 收据链（顶层保留 v2.7.0 与 v2.6.0，v2.3.0 及更早在 archive/）+ CURRENT.json
docs/       全套中文手册（00..90，含 45 权重差量下载指南与 85 上游雷达）
```
