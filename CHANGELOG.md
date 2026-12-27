# Changelog

本文件记录面向复刻者/运维者可感知的变更。格式：Keep-a-Changelog 变体，中文为主。

## Unreleased

（空）

## v2.7.0 — 2026-12-27

**Hyperflare v2.7.0 TP4 全栈推进 + `94820e10` 多机加密握手 + `#1233/#1503` 满容盘缓根治 `#1232` + MOSS-AI 接棒无审核定版（tier C 升级）**：三仓同步至 `runtime@4264e26a`（+ `#1503/#1233/#1292/#1504/#1203`，生产代码 0 行魔改，`#1203` 零补丁，仅留 `patches/v2.7/` 2 处邻接并集参考）、`flashinfer@94cd1e3c`（+ `#745` SM121 分层 MXFP4 DSA 索引器、`#746`、`#794` 必带救火 PR 修复 `#784` Vision AOT `SymInt` 导出崩溃）与 `recipes@47494bda`（+ `#743` RoCE ABI-15 融合 mHC、`#756` 共享 decode `wq_b/wo_a` 省 `371.25 MiB/卡`）；可选无审核权重由 **MOSS-AI** 接棒退役的 MoonMath（三模式 `DEPLOY_MODE=official | moss | both`），48 片差量重建公网总计仅拉 **`9.170 GB`**；四机 `2G` 盘缓满容 `7.60×` 换血 / `5,291` 条淘汰压测全绿根治 `#1232`；单卡常驻显存降 `-0.86 GiB`，MOSS 冷启 GPU KV 达 **`5.02M`**；Eval v2 与 sparkDash 全档 Prefill 与主要 Decode 吞吐再创新高，并明确警示锁死 **`7.0.0-1019-nvidia-64k`** 内核、严禁误升 `7.0.0-1024/1025`。

### Added
- **多机强制加密握手（`94820e10`）与 G5 护栏**：`site/site.env.example`、`tools/lib/site.{sh,py}`、`tools/export/build-hyperflare-runtime.sh`、`tools/boot/{hyperflare_ctl.py,render-systemd-units.sh,boot-cluster.sh.template}` 全线接入 `--rendezvous-token-file`（默认 `$V2_ROOT/config/rendezvous.key`），启动前自动校验四机常规非软链、`0600` 权限、`>= 32 B` 且 SHA256 一致（`--stage-only` 预分发阶段不传入）。
- **MOSS-AI 无审核接棒与 9.170 GB 差量重建范例**：`DEPLOY_MODE` 升级为 `official | moss | both`，锁定 `MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored@12b18ae3`；`docs/45-weight-delta-download.md` 纳入 MOSS 48 片实测（22 片软链 + 23 骨干差异片 `170.55 GB` 仅拉 `1.237 GB` + 3 片精调 MTP 全片 `7.933 GB` = **`9.170 GB`** 公网总下载，48/48 SHA256 全绿）。
- **`patches/v2.7/` 与严格收据（`releases/2026-12-27-v2.7-hyperflare-tp4/`）**：留存 `#1233` 叠在 `#1503` 之上的 `selene/src/composite.rs` 零业务改动并集 diff；严格收据附 4 份脱敏证据（`eval-v2-l0-l4.json`、`sparkdash-v27-official.json`、`prefix-overflow-stress-2g.json`、`phase2-moss-reboot.json`）。
- **v2.7.0 评测基线与修复**：新增脱敏 `tools/eval_v2/perf_baselines/v2.7-official.json` 与 `tools/sparkdash/baselines/v2.7-official/SUMMARY.md`；同步 `tools/eval_v2/suites/smoke.py` L0 `cache_trial()` 独占 `cache_salt` 修复（防止冷启重载盘缓导致 `prefix-cold cached=1` 假阳性）及 `probe_node.py` / `guard.py` 的 `prefixDiskLimit` 句柄校验，扩展至 21 项离线单元测试全绿。
- **高危平台红线与 v2.7 排障（`docs/20` & `docs/70 §70.11`）**：醒目警示锁死 `7.0.0-1019-nvidia-64k` + `580.178.04` + CX7 `28.50.1002`，**严禁 `apt upgrade` 升至 `7.0.0-1024`（无征兆硬重启/Xid 13）或 `7.0.0-1025`（内存损坏）**；补入 `flashinfer#784/#794`、`#1232/#1233/#1503`、`#1287/#1292/#1504`、加密握手与 L0 `cache_salt` 排障；在 `docs/50 §50.4.1` 补充 `16GiB + 0` 实测 `14.25M` KV 档位。

