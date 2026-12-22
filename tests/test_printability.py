"""Printer selection, orientation, mesh-based checks (spec §8.4, §9.2)."""

from __future__ import annotations

import numpy as np
import pytest
from build123d import Align, Axis, Box, Cylinder, Pos, chamfer

from cadlib import config, printability
from cadlib import mesh as meshlib
from cadlib import orientation as orientlib

BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


# --- printer selection ---------------------------------------------------------------


def test_printer_config_matches_spec():
    cfg = config.printers()
    assert cfg.selection_order == ["a1-mini", "x1c", "h2s"]
    assert cfg.printers["a1-mini"].volume_mm == (180, 180, 180)
    assert cfg.printers["x1c"].volume_mm == (256, 256, 256)
    assert cfg.printers["h2s"].volume_mm == (340, 320, 340)
    assert cfg.margin_mm == 5
    assert "ASA/ABS" not in cfg.printers["a1-mini"].materials


@pytest.mark.parametrize(
    "size, material, expected",
    [
        ((100, 100, 50), "PLA", "a1-mini"),
        ((170, 170, 180), "PLA", "a1-mini"),  # exactly 5 mm margin per side, full height
        ((171, 100, 50), "PLA", "x1c"),  # margin violated on the A1 mini
        ((100, 100, 181), "PETG", "x1c"),  # too tall
        ((250, 100, 50), "PLA", "h2s"),
        ((330, 300, 300), "PETG", "h2s"),
        ((300, 330, 300), "PETG", "h2s"),  # turned 90° on the bed
        ((50, 50, 20), "ASA/ABS", "x1c"),  # enclosure required: never the A1 mini
    ],
)
def test_auto_fallback(size, material, expected):
    choice = printability.select_printer(size, material)
    assert choice.ok and choice.printer == expected


def test_too_large_for_everything():
    choice = printability.select_printer((400, 100, 100), "PLA")
    assert not choice.ok and not choice.fits
    assert "fits no printer" in choice.reason


def test_fixed_printer_with_wrong_material():
    choice = printability.select_printer((50, 50, 20), "ASA/ABS", "a1-mini")
    assert not choice.ok and choice.fits and not choice.supports_material
    assert "does not support ASA/ABS" in choice.reason


def test_fixed_printer_too_small():
    choice = printability.select_printer((200, 50, 20), "PLA", "a1-mini")
    assert not choice.ok and not choice.fits


# --- orientation -----------------------------------------------------------------------


def lid():
    """Plate on top of a lip, as assembled: the plate underside overhangs."""
    plate = Pos(0, 0, 4) * Box(60, 40, 2, align=BOTTOM)
    lip = Box(55, 35, 4, align=BOTTOM) - Box(52, 32, 4, align=BOTTOM)
    return plate + lip


def choose(shape, spec="auto", material="PLA"):
    mesh = meshlib.mesh_shape(shape)
    rank = {p: i for i, p in enumerate(config.printers().selection_order)}
    return orientlib.choose(
        mesh, spec, 45, 0.01, printability.printer_for_size(material, "auto"), rank
    )


def test_auto_flips_lid_lip_up():
    result = choose(lid())
    assert result.name == "face:+Z"
    assert "as-modeled (face:-Z): overhang" in result.rationale
    as_modeled = next(c for c in result.candidates if c.name == "face:-Z")
    assert as_modeled.overhang_mm2 > 500


def test_auto_keeps_as_modeled_for_chamfered_plate():
    plate = chamfer(Box(80, 50, 5, align=BOTTOM).edges().group_by(Axis.Z)[0], 0.4)
    assert choose(plate).name == "face:-Z"


def test_auto_lays_tall_bar_down():
    # Same printer and no overhang either way: the larger bed contact wins.
    result = choose(Box(20, 20, 150, align=BOTTOM))
    assert result.name in ("face:+X", "face:-X", "face:+Y", "face:-Y")
    chosen = next(c for c in result.candidates if c.name == result.name)
    assert chosen.printer == "a1-mini" and chosen.size_mm[2] == pytest.approx(20)


def test_auto_prefers_an_orientation_that_fits():
    # 300 mm long fits only the H2S; it must not pick a candidate that fits nothing.
    result = choose(Box(300, 20, 20, align=BOTTOM))
    chosen = next(c for c in result.candidates if c.name == result.name)
    assert chosen.printer == "h2s"


def test_explicit_orientation():
    result = choose(lid(), "face:+X")
    assert result.name == "face:+X" and result.rotation_deg == (0.0, 90.0, 0.0)
    # Candidates are still scored, so the report can say what auto would pick.
    assert result.rationale.startswith("set in project.yaml")
    assert "auto would pick face:+Z" in result.rationale


