"""Format `model.py` at the end of an iteration, without a rebuild (`cad changelog`).

`ruff format` never changes what the code does: the syntax tree stays the same, apart from
whitespace inside docstrings. So when the last build was made from the unformatted file,
its results still hold for the formatted one; only the input hash in `report.json` (and its
copy in `report.md`) has to follow. This saves the old "ruff format, ruff check, rebuild"
step at the end of every iteration, and an extra build.

`ruff check` (lint) only reports: fixing a finding can change the code, which then needs a
build. CI lints only tracked projects (`ruff` respects .gitignore), so for a local project
the findings are advice.
"""

from __future__ import annotations

import ast
import hashlib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from cadlib import config
from cadlib.project import Project


@dataclass
class FormatResult:
    available: bool = True  # ruff found
    reformatted: bool = False
    report_updated: bool = False
    lint: list[str] = field(default_factory=list)
    problem: str | None = None


def _ruff() -> list[str] | None:
    exe = shutil.which("ruff") or str(Path(sys.executable).with_name("ruff"))
    if Path(exe).is_file():
        return [exe]
    try:
        import ruff  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-m", "ruff"]


def fingerprint(source: str) -> str:
    """The syntax tree, with docstring whitespace normalized (what `ruff format` keeps)."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (
            isinstance(body, list)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body[0].value.value = " ".join(body[0].value.value.split())
    return ast.dump(tree)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def format_model(project: Project) -> FormatResult:
    """`ruff format` model.py; keep the last build's report valid; lint findings as text."""
    from cadlib import report as reportlib

    ruff = _ruff()
    if ruff is None:
        return FormatResult(available=False)
    path = project.model_path
    before = path.read_bytes()
    result = FormatResult()
    proc = subprocess.run(
        [*ruff, "format", "--quiet", str(path)],
        cwd=config.ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        result.problem = f"ruff format failed: {(proc.stderr or proc.stdout).strip()}"
        return result
    after = path.read_bytes()
    if after != before:
        try:
            same = fingerprint(before.decode("utf-8")) == fingerprint(after.decode("utf-8"))
        except SyntaxError:
            same = False
        if not same:  # never expected; keep the owner's code as it was
            path.write_bytes(before)
            result.problem = "ruff format changed the code itself; kept the unformatted file"
            return result
        result.reformatted = True
        data = _load_report(project)
        inputs = (data or {}).get("inputs") or {}
        if data is not None and inputs.get("model_sha256") == _sha256(before):
            inputs["model_sha256"] = _sha256(after)
            project.report_json.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            project.report_md.write_text(reportlib.markdown(data), encoding="utf-8")
            result.report_updated = True
    lint = subprocess.run(
        [*ruff, "check", "--quiet", "--output-format", "concise", str(path)],
        cwd=config.ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if lint.returncode != 0:
        root = str(config.ROOT) + "/"
        result.lint = [
            ln.replace(root, "") for ln in lint.stdout.splitlines() if ln.strip() and ":" in ln
        ]
    return result


def _load_report(project: Project) -> dict | None:
    try:
        return json.loads(project.report_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