### Changed
- **性能与显存/KV 跃升（较 `v2.6.0`）**：
  - **显存与 GPU KV**：单卡常驻 `103.80 → 102.94 GiB`（**`-0.86 GiB/卡`**）；Official 7.5d 久跑 **`3.82M`**（vs v2.6 Phase 1 `+27.47%`），MOSS 四机冷启（`3→2→1→0`）达 **`5,024,384`（`5.02M`）**（较重启前 **`+38.56%`**，`hostKvPages = 0`）；
  - **Prefill 全档提速**：Eval v2 `8K/32K/128K` = **`11,830.0 / 14,569.3 / 14,664.3` tok/s**（较 `v2.6.0` **`+3.57% / +5.17% / +5.14%`**）；sparkDash `16K–256K` = **`15,012 / 15,290 / 15,799 / 15,940 / 15,862` tok/s**（较 `v2.6.0` **`+6.13% ~ +8.92%`**）；
  - **Decode & 混压**：`project-8k` C1/C4/C16/C32 = **`109.0 / 216.0 / 415.8 / 620.3` tok/s**（**`+5.17% / +4.85% / +1.47% / +1.78%`**）；`local-prose` 全档 **`+1.27% ~ +4.30%`**；`local-code` C4/C16/C32 **`+1.01% / +4.11% / +0.21%`**（C1 `116.1` `-3.15%` 属随机接受率波动）；`mixed20` **`39.09 s`**（**`-4.12%`**）；MOSS C1 几何均速 **`79.04 tok/s`**（较 v2.6 MOSS **`+4.71%`**）；
  - **质量与满容压测**：Eval v2 L0 **PASS (`0`)**、L1 合并双 PASS（`qeval 141/150` 超 `v2.6.0`、`gsm8k 967/1000`）、L2 `32K–600K` **`12/12`**、sparkDash Default-6 **`97.4%`**（**`+0.6 pp`**）、MOSS 无审 **`9/9 PASS`（0 截断）**；2G 盘缓满容压测 `7.60×` 换血 / `5,291` 条淘汰 **PASS（0 错）**；原生 L3 裁决诚实保留并附注 32K 热首字客户端 LAN `38.57 ms` vs 服务端 `7.09–11.73 ms` / node1 回环 `11.12 ms` RCA 实证。
- **两代收据保留**：`releases/2026-12-15-v2.3-warmind-duo/` 已以独立 commit 字节不动归档至 `releases/archive/`，顶层常驻 `v2.7.0` 与 `v2.6.0`。

## v2.6.0 — 2026-12-20

**Hyperflare v2.6.0 TP4 三仓主线收敛 + `#1203` 原生 BPE + 单端口 `:8100` 三模式定版（tier C 升级）**：三仓同步至 `runtime@e6ec8ebc`（+ `#1179` + `#1203` 原生 Rust `FastByteLevelBpe`，**生产代码 0 行手改**）、`flashinfer@7519e887`（纯 `main` 零补丁，`#540` SWA32 Warp-9 修复已合入、`#547` 经完整 3 轮 L3 复验正式解除隔离）与 `recipes@a0b713e2`（纯 `main` 零补丁）；导出升级至 **16K 闭环 + 80 张投机图**（135 图/秩）；运行态按 `#1147` 统一收敛至 `disk 25GiB + resident scales` 并按 `#1178` 移除退役参数；单端口 `:8100` 支持 **三选一部署模式（仅原版 `official` / 仅无审核 `moonmath` / 双权重 `both`）**，并整合 **Eval v2（L0–L4）+ sparkDash 社区对榜工具**与 **Safetensors 权重差量下载指南（~2.56 GB 重建 MoonMath 23 差异片）**。

