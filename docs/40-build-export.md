# 40 — 构建与模型导出

> **可信级别**（按小节标注）：
>
> | 小节 | 级别 | 依据 |
> |---|---|---|
> | 40.1 导出环境搭建 | ✅ 已在源集群验证 | 2026-10-27 从零重建手册，venv 与依赖清单两次全链跑通，坑清单逐条实录 |
> | 40.2 首次全量导出 | ✅/⚠️ 混合 | ✅ 命令形态与 flags 冻结原文经源集群多窗实测（2026-11-06 基座定版）；⚠️ 本仓脱敏脚本 `tools/export/export-rank0.sh`、`tools/export/export-join.sh` 未在第二集群复验 |
> | 40.3 增量重导出 | ✅/⚠️ 混合 | ✅ `--reuse-weights` 机制与耗时为源集群 2026-10-30 停服窗实测；⚠️ 六步 SOP 中 `export-incr`/`promote-pkg` 为源集群站点脚本，未随本仓收录（机制在案、可照抄自建） |
> | 40.4 export-econ 四补丁 | ✅/⚠️ 混合 | ✅ 源集群 2026-11-05 停服窗实测 −50.4%；⚠️ 上游未合并（站点例外），econ 工具链产出的包未做过起服验证（等价性已达权重级） |
> | 40.5 包结构与 preseed-cache | ✅ 已在源集群验证 | 2026-10-30 停服窗落地并验证 |
> | 40.6 tier 语义 | ✅ 已在源集群验证 | 基座冻结收据 rebuild 段（2026-11-06） |
> | 40.7 导出后核验 | ✅ 已在源集群验证 | inode 等价量具 2026-11-05 立 |

本章把一个 ~510 GB 的 HF 原始 checkpoint（48 分片）变成四机可起服的 TP4 导出包（约 489 GB）。Flare 是 AOT 预编译栈：**包 = 重新排布的权重 + 编译好的图与 kernel**，不存在"直接吃官方权重"的路径，所以导出是复刻中最贵的一步（首次全量约 36 分钟墙钟 + 489 GB 磁盘/台），也是坑最密的一步。

前置：[docs/30](30-upstream-patches.md) 源码树与补丁已就位；站点配置 `site/site.env` 已通过 `tools/lib/site.sh` 冒烟；四机 `NODE_WORKROOT` 布局见 [docs/50](50-deploy.md) §50.1。

## 40.1 导出环境搭建

### 40.1.1 建 venv（node1 联网装，四机同路径）

venv 约 **6.2 GB**，路径必须四机一致（`$TP4F_NODE_WORKROOT/export-venv`）；peer 的 `PYTHONPATH` 里按同路径解析。

```bash
export PATH="$HOME/.local/bin:$PATH"     # uv 所在
V="$TP4F_NODE_WORKROOT/export-venv"
uv venv --python 3.12 "$V"
# 核心依赖（torch 装到 2.14.1+cu130 一套约 5 GB；版本锚见 config/recipe.env TORCH_VERSION）
uv pip install --python "$V/bin/python" \
  torch numpy protobuf rich transformers huggingface_hub cryptography
# flashinfer：按 fork 的 git pin 装（config/recipe.env FLASHINFER_PIN=03de0b66）
uv pip install --python "$V/bin/python" \
  "flashinfer-python[b12x] @ git+https://github.com/local-inference-lab/flashinfer.git@03de0b663abe8f5dc69d4e10118587ab459b13eb"
```

**`--offline` 不行**：uv 缓存里只有解包归档没有 wheel 索引，`uv pip install --offline torch` 会报 "not found in the cache"。node1 联网直装，装完 rsync 分发。

**heliopause 扩展没有 wheel 索引**：`helios` crate 是 `rlib`，不产出 Python 扩展；只有 `flare_heliopause` 被 ignition 导入。从 uv 解包归档拷进 venv：

```bash
A=~/.cache/uv/archive-v0/<归档哈希>      # 任一含 flare_heliopause 的归档目录
cp -a "$A/flare_heliopause" "$A/flare_heliopause-0.1.0.dist-info" \
  "$V/lib/python3.12/site-packages/"
```

