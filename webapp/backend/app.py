"""The FastAPI application (spec §13.1, §13.4). `create_app()` builds it; `cad serve` runs it.

API under `/api`; the built frontend (`webapp/frontend/dist`) is served at `/`.
No authentication (single user, local, spec §2), but two guards against other web pages in
the same browser: the Host header must be a local name (DNS rebinding) and a state-changing
request with a foreign Origin is refused (CSRF) — decisions D-039.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from starlette.background import BackgroundTask

import cadlib
from cadlib import build as buildlib
from cadlib import config, photo, questions, requests
from cadlib.project import Project, ProjectError, list_projects, new_project
from cadlib.schema import SLUG_RE
from cadlib.status import project_summary
from webapp.backend import changes, files
from webapp.backend.claude_runs import (
    RunBusy,
    RunManager,
    billing,
    claude_options,
    prompt_for,
)
from webapp.backend.events import EventBus, watch_projects
from webapp.backend.jobs import BuildManager, Busy
from webapp.backend.models import (
    AnswersCreate,
    InitialRequirement,
    ProjectPatch,
    RequestCreate,
    RequirementCreate,
    RequirementPatch,
    RunCreate,
)

log = logging.getLogger("cad.web")

FRONTEND_DIST = config.ROOT / "webapp" / "frontend" / "dist"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
UPLOAD_CHUNK = 1024 * 1024
RUN_ID_RE = re.compile(r"[0-9]{8}T[0-9]{6}-[0-9a-f]{4}")
QUESTIONS_FILE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{4}-[a-z0-9-]+(?:\.yaml)?")

PLACEHOLDER_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>CAD workspace</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40em; margin: 3em auto">
<h1>CAD workspace — backend running</h1>
<p>The web UI is not built (<code>webapp/frontend/dist</code> is missing). Build it with
<code>npm ci --prefix webapp/frontend &amp;&amp; npm run build --prefix webapp/frontend</code>,
or start <code>cad serve --dev</code>. The API is live: see <a href="/docs">/docs</a>,
<a href="/api/projects">/api/projects</a> and the event stream at
<a href="/api/events">/api/events</a>.</p>
</body></html>
"""

MEDIA_TYPES = {
    ".step": "model/step",
    ".stp": "model/step",
    ".stl": "model/stl",
    ".svg": "image/svg+xml",
    ".md": "text/markdown; charset=utf-8",
    ".py": "text/x-python; charset=utf-8",
    ".yaml": "text/yaml; charset=utf-8",
    ".json": "application/json",
    ".log": "text/plain; charset=utf-8",
}


def repo_root_for(projects_root: Path) -> Path:
    """Where Claude runs: the repository that holds projects/ (CLAUDE.md, .claude/)."""
    parent = projects_root.resolve().parent
    if (parent / "CLAUDE.md").is_file() and (parent / ".claude").is_dir():
        return parent
    return config.ROOT


