"""Technical drawings (spec §9.3): one SVG per part, A4 or A3 landscape, auto-scaled.

Front, top and right projections (hidden lines dashed) and an isometric view, a title
block, the overall dimensions, and the critical dimensions from the optional
`critical_dims(p, parts)` in model.py. Built on build123d's hidden-line projection
(`Shape.project_to_viewport`) and `ExportSVG`, with the annotation objects of
build123d-drafting-helpers (Dimension, Leader, CenterMark, TitleBlock); decisions D-027.

Views use first-angle projection (ISO 128 method E) by default: the top view below the
front view, the view from the right to its left (`drawing.projection` in
`config/print_rules.yaml` switches to third-angle).

Critical dimensions (design coordinates, mm):

    from cadlib import drawing as dwg

    def critical_dims(p, parts):
        return [
            dwg.Linear("plate", (-32, -17, 5), (32, -17, 5), axis="X", requirement="R2",
                       param="width"),
            *dwg.holes("plate", parts["plate"]),   # grouped Ø callouts, e.g. "4× Ø4.65"
        ]

`param`: the `Params` field this dimension shows. The drawing labels it "width = 64"
(or "66 (width)" when the measured length differs from the parameter value), and the
web viewer draws it as a 3D dimension line with that name (`scene_dims()` →
`output/viewer/dims.json`, D-052). Where the longer label finds no room, the drawing falls
back to the plain value.

A dimension that cannot be placed without overlapping a view, a label, the title block
or the frame is skipped and logged (report "Drawings" section), never drawn on top.
Without `critical_dims()`, every part gets its hole callouts (`holes()`).
"""

from __future__ import annotations

import datetime as dt
import math
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1 (page mm)

# name: (camera direction from the target, view-up)
VIEWS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    "front": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "right": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "iso": ((1.0, -1.0, 1.0), (0.0, 0.0, 1.0)),
}
ORTHO = ("front", "top", "right")
# A linear dimension along a world axis can be drawn in these views (preferred first).
AXIS_VIEWS = {"X": ("front", "top"), "Y": ("top", "right"), "Z": ("front", "right")}
# Holes show as circles in the view that looks along their axis.
ALONG_VIEW = {"X": "right", "Y": "front", "Z": "top"}
UNIT = {"X": np.array([1.0, 0, 0]), "Y": np.array([0, 1.0, 0]), "Z": np.array([0, 0, 1.0])}

PAGES = {"A4": (297.0, 210.0), "A3": (420.0, 297.0)}  # landscape
# Tried in order; the first that fits wins (ISO 5455 scales).
SCALES = [
    ("A4", 5.0),
    ("A4", 2.0),
    ("A4", 1.0),
    ("A3", 1.0),
    ("A4", 0.5),
    ("A3", 0.5),
    ("A4", 0.2),
    ("A3", 0.2),
    ("A4", 0.1),
    ("A3", 0.1),
    ("A3", 0.05),
    ("A3", 0.02),
]
FRAME = 10.0  # page border to the drawing frame
GRID = {  # view: (column, row), row 0 at the top
    "first-angle": {"right": (0, 0), "front": (1, 0), "top": (1, 1)},
    "third-angle": {"top": (0, 0), "front": (0, 1), "right": (1, 1)},
}


# --- critical dimensions (model.py API) ---------------------------------------------


@dataclass
class Linear:
    """Distance between two points measured along a world axis (design coordinates).

    `p1`/`p2`: points (tuples, Vectors, Vertices) or shapes (their centre). `axis`:
    "X", "Y" or "Z"; omitted, p1 → p2 must be parallel to an axis. `view`: "auto",
    "front", "top" or "right". `requirement`: the requirement this dimension shows.
    `param`: the `Params` field it shows (label "name = value", web viewer).
    """

    part: str
    p1: Any
    p2: Any
    axis: str | None = None
    view: str = "auto"
    label: str | None = None
    name: str | None = None
    requirement: str | None = None
    param: str | None = None
    # Set by the build from the Params instance (cadlib.pipeline.run_critical_dims).
    param_value: float | None = field(default=None, repr=False, compare=False)


@dataclass
class Diameter:
    """Diameter callout (leader) on a hole or round feature, in the view along its axis.

    `at`: a cylindrical Face, a circular Edge, a `checks.find_holes()` entry, or a point
    on the axis (then give `diameter` and `axis`). `centers`: further features of the
    same group (centre marks, counted in "n×"). `suffix`, e.g. "THRU". `param`: the
    `Params` field it shows (as for Linear).
    """

    part: str
    at: Any
    diameter: float | None = None
    axis: str | Sequence[float] | None = None
    centers: Sequence[Any] = ()
    count: int | None = None
    label: str | None = None
    suffix: str = ""
    view: str = "auto"
    name: str | None = None
    requirement: str | None = None
    param: str | None = None
    param_value: float | None = field(default=None, repr=False, compare=False)


def holes(part: str, shape, min_diameter: float = 0.0, param: str | None = None) -> list[Diameter]:
    """Diameter callouts for the holes of `shape`, grouped by diameter and axis.

    A hole is a concave cylinder that goes at least 3/4 around its axis, so concave
    corner rounds (a quarter circle) are not called out. `param`: the `Params` field that
    sets these holes (e.g. "screw"), for every group.
    """
    from cadlib.checks import CLOSED_HOLE_DEG, find_holes

    groups: dict[tuple, list[dict]] = {}
    for hole in find_holes(shape):
        if hole["diameter_mm"] < min_diameter or hole["arc_deg"] < CLOSED_HOLE_DEG:
            continue
        group = (round(hole["diameter_mm"], 3), tuple(round(v, 3) for v in hole["axis"]))
        groups.setdefault(group, []).append(hole)
    out = []
    for (diameter, _), members in sorted(groups.items(), key=lambda kv: -kv[0][0]):
        members.sort(key=lambda h: tuple(h["point"]))
        out.append(
            Diameter(
                part,
                members[0],
                centers=members[1:],
                name=f"hole_d{_fmt(diameter).replace('.', '_')}",
                param=param,
            )
        )
    return out