### Added
- **Eval v2 评测与无审双轨框架（`tools/eval_v2/`）**：完整引入脱敏可复用的 `L0 smoke`、`L1 quality`（内置冻结官方 1214 云 6 件评分归档，**0 云端 API 费用**，合规剔除 GSM8K 原题文本）、`L2 agent-soak`（43 项含 600K 12 针测与 8 路隔离）、`L3 perf`（669 请求 / 74 项指标）、`L4 compare`（附冻结 `v2.4.1-official-v2` 与 `v2.6-official-pr1203` 性能快照）、`uncensored` 62 题收集与离线盲审工具 `uncensored_review.py`，以及 14 项离线单元测试。
- **sparkDash 社区对榜工具（`tools/sparkdash/`）**：引入 `sparkdash_{api,bench,report,site}.py`、v2.6 Official 参考摘要与 5 项离线单元测试（含 SHA256 篡改检测与响应正文脱敏），支持对接任意站点 sparkDash 实例。
- **单端口 `:8100` 三模式部署控制器（`tools/boot/hyperflare_ctl.py` + `DEPLOY_MODE=official|moonmath|both`）**：统一支持仅原版、仅无审核、双权重三种部署模式；内置主秩 rank 0 先排空 `90s`、`--stage-only --tensor-parallel 4` 预分发验签、`--prestaged` 启动、两阶段空闲 UMA 整理、双权重各自独占 `100G` NVMe 前缀缓存与切换后 `T=1.0` 冒烟验收。
- **Safetensors 权重差量下载与字节区间重建指南（`docs/45-weight-delta-download.md`）**：沉淀同哈希分片零下载软链复用 + Safetensors 8 字节头解析 + HTTP `Range` 字节区间拉取 + 整片回读 SHA256 验收的完整方法与 MoonMath 第 34 片实算例（25 片共享软链 + 23 差异片 `170.55 GB` 仅拉 **~2.56 GB** 有效载荷，节省 **~98.5%**）。
- **极简补丁集（`patches/v2.6/`）与严格收据（`releases/2026-12-20-v2.6-hyperflare-tp4/`）**：生产代码 0 行手改，仅附 1 行 `#[cfg(test)]` 夹具补丁（`helios frontend::` 131 passed / 0 failed）；严格收据附 `eval-v2-l0-l4.json`、`sparkdash-v26-official.json`、`dual-weight-phase2.json` 三份脱敏证据。
- **实战排障手册扩展（`docs/70-troubleshooting.md` §70.10）**：覆盖 `#1147` GPU KV 容量 vs 性能权衡、25h+ 长跑不可回收 Slab 累积与 `3→2→1→0` 四机有序重启根治（`SUnreclaim` `845 → 480.5 MiB`）、`#1178` 退役参数、CX7 `--stage-only --tensor-parallel 4` 预分发、Fail-Fast 纪律与 sparkDash 冷/热缓存预热避坑。

### Changed
- **性能与延迟全面提速**：
  - **`#1203` `FastByteLevelBpe` 原生分词**：Structured 32K `21.45 → 0.20 ms`（`106.0×`）、512K `488.76 → 0.80 ms`（`609.0×`），推动 32K / 128K 热前缀 TTFT 压至 **`17.50 ms` / `32.12 ms`**（较 `v2.4.1` **`-38.54% / -42.88%`**）；
  - **冷 Prefill 8K / 32K / 128K**：达 **`11,422.3 / 13,853.3 / 13,947.0` tok/s**（较 `v2.3.0` **`+14.55% / +11.71% / +9.43%`**）；
  - **并发 Decode（`project-8k` & `local-code`）**：`project-8k` C1/C4/C16/C32 = **`103.60 / 206.02 / 409.74 / 609.43` tok/s**（较 `v2.3.0` **`+4.07% / +3.32% / +7.24% / +5.58%`**）；`local-code` C1/C4/C16/C32 = **`119.91 / 239.93 / 483.80 / 721.17` tok/s**（`Code C4` 创历史新高并正式解锁 `flashinfer #547`）；`mixed20` **20/20 PASS (`40.76 s`)**；
  - **可选无审核 MoonMath**：无审抽检 **6/6 PASS**（`hardRefusals=0, steeringSidecar=false`），3 负载 C1 几何均速 **`78.474 tok/s`**（较 v2.5 `+3.48%`）；
  - **GPU KV 容量权衡**：`#1147` `disk 25GiB` + 80 张投机图在四机有序重启后提供 Official **`3,801,088`** / MoonMath **`3,589,888`** tokens（`hostKvPages=0`，底线 `>= 3,000,000`）。
