"""Show a project in OCP CAD Viewer (VS Code). Minimal in M2; M5 adds bed and refs.

Used by `if __name__ == "__main__": show_project(__file__)` in model.py.
"""

from __future__ import annotations

from pathlib import Path


def show_project(model_file: str | Path) -> None:
    from cadlib import pipeline
    from cadlib.project import resolve
    from cadlib.tessellate import part_color

    project = resolve(Path(model_file).resolve())
    pf = project.load()
    module = pipeline.load_model(project)
    _, instance, warnings = pipeline.resolve_params(module, pf, {}, project.model_path)
    for warning in warnings:
        print(f"warning: {warning}")
    parts = pipeline.run_build(module, instance, project)

    from ocp_vscode import show

    show(*parts.values(), names=list(parts), colors=[part_color(i) for i in range(len(parts))])
