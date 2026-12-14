# Hyperflare v2.2.0 精简站点 Rust 补丁（`patches/v2.2/`）

针对 `NVIDIA/hyperflare-inference@2b4676dafdd9`（+ PR `#954, #953, #989, #992, #884, #969`）与 **DeepSeek-V4.1-Flash-1214**，本目录仅维护 **2 件最小化 Rust 运行时补丁**；`flashinfer@9c1dd0ac` 与 `hyperflare-recipes@07fa087d` **保持零补丁**。

| 补丁文件 | 目标文件 | 作用说明 |
|---|---|---|
| `01-engram-io-depth-and-coop.patch` | `helios/src/engram/reader.rs` | 在上游 `#929` 重写 Engram reader 之上保留 `COOP_TASKRUN`、`wait_min=8`、`PREFETCH_DISTANCE=16`，并恢复 `FLARE_ENGRAM_IO_DEPTH=1024` 环境变量覆盖 |
| `02-tool-choice-named.patch` | `helios/src/server/{request.rs,inference.rs}` | 修复 OpenAI API `ToolChoice::Named` 强制工具调用的语法约束与 prompt lowering |

> **说明**：`v2.1.0` 曾为 `1017` 权重加入的 `03-dsml-tool-args-dedup.patch` 在 `1214` 权重下默认不再打入（`tool_gate` 严格模式 20/20 × 2 零脱轨通过）；如特定客户端仍有重复参数键容错需求，可随时从 `patches/v2.1/03-dsml-tool-args-dedup.patch` 单独补打并仅重编 `flare`（无需重导 `.core`）。