另外 `flashinfer-tip`（git pin 检出，`$TP4F_NODE_WORKROOT/flashinfer-tip`）在导出期经 `PYTHONPATH` 前置于 venv site-packages，与 venv 内 `flashinfer-python[b12x]` 必须同一 pin（03de0b66）。

### 40.1.2 分发三 peer

```bash
source tools/lib/site.sh
SRC="$TP4F_NODE_WORKROOT/upstream-baseline/source"   # 上游源码树（docs/30）
for h in node2 node3 node4; do                       # SSH 别名与 site.env NODES 对齐
  rsync -a --exclude=target --exclude=.git "$SRC/" "$h:$SRC/"        # ~32 MB
  rsync -a "$TP4F_NODE_WORKROOT/export-venv" "$h:$TP4F_NODE_WORKROOT/"  # 6.2 GB
done
```

**peer 还需要 flare 可执行**：导出期 checkpoint ring 走 `flare checkpoint-connect`，peer 侧报 `flare executable is missing` 就是缺它。本仓布局放在 PATH 覆盖的 `$TP4F_NODE_WORKROOT/upstream-baseline/transport-bin/flare`（源集群旧布局为源码树内 `flare/target/release/flare`，等价）；直接拷 agent 安装位 `~/.local/lib/flare-agent/flare` 即可：

```bash
for h in node2 node3 node4; do
  ssh "$h" "mkdir -p $TP4F_NODE_WORKROOT/upstream-baseline/transport-bin && \
    cp ~/.local/lib/flare-agent/flare $TP4F_NODE_WORKROOT/upstream-baseline/transport-bin/flare"
done
```

### 40.1.3 依赖体检（装完立刻做，不要逐个撞）

源集群教训（坑 #9）：第一次完整跑完约 40 分钟调优后，在**最后一步签名发布**才报 `ModuleNotFoundError: No module named 'cryptography'`，GPU 工作全部作废重跑。装完核心依赖立刻做一次全量 import 体检：

```bash
cd "$TP4F_NODE_WORKROOT/upstream-baseline/source"
python3 - <<'PY'
import ast, os, sys, importlib.util
std = set(sys.stdlib_module_names); roots = ["ignition", "heliopause"]; third = set()
for root in roots:
    for dp, _, fs in os.walk(root):
        for f in fs:
            if f.endswith(".py"):
                t = ast.parse(open(os.path.join(dp, f), encoding="utf-8").read())
                for n in ast.walk(t):
                    if isinstance(n, ast.Import):
                        third |= {a.name.split(".")[0] for a in n.names}
                    elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                        third.add(n.module.split(".")[0])
missing = [m for m in sorted(third) if m not in std and m not in roots and importlib.util.find_spec(m) is None]
print("MISSING:", missing)
PY
```

`MISSING` 非空就补装再导出。源集群最终必装清单：`torch numpy protobuf rich transformers huggingface_hub cryptography flashinfer-python[b12x]@03de0b66` + uv 归档里的 `flare_heliopause`（体检时 80 个第三方 import，补装 cryptography 后为空）。

### 40.1.4 坑清单（源集群实录十条）

