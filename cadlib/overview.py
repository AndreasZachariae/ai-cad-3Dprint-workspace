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
import os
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


SCRATCH_SHOWN = 15  # scratch entries listed by name; the rest counted


def _scratch(project: Project) -> list[str]:
    """What earlier runs left in output/scratch/ (kept by builds), newest first; a folder
    as `name/ (n files)`."""
    folder = project.output_dir / "scratch"
    if not folder.is_dir():
        return []
    entries = []
    for path in folder.iterdir():
        if path.name.startswith("."):
            continue
        if path.is_dir():
            files = [f for f in path.rglob("*") if f.is_file()]
            newest = max((f.stat().st_mtime for f in files), default=path.stat().st_mtime)
            count = f"{len(files)} file" + ("" if len(files) == 1 else "s")
            entries.append((newest, f"{path.name}/ ({count})"))
        else:
            entries.append((path.stat().st_mtime, path.name))
    return [name for _, name in sorted(entries, reverse=True)]


def _slug_phrase(slug: str) -> str:
    """The words a person uses for a project: `torch-holder-a` → `torch holder`."""
    words = slug.split("-")
    while len(words) > 1 and (len(words[-1]) == 1 or words[-1].isdigit()):
        words.pop()
    return " ".join(words)


def mentioned_projects(project: Project, texts: list[str]) -> list[str]:
    """Other projects whose name the purpose, requests or answers mention ("like the torch
    holder"): their files and sheets are one `cad status <slug>` away."""
    from cadlib.project import list_projects

    words = " ".join(re.sub(r"[^a-z0-9]+", " ", t.lower()) for t in texts if t)
    words = f" {' '.join(words.split())} "
    found = []
    for other in list_projects(project.dir.parent):
        if other.dir == project.dir:
            continue
        phrase = _slug_phrase(other.slug)
        if len(phrase) >= 5 and f" {phrase} " in words:
            found.append(other.slug)
    return found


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
    from cadlib.photo import list_measurements, values_text
    from cadlib.questions import list_sets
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
    asked = [qf.to_dict() for qf in list_sets(project) if qf.data.status != "done"]
    said = [pf.purpose or ""] + [q["body"] for q in pending]
    said += [
        f"{q.get('text', '')} {q.get('answer', '')} {q.get('comment', '')}"
        for qs in asked
        for q in qs.get("questions", [])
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
        "scratch": _scratch(project),
        "measurements": [
            {
                "name": m.get("name"),
                "photo": m.get("photo"),
                "created": str(m.get("created", "")),
                "values": values_text(m),
                "image": m.get("image"),
            }
            for m in list_measurements(project)
        ],
        "mentioned_projects": mentioned_projects(project, said),
        "requirements": requirements,
        "archived": archived,
        "pending_requests": pending,
        "questions": asked,
        "headless_run": os.environ.get("CAD_RUN_ID") or None,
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
    if data["scratch"]:
        shown = data["scratch"][:SCRATCH_SHOWN]
        more = len(data["scratch"]) - len(shown)
        lines.append(
            "  output/scratch/ (earlier runs, kept by builds; newest first): "
            + ", ".join(shown)
            + (f", … {more} more" if more > 0 else "")
        )
    if data["measurements"]:
        lines.append(
            "  photo measurements (measurements/, check image <name>.png; newest first): "
            + "; ".join(
                f"{m['name']}: {m['values']} ({m['photo']}, {m['created']})"
                for m in data["measurements"]
            )
        )
    if data["mentioned_projects"]:
        lines.append(
            "  other projects mentioned: "
            + ", ".join(data["mentioned_projects"])
            + " (`cad status <slug>` gives their files and review sheet)"
        )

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

    lines += _questions_text(data["questions"])
    if data.get("headless_run"):
        lines.append(
            f"session: headless web UI run {data['headless_run']}: nobody can answer in the chat. "
            "Ask the owner only with `cad questions add`, then stop (docs/questions.md)."
        )

    if data["last_iteration"]:
        lines += ["last changelog entry:"] + [
            f"  {ln}" if ln else "" for ln in data["last_iteration"].splitlines()
        ]
    return "\n".join(lines)


def _questions_text(sets: list[dict[str, Any]]) -> list[str]:
    """Open sets (waiting for the owner) and answered ones with every answer in full."""
    from cadlib.questions import QuestionFile, QuestionSet, set_text

    lines = []
    for item in sets:
        data = QuestionSet.model_validate({k: v for k, v in item.items() if k != "file"})
        qf = QuestionFile(Path(item["file"]), data)
        if data.status == "open":
            lines.append(
                "questions waiting for the owner (do not ask them again; continue only with what "
                "does not depend on them):"
            )
            lines += [f"  {ln}" for ln in set_text(qf, with_answers=False)]
        else:
            lines.append(
                "questions ANSWERED by the owner (use the answers; then `cad questions done "
                "<slug> <file> --result ...`):"
            )
            lines += [f"  {ln}" for ln in set_text(qf, with_answers=True)]
    return lines
