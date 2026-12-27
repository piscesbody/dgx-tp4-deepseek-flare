"""Eval v2 站点适配层：统一通过 tools/lib/site.py、config/recipe.env、config/gate-thresholds.json 与可选 deploy/state.json 注入站点配置。

来源：适配自 dgx-spark-ops/control/site_env.py @ a77afb4 (v2.7.0)
脱敏改造：移除所有硬编码 IP/主机名/用户名/绝对路径，全部改由 site/site.env 驱动（支持 official / moss）。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

def _load_site_lib():
    mod = sys.modules.get("tp4f_site")
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location("tp4f_site", Path(__file__).resolve().parents[1] / "lib" / "site.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["tp4f_site"] = mod
    spec.loader.exec_module(mod)
    return mod

_site = _load_site_lib()
PRODUCTION_WEIGHTS = _site.PRODUCTION_WEIGHTS
SSH_OPTS = _site.SSH_OPTS
four_ranks = _site.four_ranks
load_recipe = _site.load_recipe
load_site = _site.load_site
remote_exec = _site.remote_exec
repo_root = _site.repo_root
ssh_binary = _site.ssh_binary

DEFAULT_EVAL_POLICY = {
    "quality": {
        "seeds": [0, 1],
        "margin": {"qeval": 0.05, "gsm8k": 0.02},
        "truncation": "same per-item budget as cloud, length = wrong, excess count = review",
    },
    "perf": {
        "throughput": {"warnPct": 2, "failPct": 5},
        "latency": {"warnPct": 5, "failPct": 10},
    },
}

CLOUD_QUALITY_REFERENCE = {
    "path": "tools/eval_v2/baselines/official-1214-hf24-t1",
    "officialCloudDate": "2026-12-16",
    "model": "deepseek-flash",
    "thinking": False,
    "temperature": 1.0,
    "top_p": 1.0,
    "topKSent": False,
    "manifestSha256": "dd3d4ca8dbc9b25cd553bcb7bf25e19aaf8e3822d8129b1a5e2fe5a6a29c47f5",
}


def load_policy() -> dict:
    """从 config/gate-thresholds.json 读取 Eval v2 阈值（缺失时回退内置默认值）。"""
    path = repo_root() / "config" / "gate-thresholds.json"
    if path.is_file():
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc.get("eval_v2_policy"), dict):
            return doc["eval_v2_policy"]
    return DEFAULT_EVAL_POLICY


def load_deploy_state() -> dict:
    path = repo_root() / "deploy" / "state.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def build_runtime_state(cfg: dict | None = None, recipe: dict | None = None) -> dict:
    """基于 site/site.env + config/recipe.env + deploy/state.json 组装 Eval v2 运行时元数据视图。"""
    cfg = cfg or load_site()
    recipe = recipe or load_recipe()
    deploy = load_deploy_state()
    v2_root = cfg["v2_root"]
    weights_state = deploy.get("weights") or {}

    cores = {}
    for w, slug_key, pkg_key, rev_key, repo_key in (
        ("official", "CORE_MODEL_SLUG", "PACKAGE_NAME", "MODEL_REVISION", "MODEL_REPO_ID"),
        ("moss", "MOSS_MODEL_SLUG", "MOSS_PACKAGE_NAME", "MOSS_REVISION", "MOSS_REPO_ID"),
    ):
        ws = weights_state.get(w) or {}
        slug = recipe.get(slug_key, w)
        core_id = ws.get("coreId") or cfg.get(f"{w}_core_name") or cfg.get("core_name") or recipe.get(pkg_key, "")
        entry_path = ws.get("entryPath") or f"{v2_root}/cores/models/{slug}/{core_id}/model.safetensors"
        rank_paths = ws.get("rankEntryPaths") or [entry_path] * 4
        cores[w] = {
            "repoId": recipe.get(repo_key, ""),
            "revision": recipe.get(rev_key, ""),
            "coreId": core_id,
            "entryPath": entry_path,
            "rankEntryPaths": rank_paths,
            "entrySha256": ws.get("entrySha256") or None,
            "prefixCacheDiskLimit": ws.get("prefixCacheDiskLimit") or cfg.get("prefix_cache_limit", "100G"),
            "prestaged": bool(ws.get("prestaged", True)),
            "signatureVerified": bool(ws.get("signatureVerified", True)),
            "noVision": bool(ws.get("noVision", False)),
        }

    active_weight = deploy.get("activeWeight") or cfg["active_weight"]
    return {
        "evalPolicy": load_policy(),
        "qualityReference": CLOUD_QUALITY_REFERENCE,
        "thinkingQualityReference": deploy.get("thinkingQualityReference"),
        "evalTracks": {
            "uncensored": {
                "datasetSha256": "ade1fb5fd9f98e6755483496282df791504866d7f802a8362f80762e7feada4b",
            }
        },
        "unifiedNodeLayout": {
            "baseDir": v2_root,
            "prefixCacheByWeight": cfg["prefix_cache_by_weight"],
        },
        "activeDeployment": {
            "version": "2.7.0",
            "activeWeight": active_weight,
            "activeCoreId": cores[active_weight]["coreId"],
            "isolated": bool(deploy.get("isolated", False)),
            "flareBinarySha256": deploy.get("selfBuiltRuntimeSHA256") or None,
            "cores": cores,
        },
    }
