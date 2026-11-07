# 30 — 上游源码与补丁线

> **可信级别（按小节）**
>
> | 小节 | 级别 | 依据 |
> |---|---|---|
> | 30.1 三层身份 | ✅ 已在源集群验证 | 2026-11-06 基座冻结收据（BASE-FREEZE-e2ee0ea4.json）逐项实测；站点补丁四代提交 range-diff 恒等价 |
> | 30.2 补丁适用法 | ✅/⚠️ 混合 | ✅ host64 补丁内容 = 冻结分支已部署提交的等价件，`--stat` 断言有实测基线（6 文件 +265/−75）；⚠️ 站点 CX7 补丁未随本仓 `patches/` 收录独立文件（见 30.2.3，如实登记缺口） |
> | 30.3 runtime 构建 | ✅/⚠️ 混合 | ✅ 四段构建 + SHA 落档为源集群 2026-11-06 全链实测（214/113/184/105 s → `e2ee0ea4` / `24df6e52`）；⚠️ 本仓脱敏脚本未在第二集群复跑 |
> | 30.4 rebase 预案 | ✅ 机制已演练 / ⚠️ 未在第二集群执行 | 步骤来自 2026-11-06 冻结收口 §7；上游增量判读有 `87cc8c1e→972e28e4` 五提交实例 |
> | 30.5 版本锚 | ✅ 已在源集群验证 | `config/recipe.env`（冻结自 BASE-FREEZE 收据） |

本配方跑的**不是"纯上游 flare"**：runtime 由"上游 main + 两件站点补丁"的有效源码构建，包由上一窗导出链产出（tier B，mixed-source by design）。本章讲清三层身份、补丁怎么打、runtime 怎么构建、上游前进时怎么 rebase。

前置：四机平台已对齐（docs/20）、`site/site.env` 已通过 `tools/lib/site.sh` 冒烟、源码树放在 `$TP4F_NODE_WORKROOT/upstream-baseline/source`（四机同路径，导出期四机 digest 必须全等，见 docs/40/50 布局）。

## 30.1 三层身份

| 层 | 冻结身份 | 作用（一句话） |
|---|---|---|
| 上游 main | `972e28e4`（`UPSTREAM_MAIN_SHA`） | flare 官方上游基线：runtime 的全部功能与推理算术 |
| host64 补丁 | 提交 `254d0271`（本仓 `patches/host64-only.patch`） | 64KiB 宿主页归属修复：让导出包能在 64KiB 页平台上加载（docs/20 平台的硬前提） |
| 站点 CX7 补丁 | 提交 `b422c57f`（= 冻结分支 tip = `EFFECTIVE_SOURCE_COMMIT`） | CX7 环网分发可靠性：分发探针、垃圾连接不致命、worker 剪枝、容量按 slots 计——纯上游在本环网无法起服 |

- **为什么必须带站点 CX7**：纯上游基线首次起服在 "Distribute rank packages over CX7" 阶段约 40 s 四秩全退（rank1–3 `package channel ended inside a range`、rank0 `failed to fill whole buffer`）；上游 issue #186 仅一句话提及、无修复。打入站点修复后一次起服成功（v0.9 代起沿用）。
- **分层边界**：host64 只动 `helios/src/runtime_package/host.rs` + `mod.rs`（宿主页映射，无算术/调度改动）；CX7 只动包分发/接入路径（不改推理算术）。两层都保持与上游可 diff。
- **补丁代际**：站点两件随上游前进反复 rebase，提交号逐代更换、内容 range-diff 恒等价——`585159c9` 代 `e38242c7`/`c8192bd4`（=d2c06a45 语义）→ `87cc8c1e` 代 `c54cc440`/`e96d9233` → `972e28e4` 代 `254d0271`/`b422c57f`。**对齐以 `recipe.env` 的 `EFFECTIVE_SOURCE_COMMIT` 为准，不以旧代提交号为准**；判等价用 range-diff（30.2），不用 SHA 相等。

## 30.1.0 上游仓库 clone

```bash
git clone https://github.com/NVIDIA/spark-local-inference.git source
cd source && git switch -c rebase/upstream-972e28e4 972e28e4
# 补丁按序施用（见 30.2）；本仓 patches/ 现含 host64-254d0271.patch 与 site-cx7-b422c57f.patch
```

