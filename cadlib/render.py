"""Off-screen PNG rendering (spec §9, renderer chosen in M1: decisions D-013).

pyvista on VTK with an EGL render window (Mesa), so it works without any X display.
M1 provides the headless setup and a smoke test used by `cad doctor`; the full
renderer (views, print bed, ghosted references, overhang colouring) arrives in M2/M3.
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
