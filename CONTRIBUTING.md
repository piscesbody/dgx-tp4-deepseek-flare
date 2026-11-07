# 贡献约定（CONTRIBUTING）

本仓库面向 **4×DGX Spark（GB10）集群复刻 DeepSeek V4.1 Flash 1017 × Flare TP4 部署** 的运维与复刻者。

## 仓库结构与职责边界

| 目录 | 职责 |
|---|---|
| `site/` | 复刻者唯一编辑点：站点配置模板、netplan 渲染、节点预检 |
| `config/` | 配方默认值（导出 flags、boot 参数、门阈值）——一般不改 |
| `tools/` | 量具与运维脚本（质量门/性能门/导出/启动/观测），全部由 site.env 驱动 |
| `evals/` | 题集与黄金集（golden 300、qeval 75 等，小文本文件） |
| `patches/` | 上游补丁（host64、站点 CX7、export-econ）以 patch 文件分发 |
| `releases/` | 版本收据（不可变）；CURRENT.json 指向当前定版 |
| `docs/` | 十章操作手册 |
| `env/` | uv 环境方案（pyproject + uv.lock + bootstrap） |

## 提交规范

- 每个 commit 一个逻辑单元；量具改造类 commit 必须在说明中附与原版的差异摘要（只允许路径/地址脱敏差异）。
- 提交前必须本地跑通 `tools/lib/selfcheck.sh`。
- CHANGELOG.md 的 `Unreleased` 节随每个改动同步更新。
- 行尾纪律：仓库强制 LF（.gitattributes）；勿在 Windows 编辑器中改写 *.sh 行尾。

## 敏感物政策（红线）

- 不得提交：私钥/公钥对、known_hosts、token/cookie/口令、真实内网 IP 段与主机名、真实用户家目录路径、官方 API 凭据。
- 站点真值只写 `site/site.env`（gitignored）；入库文件只允许占位符与 RFC 5737 文档地址（192.0.2.x / 198.51.100.x / 203.0.113.x）。
- `config/banned-strings.txt` 是脱敏黑名单，selfcheck 硬门禁；发现新敏感形态先补黑名单再提交。

## 许可

- 本仓库 MIT（见 LICENSE）。
- vendored 内容：qeval 题库（MIT, knapcio）保留原许可头；上游 flare 为 Apache-2.0，补丁文件按原许可分发；GSM8K 数据集不进仓库（许可限制，见 docs/90 与网盘说明）。
