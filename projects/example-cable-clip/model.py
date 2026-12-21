"""Cable clip — screw-mounted clip that holds 6 mm cables side by side on a wall. Units: mm.

Design coordinates: the wall is the plane z = 0 and the clip sits on it (z ≥ 0). The cables
run along Y and lie on the wall; the first one at x = 0, the others at +X, one channel pitch
apart. One arch spans each cable, and neighbouring arches share one arch wall. A short tab is
on the −X side, and the flange with the single screw is on the +X side of the last cable.

Each channel is a sliding fit across its cable (R1) and 0.2 mm lower than the cable, so the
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
    cable_count: int = Param(2, min=1, max=6, step=1, doc="Cables side by side")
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
    pitch = channel_w + p.arch_wall  # neighbouring channels share one arch wall
    last = (p.cable_count - 1) * pitch
    screw_x = last + r_out + p.head_gap + p.head_diameter / 2
    return {
        "pitch": pitch,
        "centers": [i * pitch for i in range(p.cable_count)],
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
    arches = [Pos(x, 0, 0) * _stadium(2 * g["r_out"], g["zc"], w) for x in g["centers"]]
    # The arches' half cylinders reach below the wall plane when zc < r_out: trim them there.
    span = g["x_max"] - g["x_min"]
    wall_side = Pos(g["x_min"], 0, 0) * Box(
        span, 2 * w, 4 * g["top"], align=(Align.MIN, Align.CENTER, Align.MIN)
    )
    clip = flange
    for arch in arches:
        clip += arch & wall_side
    for x in g["centers"]:
        clip -= Pos(x, 0, 0) * _stadium(g["channel_w"], g["zc"], w + 2, z0=-1.0)
    clip -= Pos(g["screw_x"], 0, p.flange_thickness) * hardware.clearance_hole(
        p.screw, depth=p.flange_thickness
    )
    return {"clip": clip}


def _channels(clip: Part) -> list[dict]:
    """The channels' inner half cylinders (inward cylinders along Y), sorted along X."""
    found = [h for h in find_holes(clip) if abs(h["axis"][1]) > 0.99]
    return sorted(found, key=lambda h: h["point"][0])


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    """Channel width and height are the worst (largest) over all channels."""
    clip = parts["clip"]
    channels = _channels(clip)
    width = max(c["diameter_mm"] for c in channels)
    height = max(c["point"][2] + c["diameter_mm"] / 2 for c in channels)
    webs = [
        (b["point"][0] - b["diameter_mm"] / 2) - (a["point"][0] + a["diameter_mm"] / 2)
        for a, b in zip(channels, channels[1:], strict=False)
    ]
    screw = next(h for h in find_holes(clip) if abs(h["axis"][2]) > 0.99)
    # Outer face of the arch at flange height: section just above the flange.
    z = p.flange_thickness + 0.1
    section = clip & Pos(0, 0, z) * Box(1e3, 1e3, 0.01)
    arch_x = max(v.X for v in section.vertices() if v.X < screw["point"][0] - p.head_diameter / 2)
    return {
        "channel_width": width,
        "channel_height": height,
        "head_clearance": screw["point"][0] - p.head_diameter / 2 - arch_x,
        "channel_count": len(channels),
        "web_thickness": min(webs) if webs else p.arch_wall,
    }


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    """Fit dimensions (R1, R3, R4, R6) and one line per length parameter; `param` names the
    parameter that sets each line (drawing labels and the web viewer, D-052)."""
    g = _geometry(p)
    half = p.clip_width / 2
    return [
        *dwg.holes("clip", parts["clip"], param="screw"),
        dwg.Linear(
            "clip",
            (-g["r_in"], -half, 0),
            (g["r_in"], -half, 0),
            axis="X",
            view="front",
            name="channel_width",
            requirement="R1",
            param="cable_diameter",
        ),
        dwg.Linear(
            "clip",
            (0, -half, 0),
            (0, -half, g["channel_h"]),
            axis="Z",
            view="front",
            name="channel_height",
            requirement="R3",
            param="grip",
        ),
        dwg.Linear(
            "clip",
            (g["centers"][-1], -half, 0),
            (g["screw_x"], -half, 0),
            axis="X",
            view="top",
            name="screw_offset",
            requirement="R4",
            param="head_gap",
        ),
        *(
            [
                dwg.Linear(
                    "clip",
                    (0, half, 0),
                    (g["pitch"], half, 0),
                    axis="X",
                    view="top",
                    name="pitch",
                    requirement="R6",
                )
            ]
            if p.cable_count > 1
            else []
        ),
        dwg.Linear(
            "clip", (g["x_max"], -half, 0), (g["x_max"], half, 0), axis="Y", param="clip_width"
        ),
        dwg.Linear(
            "clip",
            (0, -half, g["channel_h"]),
            (0, -half, g["top"]),
            axis="Z",
            view="right",
            name="arch_wall",
            param="arch_wall",
        ),
        dwg.Linear(
            "clip",
            (g["x_max"], -half, 0),
            (g["x_max"], -half, p.flange_thickness),
            axis="Z",
            param="flange_thickness",
        ),
        dwg.Linear(
            "clip",
            (g["x_min"], -half, 0),
            (-g["r_out"], -half, 0),
            axis="X",
            name="tab",
            param="tab_length",
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
