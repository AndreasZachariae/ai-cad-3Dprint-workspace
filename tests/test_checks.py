"""Requirement checks framework and check summaries (spec §9.2)."""

from __future__ import annotations

import pytest
from build123d import Align, Box, Cylinder, Pos

from cadlib.checks import (
    EvalContext,
    evaluate_requirements,
    find_holes,
    requirement_summary,
    summarize,
)
from cadlib.params import Param, params_dataclass
from cadlib.schema import ProjectFile


@params_dataclass
class P:
    slot_width: float = Param(16.2)
    thickness: float = Param(5.0)


def plate_with_holes():
    plate = Box(80, 50, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    for x, y in ((-32, -17), (32, -17), (-32, 17), (32, 17)):
        plate -= Pos(x, y, 2.5) * Cylinder(2.25, 5)
    plate -= Pos(0, 0, 2.5) * Cylinder(1.5, 5)  # one M3-ish hole in the middle
    return plate


def evaluate(requirements, measures=None, measures_error=None, **parts):
    pf = ProjectFile.model_validate(
        {"name": "t", "slug": "t", "created": "2026-12-18", "requirements": requirements}
    )
    ctx = EvalContext(
        params=P(),
        parts=parts or {"plate": plate_with_holes()},
        measures=measures or {},
        measures_error=measures_error,
    )
    entries, results = evaluate_requirements(pf, ctx)
    return {e["id"]: e for e in entries}, {r.id: r for r in results}


def req(rid, check=None, **extra):
    data = {"id": rid, "text": f"requirement {rid}", **extra}
    if check is not None:
        data["check"] = check
    return data


def test_find_holes_groups_by_axis():
    holes = find_holes(plate_with_holes())
    diameters = sorted(h["diameter_mm"] for h in holes)
    assert diameters == [3.0, 4.5, 4.5, 4.5, 4.5]
    assert all(h["axis"] == [0.0, 0.0, 1.0] for h in holes)


def test_outer_cylinders_are_not_holes():
    assert find_holes(Cylinder(5, 10)) == []


def test_hole_check():
    entries, results = evaluate(
        [
            req("R1", {"type": "hole", "part": "plate", "diameter_mm": 4.5, "count": 4}),
            req("R2", {"type": "hole", "part": "plate", "diameter_mm": 4.5, "count": 3}),
            req("R3", {"type": "hole", "part": "plate", "diameter_mm": 6.0}),
        ]
    )
    assert entries["R1"]["status"] == "met"
    assert "other diameters: 3" in entries["R1"]["evidence"]
    assert entries["R2"]["status"] == "violated" and "expected 3" in entries["R2"]["evidence"]
    assert entries["R3"]["status"] == "violated"
    assert (
        results["requirement:R2"].severity == "error" and results["requirement:R2"].status == "fail"
    )


def test_full_holes_cover_360_degrees():
    assert {h["arc_deg"] for h in find_holes(plate_with_holes())} == {360.0}


def test_hole_cut_open_at_an_edge_is_not_counted():
    """M4 dry run: a trim box cut a screw hole open at the flange edge; it still counted."""
    from cadlib import hardware

    flange = Box(20, 10, 3, align=(Align.MIN, Align.CENTER, Align.MIN))
    flange -= Pos(19, 0, 3) * hardware.clearance_hole("M4", depth=3)  # 0.675 mm inside
    (hole,) = find_holes(flange)
    assert hole["arc_deg"] < 270
    entries, _ = evaluate(
        [
            req("R1", {"type": "hole", "part": "flange", "diameter_mm": 4.65, "count": 1}),
            req(
                "R2",
                {"type": "hole", "part": "flange", "diameter_mm": 4.65, "min_arc_deg": 180},
            ),
        ],
        flange=flange,
    )
    assert entries["R1"]["status"] == "violated"
    assert "not counted: open to an edge" in entries["R1"]["evidence"]
    assert entries["R2"]["status"] == "met"  # a slot or notch can be asked for explicitly


def test_overlapping_holes_do_not_crash():
    """M4 review probe: overlapping holes leave a trimmed cylinder (Face.radius is None)."""
    from build123d import Rot

    from cadlib import hardware

    plate = Box(8, 40, 40, align=(Align.MIN, Align.CENTER, Align.MIN))
    for z in (28, 30):
        plate -= Pos(8, 0, z) * Rot(0, 90, 0) * hardware.clearance_hole("M4", depth=8)
    assert any(f.radius is None for f in plate.faces() if f.geom_type.name == "CYLINDER")
    holes = find_holes(plate)
    assert [h["diameter_mm"] for h in holes] == [4.65, 4.65]
    assert all(h["arc_deg"] < 270 for h in holes)  # together they are a slot, not two holes


def test_bbox_check_part_and_assembly():
    small = Box(10, 10, 10)
    entries, _ = evaluate(
        [
            req("R1", {"type": "bbox", "part": "plate", "max_mm": [80, 50, None]}),
            req("R2", {"type": "bbox", "part": "plate", "max_mm": [79, None, None]}),
            req("R3", {"type": "bbox", "min_mm": [None, None, 20]}),
        ],
        plate=plate_with_holes(),
        cube=Pos(0, 0, 20) * small,
    )
    assert entries["R1"]["status"] == "met"
    assert entries["R2"]["status"] == "violated" and "x 80 > 79" in entries["R2"]["evidence"]
    assert entries["R3"]["status"] == "met"  # assembly is 25 mm tall


def test_dimension_check():
    entries, _ = evaluate(
        [
            req("R1", {"type": "dimension", "value": "param:thickness", "min_mm": 4.0}),
            req(
                "R2",
                {"type": "dimension", "value": "measure:spacing", "target_mm": 64, "tol_mm": 0.05},
            ),
            req("R3", {"type": "dimension", "value": "measure:spacing", "max_mm": 60}),
        ],
        measures={"spacing": 64.02},
    )
    assert entries["R1"]["status"] == "met"
    assert entries["R2"]["status"] == "met"
    assert entries["R3"]["status"] == "violated"


def test_clearance_check_both_forms():
    entries, _ = evaluate(
        [
            req(
                "R1",
                {
                    "type": "clearance",
                    "value": "param:slot_width",
                    "target_mm": 16.0,
                    "clearance_mm": 0.2,
                },
            ),
            req(
                "R2",
                {
                    "type": "clearance",
                    "hole": "measure:inner",
                    "shaft": "measure:lip",
                    "clearance_mm": 0.2,
                    "per_side": True,
                },
            ),
            req(
                "R3",
                {
                    "type": "clearance",
                    "hole": "measure:inner",
                    "shaft": "measure:lip",
                    "clearance_mm": 0.2,
                },
            ),
        ],
        measures={"inner": 56.0, "lip": 55.6},
    )
    assert entries["R1"]["status"] == "met"
    assert entries["R2"]["status"] == "met" and "per side" in entries["R2"]["evidence"]
    assert entries["R3"]["status"] == "violated"  # 0.4 diametral is not 0.2


@pytest.mark.parametrize(
    "check, measures, measures_error, fragment",
    [
        ({"type": "dimension", "value": "param:nope"}, {}, None, "unknown parameter"),
        ({"type": "dimension", "value": "measure:gap"}, {}, None, "measures() returns no 'gap'"),
        (
            {"type": "dimension", "value": "measure:gap"},
            {},
            "ZeroDivisionError",
            "measures() failed",
        ),
        ({"type": "hole", "part": "nope", "diameter_mm": 3}, {}, None, "unknown part"),
        ({"type": "clearance", "clearance_mm": 0.2}, {}, None, "needs value + target_mm"),
        ({"type": "load", "force_N": 20}, {}, None, "no strength calculation"),
    ],
)
def test_unverifiable(check, measures, measures_error, fragment):
    entries, results = evaluate(
        [req("R1", check)], measures=measures, measures_error=measures_error
    )
    assert entries["R1"]["status"] == "unverifiable"
    assert fragment in entries["R1"]["evidence"]
    assert results["requirement:R1"].status == "skip"


def test_requirements_without_checks():
    entries, results = evaluate(
        [
            req("R1"),
            req("R2", status="met", evidence="visible in the iso render"),
            req("R3", status="unverifiable", evidence="needs a test print"),
            req("R4", status="archived"),
            req("R5", source="claude"),
        ]
    )
    assert (
        entries["R1"]["status"] == "unverifiable"
        and "no machine check" in entries["R1"]["evidence"]
    )
    assert (
        entries["R2"]["status"] == "met"
        and entries["R2"]["evidence"] == "visible in the iso render"
    )
    assert entries["R3"]["status"] == "unverifiable"
    assert "R4" not in entries
    assert entries["R5"]["proposed"] is True
    assert results == {}
    summary = requirement_summary(list(entries.values()))
    assert summary["met"] == 1 and summary["unverifiable"] == 3 and summary["proposed"] == 1


def test_summarize():
    checks = [
        {"status": "pass", "severity": "error"},
        {"status": "fail", "severity": "error"},
        {"status": "fail", "severity": "warning"},
        {"status": "info", "severity": "info"},
        {"status": "skip", "severity": "info"},
    ]
    assert summarize(checks) == {"passed": 1, "errors": 1, "warnings": 1, "info": 1, "skipped": 1}
