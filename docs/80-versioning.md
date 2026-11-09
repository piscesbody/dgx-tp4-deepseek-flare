# 80 — 版本管理 main 线

> 可信级别：✅ 机制沿用源集群已验证的冻结收据模式（dgx-base-freeze-v1）并扩展。

## 设计目标

本仓库自身就是「配方的唯一事实源」：main 分支常驻**当前现役配方**，每次源集群发新版本/优化都按标准五步序列入库；复刻集群 `git pull` 后按收据对齐即可。

## 核心机制

### 1. 版本收据（releases/）

每个定版一份数字收据，**不可变**（字节冻结；勘误只追加 `errata` 字段）：

```
releases/
├── CURRENT.json                 # 指针：当前定版 + 摘要（唯一可变文件）
├── index.md                     # 各代索引表
├── 2026-11-06-base-e2ee0ea4/    # 首代：receipt.json + evidence/
└── archive/                     # 两代之前的旧收据（字节不动地移入）
```

收据 schema `dgx-tp4-release-v2`（扩展自源集群 dgx-base-freeze-v1，去除设备私有路径）：

| 段 | 字段 |
|---|---|
| 顶层 | `schema` `version` `releasedAt` `status`(FROZEN/SUPERSEDED/RC) |
| `lineage` | 上游 main SHA、补丁清单（文件名+SHA256）、有效源码 commit |
| `artifacts` | runtime/heliopause/boot/package 各 SHA256、导出 flags 原文 |
| `quality` | golden/qeval/eqgate/needle/GSM8K/P1-v2 数字与判定时间 |
| `perf` | prefill 四档、decode 矩阵节选、c1Geo（附取数口径与时间戳） |
| `environment` | uv.lock SHA256、内核/固件/BIOS/频率锚 |
| `promotion` | 授权人、evidence 指针、tag 名、CHANGELOG 条目 |

### 2. CURRENT.json 指针

```json
{
  "version": "v1.0.0-rc",
  "releasedAt": "2026-11-07T…+08:00",
  "receipt": "releases/2026-11-06-base-e2ee0ea4/receipt.json",
  "previous": null,
  "tag": "v1.0.0-rc",
  "summaryZh": "首版 rc：基座冻结 + 短验/P1-v2 定版数字",
  "summaryEn": "First release candidate: frozen base with short-validation + P1-v2 numbers"
}
```

README 版本卡与成果表必须与 CURRENT.json 指向的收据一致——`tools/lib/selfcheck.sh` 自动比对版本号，数字漂移在人工复核时对照收据核查。

### 3. 版本号约定

- 首版 `v1.0.0-rc` → soak 达标并经所有者批准 promotion 后升 `v1.0.0`
- 后续：配方不变仅修复文档 → 补丁号；runtime/包/flags 变化 → 次版本号；架构级变化 → 主版本号
- tag 一律 annotated；同日再冻结加序号（`2026.11.06-2`）
- 收据目录名：`<定版日期>-<主题>-<runtime SHA 前 8>`

## 五步定版序列（一个逻辑单元，不拆散）

1. **docs 更新**：受影响章节 + README 版本卡/成果表
2. **releases/**：新代目录 `receipt.json` + `evidence/`（门成果摘要 JSON）
3. **CURRENT.json**：指针更新（`previous` 指向旧代）
4. **CHANGELOG.md**：Unreleased → 版本号+日期；另开新 Unreleased
5. **tag**：`git tag -a vX.Y.Z -m "…"`

五步一个 commit（或一个 PR）。旧收据移 archive/ 时单独一个 commit（纯移动，字节不动）。

## 两代保留

- `releases/` 常驻最近**两代**完整目录；更早移入 `releases/archive/`
- 所有历史代随 tag 永久可追溯；收据一经定版 immutable

## 表述纪律（继承源集群版本治理）

- 性能表述只许两种：「较上代 +X%」或「距硬件极限差 X%」
- 不得把单项优化百分比相加充当总增幅；总增幅必须直接实测 `S(final)/S0 − 1`
- 质量门不因性能收益降标
- tier 语义：**B** = 包沿用仅换 runtime（不重导出）；**C** = 配方变（flags/权重）须重导出

## 新版本进 main 的检查单

```bash
# 提交前（五步齐后）
bash tools/lib/selfcheck.sh            # 语法+黑名单+CRLF+README↔CURRENT 一致性
python tools/lib/check-release.py      # 收据链只读校验（退出码见脚本头；v1.1.0 及更早走 legacy 降级）
git add -A && git commit -m "release: vX.Y.Z …" && git tag -a vX.Y.Z -m "…"
```

`check-release.py` 覆盖：CURRENT ↔ 收据版本一致、schema 白名单（`dgx-tp4-release-v2`）、收据存在且路径限定在 `releases/` 下、runtimeSHA256 与 `config/recipe.env` 对账、tag 为 annotated 且与版本一致、README 版本号、previous 指针。v1.2.0 起收据须含 `artifacts`/`quality`/`perf`/`environment`/`promotion` 五段。

**v1.2.0 起发布必须带 `--require-strict`**：收据若仍是旧结构或五段不齐，直接失败（退出码 6），预期输出照抄下面两条之一：

```text
[FAIL] --require-strict 失败：v1.1.0 是历史收据结构（低于分界 v1.2.0），缺 artifacts、quality、perf、environment；发布断言不接受 legacy
退出码=6（对照脚本头部退出码表）
```

```text
[FAIL] 新结构收据缺段：environment（v1.2.0 起必填：artifacts/quality/perf/environment/promotion）
退出码=6（对照脚本头部退出码表）
```

## 上游前进（flare main 更新时）

按 [30 章 §rebase 预案](30-upstream-patches.md) cherry-pick + range-diff 验证后：
- 包未变 → tier B 沿用，新收据标 `tier: B`
- 导出 flags/权重变化 → tier C 重导出（[40 章](40-build-export.md)）+ 全量质量门

## 开源节奏

本地 main 即事实源；**push GitHub 须所有者明示授权**，授权前执行：

```bash
bash tools/lib/selfcheck.sh    # 黑名单终扫
# 人工复核 docs/90 §敏感物清单 → 所有者批准 → git push
```
