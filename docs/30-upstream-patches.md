# 30 — 上游三仓源码与极简补丁线（v2.7.0）

> **可信级别**：✅ 源集群 2026-12-27 `v2.7.0` 官方验收 + 2G 盘缓满容压测 + Phase 2 MOSS 双权重转正与冷启全链实测通过（四机一致二进制 SHA256 `7913f521…911d802`，`selene` `848+4 PASS` / `flare-cli distribution` `68 PASS` / `helios` `1,351 PASS` / `#1203 fast_bpe` `105×–477×`，生产代码 0 行站点魔改）。

`v2.7.0` 延续**生产代码 0 行站点魔改**原则：三仓均锁定 2026-12-27 最新审定 `main` 提交，并按经实测验证的精准 PR 栈向前抢跑；`v2.6.0` 的 1 行 `#[cfg(test)]` 补丁随 `#1203` 上游干净 rebase 正式退役，仅在 `patches/v2.7/` 留存 `#1233` 叠在 `#1503` 之上的 2 处邻接并集参考 diff（零业务逻辑改动）。

## 30.1 上游三仓身份锚（`config/recipe.env`）

| 仓库 | 基准 `main` + 抢跑 PR（`v2.7.0`） | 审定合并 HEAD | 关键上游红利与避坑说明 |
|---|---|---|---|
| `NVIDIA/hyperflare-inference` | `4264e26a59b5`<br>+ `#1503` (`d848e7dc`)<br>+ `#1233` (`dd297c33`)<br>+ `#1292` (`e57a9814`)<br>+ `#1504` (`366ecc27`)<br>+ `#1203` (`85476161`) | `9e4db4ff13b0` | • 主线已含 `94820e10`（多机强制加密握手 `--rendezvous-token-file`）与 `#1482`（GPU 零拷贝前缀分叉）<br>• **`#1503` + `#1233`**：消除 `O(N^2)` 溢出停顿并将盘缓淘汰/过期/退役 unlink 限流至 `shard::BACKLOG / 2 = 32`，**彻底根治 `#1232` 满容炸服**<br>• **`#1292` + `#1504`**：GB10 UMA 强制墙钟超时、上浮 peer/HCA 错并先轮询队列再判截止（修复 `#1287`）<br>• **`#1203`**：上游干净 rebase，**0 补丁**原生 Rust `FastByteLevelBpe` |
| `local-inference-lab/flashinfer` | `94cd1e3c7668`<br>+ `#745` (`bd1216ba`)<br>+ `#746` (`6a715220`)<br>+ **`#794` (`6697ea12`, 必带)** | `e0ef8e4d9534` | • **`#745`**：SM121 分层 MXFP4 DSA 索引器（四秩 SASS 实测 `50` 符号命中 `95` 图，推动 Prefill 全档再涨 `+3.6% ~ +8.9%`）<br>• **`#746`**：波均衡 H24 Prefill Split-KV（**注记**：面向 TP3 24-head，**TP4 64/16-head 下实测 `0` 符号 / `0` 图**）<br>• **🚨 `#794`（必带救火 PR）**：基准 `94cd1e3c` 含 `#784`，导致 Vision AOT 导出在 `varlen_attention_out` 报 `TypeError: plan handle must be an integer, got SymInt` 崩溃；合入 `#794` 后 `test_varlen_contracts.py` `42/42 PASS` 且导出一次通过 |
| `local-inference-lab/hyperflare-recipes` | `47494bda96d2`<br>+ `#743` (`1fb68c6e`)<br>+ `#756` (`aa073bbe`) | `e66db3c1e6e9` | • **`#743`**：恢复 RoCE ABI-15 融合 mHC post-Y norm（`47` 图，单图最大 `82` 节点）与 scoped `ScratchArena` MoE `reserve_sms`<br>• **`#756`**：TP4 共享 decode `wq_b/wo_a` 视图，**实省 `371.25 MiB/GPU`**（总常驻 `103.80 → 102.94 GiB`，`-0.86 GiB/卡`） |

## 30.2 `patches/v2.7/` 合并参考说明（零业务改动）