# --- geometry helpers -----------------------------------------------------------------------


def _fmt(value: float, decimals: int = 2) -> str:
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


PARAM_MATCH_MM = 0.005  # a dimension "is" its parameter when they agree this closely


def param_label(param: str | None, text: str, value: float, param_value: float | None) -> str:
    """`text` (the measured value, e.g. "30" or "Ø4.65") with the parameter's name.

    "grip_gap = 30" when the dimension equals the parameter, "34 (grip_gap)" when the
    parameter only drives it (e.g. gap plus clearance), `text` alone without a parameter.
    """
    if not param:
        return text
    if param_value is not None and abs(param_value - value) <= PARAM_MATCH_MM:
        return f"{param} = {text}"
    return f"{text} ({param})"


def _vec(value) -> np.ndarray:
    """A point from a tuple, Vector, Vertex, find_holes() dict or shape (its centre)."""
    if isinstance(value, dict) and "point" in value:
        return np.asarray(value["point"], dtype=float)
    if isinstance(value, (tuple, list, np.ndarray)):
        return np.asarray(value, dtype=float)
    if hasattr(value, "X") and hasattr(value, "Y") and hasattr(value, "Z"):
        return np.array([value.X, value.Y, value.Z], dtype=float)
    if hasattr(value, "center"):
        c = value.center()
        return np.array([c.X, c.Y, c.Z], dtype=float)
    raise TypeError(f"cannot use {type(value).__name__} as a point")


def _axis_name(vec) -> str | None:
    v = np.asarray(vec, dtype=float)
    n = np.linalg.norm(v)
    if n == 0:
        return None
    v = v / n
    for name, unit in UNIT.items():
        if abs(abs(float(v @ unit)) - 1) < 1e-6:
            return name
    return None


def _round_feature(d: Diameter) -> tuple[np.ndarray, float, np.ndarray]:
    """(point on axis, diameter, axis direction) of a Diameter's feature."""
    at = d.at
    if isinstance(at, dict):
        point, dia, axis = at["point"], at["diameter_mm"], at["axis"]
    elif hasattr(at, "geom_type") and hasattr(at, "radius"):
        from build123d import Edge, Face

        if isinstance(at, Face):
            ax = at.axis_of_rotation
            point = (ax.position.X, ax.position.Y, ax.position.Z)
            axis = (ax.direction.X, ax.direction.Y, ax.direction.Z)
        elif isinstance(at, Edge):
            c, n = at.arc_center, at.normal()
            point, axis = (c.X, c.Y, c.Z), (n.X, n.Y, n.Z)
        else:
            raise TypeError(f"Diameter: cannot use a {type(at).__name__}")
        dia = 2 * at.radius
    else:
        point, dia, axis = _vec(at), d.diameter, d.axis
    if d.diameter is not None:
        dia = d.diameter
    if d.axis is not None:
        axis = UNIT[d.axis.upper()] if isinstance(d.axis, str) else d.axis
    if dia is None or axis is None:
        raise ValueError("give diameter and axis for a plain point")
    return np.asarray(point, dtype=float), float(dia), np.asarray(axis, dtype=float)


def _basis(view: str) -> tuple[np.ndarray, np.ndarray]:
    """World directions of page x and page y for a view (build123d's projection)."""
    cam, up = (np.asarray(v, dtype=float) for v in VIEWS[view])
    look = -cam / np.linalg.norm(cam)
    page_y = up - (up @ look) * look
    page_y /= np.linalg.norm(page_y)
    return np.cross(look, page_y), page_y


def _overlap(a: Rect, b: Rect, pad: float = 0.0) -> bool:
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


def _inside(a: Rect, b: Rect) -> bool:
    return a[0] >= b[0] - 1e-6 and a[1] >= b[1] - 1e-6 and a[2] <= b[2] + 1e-6 and a[3] <= b[3]


def _seg_hits(p, q, rect: Rect, pad: float = 0.0) -> bool:
    for t in np.linspace(0, 1, 24):
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        if rect[0] - pad <= x <= rect[2] + pad and rect[1] - pad <= y <= rect[3] + pad:
            return True
    return False


def _segments_cross(p1, p2, q1, q2) -> bool:
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    d1, d2 = orient(q1, q2, p1), orient(q1, q2, p2)
    d3, d4 = orient(p1, p2, q1), orient(p1, p2, q2)
    return d1 * d2 < 0 and d3 * d4 < 0


# --- views and layout ---------------------------------------------------------------------


@dataclass
class View:
    name: str
    visible: list  # Edges at scale 1, page coords relative to the part centre
    hidden: list
    size: tuple[float, float]
    offset: tuple[float, float]  # centre of the projected bbox (relative)
    scale: float = 1.0
    origin: tuple[float, float] = (0.0, 0.0)  # page position of the part centre
    rect: Rect = (0.0, 0.0, 0.0, 0.0)

    def place(self, centre: tuple[float, float], scale: float) -> None:
        """Put the projected bbox centre at `centre` (page mm)."""
        self.scale = scale
        ox, oy = self.offset
        self.origin = (centre[0] - ox * scale, centre[1] - oy * scale)
        w, h = self.size[0] * scale, self.size[1] * scale
        self.rect = (centre[0] - w / 2, centre[1] - h / 2, centre[0] + w / 2, centre[1] + h / 2)


