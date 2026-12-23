"""Server-sent events: an in-process broadcast bus and the `projects/` file watcher.

Event names (spec §13.4): `project_changed`, `build_progress`, `run_log`.
Every event's data is a JSON object with at least `slug`.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger("cad.web")

QUEUE_SIZE = 2000
# First path part inside a project → the area the UI refreshes.
AREAS = {
    "project.yaml": "project",
    "model.py": "model",
    "analysis.py": "model",
    "requirements.md": "requirements",
    "requests": "requests",
    "questions": "questions",
    "measurements": "measurements",
    "input": "input",
    "output": "output",
    "report.md": "report",
    "changelog.md": "changelog",
}
IGNORED_PARTS = {"__pycache__", ".thumbs", ".git", ".pytest_cache", ".ruff_cache"}
MAX_FILES_PER_EVENT = 50
BUILD_AREAS = {"output", "report"}  # written by `cad build`: held until the build is quiet


@dataclass(frozen=True)
class Event:
    id: int
    name: str
    data: dict[str, Any]


class EventBus:
    """Fan-out of events to every SSE subscriber. `publish` is safe from any thread."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[Event]] = set()
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, name: str, data: dict[str, Any]) -> None:
        with self._lock:
            event = Event(next(self._ids), name, data)
        loop = self._loop
        if loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._deliver(event)
        elif not loop.is_closed():
            loop.call_soon_threadsafe(self._deliver, event)

    def _deliver(self, event: Event) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:  # a stalled client: drop it, the browser reconnects
                self._subscribers.discard(queue)
                log.warning("dropping a stalled event subscriber")

    async def subscribe(self, slug: str | None = None) -> AsyncIterator[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue(QUEUE_SIZE)
        self._subscribers.add(queue)
        try:
            while True:
                event = await queue.get()
                if slug is None or event.data.get("slug") == slug:
                    yield event
        finally:
            self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


def classify(root: Path, path: Path) -> tuple[str, str, str] | None:
    """(slug, path inside the project, area) for a changed path, or None to ignore it."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return None
    parts = rel.parts
    if not parts or parts[0].startswith("."):
        return None
    if any(p in IGNORED_PARTS for p in parts):
        return None
    if len(parts) >= 3 and parts[1] == "output" and parts[2] == "runs":
        return None  # Claude run logs: streamed as run_log events instead
    if parts[-1].endswith((".swp", "~", ".tmp")):
        return None
    slug = parts[0]
    inner = "/".join(parts[1:])
    area = AREAS.get(parts[1], "other") if len(parts) > 1 else "project"
    return slug, inner, area


def group_changes(root: Path, changes) -> dict[str, dict[str, Any]]:
    """watchfiles changes → one `project_changed` payload per project."""
    grouped: dict[str, dict[str, Any]] = {}
    for _change, raw in changes:
        found = classify(root, Path(raw))
        if found is None:
            continue
        slug, inner, area = found
        entry = grouped.setdefault(slug, {"slug": slug, "files": set(), "areas": set()})
        entry["areas"].add(area)
        if inner:
            entry["files"].add(inner)
    out = {}
    for slug, entry in grouped.items():
        files = sorted(entry["files"])
        out[slug] = {
            "slug": slug,
            "areas": sorted(entry["areas"]),
            "files": files[:MAX_FILES_PER_EVENT],
            "count": len(files),
        }
    return out


def _merge(into: dict[str, Any], payload: dict[str, Any]) -> None:
    into["areas"] = sorted(set(into["areas"]) | set(payload["areas"]))
    files = sorted(set(into["files"]) | set(payload["files"]))
    into["count"] = len(files)
    into["files"] = files[:MAX_FILES_PER_EVENT]


async def watch_projects(
    root: Path,
    bus: EventBus,
    stop: asyncio.Event,
    debounce_ms: int = 300,
    output_quiet_s: float = 1.0,
    building: Callable[[str], bool] = lambda slug: False,
) -> None:
    """Publish `project_changed` for changes below `root`, grouped per project.

    Source changes (model.py, project.yaml, requests, inputs, ...) go out after the
    `debounce_ms` debounce. Changes that only touch build results (`output/`, `report.md`;
    a dozen files per build) are held back until they have been quiet for `output_quiet_s`,
    so the UI reloads the viewer once per build, not once per file. While `building(slug)` is
    true (a build the server started), they are held until it ends, however long the pauses
    between the build's writes are (D-040, M8: a slow machine paused for more than 1 s).
    """
    from watchfiles import awatch

    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    held: dict[str, dict[str, Any]] = {}
    last_change: dict[str, float] = {}
    loop = asyncio.get_running_loop()

    async def flush_held() -> None:
        while not stop.is_set():
            await asyncio.sleep(0.1)
            now = loop.time()
            quiet = [s for s, t in last_change.items() if now - t >= output_quiet_s]
            for slug in [s for s in quiet if not building(s)]:
                last_change.pop(slug, None)
                payload = held.pop(slug, None)
                if payload:
                    bus.publish("project_changed", payload)

    flusher = asyncio.create_task(flush_held())
    log.info("watching %s", root)
    try:
        async for changes in awatch(
            root, debounce=debounce_ms, step=50, stop_event=stop, recursive=True
        ):
            for slug, payload in group_changes(root, changes).items():
                if set(payload["areas"]) <= BUILD_AREAS:
                    if slug in held:
                        _merge(held[slug], payload)
                    else:
                        held[slug] = payload
                    last_change[slug] = loop.time()
                else:
                    bus.publish("project_changed", payload)
    except Exception:  # noqa: BLE001 - the server keeps running without live sync
        log.exception("file watcher stopped")
    finally:
        flusher.cancel()