## 30.2 补丁适用法

### 30.2.1 本仓 patches/ 现状

| 文件 | 格式 | 应用方式 | 目标树 |
|---|---|---|---|
| `patches/host64-only.patch` | plain diff | `git apply` | runtime 源码树（必需） |
| `patches/export-econ/{124,125,157,209}.patch` | mbox（format-patch） | `git am` | 导出工具链树（可选加速，见 docs/40 §40.4） |
| 站点 CX7 补丁 | 无独立文件（提交形态） | cherry-pick，或 `git format-patch` 后 `git am` | runtime 源码树（必需；见 30.2.3） |

- **host64-only.patch 内容**（`git apply --stat` 实测：2 文件 +126/−48）：把宿主页映射从"逐分配 mmap"改为"页粒度归属"——新增 unix 侧 `allocate_host`（`sysconf` 取页大小 → MappedHost 区间按页圆整合并 → `MAP_FIXED_NOREPLACE` 固定地址映射 + 集成 GPU `mlock` 保不换页 + `cuMemHostRegister_v2` 注册 + `host_mappings` 统一持有与逆序释放），并加 `check_host_ranges` 防圆整页覆盖 device/peer 区；**图内记录的逻辑地址不变**。附带 4 个单元测试（如"4 个 4KiB mailbox 共用同一 64KiB 映射"）。同一修复在 v0.23b-k64 交付时曾以 runtime `37629fea` 形态验证过（仅使原包可在 64KiB 加载，无算术/调度改动）。
- **export-econ 四件**：导出耗时优化（并行哈希/接收端免拷贝/签名去重），来源 PR 号、base SHA 与 patch SHA256 记录在 `patches/export-econ/provenance.json`（124/157/125 基于 fork base `a161b17f`，209 基于上游 `0009b89d`）。应用前先对照 `provenance.json` 的 `base_sha` 判适用性；收益与验收见 docs/40 §40.4（站点例外，上游未合并）。

### 30.2.2 应用与验证（runtime 树）

```bash
source tools/lib/site.sh
SRC="$TP4F_NODE_WORKROOT/upstream-baseline/source"    # 上游源码树（布局见 docs/40 §40.1）
cd "$SRC"
git fetch --no-tags origin main
git switch -c rebase/upstream-972e28e4 972e28e4       # 以冻结上游为基
git apply --check "$TP4F_REPO_ROOT/patches/host64-only.patch"
git apply "$TP4F_REPO_ROOT/patches/host64-only.patch"
git add -A && git commit -m "host64: host-page ownership across page granularities"
# 站点 CX7 补丁按 30.2.3 带入（提交形态）
```

验证断言（必过，任一不过即停）：

```bash
git status --porcelain                 # 空（源树干净）
git diff --stat 972e28e4..HEAD         # = 6 files changed, 265 insertions(+), 75 deletions(-)
# 若你持有冻结代分支（b422c57f 可解析），加一道逐 hunk 等价断言：
git range-diff 972e28e4..b422c57f 972e28e4..HEAD    # 期望两行均为 "="
```

- **`--stat` 断言的读法**：6 文件 +265/−75 是 **host64 + CX7 两件合计**；只打 host64 时是 2 文件 +126/−48。凑出 2 文件断言就以为完事 = CX7 不在树里，**不要继续构建**。
- range-diff 是"补丁代际等价"的裁判：它比较"冻结代补丁对"与"你的补丁对"的逐 hunk 内容，两行 `=` 即等价；提交号不同不算问题。

### 30.2.3 站点 CX7 补丁（如实账）

- 该补丁当前以**提交形态**承载于冻结分支（tip `b422c57f`）。本仓 `patches/` 目录**尚未收录其独立 patch 文件**——与 CONTRIBUTING / docs/00 声称的"patches/ 含站点 CX7"存在缺口（截至本版检出），复刻前需补齐或按下述途径获取。
- 获取途径（二选一）：① 从冻结分支导出 `git format-patch -1 b422c57f`（源侧分支 `rebase/upstream-972e28e4`）后 `git am`；② 以你的分支为基，按四项语义（分发探针/垃圾连接容错/worker 剪枝/容量按 slots）重放并接受 30.2.2 的 `--stat` 断言验收。
- 判定"缺它"的最快证据：不带站点补丁起服，约 40 s 在 "Distribute rank packages over CX7" 阶段四秩全退（即 30.1 的两组错误串）。