@pytest.mark.parametrize("face", ["-Z", "+Z", "+X", "-X", "+Y", "-Y"])
def test_face_down_rotations(face):
    box = Box(10, 20, 30, align=(Align.MIN, Align.MIN, Align.MIN))
    axis = "XYZ".index(face[1])
    sign = 1 if face[0] == "+" else -1
    named = next(f for f in box.faces() if round(tuple(f.normal_at())[axis]) == sign)
    location = orientlib.placement(box, orientlib.rotation_for(f"face:{face}"))
    moved = named.moved(location)
    assert tuple(moved.normal_at()) == pytest.approx((0, 0, -1), abs=1e-9)
    assert moved.center().Z == pytest.approx(0, abs=1e-9)
    bb = box.moved(location).bounding_box()
    assert (bb.min.X + bb.max.X, bb.min.Y + bb.max.Y, bb.min.Z) == pytest.approx(
        (0, 0, 0), abs=1e-9
    )


@pytest.mark.parametrize(
    "normal", [(1, 0, -1), (0, 1, 1), (1, 2, 3), (-3, 1, 0.5), (0, 0, 1), (0, 0, -1), (1, 0, 0)]
)
def test_euler_down_turns_the_normal_down(normal):
    rotation = orientlib.euler_down(normal)
    n = np.asarray(normal, dtype=float) / np.linalg.norm(normal)
    assert orientlib.rotation_matrix(rotation) @ n == pytest.approx((0, 0, -1), abs=1e-4)
    assert orientlib.rotation_for(orientlib.rot_name(rotation)) == pytest.approx(rotation)


def test_support_volume_of_a_table():
    # 40 x 40 x 5 top on a 10 x 10 pillar, 20 mm above the bed:
    # (1600 - 100) mm² of underside x 20 mm = 30000 mm³.
    table = Box(10, 10, 20, align=BOTTOM) + Pos(0, 0, 20) * Box(40, 40, 5, align=BOTTOM)
    mesh = meshlib.mesh_shape(table)
    over = meshlib.overhangs(mesh, 45)
    assert over.area_mm2 == pytest.approx(1500, rel=1e-6)
    assert meshlib.support_volume(mesh, over.triangle_mask) == pytest.approx(30000, rel=1e-3)
    # Sampled estimate for many triangles stays close.
    assert meshlib.support_volume(mesh, over.triangle_mask, max_rays=2) == pytest.approx(30000)


def test_large_inclined_face_is_a_candidate():
    # A wedge: its 30° slope (60 x 46.2 mm) is the largest face and not axis-aligned.
    from build123d import Polygon, Rot, extrude

    wedge = Rot(90, 0, 0) * extrude(Polygon((0, 0), (40, 0), (0, 23.094), align=None), 60)
    names = orientlib.planar_candidates(meshlib.mesh_shape(wedge))
    assert len(names) == 1 and names[0].startswith("rot:[")
    result = choose(wedge)
    slope = next(c for c in result.candidates if c.name == names[0])
    assert slope.bed_contact_mm2 == pytest.approx(60 * 46.188, rel=1e-3)


def l_bracket():
    """Arm along X on the bed, wall plate standing up at x = 0 (stress along Z)."""
    return Box(80, 30, 6, align=(Align.MIN, Align.CENTER, Align.MIN)) + Box(
        6, 30, 60, align=(Align.MIN, Align.CENTER, Align.MIN)
    )


def test_load_direction_flips_the_l_bracket():
    shape = l_bracket()
    # Without loads, the largest bed contact (the arm) wins: the plate stands upright.
    assert choose(shape).name == "face:-Z"

    # Plate bending stress along Z with utilization 0.3 in the layer plane, limit 0.5;
    # across the layers (factor 0.5) it would be 0.6 and fail.
    def loads(rotation):
        cos_z = abs(float((rotation @ np.array([0.0, 0.0, 1.0]))[2]))
        return [("plate", 0.3 / (1 - 0.5 * cos_z**2), 0.5, cos_z)]

    mesh = meshlib.mesh_shape(shape)
    rank = {p: i for i, p in enumerate(config.printers().selection_order)}
    result = orientlib.choose(
        mesh, "auto", 45, 0.01, printability.printer_for_size("PLA", "auto"), rank, loads=loads
    )
    # Any orientation that lays the plate's Z stress into the layer plane will do:
    # face:-X (plate back on the bed, 1800 mm² contact) beats face:±Y (804 mm²).
    assert result.name == "face:-X"
    chosen = next(c for c in result.candidates if c.name == result.name)
    assert chosen.loads[0]["across_layers_cos"] == pytest.approx(0, abs=1e-9)
    as_modeled = result.candidates[0].as_dict()
    assert as_modeled["failing_loads"] == ["plate"]
    assert "fails plate" in result.rationale and "in the layer plane" in result.rationale


# --- mesh based checks -----------------------------------------------------------------


