"""Less context per Claude run (D-060): `cad status`, words logged by the CLI, the build
summary, formatting in `cad changelog`, and the one-page API reference."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import time
from pathlib import Path

import pytest

from cadlib import changelog, fmt, overview, report, requests
from cadlib.cli import main
from cadlib.project import new_project

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(workspace: Path):
    return new_project(
        "cable-clip", purpose="Clip for a 6 mm cable", words="A clip for my 6 mm cable.\nPLA."
    ).project


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fake_report(project, **changes) -> dict:
    """A report.json as a successful full `cad build` of the current files writes it."""
    data = {
        "mode": "build",
        "project": {"slug": project.slug, "name": "Cable clip", "dir": str(project.dir)},
        "inputs": {
            "model_sha256": _sha(project.model_path),
            "project_sha256": _sha(project.yaml_path),
        },
        "toolchain": {},
        "build": {"status": "ok", "error": None, "warnings": []},
        "params": {"values": {}, "overrides": {}},
        "parts": [],
        "checks": [],
        "requirements": [],
        "drawings": [],
        "summary": {
            "checks": {"passed": 7, "errors": 0, "warnings": 0, "info": 0, "skipped": 0},
            "requirements": {"met": 0, "violated": 0, "open": 0, "unverifiable": 0},
        },
        "ok": True,
    }
    data.update(changes)
    project.output_dir.mkdir(exist_ok=True)
    project.report_json.write_text(json.dumps(data))
    future = time.time() + 5  # newer than every source file
    os.utime(project.report_json, (future, future))
    return data


# --------------------------------------------------------------------------- words


def test_new_project_quotes_the_owners_words(project):
    text = (project.dir / "requirements.md").read_text()
    assert "Clip for a 6 mm cable" in text
    assert "The owner's words:\n\n> A clip for my 6 mm cable.\n> PLA.\n" in text


def test_request_add_logs_the_words_in_requirements_md(project, capsys):
    before = (project.dir / "requirements.md").read_text()
    assert main(["request", "add", "cable-clip", "Wider", "--body", "Make it 2 mm wider."]) == 0
    assert "logged" in capsys.readouterr().out
    [req] = requests.list_requests(project, "pending")
    after = (project.dir / "requirements.md").read_text()
    assert after.startswith(before.rstrip("\n"))  # append-only
    assert re.search(rf"## \d{{4}}-\d\d-\d\d — request {re.escape(req.name)}\n\n> Make it", after)
    assert main(["request", "add", "cable-clip", "Quiet", "--no-log"]) == 0
    assert (project.dir / "requirements.md").read_text() == after


# --------------------------------------------------------------------------- cad status


def test_status_has_requests_unmet_requirements_and_build_state(project, capsys):
    def mutate(data):
        data["requirements"] = [
            {"id": "R1", "text": "Fits a 6 mm cable", "kind": "fit", "source": "user"},
            {"id": "R2", "text": "Rounded edges", "kind": "feature", "source": "claude"},
            {"id": "R3", "text": "Old", "kind": "note", "status": "archived"},
        ]

    project.edit(mutate)
    requests.create_request(project, "Second slot", "Add a slot for a 4 mm cable too.")
    assert main(["status", "cable-clip"]) == 0
    out = capsys.readouterr().out
    assert "last build: none" in out
    assert "○ R1 open [no check]: Fits a 6 mm cable" in out
    assert "proposed (source: claude, the owner has not confirmed): R2" in out
    assert "archived (ids not reusable): R3" in out
    assert "pending requests: 1" in out and "Add a slot for a 4 mm cable too." in out
    assert "## 20" in out  # the newest changelog entry

    _fake_report(
        project,
        requirements=[
            {"id": "R1", "status": "met", "evidence": "slot 6.4 mm", "proposed": False},
            {"id": "R2", "status": "met", "evidence": "", "proposed": True},
        ],
        parts=[
            {
                "name": "clip",
                "bbox": {"size": [20.0, 10.0, 5.0]},
                "mass_g": 1.2,
                "printer": {"id": "a1-mini"},
                "orientation": {"chosen": "face:-Z"},
                "files": {"review_sheet": "output/renders/clip_sheet.png"},
            }
        ],
    )
    assert main(["status", "cable-clip"]) == 0
    out = capsys.readouterr().out
    assert "requirements: 2/2 met" in out and "○ R1" not in out
    assert "look: output/renders/clip_sheet.png" in out
    assert "changed after the last build" not in out
    project.model_path.write_text(project.model_path.read_text() + "\n# owner's edit\n")
    assert main(["status", "cable-clip", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["build"]["changed_after"] == ["model.py"]
    assert data["pending_requests"][0]["body"] == "Add a slot for a 4 mm cable too."


def test_status_lists_scratch_files_and_projects_the_owner_mentions(project, capsys):
    """No `ls` needed (D-062): what earlier runs left in output/scratch/, and the other
    projects the owner's words name ("like the torch holder")."""
    new_project("torch-holder-a", purpose="Torch holder")
    new_project("torch-holder-b", purpose="Torch holder, other mount")
    new_project("lamp", purpose="A lamp")  # too short a name to match by words
    requests.create_request(
        project, "Clamp", "Clip it in like the other project, the torch holder. Lamp-like."
    )
    scratch = project.output_dir / "scratch"
    (scratch / "photos").mkdir(parents=True)
    (scratch / "photos" / "a-grid.png").write_bytes(b"png")
    (scratch / "fit.py").write_text("print(1)\n")
    assert main(["status", "cable-clip"]) == 0
    out = capsys.readouterr().out
    assert "output/scratch/ (earlier runs, kept by builds; newest first): " in out
    assert "fit.py" in out and "photos/ (1 file)" in out
    assert "other projects mentioned: torch-holder-a, torch-holder-b (`cad status" in out
    assert "lamp" not in out.split("other projects mentioned:")[1].splitlines()[0]
    assert overview._slug_phrase("torch-holder-a") == "torch holder"
    assert overview._slug_phrase("m3-insert-2") == "m3 insert"


