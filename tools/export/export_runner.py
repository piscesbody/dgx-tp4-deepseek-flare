#!/usr/bin/env python3
"""Run Hyperflare ignition export with native closed-ring ring_rsag_allreduce, fence logging, and faulthandler.

Usage:
    HF_SITE_RING_RSAG_ALLREDUCE=1 python3 -B tools/export/export_runner.py export ...
    HF_SITE_RING_RSAG_ALLREDUCE=1 python3 -B tools/export/export_runner.py join ...
"""
from __future__ import annotations

import faulthandler
import os
import sys

import torch  # noqa: F401  # imported before re-arming faulthandler
from b12x.comm.roce import roce_oneshot
from ignition.preparation.collectives import CollectivePreparation


def _rearm_faulthandler() -> None:
    # CPython skips sigaction() if already enabled; disable+enable overrides tvm_ffi's SIGSEGV handler.
    faulthandler.disable()
    faulthandler.enable(file=sys.stderr, all_threads=True)


# Re-register Python's faulthandler AFTER importing torch so any native SIGSEGV prints Python frames.
_rearm_faulthandler()

if os.environ.get("HF_SITE_RING_RSAG_ALLREDUCE") == "1":
    _orig_init = roce_oneshot.RoceOneshotAllReduce.__init__

    def _patched_init(self, *args, **kwargs):
        ring = kwargs.get("ring", False)
        ring_open = kwargs.get("ring_open", False)
        if ring and not ring_open and "ring_rsag_allreduce" not in kwargs:
            kwargs["ring_rsag_allreduce"] = True
        return _orig_init(self, *args, **kwargs)

    roce_oneshot.RoceOneshotAllReduce.__init__ = _patched_init

_orig_barrier = CollectivePreparation.barrier


def _logged_barrier(self, key, ranks):
    _rearm_faulthandler()
    if isinstance(key, str) and (
        key.startswith(("compiled warmup ", "capture warmup ", "capture "))
        or "warm" in key
        or "load" in key
    ):
        print(f"capture fence: {key}", flush=True)
    return _orig_barrier(self, key, ranks)


CollectivePreparation.barrier = _logged_barrier

if __name__ == "__main__":
    print(
        f"export_runner: PYTHONMALLOC={os.environ.get('PYTHONMALLOC', '')} "
        f"HF_SITE_RING_FP32_REDUCE={os.environ.get('HF_SITE_RING_FP32_REDUCE', '')} "
        f"HF_SITE_RING_RSAG_ALLREDUCE={os.environ.get('HF_SITE_RING_RSAG_ALLREDUCE', '')}",
        flush=True,
    )
    from hyperflare_recipes.cli import main

    _rearm_faulthandler()
    raise SystemExit(main())
