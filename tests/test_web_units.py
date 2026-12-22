"""Units under the web backend: the minimal project.yaml edit (D-036), the stream-json
condenser, upload type detection, path checks and the watcher's grouping."""

from __future__ import annotations

import datetime as dt
import random
import shutil
from pathlib import Path

import pytest
from ruamel.yaml.comments import CommentedMap

from cadlib import config
from cadlib.project import Project, _plain, _yaml, edit_project_file, minimal_yaml_edit
from webapp.backend import files
from webapp.backend.changes import _block, append_keeping_comments
from webapp.backend.claude_runs import (
    billing,
    claude_command,
    claude_options,
    condense,
    prompt_for,
)
from webapp.backend.events import classify, group_changes

ROOT = config.ROOT
YAML_FILES = sorted([*ROOT.glob("projects/*/project.yaml"), *ROOT.glob("examples/*/project.yaml")])


# --- minimal yaml edit ----------------------------------------------------------------


def _mutations(data, rng: random.Random):
    """Random edits like the web UI makes (in place, as `webapp.backend.changes` does)."""
    reqs = data.get("requirements") or []
    choices = ["material", "printer", "params", "orientation", "add"]
    if reqs:
        choices += ["text", "status", "evidence", "check"]
    pick = rng.choice(choices)
    if pick == "material":
        data["print"]["material"] = rng.choice(["PLA", "PETG", "ASA/ABS"])
    elif pick == "printer":
        data["print"]["printer"] = rng.choice(["auto", "x1c", "h2s"])
    elif pick == "params":
        append_keeping_comments(_block(data["params"]), round(rng.uniform(1, 9), 1), "thick")
    elif pick == "orientation":
        orient = _block(data["print"]["orientation"])
        append_keeping_comments(orient, "face:+X", "new-part")
    elif pick == "add":
        m = CommentedMap(
            id="R99",
            text="A new requirement " * rng.randint(1, 8),
            kind="note",
            added=dt.date(2026, 12, 19),
            source="user",
            status="open",
            evidence="",
        )
        if data.get("requirements") is None:
            data["requirements"] = []
        append_keeping_comments(_block(data["requirements"]), m)
    else:
        req = rng.choice(reqs)
        if pick == "text":
            req["text"] = "Changed text " * rng.randint(1, 12)
        elif pick == "status":
            req["status"] = "archived"
        elif pick == "evidence":
            req["evidence"] = "evidence " * rng.randint(0, 20)
        elif pick == "check":
            req.pop("check", None)


@pytest.mark.parametrize("path", YAML_FILES, ids=lambda p: p.parent.name)
def test_minimal_edit_changes_only_what_changed(path: Path, tmp_path: Path):
    for i in range(12):
        seed = f"{path.parent.name}-{i}"
        target = tmp_path / f"{i}" / path.parent.name / "project.yaml"
        target.parent.mkdir(parents=True)
        shutil.copy(path, target)
        original = path.read_text()
        expected = _yaml().load(original)
        _mutations(expected, random.Random(seed))
        try:
            edit_project_file(target, lambda data, s=seed: _mutations(data, random.Random(s)))
        except Exception:  # noqa: BLE001, S112 - an invalid random mutation is not the point
            continue
        result = target.read_text()
        # 1. the result means exactly the mutated data
        assert _plain(_yaml().load(result)) == _plain(expected)
        # 2. lines that the mutation did not touch keep their exact text
        before_dump, after_dump = _dump(original), _dump_data(expected)
        untouched = set(before_dump.splitlines()) & set(after_dump.splitlines())
        for line in original.splitlines():
            if line in untouched or line.lstrip().startswith("#"):
                assert line in result.splitlines(), line


def _dump(text: str) -> str:
    return _dump_data(_yaml().load(text))


def _dump_data(data) -> str:
    import io

    buf = io.StringIO()
    _yaml().dump(data, buf)
    return buf.getvalue()


def test_minimal_edit_keeps_wrapped_scalars_and_comments():
    original = (
        "# top comment\n"
        "name: x  # name comment\n"
        'purpose: "a long purpose that the owner wrapped by hand at a short\n'
        '  width"\n'
        "params: {}               # overrides\n"
    )
    y = _yaml()
    data = y.load(original)
    before = _dump_data(data)
    data["params"]["wall"] = 2.0
    after = _dump_data(data)
    merged = minimal_yaml_edit(original, before, after)
    assert merged.startswith(original.split("params:")[0])  # wrapped purpose untouched
    assert "  wall: 2.0" in merged and "# overrides" in merged
    assert _plain(y.load(merged)) == _plain(data)


def test_minimal_edit_no_change_returns_original():
    original = 'a: 1   # c\nb: "x\n  y"\n'
    dump = _dump(original)
    assert minimal_yaml_edit(original, dump, dump) == original


