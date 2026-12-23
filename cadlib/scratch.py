"""Helpers for Claude's scratch scripts in `projects/<slug>/output/scratch/` (D-061).

    from cadlib.scratch import open_model

    m = open_model("herrnhuter-star", finger_width=6)  # project.yaml params, then these
    frame = m.parts["frame"]                            # build123d shapes, design orientation
    m.params.finger_width, m.measures(), m.module       # Params, measures(), model.py
    socket = load_ref_solid("socket.stl")              # refs resolve against the project

`open_model()` loads `model.py` the way `cad build` does (so `import model` and `sys.path`
tricks are not needed), applies the project's parameter overrides and the given ones,
builds the parts and makes the project the active one, so `cadlib.project.load_ref()`,
`load_ref_solid()` and `ref_path()` work for the rest of the script. Run scratch scripts
from the repository root: `python projects/<slug>/output/scratch/check.py`. `cad build`
keeps `output/scratch/`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from cadlib.project import Project, active_project, use_project


@dataclass
class Model:
    project: Project
    module: ModuleType
    params: Any  # the model's Params instance
    parts: dict[str, Any]  # part name → build123d shape (design orientation)

    def measures(self) -> dict[str, Any]:
        """The model's `measures(p, parts)` (empty when it has none)."""
        fn = getattr(self.module, "measures", None)
        if fn is None:
            return {}
        with active_project(self.project.dir):
            return dict(fn(self.params, self.parts))

    @property
    def scratch(self) -> Path:
        """`output/scratch/` of the project (created): a place for images and data."""
        folder = self.project.output_dir / "scratch"
        folder.mkdir(parents=True, exist_ok=True)
        return folder


def open_model(project: str | Path, build: bool = True, **overrides: Any) -> Model:
    """Load and build a project's model.py (slug or path). Keyword arguments override
    parameters (after `project.yaml`'s `params:`). `build=False` skips `build()`."""
    from cadlib import pipeline
    from cadlib.pipeline import StageError

    proj = use_project(project)
    try:
        module = pipeline.load_model(proj)
        _cls, params, _warnings = pipeline.resolve_params(
            module, proj.load(), dict(overrides), proj.model_path
        )
    except StageError as exc:
        err = exc.error
        raise RuntimeError(
            f"{err.get('stage')}: {err.get('type')}: {err.get('message')}\n"
            f"{err.get('traceback', '')}"
        ) from exc
    parts: dict[str, Any] = {}
    if build:
        with active_project(proj.dir):
            parts = dict(module.build(params))
    return Model(proj, module, params, parts)
