"""Technical drawings (spec §9.3): layout, critical dimensions, overlap avoidance."""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest
from build123d import Align, Axis, Box, Cylinder, Pos, Rot, fillet

from cadlib import drawing as dwg

BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)
INFO = dwg.TitleInfo("Test", "test", "body", "PLA", "a1-mini", "abc1234", "2026-12-18")


def plate_with_holes():
    plate = Box(80, 50, 5, align=BOTTOM)
    for x, y in itertools.product((-30, 30), (-15, 15)):
        plate -= Pos(x, y, 0) * Cylinder(2.25, 5, align=BOTTOM)
    return plate


def draw(shape, items, tmp_path: Path, png: bool = False):
    return dwg.make_drawing(
        shape, "body", items, INFO, tmp_path / "d.svg", png_path=tmp_path / "d.png" if png else None
    )


def test_drawing_with_critical_dims(tmp_path: Path):
    plate = plate_with_holes()
    items = [
        *dwg.holes("body", plate),
        dwg.Linear("body", (-30, -15, 5), (30, -15, 5), name="spacing", requirement="R2"),
    ]
    result = draw(plate, items, tmp_path, png=True)
    assert (tmp_path / "d.svg").stat().st_size > 10_000
    assert (tmp_path / "d.png").read_bytes()[:4] == b"\x89PNG"
    assert result.page == "A4" and result.scale == 1.0
    by_name = {d.name: d for d in result.dims}
    assert by_name["hole_d4_5"].label == "4× Ø4.5" and by_name["hole_d4_5"].view == "top"
    spacing = by_name["spacing"]
    assert (spacing.status, spacing.label, spacing.view) == ("drawn", "60", "top")
    assert spacing.requirement == "R2"
    assert {"overall_x", "overall_y", "overall_z"} <= set(by_name)
    assert all(d.status == "drawn" for d in result.dims)
    # A4 landscape (ExportSVG adds half the widest stroke around the page).
    header = (tmp_path / "d.svg").read_text().split("\n")[1]
    width = float(re.search(r'width="([0-9.]+)mm"', header).group(1))
    height = float(re.search(r'height="([0-9.]+)mm"', header).group(1))
    assert (width, height) == pytest.approx((297, 210), abs=0.6)


def test_dims_that_cannot_be_drawn_are_skipped(tmp_path: Path):
    plate = plate_with_holes()
    items = [
        dwg.Linear("body", (0, 0, 0), (10, 10, 0), name="diagonal"),
        dwg.Linear("body", (0, 0, 0), (0, 0, 5), axis="Z", view="top", name="depth"),
        dwg.Diameter("body", (0, 0, 2), diameter=4, axis=(1, 1, 0), name="tilted"),
        dwg.Linear("other", (0, 0, 0), (10, 0, 0), name="other_part"),
    ]
    result = draw(plate, items, tmp_path)
    by_name = {d.name: d for d in result.dims}
    assert "not parallel" in by_name["diagonal"].reason
    assert "viewing direction" in by_name["depth"].reason
    assert "standard view" in by_name["tilted"].reason
    assert "other_part" not in by_name  # items of other parts are not drawn here
    assert {d.name for d in result.dims if d.status == "skipped"} == {"diagonal", "depth", "tilted"}


def test_crowded_dims_are_skipped_not_overlapped(tmp_path: Path):
    plate = plate_with_holes()
    items = [
        dwg.Linear("body", (-40, -25, 5), (x, -25, 5), name=f"d{x}") for x in range(-30, 40, 3)
    ]
    result = draw(plate, items, tmp_path)
    drawn = [d for d in result.dims if d.status == "drawn"]
    skipped = [d for d in result.dims if d.status == "skipped"]
    assert drawn and skipped
    assert all("no free place" in d.reason for d in skipped)
    labels = result.sheet.labels
    for a, b in itertools.combinations(labels, 2):
        assert not dwg._overlap(a, b), (a, b)
    for label in labels:
        assert not dwg._overlap(label, result.sheet.layout.title_rect)


@pytest.mark.parametrize(
    "size, page, scale",
    [((10, 8, 4), "A4", 5.0), ((80, 50, 5), "A4", 1.0), ((300, 120, 60), "A3", 0.5)],
)
def test_page_and_scale(tmp_path: Path, size, page, scale):
    result = draw(Box(*size, align=BOTTOM), [], tmp_path)
    assert (result.page, result.scale) == (page, scale)
    sheet = result.sheet
    for v in sheet.views.values():
        assert dwg._inside(v.rect, sheet.layout.frame)
        assert not dwg._overlap(v.rect, sheet.layout.title_rect)
    for a, b in itertools.combinations(sheet.views.values(), 2):
        assert not dwg._overlap(a.rect, b.rect), (a.name, b.name)