def project(shape, view: str, centre: np.ndarray) -> View:
    from build123d import Compound

    cam, up = VIEWS[view]
    dist = 10 * max(shape.bounding_box().size.length, 1.0)
    origin = tuple(
        float(c + dist * d / np.linalg.norm(cam)) for c, d in zip(centre, cam, strict=True)
    )
    visible, hidden = shape.project_to_viewport(origin, up, tuple(float(c) for c in centre))
    visible, hidden = list(visible), list(hidden)
    if not visible:
        raise ValueError(f"{view}: the projection is empty")
    box = Compound(children=visible).bounding_box()
    return View(
        view,
        visible,
        hidden,
        (box.size.X, box.size.Y),
        ((box.min.X + box.max.X) / 2, (box.min.Y + box.max.Y) / 2),
    )


@dataclass
class Settings:
    projection: str = "first-angle"
    font_size: float = 3.0
    drawn_by: str = "cadlib"
    dim_base: float = 7.0  # view edge to the first dimension line
    tier: float = 7.0  # between stacked dimension lines
    margin: float = 21.0  # space around each orthographic view for dimensions


@dataclass
class Layout:
    page: str
    size: tuple[float, float]
    scale: float
    title_rect: Rect
    frame: Rect
    iso_scale: float | None = None


def _title_size(page: str) -> tuple[float, float]:
    return (130.0, 21.0) if page == "A4" else (170.0, 24.0)


def layout(views: dict[str, View], settings: Settings) -> Layout | None:
    """Pick page and scale (first fit in SCALES) and place the views."""
    grid = GRID[settings.projection]
    m = settings.margin
    for page, scale in SCALES:
        W, H = PAGES[page]
        frame = (FRAME, FRAME, W - FRAME, H - FRAME)
        tw, th = _title_size(page)
        title = (W - FRAME - tw, FRAME, W - FRAME, FRAME + th)
        cols = max(c for c, _ in grid.values()) + 1
        rows = max(r for _, r in grid.values()) + 1
        cw, rh = [0.0] * cols, [0.0] * rows
        for name, (c, r) in grid.items():
            v = views[name]
            cw[c] = max(cw[c], v.size[0] * scale + 2 * m)
            rh[r] = max(rh[r], v.size[1] * scale + 2 * m)
        if sum(cw) > frame[2] - frame[0] or sum(rh) > frame[3] - frame[1]:
            continue
        cells = {}
        for name, (c, r) in grid.items():
            x0 = frame[0] + sum(cw[:c])
            y1 = frame[3] - sum(rh[:r])
            cells[name] = (x0, y1 - rh[r], x0 + cw[c], y1)
        # The outer margins may reach into the title block; the views themselves may not
        # (a dimension that would collide with the title block is placed elsewhere).
        if any(_overlap(_core(cells[n], views[n].size, scale, m / 2), title) for n in cells):
            continue
        for name, cell in cells.items():
            views[name].place(((cell[0] + cell[2]) / 2, (cell[1] + cell[3]) / 2), scale)
        out = Layout(page, (W, H), scale, title, frame)
        if "iso" in views:
            _place_iso(views["iso"], cells, cw, rh, frame, title, scale, out, settings)
        return out
    return None


def _core(cell: Rect, size: tuple[float, float], scale: float, pad: float) -> Rect:
    cx, cy = (cell[0] + cell[2]) / 2, (cell[1] + cell[3]) / 2
    w, h = size[0] * scale / 2 + pad, size[1] * scale / 2 + pad
    return (cx - w, cy - h, cx + w, cy + h)


def _place_iso(iso, cells, cw, rh, frame, title, scale, out: Layout, settings) -> None:
    gap = 4.0
    label = settings.font_size + 2
    grid_right = frame[0] + sum(cw)
    grid_bottom = frame[3] - sum(rh)
    regions = [
        (grid_right, title[3] + gap, frame[2], frame[3]),  # right of the grid
        (frame[0], frame[1], title[0] - gap, grid_bottom),  # below the grid
    ]
    used = list(cells.values())
    cols = len(cw)
    rows = len(rh)
    for c in range(cols):  # empty grid cells
        for r in range(rows):
            x0 = frame[0] + sum(cw[:c])
            y1 = frame[3] - sum(rh[:r])
            cell = (x0, y1 - rh[r], x0 + cw[c], y1)
            if not any(_overlap(cell, u, -1e-6) for u in used):
                if _overlap(cell, title):
                    cell = (cell[0], max(cell[1], title[3] + gap), cell[2], cell[3])
                regions.append((cell[0], frame[1] if r == rows - 1 else cell[1], cell[2], cell[3]))
    best = None
    for reg in regions:
        w, h = reg[2] - reg[0] - 2 * gap, reg[3] - reg[1] - 2 * gap - label
        if w <= 0 or h <= 0:
            continue
        s = min(scale, w / max(iso.size[0], 1e-9), h / max(iso.size[1], 1e-9))
        if best is None or s > best[0]:
            best = (s, reg)
    if best is None or best[0] < 0.3 * scale:
        return
    s, reg = best
    # Snap down to a standard scale (ISO 5455).
    standard = sorted({sc for _, sc in SCALES}, reverse=True)
    s = next((sc for sc in standard if sc <= s + 1e-9), s)
    if s < 0.3 * scale:
        return
    cx = (reg[0] + reg[2]) / 2
    cy = (reg[1] + reg[3] - label) / 2
    iso.place((cx, cy), s)
    out.iso_scale = s


# --- annotations ------------------------------------------------------------------------------


