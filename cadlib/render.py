"""Off-screen PNG rendering (spec §9, renderer chosen in M1: decisions D-013).

pyvista on VTK with an EGL render window (Mesa), so it works without any X display.

Views (orthographic): iso from front-right-top, front from -Y, top from +Z, right from +X.
`render_part()` writes `<part>_{iso,front,top,right}.png` in design orientation,
`render_print()` writes `<part>_print.png` (print orientation on the bed, overhangs red),
`render_assembly()` writes `assembly_iso.png` (all parts, references ghosted).
"""

from __future__ import annotations

import os
from pathlib import Path

# VTK otherwise tries X11 first and only falls back to EGL after a warning.
HEADLESS_ENV = {"VTK_DEFAULT_OPENGL_WINDOW": "vtkEGLRenderWindow"}


def ensure_headless() -> None:
    """Select the EGL render window. Must run before VTK creates a window."""
    for key, value in HEADLESS_ENV.items():
        os.environ.setdefault(key, value)


def smoke_test(png_path: Path) -> str:
    """Render a small part off-screen to `png_path`. Returns the VTK window class.

    Raises RuntimeError if the image is missing or blank.
    """
    ensure_headless()
    import numpy as np
    import pyvista as pv
    from build123d import Box

    part = Box(20, 10, 5)
    verts, tris = part.tessellate(0.1, 0.3)
    points = np.array([(v.X, v.Y, v.Z) for v in verts])
    faces = np.hstack([np.full((len(tris), 1), 3), np.array(tris)]).ravel()
    mesh = pv.PolyData(points, faces)

    plotter = pv.Plotter(off_screen=True, window_size=(160, 120))
    try:
        plotter.set_background("white")
        plotter.add_mesh(mesh, color="#5b8fd6")
        plotter.view_isometric()
        image = plotter.screenshot(str(png_path), return_img=True)
        window_class = plotter.ren_win.GetClassName()
    finally:
        plotter.close()

    if not png_path.is_file() or png_path.stat().st_size == 0:
        raise RuntimeError("no PNG written")
    if image is None or np.ptp(image) == 0:
        raise RuntimeError("rendered image is blank")
    return window_class


# --- project renders ------------------------------------------------------------------

VIEWS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {
    # name: (camera direction from the target, view-up)
    "iso": ((1.0, -1.0, 1.0), (0.0, 0.0, 1.0)),
    "front": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "right": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "below": ((1.0, -1.0, -0.8), (0.0, 0.0, 1.0)),
}
PART_VIEWS = ("iso", "front", "top", "right")
WINDOW = (1024, 768)
EDGE_COLOR = "#202020"
OVERHANG_COLOR = "#ff2020"
BED_COLOR = "#c8ccd2"


def _polydata(mesh):
    import numpy as np
    import pyvista as pv

    faces = np.hstack([np.full((len(mesh.triangles), 1), 3), mesh.triangles]).ravel()
    return pv.PolyData(np.asarray(mesh.vertices, dtype=float), faces)


def _add_mesh(plotter, mesh, color: str, opacity: float = 1.0, edges: bool = True) -> None:
    poly = _polydata(mesh)
    if poly.n_cells == 0:
        return
    plotter.add_mesh(poly, color=color, opacity=opacity, smooth_shading=False)
    if edges:
        clean = poly.clean()
        feature = clean.extract_feature_edges(
            feature_angle=25, boundary_edges=True, non_manifold_edges=False, manifold_edges=False
        )
        if feature.n_cells:
            plotter.add_mesh(
                feature, color=EDGE_COLOR, line_width=1.5, opacity=min(1.0, opacity * 2)
            )


def _plotter():
    ensure_headless()
    import pyvista as pv

    plotter = pv.Plotter(off_screen=True, window_size=WINDOW)
    plotter.set_background("white")
    return plotter


