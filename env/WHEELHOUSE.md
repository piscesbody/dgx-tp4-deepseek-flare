# WHEELHOUSE.md — 离线 wheelhouse 分发说明

## 形态（网盘侧）

```
<网盘>/dgx-tp4-wheelhouse/
├── wheelhouse/            # uv 导出的平台 wheel 集（aarch64 linux + 现版本 cpython）
├── SHA256SUMS.manifest    # 逐文件 SHA256 清单
└── uv-installer/          # uv 官方安装脚本/二进制（可选，供无外网节点）
```

## 生成（在源集群 node1，联网窗执行）

```sh
cd <repo>/env
uv lock                                   # 生成 aarch64 linux 目标的 uv.lock（随后入库）
uv export --format requirements-txt --no-dev -o /tmp/req.txt
uv pip compile 是错误路径——直接：
mkdir -p <网盘挂载>/dgx-tp4-wheelhouse/wheelhouse
uv pip install --dry-run --no-sync -r /tmp/req.txt || true
# 官方推荐：用 pip 兼容下载
uv pip download 不存在——用 pip download 或 uv 的 cache 导出，规范命令见下方备注
```

> ⚠️ 生成命令以源集群实际执行为准；本文件首版为占位说明，真实生成脚本在设备窗口
> （第二批任务 1）补齐并回填此处。原则：wheelhouse 覆盖 pyproject 全部运行依赖，
> git 依赖（flashinfer fork）单独以 `git+https://…@03de0b66…` + SHA256 记录。

## 使用（复刻集群，无外网）

```sh
# 1. 网盘拷入 wheelhouse 目录到节点（沿 QSFP 分发到四机，逐件 SHA256 校验）
sha256sum -c SHA256SUMS.manifest

# 2. 节点上（四机同路径）
cd <repo>/env
bash bootstrap-offline.sh /path/to/wheelhouse
```

## 边界

- wheelhouse 只含量具轻依赖；导出重栈（torch/flashinfer）不在其中（见 pyproject 注释与 docs/40）。
- uv.lock 入库后，任何依赖升级须重跑 lock（在源集群）+ wheelhouse 重打包 + 清单更新。