@dataclass
class DimRecord:
    name: str
    kind: str
    part: str
    label: str
    view: str | None
    status: str  # drawn | skipped
    reason: str = ""
    requirement: str | None = None
    value_mm: float | None = None
    param: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None and v != ""}


@dataclass
class Sheet:
    """Everything placed on one drawing: views, annotations and the occupied areas."""

    views: dict[str, View]
    layout: Layout
    draft: Any
    settings: Settings
    annotations: list = field(default_factory=list)  # filled faces (dims, text)
    thin: list = field(default_factory=list)  # thin lines (extra extension lines)
    labels: list[Rect] = field(default_factory=list)
    lines: list[Rect] = field(default_factory=list)
    witness: list[Rect] = field(default_factory=list)  # extension lines (thin rects)
    leaders: list[tuple] = field(default_factory=list)  # leader shafts (segments)

    PLACED = ("annotations", "thin", "labels", "lines", "witness", "leaders")

    def snapshot(self) -> dict[str, list]:
        """What dimension placement adds to the sheet, to try another order."""
        return {name: list(getattr(self, name)) for name in self.PLACED}

    def restore(self, snap: dict[str, list]) -> None:
        for name, items in snap.items():
            setattr(self, name, list(items))

    bbox: tuple[np.ndarray, np.ndarray] | None = None  # part bbox (design coordinates)

    def depth(self, view: str, point: np.ndarray) -> float:
        """Distance of `point` behind the part's face nearest to the view's camera."""
        if self.bbox is None:
            return 0.0
        cam = np.asarray(VIEWS[view][0], dtype=float)
        cam /= np.linalg.norm(cam)
        lo, hi = self.bbox
        near = float(np.where(cam > 0, hi, lo) @ cam)
        return near - float(point @ cam)

    def page_point(self, view: str, point: np.ndarray, centre: np.ndarray) -> tuple[float, float]:
        v = self.views[view]
        px, py = _basis(view)
        d = point - centre
        return (v.origin[0] + float(d @ px) * v.scale, v.origin[1] + float(d @ py) * v.scale)

    def blocked(self, rect: Rect, own_view: str | None, label: bool) -> bool:
        """`rect` collides with another view, a label, a dimension line or the title."""
        if not _inside(rect, self.layout.frame):
            return True
        if _overlap(rect, self.layout.title_rect, 1.0):
            return True
        for name, v in self.views.items():
            if (label or name != own_view) and _overlap(rect, v.rect, 0.8):
                return True
        if label:
            return any(_overlap(rect, o, 0.8) for o in self.labels + self.lines) or any(
                _overlap(rect, o, 0.3) for o in self.witness
            )
        return any(_overlap(rect, o, 0.8) for o in self.labels) or any(
            _overlap(rect, o, 0.3) for o in self.lines
        )


def _linear_record(item: Linear, index: int) -> tuple[str, np.ndarray, np.ndarray, str, float]:
    p1, p2 = _vec(item.p1), _vec(item.p2)
    if item.axis is not None:
        axis = item.axis.upper()
        if axis not in UNIT:
            raise ValueError(f"axis {item.axis!r}: use X, Y or Z")
    else:
        axis = _axis_name(p2 - p1)
        if axis is None:
            raise ValueError("p1 → p2 is not parallel to X, Y or Z; give axis=")
    value = abs(float((p2 - p1) @ UNIT[axis]))
    if value < 1e-6:
        raise ValueError("zero length along the axis")
    name = item.name or f"dim_{index}"
    return name, p1, p2, axis, value


def place_linear(sheet: Sheet, item: Linear, centre, index: int) -> DimRecord:
    from build123d_drafting import Dimension

    try:
        name, p1, p2, axis, value = _linear_record(item, index)
    except (ValueError, TypeError) as exc:
        return DimRecord(
            item.name or f"dim_{index}",
            "linear",
            item.part,
            item.label or "",
            None,
            "skipped",
            str(exc),
            item.requirement,
        )
    label = item.label or param_label(item.param, _fmt(value), value, item.param_value)
    if item.view == "auto":
        # Prefer the view whose camera sees the points nearest: features on the face
        # towards that camera are drawn as visible lines there, not hidden ones.
        views = sorted(AXIS_VIEWS[axis], key=lambda v: sheet.depth(v, p1) + sheet.depth(v, p2))
    else:
        views = (item.view,)
    reasons = []
    for view in views:
        px, py = _basis(view)
        along = "x" if abs(UNIT[axis] @ px) > 0.5 else ("y" if abs(UNIT[axis] @ py) > 0.5 else "")
        if not along:
            reasons.append(f"{view}: {axis} is the viewing direction")
            continue
        a, b = sheet.page_point(view, p1, centre), sheet.page_point(view, p2, centre)
        vr = sheet.views[view].rect
        if along == "x":
            mid = (a[1] + b[1]) / 2
            sides = ["below", "above"] if mid <= (vr[1] + vr[3]) / 2 else ["above", "below"]
        else:
            mid = (a[0] + b[0]) / 2
            sides = ["left", "right"] if mid <= (vr[0] + vr[2]) / 2 else ["right", "left"]
        for side in sides:
            for tier in range(4):
                placed = _try_linear(sheet, Dimension, view, a, b, along, side, tier, label)
                if placed:
                    return DimRecord(
                        name,
                        "linear",
                        item.part,
                        label,
                        view,
                        "drawn",
                        "",
                        item.requirement,
                        round(value, 4),
                    )
        reasons.append(f"{view}: no free place")
    return DimRecord(
        name,
        "linear",
        item.part,
        label,
        None,
        "skipped",
        "; ".join(reasons),
        item.requirement,
        round(value, 4),
    )