def test_git_state_of_a_folder_outside_git(project):
    assert overview.git_tracked(project) is None  # tmp_path is no repository


def test_git_state_of_the_shipped_projects():
    from cadlib.project import Project

    assert overview.git_tracked(Project(ROOT / "projects" / "example-wall-hook")) is True


# --------------------------------------------------------------------------- summary


def test_summary_lists_what_a_round_needs():
    rep = {
        "project": {"slug": "s", "name": "S", "dir": "projects/s"},
        "build": {"status": "ok", "error": None, "warnings": ["w1"], "duration_s": 1.0},
        "ok": False,
        "material": {"id": "PLA", "name": "PLA"},
        "parts": [
            {
                "name": "arm",
                "bbox": {"size": [10.0, 20.0, 30.0]},
                "volume_mm3": 1000.0,
                "mass_g": 1.2,
                "printer": {"id": "a1-mini"},
                "orientation": {
                    "spec": "auto",
                    "chosen": "face:+Y",
                    "rationale": "face:+Y: no overhang beyond 45°; height 20.0 mm; "
                    "as-modeled (face:-Z): overhang 5 mm²; next best face:-X: x",
                },
                "files": {"review_sheet": "output/renders/arm_sheet.png"},
            }
        ],
        "requirements": [
            {
                "id": "R1",
                "status": "violated",
                "text": "Holds 2 kg",
                "evidence": "0.7 > 0.5",
                "proposed": False,
            },
            {
                "id": "R2",
                "status": "unverifiable",
                "text": "Quiet",
                "evidence": "",
                "proposed": True,
            },
            {"id": "R3", "status": "met", "text": "Width", "evidence": "", "proposed": False},
        ],
        "summary": {
            "checks": {"passed": 3, "errors": 1, "warnings": 0, "info": 1, "skipped": 0},
            "requirements": {"met": 1, "violated": 1, "open": 0, "unverifiable": 1, "proposed": 1},
        },
        "strength": [
            {"name": "arm_bending", "utilization": 0.7, "limit": 0.5, "status": "fail"},
            {"name": "pull", "utilization": 0.1, "limit": 0.5, "status": "pass"},
        ],
        "drawings": [
            {
                "part": "arm",
                "file": "output/drawing_arm.svg",
                "page": "A4",
                "scale_text": "1:1",
                "drawn": 3,
                "skipped": [{"name": "overall_x", "reason": "no free place"}],
            }
        ],
        "checks": [
            {
                "id": "o",
                "name": "Overhangs",
                "part": "arm",
                "status": "info",
                "severity": "info",
                "message": "5 mm²",
            },
            {
                "id": "r",
                "name": "Requirement R1",
                "part": None,
                "status": "fail",
                "severity": "error",
                "message": "0.7",
            },
        ],
        "measures": {"seat_reach": 92.0, "strain_percent": 0.5665},
    }
    text = report.summary_text(rep)
    assert "arm orientation: face:+Y: no overhang beyond 45°; height 20.0 mm" in text
    assert "next best" not in text and "as-modeled" not in text
    assert "✖ R1 violated: Holds 2 kg — 0.7 > 0.5" in text
    assert "? R2: (no evidence written)" in text
    assert "proposed (owner to confirm): R2" in text
    assert "arm_bending 0.70 ✖, pull 0.10" in text
    assert "skipped overall_x: no free place" in text
    assert "ℹ Overhangs (arm): 5 mm²" in text
    assert "⚠ w1" in text
    assert "measures: seat_reach 92, strain_percent 0.5665" in text
    assert "look: output/renders/arm_sheet.png" in text


