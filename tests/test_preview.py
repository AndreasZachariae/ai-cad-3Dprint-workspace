"""OCP CAD Viewer preview (spec §12, M5): what `show_project` / `cad preview` send."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cadlib import preview as previewlib
from cadlib.cli import main
from cadlib.project import new_project

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def viewer(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """A viewer on port 3939 that records what is shown instead of sending it."""
    shown: list[dict] = []
    monkeypatch.setattr(previewlib, "viewer_port", lambda: 3939)
    monkeypatch.setattr(
        previewlib,
        "_show",
        lambda groups, names, port: shown.append({"groups": groups, "names": names, "port": port}),
    )
    return shown


def _labels(compound) -> list[str]:
    return [child.label for child in compound.children]


def test_parts_once_refs_and_printer_group(viewer: list[dict]) -> None:
    result = previewlib.preview(ROOT / "examples" / "adapter-from-step")
    assert result.parts == ["adapter"] and result.refs == ["flange.step", "tube.step"]
    assert result.print == [{"part": "adapter", "orientation": "face:-Z", "printer": "a1-mini"}]

    (call,) = viewer
    assert call["names"] == ["adapter", "refs", "printer"] and call["port"] == 3939
    part, refs, printer = call["groups"]
    assert part.label == "adapter"  # shown once, as assembled
    assert _labels(refs) == ["flange.step", "tube.step"]
    assert all(tuple(r.color)[3] < 1 for r in refs.children)  # ghosted
    assert printer.label == "printer a1-mini" and _labels(printer) == ["bed", "volume"]
    bed, volume = printer.children
    part_box, bed_box = part.bounding_box(), bed.bounding_box()
    assert abs(bed_box.max.Z - part_box.min.Z) < 1e-6  # the bed touches the parts from below
    assert abs(bed_box.center().X - part_box.center().X) < 1e-6
    assert (round(bed_box.size.X), round(bed_box.size.Y)) == (180, 180)  # A1 mini bed
    assert round(volume.bounding_box().size.Z) == 180


@pytest.mark.parametrize(
    "example", ["mounting-plate", "box-with-lid", "shelf-bracket", "adapter-from-step"]
)
def test_same_orientation_and_printer_as_the_build(viewer: list[dict], example: str) -> None:
    """The preview places parts with the build's code (golden expected.json)."""
    expected = json.loads((ROOT / "examples" / example / "expected.json").read_text())["parts"]
    result = previewlib.preview(ROOT / "examples" / example / "model.py")
    got = {p["part"]: (p["orientation"], p["printer"]) for p in result.print}
    assert got == {name: (e["orientation"], e["printer"]) for name, e in expected.items()}


def test_no_bed_no_refs(viewer: list[dict]) -> None:
    result = previewlib.preview("examples/adapter-from-step", bed=False, refs=False)
    assert result.print == [] and result.refs == []
    (call,) = viewer
    assert call["names"] == ["adapter"]


def test_param_override(viewer: list[dict]) -> None:
    base = previewlib.preview("examples/mounting-plate", bed=False)
    wide = previewlib.preview("examples/mounting-plate", bed=False, overrides={"width": 90})
    assert base.parts == wide.parts
    sizes = [call["groups"][0].bounding_box().size for call in viewer]
    assert sizes[0] != sizes[1]


def test_viewer_not_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(previewlib, "viewer_port", lambda: None)
    with pytest.raises(previewlib.PreviewError, match="OCP CAD Viewer is not open"):
        previewlib.preview("examples/mounting-plate")


def test_model_error_names_file_and_line(workspace: Path, viewer: list[dict]) -> None:
    project = new_project("broken", name="Broken").project
    text = project.model_path.read_text()
    project.model_path.write_text(text.replace('return {"body": body}', "return 1 / 0"))
    with pytest.raises(previewlib.PreviewError, match=r"model\.py:\d+: ZeroDivisionError"):
        previewlib.preview("broken")
    assert not viewer
    assert not project.output_dir.exists()  # a preview writes nothing


def test_show_project_exits_2_with_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(previewlib, "viewer_port", lambda: None)
    with pytest.raises(SystemExit) as exc:
        previewlib.show_project(ROOT / "examples" / "mounting-plate" / "model.py")
    assert exc.value.code == 2
    assert "OCP CAD Viewer is not open" in capsys.readouterr().err


def test_cli_preview_json(viewer: list[dict], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["preview", "examples/box-with-lid", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["parts"] == ["box", "lid"] and len(data["print"]) == 2


def test_cli_preview_without_viewer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(previewlib, "viewer_port", lambda: None)
    assert main(["preview", "examples/box-with-lid", "--json"]) == 2
    assert "not open" in json.loads(capsys.readouterr().out)["error"]


def test_vscode_tasks_and_buttons() -> None:
    """Every status bar button runs a task that exists and calls an existing cad command."""
    from cadlib.cli import build_parser

    def jsonc(path: Path) -> dict:
        lines = [ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("//")]
        return json.loads("\n".join(lines))

    tasks = {t["label"]: t for t in jsonc(ROOT / ".vscode" / "tasks.json")["tasks"]}
    settings = jsonc(ROOT / ".vscode" / "settings.json")
    buttons = settings["VsCodeTaskButtons.tasks"]
    assert [b["task"] for b in buttons] == [
        "CAD: Web UI",
        "CAD: Build Model",
        "CAD: Preview",
        "CAD: Doctor",
    ]
    commands = next(a for a in build_parser()._actions if a.dest == "command").choices  # noqa: SLF001
    for button in buttons:
        task = tasks[button["task"]]
        assert task["command"] == "cad" and task["args"][0] in commands
    assert tasks["CAD: Build Model"]["args"] == ["build", "--active", "${fileDirname}"]
    assert tasks["CAD: Preview"]["args"] == ["preview", "--active", "${fileDirname}"]
    assert "from cadlib.preview import" in settings["OcpCadViewer.advanced.autostartTriggers"]


@pytest.mark.parametrize(
    "model",
    sorted(
        [*ROOT.glob("examples/*/model.py"), *ROOT.glob("projects/*/model.py")],
        key=lambda p: str(p),
    ),
    ids=lambda p: p.parent.name,
)
def test_every_model_has_the_preview_main_block(model: Path) -> None:
    text = model.read_text()
    assert 'if __name__ == "__main__":' in text and "show_project(__file__)" in text


def test_active_falls_back_to_the_most_recently_changed_project(
    workspace: Path, viewer: list[dict], capsys: pytest.CaptureFixture[str]
) -> None:
    import os

    older = new_project("older", name="Older").project
    newer = new_project("newer", name="Newer").project
    os.utime(older.model_path, (1, 1))
    for f in newer.dir.rglob("*"):
        os.utime(f, (1, 1))
    os.utime(older.yaml_path, (2, 2))
    elsewhere = workspace / "notes"
    elsewhere.mkdir()

    assert main(["preview", "--active", str(elsewhere)]) == 0
    captured = capsys.readouterr()
    assert "using the most recently changed project: older" in captured.err
    assert "Preview of older" in captured.out
    # Inside a project, --active changes nothing.
    assert main(["preview", "--active", str(newer.dir / "input")]) == 0
    assert "Preview of newer" in capsys.readouterr().out
    # Without --active, a folder outside every project is still an error.
    assert main(["preview", str(elsewhere)]) == 2