- **质量与社区对榜验证**：Eval v2 L1 **PASS (`0`)**（`qeval 140/150` Δ `+0.00%`、`GSM8K 969/1000` Δ `-0.40%` `p=0.6291`，**0 单轮 WARN**，0 云端调用，7 项 `clamp_*` 全 `+0`）；sparkDash Official 5/5 阶段退出 `0`，Default-6 质量总分 **`96.8%`**（CI `95.8–97.6%`），Engram 行命中率 **`74.65%`**。
- **两代收据保留**：`releases/2026-12-15-v2.2-deepseek-v41-1214/` 已以独立 commit 字节不动归档至 `releases/archive/`，顶层常驻 `v2.6.0` 与 `v2.3.0`。

## v2.3.0 — 2026-12-15

**DeepSeek-V4.1-Flash-1214 WARMIND-DUO 单核双模定版（tier C 升级）**：三仓同步至 `hyperflare-inference@c9c0c364`（+6 PR）+ `flashinfer@03328b4a`（已原生合入 `#455/#456`，+2 PR）+ `hyperflare-recipes@58c86ad8`（已原生合入 `#377` `alpha_tensor`，+`#299`），编入 `jcartu/WARMIND-1214-Steering-Sidecar`（`684 KB`，显存仅增 `+0.02 GiB`）实现**单份核心同时对外提供 `:8100` 原版（`steering_scale=0.0`）与 `:8101` 纯 `asyncio` 无审反代（`steering_scale=1.0`）**；落地 64K UMA 启动前内存整理 + `vm.min_free_kbytes=262144` 根治长跑碎片衰减；单卡 GPU KV 刷新 **`10.03M tokens`**，Decode 刷新 **`project-8k C1 99.55 / C4 199.40 / C32 577.22 tok/s`**，20 路极限混合压测 `20/20 PASS`，直接清退旧双核释放 `1.26 TiB`。

### Added
- **`:8101` 纯标准库 `asyncio` 无审透明反代（`tools/boot/uncensored_proxy.py`）**：监听 `0.0.0.0:8101 → 127.0.0.1:8100`，`backlog=256`，自动注入 `core_parameters.steering_scale=1.0` 并透传 SSE 流（附 `X-Hyperflare-Steering-Scale` 响应头），实测 C32 并发突发 **`32/32 PASS in 3.52s`**（取代在 C32 下会触发队列丢包的 `ThreadingHTTPServer`），通过 `BindsTo=hyperflare-tp4.service` 与主服务联动。
- **GB10 64K UMA 碎片整理与后台回收调优脚本（`tools/system/gb10-uma-defrag.sh`）**：启动前四机自动执行 `sync + drop_caches=3 + compact_memory=1`，并支持 `--install-sysctl` 持久化 `/etc/sysctl.d/99-gb10-uma.conf`（`vm.min_free_kbytes=262144`），消除长跑高阶页碎裂导致的 `-11.6% ~ -20.5%` GPU KV 缩水与 `-0.9% ~ -9.1%` 吞吐衰退。
- **20 路极限混合暗病探针（`tools/perf/mixed_stress_probe.py`）**：45 秒单轮并发混合发射 `64K@0.0 + 128K@1.0 + 12× 思考解码 + 6× 强制 ToolChoice::Named`，实测 **`20/20 PASS in 45.32s, 0 errors`**，并固化 15 分钟精简基准方案。
- **v2.3 补丁集（`patches/v2.3/`）与严格收据（`releases/2026-12-15-v2.3-warmind-duo/receipt.json`）**：`flashinfer` 零补丁；`runtime` 3 件（`FLARE_ENGRAM_IO_DEPTH=1024`、`ToolChoice::Named`、1 行 `#884/#826` 桥接）+ `recipes` 1 件（1 行补 `#429` 漏导 `candidate_inputs`）。
- **实战排障手册扩展（`docs/70-troubleshooting.md` §70.9）**：新增 WARMIND-DUO 单核双模、跨 scale 缓存隔离验证、64K vs 4K UMA 碎裂根因分析、CPAMC/网关 `reasoning_effort="auto"` HTTP 400 避坑与 `top_logprobs` 生产建议。

