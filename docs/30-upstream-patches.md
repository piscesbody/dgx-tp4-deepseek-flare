# 30 — 上游三仓源码与站点补丁线（v2.0.0）

> **可信级别**：✅ 源集群 2026-12-08 `upstream-20261208-v2` 生产升级窗口全链实测通过（四机一致二进制 SHA256 `80facb6a…f09406`，7/7 质量门 + 7/7 官方性能格 `stable_gain`）。

`v2.0.0` 告别了旧 `v1.x` 的单仓 `spark-local-inference` 形态（旧 `host64`、`site-cx7`、`export-econ` 补丁均已退役并归档至 `patches/legacy-v1/`），切换至 **Hyperflare 三仓架构**：

1. **`NVIDIA/hyperflare-inference`**（Rust 运行时 `flare` / `helios` / `selene` / `ignition`）
2. **`local-inference-lab/flashinfer`**（SM120/SM121 `b12x` CUDA/CuTe 内核：MLA prefill、NVFP4 decode、DSA、RoCE ring collectives）
3. **`local-inference-lab/hyperflare-recipes`**（模型准备与 canonical LCM MXFP4 导出编排）

## 30.1 上游三仓身份锚（`config/recipe.env`）

| 仓库 | 固定 SHA（`v2.0.0`） | 关键上游红利 | 本地补丁数 |
|---|---|---|---|
| `NVIDIA/hyperflare-inference` | `60f01cb276c7ddaba8087793cd1f1c4dd4b84e6a` | `#851` chained prefill tail、`#849` 1D pool compaction、`#772` page-cache release、`#726` zero-copy overlapped startup、`#844` multi-host watchdog、`#715` packed prefill | **2 件**（`patches/v2/`） |
| `local-inference-lab/flashinfer` | `36048656e1ba94e32ddc4fb8c7d52a1a678da2e2` | `#175` DeepSeek-V4.1 SM120 register-recycled MLA prefill、`#246` `nvfp4_decode_tc` inline CSF scale decode、`#272` SM120 decode + DSA MultiQuery、`#258` `PipelineTmaAsync` `sync_warp`、`#259` 64-bit MLA split offset、`#261` RoCE spin-barrier `min_compute_sms` | **0 件** |
| `local-inference-lab/hyperflare-recipes` | `e7b4549d50f5659943984bfd8c52559b7cdeb907` | `#218` canonical LCM MXFP4 布局 + TP4 cross-TP Engram 共享；`CoreStorage.transient(allow_pinned=True)` 已原生合入 | **0 件** |

## 30.2 仅保留的 2 件站点 Rust 补丁（`patches/v2/`）

相比 `v1.x` 需要维护 6 件跨仓补丁，`v2.0.0` 只需对 `NVIDIA/hyperflare-inference` 应用 **2 件清晰隔离的 Rust 补丁**（SHA256 见 `patches/v2/README.md`）：

### 补丁 1：`patches/v2/01-engram-zero-alloc-prio-gate.patch`
- **触及文件**：`helios/src/engram.rs`、`helios/src/engram/cache.rs`、`helios/src/engram/reader.rs`、`helios/src/server/inference.rs`
- **核心优化**：
  - 消除热路径 `RowCache` 探测时的堆分配（zero-alloc 并行探测）；
  - 引入 Layer-1 `PriorityGate` 优先门控，避免后台预热请求阻塞关键首层 decode 读盘；
  - 支持通过环境变量 `FLARE_ENGRAM_IO_DEPTH=1024`、`FLARE_ENGRAM_IO_WAIT_MIN=8`、`FLARE_ENGRAM_IO_COOP=1`、`FLARE_ENGRAM_PRIORITY_GATE=1`、`FLARE_ENGRAM_WARM_BATCH=2048`、`FLARE_ENGRAM_WARM_LANES=1` 精细调优 `io_uring` 并发深度与预热 lane。

### 补丁 2：`patches/v2/02-tool-choice-named.patch`
- **触及文件**：`helios/src/server/request.rs`
- **核心修复**：
  - 修复 OpenAI 兼容 API 中 `tool_choice: {"type": "function", "function": {"name": "..."}}`（`ToolChoice::Named`）的请求解析与强制路由，确保 `tools/gate/tool_gate.py` 中 `mode_named` 场景严格 100% 通过。

## 30.3 一键三仓拉取、打补丁与构建

停服状态下（确保 `MemAvailable >= 30 GiB`）在 node1 执行：

```bash
source tools/lib/site.sh
bash tools/export/build-hyperflare-runtime.sh
```

脚本自动完成四步：
1. 将三仓克隆并 `checkout --detach` 至 `config/recipe.env` 固定的 `v2.0.0` SHA；
2. 幂等校验并应用 `patches/v2/01-*.patch` 与 `02-*.patch`；
3. 以 `cargo build --release --locked --jobs 2 -p flare-cli` 编译 `flare`（约 2 分钟），落盘至 `$TP4F_V2_ROOT/bin/flare`；
4. 在 `$TP4F_V2_ROOT/src/recipes` 执行 `uv sync` 并自动同步二进制与导出环境到 `node2..node4`。

> **对齐原则**：复刻集群自建二进制的 SHA256 受工具链/路径影响，不要求与源集群参考锚 `80facb6a…f09406` 逐字节相等，只需四节点内部一致并通过 [docs/60](60-gates.md) 全套质量门。

## 30.4 上游前进时的升级代价判断与 Rebase 规则

建议接入 [docs/85 — 上游版本雷达](85-upstream-radar.md) 自动监控三仓更新。当决定升级上游时，按改动范围严格区分升级代价：

| 改动落在哪里 | 升级代价 | 是否重导出核心 |
|---|---|---|
| 仅 `hyperflare-inference` 的 `helios/`、`flare-cli/`、`selene/`（核心格式未变） | 重编 `flare` 二进制（~2 分钟）+ 同步四机 + 重启 | **不需要**（tier B） |
| `flashinfer/` 或 `hyperflare-recipes/`（含打包进核心的 CUDA/CuTe cubin 或权重布局） | 重导出 16K 核心（~24 分钟） | **必须重导出**（tier C） |
| `hyperflare-inference` 的 `ignition/` 或 `core/` 格式变更 | 重编 `flare` + 重导出 16K 核心 | **两者皆需**（tier C） |

Rebase 本地两件补丁时：
- 先检查 `git log <old>..HEAD -- helios/src/server/request.rs` 确认 `ToolChoice::Named` 是否已被上游原生合入；若已合入则直接退役 `02-*.patch`；
- 对 `01-*.patch` 若遇到 `engram.rs` / `reader.rs` 上下文冲突，手工解决后必须复跑 `eqgate_v2`、Engram 命中率与 `tool_gate.py`。

---

下一章：[docs/40 — 构建与 16K 闭环核心导出](40-build-export.md)。
