"""The workflow skills (spec §10.2) and CLAUDE.md stay consistent with the `cad` CLI."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from cadlib.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ["cad-new", "cad-apply", "cad-build", "cad-review", "cad-toolchain"]
# Mentioned on purpose as "arrives in a later milestone".
FUTURE = {("toolchain", "upgrade"): "M8", ("preview", ""): "M5", ("serve", ""): "M6"}
CAD_CMD_RE = re.compile(r"`cad ([a-z-]+)(?: ([a-z-]+))?")


def _subcommands() -> dict[str, set[str]]:
    parser = build_parser()
    sub = next(a for a in parser._actions if a.dest == "command")  # noqa: SLF001
    out: dict[str, set[str]] = {}
    for name, p in sub.choices.items():
        nested = [a for a in p._actions if a.dest == "action"]  # noqa: SLF001
        out[name] = set(nested[0].choices) if nested else set()
    return out


def _front_matter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", text, re.DOTALL)
    assert match, f"{path}: no front matter"
    return YAML(typ="safe").load(match.group(1)), match.group(2)


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_front_matter(skill: str):
    meta, body = _front_matter(ROOT / ".claude" / "skills" / skill / "SKILL.md")
    assert meta["name"] == skill
    assert 50 < len(meta["description"]) <= 1024
    assert meta.get("argument-hint")
    assert "$ARGUMENTS" in body  # the slash-command arguments reach the instructions


@pytest.mark.parametrize("doc", [*(f".claude/skills/{s}/SKILL.md" for s in SKILLS), "CLAUDE.md"])
def test_documented_cad_commands_exist(doc: str):
    commands = _subcommands()
    text = (ROOT / doc).read_text(encoding="utf-8")
    for cmd, action in CAD_CMD_RE.findall(text):
        if (cmd, action) in FUTURE or (cmd, "") in FUTURE:
            continue
        assert cmd in commands, f"{doc}: `cad {cmd}` is not a cad command"
        if commands[cmd] and action:
            assert action in commands[cmd], f"{doc}: `cad {cmd} {action}` does not exist"


@pytest.mark.parametrize("skill", ["cad-build", "cad-review"])
def test_read_only_skills_say_so(skill: str):
    _, body = _front_matter(ROOT / ".claude" / "skills" / skill / "SKILL.md")
    assert "do not commit" in body.lower() or "no commit" in body.lower()


def test_commit_format_is_the_same_everywhere():
    from cadlib.changelog import commit_message

    assert commit_message("x", 3, "y") == "x: iter 3 — y"
    assert commit_message("x", 3, "y", wip=True) == "wip: x: iter 3 — y"
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "<slug>: iter <n> — <summary>" in claude
    assert "wip: <slug>: iter <n>" in claude
