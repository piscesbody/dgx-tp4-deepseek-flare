# 30 — 上游三仓源码与极简补丁线（v2.6.0）

> **可信级别**：✅ 源集群 2026-12-20 `v2.6.0` 官方验收 + Phase 2 双权重转正全链实测通过（四机一致二进制 SHA256 `610445d2…da7bfe19`，`helios frontend::` 131 passed / 0 failed，生产代码 0 行手改，Eval v2 L0–L4 + sparkDash + MoonMath 6/6 全通）。

`v2.6.0` 是 Hyperflare TP4 三仓线的一个关键里程碑：**`flashinfer` 与 `hyperflare-recipes` 彻底回归纯 `main` 零补丁，`hyperflare-inference` 生产代码零行手改**（仅合并 `#1179` 与 `#1203` 两条上游 PR，外加 1 行仅位于 `#[cfg(test)]` 模块内的测试夹具补丁）。历史上 `patches/v2/`、`v2.1/`、`v2.2/` 维护的 Engram、ToolChoice::Named 等站点补丁全部随上游演进退役归档。

## 30.1 上游三仓身份锚（`config/recipe.env`）

| 仓库 | 固定 SHA（`v2.6.0`） | 关键上游红利与变更 | 本地补丁数 |
|---|---|---|---|
| `NVIDIA/hyperflare-inference` | `e6ec8ebc0601c218cd01148a430903c5cbec4835`<br>+ PR `#1179` (`591046ec`)<br>+ PR `#1203` (`0d739477`) | • `#1147`：退役 `hybrid`，整表晋升统一收敛至 `--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales`<br>• `#1178`：退役 `--mtp-adaptive-verification-alpha`（内部默认 `1.0`）<br>• `#1179`：修复异句柄模板复用（解锁 `recipes#284`）<br>• **`#1203`：`FastByteLevelBpe` 原生 Rust BPE**（32K `106×`、512K `609×`，32K 热首字降至 **`17.50 ms`**） | **生产 0 行**；仅 1 行 `#[cfg(test)]` 补丁（`patches/v2.6/`） |
| `local-inference-lab/flashinfer` | `7519e8872c8bf9796de335adfd1726b14957f63d`（纯 `main`） | • **`#540` 已合入**：修复 SWA32 空闲 Warp 9 误等 `swa_empty_bar` 导致的 mbarrier 相位绕回死锁隐患<br>• **`#547` 已合入（`147bb8a5`）并正式解除隔离**：v2.6 原生 3 轮 L3 实测 `Code C4 = 239.933 tok/s`（历史最高）、`Project C16 = 409.745 tok/s`（`+8.26% vs v2.4.1`）<br>• `#558` 等 SM121 内核优化 | **0 件** |
| `local-inference-lab/hyperflare-recipes` | `a0b713e2b6d3b7fd2722a8f819a484b7393e9b82`（纯 `main`） | • `#283 / #483 / #478 / #486` 解锁 TP4 RoCE 行分片导出<br>• `#284` 分层编译、`#455`、`#459` `RoceOneshotMhcPostYNorm`（47 张图全覆盖）与 `#969` PDL 边（66,560 条）全部随主线齐备 | **0 件** |

## 30.2 唯一 1 行测试补丁说明（`patches/v2.6/`）

详见 [`patches/v2.6/README.md`](../patches/v2.6/README.md)：
- **`patches/v2.6/01-pr1203-cfg-test-fast-bpe.patch`**（仅改 `helios/src/frontend/mod.rs` 内 `#[cfg(test)] mod tests` 中的 1 个结构体初始化字面量，补 1 行 `fast_bpe: None,`）。
- **为什么需要**：上游 `main`（`e6ec8ebc`）合入了 `#1242` 前缀缓存测试夹具，在干净 `cherry-pick` `#1203`（`0d739477`）后，**生产二进制 `cargo build --release --bin flare` 无需任何修改即可零错通过**；只有执行 `cargo test --lib -- frontend::` 时该测试夹具少填了新增的 `fast_bpe` 字段。补上这 1 行后，`frontend::` 全套单元测试 **131 passed, 0 failed, 1 ignored**。
- **退役条件**：待上游 `NVIDIA/hyperflare-inference` 正式合并 `#1203` 后，直接删去该 1 行测试补丁并随主线前进。

