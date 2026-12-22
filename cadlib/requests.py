"""Change requests: `projects/<slug>/requests/<ts>-<slug>.md` (spec §8.1, §10.2, M4 task 3).

A request is a Markdown file with YAML front matter:

    ---
    status: pending          # pending | done
    source: chat             # chat | web
    summary: "Add a slot for a second cable"
    created: 2026-12-18T14:30:00
    iteration: null          # set when done: the changelog iteration that handled it
    result: ""               # set when done: what was changed, or why not
    ---
    Free text: the request in the owner's words.

The web UI (M6/M7) writes one for every requirement edit; the owner or Claude writes one
for a chat instruction. `/cad-apply` processes every pending request in file-name order
(oldest first) and marks it done. Done requests are never deleted: they are history.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from pathlib import Path

from cadlib.project import Project, ProjectError
from cadlib.schema import RequestMeta

FRONT_MATTER_RE = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)
NAME_SLUG_MAX = 40


@dataclass
class Request:
    path: Path
    meta: RequestMeta
    body: str

    @property
    def name(self) -> str:
        return self.path.name

    def to_dict(self) -> dict:
        return {
            "file": self.name,
            "path": str(self.path),
            **self.meta.model_dump(mode="json"),
            "body": self.body,
        }


def requests_dir(project: Project) -> Path:
    return project.dir / "requests"


def _slugify(text: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(words) > NAME_SLUG_MAX:
        words = words[:NAME_SLUG_MAX].rsplit("-", 1)[0] or words[:NAME_SLUG_MAX]
    return words.strip("-") or "request"


def parse(path: Path) -> Request:
    """Read one request file. Raises ProjectError with the file name on bad front matter."""
    from pydantic import ValidationError
    from ruamel.yaml import YAML

    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = FRONT_MATTER_RE.match(text)
    if not match:
        raise ProjectError(f"{path}: no front matter (a request starts with a '---' block)")
    try:
        data = YAML(typ="safe").load(match.group(1)) or {}
    except Exception as exc:
        raise ProjectError(f"{path}: front matter is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ProjectError(f"{path}: front matter must be a mapping")
    try:
        meta = RequestMeta.model_validate(data)
    except ValidationError as exc:
        errors = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise ProjectError(f"{path}: {errors}") from exc
    return Request(path, meta, match.group(2).strip("\n"))


def _scalar(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)  # a valid YAML double-quoted string


def render(meta: RequestMeta, body: str) -> str:
    fields = ("status", "source", "summary", "created", "iteration", "result")
    lines = ["---", *(f"{k}: {_scalar(getattr(meta, k))}" for k in fields), "---"]
    text = "\n".join(lines) + "\n"
    if body.strip():
        text += body.strip("\n") + "\n"
    return text


def write(request: Request) -> None:
    request.path.write_text(render(request.meta, request.body), encoding="utf-8")


def list_requests(project: Project, status: str | None = None) -> list[Request]:
    """All requests (oldest first by file name), optionally only one status."""
    folder = requests_dir(project)
    if not folder.is_dir():
        return []
    found = [parse(p) for p in sorted(folder.glob("*.md"))]
    return [r for r in found if status is None or r.meta.status == status]


def create_request(
    project: Project,
    summary: str,
    body: str = "",
    *,
    source: str = "chat",
    now: dt.datetime | None = None,
) -> Request:
    """Write a new pending request. Never overwrites: a clash gets a `-2`, `-3` suffix."""
    summary = " ".join(summary.split())
    if not summary:
        raise ProjectError("a request needs a one-line summary")
    now = (now or dt.datetime.now()).replace(microsecond=0)
    folder = requests_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{now.strftime('%Y-%m-%dT%H%M')}-{_slugify(summary)}"
    path, n = folder / f"{stem}.md", 2
    while path.exists():
        path, n = folder / f"{stem}-{n}.md", n + 1
    meta = RequestMeta(status="pending", source=source, summary=summary, created=now)
    request = Request(path, meta, body)
    write(request)
    return request


def _quote(text: str) -> str:
    return "\n".join(f"> {ln}" if ln.strip() else ">" for ln in text.strip().splitlines())


def log_words(project: Project, request: Request, today: dt.date | None = None) -> None:
    """Append a chat request's words to requirements.md (append-only) under
    `## <date> — request <file>`, so Claude need not read and edit the file for it.

    Web UI requests are logged by the web UI itself (webapp/backend/changes.py).
    """
    path = project.dir / "requirements.md"
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    day = (today or dt.date.today()).isoformat()
    words = request.body.strip() or request.meta.summary
    block = f"## {day} — request {request.name}\n\n{_quote(words)}\n"
    path.write_text(old.rstrip("\n") + ("\n\n" if old.strip() else "") + block, encoding="utf-8")


def find(project: Project, name: str) -> Request:
    """A request by file name, with or without `.md`, or by a unique prefix."""
    folder = requests_dir(project)
    candidate = Path(name).name
    exact = [folder / candidate, folder / f"{candidate}.md"]
    for path in exact:
        if path.is_file():
            return parse(path)
    matches = sorted(folder.glob(f"{candidate}*.md")) if folder.is_dir() else []
    if len(matches) == 1:
        return parse(matches[0])
    if matches:
        names = ", ".join(m.name for m in matches)
        raise ProjectError(f"{name!r} matches several requests: {names}")
    raise ProjectError(f"no request {name!r} in {folder}")


def mark_done(project: Project, name: str, result: str, iteration: int | None = None) -> Request:
    """Set a request to done with a result summary and the iteration that handled it.

    `iteration` defaults to the next changelog iteration (the one about to be written).
    """
    from cadlib.changelog import next_iteration

    result = result.strip()
    if not result:
        raise ProjectError("marking a request done needs a result summary")
    request = find(project, name)
    request.meta.status = "done"
    request.meta.result = result
    request.meta.iteration = iteration if iteration is not None else next_iteration(project)
    write(request)
    return request
