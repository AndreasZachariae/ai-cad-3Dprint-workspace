"""Project summaries for `cad list` and the web backend's project list (spec §9, §13.4)."""

from __future__ import annotations

from typing import Any

from cadlib.project import Project, ProjectError


def build_state(report: dict[str, Any] | None) -> str:
    """never | failed | errors | ok, from output/report.json."""
    if report is None:
        return "never"
    if report["build"]["status"] != "ok":
        return "failed"
    return "ok" if report["ok"] else "errors"


def project_summary(project: Project) -> dict[str, Any]:
    """Name, status, material, pending requests, Claude's open questions and the last
    build's result of a project."""
    from cadlib import build
    from cadlib.questions import list_sets
    from cadlib.requests import list_requests

    entry: dict[str, Any] = {"slug": project.slug, "dir": str(project.dir)}
    try:
        pf = project.load()
        entry.update(name=pf.name, status=pf.status, material=pf.print.material)
    except ProjectError as exc:
        entry.update(name="?", status="invalid", error=str(exc))
    try:
        entry["pending_requests"] = len(list_requests(project, "pending"))
    except ProjectError as exc:
        entry["pending_requests"] = None
        entry.setdefault("error", str(exc))
    try:
        sets = list_sets(project)
        entry["open_questions"] = sum(
            len(q.data.questions) for q in sets if q.data.status == "open"
        )
        entry["answered_questions"] = sum(1 for q in sets if q.data.status == "answered")
    except ProjectError as exc:
        entry["open_questions"] = entry["answered_questions"] = None
        entry.setdefault("error", str(exc))
    data = build.read_report(project)
    entry["build"] = build_state(data)
    if data is not None:
        entry["parts"] = [p["name"] for p in data.get("parts", [])]
        entry["checks"] = data["summary"]["checks"]
        entry["requirements"] = data["summary"]["requirements"]
        entry["generated_at"] = data.get("generated_at")
    return entry
