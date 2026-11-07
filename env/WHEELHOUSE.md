# WHEELHOUSE.md — 离线 wheelhouse 说明

> **网盘分发已取消（2026-11-07）**：全套量具依赖仅 ~60MB，无大件分发需求。
> 在线集群直接 `uv sync --locked`（零下载负担）；无外网集群按下述命令自助生成 wheelhouse
> 并沿内部渠道传入（逐件 SHA256 校验）。

## 生成记录（2026-11-07，源集群 node1，uv 0.13.4 aarch64）

```sh
# 在 node1（联网）执行；产物已生成并验证，下列命令为复现记录
cd <repo>/env
uv lock                                             # aarch64 目标锁（已入库 env/uv.lock）
uv export --format requirements-txt --no-hashes -o req.txt
mkdir -p wheelhouse
uv pip install --python $(which python3) --no-compile --target wheelhouse -r req.txt
(cd wheelhouse && find . -type f \( -name "*.whl" -o -name "*.py" -o -name "*.so" \) -exec sha256sum {} \; | sort -k2 > ../SHA256SUMS.manifest)
tar czf replica-kit-wheelhouse-20261107.tar.gz wheelhouse/ SHA256SUMS.manifest
```

**已验证**：13 包解析 / 12 dist-info / 60MB；离线 `sys.path` 直接导入 numpy 2.5.4、requests 2.34.2、jsonschema 4.26.0 全部成功。

## 使用（复刻集群，无外网）

```sh
# 1. 生成侧（任一有外网的 aarch64 Linux 机器）跑上面「生成记录」的命令得 wheelhouse/ + manifest
# 2. tar czf wheelhouse.tar.gz wheelhouse/ SHA256SUMS.manifest → 沿内部渠道传入集群四机
# 3. 接收侧解包并逐件校验
tar xzf wheelhouse.tar.gz
(cd wheelhouse && sha256sum -c ../SHA256SUMS.manifest --quiet)

# 2. 两种接入方式任选：
#    a) bootstrap-offline.sh（uv venv + uv pip install --offline --find-links wheelhouse）
bash env/bootstrap-offline.sh "$PWD/wheelhouse"
#    b) 零安装直用（量具轻依赖均可）：PYTHONPATH=$PWD/wheelhouse python3 tools/gate/run-gate-v2.sh …
```

## 边界

- wheelhouse 只含量具轻依赖（requests/numpy/jsonschema 链）；导出重栈（torch 2.14.1+cu130、flashinfer git pin `03de0b66`）**不在其中**——导出环境按 [docs/40](../docs/40-build-export.md) §venv 在节点重建（git 依赖无法进 wheelhouse）。
- 依赖升级须：node1 重跑 `uv lock` → 入库 → 重生成 wheelhouse + 清单 → 重新传入集群。
- uv 自身的离线安装：wheelhouse 未含 uv 二进制；无外网节点需随盘带 uv（aarch64 静态二进制，~40MB）或用系统 pip 链。本仓 bootstrap-offline.sh 会提示。
