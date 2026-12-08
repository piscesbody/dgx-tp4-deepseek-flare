# 历史 v1.x 归档补丁（已退役，仅供参考）

本目录保留 `v1.0.0` / `v1.1.0`（2026-11-06 冻结基座）针对旧单仓 `NVIDIA/spark-local-inference@972e28e4` 的历史补丁：

- `host64-only.patch` / `host64-254d0271.patch`：64KiB 宿主页归属修复（已在 Hyperflare v2 上游原生支持）
- `site-cx7-b422c57f.patch`：旧版 `orbit` 架构下 CX7 环网分发修复（v2.0.0 已切换为 `flare run --roce-ring --roce-proxy` + systemd user units）
- `export-econ/{124,125,157,209}.patch`：旧版 `ignition` 导出耗时优化补丁（v2.0.0 已迁移至 `hyperflare-recipes` canonical LCM 导出链）

**v2.0.0 生产部署请使用 `patches/v2/`，切勿将本目录补丁应用于 `NVIDIA/hyperflare-inference`。**
