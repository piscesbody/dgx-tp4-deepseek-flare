# patches/v2.3 — WARMIND-DUO 单核双模极简补丁集（2026-12-15）

本目录基于三仓基线：`NVIDIA/hyperflare-inference@c9c0c36410ad`（+PR `#954,#953,#989,#992,#884,#969`）、`local-inference-lab/flashinfer@03328b4a6638`（`#455/#456` 已合入 `main`，+PR `#355,#403`）、`local-inference-lab/hyperflare-recipes@58c86ad8f931`（`#377` 已合入 `main`，+PR `#299`）。

- **`01-engram-io-depth-and-coop.patch`**（作用于 `hyperflare-inference`）：在 `#929` Engram reader 重写之上保留 `COOP_TASKRUN`/`wait_min=8`/`PREFETCH_DISTANCE=16`，并恢复 `FLARE_ENGRAM_IO_DEPTH=1024` 环境变量覆盖。
- **`02-tool-choice-named.patch`**（作用于 `hyperflare-inference`）：修复 OpenAI API `ToolChoice::Named` 强制指定工具调用解析与路由。
- **`03-cli-orbit-prefix-policy.patch`**（作用于 `hyperflare-inference`）：1 行桥接补丁，消除合并 PR `#884`（`prefix_policy`）与已合入 `main` 的 Orbit Phase 2 `#826`（`Run::orbit_defaults()`）间的结构体初始化字段缺失编译错（`E0063`）。
- **`04-recipes-attention-output-import.patch`**（作用于 `hyperflare-recipes`）：1 行修复上游 `#429` 重构 `attention_output.py` 时误删 `candidate_inputs` 导入、导致 SM121 `prequantized` WO 投影图构建报 `NameError` 的问题。

> **说明**：`flashinfer` 保持**零本地补丁**；`helios/src/output/dsml.rs` 保持上游原版（1214 原生 `tool_gate` 零脱轨，若偶发重键可按需引入 `patches/v2.1/03-dsml-tool-args-dedup.patch`）。