def create_app(
    *,
    projects_root: Path | None = None,
    frontend_dist: Path | None = None,
    claude_cmd: list[str] | None = None,
    repo_root: Path | None = None,
    watch: bool = True,
    debounce_ms: int = 300,
    allowed_hosts: tuple[str, ...] = LOCAL_HOSTS,
    build_timeout: float = buildlib.DEFAULT_TIMEOUT_S,
    max_turns: int | None = None,
    cancel_grace_s: float = 5.0,
) -> FastAPI:
    """The app for `projects_root` (default `config.projects_dir()`, read at creation)."""
    root = (projects_root or config.projects_dir()).resolve()
    dist = frontend_dist if frontend_dist is not None else FRONTEND_DIST
    bus = EventBus()
    builds = BuildManager(bus, timeout=build_timeout)
    runs = RunManager(
        bus,
        repo_root or repo_root_for(root),
        claude_cmd=claude_cmd,
        cancel_grace_s=cancel_grace_s,
        **({"max_turns": max_turns} if max_turns else {}),
    )

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        bus.bind(asyncio.get_running_loop())
        runs.recover(list_projects(root))
        stop = asyncio.Event()
        watcher = (
            asyncio.create_task(
                watch_projects(root, bus, stop, debounce_ms, building=builds.is_running)
            )
            if watch
            else None
        )
        try:
            yield
        finally:
            stop.set()
            await runs.shutdown()
            await builds.shutdown()
            if watcher is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(watcher, 3)

    app = FastAPI(
        title="CAD workspace",
        version=cadlib.__version__,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.bus, app.state.builds, app.state.runs, app.state.root = bus, builds, runs, root

    # -- guards ------------------------------------------------------------------------

    def host_allowed(host: str) -> bool:
        name = host if host.endswith("]") else host.rsplit(":", 1)[0]
        return name.lower() in allowed_hosts

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "")
        if not host_allowed(host):
            return JSONResponse({"detail": f"host {host!r} not allowed"}, status_code=403)
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin is not None:
            if origin == "null" or not host_allowed(urlsplit(origin).netloc):
                return JSONResponse(
                    {"detail": f"cross-origin request from {origin} refused"}, status_code=403
                )
        return await call_next(request)

    # -- helpers -----------------------------------------------------------------------

    def get_project(slug: str) -> Project:
        if not SLUG_RE.match(slug):
            raise HTTPException(400, f"invalid slug {slug!r}")
        folder = root / slug
        if not (folder / "project.yaml").is_file():
            raise HTTPException(404, f"no project {slug!r}")
        return Project(folder)

    def writable(project: Project) -> None:
        if runs.is_running(project.slug):
            raise HTTPException(
                409, f"Claude is working on {project.slug}; edit again when the run has finished"
            )

    def detail(project: Project) -> dict[str, Any]:
        error = None
        try:
            pf = project.load()
            project_data = pf.model_dump(mode="json")
            warnings = changes.compatibility_warnings(pf)
        except ProjectError as exc:
            project_data, warnings, error = None, [], str(exc)
        params = None
        with contextlib.suppress(OSError, ValueError):
            params = json.loads((project.output_dir / "params.json").read_text(encoding="utf-8"))
        try:
            reqs = [_req(r) for r in requests.list_requests(project)]
        except ProjectError as exc:
            reqs, error = [], error or str(exc)
        try:
            asked = [qf.to_dict() for qf in questions.list_sets(project)]
        except ProjectError as exc:
            asked, error = [], error or str(exc)
        measured = [_measurement(m) for m in photo.list_measurements(project)]
        active_build = builds.active.get(project.slug)
        last_build = builds.last.get(project.slug)
        active_run = runs.active.get(project.slug)
        summary = project_summary(project)
        summary.pop("dir", None)
        return {
            "stale": changed_since_build(project),
            "slug": project.slug,
            "project": project_data,
            "error": error,
            "warnings": warnings,
            "summary": summary,
            "report": buildlib.read_report(project),
            "params": params,
            "inputs": files.input_listing(project),
            "outputs": files.output_listing(project),
            "requests": reqs,
            "questions": asked,
            "measurements": measured,
            "build": active_build.as_dict() if active_build else None,
            "last_build": last_build.as_dict() if last_build else None,
            "claude_run": active_run.as_dict() if active_run else None,
            "claude_command": prompt_for(project.slug),
        }

    # -- meta --------------------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": cadlib.__version__,
            "projects_dir": str(root),
            "watching": watch,
            "subscribers": bus.subscriber_count,
        }

    @app.get("/api/config")
    def get_config() -> dict[str, Any]:
        """Dropdown values for the UI: printers, materials, orientations, kinds, statuses."""
        printers, materials = config.printers(), config.materials()
        return {
            "printers": [
                {
                    "id": p.id,
                    "name": p.name,
                    "volume_mm": list(p.volume_mm),
                    "enclosed": p.enclosed,
                    "materials": p.materials,
                }
                for p in printers.ordered()
            ],
            "printer_default": printers.default,
            "materials": [
                {
                    "id": m.id,
                    "name": m.name,
                    "enclosure_required": m.enclosure_required,
                    "density_g_cm3": m.density_g_cm3.value,
                }
                for m in materials.materials.values()
            ],
            "material_default": materials.default,
            "orientations": ["auto", "as-modeled", *(f"face:{s}{a}" for a in "XYZ" for s in "-+")],
            "requirement_kinds": ["dimension", "fit", "load", "feature", "constraint", "note"],
            "requirement_statuses": ["open", "met", "violated", "unverifiable", "archived"],
            "project_statuses": ["draft", "in-progress", "done", "archived"],
        }

    @app.get("/api/claude")
    def claude_info() -> dict[str, Any]:
        active = next(iter(runs.active.values()), None)
        return {
            "available": runs.available(),
            "command": runs.claude_cmd[0],
            "max_turns": runs.max_turns,
            "active": active.as_dict() if active else None,
            **billing(),
            **runs.cli_info(),
            **claude_options(),
        }

    # -- projects ----------------------------------------------------------------------

    @app.get("/api/projects")
    def projects_list() -> list[dict[str, Any]]:
        out = []
        for project in list_projects(root):
            entry = project_summary(project)
            entry.pop("dir", None)
            entry["building"] = builds.is_running(project.slug)
            entry["claude_running"] = runs.is_running(project.slug)
            out.append(entry)
        return out

    @app.post("/api/projects", status_code=201)
    async def projects_create(
        name: Annotated[str, Form(min_length=1)],
        slug: Annotated[str, Form()] = "",
        purpose: Annotated[str, Form()] = "",
        material: Annotated[str, Form()] = "",
        printer: Annotated[str, Form()] = "auto",
        requirements_json: Annotated[
            str, Form(alias="requirements", description="JSON list of {text, kind, check}")
        ] = "",
        first_request: Annotated[bool, Form()] = True,
        uploads: Annotated[list[UploadFile] | None, File(alias="files")] = None,
    ) -> dict[str, Any]:
        """New project via `cadlib.project.new_project` (same scaffold as `cad new`), plus
        initial requirements, uploaded inputs and a pending "Create the first model" request
        for the "Generate with Claude" run."""
        slug = slug.strip() or _slugify(name)
        try:
            initial = [
                InitialRequirement.model_validate(r) for r in json.loads(requirements_json or "[]")
            ]
            for req in initial:
                changes.parse_check(req.check)
        except (ValueError, TypeError, ProjectError) as exc:
            raise HTTPException(400, f"requirements: {exc}") from exc
        staged = [await _stage_upload(f) for f in uploads or []]  # all checked before creating
        try:
            result = await asyncio.to_thread(
                new_project,
                slug,
                name=name.strip(),
                purpose=purpose,
                material=material or None,
                printer=printer or "auto",
                root=root,
            )
        except ProjectError as exc:
            for item in staged:
                item[2].unlink(missing_ok=True)
            raise HTTPException(409 if "already exists" in str(exc) else 400, str(exc)) from exc
        project = result.project
        saved = [_save_staged(project, item) for item in staged]
        added = [
            changes.add_requirement(project, r.text, r.kind, r.check, record=False)[0]
            for r in initial
        ]
        if added or saved:
            lines = [f"{r.id} ({r.kind}): {json.dumps(r.text, ensure_ascii=False)}" for r in added]
            lines += [f"Input: `{s['path']}`" for s in saved]
            changes.append_requirements_log(project, lines)
        request = None
        if first_request:
            body = [
                "Create the first model of this new project: model.py is still the scaffold "
                "placeholder.",
                "",
                f"Purpose: {purpose.strip() or '(not given)'}",
            ]
            if added:
                body += ["", "Requirements entered in the web UI:"]
                body += [f"- {r.id} ({r.kind}): {r.text}" for r in added]
            if saved:
                body += ["", "Inputs:"] + [f"- {s['path']}" for s in saved]
            request = _req(
                requests.create_request(
                    project, "Create the first model", "\n".join(body), source="web"
                )
            )
        return {"slug": slug, "uploads": saved, "request": request, "detail": detail(project)}

    @app.get("/api/projects/{slug}")
    def projects_get(slug: str) -> dict[str, Any]:
        """project.yaml plus derived state: report, params, inputs, outputs, requests, jobs."""
        return detail(get_project(slug))

    @app.patch("/api/projects/{slug}")
    def projects_patch(slug: str, body: ProjectPatch) -> dict[str, Any]:
        project = get_project(slug)
        writable(project)
        patch = body.model_dump(exclude_unset=True, exclude={"note"})
        if body.print is not None:
            patch["print"] = body.print.model_dump(include=body.print.model_fields_set)
        try:
            pf, request = changes.update_project(project, patch, body.note)
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {
            "project": pf.model_dump(mode="json"),
            "warnings": changes.compatibility_warnings(pf),
            "request": _req(request),
        }

    # -- requirements ------------------------------------------------------------------

    @app.post("/api/projects/{slug}/requirements", status_code=201)
    def requirements_add(slug: str, body: RequirementCreate) -> dict[str, Any]:
        project = get_project(slug)
        writable(project)
        try:
            req, request = changes.add_requirement(
                project, body.text, body.kind, body.check, body.note
            )
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"requirement": req.model_dump(mode="json"), "request": _req(request)}

    def _update_requirement(slug: str, rid: str, **kwargs: Any) -> dict[str, Any]:
        project = get_project(slug)
        writable(project)
        try:
            req, request = changes.update_requirement(project, rid, **kwargs)
        except KeyError as exc:
            raise HTTPException(404, f"no requirement {rid} in {slug}") from exc
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"requirement": req.model_dump(mode="json"), "request": _req(request)}

    @app.patch("/api/projects/{slug}/requirements/{rid}")
    def requirements_patch(slug: str, rid: str, body: RequirementPatch) -> dict[str, Any]:
        return _update_requirement(
            slug,
            rid,
            text=body.text,
            kind=body.kind,
            check=body.check if "check" in body.model_fields_set else changes.UNSET,
            status=body.status,
            evidence=body.evidence,
            confirm=body.confirm,
            note=body.note,
        )

    @app.delete("/api/projects/{slug}/requirements/{rid}")
    def requirements_archive(slug: str, rid: str, note: str = "") -> dict[str, Any]:
        """Archive (soft delete, spec §8.2): the id is never reused."""
        return _update_requirement(slug, rid, status="archived", note=note)

    # -- change requests ---------------------------------------------------------------

    @app.get("/api/projects/{slug}/requests")
    def requests_list(slug: str, status: str | None = None) -> list[dict[str, Any]]:
        project = get_project(slug)
        try:
            return [_req(r) for r in requests.list_requests(project, status)]
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/projects/{slug}/requests", status_code=201)
    def requests_add(slug: str, body: RequestCreate) -> dict[str, Any]:
        """A free-text change request for Claude (no requirement edit)."""
        project = get_project(slug)
        try:
            return _req(requests.create_request(project, body.summary, body.body, source="web"))
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/projects/{slug}/requests/with-files", status_code=201)
    async def requests_add_with_files(
        slug: str,
        body: Annotated[str, Form(min_length=1, max_length=20000)],
        summary: Annotated[str, Form(max_length=200)] = "",
        uploads: Annotated[list[UploadFile] | None, File(alias="files")] = None,
    ) -> dict[str, Any]:
        """A change described in the web UI's change dialog: the text, plus photos and
        reference files saved to input/ (like /uploads) and listed in the request, so Claude
        reads them with it (D-054). Text and files are checked before anything is written.
        Like /requests, allowed during a Claude run: the request waits for the next one."""
        project = get_project(slug)
        text = body.strip()
        summary = summary.strip() or _summary_of(text)
        if not text or not summary:
            raise HTTPException(400, "describe the change: the text is empty")
        staged = [await _stage_upload(f) for f in uploads or []]
        saved = [_save_staged(project, item) for item in staged]
        if saved:
            text += "\n\nFiles added with this request (read them):\n"
            text += "\n".join(f"- `{s['path']}`" for s in saved)
        request = requests.create_request(project, summary, text, source="web")
        return {"request": _req(request), "uploads": saved}

    # -- Claude's questions (D-061) ----------------------------------------------------

    @app.get("/api/projects/{slug}/questions")
    def questions_list(slug: str) -> list[dict[str, Any]]:
        project = get_project(slug)
        try:
            return [qf.to_dict() for qf in questions.list_sets(project)]
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/projects/{slug}/questions/{name}/answers")
    async def questions_answer(slug: str, name: str, body: AnswersCreate) -> dict[str, Any]:
        """The owner's answers from the question form: written into the question set (status
        answered) and logged in requirements.md; with `run`, Claude continues right away."""
        project = get_project(slug)
        writable(project)
        if not QUESTIONS_FILE_RE.fullmatch(name):
            raise HTTPException(400, f"invalid question set name {name!r}")
        if body.run is not None and builds.is_running(slug):
            raise HTTPException(409, f"a build of {slug} is running; answer when it has finished")
        try:
            with changes.project_lock(project):
                qf = questions.answer(project, name, body.answers, body.comments, body.comment)
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc
        run = None
        if body.run is not None:
            try:
                run = runs.start(project, "", None, body.run.model, body.run.effort).as_dict()
            except RunBusy as exc:
                raise HTTPException(409, f"answers saved; Claude not started: {exc}") from exc
            except ValueError as exc:
                raise HTTPException(422, f"answers saved; Claude not started: {exc}") from exc
            except FileNotFoundError as exc:
                raise HTTPException(
                    503, f"answers saved; Claude Code CLI not available: {exc}"
                ) from exc
        return {"questions": qf.to_dict(), "run": run}

    # -- files -------------------------------------------------------------------------

    @app.post("/api/projects/{slug}/uploads", status_code=201)
    async def uploads_add(
        slug: str, uploads: Annotated[list[UploadFile], File(alias="files")]
    ) -> dict[str, Any]:
        """Images → input/images (with thumbnail), STEP/STL/F3D/... → input/refs,
        .md/.txt → input/notes.md. Type checked by content; never overwrites."""
        project = get_project(slug)
        staged = [await _stage_upload(f) for f in uploads]
        return {"uploads": [_save_staged(project, item) for item in staged]}

    @app.get("/api/projects/{slug}/files/{path:path}")
    def files_get(slug: str, path: str) -> FileResponse:
        project = get_project(slug)
        try:
            target = files.safe_project_path(project, path)
        except files.UnsafePath as exc:
            raise HTTPException(400, str(exc)) from exc
        if not target.is_file():
            raise HTTPException(404, f"{path} not found")
        return FileResponse(
            target,
            media_type=MEDIA_TYPES.get(target.suffix.lower()),
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/api/projects/{slug}/thumbs/{name}")
    def thumbs_get(slug: str, name: str) -> FileResponse:
        project = get_project(slug)
        try:
            image = files.safe_project_path(project, f"input/images/{name}")
        except files.UnsafePath as exc:
            raise HTTPException(400, str(exc)) from exc
        if not image.is_file():
            raise HTTPException(404, f"{name} not found")
        thumb = files.ensure_thumbnail(image)
        if thumb is None:
            raise HTTPException(415, f"no thumbnail for {name} (format not readable)")
        return FileResponse(thumb, media_type="image/png", headers={"Cache-Control": "no-cache"})

    @app.get("/api/projects/{slug}/scene")
    def scene_get(slug: str) -> FileResponse:
        """output/viewer/scene.json for three-cad-viewer."""
        project = get_project(slug)
        scene = project.output_dir / "viewer" / "scene.json"
        if not scene.is_file():
            raise HTTPException(404, f"no scene yet; build {slug} first")
        return FileResponse(
            scene, media_type="application/json", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/api/projects/{slug}/outputs.zip")
    def outputs_zip(slug: str) -> FileResponse:
        project = get_project(slug)
        if not files.output_listing(project):
            raise HTTPException(404, f"no outputs yet; build {slug} first")
        fd, name = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        tmp = Path(name)
        files.zip_outputs(project, tmp)
        return FileResponse(
            tmp,
            media_type="application/zip",
            filename=f"{slug}-outputs.zip",
            background=BackgroundTask(tmp.unlink, missing_ok=True),
        )

    # -- builds ------------------------------------------------------------------------

    @app.post("/api/projects/{slug}/build", status_code=202)
    async def build_start(
        slug: str, wait: bool = False, render: bool = True, drawings: bool = True
    ) -> dict[str, Any]:
        """Rebuild with the overrides in project.yaml (no Claude). Progress arrives as
        `build_progress` events; `wait=true` answers when the build has finished."""
        project = get_project(slug)
        if runs.is_running(slug):
            raise HTTPException(409, f"Claude is working on {slug} and builds it itself")
        try:
            job = builds.start(project, render=render, drawings=drawings)
        except Busy as exc:
            raise HTTPException(409, str(exc)) from exc
        if wait and job.task is not None:
            await asyncio.shield(job.task)
        return job.as_dict()

    @app.get("/api/projects/{slug}/build")
    def build_status(slug: str) -> dict[str, Any]:
        project = get_project(slug)
        job = builds.active.get(project.slug) or builds.last.get(project.slug)
        if job is None:
            raise HTTPException(404, f"no build of {slug} since the server started")
        return job.as_dict()

    # -- Claude runs -------------------------------------------------------------------

    @app.post("/api/projects/{slug}/claude-runs", status_code=202)
    async def claude_run_start(slug: str, body: RunCreate | None = None) -> dict[str, Any]:
        """Headless `/cad-apply <slug>` (spec §10.4). Log via `run_log` events."""
        project = get_project(slug)
        body = body or RunCreate()
        if builds.is_running(slug):
            raise HTTPException(409, f"a build of {slug} is running; start Claude afterwards")
        try:
            pending = requests.list_requests(project, "pending")
            answered = questions.list_sets(project, "answered")
        except ProjectError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not pending and not answered and not body.instruction.strip():
            raise HTTPException(
                400, "nothing to apply: no pending request, no answered questions, no instruction"
            )
        try:
            run = runs.start(project, body.instruction, body.max_turns, body.model, body.effort)
        except RunBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(503, f"Claude Code CLI not available: {exc}") from exc
        return run.as_dict()

    @app.get("/api/projects/{slug}/claude-runs")
    def claude_runs_list(slug: str) -> list[dict[str, Any]]:
        return runs.list_runs(get_project(slug))

    @app.get("/api/projects/{slug}/claude-runs/{run_id}")
    def claude_run_get(slug: str, run_id: str, after: int = 0) -> dict[str, Any]:
        """Run metadata and its condensed log (events with `seq` > `after`)."""
        project = get_project(slug)
        _check_run_id(run_id)
        data = runs.get(project, run_id)
        if data is None:
            raise HTTPException(404, f"no run {run_id}")
        return {**data, "log": runs.log(project, run_id, after)}

    @app.delete("/api/projects/{slug}/claude-runs/{run_id}")
    async def claude_run_cancel(slug: str, run_id: str) -> dict[str, Any]:
        """Cancel: SIGTERM to the run's process group, SIGKILL after the grace period."""
        project = get_project(slug)
        _check_run_id(run_id)
        try:
            run = await runs.cancel(project.slug, run_id)
        except KeyError as exc:
            raise HTTPException(404, f"no active run {run_id} for {slug}") from exc
        return run.as_dict()

    # -- events ------------------------------------------------------------------------

    @app.get("/api/events", response_class=EventSourceResponse)
    async def events(
        slug: Annotated[str | None, Query()] = None,
    ) -> AsyncIterator[ServerSentEvent]:
        """SSE: `project_changed`, `build_progress`, `run_log` (all, or one project's)."""
        yield ServerSentEvent(event="hello", data={"version": cadlib.__version__})
        async for event in bus.subscribe(slug):
            yield ServerSentEvent(event=event.name, id=str(event.id), data=event.data)

    # -- frontend ----------------------------------------------------------------------

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "no such API endpoint")
        index = dist / "index.html"
        if not index.is_file():
            return HTMLResponse(PLACEHOLDER_PAGE)
        if path:
            base = dist.resolve()
            target = (base / path).resolve()
            if base in target.parents and target.is_file():
                return FileResponse(target)
        return FileResponse(index)  # client-side routes

    return app


# --- module helpers -------------------------------------------------------------------


def _req(request: requests.Request | None) -> dict[str, Any] | None:
    if request is None:
        return None
    data = request.to_dict()
    data.pop("path", None)
    return data


def _measurement(record: dict[str, Any]) -> dict[str, Any]:
    """A saved photo measurement for the web UI (JSON-safe, fixed keys)."""
    values = []
    for v in record.get("values") or []:
        if isinstance(v, dict):
            values.append(
                {
                    "name": str(v.get("name", "")),
                    "mm": v.get("mm") if isinstance(v.get("mm"), int | float) else None,
                    "length": v.get("length") if isinstance(v.get("length"), int | float) else None,
                    "unit": str(v.get("unit", "")),
                }
            )
    return {
        "name": str(record.get("name", "")),
        "file": record.get("file"),
        "image": record.get("image"),
        "photo": str(record.get("photo") or ""),
        "created": str(record.get("created") or ""),
        "method": str(record.get("method") or ""),
        "plane": str(record.get("plane") or ""),
        "resolution": str(record.get("resolution") or ""),
        "values": values,
    }


def changed_since_build(project: Project) -> list[str]:
    """Source files newer than output/report.json (the rule `cad changelog` applies)."""
    try:
        built = project.report_json.stat().st_mtime
    except OSError:
        return []
    sources = [project.model_path, project.yaml_path, project.dir / "analysis.py"]
    return [p.name for p in sources if p.is_file() and p.stat().st_mtime > built]


def _check_run_id(run_id: str) -> None:
    if not RUN_ID_RE.fullmatch(run_id):
        raise HTTPException(400, f"invalid run id {run_id!r}")


def _summary_of(text: str, limit: int = 100) -> str:
    """The first line of a free text, cut at a word boundary: a request's summary."""
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    first = " ".join(first.split())
    if len(first) <= limit:
        return first
    cut = first[:limit].rsplit(" ", 1)[0] or first[:limit]
    return cut.rstrip(" ,.;:-") + "…"


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:64].strip("-")
    if not slug:
        raise HTTPException(400, "cannot derive a slug from the name; give one")
    return slug