| # | 症状 | 根因 | 修法 |
|---|---|---|---|
| 1 | `ModuleNotFoundError: rich`（在 display.error 里炸，掩盖真实错误） | venv 缺 CLI 依赖 | 装 rich，否则任何错误都只看到 rich 缺失 |
| 2 | `--no-weights requires an existing blob cache` | 检查的是 `~/.cache/flare/packages/blobs`，实际 blob 在 `~/.cache/flare/blobs` | `ln -s ~/.cache/flare/blobs ~/.cache/flare/packages/blobs` |
| 3 | `requires FlashInfer` | `source_identity()` 用 `find_spec("flashinfer")` 探测 | 按 40.1.1 的 git pin 装 |
| 4 | `No module named 'flare_heliopause'` | 扩展不在 uv 索引里 | 从 uv 解包归档拷（见 40.1.1） |
| 5 | peer: `flare executable is missing` | checkpoint ring 用 `flare checkpoint-connect` | 往 peer 放 flare 二进制（见 40.1.2） |
| 6 | `no local interface holds 0.0.0.0` | `--rendezvous 0.0.0.0` 被当成本地接口名解析 | rank0 绑环网地址（`$TP4F_RENDEZVOUS_ADDR:$TP4F_RENDEZVOUS_PORT`，node1 在链路 4 上的 fabric 地址） |
| 7 | peer 连不上 rendezvous | peer 没有到管理网的路由（只有 QSFP 环网） | join 同样用环网 rendezvous 地址；依赖由 node1 沿环网交付，不走管理网 |
| 8 | `No module named 'transformers'` | engram 表准备要 tokenizer | 装 transformers |
| 9 | 最后一步签名发布才报缺 `cryptography`，GPU 工作全作废 | 依赖缺失藏在签名链路深处 | 先做 40.1.3 全量体检再导出 |
| 10 | `--no-weights requires cached payload <id>.safetensors; export with weights first` | payload blob 名是内容哈希，切块边界来自模型布局；换 plan（并发/chunk/投机宽度/packed）改布局 → 全部 blob 未命中 | `--no-weights` 只适合同 plan 重签包；动图参数必须完整导出 |

## 40.2 首次全量导出

### 40.2.1 分工与工具

- **node1（rank0）发起**：`tools/export/export-rank0.sh`
- **node2..node4 各自 join**：`tools/export/export-join.sh <rank>`（参数 = 本机 rank 1/2/3）

两个脚本都 `source tools/lib/site.sh`；`export-rank0.sh` 额外 `source config/recipe.env`。脚本注入的环境：

| 变量 | 值（本仓布局） |
|---|---|
| `PYTHONPATH` | `$NODE_WORKROOT/upstream-baseline/dist : $NODE_WORKROOT/flashinfer-tip : export-venv 的 site-packages` |
| `PATH` | 前置 `upstream-baseline/transport-bin` 与 `upstream-baseline/dist` |
| `B12X_ROCE_GID_INDEX` | `$TP4F_ROCE_GID_INDEX`（site.env，上游硬默认 3；换核后必须 `show_gids` 复核，见 docs/70） |
| 工作目录 | `upstream-baseline/source` |

rank0 执行的核心命令形态（`tools/export/export-rank0.sh`）：

```bash
python -m ignition export "$TP4F_CHECKPOINT_DIR" \
  --rendezvous "${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT}" \
  $EXPORT_FLAGS
```

peer 侧（`tools/export/export-join.sh`）：

```bash
python -m ignition join "${TP4F_RENDEZVOUS_ADDR}:${TP4F_RENDEZVOUS_PORT}" \
  --rank 1 --ranks 4 --gpu 0     # rank = 1/2/3 按本机序
```

### 40.2.2 EXPORT_FLAGS：冻结原文

**flags 不写在脚本里**，由 `config/recipe.env` 的 `EXPORT_FLAGS` 注入（复刻者一般不改；改动 = 新配方，须走 [docs/80](80-versioning.md) 定版流程并重导出 tier C）。冻结原文（2026-11-06 基座收据 rebuild 段逐字）：

```bash
--ranks 4 --roce-ring --gpus 0 --max-concurrency 32 --image-concurrency 4 \
--prefill-chunk-size 8192 --mtp-draft-tokens 5 --expert-scale-compression native \
--prompt-logprobs --markov-head-quantization fp8 --vocabulary-parallel-sampling
```

其中 `--markov-head-quantization fp8` 与 `--vocabulary-parallel-sampling` 两项是冻结基座相对早期现场脚本（export-rank0-03 时代）的**差异项**，以基座收据 rebuild 段为准。历史命令里的 `--speculative-token-capacity 128 --packed-verification --expert-scale-compression csf --max-concurrency 16 --prefill-chunk-size 4096` 等取值属旧代配方，已废弃，勿混用。

