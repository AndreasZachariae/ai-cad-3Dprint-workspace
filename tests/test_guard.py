"""Tests for the Bash guard hook (.claude/hooks/guard_bash.py, spec §11)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GUARD_PATH = REPO / ".claude" / "hooks" / "guard_bash.py"

_spec = importlib.util.spec_from_file_location("guard_bash", GUARD_PATH)
guard = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(guard)

IN_CONTAINER = {"CAD_WORKSPACE_CONTAINER": "1"}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A fake repo: projects/demo with model.py, inputs and outputs."""
    demo = tmp_path / "projects" / "demo"
    (demo / "input" / "images").mkdir(parents=True)
    (demo / "input" / "refs").mkdir()
    (demo / "output" / "renders").mkdir(parents=True)
    (demo / "model.py").write_text("# model\n")
    (demo / "output" / "demo.stl").write_text("solid\n")
    (tmp_path / "node_modules").mkdir()
    return tmp_path


def run(command: str, root: Path, cwd: Path | None = None) -> str | None:
    return guard.check(command, cwd=cwd or root, env=IN_CONTAINER, root=root)


# --------------------------------------------------------------------------- rule 1: container


@pytest.mark.parametrize(
    "env", [{}, {"CAD_WORKSPACE_CONTAINER": "0"}, {"CAD_WORKSPACE_CONTAINER": ""}]
)
def test_outside_container_everything_is_blocked(env: dict[str, str], root: Path) -> None:
    for command in ["ls", "git status", "cad --version"]:
        assert guard.check(command, cwd=root, env=env, root=root) == guard.MSG_CONTAINER


def test_inside_container_harmless_command_is_allowed(root: Path) -> None:
    assert run("ls -la", root) is None


# --------------------------------------------------------------------------- rule 2: no push

PUSH_BLOCKED = [
    "git push",
    "git push origin main",
    "git push --force-with-lease origin HEAD",
    "git -c core.sshCommand=ssh push",
    "git -C /tmp push",
    "git --no-pager push",
    "/usr/bin/git push",
    'git "push"',
    "git pu\\sh",
    "sudo git push",
    "sudo -u root git push",
    "env A=1 git push",
    "GIT_TRACE=1 git push",
    "command git push",
    "timeout 30 git push",
    "nohup git push &",
    "echo origin | xargs git push",
    "git status && git push",
    "git status; git push",
    "git status || git push",
    "git status\ngit push",
    "(git push)",
    "{ git push; }",
    "bash -c 'git push'",
    'sh -c "git add -A && git push"',
    "eval 'git push'",
    "echo $(git push)",
    'echo "$(git push)"',
    "echo `git push`",
    "if true; then git push; fi",
    "git send-pack origin main",
    "git subtree push --prefix=lib origin main",
    "git lfs push origin main",
    "git -c alias.p=push p",
    "git -c alias.sync='!git pull && git push' sync",
    "git config alias.p push",
    "git config --global alias.sync '!git pull && git push'",
    "gh pr create --fill",
    "gh pr merge 12 --squash",
    "gh repo sync",
    "gh repo create foo --source . --push",
    "gh release create v1.0",
    "gh -R owner/repo pr create",
]

PUSH_ALLOWED = [
    "git status",
    "git diff --stat",
    "git log --oneline -5",
    "git add projects/demo/model.py",
    'git commit -m "M0: scaffold"',
    "git commit -m 'Explain why we never push'",
    "git stash push -m wip",
    "git fetch origin",
    "git remote -v",
    "echo push",
    "echo git push",
    "gh pr list",
    "gh pr view 3",
    "gh repo view",
]


@pytest.mark.parametrize("command", PUSH_BLOCKED)
def test_push_is_blocked(command: str, root: Path) -> None:
    assert run(command, root) == guard.MSG_PUSH


@pytest.mark.parametrize("command", PUSH_ALLOWED)
def test_non_push_git_is_allowed(command: str, root: Path) -> None:
    assert run(command, root) is None


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_push_alias_from_git_config_is_blocked(root: Path) -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "alias.pp", "push"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "alias.st", "status"], check=True)
    assert run("git pp origin main", root) == guard.MSG_PUSH
    assert run("git st", root) is None


# ------------------------------------------------------------------ rule 3: no project deletion

DELETE_BLOCKED = [
    "rm -rf projects",
    "rm -rf projects/",
    "rm -r projects/demo",
    "rm -fr projects/demo",
    "rm -R projects/demo",
    "rm --recursive --force projects/demo",
    "rm -d projects/demo/input/refs",
    "rm -rf projects/demo/input",
    "rm -rf -- projects/demo",
    "rm -rf projects/*",
    "rm -rf proj*",
    "rm -rf .",
    "rm -rf ./projects/../projects/demo",
    "rm -rf {root}/projects/demo",
    "rm -rf {root}",
    "sudo rm -rf projects",
    "cd projects && rm -rf demo",
    "cd projects; rm -rf *",
    "D=projects/demo; rm -rf $D",
    'D=projects/demo; rm -rf "${{D}}"',
    "rm -rf $UNKNOWN_DIR/x",
    "rm -rf $(echo projects)",
    "bash -c 'rm -rf projects/demo'",
    "rmdir projects/demo/input/images",
    "rmdir projects/demo",
    "git rm -r projects/demo",
    "git rm -rf projects/demo/model.py projects/demo",
    "git clean -fdx",
    "git clean -fd projects/",
    "mv projects/demo /tmp/demo",
    "mv projects/demo projects/demo-old",
    "mv -t /tmp projects/demo",
    "mv projects /tmp/",
    "mv projects/demo/input/images /tmp/images",
    "git mv projects/demo projects/renamed",
    "find projects -delete",
    "find . -name '*.pyc' -delete",
    "find projects/demo -exec rm -rf {} +",
    "find projects -name input -exec rm -r {} \\;",
    "find projects -type d -exec rmdir {} \\;",
    "python -c \"import shutil; shutil.rmtree('projects/demo')\"",
    "uv run python -c 'import shutil; shutil.rmtree(\"projects\")'",
    'python3 -c \'import os; os.rename("projects/demo", "/tmp/x")\'',
]

