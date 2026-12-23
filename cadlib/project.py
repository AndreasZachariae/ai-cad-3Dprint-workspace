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
    """Load project.yaml, apply `mutate` to the round-trip data, validate, write.

    Only the lines that the change touches are rewritten (`minimal_yaml_edit`): ruamel
    re-wraps every long scalar it emits, so a plain dump would reformat unrelated lines.
    """
    from pydantic import ValidationError

    y = _yaml()
    original = path.read_text(encoding="utf-8")
    data = y.load(original)
    before = _dump(y, data)
    mutate(data)
    try:
        project = ProjectFile.model_validate(_plain(data))
    except ValidationError as exc:
        raise ProjectError(f"{path}: {_format_validation(exc)}") from exc
    after = _dump(y, data)
    path.write_text(minimal_yaml_edit(original, before, after), encoding="utf-8")
    return project


def _dump(y, data: Any) -> str:
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue()


def minimal_yaml_edit(original: str, before: str, after: str) -> str:
    """Apply the change between two ruamel dumps (`before` → `after`) to `original`.

    `before` is ruamel's re-emission of the unchanged `original`; it differs from it only in
    formatting (line wrapping). A three-way line merge carries just the semantic change over;
    where a changed line falls into a reformatted region, that whole region is replaced.
    Trailing spaces ruamel leaves at wrap points are dropped. The result must load to the same
    data as `after`, otherwise `after` is returned as it is (decisions D-036).
    """
    import difflib

    if before == after:
        return original
    o, a, b = (s.splitlines(keepends=True) for s in (original, before, after))
    to_orig = difflib.SequenceMatcher(None, a, o, autojunk=False).get_opcodes()
    to_after = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()

    def inside(ops, i: int) -> tuple[int, int] | None:
        """The non-equal a-range of `ops` that strictly contains boundary i (or touches it
        for an insertion), else None."""
        for tag, i1, i2, _j1, _j2 in ops:
            if tag != "equal" and i1 < i < i2:
                return i1, i2
        return None

    def mapped(ops, i: int, start: bool, with_inserts: bool) -> int:
        """Line index in the other sequence for a clean boundary i of a. A region starting
        (ending) at i begins after (ends before) the lines that only the other sequence has
        at i, unless `with_inserts` (the change's own inserted lines belong to the region)."""
        for tag, i1, i2, j1, _j2 in ops:
            if tag == "equal" and i1 < i < i2:
                return j1 + (i - i1)
        if start:
            for _tag, i1, i2, j1, _j2 in ops:
                if i1 == i and (with_inserts or i1 != i2):
                    return j1
            return len(other(ops))
        for _tag, i1, i2, _j1, j2 in reversed(ops):
            if i2 == i and (with_inserts or i1 != i2):
                return j2
        return 0

    def other(ops) -> list[str]:
        return o if ops is to_orig else b

    regions: list[list[int]] = []
    for tag, i1, i2, _j1, _j2 in to_after:
        if tag == "equal":
            continue
        lo, hi = i1, i2
        while True:  # grow until both ends are clean boundaries in both diffs
            grown = False
            for ops in (to_orig, to_after):
                for edge in (lo, hi):
                    hit = inside(ops, edge)
                    if hit and (hit[0] < lo or hit[1] > hi):
                        lo, hi, grown = min(lo, hit[0]), max(hi, hit[1]), True
            if not grown:
                break
        if regions and lo <= regions[-1][1]:
            regions[-1][1] = max(regions[-1][1], hi)
        else:
            regions.append([lo, hi])

    def merge(strip: bool) -> str:
        out: list[str] = []
        cursor = 0  # position in o
        for lo, hi in regions:
            o_lo = mapped(to_orig, lo, True, False)
            o_hi = o_lo if lo == hi else mapped(to_orig, hi, False, False)
            b_lo, b_hi = mapped(to_after, lo, True, True), mapped(to_after, hi, False, True)
            out += o[cursor:o_lo]
            new = b[b_lo:b_hi]
            out += [line.rstrip(" \t\n") + "\n" for line in new] if strip else new
            cursor = max(cursor, o_hi)
        out += o[cursor:]
        return "".join(out)

    y = _yaml()
    target = _plain(y.load(after))
    for strip in (True, False):
        merged = merge(strip)
        try:
            if _plain(y.load(merged)) == target:
                return merged
        except Exception:  # noqa: BLE001, S112 - any parse problem: try the next variant
            continue
    return after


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
    when that folder is not inside a project (a note, a screenshot, docs/...), the most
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
    words: str = "",
    today: dt.date | None = None,
    root: Path | None = None,
) -> NewProjectResult:
    """Scaffold projects/<slug> (or `root`/<slug>). Never overwrites an existing folder.

    `words`: the owner's request, verbatim; quoted in requirements.md below the purpose.
    """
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

    root = root or config.projects_dir()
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
    requirements = _render("requirements.md.tmpl", **values)
    if words.strip():
        quoted = "\n".join(f"> {ln}" if ln.strip() else ">" for ln in words.strip().splitlines())
        requirements = requirements.rstrip("\n") + "\n\nThe owner's words:\n\n" + quoted + "\n"
    (target / "requirements.md").write_text(requirements, encoding="utf-8")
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


def project_dir_of(path: Path) -> Path | None:
    """The project folder (the nearest one with a project.yaml) that contains `path`."""
    for folder in [path, *path.parents]:
        if (folder / "project.yaml").is_file():
            return folder
    return None


def _caller_project_dir() -> Path | None:
    """The project of the calling script: model.py, or any script inside a project folder
    (e.g. a scratch script in output/scratch/), so `load_ref()` works there without setup."""
    for frame_info in inspect.stack()[2:]:
        filename = frame_info.frame.f_globals.get("__file__")
        if not filename:
            continue
        path = Path(filename).resolve()
        if path.name == "model.py":
            return path.parent
        found = project_dir_of(path.parent)
        if found is not None:
            return found
    return None


def use_project(arg: str | Path) -> Project:
    """Make a project the active one for the rest of a script (scratch scripts and
    `python -c`): `load_ref()`, `load_ref_solid()` and `ref_path()` resolve against it."""
    project = resolve(arg)
    _ACTIVE.set(project.dir.resolve())
    return project


def ref_path(name: str, project_dir: Path | None = None) -> Path:
    base = project_dir or _ACTIVE.get() or _caller_project_dir()
    if base is None:
        raise ProjectError(
            "load_ref(): no active project. In a script outside the project folder call "
            "cadlib.project.use_project('<slug>') first, or pass project_dir="
        )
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


def load_ref_solid(name: str, project_dir: Path | None = None, unify: bool = True):
    """A reference mesh (STL/OBJ/3MF) as an exact build123d solid, usable in booleans.

    Each triangle becomes a planar face (coplanar ones merged with `unify`), so cut, extend
    or remix an existing printed part: `load_ref_solid("frame.stl") - Box(...)`. One body
    gives a Solid, several a Compound. The mesh must be watertight. STEP/BREP files are
    returned as they are (`load_ref`). Large meshes are slow: 25k triangles take a few
    seconds, so call it once per build.
    """
    path = ref_path(name, project_dir)
    if path.suffix.lower() in GEOMETRY_REF_SUFFIXES:
        return load_ref(name, project_dir)
    from cadlib.refs import load_mesh, mesh_solid

    return mesh_solid(load_mesh(path), unify=unify)
