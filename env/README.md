# env/ — uv 环境方案

| 文件 | 职责 |
|---|---|
| `pyproject.toml` | 量具轻依赖（requests/numpy/jsonschema）；导出重栈为独立组说明 |
| `uv.lock` | ✅ 2026-11-07 已由源集群 node1（aarch64）生成入库（sha256 c5371ab1…d9296d05） |
| `bootstrap.sh` | 有外网节点：装 uv → `uv sync --locked` |
| `bootstrap-offline.sh` | 无外网节点：校验 wheelhouse 清单 → `uv pip install --offline --find-links` |
| `WHEELHOUSE.md` | 离线 wheelhouse 自助生成记录与使用法（2026-11-07 实测命令） |

**历史**：uv.lock 于 2026-11-07 设备窗口生成入库；wheelhouse 同批生成并验证（见 WHEELHOUSE.md）——全套依赖仅 ~60MB，网盘分发已取消，改为自助生成。
