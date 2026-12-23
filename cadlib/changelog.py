"""Iterations: `changelog.md` entries and the commit message (spec §3, §10.3, M4 task 4).

One iteration = one feedback loop (up to 5 build rounds) started by `/cad-new` or
`/cad-apply`, ending in at most one git commit (only for a project git tracks: the
`example-*` projects; the others are gitignored, D-053). `cad changelog` writes the iteration's
entry at the top of `changelog.md` and prints the commit message:

    <slug>: iter <n> — <summary>          (all checks resolved)
    wip: <slug>: iter <n> — <summary>     (stopped after 5 rounds with open points)

Before writing, it checks that `output/report.json` belongs to the files being committed:
built after the last change to `model.py`/`project.yaml`, a full build (drawings included,
no `--param` overrides from the command line), and a successful build unless `wip`.
Git itself stays with the caller (Claude runs `git add` + `git commit`), so every commit is
visible in the transcript and subject to the guard hook.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cadlib.project import Project, ProjectError

ITER_RE = re.compile(r"^## iter (\d+)\b", re.MULTILINE)
MAX_ROUNDS = 5


def _changelog_path(project: Project) -> Path:
    return project.dir / "changelog.md"


def iterations(project: Project) -> list[int]:
    path = _changelog_path(project)
    if not path.is_file():
        return []
    return [int(n) for n in ITER_RE.findall(path.read_text(encoding="utf-8"))]


def next_iteration(project: Project) -> int:
    return max(iterations(project), default=0) + 1


def commit_message(slug: str, n: int, summary: str, wip: bool = False) -> str:
    return f"{'wip: ' if wip else ''}{slug}: iter {n} — {summary}"


# --- report freshness -------------------------------------------------------------------


@dataclass
class ReportState:
    data: dict[str, Any] | None
    problems: list[str] = field(default_factory=list)


def report_state(project: Project, *, wip: bool = False) -> ReportState:
    """Is output/report.json the result of a full build of the current files?"""
    from cadlib.build import read_report

    data = read_report(project)
    if data is None:
        return ReportState(None, [f"no output/report.json: run `cad build {project.slug}`"])
    problems: list[str] = []
    built = project.report_json.stat().st_mtime
    sources = [project.model_path, project.yaml_path, project.dir / "analysis.py"]
    newer = [p.name for p in sources if p.is_file() and p.stat().st_mtime > built]
    if newer:
        problems.append(
            f"{', '.join(newer)} changed after the last build: run `cad build {project.slug}`"
        )
    if data.get("mode") != "build":
        problems.append(f"report.json comes from `cad {data.get('mode')}`, not `cad build`")
    if data["build"]["status"] != "ok":
        if not wip:
            problems.append("the last build failed: fix it, or commit as --wip after 5 rounds")
    elif "drawings" not in data:
        problems.append(
            f"the last build skipped the drawings: run `cad build {project.slug}` "
            "without --no-drawing (report.md must be complete)"
        )
    try:
        declared = project.load().params
    except ProjectError as exc:
        problems.append(str(exc))
        declared = {}
    used = (data.get("params") or {}).get("overrides") or {}
    extra = {k: v for k, v in used.items() if declared.get(k) != v}
    if extra:
        names = ", ".join(f"{k}={v}" for k, v in sorted(extra.items()))
        problems.append(
            f"the last build used --param overrides ({names}): put them in model.py "
            "defaults or project.yaml params, then rebuild"
        )
    return ReportState(data, problems)


def status_line(data: dict[str, Any] | None) -> str:
    if data is None:
        return "no build"
    if data["build"]["status"] != "ok":
        return "build FAILED"
    c = data["summary"]["checks"]
    r = data["summary"]["requirements"]
    text = (
        f"checks {c['passed']} ✔ {c['warnings']} ⚠ {c['errors']} ✖ · requirements "
        f"{r.get('met', 0)} met, {r.get('violated', 0)} violated, "
        f"{r.get('unverifiable', 0) + r.get('open', 0)} unverifiable"
    )
    if r.get("proposed"):
        text += f", {r['proposed']} proposed"
    return text


# --- entries ------------------------------------------------------------------------------


@dataclass
class Entry:
    iteration: int
    message: str
    text: str
    path: Path
    problems: list[str]
    formatted: Any = None  # cadlib.fmt.FormatResult when model.py was formatted
    git_tracked: bool | None = None  # None: not in a git repository
    git_path: str = ""


def add_entry(
    project: Project,
    summary: str,
    notes: list[str] | None = None,
    *,
    rounds: int | None = None,
    wip: bool = False,
    force: bool = False,
    format_code: bool = False,
    today: dt.date | None = None,
) -> Entry:
    """Prepend an iteration entry to changelog.md and return the commit message.

    Raises ProjectError when the report does not match the files (unless `force`).
    `format_code`: run `ruff format` on model.py once the report is known to be current,
    keeping the report valid without a rebuild (`cadlib.fmt`, D-060).
    """
    from cadlib.questions import list_sets
    from cadlib.requests import list_requests

    summary = " ".join(summary.split()).rstrip(".")
    if not summary:
        raise ProjectError("an iteration needs a one-line summary")
    if rounds is not None and not 1 <= rounds <= MAX_ROUNDS:
        raise ProjectError(f"rounds must be 1..{MAX_ROUNDS} (spec §10.3)")
    state = report_state(project, wip=wip)
    if state.problems and not force:
        raise ProjectError("not ready to commit:\n  - " + "\n  - ".join(state.problems))
    formatted = None
    if format_code and project.model_path.is_file():
        from cadlib.fmt import format_model

        formatted = format_model(project)
    n = next_iteration(project)
    handled = [r for r in list_requests(project) if r.meta.iteration == n]
    answered = [q for q in list_sets(project) if q.data.iteration == n]
    today = today or dt.date.today()

    heading = f"## iter {n} — {today.isoformat()} — {'WIP: ' if wip else ''}{summary}"
    meta = []
    if rounds is not None:
        meta.append(f"{rounds} round{'s' if rounds != 1 else ''}")
    meta.append(status_line(state.data))
    status = " · ".join(meta)
    lines = [heading, "", status[:1].upper() + status[1:] + "."]
    if handled:
        lines.append(
            "Requests: " + ", ".join(f"`requests/{r.name}` ({r.meta.status})" for r in handled)
        )
    if answered:
        lines.append("Answers used: " + ", ".join(f"`questions/{q.name}`" for q in answered))
    if notes:
        lines.append("")
        lines += [f"- {note.strip()}" for note in notes if note.strip()]
    entry_text = "\n".join(lines) + "\n"

    path = _changelog_path(project)
    old = path.read_text(encoding="utf-8") if path.is_file() else f"# {project.slug} — changelog\n"
    first = re.search(r"^## ", old, re.MULTILINE)
    if first:
        new = old[: first.start()] + entry_text + "\n" + old[first.start() :]
    else:
        new = old.rstrip("\n") + "\n\n" + entry_text
    path.write_text(new, encoding="utf-8")
    from cadlib.overview import git_tracked

    tracked = git_tracked(project)
    try:
        git_path = str(project.dir.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        git_path = str(project.dir)
    return Entry(
        n,
        commit_message(project.slug, n, summary, wip),
        entry_text,
        path,
        state.problems,
        formatted,
        tracked,
        git_path,
    )


def to_json(entry: Entry) -> str:
    return json.dumps(
        {
            "iteration": entry.iteration,
            "message": entry.message,
            "changelog": str(entry.path),
            "entry": entry.text,
            "forced_past": entry.problems,
            "git_tracked": entry.git_tracked,
            "formatted": None
            if entry.formatted is None
            else {
                "available": entry.formatted.available,
                "reformatted": entry.formatted.reformatted,
                "report_updated": entry.formatted.report_updated,
                "lint": entry.formatted.lint,
                "problem": entry.formatted.problem,
            },
        },
        indent=2,
        ensure_ascii=False,
    )
