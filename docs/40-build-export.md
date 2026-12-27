# 40 — 16K 闭环 + 80 张投机图核心导出与预分发（v2.7.0）

> **可信级别**：✅ 源集群 2026-12-27 对 Official（`gb10-tp4-202612270755/0757`）与 MOSS-AI（`gb10-tp4-202612271112/1114`）实测 4/4 全绿（`of1` 首次冷调优 `5,068.9 s`，合入 `flashinfer#794` 后热 `b12x` 80/80 复用 Official `2,065.56 s` / MOSS `1,519.8 s` (`25m20s`)；四秩 `--stage-only --tensor-parallel 4` 预分发验签与全目录双读 SASS 审计 4/4 PASS）。

Hyperflare 是 AOT 预编译栈：导出阶段只在 `node1`（rank 0）读取 ~475 GiB 的 HF 原始权重，经 200G CX7 环网联合 4 节点编译、调优并签名封装为适配 4×GB10（SM121）无交换机 RoCE 单环的 canonical LCM 核心（`gb10-tp4-<timestamp>`）。

前置：
- [docs/10](10-fabric.md) 四机 QSFP 环网 MTU 9000 + RoCEv2 GID index 3 已齐；
- [docs/20](20-host-platform.md) 四机锁死 **`7.0.0-1019-nvidia-64k`**（未误升 `1024/1025`）；
- [docs/30](30-upstream-patches.md) `build-hyperflare-runtime.sh` 已完成三仓编译（含 `flashinfer#794` 必带救火 PR、`#745`、`recipes#743/#756`）与四机 `.venv` 同步；
- 已完成权重备料（**双权重模式强烈推荐先读 [docs/45 — 大模型权重差量下载指南](45-weight-delta-download.md)**，MOSS 相对官方 48 片用 22 片软链 + `1.237 GB` 骨干差量 + `7.933 GB` 3 片 MTP 全片，公网总计仅拉 **`9.170 GB`**）；
- 已执行 `boot-cluster.sh.template stop` 确保四机 GPU 进程归零且空闲 `MemAvailable >= 110 GiB`（硬门 `>= 30 GiB`）。

---

## 40.1 原始权重准备（按 `DEPLOY_MODE` 三选一，仅 `node1` 存放）

`node2..node4` **不需要存放原始 HF 权重**，全部由导出与预分发阶段经 200G CX7 流式分发。在 `node1` 上按 `site/site.env` 选定的 `DEPLOY_MODE` 准备原始权重（`v2.7.0` 起可选无审核权重由 **MOSS-AI** 接棒已退役的 MoonMath）：

| `DEPLOY_MODE` | `node1` 备料动作 | 备注 |
|---|---|---|
| **`official`**（默认，仅原版） | 常规拉取 `deepseek-ai/DeepSeek-V4.1-Flash-1214`（修订 `8108c1f4…`）全部 48 片至 `$CHECKPOINT_DIR` | 约 475 GiB；若在线服务运行期间下载，须用 `POSIX_FADV_DONTNEED` + `MemoryMax=2200M`（见 [docs/70 §70.8.1](70-troubleshooting.md)） |
| **`moss`**（仅无审核） | 无底本则常规拉取 `MOSS-AI/DeepSeek-V4.1-Flash-1214-Uncensored`（修订 `12b18ae3…`）全部 48 片至 `$CHECKPOINT_DIR`；如已有官方底本则走差量法 | 同上，约 475 GiB |
| **`both`**（双权重都部署） | ① 放官方 48 片底本于 `$OFFICIAL_MODEL_DIR`；<br>② 按 **[docs/45](45-weight-delta-download.md)** 组装 `$MOSS_MODEL_DIR`：**22 片同哈希软链复用 + 23 骨干差异片 HTTP `Range` 仅拉 `1.237 GB` 重建 + 3 片精调 MTP 全片拉 `7.933 GB`**，48/48 整片 SHA256 验收 | 公网总下载仅 **`9.170 GB`**，省去 ~465 GB 流量与 ~290+ GiB `node1` 磁盘空间 |

