"""Viewer scene for three-cad-viewer (spec §9.1 step 6, decisions D-014).

`output/viewer/scene.json` is ocp_tessellate's protocol-3 `shapes` tree:

    /Group/design/<part>            parts as assembled
    /Group/design/refs/<file>       reference geometry, ghosted (alpha 0.25)
    /Group/print/<part>/<part>      part in print orientation, on z = 0
    /Group/print/<part>/overhangs   faces steeper than the overhang limit (red)
    /Group/print/<part>/bed         bed plate of the selected printer (z <= 0)
    /Group/print/<part>/volume      build volume edges

Print groups of several parts are placed side by side along X. The web UI toggles
the groups (design vs. print view, bed, overhangs, refs).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

PALETTE = ["#5b8fd6", "#e0a040", "#6cbf72", "#c46ad6", "#d65b5b", "#4fc1c1", "#a0a0a0"]
REF_ALPHA = 0.25
OVERHANG_COLOR = "#ff2020"
BED_COLOR = "#8a8f98"
VOLUME_COLOR = "#606060"
GAP_MM = 30.0


def part_color(index: int) -> str:
    return PALETTE[index % len(PALETTE)]


def _color(hex_color: str, alpha: float = 1.0):
    from build123d import Color

    return Color(hex_color, alpha)


def _labeled(shape, label: str, color: str, alpha: float = 1.0):
    shape = copy.copy(shape)
    shape.label = label
    shape.color = _color(color, alpha)
    return shape


def scene_groups(
    parts: dict[str, Any],
    placed: dict[str, Any],
    overhang_faces: dict[str, list[int]],
    printer_volumes: dict[str, tuple[float, float, float] | None],
    refs: dict[str, Any],
    print_x0: float = 0.0,
):
    """The `design` and `print` compounds (labels and colors set), see the module doc.

    Shared by the web scene and the OCP CAD Viewer preview (`cadlib.preview`), which shows
    both groups at once and therefore starts the print group at `print_x0`.
    """
    from build123d import Box, Compound, Pos

    design_children = [_labeled(s, n, part_color(i)) for i, (n, s) in enumerate(parts.items())]
    if refs:
        ghosts = [_labeled(s, n, "#9aa0a6", REF_ALPHA) for n, s in refs.items()]
        design_children.append(Compound(label="refs", children=ghosts))
    design = Compound(label="design", children=design_children)

    print_children = []
    x = print_x0
    for i, (name, shape) in enumerate(placed.items()):
        volume = printer_volumes.get(name)
        width = volume[0] if volume else shape.bounding_box().size.X
        offset = Pos(x + width / 2, 0, 0)
        group = [_labeled(shape.moved(offset), name, part_color(i))]
        faces = [shape.faces()[k] for k in overhang_faces.get(name, [])]
        if faces:
            group.append(_labeled(Compound(faces).moved(offset), "overhangs", OVERHANG_COLOR))
        if volume:
            w, d, h = volume
            bed = Box(w, d, 1.0).moved(offset * Pos(0, 0, -0.5))
            group.append(_labeled(bed, "bed", BED_COLOR, 0.35))
            edges = Box(w, d, h).moved(offset * Pos(0, 0, h / 2)).edges()
            group.append(_labeled(Compound(edges), "volume", VOLUME_COLOR))
        print_children.append(Compound(label=name, children=group))
        x += width + GAP_MM
    printing = Compound(label="print", children=print_children)
    return design, printing


def build_scene(
    parts: dict[str, Any],
    placed: dict[str, Any],
    overhang_faces: dict[str, list[int]],
    printer_volumes: dict[str, tuple[float, float, float] | None],
    refs: dict[str, Any],
) -> dict[str, Any]:
    """Scene dict (protocol 3). `placed` holds the parts in print orientation."""
    from ocp_tessellate.convert import export_three_cad_viewer_js

    design, printing = scene_groups(parts, placed, overhang_faces, printer_volumes, refs)
    text = export_three_cad_viewer_js(None, design, printing, names=["design", "print"])
    return json.loads(text)


def write_scene(scene: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scene, separators=(",", ":")), encoding="utf-8")
    return path
