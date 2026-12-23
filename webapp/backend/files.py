"""Traversal-safe file access, upload type detection and thumbnails (spec §13.1, §13.3).

Only files inside `projects/<slug>/` are served, and only from these places: `input/`,
`output/` (except Claude run logs, which have their own endpoint), `requests/` and the
project's top-level text files. A path with `..`, a backslash, a NUL byte, an absolute path or a
symlink that leaves the project is a 400; a missing file is a 404.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from cadlib.project import (
    IMAGE_SUFFIXES,
    NOTE_SUFFIXES,
    REF_SUFFIXES,
    Project,
    _free_name,
)

TOP_LEVEL_FILES = {
    "project.yaml",
    "model.py",
    "analysis.py",
    "requirements.md",
    "changelog.md",
    "report.md",
}
SERVED_DIRS = {"input", "output", "requests", "questions", "measurements"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
THUMB_SIZE = 320
THUMB_DIR = ".thumbs"
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class UnsafePath(ValueError):
    """The path tries to leave the project (→ 400)."""


class UploadRejected(ValueError):
    """The upload is not an accepted file type, or its content contradicts its name."""


def safe_project_path(project: Project, rel: str) -> Path:
    """`rel` inside the project, checked against traversal. Does not check existence."""
    if not rel or "\x00" in rel or "\\" in rel or rel.startswith("/"):
        raise UnsafePath(f"invalid path {rel!r}")
    parts = tuple(rel.split("/"))
    if any(p in ("..", ".", "") for p in parts) or ":" in parts[0]:
        raise UnsafePath(f"invalid path {rel!r}")
    if not (
        (len(parts) == 1 and parts[0] in TOP_LEVEL_FILES)
        or (len(parts) > 1 and parts[0] in SERVED_DIRS)
    ):
        raise UnsafePath(f"{rel!r} is not a served project file")
    if parts[:2] == ("output", "runs"):
        raise UnsafePath("Claude run logs are served by /claude-runs")
    base = project.dir.resolve()
    target = (base / Path(*parts)).resolve()
    if base not in target.parents:
        raise UnsafePath(f"{rel!r} leaves the project")
    return target


# --- uploads ------------------------------------------------------------------------


@dataclass(frozen=True)
class Detected:
    kind: str  # image | ref | note
    format: str  # png, jpeg, step, stl, f3d, ...


def _is_text(head: bytes) -> bool:
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        # a multi-byte character cut at the end of the sample is still text
        if exc.start < len(head) - 4:
            return False
    return b"\x00" not in head


def detect(name: str, head: bytes, size: int) -> Detected:
    """The file type from its first bytes, checked against its extension."""
    suffix = Path(name).suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        fmt = _image_format(head)
        if fmt is None:
            raise UploadRejected(f"{name}: not an image (content does not match {suffix})")
        return Detected("image", fmt)
    if suffix in (".step", ".stp"):
        if b"ISO-10303-21" not in head[:2048]:
            raise UploadRejected(f"{name}: not a STEP file (no ISO-10303-21 header)")
        return Detected("ref", "step")
    if suffix in (".iges", ".igs"):
        if not _is_text(head) or len(head) < 80:
            raise UploadRejected(f"{name}: not an IGES file")
        return Detected("ref", "iges")
    if suffix == ".brep":
        if b"CASCADE Topology" not in head[:512] and b"DBRep_DrawableShape" not in head[:512]:
            raise UploadRejected(f"{name}: not an OpenCascade BREP file")
        return Detected("ref", "brep")
    if suffix == ".stl":
        if head.lstrip()[:5].lower() == b"solid" and _is_text(head):
            return Detected("ref", "stl")
        if len(head) >= 84:
            triangles = int.from_bytes(head[80:84], "little")
            if size == 84 + 50 * triangles:
                return Detected("ref", "stl")
        raise UploadRejected(f"{name}: not an STL file (neither ASCII nor a valid binary STL)")
    if suffix in (".f3d", ".3mf"):
        if not head.startswith(b"PK\x03\x04"):
            raise UploadRejected(f"{name}: not a {suffix} archive")
        return Detected("ref", suffix[1:])
    if suffix == ".obj":
        if not _is_text(head):
            raise UploadRejected(f"{name}: not a text OBJ file")
        return Detected("ref", "obj")
    if suffix in NOTE_SUFFIXES:
        if not _is_text(head):
            raise UploadRejected(f"{name}: not a UTF-8 text file")
        return Detected("note", suffix[1:])
    accepted = sorted(IMAGE_SUFFIXES | REF_SUFFIXES | NOTE_SUFFIXES)
    raise UploadRejected(f"{name}: unsupported file type; accepted: {' '.join(accepted)}")


def _image_format(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:2] == b"BM":
        return "bmp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heif"):
        return "heic"
    return None


def safe_file_name(name: str) -> str:
    """The base name of an uploaded file, reduced to safe characters."""
    base = PurePosixPath(name.replace("\\", "/")).name
    stem, suffix = Path(base).stem, Path(base).suffix.lower()
    stem = SAFE_NAME_RE.sub("-", stem).strip(".-_") or "upload"
    suffix = SAFE_NAME_RE.sub("", suffix)
    return f"{stem[:80]}{suffix}"


def upload_target(project: Project, detected: Detected, name: str) -> Path:
    if detected.kind == "image":
        folder = project.dir / "input" / "images"
    elif detected.kind == "ref":
        folder = project.refs_dir
    else:
        folder = project.dir / "input"
        if not (folder / "notes.md").exists():
            name = "notes.md"
    folder.mkdir(parents=True, exist_ok=True)
    return _free_name(folder, name)


def ref_note(path: Path) -> str | None:
    """What the UI should say about a reference file."""
    suffix = path.suffix.lower()
    if suffix == ".f3d":
        return "Fusion archive: export as STEP from Fusion to use it as geometry."
    if suffix in (".3mf", ".obj", ".iges", ".igs"):
        return "Stored as a reference; load_ref() reads STEP, BREP and STL only."
    if suffix == ".stl":
        return "Mesh: display and collision checks only (no booleans)."
    return None


# --- thumbnails -----------------------------------------------------------------------


def thumbnail_path(image: Path) -> Path:
    return image.parent / THUMB_DIR / f"{image.name}.png"


def ensure_thumbnail(image: Path) -> Path | None:
    """A PNG thumbnail (longest side THUMB_SIZE) next to the image, made on demand
    (HEIC too, through pillow-heif). None if Pillow cannot read the format."""
    thumb = thumbnail_path(image)
    if thumb.is_file() and thumb.stat().st_mtime >= image.stat().st_mtime:
        return thumb
    try:
        from PIL import Image, ImageOps

        from cadlib.photo import register_heif

        register_heif()

        with Image.open(image) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((THUMB_SIZE, THUMB_SIZE))
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            thumb.parent.mkdir(parents=True, exist_ok=True)
            img.save(thumb, "PNG")
    except Exception:  # noqa: BLE001 - unreadable or unsupported image: no thumbnail
        return None
    return thumb


# --- listings -------------------------------------------------------------------------


def input_listing(project: Project) -> dict:
    images_dir = project.dir / "input" / "images"
    images = []
    if images_dir.is_dir():
        for p in sorted(images_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES:
                images.append(
                    {
                        "name": p.name,
                        "path": f"input/images/{p.name}",
                        "size": p.stat().st_size,
                        "thumbnail": f"thumbs/{p.name}",
                    }
                )
    refs = [
        {
            "name": p.name,
            "path": f"input/refs/{p.name}",
            "size": p.stat().st_size,
            "format": p.suffix.lower().lstrip("."),
            "note": ref_note(p),
        }
        for p in project.refs()
    ]
    notes = project.dir / "input" / "notes.md"
    return {
        "images": images,
        "refs": refs,
        "notes": "input/notes.md" if notes.is_file() else None,
    }


def output_listing(project: Project) -> list[dict]:
    out = project.output_dir
    if not out.is_dir():
        return []
    files = []
    for p in sorted(out.rglob("*")):
        rel = p.relative_to(out)
        if not p.is_file() or rel.parts[0] in ("runs", "scratch"):
            continue
        try:
            size = p.stat().st_size
        except FileNotFoundError:  # a build is replacing output/ right now
            continue
        files.append({"path": f"output/{rel.as_posix()}", "size": size})
    return files


def zip_outputs(project: Project, target: Path) -> Path:
    """All build outputs (not the run logs) in one zip, paths relative to output/."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in output_listing(project):
            path = project.dir / item["path"]
            zf.write(path, f"{project.slug}/{item['path'][len('output/') :]}")
    return target
