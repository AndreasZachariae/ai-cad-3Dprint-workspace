"""Wall hook — hook for a bag of up to 3 kg, two screws into the wall. Units: mm.

Design coordinates: the wall is the plane x = 0, the arm points along +X from the bottom of
the back plate, Z is up, the hook is centred on y = 0. The strap rests on the arm's top face
(z = arm_thickness) between the plate and the lip at the tip. A 45° gusset in the corner
above the arm stiffens the root; the strap sits well beyond it. Two wall screws, one above
the other, go through the plate above the gusset.
"""

from build123d import Align, Box, Cylinder, Part, Polygon, Pos, Rot, extrude

from cadlib import drawing as dwg
from cadlib import hardware
from cadlib import strength as st
from cadlib.params import Param, params_dataclass


@params_dataclass
class Params:
    reach: float = Param(
        92.0, min=60.0, max=150.0, step=1.0, unit="mm", doc="Wall to the lip's inner face (X)"
    )
    width: float = Param(40.0, min=20.0, max=60.0, step=1.0, unit="mm", doc="Hook width (Y)")
    arm_thickness: float = Param(7.0, min=4.0, max=16.0, step=0.5, unit="mm", doc="Arm (Z)")
    plate_thickness: float = Param(8.0, min=3.0, max=12.0, step=0.5, unit="mm", doc="Plate (X)")
    plate_height: float = Param(
        70.0, min=40.0, max=120.0, step=1.0, unit="mm", doc="Back plate height from the bottom"
    )
    gusset: float = Param(
        15.0, min=0.0, max=40.0, step=1.0, unit="mm", doc="45° gusset leg above the arm root"
    )
    lip_height: float = Param(
        15.0, min=6.0, max=40.0, step=1.0, unit="mm", doc="Lip top above the arm's top face"
    )
    lip_thickness: float = Param(6.0, min=3.0, max=12.0, step=0.5, unit="mm", doc="Lip (X)")
    screw: str = Param("M4", choices=["M3", "M4", "M5"], doc="Wall screws (clearance holes)")
    head_diameter: float = Param(
        8.0, min=5.0, max=12.0, step=0.5, unit="mm", doc="Screw head (pan head M4, ISO 7045: 8)"
    )
    top_margin: float = Param(
        10.0, min=6.0, max=30.0, step=1.0, unit="mm", doc="Upper screw axis below the plate top"
    )


def _levels(p: Params) -> dict[str, float]:
    arm_top = p.arm_thickness
    lower = arm_top + p.gusset + p.head_diameter / 2 + 2.0  # head clear of the gusset
    return {
        "arm_top": arm_top,
        "lower_screw": lower,
        "upper_screw": p.plate_height - p.top_margin,
        "lip_top": arm_top + p.lip_height,
    }


def build(p: Params) -> dict[str, Part]:
    z = _levels(p)
    t, w = p.plate_thickness, p.width
    base = (Align.MIN, Align.CENTER, Align.MIN)
    plate = Box(t, w, p.plate_height, align=base)
    arm = Box(p.reach, w, p.arm_thickness, align=base)
    # Lip: a wall at the tip with a round top (half cylinder, axis Y).
    r = p.lip_thickness / 2
    lip = Pos(p.reach, 0, 0) * Box(p.lip_thickness, w, z["lip_top"] - r, align=base)
    lip += Pos(p.reach + r, 0, z["lip_top"] - r) * Rot(90, 0, 0) * Cylinder(r, w)
    hook = plate + arm + lip
    if p.gusset > 0:
        g, a = p.gusset, z["arm_top"]
        profile = Polygon((t, a), (t + g, a), (t, a + g), align=None)
        hook += Pos(0, w / 2, 0) * Rot(90, 0, 0) * extrude(profile, w)
    for zs in (z["lower_screw"], z["upper_screw"]):
        hook -= Pos(t, 0, zs) * Rot(0, 90, 0) * hardware.clearance_hole(p.screw, depth=t)
    return {"hook": hook}


def _slab_x(part: Part, z: float) -> list[tuple[float, float]]:
    """X ranges of material in a thin horizontal slab at height z (through y = 0)."""
    slab = part & Pos(0, 0, z) * Box(1e3, 0.2, 0.02)
    return sorted((s.bounding_box().min.X, s.bounding_box().max.X) for s in slab.solids())


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    hook = parts["hook"]
    box = hook.bounding_box()
    arm_slab = hook & Pos(box.max.X / 2, 0, 0) * Box(0.2, 0.2, 1e3)
    arm_top = arm_slab.bounding_box().max.Z
    ranges = _slab_x(hook, arm_top + 1.0)  # plate (+ gusset) and lip just above the seat
    lip_x = ranges[-1][0]
    lip_slab = hook & Pos(lip_x + p.lip_thickness / 2, 0, 0) * Box(0.2, 0.2, 1e3)
    return {
        "seat_reach": lip_x,
        "lip_height": lip_slab.bounding_box().max.Z - arm_top,
        "width": box.size.Y,
    }


