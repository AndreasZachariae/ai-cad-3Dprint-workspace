"""The agent's rules and its permissions agree (D-062).

A headless web UI run cannot ask for approval: Claude Code refuses every tool call that
`.claude/settings.json` does not allow, and the Bash guard blocks what the hard rules forbid.
A command the agent docs recommend but the settings refuse is a dead end that costs a run
turns (the logs of the first projects had dozens). So every command `CLAUDE.md`, the workflow
skills and the agent pages name must be allowed and pass the guard, unless the docs name it
as forbidden or as the owner's command; and web access stays allowed.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DOCS = [
    REPO / "CLAUDE.md",
    REPO / "docs" / "questions.md",
    REPO / "docs" / "model-api.md",
    *sorted((REPO / ".claude" / "skills").glob("cad-*/SKILL.md")),
]
COMMANDS = {
    "awk", "bash", "cad", "cat", "curl", "find", "gh", "git", "grep", "head", "ls", "mkdir",
    "npm", "pip", "python", "python3", "rm", "ruff", "sed", "tail", "uv", "wget",
}  # fmt: skip
FORBIDDEN = ("git push", "gh pr create", "sed -i", "pip install", "cat > file")
OWNER_ONLY = ("bash .devcontainer/", "bash .github/ci.sh", "uv lock", "uv sync", "git -C ")
READ_ONLY = {"ls", "head", "tail", "grep", "find"}  # Claude Code runs these without a rule
PLACEHOLDERS = {
    "<slug>": "demo",
    "<name>": "probe",
    "<file>": "x.md",
    "<n>": "2",
    "<summary>": "wider",
    "<message printed by cad changelog>": "demo: iter 2 — wider",
}


def _settings() -> dict:
    return json.loads((REPO / ".claude" / "settings.json").read_text())


def _allowed(command: str, rules: list[str]) -> bool:
    for rule in rules:
        match = re.fullmatch(r"Bash\((.+):\*\)", rule)
        if match and (command == match.group(1) or command.startswith(match.group(1) + " ")):
            return True
    return False


def doc_commands() -> list[tuple[str, str]]:
    found = []
    for path in DOCS:
        for span in re.findall(r"`([^`\n]+)`", path.read_text(encoding="utf-8")):
            words = span.split()
            if words and words[0] in COMMANDS:
                found.append((path.relative_to(REPO).as_posix(), span))
    return found


def test_the_docs_name_commands():
    spans = [span for _, span in doc_commands()]
    assert any(s.startswith("cad build") for s in spans)
    assert any(s.startswith("python projects/") for s in spans)


@pytest.mark.parametrize(("doc", "command"), doc_commands())
def test_every_command_the_docs_recommend_is_allowed(doc: str, command: str):
    settings = _settings()["permissions"]
    if command.startswith(FORBIDDEN):
        assert not _allowed(command, settings["allow"]), f"{doc}: {command} is forbidden"
        return
    if command.startswith(OWNER_ONLY) or command.split()[0] in READ_ONLY:
        return
    assert _allowed(command, settings["allow"]), (
        f"{doc} recommends `{command}`, but .claude/settings.json does not allow it: "
        "a headless run would be refused"
    )


@pytest.fixture(scope="module")
def guard():
    spec = importlib.util.spec_from_file_location(
        "guard_bash", REPO / ".claude" / "hooks" / "guard_bash.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_the_guard_lets_the_recommended_commands_through(guard, tmp_path: Path):
    demo = tmp_path / "projects" / "demo"
    (demo / "output" / "scratch").mkdir(parents=True)
    (demo / "output" / "scratch" / "probe.py").write_text("print('ok')\n")
    (demo / "model.py").write_text("# model\n")
    rules = _settings()["permissions"]["allow"]
    for doc, command in doc_commands():
        if command.startswith(FORBIDDEN + OWNER_ONLY) or not _allowed(command, rules):
            continue
        concrete = command
        for placeholder, value in PLACEHOLDERS.items():
            concrete = concrete.replace(placeholder, value)
        if "<" in concrete or "..." in concrete or "…" in concrete:
            continue  # a pattern, not a command
        blocked = guard.check(
            concrete, cwd=tmp_path, env={"CAD_WORKSPACE_CONTAINER": "1"}, root=tmp_path
        )
        assert blocked is None, f"{doc}: guard blocks `{concrete}`: {blocked}"


def test_web_access_is_allowed_and_pushing_is_not():
    permissions = _settings()["permissions"]
    assert {"WebSearch", "WebFetch"} <= set(permissions["allow"])
    assert "Bash(git push:*)" in permissions["deny"]
    assert not _allowed("git push origin main", permissions["allow"])
