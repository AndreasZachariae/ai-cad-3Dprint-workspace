"""cadlib.project: scaffolding, slugs, inbox, yaml round trip, references (spec §8)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from build123d import Box, export_step

from cadlib.project import ProjectError, list_projects, load_ref, new_project, resolve


def test_new_project_scaffold(workspace: Path):
    result = new_project(
        "shelf-bracket",
        purpose="Holds a 16 mm shelf.\nTwo screws.",
        material="PETG",
        today=dt.date(2026, 12, 18),
    )
    d = result.project.dir
    assert d == workspace / "projects" / "shelf-bracket"
    for name in (
        "project.yaml",
        "requirements.md",
        "changelog.md",
        "model.py",
        "requests/.gitkeep",
    ):
        assert (d / name).is_file(), name
    assert (d / "input" / "images").is_dir() and (d / "input" / "refs").is_dir()
    pf = result.project.load()
    assert pf.name == "Shelf bracket" and pf.slug == "shelf-bracket"
    assert pf.print.material == "PETG" and pf.created == dt.date(2026, 12, 18)
    assert pf.purpose == "Holds a 16 mm shelf.\nTwo screws."
    assert (
        (d / "model.py")
        .read_text()
        .startswith('"""Shelf bracket — Holds a 16 mm shelf. Units: mm."""')
    )
    compile((d / "model.py").read_text(), "model.py", "exec")


def test_new_project_never_overwrites(workspace: Path):
    new_project("demo")
    (workspace / "projects" / "demo" / "model.py").write_text("# mine\n")
    with pytest.raises(ProjectError, match="already exists"):
        new_project("demo")
    assert (workspace / "projects" / "demo" / "model.py").read_text() == "# mine\n"


@pytest.mark.parametrize("slug", ["Demo", "demo_1", "../escape", ""])
def test_new_project_rejects_bad_slugs(workspace: Path, slug: str):
    with pytest.raises(ProjectError):
        new_project(slug)


def test_new_project_rejects_unknown_material(workspace: Path):
    with pytest.raises(ProjectError, match="unknown material"):
        new_project("demo", material="Nylon")
    assert not (workspace / "projects" / "demo").exists()


def test_from_inbox(workspace: Path):
    inbox = workspace / "inbox"
    (inbox / "photo.jpg").write_bytes(b"jpg")
    (inbox / "wall.STEP").write_bytes(b"step")
    (inbox / "notes.txt").write_text("measured 16 mm")
    (inbox / "misc.bin").write_bytes(b"?")
    (inbox / ".gitkeep").touch()
    result = new_project("demo", from_inbox=True)
    d = result.project.dir
    assert (d / "input/images/photo.jpg").read_bytes() == b"jpg"
    assert (d / "input/refs/wall.STEP").read_bytes() == b"step"
    assert (d / "input/notes.md").read_text() == "measured 16 mm"
    assert (d / "input/misc.bin").is_file()
    assert sorted(p.name for p in inbox.iterdir()) == [".gitkeep"]
    assert len(result.moved) == 4


def test_edit_round_trip_keeps_comments(workspace: Path):
    project = new_project("demo").project
    project.edit(lambda data: data["print"].__setitem__("material", "PETG"))
    text = project.yaml_path.read_text()
    assert "material: PETG" in text
    assert "# draft | in-progress | done | archived" in text
    assert project.load().print.material == "PETG"


def test_edit_rejects_invalid_change(workspace: Path):
    project = new_project("demo").project
    before = project.yaml_path.read_text()
    with pytest.raises(ProjectError):
        project.edit(lambda data: data.__setitem__("status", "finished"))
    assert project.yaml_path.read_text() == before


def test_slug_must_match_folder(workspace: Path):
    project = new_project("demo").project
    project.yaml_path.write_text(project.yaml_path.read_text().replace("slug: demo", "slug: other"))
    with pytest.raises(ProjectError, match="does not match"):
        project.load()


def test_resolve_and_list(workspace: Path, monkeypatch: pytest.MonkeyPatch):
    a = new_project("alpha").project
    new_project("beta")
    assert resolve("alpha").dir == a.dir
    assert resolve(str(a.dir)).dir == a.dir
    assert resolve(str(a.model_path)).dir == a.dir
    monkeypatch.chdir(a.dir / "input")
    assert resolve(".").dir == a.dir
    with pytest.raises(ProjectError):
        resolve("gamma")
    assert [p.slug for p in list_projects()] == ["alpha", "beta"]


def test_load_ref(workspace: Path):
    project = new_project("demo").project
    export_step(Box(10, 20, 30), project.refs_dir / "block.step")
    (project.refs_dir / "design.f3d").write_bytes(b"fusion")
    shape = load_ref("block.step", project.dir)
    assert shape.bounding_box().size.Z == pytest.approx(30)
    with pytest.raises(ProjectError, match="export as STEP"):
        load_ref("design.f3d", project.dir)
    with pytest.raises(ProjectError, match="not found"):
        load_ref("missing.step", project.dir)
    with pytest.raises(ProjectError, match="outside"):
        load_ref("../../model.py", project.dir)