产物落点：脚本不带 `--output`，导出产物是 ignition 的**包缓存条目**（`~/.cache/flare/packages/models/1017/<包名>` 形态，源集群现役包 `gb10-tp4-202611051842` 即在此），起服前按 40.7 的 promote 语义处理，**不要 `mv` 走**（见 40.3 纪律）。

### 40.2.3 阶段耗时参考（源集群全量实测）

| 阶段 | 耗时 |
|---|---|
| Wait for tensor-parallel hosts | ~1 s |
| Load weights（157 GB 物理读） | 58–66 s |
| Allocate model state and collectives | 115–142 s |
| Construct graph catalog | 百级图量（图数随 plan 变化） |
| Prepare and tune kernels | ~320–331 s |
| Compile model forwards | ~30 s |
| Export native packages（写包） | 1254–1343 s（econ 后 622.9 s，见 40.4） |
| **全程墙钟** | **全量 35 min 56 s / 增量 17 min 56 s** |

时间大头是**写 489 GB**（约 10 分钟）+ 编译调优（约 7 分钟）。起服时 node1→peer 的分发另计，preseed 可消（40.5）。

## 40.3 增量重导出与判定表

### 40.3.1 先判断：这次到底要不要重导出

| 改动类型 | 要做的事 | 要不要重导出 |
|---|---|---|
| Rust 运行时（调度/API/协议/前端解析） | 重编 `flare` 二进制 → 四机同步 → 重启 | **不要**（tier B，见 40.6） |
| 启动参数（`--memory-limit`、prefix cache、端口） | 改 boot 入口 → 重启 | **不要** |
| 并发数 / prefill chunk / 投机宽度 / packed verification / `--expert-scale-compression` / engram 配置 / 准备期 Python | 重导出 | **要**（tier C，同 plan 可增量） |
| 换 checkpoint（换权重） | 重导出且必须 `--full` | **要**（tier C 全量） |

### 40.3.2 `--reuse-weights` 机制（源：heliopause/src/export/weight_reuse.rs）

- 缓存里解析**默认模型版本**（`<cache>/packages/models/1017/<rev>` + `refs/1017` 指针），按新 plan 引用的每个 `payload_id` 查缓存 payload 存储；命中后新包**硬链**到缓存 payload。
- 同 plan 重导出：**不重写 476 G、不重哈希、零新增空间**；实测权重 inode 完全相同、仅 `deployments/` 图与清单重新生成（见 40.7）。
- 布局一变（plan 变）→ payload id 不匹配 → 报 `--reuse-weights is missing cached payload <id>`，此时必须 `--full`。
- 缓存形态：`~/.cache/flare/packages/` 下 `blobs/`（489 G，内容寻址载荷，复用基础）+ `models/1017/<rev>/`（条目，仅几十 MB，硬链到 blobs）+ `refs/1017`（默认版本指针）。只要 `blobs/` 与 `refs/1017` 在位，同 plan 重导出就能命中。
- **历史坑**：早期版本起服会整体删除复用缓存（"removed superseded"），该行为已由上游 PR #147 修复并并入基座（驱逐跳过 blobs/models/refs 等七项）；救急手工件 `cache-protect.sh save|restore`（源集群站点件，未随本仓收录）仍可用于手工 restore。

### 40.3.3 重导出六步 SOP（⚠️ 部分步骤依赖源集群站点脚本）

```bash
# ① 摘 autoheal（防旧 runtime 抢起服务：GPU 持有冲突 + 吃掉 MemAvailable），记录回装时刻
crontab -l | sed 's|^\(.*autoheal.*\)$|# \1|' | crontab -

# ② 整组停止（导出占满四机 GPU；STOP 纪律见 docs/50 §50.5）
"$TP4F_NODE_WORKROOT/dist-current/flare" orbit stop "$TP4F_ORBIT_CLUSTER"

# ③ 源码/二进制同步（本次改了代码时）；ignition / helios / heliopause 三段 digest 四机必须全等
for h in node2 node3 node4; do
  rsync -a --exclude=target --exclude=.git "$SRC/" "$h:$SRC/"
done

# ④ 导出（缓存默认版本在位 = 同 plan 增量，约 18 分钟；plan 变了必须 --full，约 36 分钟）
#    源集群站点件为 bin/export-incr.sh [--full]；本仓等价形态 = tools/export/export-rank0.sh
#    + 缓存在位时追加 --reuse-weights（机制见 40.3.2；站点件未随本仓收录，可自建）
bash tools/export/export-rank0.sh

# ⑤ 提升为可起服形态（硬链提升并保留缓存条目；禁 mv，见 40.7）
#    源集群站点件为 bin/promote-pkg.sh <缓存条目> <包名> <serve 名>；本仓未收录，可按 cp -al 自建

# ⑥ 起服 + 验收（docs/50 §50.2 / docs/60）；收尾：autoheal 指向新 boot 入口并回装（复核活跃行=1）
```

