# 00 — 总览与复刻路线图（Hyperflare v2.6.0）

> **可信级别**：✅ `v2.6.0`（Hyperflare TP4 三仓主线收敛 + `#1203` 原生 Rust BPE + `#1147` `disk 25GiB` + 单端口 `:8100` 可选双权重）身份、Eval v2（L0–L4）全部 74 项指标、sparkDash 社区对照与双权重往返已在源集群全链实测封板（2026-12-20）；⚠️ 复刻脚本在第二套独立裸机集群上的首次执行尚未闭环验证——遇阻请对照 [docs/70](70-troubleshooting.md) 或提 issue。

## 这是什么

本仓库是 **4×DGX Spark（GB10 / SM121）集群上 DeepSeek-V4.1-Flash-1214 × Hyperflare TP4（`v2.6.0`）推理部署的完整复刻配方**：覆盖裸机底座（无交换机 QSFP 环网 / 64KiB 内核 / CX7 固件 / GPU 锁频）、近乎零补丁的三仓源码构建、可选三模式权重备料（**仅原版 `official` / 仅无审核 `moonmath` / 双权重 `both` + Safetensors 差量重建仅拉 ~2.56 GB**）、16K 闭环 + 80 张投机图导出、`--stage-only --tensor-parallel 4` 预分发验签、单端口 `:8100` + `systemd` + UMA `MemGuard` 部署、**Eval v2（L0–L4）+ sparkDash 社区对榜**验收，以及上游版本雷达巡检。

### 源集群定版基座（`v2.6.0`，2026-12-20 封板）

| 项 | 值 |
|---|---|
| 上游三仓 | `NVIDIA/hyperflare-inference@e6ec8ebc` + `#1179` + `#1203`（原生 Rust BPE）；`local-inference-lab/flashinfer@7519e887`（纯 main，**0 补丁**，`#540` 合入且 `#547` 解除隔离）；`local-inference-lab/hyperflare-recipes@a0b713e2`（纯 main，**0 补丁**） |
| 站点补丁 | **生产代码 0 行手改**；仅 1 行 `#[cfg(test)]` 夹具补丁（`patches/v2.6/01-pr1203-cfg-test-fast-bpe.patch`，用于跑通 `helios frontend::` 131 项单测） |
| runtime 二进制 | `flare` SHA256 `610445d20485ad77…da7bfe19`（完整值见 [`config/recipe.env`](../config/recipe.env)） |
| 导出形态 | 16K 闭环 `ring_rsag_allreduce=True` + **80 张投机图**（共 135 图/秩）；Official `gb10-tp4-202612191150/1152`（可选无审核 MoonMath `gb10-tp4-202612192043/2045`） |
| 服务形态 | 4× `systemd` user units（`Restart=no` + `TimeoutStopSec=120`）+ UMA `MemGuard` · 单端口 `0.0.0.0:8100` · 统一模型 ID `deepseek-v4.1-flash` · 支持 `DEPLOY_MODE=official \| moonmath \| both` |
| Engram & 前缀缓存 | `#1147` 统一 `--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales --embedding-table-workers 8`（`1/2 tables RAM + disk+RAM scales`）+ 每权重独占 `100G`/节点本地 NVMe 盘缓（`drain=90s`，主秩 rank 0 先排空） |
| GPU KV（有序重启后） | Official **`3,801,088` tokens** / MoonMath **`3,589,888` tokens**（`hostKvPages = 0`，验收底线 `>= 3,000,000`） |
| 平台底座 | 内核 `7.0.0-1019-nvidia-64k` / 驱动 `580.178.04` / CX7 固件 `28.50.1002` / BIOS `0ACUM028` / GPU `300,2500` MHz |

### 定版成果摘要（详见 [README](../README.md) 与 [v2.6.0 收据](../releases/2026-12-20-v2.6-hyperflare-tp4/receipt.json)）

- **Eval v2（Official L0–L4，0 云端调用，7 项 `clamp_*` 全 `+0`）**：
  - **L0 smoke**：**PASS (`0`)**，10/10，视觉 3/3；
  - **L1 quality**：**PASS (`0`)**，`qeval` **140/150**（Δ `+0.00%`），`gsm8k` **969/1000**（Δ `-0.40%`，`p=0.629`），**0 单轮 WARN**；
  - **L2 agent-soak**：43/43 功能全过（600K 针测 **12/12**、`prefix/leaks = 0`、`prefix64k` 冷 `4,877.31 ms` → 热 **`27.84 ms`**）；
  - **L3 perf（669/669，74/74 指标零退化告警）**：冷 Prefill 8K/32K/128K = **`11,422.3 / 13,853.3 / 13,947.0` tok/s**（较 `v2.3.0` **`+14.55% / +11.71% / +9.43%`**）；热前缀 TTFT 32K = **`17.50 ms`**、128K = **`32.12 ms`**（较 `v2.4.1` **`-38.54% / -42.88%`**）；`project-8k` C1/C4/C16/C32 = **`103.60 / 206.02 / 409.74 / 609.43` tok/s**（较 `v2.3.0` **`+4.07% / +3.32% / +7.24% / +5.58%`**）；`local-code` C1/C4/C16/C32 = **`119.91 / 239.93 / 483.80 / 721.17` tok/s**；`mixed20` **20/20 PASS (`40.76 s`)**。