---

## 40.2 `v2.7.0` 冻结导出参数（16K 闭环 + 80 张投机图）

定义于 [`config/recipe.env`](../config/recipe.env) 的 `EXPORT_FLAGS`：

```bash
--gpus 0 --ranks 4 --roce-ring \
--max-concurrency 32 --prefill-chunk-size 16384 --mtp-draft-tokens 7 \
--speculative-token-capacity 256 --speculative-graph-budget 80 --image-concurrency 4 \
--expert-scale-compression csf --draft-head-quantization nvfp4 --markov-head-quantization fp8 \
--mla-compute-mode bf16 --vocabulary-parallel-sampling --row-shard-prefill --row-shard-attention \
--autotune-effort default --compile-workers 4
```

`v2.7.0` 导出层核心演进：
- **`flashinfer#745`（SM121 分层 MXFP4 DSA 索引器）**：自动打包进导出核心（四秩 SASS 实测 `50` 符号命中 `95` 图），直接拉升 8K–256K Prefill 与长文处理效率；
- **`flashinfer#794`（必带救火 PR）**：`flashinfer main@94cd1e3c` 含 `#784` 会令 `--image-concurrency 4` 的 Vision AOT 导出在 `varlen_attention_out` 处报 `TypeError: plan handle must be an integer, got SymInt` 崩溃；合入 `#794` 后 Vision 4 槽位正常通过（`Compile 29/29`, `Prepare 135/135`）；
- **`recipes#743` + `#756`**：恢复 RoCE ABI-15 融合 mHC post-Y norm（`47` 图，单图最大 `82` 节点）并让 TP4 共享 decode `wq_b/wo_a`，实省 **`371.25 MiB/GPU`**；
- **保护 `$V2/kernels/` 调优缓存**：首次按某套 `flashinfer` / `recipes` 组合执行 `b12x` 80 组调优耗时约 **1.4–2 小时**（源集群 `of1` 实测 `5,068.9 s`）；调优缓存落盘于四机 `$V2/kernels/`（每机约 24–28 GiB），**后续同架构重导或导 MOSS 全热复用 `80/80`（`measured=0, compilations=0`）仅需 25–34 分钟**，严禁误删！

---

## 40.3 执行导出（支持三模式 `--weight official | moss`）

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

