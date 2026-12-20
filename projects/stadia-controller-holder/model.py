"""Stadia controller holder — minimal wall holder that shows a Google Stadia controller at an
angle. Two countersunk screws hold it on the wall; the controller is just set onto it. Units: mm.

How it holds: a narrow tongue reaches out between the controller's two grips. The controller's
centre body ("crotch", the bottom edge between the grips) sits on the tongue's seat, a lip at the
front of the seat stops it from sliding off, and the controller's top edge leans back against the
wall plate. The seat is square to the controller's back, so the face is tilted up by
`display_angle` from vertical.

Design coordinates: the wall is the plane x = 0, +X points out of the wall, Z is up, Y runs
horizontally along the wall. The part is symmetric about y = 0; the plate's bottom edge is z = 0.
"""

import math

from build123d import Axis, Box, Part, Polygon, Pos, Rot, extrude, fillet

from cadlib import drawing as dwg
from cadlib import hardware
from cadlib import strength as st
from cadlib.checks import find_holes
from cadlib.params import Param, params_dataclass


@params_dataclass
class Params:
    # --- the controller (measure yours; defaults are estimates for a Stadia controller) ---
    grip_gap: float = Param(
        30.0,
        min=15.0,
        max=60.0,
        step=0.5,
        unit="mm",
        doc="Controller: free gap between the two grips where they meet the centre body",
    )
    crotch_thickness: float = Param(
        32.0,
        min=15.0,
        max=60.0,
        step=0.5,
        unit="mm",
        doc="Controller: thickness (front to back) of the centre body at its bottom edge",
    )
    top_to_crotch: float = Param(
        60.0,
        min=30.0,
        max=100.0,
        step=1.0,
        unit="mm",
        doc="Controller: from its top back edge down its back to the bottom edge between the grips",
    )
    # --- display ---
    display_angle: float = Param(
        30.0,
        min=15.0,
        max=45.0,
        step=1.0,
        unit="deg",
        doc="Controller back tilted from vertical (top towards the wall)",
    )
    # --- holder ---
    grip_clearance: float = Param(
        2.0,
        min=0.5,
        max=6.0,
        step=0.5,
        unit="mm",
        doc="Gap per side between the tongue and each grip",
    )
    seat_clearance: float = Param(
        2.0,
        min=0.5,
        max=6.0,
        step=0.5,
        unit="mm",
        doc="Extra seat depth beyond the controller's thickness",
    )
    tongue_thickness: float = Param(
        7.0, min=4.0, max=15.0, step=0.5, unit="mm", doc="Tongue thickness under the seat"
    )
    lip_height: float = Param(
        8.0, min=3.0, max=20.0, step=0.5, unit="mm", doc="Lip height above the seat"
    )
    lip_thickness: float = Param(4.0, min=2.0, max=10.0, step=0.5, unit="mm", doc="Lip thickness")
    plate_thickness: float = Param(
        6.0, min=4.0, max=12.0, step=0.5, unit="mm", doc="Wall plate thickness (X)"
    )
    plate_above_contact: float = Param(
        12.0,
        min=3.0,
        max=30.0,
        step=1.0,
        unit="mm",
        doc="Plate height above the controller's top contact line",
    )
    screw: str = Param("M4", choices=["M3", "M4", "M5"], doc="Wall screws (4 mm wood screws → M4)")
    screw_spacing: float = Param(
        18.0,
        min=10.0,
        max=40.0,
        step=1.0,
        unit="mm",
        doc="Vertical distance between the two screws (on the centre line)",
    )
    screw_top_margin: float = Param(
        7.0, min=5.0, max=20.0, step=0.5, unit="mm", doc="Upper screw axis below the plate top"
    )
    root_fillet: float = Param(
        4.0, min=0.0, max=8.0, step=0.5, unit="mm", doc="Fillet between the seat and the plate"
    )
    edge_round: float = Param(
        1.5, min=0.0, max=3.0, step=0.5, unit="mm", doc="Round on the lip top and plate top edges"
    )