### 40.3.4 九条纪律（每次必查）

1. **plan 变了必须 `--full`**——`--reuse-weights` 按 payload id 复用，布局一变就报 missing cached payload。
2. **缓存仍在位**：`ls ~/.cache/flare/packages/` 应有 `blobs models refs`；不在了就接受全量，或手工 restore 救急。
3. **硬链包必须整组删**：`pkg-master/<名>` 与 `pkg-serve/serve-<x>` 共享 inode，删其中一个不释放空间。
4. **peer 清理只删旧 revision**：`models/1017/` 下先用 `lsof` 确认 rank 在用哪个，只删其余。
5. **收尾顺手清 peer 历史 `models/1017/<旧rev>`**（保留最新），否则会堆积到 TB 级/台（源集群实测堆到过 1.8 T/台）。
6. **导出产物不要 `mv` 走**——用 promote 硬链提升，缓存才能留给下次复用（`mv` 后缓存无默认版本，下次必全量）。
7. **验收量具独占窗口**：跑前 `free -h` + 确认无活动请求；c1 跨时段可漂 ~5%，对比必须同窗配对。
8. **pr64k 必验 `cached_tokens==0`**（冷口径），否则测到的是缓存命中。
9. **逐字节等价核验走 inode/权重语义**：包内 `graphs.safetensors` 每次编译捕获都会变，全树 sha 相等不可作量具；用 (dev, ino, size) 先比、仅异 inode 再 sha256（见 40.7）。

## 40.4 export-econ 四补丁（可选优化；站点例外）

### 40.4.1 适用条件

四份上游 open PR 合并进导出工具链后实测 **Export native packages 1254.6 s → 622.9 s（−50.4%）**，磁盘实增约 60 MiB/包（硬链）；`--reuse-weights` 段 287.9 → 266.4 s。分阶段：Receive 132.6→92.2 s；Assemble 325.0→246.6 s；新增并行预哈希 53.7 s（523.3 GB / 8 workers，替代逐秩校验约 360 s→0）；shared 249.1→39.7 s。

| 补丁 | 内容 | 来源 | 状态 |
|---|---|---|---|
| #124 | 包载荷并行 worker 哈希+发布 | fork PR（未合并） | 站点例外 |
| #157 | Engram 平面并行 reader 哈希 | fork PR（未合并） | 站点例外 |
| #125 | 接收载荷以硬链进包缓存（替代复制） | fork PR（未合并） | 站点例外 |
| #209 | 签名载荷单次哈希 + 未变 wrapper 硬链 | NVIDIA open PR | 站点例外 |

补丁文件在本仓 `patches/export-econ/{124,157,125,209}.patch`，元数据（head/base SHA、patch SHA256、增删行数）见 `patches/export-econ/provenance.json`。上游合并后应切官方实现、退役本组补丁。仍大的环节：Prepare and tune kernels ~321 s（上游 #122 compile headroom 候选，未采纳）。

### 40.4.2 用法

