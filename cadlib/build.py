"""Run the pipeline in a subprocess with a timeout (spec §9.1 step 2).

The subprocess isolates `model.py`: an endless loop, a hard crash in OCCT or a leak
cannot take the CLI or the web backend down. Whatever happens, a report.json exists
afterwards, with `build.error` filled in on failure.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from cadlib import config
from cadlib.project import Project
from cadlib.render import HEADLESS_ENV
from cadlib.worker import RESULT_MARKER

DEFAULT_TIMEOUT_S = 120.0


def clean_output(project: Project) -> None:
    """Empty projects/<slug>/output/ (regenerable) before a full build."""
    out = project.output_dir
    if out.name != "output" or out.parent.resolve() != project.dir.resolve():
        raise RuntimeError(f"refusing to clean {out}")
    if out.is_dir():
        shutil.rmtree(out)
    out.mkdir(parents=True)


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(HEADLESS_ENV)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(config.ROOT), env.get("PYTHONPATH")]))
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # no __pycache__ in project folders
    return env


def _failure(
    project: Project, mode: str, stage: str, message: str, log: str, duration: float
) -> dict[str, Any]:
    from cadlib import pipeline

    report = pipeline.new_report(project, mode)
    tail = "\n".join(log.strip().splitlines()[-30:])
    report["build"]["error"] = {
        "stage": stage,
        "type": "WorkerError",
        "message": message,
        "file": pipeline._rel(project.model_path) if stage == "timeout" else None,
        "line": None,
        "excerpt": tail,
        "traceback": tail,
    }
    report["build"]["duration_s"] = round(duration, 3)
    if mode != "render":
        pipeline.write_report(project, report)
    return report


def run_worker(
    project: Project,
    mode: str = "build",
    overrides: dict[str, Any] | None = None,
    views: list[str] | None = None,
    render: bool = True,
    timeout: float = DEFAULT_TIMEOUT_S,
    drawings: bool = True,
) -> dict[str, Any]:
    if mode == "build":
        clean_output(project)
    cmd = [
        sys.executable,
        "-m",
        "cadlib.worker",
        mode,
        str(project.dir),
        "--overrides",
        json.dumps(overrides or {}),
        "--views",
        ",".join(views or []),
    ]
    if not render:
        cmd.append("--no-render")
    if not drawings:
        cmd.append("--no-drawing")
    started = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        cwd=project.dir,
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        output, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        output, _ = proc.communicate()
        duration = time.perf_counter() - started
        _write_log(project, mode, output)
        return _failure(
            project,
            mode,
            "timeout",
            f"no result after {timeout:g} s (killed); is build() looping?",
            output,
            duration,
        )
    duration = time.perf_counter() - started

    report = None
    log_lines = []
    for line in output.splitlines():
        if line.startswith(RESULT_MARKER):
            report = json.loads(line[len(RESULT_MARKER) :])
        else:
            log_lines.append(line)
    log = "\n".join(log_lines)
    _write_log(project, mode, log)
    if report is None:
        what = (
            f"signal {-proc.returncode}" if proc.returncode < 0 else f"exit code {proc.returncode}"
        )
        return _failure(
            project,
            mode,
            "crash",
            f"the build process died ({what}) without a result",
            log,
            duration,
        )
    return report


def _write_log(project: Project, mode: str, text: str) -> None:
    if mode == "render" or not project.output_dir.is_dir():
        return
    (project.output_dir / "build.log").write_text(text + ("\n" if text else ""), encoding="utf-8")


def read_report(project: Project) -> dict[str, Any] | None:
    try:
        return json.loads(Path(project.report_json).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
