# patches/v2.7 — Hyperflare v2.7.0 三仓 PR 栈与零业务改动合并参考

`v2.7.0` 保持 **生产代码 0 行站点魔改**：`NVIDIA/hyperflare-inference`、`local-inference-lab/flashinfer` 与 `local-inference-lab/hyperflare-recipes` 三仓均基于 2026-12-27 固定 `main` 提交叠加上游公开 PR，唯一一处跨 PR 合并冲突仅发生在 `hyperflare-inference` 的 `#1503` 与 `#1233` 邻接行（结构并集、零业务逻辑变更）。

> `v2.6.0` 的 1 行 `#[cfg(test)]` 夹具补丁（`patches/v2.6/01-pr1203-cfg-test-fast-bpe.patch`）已因上游 `#1203` 完成干净 rebase 而**正式退役**。

## 1. 三仓锚点与 PR 栈（2026-12-27 封板）

### 1.1 `NVIDIA/hyperflare-inference`

- 基准 `main`：`4264e26a59b5caa3ae2aa060593dd0df33880ec1`（已原生含 `#712/#1118/#1146/#1147/#1178/#1179/#1242/#1327/#1482` 与 `94820e10` 多机强制加密握手）
- 审定合并 HEAD：`9e4db4ff13b0403d9d30cfe6b5dd17eab998e388`（tree `afefe4d451e4bbc7a5a59c1ef08a9a759260ebdf`）
- 抢跑 PR（按合并顺序）：
  1. **`#1503`**（`d848e7dcc31f9c4868c057662ac950e7dbba8b20`）：将复制体积纳入磁盘预留并消除 `O(N^2)` 溢出/稀疏化停顿
  2. **`#1233`**（`dd297c33b50ecee416440cb1f03e6ca640a15bb0`）：以 `MAINTENANCE_IN_FLIGHT = shard::BACKLOG / 2 = 32` 限流服务期淘汰、过期与退役 unlink，根治多机盘缓满容炸服 `#1232`（已在 4 机 2G 盘缓满容 `7.60×` 换血 / `5,291` 条淘汰压测下全绿通过）
  3. **`#1292`**（`e57a98148f972eda683f4dd46b2edd7acd36a0aa`）：GB10 UMA 下强制执行墙钟超时并显式上浮 peer/HCA 错误（修复 `#1287`）
  4. **`#1504`**（`366ecc2785c80c09b5972ea2da9ee8dbb3a28268`）：`poll_ranks` 检查超时前先轮询本机与对端完成队列
  5. **`#1203`**（`8547616115ce74bb56af6ca2d4abb3f4bfcd84b5`）：上游干净 rebase 后的原生 Rust `FastByteLevelBpe`（**0 补丁**，离线 bit-exact `105×–477×`）

### 1.2 `local-inference-lab/flashinfer`

- 基准 `main`：`94cd1e3c7668ce6a44485860697865ec861efbd6`
- 审定合并 HEAD：`e0ef8e4d9534fa5cff35dd1706d61db9c855e76b`（tree `02a99ab9410a1400060be9158b134847ce67295a`）
- 抢跑 PR（**无本地补丁**）：
  1. **`#745`**（`bd1216bac4b18a233e672d2a22679991971b0cc0`）：SM121 分层 MXFP4 DSA 索引器（四秩 SASS 实测 `50` 符号命中 `95` 图）
  2. **`#746`**（`6a7152203ef6821decf3b1eb4484a3c90f9693fc`）：波均衡 H24 prefill Split-KV（**注记**：面向 TP3 24-head 场景；TP4 64/16-head 下四秩 SASS 实测 `0` 符号 / `0` 图，留作代码库齐备但零副作用）
  3. **`#794`（必带救火 PR）**（`6697ea12ce0663355f86738df66a22d59f273ae4`）：允许 `varlen_attention_out` fake op 接受 `SymInt` plan handle，修复主线 `#784` 引入的 Vision AOT 导出崩溃（`TypeError: plan handle must be an integer, got SymInt`）；`test_varlen_contracts.py` `42/42 PASS`。待 `flashinfer main` 正式合并 `#794` 后即可随主线退役

### 1.3 `local-inference-lab/hyperflare-recipes`

- 基准 `main`：`47494bda96d2388df0e2592bbbdd2e01553aed95`
- 审定合并 HEAD：`e66db3c1e6e936405aaf34d264f84e985e0580a3`（tree `16ad033bf91fbadd3ae47a4ed64a5b12dc3428de`）
- 抢跑 PR（**无本地补丁**）：
  1. **`#743`**（`1fb68c6e5a9f242fbb182c6f32a5fe47691ce634`）：恢复 RoCE ABI-15 融合 mHC post-Y norm（四秩 SASS 实测 `47` 图、单图最大 `82` 节点）与 scoped `ScratchArena` MoE `reserve_sms`
  2. **`#756`**（`aa073bbef5d4bc8bfc4d06f995e95afc611c30b8`）：TP4 共享 decode `wq_b` / `wo_a` 权重视图，实省 **`371.25 MiB/GPU`**

## 2. 本目录文件说明：`01-selene-composite-pr1233-on-pr1503.patch`

- **作用对象**：`NVIDIA/hyperflare-inference` 的 `selene/src/composite.rs`
- **背景**：先合并 `#1503` 后再叠加 `#1233` 时，仅在 `selene/src/composite.rs` 的 2 处邻接上下文产生 git 文本冲突（`CompositeStore` 结构字段 / `new()` 初始化中的 `thinning` 与 `expiring` 邻接，以及 `reserve_disk_capture` / `store_excluding_reclaiming_dram_only` 中的 `has_held_spills()` 与 `maintenance_saturated()` 邻接）。
- **解决策略**：严格做**零业务逻辑改动的并集合并**——完整保留 `#1503` 的全部改动与 `#1233` 的全部改动。本文件记录的是 `#1503` 合入后叠加 `#1233` 时 `selene/src/composite.rs` 的准确目标 diff，供 `build-hyperflare-runtime.sh` 在自动 cherry-pick/merge 遇该 2 处冲突时直接套用或供人工复核。
- **单测实证**：`selene` `848 + 4 PASS`、`flare-cli distribution` `68 PASS`、`helios` `1,351 PASS`、`#1203 fast_bpe` bit-exact `105×–477×`。
- **退役条件**：待上游合并 `#1503` 与 `#1233` 后直接删除。
