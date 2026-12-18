"""Show a project in OCP CAD Viewer (VS Code), spec §12.

`preview()` runs model.py the way `cad build` does but writes nothing to `output/`, and
sends two groups to the viewer (the same tree as the web scene, `cadlib.tessellate`):

    design            the parts as assembled, plus refs/<file> ghosted (reference geometry)
    print             each part in the print orientation `cad build` would choose, on the
                      bed of its printer, with build volume edges and overhangs in red;
                      placed beside the design along +X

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
            lines.append(f"  print: {item['part']} {item['orientation']} on {printer}")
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
        show(*groups, names=names, port=port)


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
    from cadlib import pipeline, tessellate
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

    from build123d import Compound

    shown = Compound([*parts.values(), *ref_shapes.values()])
    print_x0 = shown.bounding_box().max.X + tessellate.GAP_MM
    design, printing = tessellate.scene_groups(
        parts,
        {name: pl.placed for name, pl in layout.items()},
        {name: pl.overhang.face_ids for name, pl in layout.items()},
        {name: pl.printer_volume for name, pl in layout.items()},
        ref_shapes,
        print_x0=print_x0,
    )

    if layout:
        _show([design, printing], ["design", "print"], port)
    else:
        _show([design], ["design"], port)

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
