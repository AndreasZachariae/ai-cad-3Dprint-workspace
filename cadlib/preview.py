"""Show a project in OCP CAD Viewer (VS Code), spec §12.

`preview()` runs model.py the way `cad build` does but writes nothing to `output/`, and
shows each part once, as assembled (design orientation), plus two groups that can be
switched on and off in the viewer's tree:

    <part> ...        the parts, in the build's part colours
    refs/<file>       reference geometry from input/refs, ghosted
    printer/bed       the bed plate of the printer `cad build` chooses, under the parts,
    printer/volume    and its build volume (edges)

The printer comes from the same placement code as the build (`pipeline.print_layout`); the
print orientation it chooses per part is printed in the summary (the renders show it).

Entry points: `if __name__ == "__main__": show_project(__file__)` in model.py (VS Code "Run
Python File"), and `cad preview <project>` (status bar button "Preview").

The viewer must be open. OCP CAD Viewer opens it by itself when a Python file containing one
of its `autostartTriggers` is opened; the workspace settings add `from cadlib.preview import`
to that list, so opening any model.py opens the viewer.
"""

from __future__ import annotations

import contextlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VIEWER_HINT = (
    "OCP CAD Viewer is not open. Open the project's model.py (the viewer starts by itself) "
    "or run 'OCP CAD Viewer: Open viewer' from the command palette, then try again."
)


class PreviewError(Exception):
    """The preview could not be shown; the message says why and what to do."""


@dataclass
class Preview:
    slug: str
    port: int
    parts: list[str]
    refs: list[str]
    print: list[dict[str, Any]] = field(default_factory=list)  # per part, when bed=True
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "port": self.port,
            "parts": self.parts,
            "refs": self.refs,
            "print": self.print,
            "warnings": self.warnings,
        }

    def summary(self) -> str:
        lines = [f"Preview of {self.slug} in OCP CAD Viewer (port {self.port})"]
        lines.append(f"  parts: {', '.join(self.parts)}")
        lines.append(f"  refs:  {', '.join(self.refs) if self.refs else '–'}")
        for item in self.print:
            printer = item["printer"] or "no printer fits"
            lines.append(f"  print: {item['part']} on {printer}, lying on {item['orientation']}")
        lines += [f"  warning: {w}" for w in self.warnings]
        return "\n".join(lines)


def viewer_port() -> int | None:
    """Port of an open OCP CAD Viewer, or None (ocp_vscode's own discovery)."""
    from ocp_vscode.comms import get_port

    with contextlib.redirect_stdout(sys.stderr):  # keeps stdout clean for --json
        return get_port()


def _show(groups: list[Any], names: list[str], port: int) -> None:
    from ocp_vscode import show

    with contextlib.redirect_stdout(sys.stderr):
        # The XY grid through the origin (z = 0, where the parts stand), not a floor below them.
        show(*groups, names=names, port=port, axes0=True, center_grid=True)


def _printer_group(parts: dict[str, Any], layout: dict[str, Any]):
    """Bed plate (top at the parts' lowest point) and build volume of the largest printer
    the parts were assigned to, centred under the parts; None if no printer fits."""
    from build123d import Box, Compound, Pos

    from cadlib import tessellate

    volumes = [(pl.printer_volume, pl.choice.printer) for pl in layout.values()]
    volumes = [(v, pid) for v, pid in volumes if v]
    if not volumes:
        return None
    (w, d, h), printer = max(volumes, key=lambda item: item[0][0] * item[0][1] * item[0][2])
    box = Compound(list(parts.values())).bounding_box()
    x, y, z = box.center().X, box.center().Y, box.min.Z
    bed = Box(w, d, 1.0).moved(Pos(x, y, z - 0.5))
    edges = Box(w, d, h).moved(Pos(x, y, z + h / 2)).edges()
    return Compound(
        label=f"printer {printer}",
        children=[
            tessellate.labeled(bed, "bed", tessellate.BED_COLOR, 0.35),
            tessellate.labeled(Compound(edges), "volume", tessellate.VOLUME_COLOR),
        ],
    )


def _scene(
    parts: dict[str, Any], refs: dict[str, Any], layout: dict[str, Any]
) -> tuple[list[Any], list[str]]:
    """Top-level objects for the viewer tree and their names."""
    from build123d import Compound

    from cadlib import tessellate

    groups = [
        tessellate.labeled(shape, name, tessellate.part_color(i))
        for i, (name, shape) in enumerate(parts.items())
    ]
    names = list(parts)
    if refs:
        ghosts = [
            tessellate.labeled(s, n, "#9aa0a6", tessellate.REF_ALPHA) for n, s in refs.items()
        ]
        groups.append(Compound(label="refs", children=ghosts))
        names.append("refs")
    printer = _printer_group(parts, layout)
    if printer is not None:
        groups.append(printer)
        names.append("printer")
    return groups, names


def _stage_message(exc) -> str:
    from cadlib.report import error_block

    return "\n".join(error_block(exc.error))


def preview(
    target: str | Path,
    *,
    refs: bool = True,
    bed: bool = True,
    overrides: dict[str, Any] | None = None,
) -> Preview:
    """Build `target` (slug, project folder or a file in it) and show it. Raises PreviewError."""
    from cadlib import pipeline
    from cadlib.project import ProjectError, resolve

    try:
        project = resolve(target)
        pf = project.load()
    except ProjectError as exc:
        raise PreviewError(str(exc)) from exc

    port = viewer_port()
    if port is None:
        raise PreviewError(VIEWER_HINT)

    warnings: list[str] = []
    try:
        module = pipeline.load_model(project)
        _, instance, param_warnings = pipeline.resolve_params(
            module, pf, overrides or {}, project.model_path
        )
        warnings += param_warnings
        parts = pipeline.run_build(module, instance, project)
        layout, analysis_warnings = (
            pipeline.print_layout(project, pf, module, instance, parts) if bed else ({}, [])
        )
        warnings += analysis_warnings
    except pipeline.StageError as exc:
        raise PreviewError(_stage_message(exc)) from exc

    ref_shapes, ref_warnings = pipeline.load_refs(project) if refs else ({}, [])
    warnings += ref_warnings

    groups, names = _scene(parts, ref_shapes, layout)
    _show(groups, names, port)

    return Preview(
        slug=project.slug,
        port=port,
        parts=list(parts),
        refs=list(ref_shapes),
        print=[
            {"part": name, "orientation": pl.orient.name, "printer": pl.choice.printer}
            for name, pl in layout.items()
        ],
        warnings=warnings,
    )


def show_project(
    model_file: str | Path,
    *,
    refs: bool = True,
    bed: bool = True,
    overrides: dict[str, Any] | None = None,
) -> Preview:
    """For model.py's `__main__` block: show the project, or print why not and exit 2."""
    try:
        result = preview(model_file, refs=refs, bed=bed, overrides=overrides)
    except PreviewError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    print(result.summary())
    return result