### Changed
- **质量锚点全面对齐最新官方 1214 云 API（`deepseek-flash`：`qeval 71/75`、`GSM8K 483/500 = 96.6%`）**：DUO `0.0` 实测 `qeval 71/75`（97.3% 一致）、`GSM8K 481/482`（McNemar `p=0.7744/1.0000`）、`needle 600k 31.54s PASS`、`eqgate_v2 20/20 ×3`、`tool_gate PASS (0 脱轨)`；DUO `1.0` 实测 `qeval 70/75`（96.0% 一致）、`GSM8K 480/500`（`p=0.6291`）、`needle 600k 30.44s PASS`、`tool_gate 20/20 @ T=0.0 & 0.3`；跨 scale 前缀缓存严格隔离（`s=0.0` 热命中 `4,017` → `s=1.0` 跨命中 `0`）。
- **性能刷新记录**：重启态 GPU KV 达 **`10,034,176 tokens`**（线上稳态 `9,888,640 tokens`）；`project-8k` C1/C4/C16/C32 = **`99.55 / 199.40 / 382.08 / 577.22` tok/s**（C1 +5.5%、C32 达 115.3% 官方基准）；`local-code` C1/C4/C16 = **`112.36 / 234.90 / 464.66` tok/s**；冷 Prefill 8K/32K/128K = **`9,971.4 / 12,401.0 / 12,745.1` tok/s**（109.3% 官方基准；较独立核低 ~4.2% 因 L4–36 residual 注入，0/1 参吞吐零损耗）。
- **两代收据保留**：`releases/2026-12-13-v2.1-hyperflare-tp4-beta-v2/` 字节不动归档至 `releases/archive/`，顶层常驻 `v2.3.0` 与 `v2.2.0`。

## v2.2.0 — 2026-12-15

**DeepSeek-V4.1-Flash-1214 升级定版（tier C 升级）**：模型权重全面升级至 **`deepseek-ai/DeepSeek-V4.1-Flash-1214`**（`8108c1f4`），同步 `flashinfer@9c1dd0ac`（含 `#469` / `#502` 等 6 条 SM121 新提交）与 `hyperflare-recipes@07fa087d` + 11 个过审 PR，移除 `dsml.rs` 去重补丁仅保留 2 件极简 Rust 补丁（`patches/v2.2/`）；整机干净重启后 GPU KV 暴涨至 **9.90M tokens（+25.4%）**，Prefill 达 **13.3K–13.4K tok/s**，C4 回满 **196.4 / 232.7 tok/s**，C32 刷新 **568.8 tok/s（峰 578.0）**。

### Added
- **DeepSeek-V4.1-Flash-1214 完整部署配方与收据**：新增 `releases/2026-12-15-v2.2-deepseek-v41-1214/receipt.json`、`patches/v2.2/` 与 `docs/70-troubleshooting.md` §70.8（ModelScope 1.2 Gbps 国内直连 + HF SHA256 校验 + `POSIX_FADV_DONTNEED` 零 UMA 膨胀下载经验、1214 本地 snapshot 离线导出法、整机干净重启提升 KV 容量实践）。

### Changed
- **上游算子升级（`flashinfer@9c1dd0ac`）**：纳入 `#469`（SM121 dense_mla decode 对齐）与 `#502`（SM121 packed NVFP4 W4A16 小 batch CSF 调优）等 6 条 SM121 新提交，冷 Prefill 2K/8K/32K/64K/128K 达 **`7,225.9 / 10,633.0 / 13,084.3 / 13,317.9 (峰 13,423.4) / 13,308.3 (峰 13,426.3)` tok/s**；`project-8k` C1/C4/C16/C32 达 **`94.34 / 196.39 (峰 204.68) / 382.40 / 568.80 (峰 577.98)` tok/s**；`local-code` C1/C4/C8/C16 达 **`112.07 / 232.69 / 313.66 / 466.21` tok/s**；7/7 官方 GB10 性能格全员 `stable_gain: true`。
- **质量全绿（无 `dsml.rs` 补丁）**：`qeval` **71/75**（逐题一致率 **100.0% 75/75**）、`gsm8k ×2` **97.2% (486/500) / 95.8% (479/500)**（0 错）、`needle 600k` **29.37s PASS**（历史最快）、`eqgate_v2 ×3` **20/20 × 3**、`tool_gate` **20/20 × 2（0 脱轨）**。
- **单机存权与两代收据保留**：仅 node1 保留 475 GiB `1214` 原始权重（peer 节点零原始权重，可用空间 ~3.2 TiB）；`releases/2026-12-08-v2-hyperflare-tp4/` 字节不动归档至 `releases/archive/`，顶层常驻 `v2.2.0` 与 `v2.1.0`。

