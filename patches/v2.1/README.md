# Hyperflare v2.1.0 精简站点 Rust 补丁（`patches/v2.1/`）

针对 `NVIDIA/hyperflare-inference@2b4676dafdd9`（+ PR `#954, #953, #989, #992, #884, #969`），本目录仅维护 **3 件最小化 Rust 运行时补丁**；`flashinfer` 与 `hyperflare-recipes` **保持零补丁**。

| 补丁文件 | 目标文件 | 作用说明 |
|---|---|---|
| `01-engram-io-depth-and-coop.patch` | `helios/src/engram/reader.rs` | 在上游 `#929` 重写 Engram reader 之上保留 `COOP_TASKRUN`、`wait_min=8`、`PREFETCH_DISTANCE=16`，并**恢复 `FLARE_ENGRAM_IO_DEPTH=1024` 环境变量覆盖**（避免 `#929` 硬编码 `DEPTH=128` 拖慢 64K/128K Prefill 与高并发） |
| `02-tool-choice-named.patch` | `helios/src/server/{request.rs,inference.rs}` | 修复 OpenAI API `tool_choice: {"type":"function","function":{"name":"..."}}`（`ToolChoice::Named`）强制工具调用的语法约束与 prompt lowering |
| `03-dsml-tool-args-dedup.patch` | `helios/src/output/dsml.rs` | 解析 DeepSeek DSML 工具调用参数时自动跳过空键名并按 last-key-wins 对重复参数键去重（仅修改时重序列化），从根源消除 Agent/客户端报错 `invalid DeepSeek tool arguments: tool argument names must be nonempty and unique` |

> 上一代（`v2.0.0`）补丁保留在 `patches/v2/` 供历史追溯。