def _try_linear(sheet: Sheet, Dimension, view, a, b, along, side, tier, label) -> bool:
    s = sheet.settings
    vr = sheet.views[view].rect
    g = sheet.draft.extension_gap
    off = s.dim_base + tier * s.tier
    if along == "x":
        ref = min(a[1], b[1]) if side == "below" else max(a[1], b[1])
        level = vr[1] - off if side == "below" else vr[3] + off
        p1, p2 = (a[0], ref), (b[0], ref)
        distance = abs(ref - level)
        line = (min(a[0], b[0]), level - 0.4, max(a[0], b[0]), level + 0.4)
        extras = [(pt, (pt[0], ref)) for pt in (a, b) if abs(pt[1] - ref) > 1e-6]
        sign = -1 if side == "below" else 1
    else:
        ref = min(a[0], b[0]) if side == "left" else max(a[0], b[0])
        level = vr[0] - off if side == "left" else vr[2] + off
        p1, p2 = (ref, a[1]), (ref, b[1])
        distance = abs(ref - level)
        line = (level - 0.4, min(a[1], b[1]), level + 0.4, max(a[1], b[1]))
        extras = [(pt, (ref, pt[1])) for pt in (a, b) if abs(pt[0] - ref) > 1e-6]
        sign = -1 if side == "left" else 1
    if abs(p1[0] - p2[0]) + abs(p1[1] - p2[1]) < 1e-6 or distance < 1.0:
        return False
    try:
        dim = Dimension(p1, p2, side, distance, sheet.draft, label=label)
    except Exception:  # noqa: BLE001 - label too long for the span, etc.
        return False
    lb = dim.label_bbox
    if lb is None:
        return False
    label_rect = (lb[0] - 0.5, lb[1] - 0.5, lb[2] + 0.5, lb[3] + 0.5)
    bb = dim.bounding_box()
    full = (bb.min.X, bb.min.Y, bb.max.X, bb.max.Y)
    # Extension lines run from the reference points out to the dimension line.
    if along == "x":
        witness = [(p[0] - 0.2, min(ref, level), p[0] + 0.2, max(ref, level)) for p in (p1, p2)]
        witness += [
            (e[0][0] - 0.2, min(e[0][1], ref), e[0][0] + 0.2, max(e[0][1], ref)) for e in extras
        ]
    else:
        witness = [(min(ref, level), p[1] - 0.2, max(ref, level), p[1] + 0.2) for p in (p1, p2)]
        witness += [
            (min(e[0][0], ref), e[0][1] - 0.2, max(e[0][0], ref), e[0][1] + 0.2) for e in extras
        ]
    if (
        sheet.blocked(label_rect, view, label=True)
        or sheet.blocked(line, view, label=False)
        or not _inside(full, sheet.layout.frame)
        or any(_overlap(w, lab, 0.3) for w in witness for lab in sheet.labels)
    ):
        return False
    sheet.annotations.append(dim)
    sheet.labels.append(label_rect)
    sheet.lines.append(line)
    sheet.witness += witness
    for pt, end in extras:  # extension line from the real feature to the reference
        if along == "x":
            start = (pt[0], pt[1] + sign * g)
            stop = (end[0], end[1] + sign * g)
        else:
            start = (pt[0] + sign * g, pt[1])
            stop = (end[0] + sign * g, end[1])
        sheet.thin.append((start, stop))
    return True


def place_diameter(sheet: Sheet, item: Diameter, centre, index: int) -> DimRecord:
    from build123d_drafting import CenterMark, Leader

    name = item.name or f"dia_{index}"
    try:
        point, dia, axis_vec = _round_feature(item)
    except (ValueError, TypeError, AttributeError) as exc:
        return DimRecord(
            name,
            "diameter",
            item.part,
            item.label or "",
            None,
            "skipped",
            str(exc),
            item.requirement,
        )
    label = _diameter_text(item, dia)
    axis = _axis_name(axis_vec)
    view = ALONG_VIEW.get(axis or "") if item.view == "auto" else item.view
    if view is None or view not in ORTHO or _axis_name(np.asarray(VIEWS[view][0])) != axis:
        return DimRecord(
            name,
            "diameter",
            item.part,
            label,
            None,
            "skipped",
            "axis is not along a standard view direction",
            item.requirement,
            round(dia, 4),
        )
    centres = [point] + [_vec(c) for c in item.centers]
    pages = [sheet.page_point(view, c, centre) for c in centres]
    v = sheet.views[view]
    radius = dia / 2 * v.scale
    vr = v.rect
    # Leader from the hole nearest the free space: try the outermost holes first.
    order = sorted(
        range(len(pages)),
        key=lambda i: (
            -(abs(pages[i][0] - (vr[0] + vr[2]) / 2) + abs(pages[i][1] - (vr[1] + vr[3]) / 2))
        ),
    )
    attempts = []
    for i in order[:4]:
        cx, cy = pages[i]
        for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            d = np.array([dx, dy]) / math.sqrt(2)
            tip = np.array([cx, cy]) + d * radius
            tx = ((vr[2] if dx > 0 else vr[0]) - tip[0]) / d[0]
            ty = ((vr[3] if dy > 0 else vr[1]) - tip[1]) / d[1]
            attempts.append((max(0.0, min(tx, ty)), tip, d))
    attempts.sort(key=lambda t: t[0])
    for extra in (5.0, 5.0 + sheet.settings.tier, 5.0 + 2 * sheet.settings.tier):
        for exit_len, tip, d in attempts:
            length = exit_len + extra
            if length > 70:
                continue
            elbow = tip + d * length
            try:
                leader = Leader(
                    (float(tip[0]), float(tip[1])),
                    (float(elbow[0]), float(elbow[1])),
                    label,
                    sheet.draft,
                )
            except Exception:  # noqa: BLE001
                continue
            lb = leader.label_bbox
            if lb is None:
                continue
            label_rect = (lb[0] - 0.5, lb[1] - 0.5, lb[2] + 0.5, lb[3] + 0.5)
            if sheet.blocked(label_rect, view, label=True):
                continue
            if any(_seg_hits(tip, elbow, r, 0.3) for r in sheet.labels):
                continue
            if any(_segments_cross(tip, elbow, a, b) for a, b in sheet.leaders):
                continue
            sheet.leaders.append((tuple(tip), tuple(elbow)))
            sheet.annotations.append(leader)
            sheet.labels.append(label_rect)
            sheet.lines.append(
                (
                    min(tip[0], elbow[0]),
                    min(tip[1], elbow[1]),
                    max(tip[0], elbow[0]),
                    max(tip[1], elbow[1]),
                )
            )
            if radius >= 0.8:
                for c in pages:
                    sheet.annotations.append(CenterMark(c, 2 * radius + 3, sheet.draft))
            return DimRecord(
                name,
                "diameter",
                item.part,
                label,
                view,
                "drawn",
                "",
                item.requirement,
                round(dia, 4),
            )
    return DimRecord(
        name,
        "diameter",
        item.part,
        label,
        None,
        "skipped",
        f"{view}: no free place for the leader",
        item.requirement,
        round(dia, 4),
    )


