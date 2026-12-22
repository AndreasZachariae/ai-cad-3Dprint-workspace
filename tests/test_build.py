"""End-to-end builds through the worker subprocess (M2 acceptance criteria).

Slower than the unit tests (a few seconds per build): each build starts a fresh
Python process that imports build123d.
"""

from __future__ import annotations

import json
import shutil
import struct
from pathlib import Path

import numpy as np
import pytest
from build123d import import_step

from cadlib import build, cli
from cadlib.config import EXAMPLES_DIR
from cadlib.project import Project, new_project

GOLDEN = ["mounting-plate", "shelf-bracket", "box-with-lid", "adapter-from-step"]


def read_stl(path: Path) -> np.ndarray:
    """Vertices (N, 3) of a binary STL."""
    data = path.read_bytes()
    (count,) = struct.unpack_from("<I", data, 80)
    records = np.frombuffer(
        data,
        dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
        count=count,
        offset=84,
    )
    return records["v"].reshape(-1, 3).astype(float)


def write_model(project: Project, body: str) -> None:
    project.model_path.write_text(
        "from build123d import *\nfrom cadlib.params import Param, params_dataclass\n\n\n"
        "@params_dataclass\nclass Params:\n    size: float = Param(10.0, min=1, max=400)\n\n\n"
        + body
    )


def copy_example(slug: str, tmp_path: Path) -> Project:
    target = tmp_path / slug
    shutil.copytree(EXAMPLES_DIR / slug, target, ignore=shutil.ignore_patterns("output"))
    return Project(target)


# --- cad new demo && cad build demo ------------------------------------------------------


def test_new_and_build_template(workspace: Path, capsys):
    assert cli.main(["new", "demo"]) == 0
    assert cli.main(["build", "demo"]) == 0
    summary = capsys.readouterr().out
    assert "demo — Demo" in summary and "body" in summary

    d = workspace / "projects" / "demo"
    out = d / "output"
    expected = [
        "body.step",
        "body.stl",
        "assembly.step",
        "params.json",
        "report.json",
        "viewer/scene.json",
        "renders/body_iso.png",
        "renders/body_front.png",
        "renders/body_top.png",
        "renders/body_right.png",
        "renders/body_print.png",
        "renders/assembly_iso.png",
        "renders/body_sheet.png",
        "drawing_body.svg",
        "renders/drawing_body.png",
    ]
    for name in expected:
        assert (out / name).is_file() and (out / name).stat().st_size > 0, name
    assert (d / "report.md").is_file()
    assert not (d / "__pycache__").exists()

    report = json.loads((out / "report.json").read_text())
    assert report["ok"] and report["build"]["status"] == "ok"
    assert report["parts"][0]["printer"]["id"] == "a1-mini"
    [drawing] = report["drawings"]
    assert drawing["file"] == "output/drawing_body.svg" and drawing["skipped"] == []
    assert report["parts"][0]["files"]["drawing"] == "output/drawing_body.svg"
    # One review sheet per part for Claude (D-060); the web UI's gallery leaves it out.
    assert report["parts"][0]["files"]["review_sheet"] == "output/renders/body_sheet.png"
    assert "output/renders/body_sheet.png" not in report["renders"]
    assert "look: output/renders/body_sheet.png" in summary
    params = json.loads((out / "params.json").read_text())
    assert [p["name"] for p in params["schema"]] == ["length", "width", "height"]
    scene = json.loads((out / "viewer/scene.json").read_text())
    assert scene["version"] == 3
    ids = []

    def walk(node):
        ids.append(node["id"])
        for child in node.get("parts", []):
            walk(child)

    walk(scene)
    for node in (
        "/Group/design/body",
        "/Group/print/body/body",
        "/Group/print/body/bed",
        "/Group/print/body/volume",
    ):
        assert node in ids


