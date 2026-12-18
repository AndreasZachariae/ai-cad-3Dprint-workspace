"""Metric hardware cutters for FDM parts (spec §8.3, §14.3).

Dimensions come from bd_warehouse's tables (ISO 273 clearance holes, ISO 4032 nuts,
ISO 4762 socket heads, ISO 10642 countersunk heads, heat-set inserts by brand), plus
the FDM allowances in `config/print_rules.yaml`. Nothing is hard-coded here except
coarse pitches and one documented correction.

Every cutter is a solid to subtract, on the +Z axis: it reaches from `overshoot` above
z = 0 down to z = -depth. Place it at the entry face and subtract:

    plate -= Pos(x, y, top_z) * hardware.clearance_hole("M3", depth=6)
    plate -= Pos(x, y, top_z) * hardware.insert_pocket("M3")
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from typing import Literal

from cadlib import config

COARSE_PITCH = {
    "M1.6": "0.35",
    "M2": "0.4",
    "M2.5": "0.45",
    "M3": "0.5",
    "M4": "0.7",
    "M5": "0.8",
    "M6": "1",
    "M8": "1.25",
    "M10": "1.5",
}
Fit = Literal["close", "normal", "loose"]

# bd_warehouse 0.4.0 lists 3.9 mm (the insert's tip diameter) as the ruthex M2.5 hole.
# ruthex's own table (D3) and its drill set give 4.0 mm (decisions D-022).
_INSERT_HOLE_FIXES = {("ruthex", "M2.5-0.45-5.7"): 4.0}


class HardwareError(ValueError):
    pass


@functools.cache
def _table(filename: str) -> dict[str, dict[str, str]]:
    """A bd_warehouse data table, keyed by size.

    Read directly (not with bd_warehouse's reader): its insert table repeats a size key
    once per brand, and a plain dict would keep only the last brand's row. Rows with the
    same key are merged, non-empty values win.
    """
    import csv
    from importlib import resources

    table: dict[str, dict[str, str]] = {}
    with (resources.files("bd_warehouse") / "data" / filename).open(
        encoding="utf-8", newline=""
    ) as fh:
        for row in csv.DictReader(fh):
            row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            size = row.pop("Size")
            merged = table.setdefault(size, {})
            for key, value in row.items():
                if value or key not in merged:
                    merged[key] = value
    return table


def _thread(size: str) -> str:
    if size not in COARSE_PITCH:
        raise HardwareError(f"unsupported size {size!r}; use one of {list(COARSE_PITCH)}")
    return f"{size}-{COARSE_PITCH[size]}"


def _num(row: dict[str, str], key: str, what: str) -> float:
    value = row.get(key, "")
    if not value:
        raise HardwareError(f"no {what} data ({key})")
    return float(value)


# --- dimensions ---------------------------------------------------------------------


def clearance_diameter(size: str, fit: Fit = "normal", compensate: bool = True) -> float:
    """ISO 273 clearance hole, plus the FDM hole compensation (holes print undersized)."""
    row = _table("clearance_hole_sizes.csv").get(size)
    if row is None:
        raise HardwareError(f"no clearance hole data for {size}")
    diameter = _num(row, fit.capitalize(), f"{size} clearance")
    return diameter + (config.print_rules().hole_compensation_mm if compensate else 0.0)


@dataclass(frozen=True)
class NutSpec:
    size: str
    across_flats: float  # s
    thickness: float  # m
    standard: str = "iso4032"


def nut(size: str) -> NutSpec:
    row = _table("hex_nut_parameters.csv").get(_thread(size))
    if row is None:
        raise HardwareError(f"no hex nut data for {size}")
    return NutSpec(size, _num(row, "iso4032:s", "nut"), _num(row, "iso4032:m", "nut"))


@dataclass(frozen=True)
class HeadSpec:
    size: str
    diameter: float  # dk
    height: float  # k
    standard: str


def socket_head(size: str) -> HeadSpec:
    row = _table("socket_head_cap_parameters.csv").get(_thread(size))
    if row is None:
        raise HardwareError(f"no socket head data for {size}")
    return HeadSpec(
        size, _num(row, "iso4762:dk", "head"), _num(row, "iso4762:k", "head"), "iso4762"
    )


def countersunk_head(size: str) -> HeadSpec:
    row = _table("countersunk_head_parameters.csv").get(_thread(size))
    if row is None:
        raise HardwareError(f"no countersunk head data for {size}")
    return HeadSpec(
        size, _num(row, "iso10642:dk", "head"), _num(row, "iso10642:k", "head"), "iso10642"
    )


@dataclass(frozen=True)
class InsertSpec:
    size: str
    brand: str
    key: str  # bd_warehouse row
    hole_diameter: float
    length: float
    outer_diameter: float
    min_wall: float  # material around the insert
    part_number: str


def insert(
    size: str, length: Literal["standard", "short"] | None = None, brand: str | None = None
) -> InsertSpec:
    """Heat-set insert data. `standard` = the longest plain variant, `short` = the shortest."""
    rules = config.print_rules().inserts
    brand = brand or rules.brand
    length = length or rules.length
    prefix = _thread(size) + "-"
    rows = []
    for key, row in _table("heatset_nut_parameters.csv").items():
        tail = key[len(prefix) :]
        if not key.startswith(prefix) or not row.get(f"{brand}:s"):
            continue
        try:
            float(tail)  # skip special variants such as "4.0Voron"
        except ValueError:
            continue
        rows.append((float(row[f"{brand}:m"]), key, row))
    if not rows:
        raise HardwareError(f"no {brand} insert data for {size}")
    rows.sort()
    m, key, row = rows[-1] if length == "standard" else rows[0]
    hole = _INSERT_HOLE_FIXES.get((brand, key), float(row[f"{brand}:dc"]))
    return InsertSpec(
        size,
        brand,
        key,
        hole,
        m,
        float(row[f"{brand}:s"]),
        float(row[f"{brand}:material_thickness"]),
        row.get(f"{brand}:part", ""),
    )


# --- cutters (solids to subtract) ---------------------------------------------------


def _cylinder(diameter: float, depth: float, overshoot: float):
    from build123d import Align, Cylinder, Pos

    return Pos(0, 0, overshoot) * Cylinder(
        diameter / 2, depth + overshoot, align=(Align.CENTER, Align.CENTER, Align.MAX)
    )


def clearance_hole(
    size: str,
    depth: float,
    fit: Fit = "normal",
    head: Literal["socket", "countersunk"] | None = None,
    compensate: bool = True,
    overshoot: float = 0.5,
):
    """Through/blind clearance hole, optionally with a counterbore or a 90° countersink."""
    from build123d import Align, Cone

    hole = _cylinder(clearance_diameter(size, fit, compensate), depth, overshoot)
    gap = config.print_rules().clearance_mm.loose
    if head == "socket":
        spec = socket_head(size)
        hole += _cylinder(spec.diameter + 2 * gap, spec.height + gap, overshoot)
    elif head == "countersunk":
        spec = countersunk_head(size)
        top = spec.diameter / 2 + gap
        bottom = clearance_diameter(size, fit, compensate) / 2
        hole += Cone(bottom, top, top - bottom, align=(Align.CENTER, Align.CENTER, Align.MAX))
        hole += _cylinder(2 * top, 0, overshoot)
    elif head is not None:
        raise HardwareError(f"unknown head {head!r}")
    return hole


def nut_trap(
    size: str,
    depth: float | None = None,
    clearance: float | None = None,
    rotation: float = 0.0,
    overshoot: float = 0.5,
):
    """Hexagonal pocket for an ISO 4032 nut (flats ± clearance), opening at z = 0."""
    from build123d import Pos, RegularPolygon, extrude

    spec = nut(size)
    gap = config.print_rules().clearance_mm.sliding if clearance is None else clearance
    depth = spec.thickness + gap if depth is None else depth
    hexagon = RegularPolygon(spec.across_flats / 2 + gap, 6, major_radius=False, rotation=rotation)
    return Pos(0, 0, overshoot) * extrude(hexagon, amount=-(depth + overshoot))


def insert_pocket(
    size: str,
    length: Literal["standard", "short"] | None = None,
    depth: float | None = None,
    brand: str | None = None,
    overshoot: float = 0.5,
):
    """Blind hole for a heat-set insert: brand hole diameter, insert length + extra depth."""
    spec = insert(size, length, brand)
    depth = spec.length + config.print_rules().inserts.extra_depth_mm if depth is None else depth
    return _cylinder(spec.hole_diameter, depth, overshoot)