def _diameter_text(item: Diameter, dia: float) -> str:
    count = item.count if item.count is not None else 1 + len(item.centers)
    return item.label or (
        (f"{count}× " if count > 1 else "")
        + param_label(item.param, f"Ø{_fmt(dia)}", dia, item.param_value)
        + (f" {item.suffix}" if item.suffix else "")
    )


def scene_dims(items: Sequence[Linear | Diameter], parts: dict) -> list[dict]:
    """The critical dimensions as 3D annotations for the web viewer (D-052).

    Design coordinates, mm. A linear dimension keeps its points `p1`/`p2` and gets a
    dimension line `a`-`b` parallel to its axis, moved out of the part's bounding box on
    the side nearest the points (further dimensions on the same side step outwards). A
    diameter gives the centres, axis and diameter of its holes. Items that cannot be
    resolved are left out (the drawing reports them). Lines move out along a wide
    direction of the part, not along a thin one (a plate's thickness).
    """
    out: list[dict] = []
    boxes: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    tiers: dict[tuple, int] = {}
    for index, item in enumerate(items):
        shape = parts.get(item.part)
        if shape is None:
            continue
        if item.part not in boxes:
            bb = shape.bounding_box()
            boxes[item.part] = (
                np.array([bb.min.X, bb.min.Y, bb.min.Z]),
                np.array([bb.max.X, bb.max.Y, bb.max.Z]),
            )
        lo, hi = boxes[item.part]
        gap = max(3.0, 0.08 * float(np.linalg.norm(hi - lo)))
        base = {
            "part": item.part,
            "param": item.param,
            "param_value": item.param_value,
            "requirement": item.requirement,
        }
        try:
            if isinstance(item, Linear):
                name, p1, p2, axis, value = _linear_record(item, index)
                unit = UNIT[axis]
                extent = hi - lo
                sides = [k for k, other in enumerate("XYZ") if other != axis]
                # Not out of a thin direction (a plate's thickness) while a wide one is left:
                # the line would stand up from the face instead of lying beside the part.
                wide = [k for k in sides if extent[k] >= 0.25 * float(extent.max())] or sides
                best = None
                for k in wide:
                    for sign in (1.0, -1.0):
                        near = max(p1[k], p2[k]) if sign > 0 else min(p1[k], p2[k])
                        dist = sign * ((hi[k] if sign > 0 else lo[k]) - near)
                        if best is None or dist < best[0] - 1e-6:
                            best = (dist, k, sign)
                dist, k, sign = best
                tier = tiers.get((item.part, axis, k, sign), 0)
                tiers[(item.part, axis, k, sign)] = tier + 1
                offset = np.zeros(3)
                offset[k] = sign * (max(dist, 0.0) + gap * (1 + 0.8 * tier))
                a = p1 + offset
                b = a + unit * float((p2 - p1) @ unit)
                text = item.label or param_label(item.param, _fmt(value), value, item.param_value)
                out.append(
                    {
                        **base,
                        "kind": "linear",
                        "name": name,
                        "value": round(value, 4),
                        "text": text,
                        "p1": [round(float(v), 4) for v in p1],
                        "p2": [round(float(v), 4) for v in p2],
                        "a": [round(float(v), 4) for v in a],
                        "b": [round(float(v), 4) for v in b],
                    }
                )
            else:
                point, dia, axis_vec = _round_feature(item)
                axis_vec = np.asarray(axis_vec, dtype=float)
                axis_vec = axis_vec / np.linalg.norm(axis_vec)
                centres = [point] + [_vec(c) for c in item.centers]
                out.append(
                    {
                        **base,
                        "kind": "diameter",
                        "name": item.name or f"dia_{index}",
                        "value": round(dia, 4),
                        "text": _diameter_text(item, dia),
                        "centers": [[round(float(v), 4) for v in c] for c in centres],
                        "axis": [round(float(v), 6) for v in axis_vec],
                        "diameter": round(dia, 4),
                    }
                )
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
    return out


