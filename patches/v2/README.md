# Hyperflare v2 站点补丁集（`v2.0.0`）

本目录收录 `v2.0.0` 生产配方相对于 `NVIDIA/hyperflare-inference@60f01cb276c7ddaba8087793cd1f1c4dd4b84e6a` 的全部 Rust 运行时补丁。

## 补丁清单

| 顺序 | 文件 | 目标文件 | SHA256 | 说明 |
|---|---|---|---|---|
| 1 | `01-engram-zero-alloc-prio-gate.patch` | `helios/src/engram.rs`, `helios/src/engram/cache.rs`, `helios/src/engram/reader.rs`, `helios/src/server/inference.rs` | `6c3795f337e573c20101e91d52ea637f44e95e00afb7fa8e284b981843f3631c` | 零分配并行 Engram `RowCache` 探测 + Layer-1 `PriorityGate` 优先门控 + 自适应 `io_uring` lane/batch 调度（环境变量 `FLARE_ENGRAM_*` 可控） |
| 2 | `02-tool-choice-named.patch` | `helios/src/server/request.rs` | `52ee2c37f73ed6dfdcc1f1da1c97ed0d3e34d0cdd3efbc9b41aedafc2868ee4c` | 修复 OpenAI 兼容 API 中 `tool_choice: {"type": "function", "function": {"name": "..."}}`（`ToolChoice::Named`）强制工具调用请求解析与路由 |

## `hyperflare-recipes` 与 `flashinfer` 零补丁声明

- **`local-inference-lab/hyperflare-recipes@e7b4549d50f5659943984bfd8c52559b7cdeb907`**：**0 补丁**（此前 3 项 `CoreStorage.transient(allow_pinned=True)` 本地补丁已由上游原生合入）。
- **`local-inference-lab/flashinfer@36048656e1ba94e32ddc4fb8c7d52a1a678da2e2`**：**0 补丁**（上游已原生包含 `#175` SM120 register-recycled MLA prefill、`#246` `nvfp4_decode_tc` inline CSF scale decode、`#258` `PipelineTmaAsync` `sync_warp`、`#259` 64-bit MLA split offset、`#261` RoCE spin-barrier `min_compute_sms`、`#272` SM120 decode + DSA MultiQuery）。

## 应用方式

```bash
cd "$TP4F_NODE_WORKROOT/hyperflare-v2/src/runtime"
git checkout 60f01cb276c7ddaba8087793cd1f1c4dd4b84e6a
git apply --check "$TP4F_REPO_ROOT/patches/v2/01-engram-zero-alloc-prio-gate.patch"
git apply "$TP4F_REPO_ROOT/patches/v2/01-engram-zero-alloc-prio-gate.patch"
git apply --check "$TP4F_REPO_ROOT/patches/v2/02-tool-choice-named.patch"
git apply "$TP4F_REPO_ROOT/patches/v2/02-tool-choice-named.patch"
```

也可以直接运行 `bash tools/export/build-hyperflare-runtime.sh` 完成三仓拉取、补丁校验/应用、`cargo build --release` 与 `hyperflare-recipes` 的 `uv sync`。
