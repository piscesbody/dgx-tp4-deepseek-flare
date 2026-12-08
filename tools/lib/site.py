#!/usr/bin/env python3
"""site.py — 站点配置加载器（Python 侧，与 tools/lib/site.sh 同语义）。

用法：
    from site import load_site          # 放在 tools/lib/ 并加入 sys.path
    cfg = load_site()                   # 校验失败抛 SiteConfigError(码 2)

校验规则与 site.sh 完全一致：必填键、CHANGEME/尖括号占位符、RFC5737 文档地址。
导出与 bash 侧相同的规范化键（字典形态，键不含 TP4F_ 前缀）。
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

PLACEHOLDER = re.compile(r"CHANGEME|<[^>]+>|example\.com")
RFC5737 = re.compile(r"\b(192\.0\.2|198\.51\.100|203\.0\.113)\.\d+")
REQUIRED = [
    "NODES",
    "SSH_USER",
    "MGMT_IPS",
    "MASTER_IP",
    "CHECKPOINT_DIR",
    "NODE_WORKROOT",
    "GSM8K_DATA",
]


class SiteConfigError(SystemExit):
    def __init__(self, msg: str):
        super().__init__(2)
        self.msg = msg


def _parse_env_file(path: Path) -> dict:
    vals = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r'^([A-Z0-9_]+)=(?:"(.*)"|\'(.*)\'|([^#\s]+))\s*(?:#.*)?$', line)
        if m:
            val = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
            vals[m.group(1)] = val
    return vals


def load_site(site_env: str | None = None) -> dict:
    repo_root = Path(__file__).resolve().parent.parent.parent
    site_env = site_env or os.environ.get("TP4F_SITE", str(repo_root / "site" / "site.env"))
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

    for k in ("MGMT_IPS", "MASTER_IP", "RENDEZVOUS_ADDR"):
        v = raw.get(k, "")
        if v and RFC5737.search(v):
            raise SiteConfigError(f"键 {k} 仍为 RFC5737 文档地址，请填本站实际地址")

    workroot = raw["NODE_WORKROOT"]
    v2_root = raw.get("V2_ROOT") or f"{workroot}/hyperflare-v2"
    cfg = {
        "nodes": raw["NODES"].split(),
        "ssh_user": raw["SSH_USER"],
        "mgmt_ips": raw["MGMT_IPS"].split(),
        "master_ip": raw["MASTER_IP"],
        "api_port": int(raw.get("API_PORT", "8100")),
        "api_url": raw.get("API_URL") or f"http://{raw['MASTER_IP']}:{raw.get('API_PORT', '8100')}",
        "node1_hostname": raw.get("NODE1_HOSTNAME", ""),
        "v2_root": v2_root,
        "prefix_cache_dir": raw.get("PREFIX_CACHE_DIR") or f"{v2_root}/prefix-cache",
        "prefix_cache_limit": raw.get("PREFIX_CACHE_LIMIT", "100G"),
        "prefix_cache_drain": raw.get("PREFIX_CACHE_DRAIN", "90s"),
        "engram_cache_size": raw.get("ENGRAM_CACHE_SIZE", "22GiB"),
        "memory_limit": raw.get("MEMORY_LIMIT", "-10GiB"),
        "core_name": raw.get("CORE_NAME", ""),
        "publisher_fingerprint": raw.get("PUBLISHER_FINGERPRINT", ""),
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


if __name__ == "__main__":
    try:
        c = load_site()
    except SiteConfigError as e:
        print(f"[site.py] 错误：{e.msg}", file=sys.stderr)
        raise
    for k, v in sorted(c.items()):
        print(f"{k}={v}")