## 30.3 runtime 构建（tier B：只换 runtime，不重导出）

```bash
source tools/lib/site.sh
python3 tools/export/build_runtime.py \
  --source "$TP4F_NODE_WORKROOT/upstream-baseline/source" \
  --workdir "$TP4F_NODE_WORKROOT" \
  --expected-head b422c57f
```

参数与缺省：

| 参数 | 语义 | 缺省 |
|---|---|---|
| `--source` | 上游源码树（git 工作区；HEAD 必须匹配 `--expected-head` 前缀且树干净，否则中止） | 必填 |
| `--expected-head` | 期望源码 HEAD 前缀 = 冻结 `EFFECTIVE_SOURCE_COMMIT` 前 8 位（`config/recipe.env`）；**rebase 后改传新 tip** | `b422c57f` |
| `--workdir` | 产物根 | site.env `$TP4F_NODE_WORKROOT` |
| `--pyo3-python` | PYO3 构建解释器 | `<workdir>/export-venv/bin/python`（docs/40 §40.1.1） |
| `--old-dist` | 上一代 dist（取 `flare_heliopause/__init__.py`） | `<workdir>/dist-current` |

内建断言与四段构建：

- 起跑断言：`MemAvailable ≥ 30 GiB`（UMA 红线——**服务在线禁止构建**，先停服等释放，见 docs/50 §50.3）；HEAD 前缀匹配；`git status --porcelain` 干净。
- 四段串行（cargo `--offline --locked --release --jobs 2`；单段 2400 s 超时；任一段 rc≠0 即停并落 `build-results.json`）：
  1. `flare-build` —— `flare/Cargo.toml` → `flare` 二进制；
  2. `host-tests` —— `helios` 的 `runtime_package::host::tests`（**host64 补丁的回归门**）；
  3. `phase-ignore-eos` —— 上游 #102 相位测试；
  4. `heliopause-build` —— `heliopause/Cargo.toml` → `libflare_heliopause.so`。
- 源集群同锚参考耗时：**214 / 113（6 passed）/ 184 / 105 秒**。

产物与落档：

- `<workdir>/build-runtime/dist/`：`flare`、`flare_heliopause.so`、`flare_heliopause/{__init__.py, flare_heliopause.so}`。
- `build-results.json`：各段 rc/耗时/日志尾 + 两二进制 SHA256。冻结锚：runtime `e2ee0ea4…`、heliopause `24df6e52…`（完整值见 `config/recipe.env` 与冻结收据）——复刻集群自行构建的 SHA 不要求逐字节相同（工具链/路径差异），以本地 `build-results.json` 与收据落档为准。
- **maturin 目录坑（必读）**：`flare_heliopause` 必须以**包目录**形态交付（`__init__.py` + 内层同名 `.so`）；**裸 `.so` 放顶层会 `ImportError`**。脚本按此形态组装（`__init__.py` 取自 `--old-dist`），所以**首次构建前必须已有可用的旧 dist**：从 venv 的 `flare_heliopause` 包（docs/40 §40.1.1 的 uv 归档拷贝形态）或上一代 `dist-current` 提供；否则在拷贝 `__init__.py` 一步失败。
- 重跑纪律：`build-runtime/dist` 已存在时脚本**拒绝执行**（防覆盖）——换 `--workdir`，或先归档上一轮产物与 `build-results.json` 再清位。
- 产物拷入 `$TP4F_NODE_WORKROOT/dist-current`（服务运行时权威位，docs/50 §50.1），随后走 boot（docs/50）+ 五步短验 `tools/export/validate-runtime.sh`（docs/40 §40.7.3）。

## 30.4 上游前进 rebase 预案

### 30.4.1 先分诊：这次要不要动

```bash
cd "$SRC" && git fetch --no-tags origin main
git rev-list --count 972e28e4..FETCH_HEAD    # 增量计数；0 = 无需动作
git log --oneline 972e28e4..FETCH_HEAD      # 逐提交判读
```

