"""Shelf bracket — L-bracket with a gusset that holds a shelf board on a wall. Units: mm.

Golden example 2 (spec §15): a load requirement (20 N at the arm tip, SF 2) whose result
depends on the print orientation. Standing upright (as modelled), the back plate's
bending stress runs across the layers and R2 fails; lying on its side, every bending
stress lies in the layer plane and R2 passes. `cad build` picks the side.

Design coordinates: the wall is the plane x = 0, the arm points along +X, Z is up.
The board rests on the arm; two screws above the arm hold the bracket on the wall, and
one screw from below through the arm fixes the board.
"""

from build123d import Box, Part, Polygon, Pos, Rot, extrude

from cadlib import drawing as dwg
from cadlib import hardware
from cadlib import strength as st
from cadlib.checks import find_holes
from cadlib.params import Param, params_dataclass


@params_dataclass
class Params:
    arm_length: float = Param(
        120.0, min=60.0, max=170.0, step=5.0, unit="mm", doc="Arm length from the wall (X)"
    )
    width: float = Param(36.0, min=24.0, max=60.0, step=1.0, unit="mm", doc="Bracket width (Y)")
    arm_thickness: float = Param(
        6.0, min=3.0, max=12.0, step=0.5, unit="mm", doc="Arm thickness (Z)"
    )
    plate_thickness: float = Param(
        6.0, min=3.0, max=12.0, step=0.5, unit="mm", doc="Wall plate thickness (X)"
    )
    gusset: float = Param(
        40.0,
        min=15.0,
        max=80.0,
        step=1.0,
        unit="mm",
        doc="Gusset leg length (45° gusset under the arm)",
    )
    screw: str = Param("M4", choices=["M3", "M4", "M5"], doc="Wall screws")
    screw_spacing: float = Param(
        18.0,
        min=10.0,
        max=40.0,
        step=1.0,
        unit="mm",
        doc="Distance between the two wall screws (Y)",
    )
    screw_above_arm: float = Param(
        12.0, min=6.0, max=30.0, step=1.0, unit="mm", doc="Wall screw axis above the arm's top face"
    )
    plate_top_margin: float = Param(
        10.0, min=5.0, max=20.0, step=1.0, unit="mm", doc="Plate above the wall screw axis"
    )
    board_screw: str = Param("M3", choices=["M3", "M4"], doc="Screw that fixes the board")
    board_screw_inset: float = Param(
        20.0, min=8.0, max=60.0, step=1.0, unit="mm", doc="Board screw from the arm tip"
    )


def _levels(p: Params) -> dict[str, float]:
    arm_bottom = p.gusset
    arm_top = arm_bottom + p.arm_thickness
    screw_z = arm_top + p.screw_above_arm
    return {
        "arm_bottom": arm_bottom,
        "arm_top": arm_top,
        "screw_z": screw_z,
        "top": screw_z + p.plate_top_margin,
    }


def build(p: Params) -> dict[str, Part]:
    z = _levels(p)
    half = p.width / 2
    plate = Pos(p.plate_thickness / 2, 0, z["top"] / 2) * Box(p.plate_thickness, p.width, z["top"])
    arm = Pos(p.arm_length / 2, 0, z["arm_bottom"] + p.arm_thickness / 2) * Box(
        p.arm_length, p.width, p.arm_thickness
    )
    # 45° gusset in the corner under the arm (profile in XZ, extruded across the width).
    t = p.plate_thickness
    profile = Polygon((t, 0), (t + p.gusset, p.gusset), (t, p.gusset), align=None)
    gusset = Pos(0, half, 0) * Rot(90, 0, 0) * extrude(profile, p.width)
    bracket = plate + arm + gusset

    for y in (-p.screw_spacing / 2, p.screw_spacing / 2):
        bracket -= (
            Pos(t, y, z["screw_z"]) * Rot(0, 90, 0) * hardware.clearance_hole(p.screw, depth=t)
        )
    bracket -= Pos(p.arm_length - p.board_screw_inset, 0, z["arm_top"]) * hardware.clearance_hole(
        p.board_screw, depth=p.arm_thickness
    )
    return {"bracket": bracket}


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    box = parts["bracket"].bounding_box()
    return {"arm_length": box.size.X, "height": box.size.Z}


