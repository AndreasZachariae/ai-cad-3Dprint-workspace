"""Cable clip — screw-mounted clip that holds one 6 mm round cable against a wall. Units: mm.

Design coordinates: the wall is the plane z = 0 and the clip sits on it (z ≥ 0). The cable
runs along Y and lies on the wall at x = 0. The arch spans the cable; a short tab is on the
−X side, and the flange with the single screw is on the +X side.

The channel is a sliding fit across the cable (R1) and 0.2 mm lower than the cable, so the
arch presses the cable lightly against the wall (R3).
"""

from build123d import Align, Box, Cylinder, Part, Pos, Rot

from cadlib import drawing as dwg
from cadlib import hardware
from cadlib.checks import find_holes
from cadlib.config import print_rules
from cadlib.params import Param, params_dataclass


@params_dataclass
class Params:
    cable_diameter: float = Param(
        6.0, min=3.0, max=12.0, step=0.1, unit="mm", doc="Cable outer diameter"
    )
    grip: float = Param(
        0.2,
        min=0.0,
        max=0.6,
        step=0.05,
        unit="mm",
        doc="Channel height below the cable diameter (presses the cable to the wall)",
    )
    clip_width: float = Param(
        10.0, min=6.0, max=25.0, step=1.0, unit="mm", doc="Along the cable (Y)"
    )
    arch_wall: float = Param(2.0, min=1.2, max=4.0, step=0.1, unit="mm", doc="Arch wall thickness")
    flange_thickness: float = Param(
        3.0, min=2.0, max=6.0, step=0.2, unit="mm", doc="Flange thickness on the wall (Z)"
    )
    tab_length: float = Param(
        4.0, min=0.0, max=15.0, step=0.5, unit="mm", doc="Tab on the side without screw (−X)"
    )
    screw: str = Param("M4", choices=["M3", "M4", "M5"], doc="Wall screw (clearance hole)")
    head_diameter: float = Param(
        8.0, min=5.0, max=12.0, step=0.5, unit="mm", doc="Screw head (pan head M4, ISO 7045: 8)"
    )
    head_gap: float = Param(
        1.5, min=0.5, max=5.0, step=0.5, unit="mm", doc="Gap from the screw head to the arch"
    )
    edge_margin: float = Param(
        2.5, min=1.5, max=6.0, step=0.5, unit="mm", doc="Flange beyond the screw head (+X)"
    )


def _geometry(p: Params) -> dict[str, float]:
    channel_w = p.cable_diameter + 2 * print_rules().clearance_mm.sliding
    channel_h = p.cable_diameter - p.grip
    r_in = channel_w / 2
    r_out = r_in + p.arch_wall
    zc = channel_h - r_in  # arch centre height above the wall
    screw_x = r_out + p.head_gap + p.head_diameter / 2
    return {
        "channel_w": channel_w,
        "channel_h": channel_h,
        "r_in": r_in,
        "r_out": r_out,
        "zc": zc,
        "screw_x": screw_x,
        "x_min": -(r_out + p.tab_length),
        "x_max": screw_x + p.head_diameter / 2 + p.edge_margin,
        "top": zc + r_out,
    }


def _stadium(width: float, zc: float, length: float, z0: float = 0.0) -> Part:
    """Straight walls from z0 up to zc, closed by a half cylinder (axis Y) at zc."""
    walls = Box(width, length, zc - z0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return Pos(0, 0, z0) * walls + Pos(0, 0, zc) * Rot(90, 0, 0) * Cylinder(width / 2, length)


def build(p: Params) -> dict[str, Part]:
    g = _geometry(p)
    w = p.clip_width
    flange = Pos(g["x_min"], 0, 0) * Box(
        g["x_max"] - g["x_min"], w, p.flange_thickness, align=(Align.MIN, Align.CENTER, Align.MIN)
    )
    arch = _stadium(2 * g["r_out"], g["zc"], w)
    # The arch's half cylinder reaches below the wall plane when zc < r_out: trim it there.
    wall_side = Box(
        4 * g["r_out"], 2 * w, 4 * g["top"], align=(Align.CENTER, Align.CENTER, Align.MIN)
    )
    body = flange + (arch & wall_side)
    channel = _stadium(g["channel_w"], g["zc"], w + 2, z0=-1.0)
    clip = body - channel
    clip -= Pos(g["screw_x"], 0, p.flange_thickness) * hardware.clearance_hole(
        p.screw, depth=p.flange_thickness
    )
    return {"clip": clip}


def _channel(clip: Part) -> dict:
    """The channel's inner half cylinder: the inward cylinder whose axis runs along Y."""
    return max(
        (h for h in find_holes(clip) if abs(h["axis"][1]) > 0.99), key=lambda h: h["diameter_mm"]
    )


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    clip = parts["clip"]
    channel = _channel(clip)
    width = channel["diameter_mm"]
    height = channel["point"][2] + width / 2
    screw = next(h for h in find_holes(clip) if abs(h["axis"][2]) > 0.99)
    # Outer face of the arch at flange height: section just above the flange.
    z = p.flange_thickness + 0.1
    section = clip & Pos(0, 0, z) * Box(1e3, 1e3, 0.01)
    arch_x = max(v.X for v in section.vertices() if v.X < screw["point"][0] - p.head_diameter / 2)
    return {
        "channel_width": width,
        "channel_height": height,
        "head_clearance": screw["point"][0] - p.head_diameter / 2 - arch_x,
    }


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    g = _geometry(p)
    half = p.clip_width / 2
    return [
        *dwg.holes("clip", parts["clip"]),
        dwg.Linear(
            "clip",
            (-g["r_in"], -half, 0),
            (g["r_in"], -half, 0),
            axis="X",
            view="front",
            name="channel_width",
            requirement="R1",
        ),
        dwg.Linear(
            "clip",
            (0, -half, 0),
            (0, -half, g["channel_h"]),
            axis="Z",
            view="front",
            name="channel_height",
            requirement="R3",
        ),
        dwg.Linear(
            "clip",
            (0, -half, 0),
            (g["screw_x"], -half, 0),
            axis="X",
            view="top",
            name="screw_offset",
            requirement="R4",
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