def test_mesh_normals_point_outward():
    part = Box(20, 10, 5) - Cylinder(2, 5)
    mesh = meshlib.mesh_shape(part)
    centroids = mesh.corners.mean(axis=1)
    volume = (np.einsum("ij,ij->i", mesh.normals * mesh.areas[:, None], centroids)).sum() / 3
    assert volume == pytest.approx(part.volume, rel=1e-3)


def test_wall_thickness_finds_thin_wall():
    cup = Box(40, 20, 10, align=BOTTOM) - Pos(0, 0, 2) * Box(
        37, 17, 10, align=BOTTOM
    )  # 1.5 mm walls
    result = meshlib.wall_thickness(meshlib.mesh_shape(cup), threshold=1.2)
    assert result.p05_mm == pytest.approx(1.5, abs=0.05)
    assert result.below_share < 0.005
    result = meshlib.wall_thickness(meshlib.mesh_shape(cup), threshold=1.8)
    assert result.below_share > 0.3


def test_overhangs_ignore_bed_and_allowed_angles():
    mesh = meshlib.mesh_shape(lid())
    result = meshlib.overhangs(mesh, 45)
    plate_underside = 60 * 40 - 55 * 35 + 52 * 32  # outside and inside the lip
    assert result.area_mm2 == pytest.approx(plate_underside, rel=1e-6)
    assert result.bed_area_mm2 == pytest.approx(55 * 35 - 52 * 32, rel=1e-6)
    assert result.max_angle_deg == pytest.approx(90)
    chamfered = chamfer(Box(20, 20, 5, align=BOTTOM).edges().group_by(Axis.Z)[0], 1.0)
    assert meshlib.overhangs(meshlib.mesh_shape(chamfered), 45).area_mm2 == pytest.approx(0)


def test_overhang_check_is_info_unless_the_rules_say_warning():
    """Support is fine by default (D-056): an overhang is reported, not something to fix."""
    assert config.print_rules().overhang_severity == "info"
    over = meshlib.overhangs(meshlib.mesh_shape(lid()), 45)
    check = printability.overhang_check("lid", over, 45)
    assert (check.status, check.severity) == ("info", "info")  # a note, not a warning
    assert "needs support" in check.message
    strict = printability.overhang_check("lid", over, 45, "warning")
    assert (strict.status, strict.severity) == ("fail", "warning")


def test_validity_flags_multiple_solids():
    two = Box(5, 5, 5) + Pos(20, 0, 0) * Box(5, 5, 5)
    result, info = printability.validity("x", two, allow_multiple=False)
    assert result.status == "fail" and "2 separate solids" in result.message
    result, _ = printability.validity("x", two, allow_multiple=True)
    assert result.status == "pass"


def test_small_features_ignore_corner_rounds():
    from build123d import fillet

    pin = Box(20, 20, 3, align=BOTTOM) + Cylinder(0.3, 5, align=BOTTOM)
    thickness = meshlib.wall_thickness(meshlib.mesh_shape(pin), 1.2, samples=200)
    result = printability.small_features_check("p", pin, thickness, 0.8)
    assert result.status == "fail" and "0.6" in result.message
    pocket = Box(20, 20, 5, align=BOTTOM) - Pos(0, 0, 2) * fillet(
        Box(10, 10, 5, align=BOTTOM).edges().filter_by(Axis.Z), 0.2
    )
    thickness = meshlib.wall_thickness(meshlib.mesh_shape(pocket), 1.2, samples=200)
    assert printability.small_features_check("p", pocket, thickness, 0.8).status == "pass"


def test_small_features_on_overlapping_holes():
    """Overlapping holes leave a trimmed cylindrical face whose `Face.radius` is None; the
    check crashed on it ("unsupported operand type(s) for *: 'int' and 'NoneType'")."""
    part = Box(20, 20, 5) - Cylinder(0.3, 10) - Pos(0.3, 0, 0) * Cylinder(0.3, 10)
    thickness = meshlib.wall_thickness(meshlib.mesh_shape(part), 1.2, samples=200)
    result = printability.small_features_check("p", part, thickness, 0.8)
    assert result.details["small_cylinder_diameters_mm"] == [0.6]


def test_first_layer_chamfer_info():
    plain = Box(20, 20, 5, align=BOTTOM) - Cylinder(2, 5, align=BOTTOM)
    result = printability.first_layer_check("p", plain, 0.01, 0.4)
    assert result.details["outline_edges"] == 4 and result.details["outline_chamfered"] == 0
    assert result.details["opening_edges"] >= 1
    chamfered = chamfer(Box(20, 20, 5, align=BOTTOM).edges().group_by(Axis.Z)[0], 0.4)
    result = printability.first_layer_check("p", chamfered, 0.01, 0.4)
    assert result.message.startswith("bed outline chamfered")
