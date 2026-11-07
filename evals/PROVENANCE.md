# 题集与黄金集来源（PROVENANCE）

| 文件 | 内容 | 来源 | 许可 |
|---|---|---|---|
| `golden/golden-v1.1.jsonl` | 300 题金集（public 200/private 100；v1.1 为评分修复版） | 源集群 20261105-evaluation-system 自建 | 本站 MIT |
| `golden/canary.jsonl` | 50 条金丝雀快筛题 | 同上 | 本站 MIT |
| `../tools/gate/qeval_tasks.py` | qeval 75 题+checker（六类：code/json/math/reason/format/prose） | vendored from knapcio/GLM-5.3-Flash-4x-DGX-Spark-TP4 | MIT（knapcio），文件头保留许可 |
| `../tools/gate/golden-kernel-crossboot-18.json` | eqgate v1 逐字黄金集（18 题，跨靴稳定子集） | 源集群 20261104-upstream-baseline capture | 本站 MIT |
| `../tools/gate/baseline/qeval-official.json` | 官方云 API qeval 实测（71/75，失败集与本地全同） | 源集群 2026-10-30 对官方 API 实测冻结 | 测量产物，可分发 |
| `../tools/gate/baseline/gsm8k-official.raw.jsonl` | 官方云 GSM8K 500 题实测（marker 0.962 / content 0.944） | 同上 | 测量产物，可分发 |
| `../tools/gate/baseline/needle600k-official.json` | 官方云 needle 实测（prompt_tokens 394,714） | 同上 | 测量产物，可分发 |

## GSM8K 数据获取（不随仓库分发）

GSM8K test 集为微软许可数据集（再分发受限）。获取路径二选一：

1. **网盘**（推荐）：本站提供的 `gsm8k_test.jsonl`（已转换为 gsm8k_runner.py 消费格式，8-shot 无需另配）——使用方自守微软许可条款
2. **自行转换**：从官方 `openai/gsm8k` 下载 test split，按 `tools/gate/gsm8k_runner.py` 头注释的字段格式转换为 jsonl，填入 `site/site.env` 的 `GSM8K_DATA`

## eqgate v2 黄金集

v2 语义门黄金集在源集群设备端（capture 20/20 的黄金集）。复刻路径：
1. 服务起好后按 [docs/60](../docs/60-gates.md) §eqgate v2 的 capture 流程自建（N≥3 靴语义稳定）
2. 或等待源集群设备窗口导出后入库（docs/90 §C1 跟踪）
