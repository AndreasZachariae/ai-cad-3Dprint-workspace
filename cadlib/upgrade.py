"""`cad toolchain upgrade` and `cad toolchain outdated` (spec §7.3, M8).

An upgrade changes the toolchain as one unit and keeps the result only if everything passes:

    snapshot → bump pins → uv lock → uv sync --frozen → (npm install + frontend build)
    → cad toolchain skills → cad toolchain docs (+ API index) → golden regression
    → cad toolchain lock → cad doctor --no-vscode

Any failure (or Ctrl+C) restores the snapshot (pins, uv.lock, npm files, the lock file, the
vendored skills and docs), re-syncs the venv from the restored uv.lock and checks the result
with `cad doctor --no-vscode`. `--dry-run` runs every step and then rolls back anyway.

Steps that need the new package versions run in subprocesses: this process keeps the old
modules imported. The steps are a class so the tests can replace them (tests/test_upgrade.py).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from cadlib import toolchain

Log = Callable[[str], None]

# Files and folders an upgrade may change, relative to the repo root. All of them are
# snapshotted before the first change and restored on rollback.
SNAPSHOT_FILES = (
    "pyproject.toml",
    "uv.lock",
    "toolchain/toolchain.lock.json",
    ".devcontainer/devcontainer.json",
    "webapp/frontend/package.json",
    "webapp/frontend/package-lock.json",
)
SNAPSHOT_DIRS = ("toolchain/docs", "toolchain/third_party")
SNAPSHOT_GLOBS = (".claude/skills/b123d-*",)  # build123d-mcp's skills (D-015)
FRONTEND = "webapp/frontend"


class UpgradeError(Exception):
    """Bad request (unknown component, no network, pins already drifted). Nothing changed."""


class StepFailed(Exception):
    def __init__(self, step: str, detail: str):
        super().__init__(f"{step} failed")
        self.step = step
        self.detail = detail


@dataclasses.dataclass(frozen=True)
class Bump:
    name: str  # normalized Python name, or the npm package name
    kind: str  # "python" | "npm"
    old: str
    new: str

    @property
    def changes(self) -> bool:
        return self.old != self.new


# --------------------------------------------------------------------------- versions


def _version_key(version: str):
    from packaging.version import Version

    return Version(version)


def latest_pypi(name: str) -> str:
    """Newest stable, not yanked release on PyPI (spec §7: no pre-releases)."""
    from packaging.version import InvalidVersion, Version

    try:
        data = json.loads(toolchain._fetch(f"https://pypi.org/pypi/{name}/json", timeout=30))
    except OSError as exc:
        raise UpgradeError(f"cannot reach PyPI for {name}: {exc}") from exc
    stable = []
    for version, files in data.get("releases", {}).items():
        try:
            parsed = Version(version)
        except InvalidVersion:
            continue
        if files and not all(f.get("yanked") for f in files) and not parsed.is_prerelease:
            stable.append(parsed)
    if not stable:
        raise UpgradeError(f"PyPI has no stable release of {name}")
    return str(max(stable))


def latest_npm(name: str) -> str:
    """The `latest` dist-tag on npm (stable by npm convention)."""
    try:
        data = json.loads(toolchain._fetch(f"https://registry.npmjs.org/{name}/latest", timeout=30))
    except OSError as exc:
        raise UpgradeError(f"cannot reach npm for {name}: {exc}") from exc
    return data["version"]


def components(lock: dict) -> dict[str, tuple[str, str]]:
    """Upgradable components: name → (kind, locked version)."""
    out = {name: ("python", version) for name, version in lock["python"].items()}
    out.update({name: ("npm", version) for name, version in lock["npm"].items()})
    return out


def plan(
    specs: list[str],
    lock: dict,
    latest: Callable[[str, str], str] | None = None,
) -> list[Bump]:
    """Bumps for `name` / `name==version` specs; no specs means every component to latest."""
    known = components(lock)
    latest = latest or (lambda name, kind: latest_npm(name) if kind == "npm" else latest_pypi(name))
    wanted: dict[str, str | None] = {}
    for spec in specs or list(known):
        name, _, version = spec.partition("==")
        key = name if name in known else toolchain.normalize(name)
        if key not in known:
            raise UpgradeError(
                f"unknown component {name!r}; the toolchain has: {', '.join(sorted(known))}"
            )
        if version and not re.fullmatch(r"\d+(\.\d+)*", version):
            raise UpgradeError(f"{spec}: give an exact release version such as {key}==1.2.3")
        wanted[key] = version or None
    bumps = []
    for name, version in wanted.items():
        kind, old = known[name]
        bumps.append(Bump(name, kind, old, version or latest(name, kind)))
    return bumps


def outdated(log: Log = print) -> int:
    """Print locked vs. latest stable versions. Changes nothing."""
    lock = toolchain.read_lock()
    try:
        bumps = plan([], lock)
    except UpgradeError as exc:
        log(f"error: {exc}")
        return 2
    width = max([len("component"), *(len(b.name) for b in bumps)]) + 2
    log(f"{'component':<{width}} {'locked':<12} {'latest stable':<14}")
    for bump in bumps:
        mark = "  <- newer" if _version_key(bump.new) > _version_key(bump.old) else ""
        log(f"{bump.name:<{width}} {bump.old:<12} {bump.new:<14}{mark}")
    log("")
    log("A newer release is only usable if all components accept it together: try it with")
    log("`cad toolchain upgrade <name>==<version> --dry-run` (changes nothing in the end).")
    return 0


# --------------------------------------------------------------------------- pin edits


def _name_pattern(name: str) -> str:
    """Regex for a distribution name in any spelling (bd_warehouse == bd-warehouse)."""
    return "[-_.]".join(re.escape(part) for part in re.split(r"[-_.]+", name))


def set_python_pin(text: str, name: str, old: str, new: str) -> str:
    pattern = re.compile(rf'"({_name_pattern(name)})(\s*==\s*){re.escape(old)}"', re.IGNORECASE)
    result, count = pattern.subn(lambda m: f'"{m.group(1)}{m.group(2)}{new}"', text)
    if count != 1:
        raise UpgradeError(f"pyproject.toml: expected one pin {name}=={old}, found {count}")
    return result


def set_extension_pin(text: str, ext: str, new: str) -> str:
    pattern = re.compile(rf'"{re.escape(ext)}@\d+(?:\.\d+)*"')
    result, count = pattern.subn(f'"{ext}@{new}"', text)
    if count != 1:
        raise UpgradeError(f"devcontainer.json: expected one pin {ext}@..., found {count}")
    return result


def set_npm_pin(text: str, name: str, old: str, new: str) -> str:
    pattern = re.compile(rf'("{re.escape(name)}"\s*:\s*"){re.escape(old)}"')
    result, count = pattern.subn(lambda m: f'{m.group(1)}{new}"', text)
    if count != 1:
        raise UpgradeError(f"package.json: expected one pin {name}: {old}, found {count}")
    return result


def extension_for(package: str) -> str | None:
    """The VS Code extension that must have the same version as `package` (D-011)."""
    for ext, pkg in toolchain.TOOLCHAIN_EXTENSIONS.items():
        if toolchain.normalize(pkg) == package:
            return ext
    return None


def apply_bumps(root: Path, bumps: list[Bump], log: Log) -> None:
    pyproject = root / "pyproject.toml"
    devcontainer = root / ".devcontainer" / "devcontainer.json"
    package = root / FRONTEND / "package.json"
    for bump in bumps:
        if not bump.changes:
            continue
        if bump.kind == "python":
            pyproject.write_text(
                set_python_pin(pyproject.read_text(), bump.name, bump.old, bump.new)
            )
            log(f"pin   pyproject.toml: {bump.name} {bump.old} -> {bump.new}")
            if ext := extension_for(bump.name):
                devcontainer.write_text(set_extension_pin(devcontainer.read_text(), ext, bump.new))
                log(f"pin   devcontainer.json: {ext}@{bump.new} (must equal {bump.name})")
        else:
            package.write_text(set_npm_pin(package.read_text(), bump.name, bump.old, bump.new))
            log(f"pin   {FRONTEND}/package.json: {bump.name} {bump.old} -> {bump.new}")


# --------------------------------------------------------------------------- snapshot


class Snapshot:
    """Copies of everything an upgrade may change, restorable byte for byte."""

    def __init__(self, root: Path, dest: Path):
        self.root, self.dest = root, dest
        self.files: dict[str, bool] = {}  # rel path -> existed
        self.dirs: dict[str, bool] = {}
        for rel in SNAPSHOT_FILES:
            src = root / rel
            self.files[rel] = src.is_file()
            if src.is_file():
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest / rel)
        globbed = [p.relative_to(root).as_posix() for g in SNAPSHOT_GLOBS for p in root.glob(g)]
        for rel in (*SNAPSHOT_DIRS, *globbed):
            src = root / rel
            self.dirs[rel] = src.is_dir()
            if src.is_dir():
                shutil.copytree(src, dest / rel, symlinks=True)

    def restore(self) -> None:
        for rel, existed in self.files.items():
            target = self.root / rel
            if existed:
                shutil.copy2(self.dest / rel, target)
            elif target.exists():
                target.unlink()
        # Folders created by the upgrade that match a snapshotted glob go too.
        current = {
            p.relative_to(self.root).as_posix() for g in SNAPSHOT_GLOBS for p in self.root.glob(g)
        }
        for rel in sorted(current - set(self.dirs)):
            shutil.rmtree(self.root / rel)
        for rel, existed in self.dirs.items():
            target = self.root / rel
            if target.exists():
                shutil.rmtree(target)
            if existed:
                shutil.copytree(self.dest / rel, target, symlinks=True)


# --------------------------------------------------------------------------- steps


class Steps:
    """The real upgrade steps. Each raises StepFailed with the tail of its output."""

    def __init__(self, root: Path, log: Log):
        self.root, self.log = root, log

    def _run(self, step: str, cmd: list[str], timeout: float) -> str:
        shown = " ".join(
            "cad" if c == "cadlib.cli" else c for c in cmd if c not in (sys.executable, "-m")
        )
        self.log(f"$ {shown}")
        try:
            proc = subprocess.run(
                cmd, cwd=self.root, capture_output=True, text=True, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            raise StepFailed(step, f"timed out after {timeout:.0f} s") from None
        except OSError as exc:
            raise StepFailed(step, str(exc)) from None
        output = (proc.stdout + proc.stderr).strip()
        if proc.returncode != 0:
            raise StepFailed(step, "\n".join(output.splitlines()[-25:]))
        return output

    def _cad(self, step: str, *args: str, timeout: float = 600) -> str:
        return self._run(step, [sys.executable, "-m", "cadlib.cli", *args], timeout)

    def resolve(self) -> None:
        self._run("resolve (uv lock)", ["uv", "lock"], 600)

    def install(self) -> None:
        self._run("install (uv sync --frozen)", ["uv", "sync", "--frozen"], 900)

    def frontend(self, install: str = "install") -> None:
        """`npm install` after a pin change (updates package-lock), `npm ci` on rollback."""
        self._run(
            f"npm {install}", ["npm", install, "--no-audit", "--no-fund", "--prefix", FRONTEND], 900
        )
        self._run("frontend build", ["npm", "run", "build", "--prefix", FRONTEND], 600)

    def skills(self) -> None:
        self._cad("skills (cad toolchain skills)", "toolchain", "skills")

    def docs(self) -> None:
        self._cad("docs (cad toolchain docs)", "toolchain", "docs")

    def golden(self) -> dict:
        passed, entry = toolchain.golden_regression(self.log)
        if not passed:
            raise StepFailed("golden regression", entry["result"])
        return entry

    def lock(self, golden: dict) -> None:
        self._cad("lock (cad toolchain lock)", "toolchain", "lock")
        lock_path = self.root / "toolchain" / "toolchain.lock.json"
        data = json.loads(lock_path.read_text())
        data["golden_regression"] = golden
        lock_path.write_text(json.dumps(data, indent=2) + "\n")

    def verify(self) -> None:
        self._cad("verify (cad doctor --no-vscode)", "doctor", "--no-vscode", timeout=300)


# --------------------------------------------------------------------------- upgrade


def upgrade(
    specs: list[str],
    dry_run: bool = False,
    log: Log = print,
    steps: Steps | None = None,
    latest: Callable[[str, str], str] | None = None,
) -> int:
    """Run an upgrade. Exit code: 0 upgraded (or dry run passed, or nothing to do),
    1 rejected and rolled back, 2 bad request or rollback incomplete."""
    root = toolchain.ROOT
    steps = steps or Steps(root, log)
    try:
        lock = toolchain.read_lock()
        drift = {
            n: (v, toolchain.pyproject_pins().get(n))
            for n, v in lock["python"].items()
            if toolchain.pyproject_pins().get(n) != v
        }
        drift.update(
            {
                n: (v, toolchain.npm_pins().get(n))
                for n, v in lock["npm"].items()
                if toolchain.npm_pins().get(n) != v
            }
        )
        if drift:
            raise UpgradeError(
                "pins differ from toolchain.lock.json before the upgrade "
                f"({', '.join(f'{n}: lock {a}, pinned {b}' for n, (a, b) in drift.items())}); "
                "restore them first (`cad doctor` shows how)"
            )
        bumps = plan(specs, lock, latest)
    except UpgradeError as exc:
        log(f"error: {exc}")
        return 2

    changes = [b for b in bumps if b.changes]
    for bump in bumps:
        note = "" if bump.changes else "  (already locked)"
        if bump.changes and _version_key(bump.new) < _version_key(bump.old):
            note = "  (downgrade)"
        log(f"plan  {bump.name}: {bump.old} -> {bump.new}{note}")
    if not changes:
        log("Nothing to upgrade: every requested component is at that version already.")
        return 0

    npm_changed = any(b.kind == "npm" for b in changes)
    backup = Path(tempfile.mkdtemp(prefix="cad-upgrade-"))
    snapshot = Snapshot(root, backup)
    log(f"snapshot -> {backup}")
    started = dt.datetime.now()
    failure: StepFailed | None = None
    try:
        apply_bumps(root, changes, log)
        steps.resolve()
        steps.install()
        if npm_changed:
            steps.frontend("install")
        steps.skills()
        steps.docs()
        golden = steps.golden()
        steps.lock(golden)
        steps.verify()
    except StepFailed as exc:
        failure = exc
    except KeyboardInterrupt:
        failure = StepFailed("upgrade", "interrupted (Ctrl+C)")
    except UpgradeError as exc:
        failure = StepFailed("pin edit", str(exc))

    elapsed = (dt.datetime.now() - started).total_seconds()
    summary = ", ".join(f"{b.name} {b.old} -> {b.new}" for b in changes)
    if failure is None and not dry_run:
        shutil.rmtree(backup, ignore_errors=True)
        log("")
        log(f"UPGRADED in {elapsed:.0f} s: {summary}")
        log("The lock file records the new versions and the golden regression result.")
        if any(extension_for(b.name) for b in changes):
            log("The OCP CAD Viewer extension pin changed: Dev Containers: Rebuild Container.")
        log("Next: log the upgrade in setup/decisions.md, then commit pyproject.toml, uv.lock,")
        log(f"toolchain/ and .claude/skills/ as `toolchain: upgrade {summary}`.")
        return 0

    log("")
    if failure is None:
        log(f"DRY RUN passed in {elapsed:.0f} s: {summary} would be accepted. Rolling back.")
    else:
        log(f"REJECTED at step '{failure.step}' after {elapsed:.0f} s: {summary}")
        for line in failure.detail.splitlines():
            log(f"  | {line}")
        log("Rolling back.")
    if not rollback(snapshot, steps, npm_changed, log):
        log(f"ROLLBACK INCOMPLETE. The snapshot is kept in {backup}; restore it by hand,")
        log("then run `uv sync --frozen` and `cad doctor`.")
        return 2
    shutil.rmtree(backup, ignore_errors=True)
    return 0 if failure is None else 1


def rollback(snapshot: Snapshot, steps: Steps, npm_changed: bool, log: Log) -> bool:
    snapshot.restore()
    log("rollback: pins, uv.lock, lock file, skills and docs restored from the snapshot")
    try:
        steps.install()
        if npm_changed:
            steps.frontend("ci")
        steps.verify()
    except StepFailed as exc:
        log(f"rollback: {exc.step} failed:")
        for line in exc.detail.splitlines():
            log(f"  | {line}")
        return False
    log("rollback: venv re-synced, `cad doctor --no-vscode` passes. Nothing changed.")
    return True
