"""Adapter from STEP — turns a vendor's flange (reference STEP) into a socket for a 16 mm tube.
Units: mm.

Golden example 4 (spec §15): the part is the imported reference geometry, modified with
booleans. `input/refs/flange.step` is the base: its Ø22 bore is filled and a sleeve with
a sliding-fit bore for the tube is added on top; the four mounting holes stay as they
are. `input/refs/tube.step` (the tube in its assembled position) is shown ghosted and
checked for collisions. Both files come from `tests/fixtures/make_adapter_refs.py`.
"""

from build123d import Align, Cylinder, Part, Pos, Rot

from cadlib import drawing as dwg
from cadlib import hardware
from cadlib.checks import find_holes
from cadlib.config import print_rules
from cadlib.params import Param, params_dataclass
from cadlib.project import load_ref

BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


@params_dataclass
class Params:
    tube_diameter: float = Param(
        16.0, min=6.0, max=20.0, step=0.5, unit="mm", doc="Outer diameter of the tube"
    )
    seat_diameter: float = Param(
        12.0,
        min=4.0,
        max=18.0,
        step=0.5,
        unit="mm",
        doc="Through hole under the tube: the tube sits on its edge",
    )
    sleeve_wall: float = Param(
        5.0, min=2.0, max=10.0, step=0.5, unit="mm", doc="Sleeve wall thickness"
    )
    sleeve_height: float = Param(
        25.0, min=10.0, max=60.0, step=1.0, unit="mm", doc="Sleeve height above the flange"
    )
    set_screw: str = Param("M3", choices=["M3", "M4"], doc="Radial set screw clamping the tube")


def _flange():
    """The vendor's flange from input/refs (exact STEP geometry)."""
    solids = load_ref("flange.step").solids()
    if len(solids) != 1:
        raise ValueError(f"flange.step: expected one solid, found {len(solids)}")
    return solids[0]


def build(p: Params) -> dict[str, Part]:
    flange = _flange()
    box = flange.bounding_box()
    top = box.max.Z
    bore = p.tube_diameter + 2 * print_rules().clearance_mm.sliding
    outer = bore + 2 * p.sleeve_wall

    adapter = flange + Cylinder(11.0, top - box.min.Z, align=BOTTOM).moved(Pos(0, 0, box.min.Z))
    adapter += Pos(0, 0, top) * Cylinder(outer / 2, p.sleeve_height, align=BOTTOM)
    adapter -= Pos(0, 0, top) * Cylinder(bore / 2, p.sleeve_height, align=BOTTOM)
    adapter -= Pos(0, 0, box.min.Z) * Cylinder(p.seat_diameter / 2, top - box.min.Z, align=BOTTOM)
    # Radial set screw halfway up the sleeve, along +X.
    adapter -= (
        Pos(outer / 2, 0, top + p.sleeve_height / 2)
        * Rot(0, 90, 0)
        * (hardware.clearance_hole(p.set_screw, depth=p.sleeve_wall + 1))
    )
    return {"adapter": adapter}


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    """The bore and the tube, both measured on geometry (the tube from its STEP)."""
    adapter = parts["adapter"]
    z_holes = [h for h in find_holes(adapter) if abs(h["axis"][2]) > 0.99]
    tube_box = load_ref("tube.step").bounding_box()
    flange_top = _flange().bounding_box().max.Z
    return {
        "bore_d": max(h["diameter_mm"] for h in z_holes),
        "tube_d": tube_box.size.X,
        "engagement": adapter.bounding_box().max.Z - flange_top,
    }


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    adapter = parts["adapter"]
    box = adapter.bounding_box()
    flange_top = _flange().bounding_box().max.Z
    outer = p.tube_diameter + 2 * print_rules().clearance_mm.sliding + 2 * p.sleeve_wall
    return [
        *dwg.holes("adapter", adapter),
        dwg.Diameter("adapter", (0, 0, box.max.Z), diameter=outer, axis="Z", name="sleeve_d"),
        dwg.Linear(
            "adapter",
            (-outer / 2, 0, flange_top),
            (-outer / 2, 0, box.max.Z),
            axis="Z",
            view="front",
            name="engagement",
            requirement="R4",
            param="sleeve_height",
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
