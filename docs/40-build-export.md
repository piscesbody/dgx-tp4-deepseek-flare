# 40 — 16K 闭环 + 80 张投机图核心导出与预分发（v2.6.0）

> **可信级别**：✅ 源集群 2026-12-19/20 对 Official（`gb10-tp4-202612191150/1152`）与 MoonMath（`gb10-tp4-202612192043/2045`）实测 4/4 全绿（热 `b12x` 缓存 Official `1,837.95 s` / MoonMath `1,666.09 s`，首次冷调优 `6,594.3 s`；四秩 `--stage-only --tensor-parallel 4` 预分发验签与全目录双读 SASS 审计 4/4 PASS）。

Hyperflare 是 AOT 预编译栈：导出阶段只在 `node1`（rank 0）读取 ~475 GiB 的 HF 原始权重，经 200G CX7 环网联合 4 节点编译、调优并签名封装为适配 4×GB10（SM121）无交换机 RoCE 单环的 canonical LCM 核心（`gb10-tp4-<timestamp>`）。

前置：
- [docs/10](10-fabric.md) 四机 QSFP 环网 MTU 9000 + RoCEv2 GID index 3 已齐；
- [docs/30](30-upstream-patches.md) `build-hyperflare-runtime.sh` 已完成三仓编译与四机 `.venv` 同步；
- 已完成权重备料（**双权重模式强烈推荐先读 [docs/45 — 大模型权重差量下载指南](45-weight-delta-download.md)**，用 25 片软链 + 仅拉 ~2.56 GB 重建 MoonMath 23 个差异片）；
- 已执行 `boot-cluster.sh.template stop` 确保四机 GPU 进程归零且空闲 `MemAvailable >= 110 GiB`（硬门 `>= 30 GiB`）。

---

## 40.1 原始权重准备（按 `DEPLOY_MODE` 三选一，仅 `node1` 存放）

`node2..node4` **不需要存放原始 HF 权重**，全部由导出与预分发阶段经 200G CX7 流式分发。在 `node1` 上按 `site/site.env` 选定的 `DEPLOY_MODE` 准备原始权重：

| `DEPLOY_MODE` | `node1` 备料动作 | 备注 |
|---|---|---|
| **`official`**（默认，仅原版） | 常规拉取 `deepseek-ai/DeepSeek-V4.1-Flash-1214`（修订 `8108c1f4…`）全部 48 片至 `$CHECKPOINT_DIR` | 约 475 GiB；若在线服务运行期间下载，须用 `POSIX_FADV_DONTNEED` + `MemoryMax=2200M`（见 [docs/70 §70.8.1](70-troubleshooting.md)） |
| **`moonmath`**（仅无审核） | 无底本则常规拉取 `MoonMath-ai/DeepSeek-V4.1-Flash-1214-uncensored`（修订 `436dfd65…`）全部 48 片至 `$CHECKPOINT_DIR`；如已有官方底本则走差量法 | 同上，约 475 GiB |
| **`both`**（双权重都部署） | ① 放官方 48 片底本于 `$OFFICIAL_MODEL_DIR`；<br>② 按 **[docs/45](45-weight-delta-download.md)** 组装 `$MOONMATH_MODEL_DIR`：**25 个同哈希分片建只读软链复用 + HTTP `Range` 仅拉 ~2.56 GB 重建 23 个差异片**并逐片回读 SHA256 | 节省 **~98.5%** 差异片下载流量与 ~316 GiB `node1` 磁盘空间 |

---

## 40.2 `v2.6.0` 冻结导出参数（16K 闭环 + 80 张投机图）

定义于 [`config/recipe.env`](../config/recipe.env) 的 `EXPORT_FLAGS`：

```bash
--gpus 0 --ranks 4 --roce-ring \
--max-concurrency 32 --prefill-chunk-size 16384 --mtp-draft-tokens 7 \
--speculative-token-capacity 256 --speculative-graph-budget 80 --image-concurrency 4 \
--expert-scale-compression csf --draft-head-quantization nvfp4 --markov-head-quantization fp8 \
--mla-compute-mode bf16 --vocabulary-parallel-sampling --row-shard-prefill --row-shard-attention \
--autotune-effort default --compile-workers 4
```

相较早期 `v2.0–v2.3`（`--speculative-graph-budget 14`）的核心演进：
- **`--speculative-graph-budget 80`**：捕获完整 **80 张 packed-speculative 图** + **15 张 `RoceRing`/`Ring2` prefill 图**（每秩共 **135 张图**），消除中并发动态图回退，显著抬升 C4–C32 并发吞吐与尾延迟稳定性；
- **`export_runner.py` 强制闭环 `ring_rsag_allreduce=True`**：向 `RoceOneshotAllReduce.__init__` 注入闭环 Reduce-Scatter + All-Gather 路径，同时在 `import torch` 后重武装 Python `faulthandler` 并输出 `capture fence` 进度日志；
- **零 sidecar 依赖**：`v2.6.0` 不再使用 `v2.3.0` 的 `--steering-sidecar`（实测原生 MoonMath 权重质量与无审表现更纯净，且不破坏 Layer 4–36 residual-add 融合）；
- **保护 `~/hyperflare/kernels/` 调优缓存**：首次按某套权重执行 `b12x` 83 组调优耗时约 **1.5–2 小时**（源集群 MoonMath 首次调优 `6,594.3 s`）；调优缓存落盘于四机 `$V2/kernels/`（每机约 24–28 GiB），**后续同架构重导出或续导全热复用 83/83 仅需 28–31 分钟**，严禁误删！

---

## 40.3 执行导出（支持三模式 `--weight official | moonmath`）

