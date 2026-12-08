# 40 — 16K 闭环核心导出（v2.0.0）

> **可信级别**：✅ 源集群 2026-12-08 实测全链通过（canonical LCM MXFP4 + 16K 闭环 `ring_rsag_allreduce=True`，常驻权重 `73.376 GiB/rank`，热缓存导出墙钟 `1,419 s ≈ 23.7 分钟`）。

Hyperflare 是 AOT 预编译栈：导出阶段将 ~510 GB 的 HF 原始 `DeepSeek-V4.1-Flash-1017` checkpoint 转化为适配 4×GB10（SM121）无交换机 RoCE 单环的 canonical LCM 核心（`gb10-tp4-<timestamp>`）。

前置：
- [docs/10](10-fabric.md) 四机 QSFP 环网 MTU 9000 + RoCEv2 GID index 3 已齐；
- [docs/30](30-upstream-patches.md) `build-hyperflare-runtime.sh` 已完成三仓拉取、补丁应用、Rust 编译与四机 `recipes/.venv` 同步；
- 已执行 `boot-cluster.sh.template stop` 确保四机 GPU 进程归零且 `MemAvailable >= 30 GiB`（停服态通常为 `115+ GiB`）。

## 40.1 为什么必须用 `export_runner.py` 开启 `ring_rsag_allreduce=True`

在无交换机 4×200G ConnectX-7 闭环（`--roce-ring`）上，开启 `HF_SITE_RING_RSAG_ALLREDUCE=1` 可通过 [`tools/export/export_runner.py`](../tools/export/export_runner.py) 在导出捕获期向 `RoceOneshotAllReduce.__init__` 注入 `ring_rsag_allreduce=True`，将 4 节点闭环 AllReduce 切换为高效 Reduce-Scatter + All-Gather 路径，同时：
- 在 `import torch` 后重新武装 Python `faulthandler`（防止被 `tvm_ffi` 的 SIGSEGV 处理器吞掉堆栈）；
- 在 `CollectivePreparation.barrier` 打印关键捕获围栏日志（`capture fence: ...`），便于实时观察导出进度。

## 40.2 `v2.0.0` 冻结导出参数（`config/recipe.env`）

```bash
--gpus 0 --ranks 4 --roce-ring \
--max-concurrency 32 --prefill-chunk-size 16384 --mtp-draft-tokens 7 \
--speculative-token-capacity 256 --speculative-graph-budget 14 --image-concurrency 4 \
--expert-scale-compression csf --draft-head-quantization nvfp4 --markov-head-quantization fp8 \
--mla-compute-mode bf16 --vocabulary-parallel-sampling --row-shard-prefill --row-shard-attention \
--autotune-effort default --compile-workers 4 --verbose
```

关键变化（对比旧 `v1.x`）：
- `--prefill-chunk-size 16384` + `--row-shard-prefill --row-shard-attention` + `flashinfer#175`：冷 Prefill 从 ~5,000 tok/s 跃升至 **12,000+ tok/s**；
- `--mtp-draft-tokens 7 --speculative-token-capacity 256 --speculative-graph-budget 14 --draft-head-quantization nvfp4 --expert-scale-compression csf`：配合 `flashinfer#246` 内联 CSF scale decode，显著提升中低并发 decode 与投机验证速度；
- `hyperflare-recipes#218` canonical LCM MXFP4 布局：253.125 GiB routed-expert 权重与 22 GiB 磁盘 Engram 按统一规范落盘，不再按 TP 宽度冗余多份。

## 40.3 执行导出（四前置护栏内建）

1. 确保仓库的 `tools/`、`config/`、`site/site.env` 已同步到四机 `$TP4F_NODE_WORKROOT/replica-kit/`。
2. **先在 `node2..node4` 拉起 peer join**（建议使用 `setsid` / `tmux` 防 SSH 断开）：

```bash
# node2 (rank 1), node3 (rank 2), node4 (rank 3) 各自执行：
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-join.sh" 1   # node2
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-join.sh" 2   # node3
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-join.sh" 3   # node4
```

3. **再在 `node1` 发起 rank0 导出**：

```bash
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-rank0.sh"
```

`export-rank0.sh` 内建四道硬门禁（任一不过直接拒绝执行）：
- **A1 内存门**：`MemAvailable >= 30 GiB`（GB10 UMA 下 OOM = 整机死机）
- **A2 磁盘门**：`$TP4F_NODE_WORKROOT` 所在本地 NVMe 可用空间 `>= 600 GB`
- **A3 GPU 净空门**：`nvidia-smi` 已用显存 `<= 10 MiB`（防僵尸 rank 占卡）
- **A4 服务停机门**：`$TP4F_API_URL/health` 不可达（严禁在服务在线时导出）

## 40.4 导出耗时与产物定位

- **参考耗时**：热内核缓存下约 **24 分钟**（源集群实测 `1,419 s`）；首次冷编 cubin 约 **30–40 分钟**。
- **产物路径**：`$TP4F_V2_ROOT/cores/models/deepseek-ai_2FDeepSeek-V4.1-Flash-1017/<CORE_NAME>/model.safetensors`（源集群产物名 `gb10-tp4-202612080912`，常驻权重 `73.376 GiB/rank`）。
- **本地签名公钥（如需）**：若本地导出启用了开发签名密钥，请将生成的 `development-publisher.json` 与 `trust.toml` 同步到四机 `$TP4F_V2_ROOT/config/`，并把公钥 SHA256 指纹填入 `site/site.env` 的 `PUBLISHER_FINGERPRINT`。
- 导出完成后将实际生成的 `<CORE_NAME>` 填入 `site/site.env` 的 `CORE_NAME`。

## 40.5 旧核心清理纪律（释放数百 GB 空间）

每次大版本升级完成、公网验收通过后，如需清理旧版目录释放 NVMe 空间，务必遵循三检原则：
1. 确认目标目录在四机 `lsof` 打开句柄数为 `0`、`/proc/*/maps` 映射数为 `0`；
2. 确认旧核心与现役核心之间零硬链 inode 重叠（防止误删共享权重块）；
3. 清理完毕后复查 `/health = 200` 与 `/v1/models`。

---

下一章：[docs/50 — 部署、systemd + MemGuard 与 100G NVMe 前缀缓存](50-deploy.md)。
