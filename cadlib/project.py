"""Projects on disk: load/save, slugs, scaffolding, inbox handling, references (spec §8).

Files on disk are the only state. `project.yaml` is edited with ruamel.yaml in
round-trip mode, so comments and key order written by the owner survive.
"""

from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import inspect
import io
import shutil
import string
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cadlib import config
from cadlib.schema import ProjectFile, check_slug

TEMPLATES = Path(__file__).parent / "templates"

IMAGE_SUFFIXES = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".heic",
    ".heif",
    ".gif",
    ".bmp",
    ".tif",
    ".tiff",
}
REF_SUFFIXES = {".step", ".stp", ".stl", ".f3d", ".3mf", ".obj", ".iges", ".igs", ".brep"}
NOTE_SUFFIXES = {".md", ".txt"}
GEOMETRY_REF_SUFFIXES = {".step", ".stp", ".brep"}
MESH_REF_SUFFIXES = {".stl"}


class ProjectError(Exception):
    """A user-facing problem with a project (bad slug, missing files, invalid yaml)."""


@dataclass
class Project:
    dir: Path

    @property
    def slug(self) -> str:
        return self.dir.name

    @property
    def yaml_path(self) -> Path:
        return self.dir / "project.yaml"

    @property
    def model_path(self) -> Path:
        return self.dir / "model.py"

    @property
    def output_dir(self) -> Path:
        return self.dir / "output"

    @property
    def refs_dir(self) -> Path:
        return self.dir / "input" / "refs"

    @property
    def report_json(self) -> Path:
        return self.output_dir / "report.json"

    @property
    def report_md(self) -> Path:
        return self.dir / "report.md"

    def load(self) -> ProjectFile:
        return load_project_file(self.yaml_path)

    def refs(self) -> list[Path]:
        if not self.refs_dir.is_dir():
            return []
        return sorted(
            p for p in self.refs_dir.iterdir() if p.is_file() and p.suffix.lower() in REF_SUFFIXES
        )

    def edit(self, mutate: Callable[[Any], None]) -> ProjectFile:
        """Change project.yaml in place (round trip) and validate before writing."""
        return edit_project_file(self.yaml_path, mutate)


# --- yaml ---------------------------------------------------------------------------


def _yaml():
    from ruamel.yaml import YAML

    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 100
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def load_project_file(path: Path) -> ProjectFile:
    from pydantic import ValidationError

    if not path.is_file():
        raise ProjectError(f"{path} not found")
    try:
        data = _yaml().load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # ruamel raises several error types
        raise ProjectError(f"{path}: not valid YAML: {exc}") from exc
    try:
        project = ProjectFile.model_validate(_plain(data))
    except ValidationError as exc:
        raise ProjectError(f"{path}: {_format_validation(exc)}") from exc
    if project.slug != path.parent.name:
        raise ProjectError(f"{path}: slug {project.slug!r} does not match the folder name")
    return project


def edit_project_file(path: Path, mutate: Callable[[Any], None]) -> ProjectFile:
    from pydantic import ValidationError

    y = _yaml()
    data = y.load(path.read_text(encoding="utf-8"))
    mutate(data)
    try:
        project = ProjectFile.model_validate(_plain(data))
    except ValidationError as exc:
        raise ProjectError(f"{path}: {_format_validation(exc)}") from exc
    buf = io.StringIO()
    y.dump(data, buf)
    path.write_text(buf.getvalue(), encoding="utf-8")
    return project