def test_json_output_and_param_override(workspace: Path, capsys):
    new_project("demo")
    capsys.readouterr()
    assert cli.main(["build", "demo", "--param", "length=60", "--no-render", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["params"]["values"]["length"] == 60.0
    assert report["parts"][0]["bbox"]["size"][0] == pytest.approx(60)
    assert not (workspace / "projects/demo/output/renders").exists()


def test_report_list_check_render(workspace: Path, capsys):
    new_project("demo")
    assert cli.main(["build", "demo", "--no-render"]) == 0
    (workspace / "projects/demo/report.md").unlink()
    assert cli.main(["report", "demo"]) == 0
    assert (workspace / "projects/demo/report.md").is_file()
    assert cli.main(["check", "demo"]) == 0
    report = json.loads((workspace / "projects/demo/output/report.json").read_text())
    assert report["mode"] == "check" and report["ok"]
    assert report["drawings"][0]["part"] == "body"  # carried over from the build
    assert cli.main(["render", "demo", "--views", "iso,print"]) == 0
    assert (workspace / "projects/demo/output/renders/body_print.png").is_file()
    capsys.readouterr()
    assert cli.main(["list", "--json"]) == 0
    entries = json.loads(capsys.readouterr().out)
    assert entries[0]["slug"] == "demo" and entries[0]["build"] == "ok"


# --- broken model.py → readable error ------------------------------------------------------


@pytest.mark.parametrize(
    "body, stage, line, fragment",
    [
        (
            "def build(p):\n    return {'body': Box(p.size, p.size, p.size).faces()[99]}\n",
            "build",
            11,
            "IndexError",
        ),
        ("def build(p):\n    return {'body': Box(1, 1, 1)\n", "model", 11, "SyntaxError"),
        ("def build(p):\n    return Box(1, 1, 1)\n", "build", None, "dict[str, Part]"),
        ("def build(p):\n    return {'Body Part': Box(1, 1, 1)}\n", "build", None, "part name"),
    ],
)
def test_broken_model_reports_file_line_excerpt(workspace: Path, body, stage, line, fragment):
    project = new_project("demo").project
    write_model(project, body)
    report = build.run_worker(project, "build", render=False)
    error = report["build"]["error"]
    assert report["build"]["status"] == "error" and not report["ok"]
    assert error["stage"] == stage
    assert error["file"].endswith("demo/model.py")
    assert fragment in f"{error['type']}: {error['message']}"
    if line:
        assert error["line"] == line
        assert f"> {line:4d} |" in error["excerpt"]
    saved = json.loads(project.report_json.read_text())
    assert saved["build"]["error"]["stage"] == stage
    assert "## Build error" in project.report_md.read_text()


def test_cli_exit_code_and_summary_for_broken_model(workspace: Path, capsys):
    project = new_project("demo").project
    write_model(project, "def build(p):\n    raise ValueError('wall too thin')\n")
    assert cli.main(["build", "demo", "--no-render"]) == 2
    out = capsys.readouterr().out
    assert (
        "BUILD FAILED (build)" in out and "ValueError: wall too thin" in out and ">   11 |" in out
    )


def test_timeout_kills_the_worker(workspace: Path):
    project = new_project("demo").project
    write_model(project, "def build(p):\n    while True:\n        pass\n")
    report = build.run_worker(project, "build", render=False, timeout=6)
    assert report["build"]["error"]["stage"] == "timeout"
    assert json.loads(project.report_json.read_text())["build"]["error"]["stage"] == "timeout"


# --- orientation of exports ------------------------------------------------------------------


def test_stl_print_orientation_and_step_design_orientation(tmp_path: Path):
    project = copy_example("box-with-lid", tmp_path)
    report = build.run_worker(project, "build", render=False)
    assert report["ok"]
    lid = next(p for p in report["parts"] if p["name"] == "lid")
    assert lid["orientation"]["chosen"] == "face:+Z"

    # STEP: design orientation, the lid sits on the box (z 26..32).
    step_box = import_step(project.output_dir / "lid.step").bounding_box()
    assert (step_box.min.Z, step_box.max.Z) == pytest.approx((26.0, 32.0), abs=1e-6)
    assembly = import_step(project.output_dir / "assembly.step").bounding_box()
    assert assembly.size.Z == pytest.approx(32.0, abs=1e-6)

    # STL: print orientation, on z = 0, centred on the XY origin, flipped (6 mm high).
    for name, height in (("lid", 6.0), ("box", 30.0)):
        v = read_stl(project.output_dir / f"{name}.stl")
        lo, hi = v.min(axis=0), v.max(axis=0)
        assert lo[2] == pytest.approx(0, abs=1e-4)
        assert hi[2] == pytest.approx(height, abs=1e-4)
        assert (lo[:2] + hi[:2]) == pytest.approx([0, 0], abs=1e-3)
    # The flipped lid: its 60 x 40 plate is now at the bottom (z 0..2).
    v = read_stl(project.output_dir / "lid.stl")
    low = v[v[:, 2] < 1.0]
    assert np.ptp(low[:, 0]) == pytest.approx(60, abs=1e-3)


# --- printer fallback ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "size, material, printer",
    [
        (100, "PLA", "a1-mini"),
        (200, "PLA", "x1c"),  # too large for the A1 mini in every orientation
        (300, "PLA", "h2s"),
        (50, "ASA/ABS", "x1c"),  # small, but ASA/ABS needs an enclosure
    ],
)
def test_printer_fallback(workspace: Path, size, material, printer):
    project = new_project("demo", material=material).project
    write_model(project, "def build(p):\n    return {'body': Box(p.size, p.size, 10)}\n")
    report = build.run_worker(project, "build", {"size": size}, render=False)
    part = report["parts"][0]
    assert part["printer"]["id"] == printer and report["ok"]


def test_oversize_for_every_printer_is_an_error(workspace: Path):
    project = new_project("demo").project
    write_model(project, "def build(p):\n    return {'body': Box(p.size, 30, 10)}\n")
    report = build.run_worker(project, "build", {"size": 390}, render=False)
    assert report["build"]["status"] == "ok" and not report["ok"]
    failed = [c for c in report["checks"] if c["status"] == "fail"]
    assert [c["id"] for c in failed] == ["fits_printer:body"]
    assert cli._exit_code(report) == 1


def test_asa_on_a1_mini_is_flagged(workspace: Path):
    project = new_project("demo", material="ASA/ABS", printer="a1-mini").project
    report = build.run_worker(project, "build", render=False)
    check = next(c for c in report["checks"] if c["id"] == "fits_printer:body")
    assert check["status"] == "fail" and "does not support ASA/ABS" in check["message"]


# --- golden examples --------------------------------------------------------------------------


@pytest.mark.parametrize("slug", GOLDEN)
def test_golden_example(slug: str, tmp_path: Path):
    project = copy_example(slug, tmp_path)
    expected = json.loads((project.dir / "expected.json").read_text())
    report = build.run_worker(project, "build", render=False)
    assert report["build"]["status"] == "ok", report["build"]["error"]
    tol = expected["tolerance"]
    parts = {p["name"]: p for p in report["parts"]}
    assert set(parts) == set(expected["parts"])
    for name, exp in expected["parts"].items():
        got = parts[name]
        assert got["bbox"]["size"] == pytest.approx(exp["bbox_size"], abs=tol["bbox_mm"]), name
        assert got["print_size_mm"] == pytest.approx(exp["print_size_mm"], abs=tol["bbox_mm"]), name
        assert got["volume_mm3"] == pytest.approx(exp["volume_mm3"], rel=tol["volume_rel"]), name
        assert got["orientation"]["chosen"] == exp["orientation"], name
        assert got["printer"]["id"] == exp["printer"], name
    assert report["assembly"]["bbox"]["size"] == pytest.approx(
        expected["assembly_bbox_size"], abs=tol["bbox_mm"]
    )
    assert report["measures"] == pytest.approx(expected["measures"], abs=1e-3)
    assert {r["id"]: r["status"] for r in report["requirements"]} == expected["requirements"]
    summary = report["summary"]["checks"]
    assert {"errors": summary["errors"], "warnings": summary["warnings"]} == expected["checks"]
    strength = {r["name"]: r["utilization"] for r in report.get("strength", [])}
    for name, util in expected.get("strength", {}).items():
        assert strength[name] == pytest.approx(util, abs=1e-3), name

    # Drawings: one per part, and every critical dimension of the model is on it.
    drawings = {d["part"]: d for d in report["drawings"]}
    assert set(drawings) == set(expected["parts"])
    for name, d in drawings.items():
        assert (project.dir / d["file"]).is_file()
        assert d["skipped"] == [], d["skipped"]
        critical = [x for x in d["dims"] if x["kind"] != "overall"]
        assert critical, name
    assert "## Drawings" in project.report_md.read_text()

    # Dimension lines for the web viewer (D-052): every named one is a real parameter.
    dims = json.loads((project.output_dir / "viewer" / "dims.json").read_text())["dims"]
    params = json.loads((project.output_dir / "params.json").read_text())
    names = {p["name"] for p in params["schema"]}
    named = [d for d in dims if d.get("param")]
    assert named and {d["param"] for d in named} <= names


# --- M3: orientation-sensitive strength, STEP fixture -------------------------------------------


def test_shelf_bracket_standing_fails_its_load_requirement(tmp_path: Path):
    project = copy_example("shelf-bracket", tmp_path)
    project.edit(lambda data: data["print"]["orientation"].update(bracket="as-modeled"))
    report = build.run_worker(project, "build", render=False, drawings=False)
    r2 = next(r for r in report["requirements"] if r["id"] == "R2")
    assert r2["status"] == "violated" and "plate_bending" in r2["evidence"]
    plate = next(r for r in report["strength"] if r["name"] == "plate_bending")
    assert plate["allowable"]["layer_factor"] == pytest.approx(0.5)
    assert plate["utilization"] == pytest.approx(0.8715, abs=1e-3)  # 11.11 / 12.75
    rationale = report["parts"][0]["orientation"]["rationale"]
    assert rationale.startswith("set in project.yaml") and "auto would pick face:+Y" in rationale
    assert cli._exit_code(report) == 1
    md = project.report_md.read_text()
    assert "## Strength" in md and "across the layers" in md


def test_adapter_fixture_is_reproducible(tmp_path: Path):
    """The committed STEP fixtures match what the generator script produces."""
    import importlib.util

    script = Path(__file__).parent / "fixtures" / "make_adapter_refs.py"
    spec = importlib.util.spec_from_file_location("make_adapter_refs", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main(tmp_path)
    committed = EXAMPLES_DIR / "adapter-from-step" / "input" / "refs"
    for name in ("flange.step", "tube.step"):
        new, old = import_step(tmp_path / name), import_step(committed / name)
        assert new.volume == pytest.approx(old.volume, rel=1e-9), name
        assert tuple(new.bounding_box().size) == pytest.approx(tuple(old.bounding_box().size))


def test_print_view_origin_is_the_front_left_bed_corner(monkeypatch):
    """Print group: bed x 0..w, y 0..d, z <= 0; the part stands in its middle on z = 0."""
    from build123d import Box

    from cadlib import orientation, tessellate

    captured = {}

    def fake_export(_, design, printing, names):
        captured["print"] = printing
        return "{}"

    monkeypatch.setattr("ocp_tessellate.convert.export_three_cad_viewer_js", fake_export)
    part = Box(40, 20, 10)
    placed = part.moved(orientation.placement(part, (0, 0, 0)))  # centred in XY, on z = 0
    tessellate.build_scene({"a": part, "b": part}, {"a": placed, "b": placed}, {},
                           {"a": (180.0, 160.0, 180.0), "b": None}, {})  # fmt: skip

    group_a, group_b = captured["print"].children
    shapes = {s.label: s.bounding_box() for s in group_a.children}
    bed, a = shapes["bed"], shapes["a"]
    assert (bed.min.X, bed.min.Y, bed.max.Z) == pytest.approx((0, 0, 0))
    assert (bed.max.X, bed.max.Y) == pytest.approx((180, 160))
    assert (a.center().X, a.center().Y, a.min.Z) == pytest.approx((90, 80, 0))
    # No fitting printer: the part's own footprint starts at the origin of its slot.
    b = group_b.children[0].bounding_box()
    assert (b.min.X, b.min.Y, b.min.Z) == pytest.approx((180 + tessellate.GAP_MM, 0, 0))


def test_unknown_param_in_critical_dims_is_a_warning(workspace: Path):
    project = new_project("demo").project
    model = project.dir / "model.py"
    model.write_text(
        model.read_text()
        + """

def critical_dims(p, parts):
    from cadlib import drawing as dwg

    return [dwg.Linear("body", (0, 0, 0), (0, 0, 1), axis="Z", param="no_such_param")]
"""
    )
    report = build.run_worker(project, "build", render=False)
    assert report["build"]["status"] == "ok", report["build"]["error"]
    assert any("unknown parameter 'no_such_param'" in w for w in report["build"]["warnings"])
    dims = json.loads((project.output_dir / "viewer" / "dims.json").read_text())["dims"]
    assert dims and dims[0]["param"] is None
