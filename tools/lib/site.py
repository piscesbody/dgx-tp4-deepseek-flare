#!/usr/bin/env python3
"""site.py — 站点配置加载器与跨平台 SSH/集群辅助（Python 侧，与 tools/lib/site.sh 同语义）。

用法：
    # 为避开 Python 内置 stdlib `site` 模块，建议通过 importlib.util 加载本文件（示例见 tools/eval_v2/site_adapter.py）
    cfg = load_site()                   # 校验失败抛 SiteConfigError(码 2)

校验规则与 site.sh 完全一致：必填键、CHANGEME/尖括号占位符、RFC5737 文档地址。
导出与 bash 侧相同的规范化键（字典形态，键不含 TP4F_ 前缀），并支持 v2.7 双权重
（official / moss）、94820e10 多机加密握手密钥路径、可选 QSFP 跳板路由、sparkDash 与 sparktop 站点端点。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

PLACEHOLDER = re.compile(r"CHANGEME|<[^>]+>|example\.com")
RFC5737 = re.compile(r"(?:^|\b|://)(192\.0\.2|198\.51\.100|203\.0\.113)\.\d+")
REQUIRED = [
    "NODES",
    "SSH_USER",
    "MGMT_IPS",
    "MASTER_IP",
    "CHECKPOINT_DIR",
    "NODE_WORKROOT",
    "GSM8K_DATA",
]
PRODUCTION_WEIGHTS = ("official", "moss")
DEPLOY_MODES = ("official", "moss", "both")
SSH_OPTS = [
    "-T",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=8",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "ServerAliveInterval=10",
]


class SiteConfigError(SystemExit):
    def __init__(self, msg: str):
        super().__init__(2)
        self.msg = msg


def _parse_env_file(path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r'^([A-Z0-9_]+)=(?:"(.*)"|\'(.*)\'|([^#\s]+))\s*(?:#.*)?$', line)
        if m:
            val = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
            vals[m.group(1)] = val
    return vals


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def load_recipe(recipe_env: str | None = None) -> dict[str, str]:
    p = Path(recipe_env) if recipe_env else repo_root() / "config" / "recipe.env"
    if not p.is_file():
        raise SiteConfigError(f"未找到配方配置 {p}")
    return _parse_env_file(p)


def parse_hop_routes(raw_routes: str) -> tuple[tuple[str, ...], ...]:
    """解析 SSH_HOP_ROUTES（分号分 4 秩，逗号分多跳；空串表示直连 NODES 别名）。"""
    if not raw_routes.strip():
        return ((), (), (), ())
    parts = raw_routes.split(";")
    if len(parts) != 4:
        raise SiteConfigError(f"SSH_HOP_ROUTES 必须包含 4 段（分号分隔），收到 {len(parts)} 段")
    return tuple(tuple(h.strip() for h in part.split(",") if h.strip()) for part in parts)


def load_site(site_env: str | None = None) -> dict:
    root = repo_root()
    site_env = site_env or os.environ.get("TP4F_SITE", str(root / "site" / "site.env"))
    p = Path(site_env)
    if not p.is_file():
        raise SiteConfigError(f"未找到站点配置 {p}（先 cp site/site.env.example site/site.env 并填写）")
    raw = _parse_env_file(p)

    for k in REQUIRED:
        v = raw.get(k, "")
        if not v:
            raise SiteConfigError(f"必填键 {k} 未设置（{p}）")
        if PLACEHOLDER.search(v):
            raise SiteConfigError(f"键 {k} 仍是占位符：{v}")

    for k in ("MGMT_IPS", "MASTER_IP", "RENDEZVOUS_ADDR", "SPARKDASH_URL", "SPARKTOP_HEALTH_URL"):
        v = raw.get(k, "")
        if v and RFC5737.search(v):
            raise SiteConfigError(f"键 {k} 仍为 RFC5737 文档地址，请填本站实际地址")

    nodes = raw["NODES"].split()
    if len(nodes) != 4:
        raise SiteConfigError(f"NODES 必须包含 4 个节点，当前={len(nodes)}")

    deploy_mode = raw.get("DEPLOY_MODE", "official")
    if deploy_mode not in DEPLOY_MODES:
        raise SiteConfigError(f"DEPLOY_MODE 仅支持 {DEPLOY_MODES}，收到：{deploy_mode}")

    if deploy_mode == "official":
        enabled_weights = ("official",)
        active_weight = raw.get("ACTIVE_WEIGHT") or "official"
        if active_weight != "official":
            raise SiteConfigError(f"DEPLOY_MODE=official 不允许 ACTIVE_WEIGHT={active_weight}")
    elif deploy_mode == "moss":
        enabled_weights = ("moss",)
        active_weight = raw.get("ACTIVE_WEIGHT") or "moss"
        if active_weight != "moss":
            raise SiteConfigError(f"DEPLOY_MODE=moss 不允许 ACTIVE_WEIGHT={active_weight}")
    else:
        enabled_weights = PRODUCTION_WEIGHTS
        active_weight = raw.get("ACTIVE_WEIGHT") or "official"
        if active_weight not in PRODUCTION_WEIGHTS:
            raise SiteConfigError(f"ACTIVE_WEIGHT 仅支持 {PRODUCTION_WEIGHTS}，收到：{active_weight}")

    moss_model_dir = raw.get("MOSS_MODEL_DIR") or (raw["CHECKPOINT_DIR"] if deploy_mode == "moss" else "")

    workroot = raw["NODE_WORKROOT"]
    v2_root = raw.get("V2_ROOT") or f"{workroot}/hyperflare-v2"
    prefix_official = raw.get("PREFIX_CACHE_OFFICIAL") or f"{v2_root}/prefix-cache-official"
    prefix_moss = raw.get("PREFIX_CACHE_MOSS") or f"{v2_root}/prefix-cache-moss"
    prefix_by_weight = {"official": prefix_official, "moss": prefix_moss}
    prefix_dir = raw.get("PREFIX_CACHE_DIR") or prefix_by_weight[active_weight]

    raw_rv_token = raw.get("RENDEZVOUS_TOKEN_FILE", "")
    if raw_rv_token.lower() == "none":
        rendezvous_token_file = ""
    elif raw_rv_token:
        rendezvous_token_file = raw_rv_token
    else:
        rendezvous_token_file = f"{v2_root}/config/rendezvous.key"

    api_port = int(raw.get("API_PORT", "8100"))
    cfg = {
        "nodes": nodes,
        "ssh_user": raw["SSH_USER"],
        "mgmt_ips": raw["MGMT_IPS"].split(),
        "master_ip": raw["MASTER_IP"],
        "ssh_hop_routes": parse_hop_routes(raw.get("SSH_HOP_ROUTES", "")),
        "api_port": api_port,
        "api_url": raw.get("API_URL") or f"http://{raw['MASTER_IP']}:{api_port}",
        "node1_hostname": raw.get("NODE1_HOSTNAME", ""),
        "v2_root": v2_root,
        "deploy_mode": deploy_mode,
        "enabled_weights": enabled_weights,
        "active_weight": active_weight,
        "official_core_name": raw.get("OFFICIAL_CORE_NAME", ""),
        "moss_core_name": raw.get("MOSS_CORE_NAME", ""),
        "official_model_dir": raw.get("OFFICIAL_MODEL_DIR") or raw["CHECKPOINT_DIR"],
        "moss_model_dir": moss_model_dir,
        "prefix_cache_official": prefix_official,
        "prefix_cache_moss": prefix_moss,
        "prefix_cache_by_weight": prefix_by_weight,
        "prefix_cache_dir": prefix_dir,
        "prefix_cache_limit": raw.get("PREFIX_CACHE_LIMIT", "100G"),
        "prefix_cache_drain": raw.get("PREFIX_CACHE_DRAIN", "90s"),
        "rendezvous_token_file": rendezvous_token_file,
        "engram_cache_size": raw.get("ENGRAM_CACHE_SIZE", "25GiB"),
        "memory_limit": raw.get("MEMORY_LIMIT", "-10GiB"),
        "core_name": raw.get("CORE_NAME", ""),
        "publisher_fingerprint": raw.get("PUBLISHER_FINGERPRINT", ""),
        "sparkdash_url": raw.get("SPARKDASH_URL", "").rstrip("/"),
        "sparktop_health_url": raw.get("SPARKTOP_HEALTH_URL", ""),
        "eval_wsl_distro": raw.get("EVAL_WSL_DISTRO", ""),
        "fabric_net_base": raw.get("FABRIC_NET_BASE", "10.100"),
        "fabric_ifaces": raw.get("FABRIC_IFACES", "enp1s0f0np0,enp1s0f1np1"),
        "fabric_mtu": int(raw.get("FABRIC_MTU", "9000")),
        "roce_gid_index": int(raw.get("ROCE_GID_INDEX", "3")),
        "rendezvous_addr": raw.get("RENDEZVOUS_ADDR", "10.100.4.1"),
        "rendezvous_port": int(raw.get("RENDEZVOUS_PORT", "29800")),
        "export_rendezvous_port": int(raw.get("EXPORT_RENDEZVOUS_PORT", "29630")),
        "orbit_cluster": raw.get("ORBIT_CLUSTER", "tp4"),
        "checkpoint_dir": raw["CHECKPOINT_DIR"],
        "node_workroot": workroot,
        "gsm8k_data": raw["GSM8K_DATA"],
        "golden_dir": raw.get("GOLDEN_DIR") or f"{workroot}/runs/golden",
    }
    return cfg


def ssh_binary() -> str:
    return shutil.which("ssh") or ("ssh.exe" if os.name == "nt" else "ssh")


def remote_exec(
    cfg: dict,
    rank: int,
    command: str,
    data: bytes | None = None,
    timeout: int = 45,
    check: bool = True,
) -> subprocess.CompletedProcess:
    """按站点配置执行远端命令：配置了 SSH_HOP_ROUTES 时经 node1 沿 QSFP 跳转，否则直连 NODES 别名。"""
    routes = cfg.get("ssh_hop_routes") or ((), (), (), ())
    hops = routes[rank]
    ssh = ssh_binary()
    if hops:
        nested = command
        for hop in reversed(hops):
            nested = shlex.join(["ssh", *SSH_OPTS, hop, nested])
        target = f"{cfg['ssh_user']}@{cfg['master_ip']}"
        cmd = [ssh, *SSH_OPTS, target, nested]
    else:
        target = f"{cfg['ssh_user']}@{cfg['master_ip']}" if rank == 0 else cfg["nodes"][rank]
        cmd = [ssh, *SSH_OPTS, target, command]
    kwargs = {"input": data} if data is not None else {"stdin": subprocess.DEVNULL}
    return subprocess.run(cmd, capture_output=True, timeout=timeout, check=check, **kwargs)


def four_ranks(fn):
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(fn, range(4)))


if __name__ == "__main__":
    try:
        c = load_site()
    except SiteConfigError as e:
        print(f"[site.py] 错误：{e.msg}", file=sys.stderr)
        raise
    for k, v in sorted(c.items()):
        print(f"{k}={v}")