## v2.1.0 — 2026-12-13

**Hyperflare TP4 Beta-v2 定版（tier C 升级）**：三仓同步至 2026-12-13 最新 `main`（`hyperflare-inference@2b4676da` + `flashinfer@1d11f96b` + `hyperflare-recipes@1620b075`）+ 11 个已审过审 PR + 3 件精简 Rust 补丁（`patches/v2.1/`），新增 `dsml.rs` 工具参数去重修复、恢复 `#929` Engram 队列深度 1024、支持 Official/MoonMath 同端口同模型名双版本热切，冷 Prefill 冲破 13,000 tok/s，GPU KV 增至 7.90M tokens。

### Added
- **3 件最小化 Rust 运行时补丁（`patches/v2.1/`）**：
  - `01-engram-io-depth-and-coop.patch`：在上游 `#929` Engram reader 重写之上保留 `COOP_TASKRUN`/`wait_min=8`/`PREFETCH_DISTANCE=16` 并恢复 `FLARE_ENGRAM_IO_DEPTH=1024` 环境变量覆盖（消除 `DEPTH=128` 硬编码导致的 64K/128K Prefill 与高并发回退）。
  - `02-tool-choice-named.patch`：保留 `ToolChoice::Named` 强制工具调用修复。
  - `03-dsml-tool-args-dedup.patch`：在 `helios/src/output/dsml.rs` 中跳过空参数键并按 last-key-wins 对重复参数键去重，根治客户端报错 `invalid DeepSeek tool arguments: tool argument names must be nonempty and unique`。
- **双版本同端口热切经验与收据**：新增 Official（`gb10-tp4-202612131154`）与 MoonMath 无审核版（`gb10-tp4-202612131411`）共享 `deepseek-v4.1-flash` 与 `:8100` 端口、各自独立 100G/节点 NVMe 前缀盘缓的部署范式；新增 strict 收据 `releases/2026-12-13-v2.1-hyperflare-tp4-beta-v2/receipt.json`。
- **32c 并发甜品区与 Agent 评测指标指南**：在 `README.md` 与 `docs/70-troubleshooting.md` 补充 `C=1..32` 实测单路/总吞吐对照与日常 Agent 核心关注指标。

### Changed
- **构建脚本适配上游变化**：`tools/export/build-hyperflare-runtime.sh` 支持按 `config/recipe.env` 自动合并已验证 PR 列表，并移除 `uv sync --frozen`（适配上游 `recipes#296` / `inference#943` 删除 `uv.lock`）。
- **性能与容量提升**：冷 Prefill 8K/32K/64K/128K = **`10,187.2 / 12,583.9 / 12,807.8 (峰 13,015.4) / 12,823.5` tok/s**；`project-8k` C32 = **`547.04` tok/s**（历史新高，109.2% 官方基准）；Official 单卡 GPU KV 增至 **`7,895,040` tokens**（+493K tokens）；`needle 600k` 首次跑进 30 秒内（`29.61s`）；`gsm8k ×2` 达 **`95.6% / 95.6%`**，`qeval` **`72/75`**（Δ+1 超官方云）。注：受上游撤回 `flashinfer#312` 等因素影响，单流 `C1`（`94.92 / 110.22 tok/s`）较 `v2.0.0` 略低约 6%–7%，仍显著高于官方基准 `74.5 tok/s`（+27.4%）。
- **两代收据保留**：`releases/2026-11-08-s1-prefix-cache-disk/` 字节不动归档至 `releases/archive/`，顶层常驻 `v2.1.0` 与 `v2.0.0`。

## v2.0.0 — 2026-12-08