def _fit(plotter, view: str, points, aspect: float | None = None) -> None:
    """Point the orthographic camera along `view` and fit `points` tightly."""
    import numpy as np

    direction, up = VIEWS[view]
    d = np.asarray(direction, dtype=float)
    d /= np.linalg.norm(d)
    u = np.asarray(up, dtype=float)
    u = u - d * (u @ d)
    u /= np.linalg.norm(u)
    r = np.cross(u, d)
    pts = np.asarray(points, dtype=float)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    center = (lo + hi) / 2
    corners = np.array(
        [[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    )
    rel = corners - center
    half_w = np.abs(rel @ r).max()
    half_h = np.abs(rel @ u).max()
    if aspect is None:
        width, height = plotter.window_size
        aspect = width / height
    size = float(np.linalg.norm(hi - lo)) or 1.0
    camera = plotter.camera
    camera.focal_point = tuple(center)
    camera.position = tuple(center + d * size * 3)
    camera.up = tuple(u)
    camera.parallel_projection = True
    camera.parallel_scale = max(half_h, half_w / aspect, 1e-3) * 1.15
    plotter.reset_camera_clipping_range()


def _shoot(plotter, path: Path) -> Path:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        plotter.screenshot(str(path))
    finally:
        plotter.close()
    return path


def _title(plotter, text: str) -> None:
    plotter.add_text(text, position="upper_left", font_size=10, color="black")


def _dims(mesh) -> str:
    import numpy as np

    if len(mesh.vertices) == 0:
        return "empty"
    span = np.ptp(mesh.vertices, axis=0)
    return " × ".join(f"{v:.1f}" for v in span) + " mm"


def render_part(mesh, name: str, color: str, out_dir: Path, views: list[str]) -> list[Path]:
    paths = []
    for view in views:
        plotter = _plotter()
        _add_mesh(plotter, mesh, color)
        _title(plotter, f"{name} - {view} - {_dims(mesh)}")
        _fit(plotter, view, mesh.vertices)
        paths.append(_shoot(plotter, out_dir / f"{name}_{view}.png"))
    return paths


def render_print(
    placed_mesh,
    overhang_mask,
    name: str,
    color: str,
    bed_mm: tuple[float, float] | None,
    path: Path,
) -> Path:
    """Two panels: on the bed from above, and from below with overhangs in red."""
    import numpy as np
    import pyvista as pv

    from cadlib.mesh import Mesh

    ensure_headless()
    plotter = pv.Plotter(off_screen=True, window_size=(WINDOW[0] * 2, WINDOW[1]), shape=(1, 2))
    plotter.set_background("white")
    over = None
    if overhang_mask is not None and np.any(overhang_mask):
        over = Mesh(
            placed_mesh.vertices,
            placed_mesh.triangles[overhang_mask],
            placed_mesh.face_ids[overhang_mask],
        )
    pts = placed_mesh.vertices
    for col, view in ((0, "iso"), (1, "below")):
        plotter.subplot(0, col)
        _add_mesh(plotter, placed_mesh, color)
        if over is not None:
            plotter.add_mesh(_polydata(over), color=OVERHANG_COLOR)
        if bed_mm and col == 0:
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            size = max(hi[0] - lo[0], hi[1] - lo[1]) * 1.6
            bed = pv.Plane(
                center=(0, 0, -0.05),
                direction=(0, 0, 1),
                i_size=min(bed_mm[0], size),
                j_size=min(bed_mm[1], size),
            )
            plotter.add_mesh(bed, color=BED_COLOR, opacity=0.6)
        if col == 1:
            plotter.add_light(pv.Light(light_type="headlight", intensity=0.7))
        label = "on the bed" if col == 0 else "from below, red: overhang"
        _title(plotter, f"{name} - print orientation - {_dims(placed_mesh)} - {label}")
        _fit(plotter, view, pts, aspect=WINDOW[0] / WINDOW[1])
    return _shoot(plotter, path)


SHEET_SIZE = (1568, 1176)  # one image at the size a model reads without downscaling
SHEET_TITLE_PX = 34  # the title band at the top of each render, replaced by a tile label


def _trim(image, pad: int = 12):
    """Crop the white margin around the drawn part."""
    from PIL import Image, ImageChops

    rgb = image.convert("RGB")
    box = ImageChops.difference(rgb, Image.new("RGB", rgb.size, "white")).getbbox()
    if not box:
        return rgb
    left, top, right, bottom = box
    return rgb.crop(
        (
            max(0, left - pad),
            max(0, top - pad),
            min(rgb.width, right + pad),
            min(rgb.height, bottom + pad),
        )
    )


def review_sheet(
    name: str,
    size_mm,
    orientation: str,
    renders: dict[str, Path],
    path: Path,
    title: str | None = None,
) -> Path | None:
    """All views of a part in one PNG, for reviewing a build with one image read.

    `renders` maps iso/front/top/right/print to the PNGs written by `render_part()` and
    `render_print()`; missing views are left out. The print render's two panels (on the
    bed; from below with overhangs in red) become two tiles. Returns `path`, or None when
    there is nothing to show.
    """
    from PIL import Image, ImageDraw, ImageFont

    tiles = []
    labels = {
        "iso": "iso",
        "front": "front (from -Y)",
        "top": "top (from +Z)",
        "right": "right (from +X)",
    }
    for view in ("iso", "front", "top", "right"):
        if view in renders and renders[view].is_file():
            tiles.append((labels[view], Image.open(renders[view])))
    if "print" in renders and renders["print"].is_file():
        both = Image.open(renders["print"])
        half = both.width // 2
        tiles.append((f"print ({orientation}): on the bed", both.crop((0, 0, half, both.height))))
        tiles.append(
            ("print: from below, red = overhang", both.crop((half, 0, both.width, both.height)))
        )
    if not tiles:
        return None
    width, height = SHEET_SIZE
    head = SHEET_TITLE_PX
    cols = 3 if len(tiles) > 4 else 2
    rows = -(-len(tiles) // cols)
    tw, th = width // cols, (height - head) // rows
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    big, small = ImageFont.load_default(size=22), ImageFont.load_default(size=18)
    size = " x ".join(f"{v:.1f}" for v in size_mm)  # the default font has no "×"
    title = title or f"{name}: {size} mm (design) - all views"
    draw.text((10, 6), title, fill="black", font=big)
    for i, (label, image) in enumerate(tiles):
        x, y = (i % cols) * tw, head + (i // cols) * th
        body = _trim(image.crop((0, SHEET_TITLE_PX, image.width, image.height)))
        body.thumbnail((tw - 10, th - 32), Image.LANCZOS)
        sheet.paste(body, (x + (tw - body.width) // 2, y + 26 + (th - 26 - body.height) // 2))
        draw.text((x + 8, y + 4), label, fill="black", font=small)
        draw.rectangle((x, y, x + tw - 1, y + th - 1), outline="#c8c8c8")
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, optimize=True)
    return path


def render_assembly(meshes: list[tuple[str, object, str]], refs: list[object], path: Path) -> Path:
    plotter = _plotter()
    for _name, mesh, color in meshes:
        _add_mesh(plotter, mesh, color)
    for ref in refs:
        _add_mesh(plotter, ref, "#9aa0a6", opacity=0.25, edges=False)
    names = ", ".join(n for n, _, _ in meshes)
    _title(plotter, f"assembly - {names}")
    import numpy as np

    points = [m.vertices for _, m, _ in meshes if len(m.vertices)] or [np.zeros((1, 3))]
    _fit(plotter, "iso", np.vstack(points))
    return _shoot(plotter, path)