def test_minimal_edit_drops_trailing_spaces_ruamel_leaves():
    text = "t: short\n"
    data = _yaml().load(text)
    before = _dump_data(data)
    data["t"] = "word " * 30
    merged = minimal_yaml_edit(text, before, _dump_data(data))
    assert not any(line != line.rstrip() for line in merged.splitlines())
    assert _plain(_yaml().load(merged))["t"] == ("word " * 30)


# --- claude runs ----------------------------------------------------------------------


def test_prompt_and_command():
    assert prompt_for("wall-hook") == "/cad-apply wall-hook"
    assert prompt_for("wall-hook", " make it\nthicker ") == "/cad-apply wall-hook make it thicker"
    cmd = claude_command(["claude"], "/cad-apply x", 42)
    assert cmd == [
        "claude",
        "-p",
        "/cad-apply x",
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "acceptEdits",
        "--max-turns",
        "42",
    ]
    cmd = claude_command(["claude"], "/cad-apply x", 42, model="opus", effort="high")
    assert cmd[-4:] == ["--model", "opus", "--effort", "high"]


def test_claude_options_are_consistent():
    """Every recommended preset names an offered model and effort (D-054)."""
    opts = claude_options()
    models = {m["id"] for m in opts["models"]}
    efforts = {e["id"] for e in opts["efforts"]}
    assert models == {"fable", "opus", "sonnet", "haiku"}
    assert efforts == {"low", "medium", "high", "xhigh", "max"}
    assert set(opts["recommended"]) == {"new", "change", "change_large"}
    exact = {m["id"]: m["model"] for m in opts["models"]}
    assert exact["opus"] == "claude-opus-5-6" and exact["sonnet"] == "claude-sonnet-5-6"
    assert all(m["label"].split()[-1][0].isdigit() for m in opts["models"])  # "Opus 5.6"
    for preset in opts["recommended"].values():
        assert preset["model"] in models and preset["effort"] in efforts and preset["why"]


def test_billing_note_follows_the_credentials():
    """Plan login: the plan's usage limits; an API key in the environment bills the API
    (in `claude -p` mode the key always wins, D-058)."""
    plan = billing({})
    assert plan["billing"] == "plan" and "usage limits" in plan["note"]
    assert billing({"ANTHROPIC_API_KEY": ""})["billing"] == "plan"  # empty = not set
    key = billing({"ANTHROPIC_API_KEY": "x"})
    assert key["billing"] == "api_key" and "ANTHROPIC_API_KEY" in key["note"]
    assert "x" not in key["note"].split()  # never echo the secret
    assert billing({"ANTHROPIC_AUTH_TOKEN": "t"})["billing"] == "api_key"


def test_condense_stream_messages():
    """Shapes as printed by Claude Code 2.1.353 (`claude -p ... --output-format stream-json
    --verbose`), trimmed."""
    init = {
        "type": "system",
        "subtype": "init",
        "session_id": "s",
        "model": "m",
        "permissionMode": "acceptEdits",
        "claude_code_version": "2.1.353",
    }
    assert condense(init) == [
        {
            "kind": "init",
            "model": "m",
            "session_id": "s",
            "permission_mode": "acceptEdits",
            "version": "2.1.353",
        }
    ]
    assistant = {
        "type": "assistant",
        "message": {
            "content": [
                {"type": "thinking", "thinking": "hidden"},
                {"type": "text", "text": "Building now."},
                {
                    "type": "tool_use",
                    "id": "t1",
                    "name": "Bash",
                    "input": {"command": "cad build x"},
                },
                {
                    "type": "tool_use",
                    "id": "t2",
                    "name": "Read",
                    "input": {"file_path": "/a/b.png"},
                },
                {
                    "type": "tool_use",
                    "id": "t3",
                    "name": "mcp__build123d-mcp__execute",
                    "input": {"code": "from build123d import *\nbox = Box(1, 1, 1)"},
                },
            ]
        },
    }
    out = condense(assistant)
    assert [e["kind"] for e in out] == ["text", "tool", "tool", "tool"]
    assert out[1]["summary"] == "cad build x" and out[2]["summary"] == "/a/b.png"
    assert out[3]["summary"] == "from build123d import *"
    user = {
        "type": "user",
        "message": {
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "t1",
                    "is_error": True,
                    "content": [{"type": "text", "text": "x" * 1000}, {"type": "image"}],
                }
            ]
        },
    }
    (result,) = condense(user)
    assert result["is_error"] and result["id"] == "t1" and "more chars" in result["preview"]
    final = {
        "type": "result",
        "subtype": "error_max_turns",
        "is_error": True,
        "num_turns": 100,
        "result": "",
    }
    assert condense(final)[0]["subtype"] == "error_max_turns"
    assert condense({"type": "rate_limit_event"}) == []


