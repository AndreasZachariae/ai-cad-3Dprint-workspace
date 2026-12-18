"""M4 workflow glue: change requests, changelog iterations, commit messages (spec §10)."""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path

import pytest

from cadlib import changelog, requests
from cadlib.cli import main
from cadlib.project import ProjectError, new_project

NOW = dt.datetime(2026, 12, 18, 14, 30, 12)


@pytest.fixture
def project(workspace: Path):
    return new_project("cable-clip", purpose="Clip for a 6 mm cable").project


# --------------------------------------------------------------------------- requests


def test_create_and_parse_request(project):
    r = requests.create_request(
        project, "Add a slot for a second cable!", "Two cables, same size.", now=NOW
    )
    assert r.name == "2026-12-18T1430-add-a-slot-for-a-second-cable.md"
    text = r.path.read_text()
    assert text.startswith('---\nstatus: "pending"\nsource: "chat"\n')
    again = requests.parse(r.path)
    assert again.meta.status == "pending" and again.meta.source == "chat"
    assert again.meta.summary == "Add a slot for a second cable!"
    assert again.meta.created == NOW.replace(microsecond=0)
    assert again.meta.iteration is None and again.body == "Two cables, same size."


def test_request_names_never_clash(project):
    a = requests.create_request(project, "Wider", now=NOW)
    b = requests.create_request(project, "Wider", now=NOW)
    assert a.path != b.path and b.name.endswith("-wider-2.md")
    assert [r.name for r in requests.list_requests(project)] == sorted([a.name, b.name])


def test_long_summary_is_shortened_at_a_word(project):
    r = requests.create_request(project, "make " * 30, now=NOW)
    stem = r.name.removeprefix("2026-12-18T1430-").removesuffix(".md")
    assert len(stem) <= requests.NAME_SLUG_MAX and not stem.endswith("-")


def test_mark_done_defaults_to_next_iteration(project):
    r = requests.create_request(project, "Thicker base", now=NOW)
    done = requests.mark_done(project, r.name[:15], "Base 3 → 4 mm (param base_thickness).")
    assert done.meta.status == "done" and done.meta.iteration == 1
    assert requests.list_requests(project, "pending") == []
    assert requests.parse(r.path).meta.result.startswith("Base 3")


def test_mark_done_needs_a_result_and_a_unique_name(project):
    requests.create_request(project, "One", now=NOW)
    requests.create_request(project, "Two", now=NOW)
    with pytest.raises(ProjectError, match="result"):
        requests.mark_done(project, "2026-12-18T1430-one", "  ")
    with pytest.raises(ProjectError, match="several"):
        requests.mark_done(project, "2026-12-18T1430", "x")
    with pytest.raises(ProjectError, match="no request"):
        requests.mark_done(project, "nope", "x")


def test_web_style_request_with_multiline_result(project):
    path = project.dir / "requests" / "2026-12-18T0900-r2-load.md"
    path.write_text(
        "---\nstatus: pending\nsource: web\nsummary: 'R2 changed: 30 N'\n"
        "created: 2026-12-18T09:00:00\n---\nR2 text was 20 N.\n"
    )
    r = requests.mark_done(project, path.name, "Line one.\nLine two: `quoted`", iteration=4)
    again = requests.parse(r.path)
    assert again.meta.source == "web" and again.meta.result == "Line one.\nLine two: `quoted`"
    assert again.meta.iteration == 4 and again.body == "R2 text was 20 N."


def test_bad_front_matter_names_the_file(project):
    bad = project.dir / "requests" / "2026-12-18T0000-bad.md"
    bad.write_text("---\nstatus: maybe\n---\n")
    with pytest.raises(ProjectError, match="2026-12-18T0000-bad.md"):
        requests.list_requests(project)
    bad.write_text("no front matter\n")
    with pytest.raises(ProjectError, match="front matter"):
        requests.parse(bad)


# --------------------------------------------------------------------------- changelog


def _fake_report(project, **changes) -> dict:
    """A minimal report.json as written by a successful full `cad build`."""
    data = {
        "mode": "build",
        "build": {"status": "ok", "error": None},
        "params": {"values": {}, "overrides": {}},
        "drawings": [],
        "summary": {
            "checks": {"passed": 7, "errors": 0, "warnings": 1, "info": 1, "skipped": 0},
            "requirements": {"met": 3, "violated": 0, "open": 0, "unverifiable": 1},
        },
        "ok": True,
    }
    data.update(changes)
    project.output_dir.mkdir(exist_ok=True)
    project.report_json.write_text(json.dumps(data))
    future = time.time() + 5  # newer than every source file
    os.utime(project.report_json, (future, future))
    return data