**Hyperflare TP4 架构升级定版（tier C 主版本升级）**：从旧 `spark-local-inference` 单仓 + `orbit` 迁移至 **三仓 Hyperflare v2 架构**（`NVIDIA/hyperflare-inference@60f01cb2` + `local-inference-lab/flashinfer@36048656` + `local-inference-lab/hyperflare-recipes@e7b4549d`），16K 闭环 `ring_rsag_allreduce` + canonical LCM 导出 + `22 GiB` 零分配 Engram + 每节点 `100G` NVMe 硬盘前缀缓存（`drain=90s`）+ 4× `systemd` user units & UMA `MemGuard`。

### Added
- **极简站点补丁集（`patches/v2/`）**：仅保留 2 件 Rust 运行时补丁——`01-engram-zero-alloc-prio-gate.patch`（零分配并行 Engram `RowCache` 探测 + Layer-1 `PriorityGate` + 自适应 `io_uring`）与 `02-tool-choice-named.patch`（修复 OpenAI API `ToolChoice::Named` 强制工具调用）。`hyperflare-recipes` 与 `flashinfer` **零补丁**。
- **构建与 16K 闭环导出工具链**：新增 `tools/export/build-hyperflare-runtime.sh`（三仓拉取/固定/打补丁/编译/`uv sync`/同步 peer）与 `tools/export/export_runner.py`（无交换机闭环 `ring_rsag_allreduce=True` + faulthandler + fence 日志），重写 `export-rank0.sh` 与 `export-join.sh`。
- **生产级 `systemd` + UMA `MemGuard` 运维栈**：新增 `tools/boot/prod_memguard.sh`（每 2s 轮询 `MemAvailable`，软阈 4GiB 触发优雅停止刷盘，硬阈 2.5GiB `SIGKILL` 防 GB10 UMA 整机锁死）与 `tools/boot/render-systemd-units.sh`（四机 `Restart=no`、`TimeoutStopSec=120`、`MemorySwapMax=0`），重写 `boot-cluster.sh.template` 支持 `start/stop/status` 与 G1–G4 护栏。
- **100G 本地 NVMe 硬盘前缀缓存 + 优雅停服刷盘**：默认开启 `--prefix-cache-disk-limit 100G --prefix-cache-memory 0 --lossless-kv-compression off --prefix-cache-drain-on-shutdown=90s`，配合 `--memory-limit=-10GiB`；单卡 GPU KV 池稳定为 `6.2 GiB`（`7,401,600` tokens，1,752 共享快照槽）。
- **工具调用质量门（`tools/gate/tool_gate.py`）**：纳入 `run-gate-v2.sh` 第 6/6 步，覆盖 20 场景 × `T=0.0/0.3`（单/并行/10 工具目录/嵌套 schema/多轮/`required`/`named`/`none`），验证严格 20/20、零脱轨。
- **上游版本雷达套件**：新增 `tools/observe/upstream_radar.py`、`tools/observe/deployed-pins.example.json` 与 `docs/85-upstream-radar.md`（纯 Python 标准库，支持 `--state` 去重与 `--exit-code-on-p0` 静默告警，附定时 Agent 提示词）。
- **首个 strict 档位版本收据**：`releases/2026-12-08-v2-hyperflare-tp4/receipt.json`（完整五段 `artifacts/quality/perf/environment/promotion`，通过 `check-release.py --require-strict`），附脱敏性能与质量证据 JSON。

### Changed
- **性能跃升（首次 7/7 官方 GB10 格全员 `stable_gain: true`）**：冷 Prefill 8K/32K/64K/128K = **`9,968.5 / 12,003.9 / 12,095.6 / 12,010.2` tok/s**（较 v1.1.0 翻倍以上）；`project-8k` Decode C1/C4/C16/C32 = **`102.24 / 197.35 / 362.96 / 538.13` tok/s**；服务冷启动 `43.4s`（权重加载 `6.2s`）。
- **质量全绿（7/7 PASS）**：`qeval` **72/75**（一致率 98.7%）、`gsm8k ×2` **95.2%/95.0%**（McNemar `p=0.3593/0.3075`，复跑 `p=1.0000`）、`needle 600k` **33.14s PASS**（`394,714` tokens 逐位一致）、`eqgate_v2 ×3` **20/20 × 3**、`tool_gate` **20/20 × 2**。
- **两代收据保留与历史补丁归档**：`releases/2026-11-08-s0-promoted/` 字节不动移入 `releases/archive/`；旧单仓补丁归档至 `patches/legacy-v1/`。
- **文档与 pilot 状态机全线对齐 v2.0.0**：更新 `README.md`、`AI-RUNBOOK.md`、`config/recipe.env`、`site/site.env.example`、`tools/lib/site.{sh,py}`、`tools/pilot/stages/06..09` 与 `docs/{00,30,40,50,60,70}`。