```bash
cd "$TP4F_NODE_WORKROOT/upstream-baseline/source"
git apply "$TP4F_REPO_ROOT/patches/export-econ/124.patch"
git apply "$TP4F_REPO_ROOT/patches/export-econ/157.patch"
git apply "$TP4F_REPO_ROOT/patches/export-econ/125.patch"
git apply "$TP4F_REPO_ROOT/patches/export-econ/209.patch"
# → 重编 heliopause 扩展与 flare（构建链见 docs/30 与 tools/export/build_runtime.py）
# → 产物 dist 目录必须保持 maturin 包布局（见下方坑）
# → 导出期 PYTHONPATH 将该 dist 置于最前（export-rank0.sh 布局中即替换 upstream-baseline/dist 位）
# → peer 先 rsync source/，保持 source identity 一致后再 join
```

**两个坑**：

1. **包布局必须是 maturin 包目录** `dist-export-econ/flare_heliopause/{__init__.py, flare_heliopause.so}`；只放裸 `.so` 会 `ImportError: cannot import name 'flare_heliopause'`（ignition 的包存储导入的是包名）。`tools/export/build_runtime.py` 的产物布局（§40.7）已是正确形态，照抄即可。
2. `B12X_ROCE_GID_INDEX` 与主链路一致（`$TP4F_ROCE_GID_INDEX`，上游硬默认 3），由 `tools/lib/site.sh` 注入，不要手写死。

**注意边界**：econ 只换**导出工具链**（导出期 PYTHONPATH），服务运行时（`dist-current/flare`）不变；econ 工具链产出的包在源集群尚未做过起服验证（等价性已达权重级），复刻集群若采纳，起服后按 [docs/60](60-gates.md) 完整过门。

## 40.5 包结构与 preseed-cache

### 40.5.1 全量包结构（489 GB）

| 组成 | 大小 | 说明 |
|---|---|---|
| `weights/tp4` | 297 G | 按 TP4 重新切分的权重分片 |
| `weights/engram-0/-1-weights` | 184 G | Engram 表（专家权重） |
| engram scales | 5.8 G | 常驻缩放因子 |
| `deployments/<id>/rank-0..3` | 3.8 G | 编译图 + 调优 kernel + 初始内存态（每秩 ~957 M） |
| `model.safetensors` | 43 M | 清单 |

486 G 是**重新排布过的权重本身**，不是"模型 + 缓存"——一个包 = 一份完整模型；真正因编译多出来的只有 `deployments/` 的 3.8 G。

### 40.5.2 preseed：起服分发从 16 分钟到 50 秒

源集群实测推翻了"瓶颈是 ring 传输"的初始假设：起服日志 185 条 `sending` **全部发给 node1 自己**（包目录 → 本机缓存目录的同盘拷贝）。而缓存目录名**完全可预测**（`flare/src/orbit/grant.rs` 的 `complete_directory` = `<deployment id>-<model.safetensors 字节数>`），两个字段起服前都读得到；且 `have()` 判据极宽松——"是普通文件 + 大小匹配"，硬链完全等价。于是起服前一行预置：

```bash
ENTRY="$PKG_SERVE_DIR"                                  # 当前包目录（promote 后的起服位）
ID=$(ls -1 "$ENTRY/deployments" | head -1)              # deployment id
LEN=$(stat -c %s "$ENTRY/model.safetensors")            # 清单字节数
DST="$HOME/.cache/flare/packages/${ID}-${LEN}"
[ -e "$DST" ] || cp -alT "$ENTRY" "$DST"                # 硬链，489 GB 零占用、秒级完成
```

实测效果：`sending` 185→0；controller 分发阶段十几分钟→<1 s；起服到 health 200 约 16 分钟→50 s；node1 释放 489 G（硬链后 inode 与包目录相同）。失败或路径算错 → `have()` 照常 miss → 自动回退全量拷贝，无新增风险。

纪律：

- 缓存目录名随 deployment id 变化，**换包后必须重算，脚本不得写死**。
- 硬链预置与 promote 同手法：预置目录、包目录、缓存条目共享 inode，**删除时必须整组删**。
- 源集群站点件 `bin/preseed-cache.sh`（57 行，失败只打印 `PRESEED-WARN` 不影响起服）未随本仓收录；上面四行是其核心形态，boot 流程注入位置见 [docs/50](50-deploy.md) §50.2。

### 40.5.3 health 200 ≠ 全组就绪（毒化事故实录）