# --------------------------------------------------------------------------- formatting


UNFORMATTED = '''"""Clip.   Units: mm."""
from build123d import Box


def build(p):
    return {'clip':Box(1,2,3)}
'''


def test_fingerprint_ignores_layout_and_docstring_whitespace():
    a = fmt.fingerprint(UNFORMATTED)
    b = fmt.fingerprint(
        UNFORMATTED.replace("Clip.   Units", "Clip. Units").replace("(1,2,3)", "(1, 2, 3)")
    )
    assert a == b
    assert a != fmt.fingerprint(UNFORMATTED.replace("(1,2,3)", "(1, 2, 4)"))


@pytest.mark.skipif(fmt._ruff() is None, reason="ruff not installed")
def test_changelog_formats_model_and_keeps_the_report_valid(project, capsys):
    project.model_path.write_text(UNFORMATTED + "\n\nunused = [x for x in range(3)]\nimport os\n")
    _fake_report(project)
    before = project.model_path.read_text()
    assert main(["changelog", "cable-clip", "--summary", "First model", "--rounds", "1"]) == 0
    out = capsys.readouterr().out
    after = project.model_path.read_text()
    assert after != before and '{"clip": Box(1, 2, 3)}' in after
    assert ast.dump(ast.parse(after)) != ""  # still valid Python
    data = json.loads(project.report_json.read_text())
    assert data["inputs"]["model_sha256"] == _sha(project.model_path)
    assert "report updated, no rebuild needed" in out
    assert "E402" in out or "F401" in out  # lint findings are listed, not fixed
    assert changelog.report_state(project).problems == []  # still current for the next tools
    assert out.strip().endswith("cable-clip: iter 1 — First model")


def test_changelog_does_not_format_a_stale_report(project):
    project.model_path.write_text(UNFORMATTED)
    _fake_report(project)
    time.sleep(0.01)
    project.model_path.write_text(UNFORMATTED + "\n")
    os.utime(project.model_path, (time.time() + 10, time.time() + 10))
    with pytest.raises(Exception, match="changed after the last build"):
        changelog.add_entry(project, "x", format_code=True)
    assert project.model_path.read_text() == UNFORMATTED + "\n"


