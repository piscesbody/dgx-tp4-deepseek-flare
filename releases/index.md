# releases/ 索引

| 版本 | 定版 | 状态 | 收据 | 摘要 |
|---|---|---|---|---|
| **v2.7.0** | 2026-12-27 | FROZEN (tier C) | [2026-12-27-v2.7-hyperflare-tp4](2026-12-27-v2.7-hyperflare-tp4/receipt.json) | **三仓升级 + `#1233/#1503` 满容压测根治 `#1232` + `94820e10` 加密握手 + MOSS-AI 接棒**：`flashinfer#745/#794`、`recipes#743/#756`（`-0.86 GiB/卡`）、冷启 **`5.02M` KV**；Eval v2 Prefill `14.66K`（`+5.14%`）、sparkDash Prefill `15.94K`（`+6.86%`）& **`97.4%`**，`project-8k C32 620.3`、`mixed20 39.09s`；MOSS `9.170 GB` 差量重建、9/9 无审、C1 `79.04`；锁死 `7.0.0-1019` 内核 |
| v2.6.0 | 2026-12-20 | SUPERSEDED (tier C) | [2026-12-20-v2.6-hyperflare-tp4](2026-12-20-v2.6-hyperflare-tp4/receipt.json) | **三仓主线收敛 + `#1203` 原生 BPE + 单端口 `:8100` 三模式**：`flashinfer`/`recipes` 零补丁，`#547` 解禁，`#1147` `disk 25GiB`，80 张投机图；Eval v2 L0–L4 全绿（32K/128K 热首字 `17.50/32.12 ms`，Prefill `13.9K`，`C32 609.4`，sparkDash `96.8%`），MoonMath 6/6 & C1 `78.474`；纳入 Safetensors 差量下载法（~2.56 GB） |
| v2.3.0 | 2026-12-15 | 已归档 archive/ | [2026-12-15-v2.3-warmind-duo (archive)](archive/2026-12-15-v2.3-warmind-duo/receipt.json) | **WARMIND-DUO 单核双模**：`:8100` 原版 `0.0` + `:8101` 无审 `1.0` 异步反代、跨 scale 缓存隔离、UMA 防碎片与 `vm.min_free_kbytes=262144`；GPU KV `10.03M`、`C32 577.2`、20 路暗病压测 `20/20` |
| v2.2.0 | 2026-12-15 | 已归档 archive/ | [2026-12-15-v2.2-deepseek-v41-1214 (archive)](archive/2026-12-15-v2.2-deepseek-v41-1214/receipt.json) | **DeepSeek-V4.1-Flash-1214** 独立核心 + `flashinfer@9c1dd0ac`（`#469/#502`）+ 整机重启 9.90M GPU KV；Prefill 13.3K（峰 13.4K）、C4 196.4 / C32 568.8、gsm8k 97.2% |
| v2.1.0 | 2026-12-13 | 已归档 archive/ | [2026-12-13-v2.1-hyperflare-tp4-beta-v2 (archive)](archive/2026-12-13-v2.1-hyperflare-tp4-beta-v2/receipt.json) | 1017 Beta-v2：三仓 2026-12-13 + 11 过审 PR + `dsml.rs` 去重 + `#929` Engram depth=1024 + 双版本热切；Prefill 12.8K–13.0K、C32 547.04、KV 7.90M |
| v2.0.0 | 2026-12-08 | 已归档 archive/ | [2026-12-08-v2-hyperflare-tp4 (archive)](archive/2026-12-08-v2-hyperflare-tp4/receipt.json) | Hyperflare TP4 架构升级：三仓同步 + 16K 闭环 + 22GiB 零分配 Engram + 100G NVMe 前缀缓存 + systemd/MemGuard |
| v1.1.0 | 2026-11-08 | 已归档 archive/ | [2026-11-08-s1-prefix-cache-disk (archive)](archive/2026-11-08-s1-prefix-cache-disk/receipt.json) | 旧架构 S0 + prefix-cache-disk（32GiB）：重启 600K 上下文 1s 恢复；四门收口 |
| v1.0.0 | 2026-11-08 | 已归档 archive/ | [2026-11-08-s0-promoted (archive)](archive/2026-11-08-s0-promoted/receipt.json) | 旧架构 S0 定版：三线齐备（质量 P1-v2 / 性能 W11 / 稳定 soak 24h） |
| v1.0.0-rc | 2026-11-07 | 已归档 archive/ | [2026-11-06-base-e2ee0ea4 (archive)](archive/2026-11-06-base-e2ee0ea4/receipt.json) | 首版 rc：冻结基座配方+量具+手册 |

规则（详见 [docs/80](../docs/80-versioning.md)）：收据不可变；常驻最近两代（当前为 `v2.7.0` 与 `v2.6.0`）；更早移入 `archive/`；`CURRENT.json` 是唯一指针。