def test_condense_marks_permission_denials():
    # As Claude Code 2.1 writes a call its permission rules refused (seen in a real run).
    denied = {
        "type": "user",
        "message": {
            "content": [
                {
                    "type": "tool_result",
                    "content": "A variable in this command can't be checked before it runs",
                    "is_error": True,
                    "tool_use_id": "t2",
                },
                {"type": "tool_result", "content": "ok", "tool_use_id": "t3"},
            ]
        },
        "tool_result_meta": [
            {
                "id": "t2",
                "non_execution_kind": "user-rejected",
                "permission_decision": {"decision": "reject", "source": "config"},
            }
        ],
    }
    first, second = condense(denied)
    assert first["denied"] and first["is_error"]
    assert "denied" not in second


# --- uploads and paths ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "head", "kind", "fmt"),
    [
        ("a.png", b"\x89PNG\r\n\x1a\n....", "image", "png"),
        ("a.JPG", b"\xff\xd8\xff\xe0....", "image", "jpeg"),
        ("a.webp", b"RIFF\0\0\0\0WEBPVP8 ", "image", "webp"),
        ("a.heic", b"\0\0\0\x18ftypheic\0\0", "image", "heic"),
        ("a.step", b"ISO-10303-21;\nHEADER;", "ref", "step"),
        ("a.stp", b"ISO-10303-21;\nHEADER;", "ref", "step"),
        ("a.stl", b"solid cube\nfacet", "ref", "stl"),
        ("a.f3d", b"PK\x03\x04....", "ref", "f3d"),
        ("a.3mf", b"PK\x03\x04....", "ref", "3mf"),
        ("a.brep", b"DBRep_DrawableShape\n\nCASCADE Topology V1", "ref", "brep"),
        ("a.md", "Notes – ünïcode".encode(), "note", "md"),
    ],
)
def test_detect_accepts(name, head, kind, fmt):
    d = files.detect(name, head, len(head))
    assert (d.kind, d.format) == (kind, fmt)


def test_detect_binary_stl_size_must_match():
    head = b"\0" * 80 + (3).to_bytes(4, "little")
    assert files.detect("a.stl", head, 84 + 150).format == "stl"
    with pytest.raises(files.UploadRejected):
        files.detect("a.stl", head, 84 + 149)


@pytest.mark.parametrize(
    ("name", "head"),
    [
        ("a.png", b"<svg>"),
        ("a.step", b"solid x"),
        ("a.f3d", b"not a zip"),
        ("a.md", b"\x00\x01\x02"),
        ("a.exe", b"MZ"),
        ("a", b"anything"),
        ("a.svg", b"<svg/>"),
    ],
)
def test_detect_rejects(name, head):
    with pytest.raises(files.UploadRejected):
        files.detect(name, head, len(head))


@pytest.mark.parametrize(
    ("raw", "safe"),
    [
        ("photo.JPG", "photo.jpg"),
        ("../../etc/passwd.png", "passwd.png"),
        ("C:\\Users\\me\\Desktop\\wall mount (1).step", "wall-mount-1.step"),
        ("...png", "upload.png"),
        ("ünïcode name.png", "n-code-name.png"),
        ("", "upload"),
    ],
)
def test_safe_file_name(raw, safe):
    assert files.safe_file_name(raw) == safe


@pytest.mark.parametrize(
    "rel",
    [
        "../x",
        "input/../../x",
        "/etc/passwd",
        "input\\x",
        "input/x\x00",
        "output/runs/a.json",
        "secrets.txt",
        "input",
        "",
        "c:/x",
        "input/./x",
    ],
)
def test_safe_project_path_rejects(tmp_path: Path, rel: str):
    with pytest.raises(files.UnsafePath):
        files.safe_project_path(Project(tmp_path / "p"), rel)


def test_safe_project_path_accepts(tmp_path: Path):
    project = Project(tmp_path / "p")
    for rel in ("model.py", "input/images/a.png", "output/renders/x_iso.png", "requests/a.md"):
        assert files.safe_project_path(project, rel) == (tmp_path / "p" / rel).resolve()


# --- watcher grouping -----------------------------------------------------------------


def test_classify_and_group(tmp_path: Path):
    root = tmp_path
    assert classify(root, root / "a" / "model.py") == ("a", "model.py", "model")
    assert classify(root, root / "a" / "requests" / "x.md")[2] == "requests"
    assert classify(root, root / "a" / "output" / "runs" / "r.jsonl") is None
    assert classify(root, root / "a" / "input" / "images" / ".thumbs" / "x.png") is None
    assert classify(root, root / "a" / "__pycache__" / "m.pyc") is None
    assert classify(root, root / ".hidden") is None
    assert classify(root, tmp_path.parent / "elsewhere") is None
    assert classify(root, root / "new-project") == ("new-project", "", "project")
    grouped = group_changes(
        root,
        [
            (1, str(root / "a" / "model.py")),
            (2, str(root / "a" / "project.yaml")),
            (2, str(root / "b" / "output" / "x.stl")),
            (2, str(root / "b" / "output" / "runs" / "r.jsonl")),
        ],
    )
    assert grouped["a"] == {
        "slug": "a",
        "areas": ["model", "project"],
        "files": ["model.py", "project.yaml"],
        "count": 2,
    }
    assert grouped["b"]["files"] == ["output/x.stl"]