详见 [`patches/v2.7/README.md`](../patches/v2.7/README.md)：
- **`patches/v2.7/01-selene-composite-pr1233-on-pr1503.patch`**：在 `runtime@4264e26a` 上依次合入 `#1503` 与 `#1233` 时，仅 `selene/src/composite.rs` 的 2 处邻接上下文发生 git 文本冲突（`thinning` 与 `expiring` 字段邻接；`has_held_spills()` 与 `maintenance_saturated()` 条件邻接）。本文件提供严格零业务逻辑改动的并集合并 diff，`build-hyperflare-runtime.sh` 遇到该冲突时会自动套用并通过全量单测：
  - `selene`：**`848 + 4 PASS`**（含双秩 TCP `Sharded` 多波淘汰/过期回归）
  - `flare-cli distribution`：**`68 PASS`**
  - `helios`：**`1,351 PASS`**
  - `#1203 fast_bpe`：GB10 实机 bit-exact **`105×–477×`**
- **退役条件**：待上游正式合并 `#1503` 与 `#1233` 后直接删除该参考 diff；待 `flashinfer main` 合并 `#794` 后取消抢跑 `#794`。

## 30.3 一键三仓拉取、合入 PR 栈与构建

停服状态下（确保四机 `MemAvailable >= 30 GiB`）在 `node1` 执行：

```bash
source tools/lib/site.sh
bash tools/export/build-hyperflare-runtime.sh
```

脚本自动完成：
1. 克隆三仓并 `checkout --detach` 至 `config/recipe.env` 锚定的 `v2.7.0` 提交，逐仓校验并抢跑固定 PR 提交（自动处理 `runtime` `#1233` on `#1503` 2 处邻接并集）；
2. 运行 `selene` 与 `helios frontend::` 单测（可用 `--skip-tests` 跳过），以 `cargo build --release --locked --jobs 2 -p flare-cli` 编译 `flare`（约 2–3 分钟），落盘至 `$TP4F_V2_ROOT/bin/flare`；
3. 在 `$TP4F_V2_ROOT/src/recipes` 执行 `uv sync`，再以 `uv pip install --no-build-isolation --no-deps -e "$V2/src/flashinfer"` 将带 `#745/#746/#794` 的本地 `flashinfer` 装入导出环境；
4. 若尚未存在 `$TP4F_RENDEZVOUS_TOKEN_FILE`（默认 `$V2/config/rendezvous.key`），自动以 `umask 077` 生成 `65 B` hex 的 `0600` 常规非软链密钥文件；
5. 通过 QSFP 同步 `bin/flare`、`config/`（含 `0600` 密钥）、`src/recipes/` 与 `src/flashinfer/` 到 `node2..node4`。

> **对齐原则**：复刻集群自建 `flare` 的 SHA256 受工具链路径影响，不要求与源集群 `7913f521…` 逐字节相等，只需四节点内部逐字节一致并通过 [docs/60](60-gates.md) Eval v2 验收。

## 30.4 上游前进与升级代价矩阵

| 改动落在哪里 | 升级代价 | 是否重导出核心 |
|---|---|---|
| 仅 `hyperflare-inference` 的 `helios/`、`flare-cli/`、`selene/`（核心格式未变） | 重编 `flare`（~2 分钟）+ 同步四机 + 停服重载 | **不需要**（tier B） |
| `flashinfer/` 或 `hyperflare-recipes/`（如 `#745`/`#743`/`#756` 影响打包进核心的 cubin 或图布局） | 重导出 16K + 80 图核心（热 `b12x` 缓存约 25–34 分钟）+ 预分发验签 + SASS 审计 | **必须重导出**（tier C） |
| `hyperflare-inference` 的 `ignition/` 或核心序列化格式变更 | 重编 `flare` + 重导出核心 | **两者皆需**（tier C） |

**上游避坑红线**（来自源集群实测）：
- 若自选更新 `flashinfer main` 且包含 `#784` 但尚未合入 `#794`，导出 Vision 模块必定崩溃——务必确认包含 **`#794`**（见 [docs/70 §70.11.2](70-troubleshooting.md)）；
- 每次升级 `flashinfer` / `recipes` 导出新核心后，务必对四秩导出产物执行双读 cubin SASS 审计（核验 `#540` SWA32 Warp-9 分流、`#459/#743` mHC、`#969` PDL 边、`#745` DSA 索引器），不可跳过。

---

下一章：[docs/40 — 16K 闭环 + 80 张投机图核心导出与 SASS 审计](40-build-export.md)（双权重差量备料见 [docs/45](45-weight-delta-download.md)）。
