"""Box with lid — small storage box with a lid that sits on an inner lip. Units: mm.

Golden example 3 (spec §15): two parts plus assembly, positioned as assembled
(design coordinates), with a sliding-fit clearance between lid lip and box wall.
The lid is modelled lip-down as assembled; cadlib flips it lip-up for printing.
"""

from build123d import Align, Axis, Part, Pos, RectangleRounded, chamfer, extrude

from cadlib import drawing as dwg
from cadlib.config import print_rules
from cadlib.params import Param, params_dataclass

BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)


@params_dataclass
class Params:
    length: float = Param(60.0, min=30.0, max=160.0, step=1.0, unit="mm", doc="Outer length (X)")
    width: float = Param(40.0, min=20.0, max=160.0, step=1.0, unit="mm", doc="Outer width (Y)")
    height: float = Param(
        30.0, min=10.0, max=150.0, step=1.0, unit="mm", doc="Box height without lid"
    )
    wall: float = Param(2.0, min=1.2, max=5.0, step=0.1, unit="mm", doc="Side wall thickness")
    floor: float = Param(2.0, min=1.0, max=5.0, step=0.1, unit="mm", doc="Floor thickness")
    corner_radius: float = Param(
        4.0, min=2.5, max=15.0, step=0.5, unit="mm", doc="Outer corner radius"
    )
    lid_thickness: float = Param(
        2.0, min=1.2, max=5.0, step=0.1, unit="mm", doc="Lid plate thickness"
    )
    lip_height: float = Param(
        4.0, min=2.0, max=10.0, step=0.5, unit="mm", doc="Lip reaching into the box"
    )
    lip_wall: float = Param(1.6, min=1.2, max=4.0, step=0.1, unit="mm", doc="Lip wall thickness")


def _rounded_block(length: float, width: float, height: float, radius: float):
    return extrude(RectangleRounded(length, width, radius), height)


def build(p: Params) -> dict[str, Part]:
    rules = print_rules()
    gap = rules.clearance_mm.sliding  # per side, lip to wall
    inner_l, inner_w = p.length - 2 * p.wall, p.width - 2 * p.wall
    inner_r = p.corner_radius - p.wall

    box = _rounded_block(p.length, p.width, p.height, p.corner_radius)
    box -= Pos(0, 0, p.floor) * _rounded_block(inner_l, inner_w, p.height, inner_r)
    box = chamfer(box.edges().group_by(Axis.Z)[0], rules.first_layer_chamfer_mm)

    lip_l, lip_w, lip_r = inner_l - 2 * gap, inner_w - 2 * gap, inner_r - gap
    lid = Pos(0, 0, p.height) * _rounded_block(p.length, p.width, p.lid_thickness, p.corner_radius)
    lip = _rounded_block(lip_l, lip_w, p.lip_height, lip_r)
    lip -= _rounded_block(
        lip_l - 2 * p.lip_wall, lip_w - 2 * p.lip_wall, p.lip_height, lip_r - p.lip_wall
    )
    lid += Pos(0, 0, p.height - p.lip_height) * lip
    # The lid prints upside down: chamfer the edges of its top face, which touch the bed.
    lid = chamfer(lid.edges().group_by(Axis.Z)[-1], rules.first_layer_chamfer_mm)
    return {"box": box, "lid": lid}


def _span(part: Part, axis: Axis, outer: bool) -> float:
    """Distance between the outermost or innermost pair of planar faces normal to `axis`."""
    groups = part.faces().filter_by(axis).group_by(axis)
    positions = [g[0].center().X if axis == Axis.X else g[0].center().Y for g in groups]
    return positions[-1] - positions[0] if outer else positions[-2] - positions[1]


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:
    """Fit dimensions measured on the geometry, for the clearance requirements."""
    box, lid = parts["box"], parts["lid"]
    lip = lid.faces().filter_by(Axis.Z).group_by(Axis.Z)[0][0]  # lip bottom face (ring)
    lip_box = lip.bounding_box()
    floor_top = box.faces().filter_by(Axis.Z).group_by(Axis.Z)[1][0].center().Z
    return {
        "box_inner_x": _span(box, Axis.X, outer=False),
        "box_inner_y": _span(box, Axis.Y, outer=False),
        "lid_lip_x": lip_box.size.X,
        "lid_lip_y": lip_box.size.Y,
        "clear_height": lip_box.min.Z - floor_top,
    }


def critical_dims(p: Params, parts: dict[str, Part]) -> list:
    """The fit dimensions of R1/R2 on both parts, and the wall and floor thickness."""
    box, lid = parts["box"], parts["lid"]
    m = measures(p, parts)
    ix, iy = m["box_inner_x"] / 2, m["box_inner_y"] / 2
    lx, ly = m["lid_lip_x"] / 2, m["lid_lip_y"] / 2
    lip_z = lid.faces().filter_by(Axis.Z).group_by(Axis.Z)[0][0].center().Z
    floor_top = box.faces().filter_by(Axis.Z).group_by(Axis.Z)[1][0].center().Z
    return [
        dwg.Linear(
            "box",
            (-ix, 0, p.height),
            (ix, 0, p.height),
            axis="X",
            view="top",
            name="box_inner_x",
            requirement="R1",
        ),
        dwg.Linear(
            "box",
            (0, -iy, p.height),
            (0, iy, p.height),
            axis="Y",
            view="top",
            name="box_inner_y",
            requirement="R2",
        ),
        dwg.Linear(
            "box",
            (p.length / 2, 0, p.height),
            (ix, 0, p.height),
            axis="X",
            view="top",
            name="wall",
            param="wall",
        ),
        dwg.Linear(
            "box",
            (0, -p.width / 2, 0),
            (0, -p.width / 2, floor_top),
            axis="Z",
            view="right",
            name="floor",
            param="floor",
        ),
        dwg.Linear(
            "lid",
            (-lx, -ly, lip_z),
            (lx, -ly, lip_z),
            axis="X",
            view="front",
            name="lid_lip_x",
            requirement="R1",
        ),
        dwg.Linear(
            "lid",
            (lx, -ly, lip_z),
            (lx, ly, lip_z),
            axis="Y",
            view="right",
            name="lid_lip_y",
            requirement="R2",
        ),
        dwg.Linear(
            "lid",
            (lx, -ly, lip_z),
            (lx, -ly, p.height),
            axis="Z",
            view="front",
            name="lip_height",
            param="lip_height",
        ),
        dwg.Linear(
            "box",
            (-p.length / 2, -p.width / 2, 0),
            (p.length / 2, -p.width / 2, 0),
            axis="X",
            param="length",
        ),
        dwg.Linear(
            "box",
            (p.length / 2, -p.width / 2, 0),
            (p.length / 2, p.width / 2, 0),
            axis="Y",
            param="width",
        ),
        dwg.Linear(
            "box",
            (p.length / 2, -p.width / 2, 0),
            (p.length / 2, -p.width / 2, p.height),
            axis="Z",
            param="height",
        ),
    ]


if __name__ == "__main__":  # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