def analysis(p: Params, parts: dict[str, Part]) -> list:
    """R2: 20 N at the arm tip. Three sections, all linear in F."""
    z = _levels(p)
    head = hardware.socket_head(p.screw)
    return [
        st.cantilever_bending(
            "arm_bending",
            "bracket",
            title="Arm bending where the gusset ends",
            length=p.arm_length - p.plate_thickness - p.gusset,
            section=st.Rect(b=p.width, h=p.arm_thickness),
            stress_axis="X",
            requirement="R2",
            assumptions=["the gusset makes the arm rigid up to its end"],
        ),
        st.cantilever_bending(
            "plate_bending",
            "bracket",
            title="Wall plate bending at the arm",
            length=p.arm_length,
            section=st.Rect(b=p.width, h=p.plate_thickness),
            stress_axis="Z",
            requirement="R2",
            deflection=False,  # L is the lever of the load, not the plate's length
            assumptions=[
                "conservative: the whole moment F·L acts on the plate section above the arm "
                "(the wall contact below the arm is ignored)"
            ],
        ),
        st.pullout(
            "screw_pull_through",
            "bracket",
            what="screw head",
            title="Wall screw head pulled through the plate",
            diameter=head.diameter,
            length=p.plate_thickness,
            stress_axis="X",
            requirement="R2",
            force_factor=p.arm_length / (2 * z["screw_z"]),
            force_note=f"lever L / (2 screws × {z['screw_z']:g} mm to the bottom edge)",
            assumptions=[
                f"cylinder head ≥ Ø{head.diameter:g} mm ({head.standard}) or a washer",
                "the bracket tips about the bottom edge of the plate",
            ],
        ),
    ]


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    bracket = parts["bracket"]
    z = _levels(p)
    wall_holes = sorted(
        (h for h in find_holes(bracket) if abs(h["axis"][0]) > 0.99), key=lambda h: h["point"][1]
    )
    y0, y1 = wall_holes[0]["point"][1], wall_holes[-1]["point"][1]
    t, x_tip = p.plate_thickness, p.arm_length
    return [
        *dwg.holes("bracket", bracket),
        dwg.Linear(
            "bracket",
            (t, y0, z["screw_z"]),
            (t, y1, z["screw_z"]),
            axis="Y",
            view="right",
            name="screw_spacing",
            param="screw_spacing",
            requirement="R3",
        ),
        dwg.Linear(
            "bracket",
            (x_tip, 0, 0),
            (x_tip, 0, z["screw_z"]),
            axis="Z",
            view="right",
            name="screw_height",
        ),
        dwg.Linear(
            "bracket",
            (x_tip, -p.width / 2, z["arm_bottom"]),
            (x_tip, -p.width / 2, z["arm_top"]),
            axis="Z",
            view="front",
            name="arm_thickness",
            param="arm_thickness",
            requirement="R2",
        ),
        dwg.Linear(
            "bracket",
            (0, -p.width / 2, z["top"]),
            (t, -p.width / 2, z["top"]),
            axis="X",
            view="front",
            name="plate_thickness",
            param="plate_thickness",
            requirement="R2",
        ),
        dwg.Linear(
            "bracket",
            (t, -p.width / 2, 0),
            (t + p.gusset, -p.width / 2, 0),
            axis="X",
            view="front",
            name="gusset",
            param="gusset",
        ),
        dwg.Linear(
            "bracket", (0, p.width / 2, 0), (x_tip, p.width / 2, 0), axis="X", param="arm_length"
        ),
        dwg.Linear(
            "bracket", (x_tip, -p.width / 2, 0), (x_tip, p.width / 2, 0), axis="Y", param="width"
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
