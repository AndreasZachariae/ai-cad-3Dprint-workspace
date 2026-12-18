"""Mounting plate — flat plate with four screw holes for wall mounting. Units: mm.

Golden example 1 (spec §15): simple, single part. Shows hardware cutters, the
first-layer chamfer from the print rules, and measures() for requirement checks.
"""

from build123d import Align, Axis, Box, Part, Pos, chamfer, fillet

from cadlib import hardware
from cadlib.checks import find_holes
from cadlib.config import print_rules
from cadlib.params import Param, params_dataclass


@params_dataclass
class Params:
    length: float = Param(80.0, min=30.0, max=170.0, step=1.0, unit="mm", doc="Plate length (X)")
    width: float = Param(50.0, min=20.0, max=170.0, step=1.0, unit="mm", doc="Plate width (Y)")
    thickness: float = Param(5.0, min=2.0, max=15.0, step=0.5, unit="mm", doc="Plate thickness")
    corner_radius: float = Param(5.0, min=0.0, max=15.0, step=0.5, unit="mm", doc="Corner radius")
    hole_inset: float = Param(
        8.0, min=5.0, max=30.0, step=0.5, unit="mm", doc="Hole centre to edge"
    )
    screw: str = Param("M4", choices=["M3", "M4", "M5"], doc="Screw size (ISO metric)")


def build(p: Params) -> dict[str, Part]:
    rules = print_rules()
    plate = Box(p.length, p.width, p.thickness, align=(Align.CENTER, Align.CENTER, Align.MIN))
    if p.corner_radius > 0:
        plate = fillet(plate.edges().filter_by(Axis.Z), p.corner_radius)
    # Against elephant's foot: chamfer the edges that touch the bed.
    plate = chamfer(plate.edges().group_by(Axis.Z)[0], rules.first_layer_chamfer_mm)
    dx, dy = p.length / 2 - p.hole_inset, p.width / 2 - p.hole_inset
    for x, y in ((-dx, -dy), (dx, -dy), (-dx, dy), (dx, dy)):
        plate -= Pos(x, y, p.thickness) * hardware.clearance_hole(p.screw, depth=p.thickness)
    return {"plate": plate}


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    """Hole spacing measured on the geometry (not computed from the parameters)."""
    xs = [h["point"][0] for h in find_holes(parts["plate"])]
    ys = [h["point"][1] for h in find_holes(parts["plate"])]
    return {"hole_spacing_x": max(xs) - min(xs), "hole_spacing_y": max(ys) - min(ys)}


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
