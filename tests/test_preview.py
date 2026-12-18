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


def test_parts_refs_and_bed(viewer: list[dict]) -> None:
    result = previewlib.preview(ROOT / "examples" / "adapter-from-step")
    assert result.parts == ["adapter"] and result.refs == ["flange.step", "tube.step"]
    assert result.print == [{"part": "adapter", "orientation": "face:-Z", "printer": "a1-mini"}]

    (call,) = viewer
    assert call["names"] == ["design", "print"] and call["port"] == 3939
    design, printing = call["groups"]
    assert _labels(design) == ["adapter", "refs"]
    refs = design.children[1]
    assert _labels(refs) == ["flange.step", "tube.step"]
    assert all(tuple(r.color)[3] < 1 for r in refs.children)  # ghosted
    group = printing.children[0]
    assert _labels(group) == ["adapter", "bed", "volume"]
    # The print layout sits beside the design (both are shown at once), on the bed at z = 0.
    assert printing.bounding_box().min.X > design.bounding_box().max.X
    assert abs(group.children[0].bounding_box().min.Z) < 1e-6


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
    assert call["names"] == ["design"]
    assert _labels(call["groups"][0]) == ["adapter"]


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
        "CAD: Build",
        "CAD: Preview",
        "CAD: Doctor",
    ]
    commands = next(a for a in build_parser()._actions if a.dest == "command").choices  # noqa: SLF001
    for button in buttons:
        task = tasks[button["task"]]
        assert task["command"] == "cad" and task["args"][0] in commands
    assert tasks["CAD: Build"]["args"] == ["build", "${fileDirname}"]
    assert tasks["CAD: Preview"]["args"] == ["preview", "${fileDirname}"]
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