# --------------------------------------------------------------------------- API page


def test_model_api_page_names_exist():
    """Every helper docs/model-api.md documents exists with the arguments it lists."""
    import inspect

    from cadlib import drawing, hardware, schema, strength

    text = (ROOT / "docs/model-api.md").read_text()
    modules = {"hardware": hardware, "st": strength, "dwg": drawing}
    for prefix, module in modules.items():
        for name in set(re.findall(rf"`{prefix}\.([A-Za-z_]+)\(", text)):
            assert hasattr(module, name), f"{prefix}.{name}"
    for name in ("clearance_hole", "nut_trap", "insert_pocket", "clearance_diameter", "insert"):
        assert f"`{name}(" in text
        documented = re.search(rf"`{name}\(([^)]*)\)`", text).group(1)
        params = inspect.signature(getattr(hardware, name)).parameters
        for arg in re.findall(r"(?:^|,\s*)([a-z_]+)", documented):
            assert arg in params, f"hardware.{name}: {arg}"
    for case in ("cantilever_bending", "beam_bending", "tension", "bearing_pressure", "pullout"):
        assert f"`{case}`" in text and hasattr(strength, case)
    for check in ("bbox", "dimension", "clearance", "hole", "ref_clearance", "load"):
        assert f"| `{check}` |" in text
    documented_fields = {
        "bbox": schema.BBoxCheck,
        "dimension": schema.DimensionCheck,
        "clearance": schema.ClearanceCheck,
        "hole": schema.HoleCheck,
        "ref_clearance": schema.RefClearanceCheck,
        "load": schema.LoadCheck,
    }
    for check, model in documented_fields.items():
        row = re.search(rf"^\| `{check}` \|(.*)$", text, re.MULTILINE).group(1)
        for field in model.model_fields:
            if field != "type":
                assert f"`{field}" in row, f"{check}.{field} missing from docs/model-api.md"


def test_model_api_tables_match_the_code():
    """The hardware and materials tables in docs/model-api.md are today's values."""
    from cadlib import config, hardware

    text = (ROOT / "docs/model-api.md").read_text()

    def cell(fn, size, a, b):
        try:
            spec = fn(size)
        except hardware.HardwareError:
            return "–"
        return f"{getattr(spec, a):g} × {getattr(spec, b):g}"

    for size in ("M2", "M2.5", "M3", "M4", "M5", "M6", "M8"):
        clearance = " / ".join(
            f"{hardware.clearance_diameter(size, fit):.2f}" for fit in ("close", "normal", "loose")
        )
        row = (
            f"| {size} | {clearance}"
            f" | {cell(hardware.countersunk_head, size, 'diameter', 'height')}"
            f" | {cell(hardware.socket_head, size, 'diameter', 'height')}"
            f" | {cell(hardware.nut, size, 'across_flats', 'thickness')}"
            f" | {cell(hardware.insert, size, 'hole_diameter', 'length')} |"
        )
        assert row in text, f"docs/model-api.md hardware row for {size} should be: {row}"
    for key, m in config.materials().materials.items():
        z = m.tensile_strength_z_mpa.value if m.tensile_strength_z_mpa else "–"
        hdt = m.heat_deflection_c.value if m.heat_deflection_c else "–"
        row = (
            f"| {key} | {m.youngs_modulus_xy_mpa.value:g} | "
            f"{m.tensile_strength_xy_mpa.value:g} / {z:g} | {m.density_g_cm3.value:g} | "
            f"{m.derating_factor.value:g} × {m.cross_layer_factor.value:g} | {hdt:g} | "
            f"{'yes' if m.enclosure_required else 'no'} |"
        )
        assert row in text, f"docs/model-api.md materials row for {key} should be: {row}"
