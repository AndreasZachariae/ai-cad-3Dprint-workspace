"""`cad toolchain upgrade`: pin edits, snapshot/rollback and the step order (spec §7.3).

The steps are fakes that change files the way the real ones do; the real end-to-end runs are
documented in setup/m8-evidence/ (D-044).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cadlib import toolchain, upgrade

LOCK = {
    "schema": 1,
    "python": {"build123d": "0.13.0", "bd-warehouse": "0.4.0", "ocp-vscode": "4.4.0"},
    "npm": {"three-cad-viewer": "5.2.2"},
    "golden_regression": {"date": "2026-12-18", "result": "4 passed"},
}
PYPROJECT = """[project]
dependencies = [
    "build123d==0.13.0",
    "bd_warehouse==0.4.0",
    "ocp_vscode==4.4.0",
    "pydantic>=2.11,<3",
]
"""
DEVCONTAINER = (
    '{"extensions": ["ms-python.python@2026.14.0", "bernhard-42.ocp-cad-viewer@4.4.0"]}\n'
)
PACKAGE = (
    '{\n  "dependencies": {\n    "react": "19.3.1",\n    "three-cad-viewer": "5.2.2"\n  }\n}\n'
)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    files = {
        "pyproject.toml": PYPROJECT,
        "uv.lock": "locked: old\n",
        "toolchain/toolchain.lock.json": json.dumps(LOCK, indent=2) + "\n",
        ".devcontainer/devcontainer.json": DEVCONTAINER,
        "webapp/frontend/package.json": PACKAGE,
        "webapp/frontend/package-lock.json": "{}\n",
        "toolchain/docs/build123d-0.13.0/README.md": "old docs\n",
        "toolchain/third_party/text-to-cad/LICENSE": "MIT\n",
        ".claude/skills/b123d-edit/SKILL.md": "old skill\n",
        ".claude/skills/cad-build/SKILL.md": "own skill, not snapshotted\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    monkeypatch.setattr(toolchain, "ROOT", tmp_path)
    monkeypatch.setattr(toolchain, "LOCK_PATH", tmp_path / "toolchain" / "toolchain.lock.json")
    monkeypatch.setattr(toolchain, "FRONTEND_PACKAGE", tmp_path / "webapp/frontend/package.json")
    return tmp_path


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()}


class FakeSteps:
    """Records the calls; changes files like the real steps; fails where told to."""

    def __init__(self, root: Path, fail: str | None = None, fail_rollback: bool = False):
        self.root, self.fail, self.fail_rollback = root, fail, fail_rollback
        self.calls: list[str] = []
        self.rolling_back = False

    def _step(self, name: str) -> None:
        self.calls.append(name)
        if name == self.fail and not self.rolling_back:
            raise upgrade.StepFailed(name, f"{name}: no solution found\nsecond line")

    def resolve(self):
        self._step("resolve")
        (self.root / "uv.lock").write_text("locked: new\n")

    def install(self):
        self._step("install" if not self.rolling_back else "rollback-install")
        if self.rolling_back and self.fail_rollback:
            raise upgrade.StepFailed("install", "disk full")

    def frontend(self, install: str = "install"):
        self._step(f"frontend-{install}")
        if install == "install":  # `npm ci` never writes package-lock.json
            (self.root / "webapp/frontend/package-lock.json").write_text('{"new": true}\n')

    def skills(self):
        self._step("skills")
        (self.root / ".claude/skills/b123d-edit/SKILL.md").write_text("new skill\n")
        new = self.root / ".claude/skills/b123d-newskill/SKILL.md"
        new.parent.mkdir(parents=True)
        new.write_text("brand new\n")

    def docs(self):
        self._step("docs")
        import shutil

        shutil.rmtree(self.root / "toolchain/docs/build123d-0.13.0")
        (self.root / "toolchain/docs/build123d-0.15.0").mkdir(parents=True)
        (self.root / "toolchain/docs/build123d-0.15.0/README.md").write_text("new docs\n")

    def golden(self):
        self._step("golden")
        return {"date": "2026-12-19", "result": "4 passed", "build123d": "0.15.0"}

    def lock(self, golden):
        self._step("lock")
        path = self.root / "toolchain/toolchain.lock.json"
        data = json.loads(path.read_text())
        data["python"]["build123d"] = "0.15.0"
        data["golden_regression"] = golden
        path.write_text(json.dumps(data))

    def verify(self):
        self._step("verify" if not self.rolling_back else "rollback-verify")


def run(repo: Path, specs, fail=None, dry_run=False, fail_rollback=False):
    steps = FakeSteps(repo, fail, fail_rollback)
    original_restore = upgrade.Snapshot.restore

    def restore(self):  # the steps after restore() are the rollback's
        steps.rolling_back = True
        original_restore(self)

    upgrade.Snapshot.restore = restore
    log: list[str] = []
    try:
        code = upgrade.upgrade(
            specs, dry_run=dry_run, log=log.append, steps=steps, latest=lambda n, k: "9.9.9"
        )
    finally:
        upgrade.Snapshot.restore = original_restore
    return code, steps.calls, "\n".join(log)


ALL_STEPS = ["resolve", "install", "skills", "docs", "golden", "lock", "verify"]


def test_success_bumps_pins_and_keeps_the_new_state(repo: Path):
    code, calls, log = run(repo, ["build123d==0.15.0"])
    assert code == 0, log
    assert calls == ALL_STEPS
    assert '"build123d==0.15.0"' in (repo / "pyproject.toml").read_text()
    assert (repo / "uv.lock").read_text() == "locked: new\n"
    assert (
        json.loads((repo / "toolchain/toolchain.lock.json").read_text())["python"]["build123d"]
        == "0.15.0"
    )
    assert (repo / "toolchain/docs/build123d-0.15.0").is_dir()
    assert "UPGRADED" in log


@pytest.mark.parametrize("fail", ALL_STEPS)
def test_any_failing_step_restores_every_file(repo: Path, fail: str):
    before = tree(repo)
    code, calls, log = run(repo, ["build123d==0.15.0"], fail=fail)
    assert code == 1, log
    assert tree(repo) == before  # byte for byte, new folders removed
    assert calls[: calls.index(fail) + 1] == ALL_STEPS[: ALL_STEPS.index(fail) + 1]
    assert calls[-2:] == ["rollback-install", "rollback-verify"]
    assert f"REJECTED at step '{fail}'" in log and "| second line" in log


def test_dry_run_runs_everything_then_rolls_back(repo: Path):
    before = tree(repo)
    code, calls, log = run(repo, ["build123d==0.15.0"], dry_run=True)
    assert code == 0
    assert calls == [*ALL_STEPS, "rollback-install", "rollback-verify"]
    assert tree(repo) == before
    assert "DRY RUN passed" in log


def test_npm_bump_installs_and_builds_the_frontend_and_rolls_back_with_ci(repo: Path):
    before = tree(repo)
    code, calls, _ = run(repo, ["three-cad-viewer==5.3.0"], fail="golden")
    assert code == 1
    assert "frontend-install" in calls and calls[-2:] == ["frontend-ci", "rollback-verify"]
    assert tree(repo) == before


def test_ocp_vscode_bump_moves_the_extension_pin_too(repo: Path):
    code, _, _ = run(repo, ["ocp_vscode==4.5.0"])
    assert code == 0
    text = (repo / ".devcontainer/devcontainer.json").read_text()
    assert "bernhard-42.ocp-cad-viewer@4.5.0" in text and "ms-python.python@2026.14.0" in text
    assert '"ocp_vscode==4.5.0"' in (repo / "pyproject.toml").read_text()


def test_failed_rollback_keeps_the_snapshot_and_says_so(repo: Path):
    code, _, log = run(repo, ["build123d==0.15.0"], fail="golden", fail_rollback=True)
    assert code == 2
    assert "ROLLBACK INCOMPLETE" in log
    backup = Path(log.split("snapshot is kept in ")[1].split(";")[0])
    assert (backup / "pyproject.toml").read_text() == PYPROJECT


def test_nothing_to_do_changes_nothing(repo: Path):
    before = tree(repo)
    code, calls, log = run(repo, ["build123d==0.13.0"])
    assert (code, calls) == (0, [])
    assert tree(repo) == before and "Nothing to upgrade" in log


def test_no_specs_means_every_component_to_latest(repo: Path):
    bumps = upgrade.plan([], LOCK, latest=lambda n, k: "9.9.9")
    assert {b.name for b in bumps} == {
        "build123d",
        "bd-warehouse",
        "ocp-vscode",
        "three-cad-viewer",
    }
    assert {b.kind for b in bumps if b.name == "three-cad-viewer"} == {"npm"}


@pytest.mark.parametrize("spec", ["numpy==2.0", "build123d==latest", "build123d==0.15.0rc1"])
def test_bad_requests_change_nothing(repo: Path, spec: str):
    before = tree(repo)
    code, calls, log = run(repo, [spec])
    assert (code, calls) == (2, [])
    assert tree(repo) == before and log.startswith("error:")


def test_drifted_pins_are_refused_before_any_change(repo: Path):
    pyproject = repo / "pyproject.toml"
    pyproject.write_text(PYPROJECT.replace("bd_warehouse==0.4.0", "bd_warehouse==0.3.0"))
    code, calls, log = run(repo, ["build123d==0.15.0"])
    assert (code, calls) == (2, [])
    assert "pins differ from toolchain.lock.json" in log


def test_set_python_pin_accepts_any_name_spelling():
    text = upgrade.set_python_pin(PYPROJECT, "bd-warehouse", "0.4.0", "0.5.0")
    assert '"bd_warehouse==0.5.0"' in text
    with pytest.raises(upgrade.UpgradeError):
        upgrade.set_python_pin(PYPROJECT, "build123d", "0.12.0", "0.15.0")


def test_latest_pypi_skips_prereleases_and_yanked(monkeypatch: pytest.MonkeyPatch):
    releases = {
        "0.3.92": [{"yanked": False}],
        "0.3.93": [{"yanked": True}],
        "0.4.0rc1": [{"yanked": False}],
        "0.3.10": [{"yanked": False}],
        "0.5.0": [],  # no files
    }
    monkeypatch.setattr(
        toolchain, "_fetch", lambda url, timeout=0: json.dumps({"releases": releases}).encode()
    )
    assert upgrade.latest_pypi("build123d-mcp") == "0.3.92"