def _plain(data: Any) -> Any:
    """ruamel's commented containers → plain dict/list for pydantic."""
    if isinstance(data, dict):
        return {str(k): _plain(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_plain(v) for v in data]
    return data


def _format_validation(exc) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"])
        parts.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return "; ".join(parts)


# --- finding projects ---------------------------------------------------------------


def resolve(arg: str | Path) -> Project:
    """A slug (→ projects/<slug>), or a path to a project folder or a file inside it."""
    text = str(arg)
    path = Path(text)
    candidates = []
    if path.exists():
        start = path.resolve()
        candidates += [start, *start.parents] if start.is_dir() else list(start.parents)
    for candidate in candidates:
        if (candidate / "project.yaml").is_file():
            return Project(candidate)
    if "/" not in text:
        direct = config.projects_dir() / text
        if (direct / "project.yaml").is_file():
            return Project(direct)
    raise ProjectError(f"no project found for {text!r} (looked in {config.projects_dir()})")


def list_projects(root: Path | None = None) -> list[Project]:
    root = root or config.projects_dir()
    if not root.is_dir():
        return []
    return [Project(p) for p in sorted(root.iterdir()) if (p / "project.yaml").is_file()]


def last_changed(project: Project) -> float:
    """When the project's own files last changed (model, yaml, requirements, requests, build)."""
    files = [
        project.model_path,
        project.yaml_path,
        project.dir / "requirements.md",
        project.report_json,
        *(project.dir / "requests").glob("*.md"),
    ]
    return max((f.stat().st_mtime for f in files if f.is_file()), default=0.0)


def resolve_active(arg: str | Path) -> tuple[Project, str | None]:
    """For the VS Code tasks, whose argument is the active editor's folder: its project, or,
    when that folder is not inside a project (a note, a screenshot, setup/...), the most
    recently changed project in projects/, with a note that says so (decisions D-035)."""
    try:
        return resolve(arg), None
    except ProjectError:
        projects = list_projects()
        if not projects:
            raise
        latest = max(projects, key=last_changed)
        note = (
            f"the active file is not inside a project ({arg}); "
            f"using the most recently changed project: {latest.slug}"
        )
        return latest, note


# --- scaffolding ----------------------------------------------------------------------


@dataclass
class NewProjectResult:
    project: Project
    moved: list[tuple[Path, Path]] = field(default_factory=list)


def _render(template: str, **values: str) -> str:
    return string.Template((TEMPLATES / template).read_text(encoding="utf-8")).substitute(values)


def _yaml_scalar(text: str) -> str:
    """Quote a one-line value for the project.yaml template."""
    import json

    return json.dumps(text, ensure_ascii=False)


def new_project(
    slug: str,
    *,
    name: str | None = None,
    purpose: str = "",
    material: str | None = None,
    printer: str = "auto",
    from_inbox: bool = False,
    today: dt.date | None = None,
) -> NewProjectResult:
    """Scaffold projects/<slug>. Never overwrites an existing folder."""
    try:
        check_slug(slug)
    except ValueError as exc:
        raise ProjectError(str(exc)) from exc
    materials = config.materials()
    material = material or materials.default
    if material not in materials.materials:
        raise ProjectError(f"unknown material {material!r}: choose {sorted(materials.materials)}")
    printers = config.printers()
    if printer != "auto" and printer not in printers.printers:
        raise ProjectError(
            f"unknown printer {printer!r}: choose auto or {sorted(printers.printers)}"
        )

    root = config.projects_dir()
    target = root / slug
    if target.exists():
        raise ProjectError(f"{target} already exists; choose another slug")
    name = name or slug.replace("-", " ").capitalize()
    today = today or dt.date.today()
    purpose_line = (
        purpose.strip().splitlines()[0].rstrip(".") if purpose.strip() else "TODO: purpose"
    )

    root.mkdir(parents=True, exist_ok=True)
    target.mkdir()
    for sub in ("input/images", "input/refs", "requests"):
        (target / sub).mkdir(parents=True)
    (target / "requests" / ".gitkeep").touch()
    values = {
        "name": name,
        "name_yaml": _yaml_scalar(name),
        "slug": slug,
        "date": today.isoformat(),
        "purpose": purpose.strip() or "(not given yet)",
        "purpose_yaml": _yaml_scalar(purpose.strip()),
        "purpose_line": purpose_line,
        "material": material,
        "printer": printer,
    }
    (target / "project.yaml").write_text(_render("project.yaml.tmpl", **values), encoding="utf-8")
    (target / "requirements.md").write_text(
        _render("requirements.md.tmpl", **values), encoding="utf-8"
    )
    (target / "changelog.md").write_text(_render("changelog.md.tmpl", **values), encoding="utf-8")
    (target / "model.py").write_text(_render("model.py.tmpl", **values), encoding="utf-8")
    project = Project(target)
    project.load()  # the template must validate
    result = NewProjectResult(project)
    if from_inbox:
        result.moved = import_inbox(project)
    return result


def _input_folder(project: Project, path: Path) -> Path:
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return project.dir / "input" / "images"
    if suffix in REF_SUFFIXES:
        return project.refs_dir
    return project.dir / "input"


def _free_name(folder: Path, name: str) -> Path:
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while target.exists():
        target = folder / f"{stem}-{n}{suffix}"
        n += 1
    return target


def import_inbox(project: Project, inbox: Path | None = None) -> list[tuple[Path, Path]]:
    """Move every file from inbox/ into the project's input/ folders (never overwrites)."""
    inbox = inbox or config.inbox_dir()
    moved: list[tuple[Path, Path]] = []
    if not inbox.is_dir():
        return moved
    for path in sorted(inbox.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        folder = _input_folder(project, path)
        folder.mkdir(parents=True, exist_ok=True)
        name = path.name
        if folder == project.dir / "input" and path.suffix.lower() in NOTE_SUFFIXES:
            name = "notes.md" if not (folder / "notes.md").exists() else path.name
        target = _free_name(folder, name)
        shutil.move(str(path), target)
        moved.append((path, target))
    return moved


# --- active project and reference geometry -----------------------------------------

_ACTIVE: contextvars.ContextVar[Path | None] = contextvars.ContextVar("cad_project", default=None)


@contextlib.contextmanager
def active_project(path: Path) -> Iterator[None]:
    """Set the project that `load_ref()` resolves against (used by the build worker)."""
    token = _ACTIVE.set(Path(path))
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def _caller_project_dir() -> Path | None:
    for frame_info in inspect.stack()[2:]:
        filename = frame_info.frame.f_globals.get("__file__")
        if filename and Path(filename).name == "model.py":
            return Path(filename).resolve().parent
    return None


def ref_path(name: str, project_dir: Path | None = None) -> Path:
    base = project_dir or _ACTIVE.get() or _caller_project_dir()
    if base is None:
        raise ProjectError("load_ref(): no active project; pass project_dir=")
    refs = (Path(base) / "input" / "refs").resolve()
    path = (refs / name).resolve()
    if refs not in path.parents:
        raise ProjectError(f"load_ref(): {name!r} is outside input/refs")
    if not path.is_file():
        raise ProjectError(f"load_ref(): {path} not found (reference files are not in git)")
    return path


def load_ref(name: str, project_dir: Path | None = None):
    """A reference file from input/refs as a build123d shape.

    STEP/BREP → exact geometry (usable in booleans). STL → a mesh shape for display and
    collision checks only. Fusion .f3d cannot be read: export it as STEP from Fusion.
    """
    path = ref_path(name, project_dir)
    suffix = path.suffix.lower()
    if suffix in (".step", ".stp"):
        from build123d import import_step

        return import_step(path)
    if suffix == ".brep":
        from build123d import import_brep

        return import_brep(path)
    if suffix in MESH_REF_SUFFIXES:
        from build123d import import_stl

        return import_stl(path)
    if suffix == ".f3d":
        raise ProjectError(f"{name}: export as STEP from Fusion to use it as geometry")
    raise ProjectError(f"{name}: unsupported reference format {suffix}")