def _place_one(sheet: Sheet, item, centre, index: int) -> DimRecord:
    place = place_linear if isinstance(item, Linear) else place_diameter
    record = place(sheet, item, centre, index)
    if record.status == "skipped" and item.param and not item.label:
        # The "name = value" label is longer: try the plain value before giving up.
        retry = place(sheet, replace(item, param=None, param_value=None), centre, index)
        if retry.status != "skipped":
            retry.reason = f"no room for the name {item.param!r}: value only"
            record = retry
    record.param = item.param
    return record


def _place_critical(sheet: Sheet, critical: list, centre) -> list[DimRecord]:
    """Place the critical dimensions in list order; the first ones get the best places.

    If some find no place (longer "name = value" labels take more room), try again with
    those first, up to 3 orders, and keep the order that draws the most.
    """
    start = sheet.snapshot()
    order = list(range(len(critical)))
    best: tuple[int, dict[int, DimRecord], dict] | None = None
    for _ in range(3):
        sheet.restore(start)
        records = {i: _place_one(sheet, critical[i], centre, i) for i in order}
        skipped = [i for i in order if records[i].status == "skipped"]
        drawn = len(order) - len(skipped)
        if best is None or drawn > best[0]:
            best = (drawn, records, sheet.snapshot())
        if not skipped:
            break
        order = skipped + [i for i in order if i not in skipped]
    assert best is not None
    sheet.restore(best[2])
    return [best[1][i] for i in range(len(critical))]


def overall_dims(part: str, shape) -> list[Linear]:
    bb = shape.bounding_box()
    lo, hi = bb.min, bb.max
    return [
        Linear(part, (lo.X, lo.Y, lo.Z), (hi.X, lo.Y, lo.Z), "X", "front", name="overall_x"),
        Linear(part, (lo.X, lo.Y, lo.Z), (lo.X, lo.Y, hi.Z), "Z", "front", name="overall_z"),
        Linear(part, (lo.X, lo.Y, lo.Z), (lo.X, hi.Y, lo.Z), "Y", "top", name="overall_y"),
    ]


# --- the sheet ----------------------------------------------------------------------------------


