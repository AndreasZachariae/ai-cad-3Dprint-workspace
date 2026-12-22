"""`cad status <slug>`: everything Claude needs before changing a project, in one call.

One compact text replaces a round of `ls`, `cad request list`, reading each request file,
`changelog.md` and `report.md`, and `git check-ignore`: the project's settings, its input
files, the last build (and whether the files changed after it), the requirements that are
not met or still proposed, the pending requests with their full text, and the newest
changelog entry. `model.py` and `project.yaml` are not repeated: Claude reads those before
editing them anyway.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

from cadlib.project import IMAGE_SUFFIXES, Project

ENTRY_RE = re.compile(r"^## .*?(?=^## |\Z)", re.MULTILINE | re.DOTALL)


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def git_tracked(project: Project) -> bool | None:
    """True if git tracks the project folder, False if it is gitignored (a local project),
    None if git cannot tell (no repository)."""
    try:
        proc = subprocess.run(
            ["git", "check-ignore", "-q", str(project.dir)],
            cwd=project.dir.parent,
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode == 0:
        return False
    if proc.returncode == 1:
        return True
    return None


def newest_changelog_entry(project: Project) -> str | None:
    path = project.dir / "changelog.md"
    if not path.is_file():
        return None
    match = ENTRY_RE.search(path.read_text(encoding="utf-8"))
    return match.group(0).strip() if match else None


def _inputs(project: Project) -> dict[str, Any]:
    folder = project.dir / "input"
    images = sorted(
        p.name
        for p in (folder / "images").glob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
    )
    refs = [p.name for p in project.refs()]
    notes = folder / "notes.md"
    return {
        "images": images,
        "refs": refs,
        "notes": notes.read_text(encoding="utf-8").strip() if notes.is_file() else None,
    }


def _changed_after_build(project: Project, report: dict[str, Any] | None) -> list[str]:
    """Files whose content differs from the inputs of the last build."""
    if report is None:
        return []
    inputs = report.get("inputs") or {}
    changed = []
    for path, key in ((project.model_path, "model_sha256"), (project.yaml_path, "project_sha256")):
        if inputs.get(key) and _sha256(path) != inputs.get(key):
            changed.append(path.name)
    return changed


def overview(project: Project) -> dict[str, Any]:
    """The data behind `cad status` (also its --json output)."""
    from cadlib import build
    from cadlib.requests import list_requests

    pf = project.load()
    report = build.read_report(project)
    computed = {r["id"]: r for r in (report or {}).get("requirements", [])}
    requirements = []
    for r in pf.requirements:
        if r.status == "archived":
            continue
        done = computed.get(r.id)
        requirements.append(
            {
                "id": r.id,
                "kind": r.kind,
                "source": r.source,
                "check": r.check.type if r.check else None,
                "text": r.text,
                "status": done["status"] if done else r.status,
                "evidence": done["evidence"] if done else r.evidence,
            }
        )
    archived = [r.id for r in pf.requirements if r.status == "archived"]
    pending = [
        {"file": q.name, "source": q.meta.source, "summary": q.meta.summary, "body": q.body}
        for q in list_requests(project, "pending")
    ]
    data: dict[str, Any] = {
        "slug": project.slug,
        "dir": str(project.dir),
        "name": pf.name,
        "status": pf.status,
        "purpose": pf.purpose,
        "print": pf.print.model_dump(),
        "params": dict(pf.params),
        "git_tracked": git_tracked(project),
        "model_lines": len(project.model_path.read_text(encoding="utf-8").splitlines())
        if project.model_path.is_file()
        else 0,
        "inputs": _inputs(project),
        "requirements": requirements,
        "archived": archived,
        "pending_requests": pending,
        "last_iteration": newest_changelog_entry(project),
        "build": None,
    }
    if report is not None:
        parts = []
        for p in report.get("parts", []):
            parts.append(
                {
                    "name": p["name"],
                    "size_mm": p["bbox"]["size"],
                    "mass_g": p["mass_g"],
                    "printer": p["printer"]["id"],
                    "orientation": p["orientation"]["chosen"],
                    "sheet": (p.get("files") or {}).get("review_sheet"),
                }
            )
        data["build"] = {
            "status": report["build"]["status"],
            "ok": report.get("ok"),
            "mode": report.get("mode"),
            "generated_at": report.get("generated_at"),
            "checks": report.get("summary", {}).get("checks"),
            "changed_after": _changed_after_build(project, report),
            "parts": parts,
            "error": report["build"].get("error"),
        }
    return data


def _git_text(tracked: bool | None, slug: str) -> str:
    if tracked is None:
        return "git: unknown"
    if tracked:
        return f"tracked by git: one commit per iteration (`git add projects/{slug}`)"
    return "local project (gitignored): no commit"


def text(data: dict[str, Any]) -> str:
    """The compact text of `cad status`."""
    from cadlib.report import REQ_ICON

    pr = data["print"]
    orient = ", ".join(f"{k}: {v}" for k, v in pr["orientation"].items()) or "not set"
    lines = [
        f"{data['slug']} — {data['name']}  [{data['status']}]",
        f"  print: {pr['material']} · printer {pr['printer']} · orientation {orient}",
        f"  {_git_text(data['git_tracked'], data['slug'])}",
    ]
    if data["purpose"]:
        lines.append(f"  purpose: {' '.join(data['purpose'].split())}")
    if data["params"]:
        lines.append(
            "  params set in project.yaml (web UI sliders, keep them): "
            + ", ".join(f"{k}={v}" for k, v in data["params"].items())
        )
    inp = data["inputs"]
    lines.append(
        f"  model.py: {data['model_lines']} lines · input: "
        f"{len(inp['images'])} image(s){': ' + ', '.join(inp['images']) if inp['images'] else ''}"
        f" · refs: {', '.join(inp['refs']) or 'none'}"
        f" · notes.md: {'yes' if inp['notes'] is not None else 'no'}"
    )
    if inp["notes"]:
        lines += ["  input/notes.md:"] + [f"    {ln}" for ln in inp["notes"].splitlines()]

    b = data["build"]
    if b is None:
        lines.append("last build: none (run `cad build`)")
    else:
        if b["status"] != "ok":
            err = b.get("error") or {}
            verdict = f"FAILED ({err.get('type', '?')}: {err.get('message', '')})"
        else:
            c = b["checks"] or {}
            verdict = (
                f"{'OK' if b['ok'] else 'ERRORS'}: {c.get('passed', 0)} passed · "
                f"{c.get('warnings', 0)} warnings · {c.get('errors', 0)} errors"
            )
        mode = "" if b["mode"] == "build" else f" (from `cad {b['mode']}`)"
        lines.append(f"last build{mode}: {verdict}")
        if b["changed_after"]:
            lines.append(
                f"  ⚠ {', '.join(b['changed_after'])} changed after the last build "
                "(the owner's edits or pending requests): build on them, never revert"
            )
        for p in b["parts"]:
            size = " × ".join(f"{v:.1f}" for v in p["size_mm"])
            sheet = f" · look: {p['sheet']}" if p.get("sheet") else ""
            lines.append(
                f"  {p['name']}: {size} mm, {p['mass_g']:.1f} g, {p['printer'] or 'NO PRINTER'}, "
                f"{p['orientation']}{sheet}"
            )

    reqs = data["requirements"]
    open_reqs = [r for r in reqs if r["status"] != "met"]
    proposed = [r["id"] for r in reqs if r["source"] == "claude"]
    met = len(reqs) - len(open_reqs)
    head = f"requirements: {met}/{len(reqs)} met"
    if data["archived"]:
        head += f" · archived (ids not reusable): {', '.join(data['archived'])}"
    lines.append(head)
    for r in open_reqs:
        icon = REQ_ICON.get(r["status"], "?")
        check = f" [{r['check']}]" if r["check"] else " [no check]"
        lines.append(f"  {icon} {r['id']} {r['status']}{check}: {r['text']}")
        if r["evidence"]:
            lines.append(f"      evidence: {r['evidence']}")
    if proposed:
        lines.append(
            f"  proposed (source: claude, the owner has not confirmed): {', '.join(proposed)}"
        )

    pending = data["pending_requests"]
    lines.append(f"pending requests: {len(pending)}" + (" (oldest first)" if pending else ""))
    for q in pending:
        lines.append(f"  {q['file']} ({q['source']}) — {q['summary']}")
        lines += [f"    {ln}" if ln else "" for ln in q["body"].strip().splitlines()]

    if data["last_iteration"]:
        lines += ["last changelog entry:"] + [
            f"  {ln}" if ln else "" for ln in data["last_iteration"].splitlines()
        ]
    return "\n".join(lines)
