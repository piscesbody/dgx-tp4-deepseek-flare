# env/ — uv 环境方案

| 文件 | 职责 |
|---|---|
| `pyproject.toml` | 量具轻依赖（requests/numpy/jsonschema）；导出重栈为独立组说明 |
| `uv.lock` | **待源集群 node1 生成后入库**（Windows 生成的 aarch64 目标 lock 无效；生成命令见 WHEELHOUSE.md） |
| `bootstrap.sh` | 有外网节点：装 uv → `uv sync --locked` |
| `bootstrap-offline.sh` | 无外网节点：校验 wheelhouse 清单 → `uv pip install --offline --find-links` |
| `WHEELHOUSE.md` | 网盘 wheelhouse 形态、生成规范（占位，设备窗口补真实命令） |

**注意**：uv.lock 当前不存在是**预期状态**（首版 rc 已知项，登记于 docs/90 待获取清单）。
在 node1 完成生成并入库后，selfcheck 与 README 将不再提示此项。
