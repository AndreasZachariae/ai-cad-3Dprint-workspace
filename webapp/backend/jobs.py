"""Build jobs: `cad build` from the web UI, one per project at a time (spec §13.3, M6 task 4).

A build runs `cadlib.build.run_worker` (the same subprocess as `cad build`) in a thread and
publishes `build_progress` events: `started`, one `stage` per finished pipeline stage, then
`finished` with the summary. The build uses the overrides in project.yaml `params:` only, so
its report is the one `cad changelog` accepts.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import secrets
from dataclasses import dataclass, field
from typing import Any

from cadlib import build
from cadlib.project import Project
from cadlib.status import build_state
from webapp.backend.events import EventBus


class Busy(RuntimeError):
    """Another build or Claude run holds the project (→ 409)."""


@dataclass
class BuildJob:
    id: str
    slug: str
    started: str
    status: str = "running"  # running | ok | errors | failed
    stages: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    task: asyncio.Task | None = field(default=None, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "slug": self.slug,
            "started": self.started,
            "status": self.status,
            "stages": self.stages,
            "summary": self.summary,
            "error": self.error,
        }


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class BuildManager:
    def __init__(self, bus: EventBus, timeout: float = build.DEFAULT_TIMEOUT_S) -> None:
        self.bus = bus
        self.timeout = timeout
        self.active: dict[str, BuildJob] = {}
        self.last: dict[str, BuildJob] = {}

    def is_running(self, slug: str) -> bool:
        return slug in self.active

    def start(self, project: Project, *, render: bool = True, drawings: bool = True) -> BuildJob:
        """Start a build (must be called on the event loop). Raises Busy."""
        slug = project.slug
        if slug in self.active:
            raise Busy(f"a build of {slug} is already running ({self.active[slug].id})")
        job = BuildJob(
            id=f"b-{dt.datetime.now():%Y%m%dT%H%M%S}-{secrets.token_hex(2)}",
            slug=slug,
            started=_now(),
        )
        self.active[slug] = job
        self.bus.publish("build_progress", {"slug": slug, "build_id": job.id, "phase": "started"})
        job.task = asyncio.get_running_loop().create_task(self._run(project, job, render, drawings))
        return job

    async def _run(self, project: Project, job: BuildJob, render: bool, drawings: bool) -> None:
        def progress(stage: str, seconds: float) -> None:  # worker reader thread
            item = {"stage": stage, "seconds": seconds}
            job.stages.append(item)
            self.bus.publish(
                "build_progress",
                {"slug": job.slug, "build_id": job.id, "phase": "stage", **item},
            )

        try:
            report = await asyncio.to_thread(
                build.run_worker,
                project,
                "build",
                None,
                render=render,
                timeout=self.timeout,
                drawings=drawings,
                progress=progress,
            )
            job.status = build_state(report)
            job.summary = {
                "ok": report.get("ok", False),
                "checks": report.get("summary", {}).get("checks"),
                "requirements": report.get("summary", {}).get("requirements"),
                "duration_s": report["build"].get("duration_s"),
                "parts": [p["name"] for p in report.get("parts", [])],
            }
            job.error = report["build"].get("error")
        except Exception as exc:  # noqa: BLE001 - reported to the UI, never raised
            job.status = "failed"
            job.error = {"stage": "backend", "message": f"{type(exc).__name__}: {exc}"}
        finally:
            self.active.pop(job.slug, None)
            self.last[job.slug] = job
            self.bus.publish(
                "build_progress",
                {
                    "slug": job.slug,
                    "build_id": job.id,
                    "phase": "finished",
                    "status": job.status,
                    "summary": job.summary,
                    "error": job.error,
                },
            )

    async def shutdown(self) -> None:
        tasks = [j.task for j in self.active.values() if j.task]
        for task in tasks:
            task.cancel()