def git_revision(path: Path) -> str:
    """Short SHA of HEAD, '+' when the project folder has uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain", "--", "."],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "–"
    return sha + ("+" if dirty else "")


@dataclass
class TitleInfo:
    project: str
    slug: str
    part: str
    material: str
    printer: str
    revision: str
    date: str = field(default_factory=lambda: dt.date.today().isoformat())


def _title_block(sheet: Sheet, info: TitleInfo):
    from build123d import Location
    from build123d_drafting import (
        ProjectionSymbol,
        TitleBlock,
        TitleBlockCell,
        TitleBlockLayout,
        draft_preset,
    )

    tr = sheet.layout.title_rect
    width, height = tr[2] - tr[0], tr[3] - tr[1]
    rows = (
        (
            TitleBlockCell("title", 0.42, "TITLE"),
            TitleBlockCell("part", 0.22, "PART"),
            TitleBlockCell("scale", 0.12, "SCALE"),
            TitleBlockCell("material", 0.12, "MATERIAL"),
            TitleBlockCell("printer", 0.12, "PRINTER"),
        ),
        (
            TitleBlockCell("drawing_number", 0.42, "DWG NO."),
            TitleBlockCell("date", 0.22, "DATE"),
            TitleBlockCell("revision", 0.24, "REV (GIT)"),
            TitleBlockCell("projection", 0.12, None),
        ),
        (TitleBlockCell("designed_by", 1.0, "DRAWN BY"),),
    )
    fs = 3.0 if sheet.layout.page == "A3" else 2.5
    tb = TitleBlock(
        info.project,
        f"{info.slug}/{info.part}",
        drawing_scale=sheet.layout.scale,
        material=info.material,
        designed_by=f"{sheet.settings.drawn_by} — mm, design orientation",
        date=info.date,
        revision=info.revision,
        cell_height=height / 3,
        width=width,
        draft=draft_preset(font_size=fs),
        layout=TitleBlockLayout(rows),
        values={"part": info.part, "printer": info.printer},
    ).locate(Location((tr[0], tr[1], 0)))
    cell = tb.cell_bbox("projection")
    symbol = ProjectionSymbol(
        "first" if sheet.settings.projection == "first-angle" else "third",
        draft_preset(font_size=fs),
        size=min(cell["height"] * 0.55, 5.0),
    )
    sb = symbol.bounding_box()
    sx = tr[0] + (cell["min_x"] + cell["max_x"]) / 2 - (sb.min.X + sb.max.X) / 2
    sy = tr[1] + (cell["min_y"] + cell["max_y"]) / 2 - (sb.min.Y + sb.max.Y) / 2
    return [tb, symbol.locate(Location((sx, sy, 0)))]


def _view_label(sheet: Sheet, view: str, text: str):
    from build123d import Align, Location, Text

    v = sheet.views[view]
    fs = sheet.settings.font_size * 0.8
    label = Text(
        text, fs, font_path=getattr(sheet.draft, "font_path", None), align=(Align.MIN, Align.MAX)
    )
    x, y = v.rect[0], v.rect[3] + 1.5 + fs
    bb = label.bounding_box()
    rect = (x, y - bb.size.Y, x + bb.size.X, y)
    if sheet.blocked(rect, view, label=True):
        return None
    sheet.labels.append(rect)
    return label.locate(Location((x, y, 0)))


@dataclass
class DrawingResult:
    part: str
    file: str
    page: str
    scale: float
    iso_scale: float | None
    dims: list[DimRecord]
    png: str | None = None
    duration_s: float = 0.0
    sheet: Sheet | None = field(default=None, repr=False)

    def as_dict(self) -> dict:
        return {
            "part": self.part,
            "file": self.file,
            "png": self.png,
            "page": self.page,
            "scale": self.scale,
            "scale_text": _scale_text(self.scale),
            "iso_scale": self.iso_scale,
            "dims": [d.as_dict() for d in self.dims],
            "drawn": sum(d.status == "drawn" for d in self.dims),
            "skipped": [d.as_dict() for d in self.dims if d.status == "skipped"],
            "duration_s": round(self.duration_s, 3),
        }


def _scale_text(scale: float) -> str:
    return f"{_fmt(scale)}:1" if scale >= 1 else f"1:{_fmt(1 / scale)}"


def make_drawing(
    shape,
    part: str,
    items: Sequence[Linear | Diameter],
    info: TitleInfo,
    svg_path: Path,
    settings: Settings | None = None,
    png_path: Path | None = None,
) -> DrawingResult:
    """Draw one part (design orientation) to `svg_path`; optional PNG preview."""
    import time

    from build123d import Compound, ExportSVG, LineType, Location, Pos, Rectangle, Unit
    from build123d_drafting import draft_preset

    started = time.perf_counter()
    settings = settings or Settings()
    bb = shape.bounding_box()
    centre = np.array([bb.center().X, bb.center().Y, bb.center().Z])
    views = {name: project(shape, name, centre) for name in VIEWS}
    lay = layout(views, settings)
    if lay is None:
        raise ValueError("the part does not fit an A3 sheet at 1:50")
    if lay.iso_scale is None:
        del views["iso"]
    draft = draft_preset(
        font_size=settings.font_size,
        decimal_precision=2,
        display_units=False,
        extension_gap=1.0,
        pad_around_text=1.0,
    )
    sheet = Sheet(views, lay, draft, settings)
    sheet.bbox = (
        np.array([bb.min.X, bb.min.Y, bb.min.Z]),
        np.array([bb.max.X, bb.max.Y, bb.max.Z]),
    )

    labels = {"front": "FRONT", "top": "TOP", "right": "RIGHT"}
    annotations = []
    for view in ORTHO:
        label = _view_label(sheet, view, labels[view])
        if label is not None:
            annotations.append(label)
    if "iso" in views:
        iso_text = "ISO" + (
            f" {_scale_text(lay.iso_scale)}" if lay.iso_scale and lay.iso_scale != lay.scale else ""
        )
        label = _view_label(sheet, "iso", iso_text)
        if label is not None:
            annotations.append(label)

    critical = [it for it in items if it.part == part]
    records = _place_critical(sheet, critical, centre)
    # An overall dimension that a critical one already shows (e.g. "length = 80") is left out.
    covered = set()
    for item, record in zip(critical, records, strict=True):
        if isinstance(item, Linear) and record.status == "drawn":
            _, _, _, axis, value = _linear_record(item, 0)
            covered.add((axis, round(value, 2)))
    for item in overall_dims(part, shape):
        _, _, _, axis, value = _linear_record(item, 0)
        if (axis, round(value, 2)) in covered:
            continue
        record = place_linear(sheet, item, centre, len(records))
        record.kind = "overall"
        records.append(record)

    exporter = ExportSVG(unit=Unit.MM)
    exporter.add_layer("page", line_color="white", line_weight=0.01)
    exporter.add_layer("frame", line_weight=0.5)
    exporter.add_layer("visible", line_weight=0.5)
    exporter.add_layer("hidden", line_color=0x5A5A5A, line_weight=0.25, line_type=LineType.ISO_DASH)
    exporter.add_layer("thin", line_weight=draft.line_width)
    exporter.add_layer("annotation", fill_color="black", line_color=None, line_weight=0)
    W, H = lay.size
    exporter.add_shape((Pos(W / 2, H / 2) * Rectangle(W, H)).edges(), layer="page")
    fr = lay.frame
    frame_box = Rectangle(fr[2] - fr[0], fr[3] - fr[1])
    exporter.add_shape(
        (Pos((fr[0] + fr[2]) / 2, (fr[1] + fr[3]) / 2) * frame_box).edges(), layer="frame"
    )
    for name, v in views.items():
        loc = Location((v.origin[0], v.origin[1], 0))
        exporter.add_shape(Compound(children=v.visible).scale(v.scale).locate(loc), layer="visible")
        if v.hidden and name != "iso":
            exporter.add_shape(
                Compound(children=v.hidden).scale(v.scale).locate(loc), layer="hidden"
            )
    if sheet.thin:
        from build123d import Edge

        exporter.add_shape(
            [Edge.make_line((a[0], a[1], 0), (b[0], b[1], 0)) for a, b in sheet.thin], layer="thin"
        )
    annotations += sheet.annotations
    annotations += _title_block(
        sheet,
        TitleInfo(
            info.project, info.slug, part, info.material, info.printer, info.revision, info.date
        ),
    )
    exporter.add_shape(annotations, layer="annotation")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    exporter.write(str(svg_path))
    png = None
    if png_path is not None:
        png = str(svg_to_png(svg_path, png_path))
    result = DrawingResult(
        part,
        str(svg_path),
        lay.page,
        lay.scale,
        lay.iso_scale,
        records,
        png,
        time.perf_counter() - started,
    )
    result.sheet = sheet  # for tests and debugging (not in as_dict)
    return result


def svg_to_png(svg_path: Path, png_path: Path, dpi: int = 150) -> Path:
    """Rasterise a drawing (resvg) for Claude and the web UI to look at."""
    import resvg_py

    data = resvg_py.svg_to_bytes(svg_path=str(svg_path), background="white", dpi=dpi)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.write_bytes(bytes(data))
    return png_path