源集群首次实测：health 200 后**立即**发推理请求，得到 `RoCE collective on rank 2 timed out waiting for rank 0 … the transport is poisoned`，四机 rank 全部退出——而各 rank 日志都已完成加载。根因：rank0 的 HTTP server 先于四机 collective 握手可用，此刻发请求会毒化传输层。**health ok 后必须再等 60 s（SETTLE）才发第一个请求**，已固化进源集群 wait-health 链；本仓 `tools/boot/wait_health.sh` 的边界与流程位置见 [docs/50](50-deploy.md) §50.2。

## 40.6 tier 语义表

| tier | 含义 | 动作 | 典型触发 |
|---|---|---|---|
| 无变更 | runtime、包、boot 全同 | 重启即用 | — |
| **tier B** | **换 runtime 不换包**（包沿用；runtime 与包异源为设计内状态，mixed-source by design） | 重编/换 `flare` 二进制与扩展 → 四机同步 → 重启；**不重导出** | 吸收上游、站点补丁、调度层修复 |
| **tier C** | **重导出**（新包） | 按 40.3 判定表执行；换权重必须 `--full` | plan 变、换 checkpoint、准备期 Python 变 |

源集群现役基座即 tier B 实例：runtime `e2ee0ea4…`（由 `b422c57f` 有效源码构建）+ 包 `gb10-tp4-202611051842`（由 `e96d9233` 源码按 §40.2.2 冻结 flags 导出），收据明示 "tier B mixed-source by design; no re-export"。基座无物理旧版可回滚，重建路径 = 固定源码 + `tools/export/build_runtime.py` + 导出 recipe + 收据哈希对账。

## 40.7 导出后核验

### 40.7.1 包级：inode 等价（不要全树 sha）

- **判据**：先比 `(dev, ino, size)` 三元组；全等 = 同一份物理数据，等价成立。仅对异 inode 的文件再比 sha256。
- **允许差异项**：`deployments/<DEP>/rank-N/graphs.safetensors` 与顶层 `model.safetensors`（清单记录新 deployment id）——增量导出本就应重新编译图。
- **为什么**：`graphs.safetensors` 每次编译捕获都变，"全树 sha 相等"永远不成立，不能当量具；权重类文件（`weights/tp4/...`、engram）则应 inode 全等（硬链复用的直接证据）。源集群等价量具 `inode-equivalence.py` 为站点件，未随本仓收录，判据如上自建即可。

### 40.7.2 promote 概念

包缓存条目（`~/.cache/flare/packages/models/1017/<rev>`）**硬链提升**为工作目录的起服位（`pkg-master/<名>` → `$TP4F_NODE_WORKROOT/package-current/（promote-pkg.sh 产物位，boot 模板同源）` 两级，`cp -al`），**保留缓存条目**——下一次同 plan 导出继续命中。禁 `mv`（40.3.4 纪律 6）；硬链包整组删（纪律 3）。

### 40.7.3 runtime 构建核验

`tools/export/build_runtime.py`（tier B 重编 runtime 用）内建断言与落档：

- 起跑前 `MemAvailable ≥ 30 GiB`（与起服等待门同源，见 docs/50 §50.3）；源码 HEAD 匹配期望前缀（冻结值见 `config/recipe.env`）；`git status --porcelain` 必须干净。
- 四段构建（flare / host-tests / phase-ignore-eos / heliopause）逐段落日志，任何一段 rc≠0 即停。
- 产物 `build-runtime/dist/`：`flare` + `flare_heliopause.so` + `flare_heliopause/{__init__.py, flare_heliopause.so}`（maturin 包布局，40.4.2 坑 1 的正解形态）；`build-results.json` 记录各二进制 SHA256——对齐验收时与 `config/recipe.env` 的 `RUNTIME_SHA256` 锚核对。

构建后的快速短验（health、qeval/eqgate/needle/golden 五步）用 `tools/export/validate-runtime.sh`，判定标准见 [docs/60](60-gates.md)。

---

下一章：[docs/50 — 部署与启动](50-deploy.md)。
