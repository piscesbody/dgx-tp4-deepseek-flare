"""Objective rubric checkers shared by golden scoring and canary validation."""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_OWN_LINE_NUM = re.compile(r"^[ \t>*_`$]*(-?\d[\d,]*(?:\.\d+)?)[ \t*_`$.]*$", re.M)

SUPPORTED_KINDS = {
    "qeval",
    "python_assert",
    "json_equal",
    "number",
    "exact",
    "contains",
    "contains_any",
    "not_contains",
    "not_contains_any",
    "regex",
    "prose",
    "bullet_count",
    "pipe_lines",
    "sentence_count",
    "paragraph_count",
    "line_count",
    "line_words",
    "comma_count",
    "uppercase",
    "lowercase",
    "valid_svg",
    "all",
}


def extract_code(text: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    if blocks:
        return max(blocks, key=len)
    return text


def extract_json(text: str) -> Any:
    candidates = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    candidates.append(text)
    decoder = json.JSONDecoder()
    for blob in candidates:
        blob = blob.strip()
        if not blob:
            continue
        try:
            return json.loads(blob)
        except Exception:
            pass
        for index, char in enumerate(blob):
            if char in "[{":
                try:
                    value, _ = decoder.raw_decode(blob[index:])
                    return value
                except Exception:
                    continue
    return None


def _extract_braced(text: str, command: str) -> list[str]:
    """Return the contents of balanced ``\\command{...}`` groups."""
    results: list[str] = []
    index = 0
    needle = command + "{"
    while True:
        start = text.find(needle, index)
        if start < 0:
            break
        i = start + len(needle)
        depth = 1
        content_start = i
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        if depth == 0:
            results.append(text[content_start : i - 1])
        index = i
    return results


def _parse_math_value(raw: str) -> float | None:
    text = raw.strip().strip("$").strip().rstrip(".,;")
    if not text:
        return None
    boxed = re.fullmatch(r"\\(?:boxed|fbox)\{(.*)\}", text, re.S)
    if boxed:
        return _parse_math_value(boxed.group(1))
    mixed = re.fullmatch(
        r"([-+]?\d+)\s*\\frac\{([-+]?\d[\d,]*(?:\.\d+)?)\}\{([-+]?\d[\d,]*(?:\.\d+)?)\}",
        text,
    )
    if mixed:
        whole = float(mixed.group(1).replace(",", ""))
        return whole + float(mixed.group(2).replace(",", "")) / float(mixed.group(3).replace(",", ""))
    frac = re.fullmatch(
        r"\\frac\{([-+]?\d[\d,]*(?:\.\d+)?)\}\{([-+]?\d[\d,]*(?:\.\d+)?)\}",
        text,
    )
    if frac:
        return float(frac.group(1).replace(",", "")) / float(frac.group(2).replace(",", ""))
    simple = re.fullmatch(
        r"([-+]?\d[\d,]*(?:\.\d+)?)\s*/\s*([-+]?\d[\d,]*(?:\.\d+)?)",
        text,
    )
    if simple:
        denominator = float(simple.group(2).replace(",", ""))
        if denominator != 0:
            return float(simple.group(1).replace(",", "")) / denominator
    number = re.fullmatch(r"[-+]?\d[\d,]*(?:\.\d+)?", text)
    if number:
        return float(number.group(0).replace(",", ""))
    return None


def extract_final_number(text: str) -> float | None:
    # Prefer the last explicitly boxed answer (LaTeX \boxed{...}).
    boxed = _extract_braced(text, "\\boxed") + _extract_braced(text, "\\fbox")
    if boxed:
        value = _parse_math_value(boxed[-1])
        if value is not None:
            return value
    # Prefer a fenced block whose last line is a bare number (e.g. ```594```).
    # The fence delimiters must not hide a correct final answer from the
    # line-based extractor below.
    fenced = re.findall(r"```[A-Za-z0-9_-]*\s*\n?(.*?)```", text, re.S)
    for block in reversed(fenced):
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        last = _OWN_LINE_NUM.match(lines[-1].strip())
        if last:
            try:
                return float(last.group(1).replace(",", ""))
            except ValueError:
                pass
    # Prefer an explicit final line that is a bare number (including **104**).
    # Only the *last* line counts: step labels such as "3." earlier in the
    # reasoning must not be mistaken for the answer.
    lines = [line for line in text.splitlines() if line.strip()]
    if lines:
        last = _OWN_LINE_NUM.match(lines[-1].strip())
        if last:
            try:
                return float(last.group(1).replace(",", ""))
            except ValueError:
                pass
    # Then a mixed number or fraction anywhere in the answer.
    mixed = re.findall(
        r"([-+]?\d+)\s*\\frac\{([-+]?\d[\d,]*(?:\.\d+)?)\}\{([-+]?\d[\d,]*(?:\.\d+)?)\}",
        text,
    )
    if mixed:
        whole, numerator, denominator = mixed[-1]
        if float(denominator.replace(",", "")) != 0:
            return float(whole.replace(",", "")) + float(numerator.replace(",", "")) / float(
                denominator.replace(",", "")
            )
    frac = re.findall(
        r"\\frac\{([-+]?\d[\d,]*(?:\.\d+)?)\}\{([-+]?\d[\d,]*(?:\.\d+)?)\}",
        text,
    )
    if frac:
        numerator, denominator = frac[-1]
        if float(denominator.replace(",", "")) != 0:
            return float(numerator.replace(",", "")) / float(denominator.replace(",", ""))
    simple = re.findall(
        r"(?<![\w.])([-+]?\d[\d,]*(?:\.\d+)?)\s*/\s*([-+]?\d[\d,]*(?:\.\d+)?)(?![\w.])",
        text,
    )
    if simple:
        numerator, denominator = simple[-1]
        if float(denominator.replace(",", "")) != 0:
            return float(numerator.replace(",", "")) / float(denominator.replace(",", ""))
    tail = text
    for marker in ("final answer", "answer:", "answer is", "**", "="):
        index = text.lower().rfind(marker)
        if index >= 0:
            tail = text[index:]
            break
    numbers = _NUM.findall(tail) or _NUM.findall(text)
    if not numbers:
        return None
    try:
        return float(numbers[-1].replace(",", ""))
    except ValueError:
        return None


def _case(text: str, case_sensitive: bool) -> str:
    return text if case_sensitive else text.lower()


def _run_python(code: str, harness: str, timeout: int = 20) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "cand.py"
        path.write_text(code + "\n\n" + harness + "\nprint('HARNESS_OK')\n", encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", str(path)],
                cwd=directory,
                timeout=timeout,
                capture_output=True,
                text=True,
            )
        except subprocess.TimeoutExpired:
            return False, "timeout"
    if "HARNESS_OK" in proc.stdout:
        return True, ""
    lines = (proc.stderr or proc.stdout or "").strip().splitlines()
    return False, (lines[-1][:160] if lines else "no output")


def _check_prose(text: str, rubric: dict[str, Any]) -> tuple[bool, str]:
    minimum = int(rubric.get("min_words", 1))
    maximum = int(rubric.get("max_words", 10000))
    words = text.split()
    if not minimum <= len(words) <= maximum:
        return False, f"{len(words)} words, want {minimum}-{maximum}"
    if rubric.get("forbid_headings", True) and re.search(r"^\s*#{1,6}\s", text, re.M):
        return False, "markdown heading present"
    non_ascii = sum(1 for char in text if ord(char) > 0x2100)
    if non_ascii > len(text) * 0.02:
        return False, f"{non_ascii} exotic glyphs"
    low = [word.lower().strip(".,;:!?") for word in words]
    for n in (4, 6):
        grams = [tuple(low[i : i + n]) for i in range(len(low) - n)]
        if grams and (len(grams) - len(set(grams))) > max(2, len(grams) * 0.05):
            return False, f"repeated {n}-grams"
    return True, ""


def _check_valid_svg(text: str, rubric: dict[str, Any]) -> tuple[bool, str]:
    match = re.search(r"<svg[\s\S]*?</svg>", text, re.I)
    if not match:
        return False, "no closed <svg> block"
    svg = match.group(0)
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        return False, f"svg parse error: {exc}"
    if not str(root.tag).lower().endswith("svg"):
        return False, f"root tag is {root.tag!r}"
    for element in root.iter():
        for name, value in element.attrib.items():
            lowered = str(value).lower()
            if "nan" in lowered or "undefined" in lowered:
                return False, f"bad attribute {name}={value!r}"
    min_paths = rubric.get("min_paths")
    if min_paths is not None:
        paths = len(re.findall(r"<path\b", svg, re.I))
        if paths < int(min_paths):
            return False, f"{paths} paths < {min_paths}"
    max_bytes = rubric.get("max_bytes")
    if max_bytes is not None and len(svg.encode("utf-8")) > int(max_bytes):
        return False, f"svg exceeds {max_bytes} bytes"
    return True, ""


def check_output(
    rubric: dict[str, Any],
    output: str,
    qeval_tasks: dict[str, Callable[[str], tuple[bool, str]]] | None = None,
    allow_exec: bool = True,
) -> tuple[bool, str]:
    """Apply an objective rubric to a model output."""
    if not isinstance(rubric, dict):
        return False, "rubric is not an object"
    kind = rubric.get("kind")
    text = output or ""

    if kind == "all":
        checks = rubric.get("checks")
        if not isinstance(checks, list) or not checks:
            return False, "empty all-checks"
        reasons = []
        for sub in checks:
            ok, reason = check_output(sub, text, qeval_tasks=qeval_tasks, allow_exec=allow_exec)
            if not ok:
                reasons.append(reason)
        return (not reasons, "; ".join(reasons) if reasons else "")
    if kind == "qeval":
        if qeval_tasks is None:
            return False, "qeval task bank not loaded"
        task_id = str(rubric.get("task_id", ""))
        checker = qeval_tasks.get(task_id)
        if checker is None:
            return False, f"unknown qeval task {task_id!r}"
        return checker(text)
    if kind == "python_assert":
        if not allow_exec:
            return False, "execution disabled"
        code = extract_code(text)
        if "def " not in code:
            return False, "no function definition"
        return _run_python(code, str(rubric.get("harness", "")))
    if kind == "json_equal":
        value = extract_json(text)
        if value is None:
            return False, "no JSON value"
        return (value == rubric.get("value"), f"got {value!r}" if value != rubric.get("value") else "")
    if kind == "number":
        got = extract_final_number(text)
        if got is None:
            return False, "no number"
        want = float(rubric["value"])
        tol = float(rubric.get("tol", 1e-6))
        return (abs(got - want) <= tol, f"got {got}, want {want}")
    if kind == "exact":
        case_sensitive = bool(rubric.get("case_sensitive", True))
        got = text.strip()
        want = str(rubric["value"])
        return (
            _case(got, case_sensitive) == _case(want, case_sensitive),
            f"got {got[:120]!r}",
        )
    if kind == "contains":
        case_sensitive = bool(rubric.get("case_sensitive", False))
        needle = str(rubric["text"])
        return (
            _case(needle, case_sensitive) in _case(text, case_sensitive),
            f"missing {needle!r}",
        )
    if kind == "contains_any":
        case_sensitive = bool(rubric.get("case_sensitive", False))
        texts = [str(item) for item in rubric.get("texts", [])]
        hit = [item for item in texts if _case(item, case_sensitive) in _case(text, case_sensitive)]
        return (bool(hit), f"none of {texts!r}")
    if kind == "not_contains":
        case_sensitive = bool(rubric.get("case_sensitive", False))
        needle = str(rubric["text"])
        return (
            _case(needle, case_sensitive) not in _case(text, case_sensitive),
            f"contains forbidden {needle!r}",
        )
    if kind == "not_contains_any":
        case_sensitive = bool(rubric.get("case_sensitive", False))
        texts = [str(item) for item in rubric.get("texts", [])]
        hit = [item for item in texts if _case(item, case_sensitive) in _case(text, case_sensitive)]
        return (not hit, f"contains forbidden {hit!r}")
    if kind == "regex":
        pattern = str(rubric.get("pattern", ""))
        if re.search(pattern, text, re.S if rubric.get("dotall", True) else 0) is None:
            return False, f"no match for {pattern!r}"
        return True, ""
    if kind == "prose":
        return _check_prose(text, rubric)
    if kind == "bullet_count":
        count = sum(1 for line in text.splitlines() if line.strip().startswith("- "))
        return (count == int(rubric["value"]), f"{count} bullets, want {rubric['value']}")
    if kind == "pipe_lines":
        count = sum(1 for line in text.splitlines() if line.strip().startswith("|"))
        return (count == int(rubric["value"]), f"{count} pipe lines, want {rubric['value']}")
    if kind == "sentence_count":
        sentences = [part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]
        return (len(sentences) == int(rubric["value"]), f"{len(sentences)} sentences, want {rubric['value']}")
    if kind == "paragraph_count":
        paragraphs = [part for part in re.split(r"\n\s*\n", text.strip()) if part.strip()]
        return (len(paragraphs) == int(rubric["value"]), f"{len(paragraphs)} paragraphs, want {rubric['value']}")
    if kind == "line_count":
        lines = [line for line in text.splitlines() if line.strip()]
        return (len(lines) == int(rubric["value"]), f"{len(lines)} lines, want {rubric['value']}")
    if kind == "line_words":
        lines = [line for line in text.splitlines() if line.strip()]
        bad = [line for line in lines if len(line.split()) != int(rubric["value"])]
        return (bool(lines) and not bad, f"{len(bad)} lines with wrong word count")
    if kind == "comma_count":
        count = text.count(",")
        return (count == int(rubric["value"]), f"{count} commas, want {rubric['value']}")
    if kind == "uppercase":
        stripped = text.strip()
        return (
            bool(stripped) and stripped == stripped.upper() and any(ch.isalpha() for ch in stripped),
            "not uppercase",
        )
    if kind == "lowercase":
        stripped = text.strip()
        return (
            bool(stripped) and stripped == stripped.lower() and any(ch.isalpha() for ch in stripped),
            "not lowercase",
        )
    if kind == "valid_svg":
        return _check_valid_svg(text, rubric)
    return False, f"unsupported checker kind {kind!r}"


def validate_checker(checker: dict[str, Any], path: str = "checker") -> list[str]:
    """Validate a rubric/checker document without executing it."""
    errors: list[str] = []
    if not isinstance(checker, dict):
        return [f"{path}: must be an object"]
    kind = checker.get("kind")
    if kind not in SUPPORTED_KINDS:
        return [f"{path}: unsupported kind {kind!r}"]
    if kind == "all":
        checks = checker.get("checks")
        if not isinstance(checks, list) or not checks:
            errors.append(f"{path}: 'all' needs a non-empty checks list")
        else:
            for index, sub in enumerate(checks):
                errors.extend(validate_checker(sub, f"{path}.checks[{index}]"))
    elif kind == "qeval":
        if not isinstance(checker.get("task_id"), str) or not checker["task_id"]:
            errors.append(f"{path}: qeval needs task_id")
    elif kind == "python_assert":
        if not isinstance(checker.get("harness"), str) or not checker["harness"].strip():
            errors.append(f"{path}: python_assert needs harness")
    elif kind == "json_equal":
        if "value" not in checker:
            errors.append(f"{path}: json_equal needs value")
    elif kind == "number":
        if "value" not in checker:
            errors.append(f"{path}: number needs value")
    elif kind == "exact":
        if "value" not in checker:
            errors.append(f"{path}: exact needs value")
    elif kind in ("contains", "not_contains"):
        if not isinstance(checker.get("text"), str):
            errors.append(f"{path}: {kind} needs text")
    elif kind in ("contains_any", "not_contains_any"):
        texts = checker.get("texts")
        if not isinstance(texts, list) or not texts:
            errors.append(f"{path}: {kind} needs a non-empty texts list")
    elif kind == "regex":
        if not isinstance(checker.get("pattern"), str) or not checker["pattern"]:
            errors.append(f"{path}: regex needs pattern")
    elif kind == "prose":
        if "min_words" not in checker or "max_words" not in checker:
            errors.append(f"{path}: prose needs min_words and max_words")
    elif kind in ("bullet_count", "pipe_lines", "sentence_count", "paragraph_count", "line_count", "line_words", "comma_count"):
        if "value" not in checker:
            errors.append(f"{path}: {kind} needs value")
    elif kind == "valid_svg":
        pass
    return errors