def test_iteration_numbers_and_message(project):
    assert changelog.iterations(project) == [] and changelog.next_iteration(project) == 1
    _fake_report(project)
    e1 = changelog.add_entry(
        project, "First cable clip.", ["clip for Ø6"], rounds=2, today=dt.date(2026, 12, 18)
    )
    assert e1.iteration == 1 and e1.message == "cable-clip: iter 1 — First cable clip"
    text = e1.path.read_text()
    assert "## iter 1 — 2026-12-18 — First cable clip\n\n2 rounds · checks 7 ✔ 1 ⚠ 0 ✖" in text
    assert "- clip for Ø6" in text
    # The scaffold entry stays below the new one (newest first).
    assert text.index("## iter 1") < text.index("project created")
    e2 = changelog.add_entry(project, "Thicker", rounds=1)
    text = e2.path.read_text()
    assert e2.iteration == 2 and text.index("## iter 2") < text.index("## iter 1")
    assert changelog.iterations(project) == [2, 1]


def test_wip_commit_message(project):
    _fake_report(project, build={"status": "failed", "error": {"message": "x"}}, ok=False)
    with pytest.raises(ProjectError, match="last build failed"):
        changelog.add_entry(project, "Hook", rounds=5)
    e = changelog.add_entry(project, "Hook", rounds=5, wip=True)
    assert e.message == "wip: cable-clip: iter 1 — Hook"
    assert "— WIP: Hook" in e.text and "5 rounds · build FAILED." in e.text


def test_changelog_lists_handled_requests(project):
    r = requests.create_request(project, "Second slot", now=NOW)
    requests.mark_done(project, r.name, "Added.")
    _fake_report(project)
    e = changelog.add_entry(project, "Second slot")
    assert f"`requests/{r.name}` (done)" in e.text


@pytest.mark.parametrize(
    ("setup", "problem"),
    [
        ("stale", "changed after the last build"),
        ("no_drawing", "skipped the drawings"),
        ("cli_param", "--param overrides (width=9)"),
        ("check_mode", "not `cad build`"),
        ("missing", "no output/report.json"),
    ],
)
def test_changelog_refuses_a_report_that_does_not_match(project, setup, problem):
    if setup != "missing":
        data = _fake_report(project)
        if setup == "no_drawing":
            data.pop("drawings")
        if setup == "cli_param":
            data["params"]["overrides"] = {"width": 9}
        if setup == "check_mode":
            data["mode"] = "check"
        project.report_json.write_text(json.dumps(data))
        past = time.time() - 50
        os.utime(project.report_json, (past, past))
        if setup != "stale":
            for src in (project.model_path, project.yaml_path):
                os.utime(src, (past - 10, past - 10))
    with pytest.raises(ProjectError, match="not ready to commit") as err:
        changelog.add_entry(project, "x")
    assert problem in str(err.value)
    assert changelog.iterations(project) == []  # nothing written
    if setup != "missing":
        e = changelog.add_entry(project, "x", force=True)
        assert any(problem in p for p in e.problems)


def test_overrides_from_project_yaml_are_fine(project):
    project.edit(lambda d: d.__setitem__("params", {"width": 9}))
    _fake_report(project, params={"values": {}, "overrides": {"width": 9}})
    assert changelog.report_state(project).problems == []


def test_rounds_are_limited_to_five(project):
    _fake_report(project)
    with pytest.raises(ProjectError, match="1..5"):
        changelog.add_entry(project, "x", rounds=6)


# --------------------------------------------------------------------------- CLI


def test_cli_request_and_changelog_flow(project, capsys):
    assert main(["request", "add", "cable-clip", "Second slot", "--body", "two cables"]) == 0
    assert "Created" in capsys.readouterr().out
    assert main(["request", "list", "cable-clip", "--json"]) == 0
    pending = json.loads(capsys.readouterr().out)
    assert len(pending) == 1 and pending[0]["summary"] == "Second slot"
    name = pending[0]["file"]
    assert main(["request", "done", "cable-clip", name, "--result", "Added slot 2."]) == 0
    assert "iter 1" in capsys.readouterr().out
    assert main(["request", "list", "cable-clip"]) == 0
    assert "no pending requests" in capsys.readouterr().out

    assert main(["changelog", "cable-clip", "--summary", "x"]) == 2  # no build yet
    assert "not ready to commit" in capsys.readouterr().err
    _fake_report(project)
    assert main(["changelog", "cable-clip", "--summary", "Second slot", "--rounds", "1"]) == 0
    out = capsys.readouterr().out
    assert out.strip().endswith("cable-clip: iter 1 — Second slot")

    assert main(["list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["pending_requests"] == 0
