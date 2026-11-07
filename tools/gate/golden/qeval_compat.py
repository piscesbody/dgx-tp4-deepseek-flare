"""Local-only qeval compatibility loader.

The upstream qeval task bank uses a final-number extractor that prefers the
last bare line even when that line is a reasoning step label such as ``3.``.
For golden scoring we load a private module instance and replace its global
extractor with the corrected golden scorer; the node1 gate copy is untouched.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Callable

from evals.quality import scoring


def load_qeval_map(path: Path, compat: bool = True) -> dict[str, Callable[[str], tuple[bool, str]]]:
    if not path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location("qeval_tasks_compat", path)
    if spec is None or spec.loader is None:
        return {}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    if compat:
        module.extract_final_number = scoring.extract_final_number
    tasks = getattr(module, "TASKS", [])
    return {str(task["id"]): task["checker"] for task in tasks if "checker" in task}