def analysis(p: Params, parts: dict[str, Part]) -> list:
    """R1: the strap pulls down at the lip (worst case: the strap slid to the tip)."""
    z = _levels(p)
    lever = p.reach  # from the wall
    head = p.head_diameter
    z1, z2 = z["lower_screw"], z["upper_screw"]
    return [
        st.cantilever_bending(
            "arm_bending",
            "hook",
            title="Arm bending where the gusset ends",
            length=p.reach - p.plate_thickness - p.gusset,
            section=st.Rect(b=p.width, h=p.arm_thickness),
            stress_axis="X",
            requirement="R1",
            assumptions=["the load acts at the lip's inner face (strap slid to the tip)"],
        ),
        st.cantilever_bending(
            "plate_bending",
            "hook",
            title="Back plate bending above the arm",
            length=lever,
            section=st.Rect(b=p.width, h=p.plate_thickness),
            stress_axis="Z",
            requirement="R1",
            deflection=False,
            assumptions=[
                "conservative: the whole moment F·L acts on the plate section "
                "(the wall contact below is ignored)"
            ],
        ),
        st.pullout(
            "screw_pull_through",
            "hook",
            what="screw head",
            title="Upper wall screw head pulled through the plate",
            diameter=head,
            length=p.plate_thickness,
            stress_axis="X",
            requirement="R1",
            force_factor=lever * z2 / (z1**2 + z2**2),
            force_note=(
                f"hook tips about the plate's bottom edge; screws at {z1:g} and {z2:g} mm "
                "share the moment in proportion to their height: F·L·z2 / (z1² + z2²)"
            ),
            assumptions=[f"pan head ≥ Ø{head:g} mm or a washer"],
        ),
    ]


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    """Requirement dimensions (R1-R4) and one line per length parameter; `param` names the
    parameter that sets each line (drawing labels and the web viewer, D-052). The screw
    heights depend on several parameters and stay unnamed."""
    z = _levels(p)
    y = -p.width / 2
    t = p.plate_thickness
    x_lip = p.reach + p.lip_thickness
    return [
        *dwg.holes("hook", parts["hook"], param="screw"),
        dwg.Linear(
            "hook",
            (0, y, z["arm_top"]),
            (p.reach, y, z["arm_top"]),
            axis="X",
            view="front",
            name="seat_reach",
            requirement="R3",
            param="reach",
        ),
        dwg.Linear(
            "hook",
            (p.reach + p.lip_thickness, y, z["arm_top"]),
            (p.reach + p.lip_thickness, y, z["lip_top"]),
            axis="Z",
            view="front",
            name="lip_height",
            requirement="R4",
            param="lip_height",
        ),
        dwg.Linear(
            "hook",
            (p.reach, y, 0),
            (p.reach, y, z["arm_top"]),
            axis="Z",
            view="front",
            name="arm_thickness",
            requirement="R1",
            param="arm_thickness",
        ),
        dwg.Linear(
            "hook",
            (t, 0, 0),
            (t, 0, z["lower_screw"]),
            axis="Z",
            view="right",
            name="lower_screw",
            requirement="R2",
        ),
        dwg.Linear(
            "hook",
            (t, 0, z["lower_screw"]),
            (t, 0, z["upper_screw"]),
            axis="Z",
            view="right",
            name="screw_spacing",
            requirement="R2",
        ),
        dwg.Linear(
            "hook",
            (t, 0, z["upper_screw"]),
            (t, 0, p.plate_height),
            axis="Z",
            view="right",
            param="top_margin",
        ),
        dwg.Linear("hook", (0, y, 0), (0, -y, 0), axis="Y", param="width"),
        dwg.Linear("hook", (0, y, 0), (0, y, p.plate_height), axis="Z", param="plate_height"),
        dwg.Linear(
            "hook",
            (0, y, p.plate_height),
            (t, y, p.plate_height),
            axis="X",
            view="top",
            param="plate_thickness",
        ),
        dwg.Linear(
            "hook",
            (p.reach, y, z["lip_top"]),
            (x_lip, y, z["lip_top"]),
            axis="X",
            view="top",
            param="lip_thickness",
        ),
        *(
            [
                dwg.Linear(
                    "hook",
                    (t, y, z["arm_top"]),
                    (t, y, z["arm_top"] + p.gusset),
                    axis="Z",
                    param="gusset",
                )
            ]
            if p.gusset > 0
            else []
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