逐提交四问（真例：`87cc8c1e→972e28e4` 五提交，结论"只换 runtime"）：① 是否只动 GLM/Qwen 等非本模型路径？② 是否 `#[cfg(windows)]`？③ 是否仅其他 SoC（如 SM103/GB300）？④ 是否纯文档/流程？——全为"是"即 tier B；触及**包契约**（导出 plan / 权重布局 / Engram 表 / 投机宽度 / prefill chunk / 采样语义）任一项 → tier C。

### 30.4.2 重放站点补丁并断言

```bash
cd "$SRC"
git switch -c "rebase/upstream-$(git rev-parse --short FETCH_HEAD)" FETCH_HEAD
git cherry-pick 254d0271 b422c57f          # 冻结代两站点提交（须可解析；否则按 30.2 用补丁文件）
git range-diff 972e28e4..b422c57f FETCH_HEAD..HEAD   # 必过：两行 "="
git diff --stat FETCH_HEAD..HEAD                     # 必过：6 files changed, 265 insertions(+), 75 deletions(-)
git status --porcelain                               # 必过：空
```

### 30.4.3 构建、判 tier、上线

1. `build_runtime.py --expected-head <新 tip>` 构建新 runtime；SHA 从 `build-results.json` 实测回填（禁手抄），同时更新 `config/recipe.env` 的 `EFFECTIVE_SOURCE_COMMIT`。
2. tier 判定：包契约未变 → **tier B 沿用现包**（收据如实标 mixed-source：包源与 runtime 源不同提交）；任一契约变化 → **tier C 全量重导出**（docs/40 §40.3 判定表 / §40.6 tier 表）。
3. 上线序列：整组精确 STOP（不复用旧 PID/旧窗）→ 新 boot 起服 → `tools/boot/wait_health.sh`（health 200 后**内建 60 s SETTLE 并复验**；持窗翻动 exit 2 = 不当就绪，勿发首个请求）→ 短验（`tools/export/validate-runtime.sh`）→ 性能门 + 完整 P1（docs/60）→ 冻结/定版（docs/80 五步）。
4. 表述纪律：无完整 P1 不称 ALIGNED/晋级；短验通过只记"短验通过"（源集群冻结基座即此口径：SHORT-VALIDATED，promotion none）。

## 30.5 版本锚（config/recipe.env）

| 锚 | 值 |
|---|---|
| `UPSTREAM_MAIN_SHA` | `972e28e44781d8d0c84d70ae434db92c36076a43` |
| `EFFECTIVE_SOURCE_COMMIT` | `b422c57f38d1f38ee6e14a4de1530bdb41caed9a` |
| `RUNTIME_SHA256` | `e2ee0ea4b1c84c259e0458948df4c82eda8fb8fc12a352441ca0722b7f086102` |
| heliopause SHA256（冻结收据） | `24df6e5265b31a084514d6d82060de3ce02feb23073764e7a6cf219c81d767fc` |
| `PACKAGE_NAME` | `gb10-tp4-202611051842`（tier B；包源 `e96d9233`，mixed-source by design） |
| `PACKAGE_PRIMARY_SHA256` | `3150e0f7159d29a360ab6b74e4da0607e0c05e6a9dad54d35aa31ab4fcc7630a` |
| `BOOT_SHA256` | `5b2b577eff429e90f96f647a1d5e63792a5851c82aaab4e51e8afbf1f15b18ca` |
| `FLASHINFER_PIN` / `TORCH_VERSION` | `03de0b66` / `2.14.1+cu130`（导出环境，见 docs/40 §40.1） |

- 锚值是**源集群冻结对照值**：用途是回答"你参照的是哪一代"，不是要求复刻产物逐字节相同。
- `recipe.env` 与 `releases/` 收据必须同步修改（docs/80 五步定版内完成）；README 成果表以 `CURRENT.json` 指向的收据为准。

---

下一章：[docs/40 — 构建与模型导出](40-build-export.md)。

来源：源工单 20261106-freeze-base（BASE-FREEZE-e2ee0ea4.json upstream/base/rebuild 段 + CLOSEOUT §1/§7）、20261104-upstream-baseline/CLOSEOUT.md（CX7 补丁定案：纯上游无法起服）、20261106-upstream-rebase-2/CLOSEOUT.md（五提交增量判读与四段构建实测）、20261105-export-economics（maturin 包布局定案）；补丁内容实读 `patches/host64-only.patch` 与 `patches/export-econ/provenance.json`。