def _geometry(p: Params) -> dict:
    """Key points of the side profile (XZ), with the plate's bottom edge at z = 0."""
    a = math.radians(p.display_angle)
    c, s_ = math.cos(a), math.sin(a)
    s = (c, s_)  # along the seat, forward and up
    n = (-s_, c)  # normal to the seat, up and back (parallel to the controller's back)

    def add(pt, v, k):
        return (pt[0] + k * v[0], pt[1] + k * v[1])

    t = p.plate_thickness
    contact = (t, 0.0)  # controller's top back edge on the plate (shifted below)
    corner = add(contact, (s_, -c), p.top_to_crotch)  # back of the controller's bottom edge
    seat_len = p.crotch_thickness + p.seat_clearance
    lip_in = add(corner, s, seat_len)  # foot of the lip's inner face
    lip_in_top = add(lip_in, n, p.lip_height)
    lip_out_top = add(lip_in_top, s, p.lip_thickness)
    lip_out_bot = add(lip_out_top, n, -(p.lip_height + p.tongue_thickness))
    seat_wall = add(corner, s, -corner[0] / c)  # seat line meets the wall
    under_wall = add(lip_out_bot, s, -lip_out_bot[0] / c)  # underside meets the wall
    dz = -under_wall[1]
    pts = {
        "contact": contact,
        "corner": corner,
        "lip_in": lip_in,
        "lip_in_top": lip_in_top,
        "lip_out_top": lip_out_top,
        "lip_out_bot": lip_out_bot,
        "seat_wall": seat_wall,
        "under_wall": under_wall,
    }
    pts = {k: (v[0], v[1] + dz) for k, v in pts.items()}
    plate_top = pts["contact"][1] + p.plate_above_contact
    screw_hi = plate_top - p.screw_top_margin
    return {
        **pts,
        "root": add(pts["seat_wall"], s, t / c),  # seat line meets the plate's front face
        "s": s,
        "n": n,
        "seat_len": seat_len,
        "plate_top": plate_top,
        "screw_z": (screw_hi - p.screw_spacing, screw_hi),
        # One width for plate and tongue: it lies flat on its side for printing.
        "width": p.grip_gap - 2 * p.grip_clearance,
    }


def build(p: Params) -> dict[str, Part]:
    g = _geometry(p)
    t = p.plate_thickness

    w = g["width"]
    plate = Pos(t / 2, 0, g["plate_top"] / 2) * Box(t, w, g["plate_top"])

    order = ["seat_wall", "lip_in", "lip_in_top", "lip_out_top", "lip_out_bot", "under_wall"]
    profile = Polygon(*[g[k] for k in order], align=None)  # in XY, read as XZ below
    tongue = Rot(90, 0, 0) * extrude(profile, w / 2, both=True)  # centred on y = 0
    holder = plate + tongue

    def y_edges_at(points):
        return [
            e
            for e in holder.edges().filter_by(Axis.Y)
            if any(math.hypot(e.center().X - x, e.center().Z - z) < 1e-3 for x, z in points)
        ]

    if p.root_fillet > 0:
        holder = fillet(y_edges_at([g["root"]]), p.root_fillet)
    if p.edge_round > 0:
        holder = fillet(
            y_edges_at([g["lip_in_top"], g["lip_out_top"], (t, g["plate_top"])]), p.edge_round
        )

    for z in g["screw_z"]:
        holder -= (
            Pos(t, 0, z)
            * Rot(0, 90, 0)
            * hardware.clearance_hole(p.screw, depth=t, head="countersunk")
        )
    return {"holder": holder}


def _tongue_bbox(p: Params, part: Part):
    """Bounding box of everything in front of the wall plate."""
    slab = Pos(p.plate_thickness + 0.5 + 500, 0, 0) * Box(1000, 1000, 1000)
    return (part & slab).bounding_box()


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    holder = parts["holder"]
    g = _geometry(p)
    box = holder.bounding_box()
    tongue = _tongue_bbox(p, holder)

    # The lip's inner face is parallel to the controller's back: its normal gives the angle.
    lip_face = None
    for face in holder.faces():
        try:
            nrm = face.normal_at(face.center())
        except Exception:  # noqa: BLE001 - non-planar faces without a usable normal
            continue
        if (
            nrm.Z < -1e-6
            and nrm.X < -1e-6
            and abs(nrm.Y) < 1e-6
            and face.center().X > g["corner"][0]
        ):
            if lip_face is None or face.area > lip_face.area:
                lip_face = face
    nrm = lip_face.normal_at(lip_face.center())
    angle = math.degrees(math.atan2(-nrm.Z, -nrm.X))
    # Seat depth: from the controller's back line (through the top contact) to the lip face.
    centre = lip_face.center()
    cx, cz = g["contact"]
    s = g["s"]
    seat_depth = (centre.X - cx) * s[0] + (centre.Z - cz) * s[1]

    wall_holes = [h for h in find_holes(holder) if abs(h["axis"][0]) > 0.99]
    head_r = hardware.countersunk_head(p.screw).diameter / 2
    screw_z = min(h["point"][2] for h in wall_holes)
    return {
        "depth": box.size.X,
        "width": box.size.Y,
        "height": box.size.Z,
        "tongue_width": tongue.size.Y,
        "display_angle": angle,
        "seat_depth": seat_depth,
        "screw_driver_gap": screw_z - head_r - tongue.max.Z,
    }