def test_first_angle_layout(tmp_path: Path):
    result = draw(Box(60, 40, 20, align=BOTTOM), [], tmp_path)
    v = result.sheet.views
    front, top, right = v["front"].rect, v["top"].rect, v["right"].rect
    assert top[3] < front[1]  # top view below the front view
    assert right[2] < front[0]  # view from the right on the left of the front view
    assert (top[0] + top[2]) / 2 == pytest.approx((front[0] + front[2]) / 2)
    assert (right[1] + right[3]) / 2 == pytest.approx((front[1] + front[3]) / 2)


def test_holes_ignore_corner_rounds():
    body = Box(60, 40, 20, align=BOTTOM) - Pos(0, 0, 5) * fillet(
        Box(40, 20, 15, align=BOTTOM).edges().filter_by(Axis.Z), 4
    )
    body -= Pos(25, 0, 0) * Cylinder(1.5, 5, align=BOTTOM)
    body -= Pos(0, 0, 10) * Rot(0, 90, 0) * Cylinder(2, 80)
    callouts = dwg.holes("body", body)
    assert sorted(c.name for c in callouts) == ["hole_d3", "hole_d4"]


def test_linear_measures_along_the_axis():
    item = dwg.Linear("body", (0, 0, 0), (10, 3, 0), axis="X")
    _, _, _, axis, value = dwg._linear_record(item, 0)
    assert (axis, value) == ("X", 10.0)


# --- parameter names (D-052) ---------------------------------------------------------------


def test_param_label():
    assert dwg.param_label(None, "30", 30.0, None) == "30"
    assert dwg.param_label("width", "30", 30.0, 30.0) == "width = 30"
    # The parameter only drives this dimension (gap + clearance): measured value first.
    assert dwg.param_label("gap", "34", 34.0, 30.0) == "34 (gap)"
    assert dwg.param_label("screw", "Ø4.65", 4.65, None) == "Ø4.65 (screw)"


def test_drawing_labels_dims_with_their_parameter(tmp_path: Path):
    plate = plate_with_holes()
    items = [
        *dwg.holes("body", plate, param="screw"),
        dwg.Linear("body", (-40, -25, 0), (40, -25, 0), axis="X", param="length", param_value=80.0),
    ]
    result = draw(plate, items, tmp_path)
    by_name = {d.name: d for d in result.dims}
    assert by_name["hole_d4_5"].label == "4× Ø4.5 (screw)"
    length = next(d for d in result.dims if d.param == "length")
    assert (length.status, length.label) == ("drawn", "length = 80")
    # The overall X dimension is the same line: drawn once, with the name.
    assert "overall_x" not in by_name and {"overall_y", "overall_z"} <= set(by_name)


def test_long_param_label_falls_back_to_the_value(tmp_path: Path, monkeypatch):
    plate = plate_with_holes()
    item = dwg.Linear("body", (-30, -15, 5), (30, -15, 5), name="spacing", param="hole_spacing")
    real = dwg.place_linear

    def no_room_for_names(sheet, it, centre, index):
        if it.param:  # pretend the long label never fits
            return dwg.DimRecord(it.name, "linear", it.part, "x", None, "skipped", "no free place")
        return real(sheet, it, centre, index)

    monkeypatch.setattr(dwg, "place_linear", no_room_for_names)
    (record,) = [d for d in draw(plate, [item], tmp_path).dims if d.name == "spacing"]
    assert (record.status, record.label, record.param) == ("drawn", "60", "hole_spacing")
    assert "value only" in record.reason


def test_scene_dims_lie_beside_the_part():
    plate = plate_with_holes()  # 80 × 50 × 5, z 0..5
    items = [
        dwg.Linear("body", (-30, -15, 5), (30, -15, 5), axis="X", param="spacing"),
        dwg.Linear("body", (40, -25, 0), (40, -25, 5), axis="Z", param="thickness", param_value=5),
        *dwg.holes("body", plate, param="screw"),
        dwg.Linear("body", (0, 0, 0), (10, 10, 0), name="diagonal"),  # unresolvable: left out
    ]
    dims = {d["name"]: d for d in dwg.scene_dims(items, {"body": plate})}
    assert set(dims) == {"dim_0", "dim_1", "hole_d4_5"}
    spacing = dims["dim_0"]
    # Out of the plate's wide side (Y), in its top plane: not up along the thin Z.
    assert spacing["a"][2] == pytest.approx(5) and spacing["a"][1] < -25
    assert spacing["b"][0] - spacing["a"][0] == pytest.approx(60)
    assert spacing["text"] == "60 (spacing)" and spacing["param"] == "spacing"
    thickness = dims["dim_1"]
    assert thickness["text"] == "thickness = 5"
    assert thickness["b"][2] - thickness["a"][2] == pytest.approx(5)
    holes = dims["hole_d4_5"]
    assert holes["kind"] == "diameter" and len(holes["centers"]) == 4
    assert holes["diameter"] == pytest.approx(4.5) and holes["text"] == "4× Ø4.5 (screw)"
