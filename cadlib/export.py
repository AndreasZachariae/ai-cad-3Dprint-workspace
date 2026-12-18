"""STEP and STL export (spec §8.4, §9.1 step 5).

STEP per part and the assembly: design orientation (as assembled).
STL per part: print orientation, on z = 0, centred on the XY origin.
The STEP header timestamp is fixed, so identical inputs give identical files.
"""

from __future__ import annotations

import copy
import math
from pathlib import Path

from cadlib import config

STEP_TIMESTAMP = "2000-01-01T00:00:00"


def step(shape, path: Path, label: str) -> Path:
    from build123d import export_step

    shape = copy.copy(shape)
    shape.label = label
    if not export_step(shape, path, timestamp=STEP_TIMESTAMP):
        raise RuntimeError(f"STEP export failed: {path}")
    return path


def assembly_step(parts: dict[str, object], path: Path, label: str = "assembly") -> Path:
    from build123d import Compound, export_step

    children = []
    for name, shape in parts.items():
        child = copy.copy(shape)
        child.label = name
        children.append(child)
    assembly = Compound(label=label, children=children)
    if not export_step(assembly, path, timestamp=STEP_TIMESTAMP):
        raise RuntimeError(f"STEP export failed: {path}")
    return path


def stl(placed_shape, path: Path) -> Path:
    """Binary STL of a part already moved into print orientation."""
    from build123d import export_stl

    rules = config.print_rules().export
    ok = export_stl(
        placed_shape,
        path,
        tolerance=rules.stl_tolerance_mm,
        angular_tolerance=math.radians(rules.stl_angular_tolerance_deg),
    )
    if not ok:
        raise RuntimeError(f"STL export failed: {path}")
    return path
