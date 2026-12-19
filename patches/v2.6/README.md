# patches/v2.6 — Hyperflare v2.6.0 极简补丁说明（2026-12-20）

`v2.6.0` 将上游三仓收拢至几乎纯主线形态——**`flashinfer` 零补丁、零抢跑 PR；`hyperflare-recipes` 零补丁、零抢跑 PR；`hyperflare-inference` 生产代码零手改**，仅在固定主线 `e6ec8ebc0601` 上干净合入 2 条已过审 PR（`#1179` 与 `#1203`）并附 1 行 `#[cfg(test)]` 单元测试夹具补丁。

## 上游三仓基线

| 仓库 | 固定 `main` 提交 | 抢跑 PR（固定 `headSha`） | 本地补丁 |
|---|---|---|---|
| `NVIDIA/hyperflare-inference` | `e6ec8ebc0601c218cd01148a430903c5cbec4835` | `#1179` (`591046ec1473843f7803faceb655b0f10e43b571`)<br>`#1203` (`0d73947790242690e1901538040eee17bd62d3d7`) | 仅 1 行 `#[cfg(test)]` 测试补丁（生产代码改动 **0 行**） |
| `local-inference-lab/flashinfer` | `7519e8872c8bf9796de335adfd1726b14957f63d` | **无**（`#540` SWA32 Warp 9 修复与 `#547` 均已合入 `main`；`#547` 经完整 3 轮 Eval v2 L3 复验无退化已正式解除隔离） | **0 件** |
| `local-inference-lab/hyperflare-recipes` | `a0b713e2b6d3b7fd2722a8f819a484b7393e9b82` | **无**（`#284`、`#454`、`#455`、`#459`、`#483/#478/#486` 均已合入 `main`） | **0 件** |

## 2 条 runtime PR 说明

1. **`NVIDIA/hyperflare-inference#1179`**（`fix(ignition): treat indexed *_handles[i] lists as unbacked AOT sources`）：与上游已合入的 `recipes#284` 分层编译协同，消除异句柄同几何 GuardManager 校验错配（`selector_handles[0]`）。
2. **`NVIDIA/hyperflare-inference#1203`**（`perf(helios): add native byte-level BPE encoder with ignore_merges support`）：新增原生字节级 BPE 编码器 `FastByteLevelBpe`，真机对 `DeepSeek-V4.1-Flash-1214` 6.37 MB `tokenizer.json` 实测 bit-exact：32K 分词 `21.45 ms → 0.20 ms`（`106.0×`）、512K `488.76 ms → 0.80 ms`（`609.0×`），推动 Eval v2 L3 `32K` 热首字降至 **`17.50 ms`**、`128K` 热首字降至 **`32.12 ms`**。

## 仅存的 1 行测试补丁

- **`01-pr1203-cfg-test-fast-bpe.patch`**（作用于 `NVIDIA/hyperflare-inference`，来源：`dgx-spark-ops@5106e84` `runs/20261220-v26-official-pr1203/pr1203-test-only-patch.diff`）：
  - **改动范围**：仅在 `helios/src/frontend/mod.rs:3420`（位于 `#[cfg(test)] mod tests {` 内）为 `#1242` 新增的测试夹具 `Frontend` 结构体补 1 行 `fast_bpe: None,`；**生产二进制代码修改 0 行**（`cargo check --frozen --release --manifest-path flare-cli/Cargo.toml --bin flare` 无需任何修改即可直接编译通过）。
  - **验证结果**：`cargo test --frozen --release --manifest-path helios/Cargo.toml --features server --lib -- frontend::` 实测 **`131 passed, 0 failed, 1 ignored`**。
  - **退役条件**：待上游将 `#1203` 变基/合入含 `#1242` 的 `main` 后立即撤下本补丁。

## 相对 `v2.3.0` 已退役的旧补丁

- 旧 `01-engram-io-depth-and-coop.patch`：已由上游 `#1147` 统一退役（`--embedding-table-storage disk --embedding-table-cache-size 25GiB --embedding-table-resident-scales --embedding-table-workers 8` 直接将整表晋升折叠进 `disk` 路径，实机确认 `1/2 tables RAM + disk+RAM scales + 2162 MiB row cache`）。
- 旧 `02-tool-choice-named.patch`：上游 `#1164` 尚处 `Changes Requested`，禁止抢跑；正式工具契约统一使用 `auto` / `none`（Eval v2 L2 显式提供 `--probe-upstream-compat` 诊断已知非 strict `Named` 边界）。
- 旧 `03-cli-orbit-prefix-policy.patch` 与 `04-recipes-attention-output-import.patch`：均已随上游主线迭代与旧 PR 退役而移除；同时注意上游 `#1178` 已退役 `--mtp-adaptive-verification-alpha` 命令行参数（Helios 内部默认 1.0）。