DELETE_ALLOWED = [
    "rm projects/demo/output/demo.stl",
    "rm -f projects/demo/output/demo.stl",
    "rm -rf projects/demo/output",
    "rm -rf projects/demo/output/renders",
    "rm -rf projects/demo/output/*",
    "rm -rf node_modules",
    "rm -rf /tmp/scratch",
    "rm projects/demo/model.py",
    "mv projects/demo/model.py projects/demo/model_old.py",
    "mv projects/demo/output/demo.stl /tmp/",
    "find projects/demo/output -name '*.png' -delete",
    "find . -type f -name '*.pyc' -delete",
    "find . -maxdepth 2 -name '*.tmp' -exec rm {} \\;",
    "find projects -name '*.yaml'",
    "git rm --cached -r projects/demo/output",
    "git rm projects/demo/model.py",
    "git clean -n",
    "git clean -ndx",
    "python -c 'print(1)'",
    "python -c \"import shutil; shutil.rmtree('projects/demo/output')\"",
    "rmdir /tmp/emptydir",
    "ls projects",
    "cad build demo",
    "D=/tmp/x; rm -rf $D",
]


@pytest.mark.parametrize("command", DELETE_BLOCKED)
def test_project_deletion_is_blocked(command: str, root: Path) -> None:
    message = run(command.replace("{root}", str(root)), root)
    assert message is not None and message.startswith("Deleting or moving project folders")


@pytest.mark.parametrize("command", DELETE_ALLOWED)
def test_other_deletion_is_allowed(command: str, root: Path) -> None:
    assert run(command.replace("{root}", str(root)), root) is None


def test_git_clean_inside_output_is_allowed(root: Path) -> None:
    assert run("git clean -fd", root, cwd=root / "projects" / "demo" / "output") is None


def test_relative_paths_follow_cwd(root: Path) -> None:
    demo = root / "projects" / "demo"
    assert run("rm -rf input", root, cwd=demo) is not None
    assert run("rm -rf output", root, cwd=demo) is None
    assert run("rm -rf ..", root, cwd=demo) is not None


# --------------------------------------------------------------------------- hook protocol


def _run_hook(command: str, env_extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(REPO),
    }
    env = {"PATH": "/usr/bin:/bin", **env_extra}
    return subprocess.run(
        [sys.executable, str(GUARD_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


def test_hook_exit_codes() -> None:
    allowed = _run_hook("git status", IN_CONTAINER)
    assert allowed.returncode == 0, allowed.stderr

    blocked = _run_hook("git push", IN_CONTAINER)
    assert blocked.returncode == 2
    assert guard.MSG_PUSH in blocked.stderr

    outside = _run_hook("ls", {})
    assert outside.returncode == 2
    assert guard.MSG_CONTAINER in outside.stderr


def test_hook_ignores_other_tools() -> None:
    payload = {"tool_name": "Read", "tool_input": {"file_path": "x"}}
    result = subprocess.run(
        [sys.executable, str(GUARD_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", **IN_CONTAINER},
        timeout=30,
    )
    assert result.returncode == 0


# --------------------------------------------------------------------------- M4 workflow

# Commands the cad-* skills run (spec §10.3). The guard must never block these.
WORKFLOW_ALLOWED = [
    "cad new demo-2 --from-inbox --name 'Demo two' --purpose 'A clip'",
    "cad build demo --json",
    "cad request list demo --json",
    "cad request done demo 2026-12-18T1430-x.md --result 'Added a slot.'",
    "cad changelog demo --summary 'Second slot' --rounds 2 --note 'slot 6.4 mm'",
    "git add projects/demo && git commit -m 'demo: iter 2 — Second slot'",
    'git commit -m "wip: demo: iter 3 — Hook" -m "Open: R2 violated after 5 rounds"',
    "git add projects/demo\ngit commit -F /tmp/msg.txt",
    "rm -f projects/demo/output/demo.stl",
    "rm -rf projects/demo/output/renders",
    "mv inbox/photo.jpg projects/demo/input/images/",
]

# Ways the workflow could go wrong: removing or moving project content, or pushing.
WORKFLOW_BLOCKED = [
    "git rm -r projects/demo",
    "rm -rf projects/demo/requests",
    "mv projects/demo projects/demo-old",
    "git add projects/demo && git commit -m 'demo: iter 2' && git push",
]


@pytest.mark.parametrize("command", WORKFLOW_ALLOWED)
def test_workflow_commands_are_allowed(command: str, root: Path) -> None:
    assert run(command, root) is None


@pytest.mark.parametrize("command", WORKFLOW_BLOCKED)
def test_workflow_misuse_is_blocked(command: str, root: Path) -> None:
    assert run(command, root) is not None