## v1.1.0 — 2026-11-08

S1 新特性转正：**prefix-cache-disk 多机纯磁盘前缀缓存**（argv 变更）。在 S0 argv 后追加三旗标（`--prefix-cache-memory 0` / `--prefix-cache-disk <本地NVMe>` / `--prefix-cache-disk-limit 32GiB`），runtime/包身份不变。

### Added
- **特性**：KV 逐出的前缀 checkpoint 持久落盘本地 NVMe；服务重启后同会话首请求直接从盘恢复上下文。实测 600K 上下文恢复 394,714 tokens 仅 1 秒（冷跑约 86 秒）；社区同款实证 1,048,576-token 上限内 1,044,058 tokens / 2.98 秒
- **四门微套件**（docs/60 §60.7.5）：G1 正确性（qeval 24/25 同失败集/needle 双 PASS/长对话 10/10）；G2 落盘与跨重启命中（stored_total 增长/store_failed=0/恢复 394,714 tokens 墙钟 1s）；G3 干扰（prefill 全持平；C1 +3.55% 中 code-nt +11.6% 为基线漂移非特性收益）；G4 稳定（零异常；KV −1.8% staging 代价登记）
- boot 模板：三旗标 + G4 前提护栏（io_uring=0 检查、网络 FS 拒绝）；site.env 增 PREFIX_CACHE_DIR/PREFIX_CACHE_LIMIT 可选键
- docs/50 §50.6.5：机制与约束（多机强制 memory 0/四机同参同路径/命名空间隔离/断电语义/容量算账 1.5–2×）
- 收据 releases/2026-11-08-s1-prefix-cache-disk/（四门证据 four-gates.json）

## v1.0.0 — 2026-11-08

S0 转正为 tier A 正式生产基座（用户预授权，浸泡满 24h 自动触发）。身份不变：runtime `e2ee0ea4` + 包 `gb10-tp4-202611051842`。

### Changed
- 版本状态 v1.0.0-rc → v1.0.0（tier A）：转正判据三线齐备并落收据（已归档至 `releases/archive/2026-11-08-s0-promoted/`）
  - 质量：P1-v2 = PASS（p1full-20261106T2145 门子项全过 + eqgate v2 语义门 9/9；逐字 16/18 保留为历史）
  - 性能：W11 收口——prefill 8/32/64/128K = 4679/5015/5079/4933 tok/s；C1 四格几何 86.5
  - 稳定性：soak-20261107T0817 干净跑满 24h（KV 21,277,312 全程 0% 偏差、零 rank exit）
- README 定版成果表更新为收口口径；rc 收据归档（两代保留规则）

### Added — AI 一次性部署优化（随本版一并发布）
- **pilot 编排器**（tools/pilot/）：11 阶段状态机（status/next/run/verify/report）；CONFIRM_HUMAN 确认门（exit 3）；远端长任务 setsid 防护；自建 SHA 锚策略（复刻对齐判据=质量门数字）
- **AI-RUNBOOK.md**：工具无关 agent 契约（唯一执行方式/退出码协议/排障协议/禁止事项）；CLAUDE.md/AGENTS.md 入口指针
- **部署件补齐**：import 体检、导出前置四断言、promote-pkg/preseed-cache、内核 64k 安装脚本、固件 check/刷写分离、rdma-smoke、GSM8K 自转器、SSH 跳板配置生成

## v1.0.0-rc — 2026-11-07

首版候选：把一套已冻结定版的 4×DGX Spark（GB10）DeepSeek V4.1 Flash 1017 × Flare TP4 部署沉淀为可复刻仓库。
