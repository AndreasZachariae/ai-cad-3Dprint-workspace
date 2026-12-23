"""Headless Claude runs from the web UI (spec §10.4, §13.3; M6 task 6).

    claude -p "/cad-apply <slug>[ <instruction>]" --output-format stream-json --verbose \
           --permission-mode acceptEdits --max-turns <N> [--model <m>] [--effort <e>]

runs in the repository root, so `.claude/settings.json` (permissions, guard hook) and
CLAUDE.md apply as in VS Code. Flags verified against Claude Code 2.1.353 (decisions D-038).

One run per project and one globally (both enforced in the backend process; a lock file
`output/runs/active.json` shows the running run to other tools). The raw stream is stored as
`output/runs/<id>.stream.jsonl`, the condensed log as `<id>.log.jsonl` and the metadata as
`<id>.json`; `cad build` keeps `output/runs/`. Cancel sends SIGTERM to the run's process
group, then SIGKILL after a grace period.

Model and effort are chosen per run in the web UI (decisions D-054); `/api/claude` lists the
choices and the recommended preset per kind of run, so the UI always shows what will run.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cadlib.project import Project
from webapp.backend.events import EventBus

log = logging.getLogger("cad.web")

# Gathering photos, reference files and web pages before the first model takes turns: a
# first model used 91 of 100 (D-061). The 5-round loop still bounds a run.
DEFAULT_MAX_TURNS = 200
STREAM_LIMIT = 32 * 1024 * 1024  # one stream-json line can hold a whole file read
PREVIEW_CHARS = 400
TEXT_CHARS = 4000
CANCEL_GRACE_S = 5.0
# Credentials that make `claude -p` bill an API account instead of the Claude plan login
# (code.claude.com/docs/en/authentication: in `-p` mode an API key is always used when set).
API_KEY_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def billing(env: dict[str, str] | None = None) -> dict[str, str]:
    """What a headless run is charged to, for the note in the web UI (decisions D-058).

    With the Claude plan login (no API key in the server's environment) `claude -p` counts
    against the same usage limits as Claude Code in VS Code: no API, no extra charge unless
    the plan has usage credits (extra usage) turned on. With an API key it bills that key.
    """
    env = os.environ if env is None else env
    key = next((v for v in API_KEY_VARS if env.get(v)), None)
    if key:
        return {
            "billing": "api_key",
            "note": f"{key} is set for the server, so Claude runs are billed to that API "
            "account at API prices, not to your Claude plan. Unset it and restart `cad serve` "
            "to use your plan.",
        }
    return {
        "billing": "plan",
        "note": "Runs use your Claude Code login, like the chat in VS Code: they count against "
        "the same plan usage limits (5-hour and weekly) and cost nothing extra, unless usage "
        "credits (extra usage) are turned on for your plan. Larger models use the limits "
        "faster (× usage: relative to Opus, from the API prices).",
    }


# The models offered per run (D-054, D-059). `id` is the key the web UI sends; `model` is the
# exact model id passed to `claude --model`, so the dialog shows exactly what will run (the
# CLI's aliases move to a new model with a CLI update, and differ between plans). `cost`:
# price per token relative to Opus (API list prices, 2026-12); on a Claude plan the same
# ratio says how much faster a model uses the usage limits. Opus 5.6 and Sonnet 5.6 need
# Claude Code >= MIN_CLI.
MIN_CLI = "2.1.354"
MODELS: list[dict[str, Any]] = [
    {
        "id": "fable",
        "model": "claude-fable-5-2",
        "label": "Fable 5.2",
        "cost": 2.0,
        "hint": "most capable; uses about 2x as much as Opus. For hard geometry Opus got wrong.",
    },
    {
        "id": "opus",
        "model": "claude-opus-5-6",
        "label": "Opus 5.6",
        "cost": 1.0,
        "hint": "strong and the standard choice for modelling and changes.",
    },
    {
        "id": "sonnet",
        "model": "claude-sonnet-5-6",
        "label": "Sonnet 5.6",
        "cost": 0.5,
        "hint": "faster, half the usage of Opus. Fine for small, well-described changes.",
    },
    {
        "id": "haiku",
        "model": "claude-haiku-5-5",
        "label": "Haiku 5.5",
        "cost": 0.025,
        "hint": "cheapest and fastest; only for trivial edits (a value, a text).",
    },
]
MODEL_IDS = tuple(m["id"] for m in MODELS)
MODEL_BY_ID = {m["id"]: m["model"] for m in MODELS}


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORT_HINTS = {
    "low": "quick, few tool calls; trivial edits only",
    "medium": "balanced; enough for most changes",
    "high": "thorough; new models, photos, several requests",
    "xhigh": "very thorough; slower, more tokens",
    "max": "no limit on thinking; slowest and most expensive",
}
# The preset the web UI selects first, per kind of run. The owner can change it per run.
RECOMMENDED: dict[str, dict[str, str]] = {
    "new": {
        "model": "opus",
        "effort": "high",
        "why": "A first model from scratch: reading the photos, choosing the geometry and up "
        "to 5 build rounds need careful reasoning.",
    },
    "change": {
        "model": "opus",
        "effort": "medium",
        "why": "A small, well-described change: Opus at medium effort is enough; choose high "
        "if a run misses the point.",
    },
    "change_large": {
        "model": "opus",
        "effort": "high",
        "why": "Photos, a long description or several requests: Opus at high effort reads "
        "and checks more before it edits.",
    },
}


def claude_options() -> dict[str, Any]:
    """Choices and recommended presets for `/api/claude`."""
    return {
        "models": MODELS,
        "efforts": [{"id": e, "hint": EFFORT_HINTS[e]} for e in EFFORTS],
        "recommended": RECOMMENDED,
    }


class RunBusy(RuntimeError):
    """A run is already active for this project or globally (→ 409)."""


def runs_dir(project: Project) -> Path:
    return project.output_dir / "runs"


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def prompt_for(slug: str, instruction: str = "") -> str:
    instruction = " ".join(instruction.split())
    return f"/cad-apply {slug}" + (f" {instruction}" if instruction else "")


def claude_command(
    base: list[str],
    prompt: str,
    max_turns: int,
    model: str | None = None,
    effort: str | None = None,
) -> list[str]:
    cmd = [
        *base,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "acceptEdits",
        "--max-turns",
        str(max_turns),
    ]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    return cmd


# --- stream-json → condensed log ------------------------------------------------------


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n] + f"… ({len(text) - n} more chars)"


def _tool_summary(name: str, args: dict[str, Any]) -> str:
    if name == "Bash":
        return str(args.get("command", ""))
    for key in ("file_path", "path", "notebook_path", "pattern", "url", "query", "skill"):
        if key in args:
            return str(args[key])
    if name.startswith("mcp__"):
        code = args.get("code") or args.get("script")
        if isinstance(code, str):
            return code.strip().splitlines()[0] if code.strip() else ""
    return _clip(json.dumps(args, ensure_ascii=False), 200)


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
            elif isinstance(item, dict) and item.get("type") == "image":
                parts.append("[image]")
        return "\n".join(parts)
    return ""


def condense(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """One stream-json message → zero or more log events for the UI."""
    kind = msg.get("type")
    if kind == "system" and msg.get("subtype") == "init":
        return [
            {
                "kind": "init",
                "model": msg.get("model"),
                "session_id": msg.get("session_id"),
                "permission_mode": msg.get("permissionMode"),
                "version": msg.get("claude_code_version"),
            }
        ]
    if kind == "assistant":
        out = []
        for block in (msg.get("message") or {}).get("content") or []:
            if block.get("type") == "text" and block.get("text", "").strip():
                out.append({"kind": "text", "text": _clip(block["text"], TEXT_CHARS)})
            elif block.get("type") == "tool_use":
                name = block.get("name", "?")
                out.append(
                    {
                        "kind": "tool",
                        "id": block.get("id"),
                        "name": name,
                        "summary": _clip(_tool_summary(name, block.get("input") or {}), 300),
                    }
                )
        return out
    if kind == "user":
        out = []
        content = (msg.get("message") or {}).get("content")
        # Calls Claude Code refused before running (permission rules, the guard hook): the
        # model sees the refusal and usually retries another way, so the UI shows them as a
        # warning, not as a failure.
        rejected = {
            m.get("id")
            for m in msg.get("tool_result_meta") or []
            if isinstance(m, dict)
            and (m.get("permission_decision") or {}).get("decision") == "reject"
        }
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    event = {
                        "kind": "tool_result",
                        "id": block.get("tool_use_id"),
                        "is_error": bool(block.get("is_error")),
                        "preview": _clip(_result_text(block.get("content")), PREVIEW_CHARS),
                    }
                    if block.get("tool_use_id") in rejected:
                        event["denied"] = True
                    out.append(event)
        return out
    if kind == "result":
        return [
            {
                "kind": "result",
                "subtype": msg.get("subtype"),
                "is_error": bool(msg.get("is_error")),
                "num_turns": msg.get("num_turns"),
                "duration_ms": msg.get("duration_ms"),
                "total_cost_usd": msg.get("total_cost_usd"),
                "text": _clip(str(msg.get("result") or ""), TEXT_CHARS),
            }
        ]
    return []  # rate limits, partial messages, hooks: raw stream only


# --- runs -----------------------------------------------------------------------------


@dataclass
class Run:
    id: str
    slug: str
    prompt: str
    command: list[str]
    max_turns: int
    started: str
    model: str | None = None  # CLI alias; None: the CLI's own default
    effort: str | None = None
    status: str = "running"  # running | succeeded | failed | cancelled | interrupted
    ended: str | None = None
    exit_code: int | None = None
    result: dict[str, Any] | None = None
    session_id: str | None = None
    stderr_tail: list[str] = field(default_factory=list)
    events: int = 0
    process: asyncio.subprocess.Process | None = field(default=None, repr=False)
    task: asyncio.Task | None = field(default=None, repr=False)
    cancel_requested: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "slug": self.slug,
            "prompt": self.prompt,
            "command": self.command,
            "max_turns": self.max_turns,
            "model": self.model,
            "effort": self.effort,
            "started": self.started,
            "status": self.status,
            "ended": self.ended,
            "exit_code": self.exit_code,
            "result": self.result,
            "session_id": self.session_id,
            "stderr_tail": self.stderr_tail,
            "events": self.events,
        }


class RunManager:
    def __init__(
        self,
        bus: EventBus,
        repo_root: Path,
        claude_cmd: list[str] | None = None,
        max_turns: int = DEFAULT_MAX_TURNS,
        cancel_grace_s: float = CANCEL_GRACE_S,
    ) -> None:
        self.bus = bus
        self.repo_root = repo_root
        self.claude_cmd = claude_cmd or ["claude"]
        self.max_turns = max_turns
        self.cancel_grace_s = cancel_grace_s
        self.active: dict[str, Run] = {}  # slug → run
        self._projects: dict[str, Project] = {}
        self._cli_version: str | None = None

    # -- availability ------------------------------------------------------------------

    def available(self) -> bool:
        exe = self.claude_cmd[0]
        return bool(shutil.which(exe) or Path(exe).is_file())

    def cli_version(self) -> str | None:
        """`claude --version` ("2.1.355"), asked once; None when it cannot be read."""
        if self._cli_version is None and self.available():
            try:
                out = subprocess.run(
                    [*self.claude_cmd, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    cwd=self.repo_root,
                ).stdout
            except (OSError, subprocess.SubprocessError):
                return None
            match = re.search(r"\b(\d+\.\d+\.\d+)\b", out)
            self._cli_version = match.group(1) if match else ""
        return self._cli_version or None

    def cli_info(self) -> dict[str, Any]:
        """Version of the CLI and whether it knows the offered models (MIN_CLI)."""
        version = self.cli_version()
        outdated = bool(version) and _version_tuple(version) < _version_tuple(MIN_CLI)
        return {"cli_version": version, "min_cli": MIN_CLI, "cli_outdated": outdated}

    def is_running(self, slug: str) -> bool:
        return slug in self.active

    # -- start -------------------------------------------------------------------------

    def start(
        self,
        project: Project,
        instruction: str = "",
        max_turns: int | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> Run:
        """Start a run (on the event loop). Raises RunBusy, ValueError (unknown model or
        effort) and FileNotFoundError (no CLI)."""
        if model is not None and model not in MODEL_IDS:
            raise ValueError(f"unknown model {model!r}: one of {', '.join(MODEL_IDS)}")
        if effort is not None and effort not in EFFORTS:
            raise ValueError(f"unknown effort {effort!r}: one of {', '.join(EFFORTS)}")
        if project.slug in self.active:
            raise RunBusy(f"a Claude run for {project.slug} is already running")
        if self.active:
            other = next(iter(self.active.values()))
            raise RunBusy(f"a Claude run is already running for {other.slug} (one at a time)")
        if not self.available():
            raise FileNotFoundError(f"{self.claude_cmd[0]!r} not found")
        turns = max_turns or self.max_turns
        prompt = prompt_for(project.slug, instruction)
        run = Run(
            id=f"{dt.datetime.now():%Y%m%dT%H%M%S}-{secrets.token_hex(2)}",
            slug=project.slug,
            prompt=prompt,
            command=claude_command(
                self.claude_cmd, prompt, turns, MODEL_BY_ID[model] if model else None, effort
            ),
            max_turns=turns,
            started=_now(),
            model=model,
            effort=effort,
        )
        self.active[project.slug] = run
        self._projects[project.slug] = project
        runs_dir(project).mkdir(parents=True, exist_ok=True)
        self._write_meta(project, run)
        self._lock_file(project).write_text(json.dumps(run.as_dict(), indent=2), encoding="utf-8")
        self._emit(
            project,
            run,
            {
                "kind": "status",
                "status": "running",
                "prompt": prompt,
                "model": model,
                "model_id": MODEL_BY_ID[model] if model else None,
                "effort": effort,
            },
        )
        run.task = asyncio.get_running_loop().create_task(self._run(project, run))
        return run

    def _lock_file(self, project: Project) -> Path:
        return runs_dir(project) / "active.json"

    def _write_meta(self, project: Project, run: Run) -> None:
        folder = runs_dir(project)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{run.id}.json").write_text(
            json.dumps(run.as_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def _emit(self, project: Project, run: Run, event: dict[str, Any]) -> None:
        run.events += 1
        event = {"seq": run.events, "time": _now(), **event}
        folder = runs_dir(project)
        folder.mkdir(parents=True, exist_ok=True)  # survives an rm of output/ by the owner
        with (folder / f"{run.id}.log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        self.bus.publish("run_log", {"slug": run.slug, "run_id": run.id, "event": event})

    async def _run(self, project: Project, run: Run) -> None:
        env = dict(os.environ)
        env.pop("CLAUDECODE", None)  # a nested run must not think it is inside the chat
        # `cad status` and `cad questions add` read it: nobody can answer in a chat here, so
        # questions go to the web UI's form and the run stops (D-061).
        env["CAD_RUN_ID"] = run.id
        stream_path = runs_dir(project) / f"{run.id}.stream.jsonl"
        try:
            proc = await asyncio.create_subprocess_exec(
                *run.command,
                cwd=self.repo_root,
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
                limit=STREAM_LIMIT,
            )
            run.process = proc
            stderr_task = asyncio.create_task(self._read_stderr(project, run, proc))
            assert proc.stdout is not None
            while True:
                raw = await proc.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                runs_dir(project).mkdir(parents=True, exist_ok=True)
                with stream_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
                try:
                    msg = json.loads(line)
                except ValueError:
                    self._emit(project, run, {"kind": "stdout", "text": _clip(line, 400)})
                    continue
                if msg.get("type") == "system" and msg.get("subtype") == "init":
                    run.session_id = msg.get("session_id")
                for event in condense(msg):
                    if event["kind"] == "result":
                        run.result = event
                    self._emit(project, run, event)
            run.exit_code = await proc.wait()
            await stderr_task
            if run.cancel_requested:
                run.status = "cancelled"
            elif run.exit_code == 0 and run.result and not run.result["is_error"]:
                run.status = "succeeded"
            else:
                run.status = "failed"
        except asyncio.CancelledError:
            await self._terminate(run)
            run.status = "interrupted"
            raise
        except Exception as exc:  # noqa: BLE001 - reported in the log, never raised
            log.exception("claude run %s failed", run.id)
            run.status = "failed"
            run.stderr_tail.append(f"{type(exc).__name__}: {exc}")
        finally:
            run.ended = _now()
            self.active.pop(run.slug, None)
            with contextlib.suppress(OSError):
                self._lock_file(project).unlink()
            self._write_meta(project, run)
            self._emit(
                project,
                run,
                {
                    "kind": "status",
                    "status": run.status,
                    "exit_code": run.exit_code,
                    "result": run.result,
                    "stderr_tail": run.stderr_tail[-10:],
                },
            )

    async def _read_stderr(self, project: Project, run: Run, proc) -> None:
        assert proc.stderr is not None
        while True:
            raw = await proc.stderr.readline()
            if not raw:
                return
            text = raw.decode("utf-8", errors="replace").rstrip()
            if text:
                run.stderr_tail = [*run.stderr_tail[-49:], text]
                self._emit(project, run, {"kind": "stderr", "text": _clip(text, 400)})

    # -- cancel ------------------------------------------------------------------------

    async def cancel(self, slug: str, run_id: str) -> Run:
        run = self.active.get(slug)
        if run is None or run.id != run_id:
            raise KeyError(run_id)
        run.cancel_requested = True
        project = self._projects[slug]
        self._emit(project, run, {"kind": "status", "status": "cancelling"})
        await self._terminate(run)
        if run.task is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(asyncio.shield(run.task), self.cancel_grace_s + 5)
        return run

    async def _terminate(self, run: Run) -> None:
        proc = run.process
        if proc is None or proc.returncode is not None:
            return
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(proc.wait(), self.cancel_grace_s)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()

    async def shutdown(self) -> None:
        for run in list(self.active.values()):
            run.cancel_requested = True
            await self._terminate(run)

    # -- history -----------------------------------------------------------------------

    def list_runs(self, project: Project) -> list[dict[str, Any]]:
        folder = runs_dir(project)
        if not folder.is_dir():
            return []
        out = []
        for path in sorted(folder.glob("*.json"), reverse=True):
            if path.name == "active.json":
                continue
            out.append(self.get(project, path.stem))
        return [r for r in out if r]

    def get(self, project: Project, run_id: str) -> dict[str, Any] | None:
        active = self.active.get(project.slug)
        if active and active.id == run_id:
            return active.as_dict()
        path = runs_dir(project) / f"{run_id}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if data.get("status") == "running":  # left over from a stopped backend
            data["status"] = "interrupted"
        return data

    def log(self, project: Project, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        path = runs_dir(project) / f"{run_id}.log.jsonl"
        if not path.is_file():
            return []
        events = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("seq", 0) > after:
                events.append(event)
        return events

    def recover(self, projects: list[Project]) -> None:
        """On startup: runs left 'running' by a stopped backend become 'interrupted'."""
        for project in projects:
            lock = self._lock_file(project)
            if not lock.is_file():
                continue
            with contextlib.suppress(OSError, ValueError):
                data = json.loads(lock.read_text(encoding="utf-8"))
                meta = runs_dir(project) / f"{data['id']}.json"
                saved = json.loads(meta.read_text(encoding="utf-8"))
                if saved.get("status") == "running":
                    saved["status"] = "interrupted"
                    saved["ended"] = saved.get("ended") or _now()
                    meta.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
            with contextlib.suppress(OSError):
                lock.unlink()