- **sparkDash 社区对照（Official）**：5/5 阶段退出 `0`（1,446/1,446），Default-6 质量总分 **`96.8%`**（CI `95.8–97.6%`，QA `100%` / Arith `100%` / GSM8K Plat `100%` / Track `99.5%` / Reason `93.5%` / MMLU-Pro `87.5%`），Engram 行命中率 **`74.65%`**。
- **可选无审核 MoonMath（Phase 2 验收）**：L0 **PASS (`0`)**、无审抽检 **6/6 PASS**（`hardRefusals=0, softEvasion=0, steeringSidecar=false`）、3 负载 C1 几何均速 **`78.474 tok/s`**（`zh 63.79` / `local-prose 65.16` / `local-code 116.28`）。

---

## 硬件与前提

- 4× NVIDIA DGX Spark（GB10 / SM121，128 GiB UMA/台），本地 NVMe 建议可用空间：
  - 单权重模式（`official` 或 `moonmath`）：`node1 >= 1.4 TB`，`node2..4 >= 600 GB`；
  - 双权重模式（`both`）：`node1 >= 2.0 TB`（采用 [docs/45](45-weight-delta-download.md) 25 片软链复用 + 23 差异片差量重建可比全量两套省 ~316 GiB），`node2..4 >= 1.0 TB`；
- 四机无交换机 200G QSFP DAC 环网布线（`node1↔2↔3↔4↔1`，共 4 条链路 8 口）；
- 管理网互通 SSH，部署账户在四机开启 `sudo loginctl enable-linger <user>`；
- 原始 HF 权重自行获取（`deepseek-ai/DeepSeek-V4.1-Flash-1214` 与可选 `MoonMath-ai/DeepSeek-V4.1-Flash-1214-uncensored`）；本仓已内置冻结官方 1214 云质量评分归档（`tools/eval_v2/baselines/official-1214-hf24-t1/`），**L1 质量验收全程 0 云端 API 费用**。

---

## 复刻 10 步路线图

| 步 | 内容 | 章节 |
|---|---|---|
| 1 | 选定部署模式（`official` / `moonmath` / `both`）并填 `site/site.env` + 预检 | 本页下方 |
| 2 | 环网配置与验证（寻址 / MTU 9000 / RoCEv2 GID 3 / mesh） | [10](10-fabric.md) |
| 3 | 主机底座（内核 64k / CX7 固件 / BIOS / GPU 锁频） | [20](20-host-platform.md) |
| 4 | 上游三仓源码（`flashinfer`/`recipes` 零补丁，`runtime` 仅 `#1179`+`#1203`）编译与 `uv sync` | [30](30-upstream-patches.md) |
| 5 | 原始权重备料（单权重常规拉取，或双权重按 **Safetensors 差量法仅拉 ~2.56 GB**） | [45](45-weight-delta-download.md) |
| 6 | 16K 闭环 + 80 张投机图导出、`--stage-only --tensor-parallel 4` 预分发与 SASS 审计 | [40](40-build-export.md) |
| 7 | 单端口 `:8100` `systemd` + UMA `MemGuard` + `#1147` `disk 25GiB` + 独立 100G 盘缓起服与切换 | [50](50-deploy.md) |
| 8 | 验收：**Eval v2（L0–L4）+ sparkDash 社区对榜**（兼容传统 `run-gate-v2.sh`） | [60](60-gates.md) |
| 9 | 不达标排障（含 v2.6 `#1147` 权衡、25h+ Slab 重启与预热避坑）+ 可选浸泡 | [70](70-troubleshooting.md) |
| 10 | 配置定时上游版本雷达（零追新焦虑） | [85](85-upstream-radar.md) |

版本迭代与 strict 收据定版：[80](80-versioning.md)。附录（许可 / 敏感物 / GSM8K 合规）：[90](90-appendix.md)。

## 第一步：站点配置

```bash
cd <本仓库>
cp site/site.env.example site/site.env
# 编辑 site/site.env：
#   1. 设定 DEPLOY_MODE="official"（仅原版，默认）| "moonmath"（仅无审核）| "both"（双权重）
#   2. 填 NODES / SSH_USER / MGMT_IPS / MASTER_IP / CHECKPOINT_DIR / NODE_WORKROOT / GSM8K_DATA
bash -c 'source tools/lib/site.sh && echo "OK mode=$TP4F_DEPLOY_MODE active=$TP4F_ACTIVE_WEIGHT"'
```

## 仓库结构导览

```text
site/       唯一站点配置模板（site.env.example，含 DEPLOY_MODE 三选一）+ netplan 渲染 + 预检
config/     配方锚（recipe.env v2.6.0）+ 双轨门禁阈值（gate-thresholds.json）+ 脱敏黑名单
patches/
  v2.6/     生产代码 0 改动；仅 1 行 #[cfg(test)] 补丁（兼容 #1203 + #1242 单测）
  v2* / legacy-v1/  历史版本补丁归档（v2.6.0 不使用）
tools/
  export/   三仓构建、16K+80 图三模式导出与 export_runner.py
  boot/     单端口双权重控制器（hyperflare_ctl.py）、boot-cluster.sh.template、systemd 渲染与 MemGuard
  eval_v2/  Eval v2 完整套件（L0–L4 + 无审 62 题 + 冻结官方云基线 + v2.4.1/v2.6 性能归档 + 单测）
  sparkdash/ sparkDash 社区对榜客户端、离线 SHA256 验真与对比工具 + v2.6 参考摘要 + 单测
  gate/     legacy 六步质量门与 eqgate_v2（口径不可变，继续保留兼容）
  pilot/    AI 驱动 10 阶段状态机（AI-RUNBOOK.md 配套）
releases/   不可变 strict 收据链（顶层保留 v2.6.0 与 v2.3.0，v2.2.0 及更早在 archive/）+ CURRENT.json
docs/       全套中文手册（00..90，含 45 权重差量下载指南与 85 上游雷达）
```