def analysis(p: Params, parts: dict[str, Part]) -> list:
    """R10: the load acts downward on the seat at the lip (worst lever)."""
    g = _geometry(p)
    t = p.plate_thickness
    lever = g["lip_in"][0]  # horizontal distance of the load from the wall
    s = g["s"]
    z_lo, z_hi = g["screw_z"]
    head = hardware.countersunk_head(p.screw)
    cs_depth = head.diameter / 2 - hardware.clearance_diameter(p.screw) / 2
    return [
        st.cantilever_bending(
            "tongue_bending",
            "holder",
            title="Tongue bending at the wall plate",
            length=lever - t,
            section=st.Rect(b=g["width"], h=p.tongue_thickness),
            stress_axis=(s[0], 0.0, s[1]),
            requirement="R10",
            assumptions=[
                "conservative: section taken square to the tongue (the root section is taller)",
                "load at the lip, the far end of the seat",
            ],
        ),
        st.cantilever_bending(
            "plate_bending",
            "holder",
            title="Wall plate bending between the tongue and the screws",
            length=lever,
            section=st.Rect(b=g["width"], h=t),
            stress_axis="Z",
            requirement="R10",
            deflection=False,
            assumptions=["conservative: the whole moment F·L acts on the plate section"],
        ),
        st.pullout(
            "screw_pull_through",
            "holder",
            what="screw head",
            title="Upper wall screw head pulled through the plate",
            diameter=head.diameter,
            length=t - cs_depth,
            stress_axis="X",
            requirement="R10",
            force_factor=lever * z_hi / (z_lo**2 + z_hi**2),
            force_note=(
                f"F·{lever:.1f} mm about the bottom edge, shared in proportion to the screw "
                f"heights {z_lo:.1f} / {z_hi:.1f} mm; the upper screw carries the most"
            ),
            assumptions=[
                "the holder tips about the bottom edge of the plate",
                "plastic below the countersink shears on a cylinder of the head diameter",
            ],
        ),
    ]


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    """Screw pattern, width and plate; `param` names the parameter that sets each line
    (drawing labels and the web viewer, D-052). Tongue, seat and lip are tilted by
    display_angle, so they have no X/Y/Z dimension."""
    holder = parts["holder"]
    g = _geometry(p)
    t = p.plate_thickness
    w = g["width"]
    z_lo, z_hi = g["screw_z"]
    xl, zl = g["lip_in"]
    return [
        *dwg.holes("holder", holder, param="screw"),
        dwg.Linear(
            "holder",
            (t, 0, z_lo),
            (t, 0, z_hi),
            axis="Z",
            view="right",
            name="screw_spacing",
            requirement="R1",
            param="screw_spacing",
        ),
        dwg.Linear(
            "holder",
            (t, 0, 0),
            (t, 0, z_lo),
            axis="Z",
            view="right",
            name="screw_height",
        ),
        dwg.Linear(
            "holder",
            (xl, -w / 2, zl),
            (xl, w / 2, zl),
            axis="Y",
            view="top",
            name="width",
            requirement="R6",
            param="grip_gap",
        ),
        dwg.Linear(
            "holder",
            (0, -w / 2, g["plate_top"]),
            (t, -w / 2, g["plate_top"]),
            axis="X",
            view="top",
            name="plate_thickness",
            requirement="R10",
            param="plate_thickness",
        ),
        dwg.Linear(
            "holder",
            (t, 0, z_hi),
            (t, 0, g["plate_top"]),
            axis="Z",
            view="right",
            name="screw_top_margin",
            param="screw_top_margin",
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
