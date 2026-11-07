# WHEELHOUSE.md — 离线 wheelhouse 分发说明

## 形态（网盘侧）

```
<网盘>/dgx-tp4-wheelhouse/
├── replica-kit-wheelhouse-20261107.tar.gz   # 含 wheelhouse/（已安装形态）+ SHA256SUMS.manifest
│                                            # tar sha256: ce60d5c8ea1f35219f71ba0478a5fa3c4895063d241082d5c43f669e23685477
└── gsm8k_test.jsonl                          # sha256: 3730d312f6e3440559ace48831e51066acaca737f6eabec99bccb9e4b3c39d14
                                             # （微软许可数据集：使用方自守条款，不入 git 仓库）
```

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
# 1. 网盘拷入 tar，沿 QSFP 分发到四机（逐件 sha256sum -c 校验）
tar xzf replica-kit-wheelhouse-20261107.tar.gz
(cd wheelhouse && sha256sum -c ../SHA256SUMS.manifest --quiet)

# 2. 两种接入方式任选：
#    a) bootstrap-offline.sh（uv venv + uv pip install --offline --find-links wheelhouse）
bash env/bootstrap-offline.sh "$PWD/wheelhouse"
#    b) 零安装直用（量具轻依赖均可）：PYTHONPATH=$PWD/wheelhouse python3 tools/gate/run-gate-v2.sh …
```

## 边界

- wheelhouse 只含量具轻依赖（requests/numpy/jsonschema 链）；导出重栈（torch 2.14.1+cu130、flashinfer git pin `03de0b66`）**不在其中**——导出环境按 [docs/40](../docs/40-build-export.md) §venv 在节点重建（git 依赖无法进 wheelhouse）。
- 依赖升级须：node1 重跑 `uv lock` → 入库 → 重生成 wheelhouse + 清单 → 重传网盘。
- uv 自身的离线安装：wheelhouse 未含 uv 二进制；无外网节点需随盘带 uv（aarch64 静态二进制，~40MB）或用系统 pip 链。本仓 bootstrap-offline.sh 会提示。
