"""cadlib.hardware: data from bd_warehouse + print rules, cutters (spec §14.3)."""

from __future__ import annotations

import pytest

from cadlib import config, hardware


def test_clearance_holes_iso273_plus_compensation():
    comp = config.print_rules().hole_compensation_mm
    assert hardware.clearance_diameter("M3", compensate=False) == 3.4
    assert hardware.clearance_diameter("M4", "close", compensate=False) == 4.3
    assert hardware.clearance_diameter("M5", "loose", compensate=False) == 5.8
    assert hardware.clearance_diameter("M3") == pytest.approx(3.4 + comp)


def test_nut_and_head_data():
    assert hardware.nut("M3") == hardware.NutSpec("M3", 5.5, 2.4)
    assert hardware.nut("M5").across_flats == 8.0
    assert hardware.socket_head("M4").diameter == 7.22
    assert hardware.countersunk_head("M3").diameter == 6.0


# Ruthex table (D3 hole, L length, W min wall), read 2026-12-18 (decisions D-022).
RUTHEX = {
    "M2": (3.2, 4.0, 1.3),
    "M2.5": (4.0, 5.7, 1.6),
    "M3": (4.0, 5.7, 1.6),
    "M4": (5.6, 8.1, 2.1),
    "M5": (6.4, 9.5, 2.6),
}


@pytest.mark.parametrize("size", RUTHEX)
def test_ruthex_inserts(size):
    spec = hardware.insert(size, "standard", "ruthex")
    assert (spec.hole_diameter, spec.length, spec.min_wall) == RUTHEX[size]


def test_insert_variants():
    assert hardware.insert("M3", "short", "ruthex").length == 4.0
    assert hardware.insert("M3", "short", "CNCKitchen").length == 3.0
    assert hardware.insert("M3", "standard", "CNCKitchen").hole_diameter == 4.0


def test_unknown_size():
    with pytest.raises(hardware.HardwareError):
        hardware.clearance_diameter("M0.5")
    with pytest.raises(hardware.HardwareError):
        hardware.nut("M42")


@pytest.mark.parametrize(
    "cutter, size_xy, depth",
    [
        (lambda: hardware.clearance_hole("M3", depth=5), 3.55, 5.0),
        (lambda: hardware.clearance_hole("M3", depth=5, head="socket"), 5.68 + 0.7, 5.0),
        (lambda: hardware.clearance_hole("M3", depth=5, head="countersunk"), 6.7, 5.0),
        (lambda: hardware.insert_pocket("M3"), 4.0, 5.7 + 1.0),
    ],
)
def test_cutters(cutter, size_xy, depth):
    shape = cutter()
    bb = shape.bounding_box()
    assert shape.is_valid and len(shape.solids()) == 1
    assert bb.size.X == pytest.approx(size_xy, abs=1e-6)
    assert bb.min.Z == pytest.approx(-depth) and bb.max.Z == pytest.approx(0.5)


def test_nut_trap_fits_the_nut():
    trap = hardware.nut_trap("M3")
    bb = trap.bounding_box()
    gap = config.print_rules().clearance_mm.sliding
    assert min(bb.size.X, bb.size.Y) == pytest.approx(5.5 + 2 * gap, abs=1e-6)
    assert bb.min.Z == pytest.approx(-(2.4 + gap))