1. 确保仓库的 `tools/`、`config/`、`site/site.env` 已同步到四机 `$TP4F_NODE_WORKROOT/replica-kit/`。
2. **先在 `node2..node4` 拉起 peer join**（每次导出前都须重新拉起一次）：

```bash
# node2 (rank 1), node3 (rank 2), node4 (rank 3) 各自执行：
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-join.sh" 1   # node2
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-join.sh" 2   # node3
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-join.sh" 3   # node4
```

3. **再在 `node1` 按选定的模式发起 rank 0 导出**：

```bash
# 仅原版（DEPLOY_MODE=official）或双权重第一步：
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-rank0.sh" --weight official

# 仅无审核（DEPLOY_MODE=moonmath）或双权重第二步（须先重新拉起 peers 的 export-join.sh）：
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-rank0.sh" --weight moonmath
```

> 若本地模型路径不放在默认 HF 缓存中，可显式追加 `--model-source /abs/path/to/official-1214` 或在 `site/site.env` 设置 `MOONMATH_MODEL_DIR`；切勿使用旧别名 `deepseek-v4.1-flash`（历史上曾默认指向旧 `1017`）。

`export-rank0.sh` 内建 4 道前置护栏（任一不满足即拒绝执行，退出码 2）：
- **A1 内存门**：`MemAvailable >= 30 GiB`（停服态建议 `>= 110 GiB`）；
- **A2 磁盘门**：`$TP4F_NODE_WORKROOT` 所在本地 NVMe 可用空间 `>= 600 GB`；
- **A3 GPU 净空门**：`nvidia-smi` 已用显存 `<= 10 MiB`；
- **A4 服务停机门**：`$TP4F_API_URL/health` 必须不可达（严禁服务在线时导出）。

### 导出耗时与签名公钥同步

- **参考耗时**（源集群实测）：
  - 热 `b12x` 缓存（83/83 命中）：Official **`1,837.95 s`（30.6 min）**，MoonMath **`1,666.09 s`（27.8 min）**；
  - 首次冷 `b12x` 调优（0/83 命中）：约 **90–120 分钟**（若使用 `systemd-run -p RuntimeMaxSec=7200` 触达超时，已完成的 `b12x` 调优已落盘，重新拉起续导即可全热 28 分钟收尾）。
- **开发签名公钥同步**：首次导出在 rank 0 生成 `$V2/config/development-publisher.json` 与 `trust.toml`，务必同步到 `node2..node4` 的 `$V2/config/`，并把公钥 SHA256 指纹写入 `site/site.env` 的 `PUBLISHER_FINGERPRINT`。
- 将生成的实际核心目录名写入 `site/site.env` 的 `OFFICIAL_CORE_NAME` 与（如启用）`MOONMATH_CORE_NAME`。

---

## 40.4 必做：CX7 预分发（`--stage-only --tensor-parallel 4`）与验签

**严禁跳过预分发直接在生产启动时跨 CX7 分发大核心**（源集群实测在线直接分发曾触发 `invalid or duplicate core source channel` 退出 1）。正确流程：

```bash
# ① 四机空闲态执行预分发（--stage-only 必须显式带 --tensor-parallel 4，否则 rank0 会按单卡过滤掉 TP4 部署）
bash tools/boot/boot-cluster.sh.template prestage --weight official
# 如 DEPLOY_MODE=both，对 moonmath 同样执行：
bash tools/boot/boot-cluster.sh.template prestage --weight moonmath
```

预分发完成后：
1. 在 4 台节点分别用 `$V2/bin/flare inspect` 核对本地入口 `model.safetensors` 的签名、`entrySha256`、`signedCoreId`、`visionSlots=4`、`steering=False`、`chunk=16384` 与 `tp=world=4`；
2. 注意 rank 0 与 ranks 1–3 的生成目录名通常会相差 1–2 分钟（如源集群 Official 为 `1150 / 1152`，MoonMath 为 `2043 / 2045`），将 4 条实测路径记录进 `deploy/state.json` 的 `rankEntryPaths`，后续统一带 `--prestaged` 零网络传输本地启动。

---

## 40.5 推荐：四秩 cubin SASS 双读审计（核验 `#540` / `#459` / `#969`）

每次升级 `flashinfer` 或 `recipes` 导出新核心后，在转正前对四秩核心内的编译图做机器码抽查（源集群 `v2.6.0` 双权重 4/4 一致验证通过）：
- 每秩图数：**`135`**（含 `80` 张 packed-speculative + `15` 张 `RoceRing`/`Ring2` prefill）；
- **`#540` SWA32 安全核验**：全部 `17` 个 MLA 函数中 `11` 个单生产者 SWA32（`236` 节点）均在 `mbarrier` 首次等待前完成 Warp 9 分流，杜绝死锁；
- **`#459` 覆盖**：`RoceOneshotMhcPostYNorm` 覆盖 `47` 张图；
- **`#969` PDL 边**：总计 `66,560` 条 PDL 边覆盖 `114` 张图。

## 40.6 旧核心清理纪律

清理旧版核心释放 NVMe 时务必遵守三检：① 四机 `lsof` 与 `/proc/*/maps` 引用数为 `0`；② 与现役核心零硬链 inode 重叠，**绝不触碰 `$V2/kernels/`**；③ 若 `DEPLOY_MODE=both` 使用了 [docs/45](45-weight-delta-download.md) 软链复用，严禁删除被软链指向的 `$OFFICIAL_MODEL_DIR` 原始分片。

---

下一章：[docs/50 — 单端口双权重、#1147 disk 25GiB 与 systemd 部署](50-deploy.md)。