### `#1203` `FastByteLevelBpe` 离线 bit-exact 实测基准（GB10 真机）

对与导出核心内嵌 `frontend.tokenizer` 逐字节一致的 6,367,257 B `tokenizer.json` 运行 `cargo bench --bench fast_bpe`（全程 bit-exact 断言通过）：

| 输入类型与长度 | 旧 Rust/HF 分词 | `#1203 FastByteLevelBpe` | 加速比 |
|---|---:|---:|---:|
| Structured 32K | `21.45 ms` | **`0.20 ms`** | **106.0×**（602 MiB/s） |
| Structured 128K | `118.45 ms` | **`0.81 ms`** | **146.6×** |
| Structured 512K | `488.76 ms` | **`0.80 ms`** | **609.0×**（2,425 MiB/s） |
| 高熵随机 32K | `62.48 ms` | **`0.54 ms`** | **116.3×** |
| 高熵随机 512K | `1,054.23 ms` | **`1.66 ms`** | **636.3×** |

在线端到端实证：node1 loopback `/tokenize`（32,690 tok）降至 `2.59–2.88 ms`，正式 Eval v2 L3 `prefix32768/hotTtftMs` 从无 `#1203` 时的 `34.67 ms` 骤降至 **`17.50 ms`**（**-49.5%**）。

## 30.3 一键三仓拉取、合入 PR 与构建

停服状态下（确保四机 `MemAvailable >= 30 GiB`）在 `node1` 执行：

```bash
source tools/lib/site.sh
bash tools/export/build-hyperflare-runtime.sh
```

脚本自动完成：
1. 克隆三仓并 `checkout --detach` 至 `config/recipe.env` 锚定的 `v2.6.0` 提交；
2. 在 `runtime` 上依次拉取并 `cherry-pick` `#1179` 与 `#1203` 固定提交，幂等应用 `patches/v2.6/01-pr1203-cfg-test-fast-bpe.patch`；
3. 以 `cargo build --release --locked --jobs 2 -p flare-cli` 编译 `flare`（约 2–3 分钟），落盘至 `$TP4F_V2_ROOT/bin/flare`（可选执行 `cargo test --release --manifest-path helios/Cargo.toml --features server --lib -- frontend::` 验 131 passed）；
4. 在 `$TP4F_V2_ROOT/src/recipes` 执行 `uv sync`（注意上游已无 `uv.lock`，勿传 `--frozen`），并通过 QSFP 同步二进制与导出环境到 `node2..node4`（同步前先清理旧 `.venv` 绝对路径引用，确保四机一致）。

> **对齐原则**：复刻集群自建 `flare` 的 SHA256 受工具链路径影响，不要求与源集群 `610445d2…` 逐字节相等，只需四节点内部逐字节一致并通过 [docs/60](60-gates.md) Eval v2 验收。

## 30.4 上游前进与升级代价矩阵

| 改动落在哪里 | 升级代价 | 是否重导出核心 |
|---|---|---|
| 仅 `hyperflare-inference` 的 `helios/`、`flare-cli/`、`selene/`（核心格式未变，如合并 `#1203`） | 重编 `flare`（~2 分钟）+ 同步四机 + 停服重载 | **不需要**（tier B） |
| `flashinfer/` 或 `hyperflare-recipes/`（含打包进核心的 CUDA/CuTe cubin 或图布局） | 重导出 16K + 80 图核心（热 `b12x` 缓存约 28–31 分钟）+ 预分发验签 + SASS 审计 | **必须重导出**（tier C） |
| `hyperflare-inference` 的 `ignition/` 或核心序列化格式变更 | 重编 `flare` + 重导出核心 | **两者皆需**（tier C） |

**上游避坑红线**（来自源集群多轮实测）：
- 切勿盲目拉取未过审的 OPEN PR（如仍处 `CHANGES_REQUESTED` 的 `runtime#1164` DSML `ToolChoice::Named` 等；正式工具调用优先使用 `auto / none`）；
- 每次升级 `flashinfer` / `recipes` 导出新核心后，务必对四秩导出产物执行 cubin SASS 审计（核验 `#540` SWA32 Warp 9 分流），不可跳过。

---

下一章：[docs/40 — 16K 闭环 + 80 张投机图核心导出](40-build-export.md)（双权重差量备料见 [docs/45](45-weight-delta-download.md)）。