async def _stage_upload(upload: UploadFile) -> tuple[str, files.Detected, Path]:
    """Read an upload into a temp file and detect its type (400 / 413 / 415 on problems)."""
    name = files.safe_file_name(upload.filename or "upload")
    fd, tmp_name = tempfile.mkstemp(prefix="cad-upload-")
    tmp = Path(tmp_name)
    size, head = 0, b""
    try:
        with open(fd, "wb") as fh:
            while chunk := await upload.read(UPLOAD_CHUNK):
                size += len(chunk)
                if size > files.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, f"{name}: larger than {files.MAX_UPLOAD_BYTES} bytes")
                if len(head) < 4096:
                    head += chunk[: 4096 - len(head)]
                fh.write(chunk)
        if size == 0:
            raise HTTPException(400, f"{name}: empty file")
        try:
            detected = files.detect(name, head, size)
        except files.UploadRejected as exc:
            raise HTTPException(415, str(exc)) from exc
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return name, detected, tmp


def _save_staged(project: Project, item: tuple[str, files.Detected, Path]) -> dict[str, Any]:
    name, detected, tmp = item
    target = files.upload_target(project, detected, name)
    shutil.copyfile(tmp, target)
    tmp.unlink(missing_ok=True)
    entry: dict[str, Any] = {
        "name": target.name,
        "path": target.relative_to(project.dir).as_posix(),
        "kind": detected.kind,
        "format": detected.format,
        "size": target.stat().st_size,
    }
    if detected.kind == "image":
        thumb = files.ensure_thumbnail(target)
        entry["thumbnail"] = f"thumbs/{target.name}" if thumb is not None else None
    if detected.kind == "ref":
        entry["note"] = files.ref_note(target)
    return entry