# 仅无审核（DEPLOY_MODE=moss）或双权重第二步（须先重新拉起 peers 的 export-join.sh）：
bash "$TP4F_NODE_WORKROOT/replica-kit/tools/export/export-rank0.sh" --weight moss
```

> 若本地模型路径不放在默认 HF 缓存中，可显式追加 `--model-source /abs/path/to/official-1214` 或在 `site/site.env` 设置 `MOSS_MODEL_DIR`；切勿使用旧别名 `deepseek-v4.1-flash`。

`export-rank0.sh` 内建 4 道前置护栏（任一不满足即拒绝执行，退出码 2）：
- **A1 内存门**：`MemAvailable >= 30 GiB`（停服态建议 `>= 110 GiB`；导出峰值四机最低 `MemAvailable` 实测仍保留 **`26.90–27.64 GiB`**）；
- **A2 磁盘门**：`$TP4F_NODE_WORKROOT` 所在本地 NVMe 可用空间 `>= 600 GB`；
- **A3 GPU 净空门**：`nvidia-smi` 已用显存 `<= 10 MiB`；
- **A4 服务停机门**：`$TP4F_API_URL/health` 必须不可达（严禁服务在线时导出）。

### 导出耗时与签名公钥同步

- **参考耗时**（源集群 `v2.7.0` 实测）：
  - 热 `b12x` 缓存（`80/80` 命中，`measured=0, compilations=0`）：Official **`2,065.56 s`（34.4 min）**，MOSS **`1,519.8 s`（25m20s）**；
  - 首次冷 `b12x` 调优（`0/80` 命中）：约 **85–120 分钟**（源集群 `of1` 实测 `5,068.9 s`）。
- **开发签名公钥同步**：首次导出在 rank 0 生成 `$V2/config/development-publisher.json` 与 `trust.toml`，务必同步到 `node2..node4` 的 `$V2/config/`，并把公钥 SHA256 指纹写入 `site/site.env` 的 `PUBLISHER_FINGERPRINT`。
- 将生成的实际核心目录名写入 `site/site.env` 的 `OFFICIAL_CORE_NAME` 与（如启用）`MOSS_CORE_NAME`。

---

## 40.4 必做：CX7 预分发（`--stage-only --tensor-parallel 4`）与验签

**严禁跳过预分发直接在生产启动时跨 CX7 分发大核心**（源集群实测在线直接分发曾触发 `invalid or duplicate core source channel` 退出 1）。正确流程：

```bash
# ① 四机空闲态执行预分发（--stage-only 必须显式带 --tensor-parallel 4，且此阶段不传 --rendezvous-token-file）
bash tools/boot/boot-cluster.sh.template prestage --weight official
# 如 DEPLOY_MODE=both，对 moss 同样执行：
bash tools/boot/boot-cluster.sh.template prestage --weight moss
```

预分发完成后：
1. 在 4 台节点分别用 `$V2/bin/flare inspect` 核对本地入口 `model.safetensors` 的签名、`entrySha256`、`signedCoreId`、`visionSlots=4`、`steering=False`、`chunk=16384` 与 `tp=world=4`；
2. 注意 rank 0 与 ranks 1–3 的生成目录名通常会相差 1–2 分钟（如源集群 Official 为 `0755 / 0757`，MOSS 为 `1112 / 1114`），将 4 条实测路径记录进 `deploy/state.json` 的 `rankEntryPaths`，后续统一带 `--prestaged` 零网络传输本地启动。

---

## 40.5 推荐：四秩 cubin SASS 双读审计（`v2.7.0` 全指标）

每次升级 `flashinfer` 或 `recipes` 导出新核心后，在转正前对四秩核心内的编译图做机器码抽查（源集群 `v2.7.0` Official 与 MOSS 4/4 **逐项完全一致**通过）：
- **每秩图数**：**`135`**（含 `80` 张 packed-speculative + `15` 张 `RoceRing`/`Ring2` prefill）；
- **`#540` SWA32 安全核验**：全部 `17` 个 MLA 函数中 `11` 个单生产者 SWA32（**`272`** 节点）均在 `mbarrier` 首次等待前完成 Warp-9 分流，杜绝死锁；
- **`#459 / #743` 覆盖**：`RoceOneshotMhcPostYNorm` 覆盖 **`47`** 张图（单图最大 **`82`** 节点）；
- **`#969` PDL 边**：总计 **`78,222`** 条硬件 PDL 边覆盖 **`114`** 张图（较 `v2.6.0` `66,560` 条继续扩容）；
- **`#745` DSA 索引器**：`MultiQueryHierarchicalMXFP4` 命中 **`50`** 符号、覆盖 **`95`** 张图；
- **`#746` 实测注记**：TP4 64/16-head 下为 **`0` 符号 / `0` 图**（仅 TP3 24-head 路径触发，属预期）。

## 40.6 旧核心清理纪律

清理旧版核心释放 NVMe 时务必遵守三检：① 四机 `lsof` 与 `/proc/*/maps` 引用数为 `0`；② 与现役核心零硬链 inode 重叠，**绝不触碰 `$V2/kernels/`**；③ 若 `DEPLOY_MODE=both` 使用了 [docs/45](45-weight-delta-download.md) 软链复用，严禁删除被软链指向的 `$OFFICIAL_MODEL_DIR` 原始分片。

---

下一章：[docs/50 — 单端口双权重、94820e10 加密握手、2G 盘缓压测与 systemd 部署](50-deploy.md)。
