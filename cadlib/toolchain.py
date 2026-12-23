"""Toolchain lock, offline docs, vendored skills and `cad doctor` (spec §7).

The CAD toolchain is one versioned unit: Python pins (pyproject.toml), the VS Code
extension (devcontainer.json), three-cad-viewer (npm), the vendored skills and the
offline docs. `toolchain/toolchain.lock.json` records the verified state, and
`cad doctor` checks that everything on disk and in the venv still matches it.

`cad toolchain upgrade` (cadlib.upgrade) bumps pins and writes the lock only after the
golden regression suite passes; otherwise it rolls back.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import datetime as dt
import fnmatch
import hashlib
import importlib
import importlib.metadata
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "toolchain" / "toolchain.lock.json"
DOCS_DIR = ROOT / "toolchain" / "docs"
THIRD_PARTY_DIR = ROOT / "toolchain" / "third_party"
SKILLS_DIR = ROOT / ".claude" / "skills"
API_INDEX = DOCS_DIR / "build123d-api-index.md"
MCP_CONFIG = ROOT / ".mcp.json"
DEVCONTAINER = ROOT / ".devcontainer" / "devcontainer.json"
FRONTEND_PACKAGE = ROOT / "webapp" / "frontend" / "package.json"
VSCODE_EXTENSIONS_DIR = Path.home() / ".vscode-server" / "extensions"

LOCK_SCHEMA = 1
MCP_SERVER = "build123d-mcp"

# Python packages that are not pinned directly but must not drift unnoticed
# (OCP kernel and VTK; the renderer depends on VTK's EGL window).
PY_TRANSITIVE = ("cadquery-ocp-novtk", "vtk")

# VS Code extensions that belong to the toolchain lock, with the Python package whose version
# they must equal (D-011, D-016). Every other `@version` pin in devcontainer.json is an editor
# extension: `cad doctor` checks it against the pin, the lock does not record it (D-035).
TOOLCHAIN_EXTENSIONS = {"bernhard-42.ocp-cad-viewer": "ocp-vscode"}

# npm pins live here until webapp/frontend/package.json exists (M7), then there.
NPM_PINS = {"three-cad-viewer": "5.2.2"}

# Skills installed from build123d-mcp with its own installer (decisions D-015).
# "drawing" is deprecated upstream (moved to draftwright) and is not installed.
B123D_SKILLS = ("modeling", "edit", "repair")

# text-to-cad reference docs adopted as references, not as a skill (decisions D-015).
TEXT_TO_CAD = {
    "repo": "earthtojake/text-to-cad",
    "commit": "5ee29e3b846ac38c213a012f77926c92edc8de8a",
    "version": "0.11.30",
    "license": "MIT",
    "files": {
        "skills/cad/LICENSE": "LICENSE",
        "skills/cad/references/build123d-modeling.md": "references/build123d-modeling.md",
        "skills/cad/references/positioning.md": "references/positioning.md",
        "skills/cad/references/manufacturing-printing.md": "references/manufacturing-printing.md",
    },
}

TEXT_SUFFIXES = (".rst", ".md", ".py", ".txt")


@dataclasses.dataclass(frozen=True)
class DocSource:
    """Docs of one component, vendored from its git tag (spec §7.2)."""

    name: str
    repo: str
    include: tuple[str, ...]
    npm: bool = False  # version comes from NPM_PINS, not from the venv

    def version(self) -> str:
        if self.npm:
            return npm_pins()[self.name]
        return importlib.metadata.version(self.name)

    def dirname(self, version: str | None = None) -> str:
        return f"{self.name}-{version or self.version()}"


_SPHINX_DOCS = ("README.md", "LICENSE", "docs/*", "examples/*")

DOC_SOURCES = (
    DocSource("build123d", "build123d/build123d", _SPHINX_DOCS),
    DocSource("bd_warehouse", "build123d/bd_warehouse", _SPHINX_DOCS),
    DocSource(
        "build123d-mcp",
        "pzfreo/build123d-mcp",
        (
            "README.md",
            "llms.md",
            "LICENSE",
            "CHANGELOG.md",
            "default_prompt.md",
            "docs/live-viewer.md",
            "src/build123d_mcp/skills/*",
        ),
    ),
    DocSource(
        "ocp_vscode", "bernhard-42/vscode-ocp-cad-viewer", ("README.md", "LICENSE", "CHANGELOG.md")
    ),
    DocSource(
        "three-cad-viewer",
        "bernhard-42/three-cad-viewer",
        ("Readme.md", "LICENSE", "Data Format.md", "Changes.md"),
        npm=True,
    ),
)


# --------------------------------------------------------------------------- helpers


def normalize(name: str) -> str:
    """PEP 503 normalized distribution name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hash(directory: Path) -> tuple[int, str]:
    """(file count, sha256 over sorted relative paths and file hashes)."""
    digest = hashlib.sha256()
    files = sorted(p for p in directory.rglob("*") if p.is_file())
    for path in files:
        rel = path.relative_to(directory).as_posix()
        digest.update(f"{rel}\0{sha256_file(path)}\n".encode())
    return len(files), digest.hexdigest()


def _fetch(url: str, timeout: float = 120) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "cadlib-toolchain"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def pyproject_pins() -> dict[str, str]:
    """Exact `name==version` pins from [project].dependencies."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    pins: dict[str, str] = {}
    for dep in data["project"]["dependencies"]:
        match = re.fullmatch(r"\s*([A-Za-z0-9_.\-]+)\s*==\s*([^\s;,]+)\s*", dep)
        if match:
            pins[normalize(match.group(1))] = match.group(2)
    return pins


def installed_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def devcontainer_extension_pins() -> dict[str, str]:
    """`publisher.name@version` entries from devcontainer.json (JSONC, so regex)."""
    text = DEVCONTAINER.read_text()
    return dict(re.findall(r'"([a-z0-9-]+\.[a-z0-9-]+)@(\d+\.\d+\.\d+)"', text))


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", text)[:3])


def vscode_server_version() -> tuple[int, ...] | None:
    """Version of the VS Code server in the container (= the host's VS Code), if known."""
    versions = []
    for package in (VSCODE_EXTENSIONS_DIR.parent / "bin").glob("*/package.json"):
        try:
            versions.append(_version_tuple(json.loads(package.read_text())["version"]))
        except (OSError, ValueError, KeyError):
            continue
    return max(versions) if versions else None


def _runs_on(extension_dir: Path, server: tuple[int, ...] | None) -> bool:
    """False if the extension's `engines.vscode` needs a newer VS Code than `server`.

    VS Code does not load such a version (it logs "Extension is not compatible") and keeps
    running the older one, but auto-update can still put it on disk (decisions D-035).
    """
    if server is None:
        return True
    try:
        engine = json.loads((extension_dir / "package.json").read_text())["engines"]["vscode"]
    except (OSError, ValueError, KeyError):
        return True
    needed = _version_tuple(engine)
    return not needed or needed <= server


def installed_vscode_extension(ext_id: str) -> str | None | bool:
    """Version VS Code runs (newest installed that fits the server), None if missing,
    False if VS Code is not attached."""
    if not VSCODE_EXTENSIONS_DIR.is_dir():
        return False
    server = vscode_server_version()
    versions = []
    for entry in VSCODE_EXTENSIONS_DIR.iterdir():
        match = re.fullmatch(re.escape(ext_id) + r"-(\d+\.\d+\.\d+)(?:-.*)?", entry.name)
        if match and _runs_on(entry, server):
            versions.append(match.group(1))
    if not versions:
        return None
    return max(versions, key=_version_tuple)


VSCODE_LOGS_DIR = Path.home() / ".vscode-server" / "data" / "logs"


def vscode_activation_error(ext_id: str) -> str | None:
    """Activation error of `ext_id` in the newest extension host log, if any."""
    logs = sorted(
        VSCODE_LOGS_DIR.glob("*/exthost*/remoteexthost.log"), key=lambda p: p.stat().st_mtime
    )
    if not logs:
        return None
    lines = logs[-1].read_text(errors="replace").splitlines()
    marker = f"Activating extension {ext_id} failed"
    for i, line in enumerate(lines):
        if marker in line:
            detail = lines[i + 1] if i + 1 < len(lines) else line
            return detail.split("] ", 1)[-1][:140]
    return None


def npm_pins() -> dict[str, str]:
    if FRONTEND_PACKAGE.is_file():
        deps = json.loads(FRONTEND_PACKAGE.read_text()).get("dependencies", {})
        return {name: deps.get(name, "missing") for name in NPM_PINS}
    return dict(NPM_PINS)


def mcp_command() -> tuple[str, list[str], dict[str, str]]:
    """The build123d-mcp launch command from .mcp.json, with ${VAR:-default} expanded."""
    server = json.loads(MCP_CONFIG.read_text())["mcpServers"][MCP_SERVER]

    def expand(value: str) -> str:
        def repl(m: re.Match[str]) -> str:
            return os.environ.get(m.group(1)) or (m.group(3) or "")

        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:-([^}]*))?\}", repl, value)

    env = {k: expand(v) for k, v in server.get("env", {}).items()}
    return server["command"], [expand(a) for a in server.get("args", [])], env


def vendored_files() -> list[Path]:
    """Every vendored skill/reference file whose hash is locked."""
    files: list[Path] = []
    for skill in sorted(SKILLS_DIR.glob("b123d-*")):
        files += sorted(p for p in skill.rglob("*") if p.is_file())
    if THIRD_PARTY_DIR.is_dir():
        files += sorted(p for p in THIRD_PARTY_DIR.rglob("*") if p.is_file())
    return files


# --------------------------------------------------------------------------- docs


def _safe_member_path(name: str) -> PurePosixPath | None:
    """Path inside the archive without its top-level folder, or None if unsafe."""
    parts = PurePosixPath(name).parts
    if len(parts) < 2 or any(p in ("..", "") for p in parts) or name.startswith("/"):
        return None
    return PurePosixPath(*parts[1:])


def _wanted(rel: PurePosixPath, include: tuple[str, ...]) -> bool:
    text = rel.as_posix()
    if not any(fnmatch.fnmatchcase(text, pattern) for pattern in include):
        return False
    return rel.suffix in TEXT_SUFFIXES or rel.name.startswith("LICENSE")


def vendor_docs(source: DocSource, log: Callable[[str], None] = print) -> dict:
    """Download the component's docs at its git tag into toolchain/docs/<name>-<version>/."""
    version = source.version()
    tag = f"v{version}"
    url = f"https://codeload.github.com/{source.repo}/tar.gz/refs/tags/{tag}"
    log(f"docs  {source.name} {version}: {url}")
    archive = tarfile.open(fileobj=io.BytesIO(_fetch(url)), mode="r:gz")
    commit = archive.pax_headers.get("comment", "")  # git archive stores the commit id

    target = DOCS_DIR / source.dirname(version)
    # Remove this component's docs for other versions ("build123d-*" must not match
    # "build123d-mcp-*", so match "<name>-<version>" exactly).
    own_version_dir = re.compile(re.escape(source.name) + r"-\d+(\.\d+)*")
    for old in DOCS_DIR.glob(f"{source.name}-*"):
        if old.is_dir() and own_version_dir.fullmatch(old.name):
            shutil.rmtree(old)
    target.mkdir(parents=True)

    count = 0
    for member in archive.getmembers():
        if not member.isfile():
            continue
        rel = _safe_member_path(member.name)
        if rel is None or not _wanted(rel, source.include):
            continue
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        extracted = archive.extractfile(member)
        if extracted is None:
            continue
        dest.write_bytes(extracted.read())
        count += 1

    (target / "SOURCE.md").write_text(
        f"# {source.name} {version} — vendored docs\n\n"
        f"- Source: https://github.com/{source.repo}\n"
        f"- Tag: `{tag}`\n"
        f"- Commit: `{commit}`\n"
        f"- Files: text only ({', '.join(TEXT_SUFFIXES)}, LICENSE); images are left out.\n"
        f"- Included paths: {', '.join(f'`{p}`' for p in source.include)}\n\n"
        "Generated by `cad toolchain docs`. Do not edit; re-run the command instead.\n"
        "The license of the upstream project applies to these files (see LICENSE).\n"
    )
    files, digest = tree_hash(target)
    log(f"      {count} files -> {target.relative_to(ROOT)}")
    return {
        "component": source.name,
        "version": version,
        "source": f"https://github.com/{source.repo}",
        "ref": tag,
        "commit": commit,
        "files": files,
        "sha256": digest,
    }


def write_api_index(log: Callable[[str], None] = print) -> Path:
    from cadlib import apiindex

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    API_INDEX.write_text(apiindex.generate("build123d"))
    log(f"docs  generated {API_INDEX.relative_to(ROOT)}")
    return API_INDEX


def vendor_all_docs(log: Callable[[str], None] = print) -> None:
    for source in DOC_SOURCES:
        vendor_docs(source, log)
    write_api_index(log)


def docs_state() -> dict:
    """Lock entries for the docs currently on disk (for the installed versions)."""
    state: dict = {}
    for source in DOC_SOURCES:
        directory = DOCS_DIR / source.dirname()
        if not directory.is_dir():
            continue
        source_md = (directory / "SOURCE.md").read_text()
        commit = re.search(r"Commit: `([0-9a-f]*)`", source_md)
        files, digest = tree_hash(directory)
        state[directory.name] = {
            "component": source.name,
            "version": source.version(),
            "source": f"https://github.com/{source.repo}",
            "ref": f"v{source.version()}",
            "commit": commit.group(1) if commit else "",
            "files": files,
            "sha256": digest,
        }
    if API_INDEX.is_file():
        state[API_INDEX.name] = {
            "component": "build123d",
            "version": importlib.metadata.version("build123d"),
            "generated": True,
            "sha256": sha256_file(API_INDEX),
        }
    return state


# --------------------------------------------------------------------------- skills


def install_skills(log: Callable[[str], None] = print) -> None:
    """Install the vendored skills and references with provenance (spec §7.1)."""
    from build123d_mcp.tools.install_skill import install_skill

    mcp_version = importlib.metadata.version("build123d-mcp")
    with contextlib.chdir(ROOT):
        for skill in B123D_SKILLS:
            result = install_skill(target="claude", force=True, skill=skill)
            log(f"skill {skill}: {result.splitlines()[0] if result else 'installed'}")

    dist = importlib.metadata.distribution("build123d-mcp")
    license_file = next(
        (f for f in dist.files or [] if f.name == "LICENSE" and "licenses" in f.parts), None
    )
    target = THIRD_PARTY_DIR / "build123d-mcp"
    target.mkdir(parents=True, exist_ok=True)
    if license_file is not None:
        shutil.copyfile(Path(str(dist.locate_file(license_file))), target / "LICENSE")
    skills = ", ".join(f"`.claude/skills/b123d-{s}/`" for s in B123D_SKILLS)
    (target / "PROVENANCE.md").write_text(
        f"# build123d-mcp {mcp_version} skills\n\n"
        f"- Source: https://github.com/pzfreo/build123d-mcp (tag `v{mcp_version}`), "
        f"installed from the PyPI wheel `build123d-mcp=={mcp_version}`\n"
        "- License: Apache-2.0 (LICENSE in this folder)\n"
        f"- Installed: {skills}\n"
        "- Installer: build123d-mcp's own `install_skill` (target `claude`, force), run by\n"
        "  `cad toolchain skills`. Not installed: `drawing` (deprecated upstream, moved to\n"
        "  draftwright).\n"
        "- Hashes: `toolchain/toolchain.lock.json` (`vendored`). Do not edit the skills by hand.\n"
    )
    log(f"skill provenance -> {target.relative_to(ROOT)}")

    ttc = TEXT_TO_CAD
    target = THIRD_PARTY_DIR / "text-to-cad"
    if target.exists():
        shutil.rmtree(target)
    for upstream, local in ttc["files"].items():
        url = f"https://raw.githubusercontent.com/{ttc['repo']}/{ttc['commit']}/{upstream}"
        dest = target / local
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(_fetch(url))
    listing = "\n".join(f"  - `{up}` -> `{local}`" for up, local in ttc["files"].items())
    (target / "PROVENANCE.md").write_text(
        f"# text-to-cad {ttc['version']} references\n\n"
        f"- Source: https://github.com/{ttc['repo']} at commit `{ttc['commit']}`\n"
        f"  (text-to-cad {ttc['version']}; it pins build123d >=0.13,<0.14)\n"
        f"- License: {ttc['license']} (LICENSE in this folder)\n"
        f"- Files:\n{listing}\n"
        "- Adopted as reference reading only, not as a skill (decisions D-015). Commands such\n"
        "  as `cad model ...` or `from cad import model` in these files belong to text-to-cad's\n"
        "  own `cad` tool, not to this repo's `cad` CLI.\n"
        "- Installed by `cad toolchain skills`. Hashes: `toolchain/toolchain.lock.json`.\n"
    )
    log(f"refs  text-to-cad {ttc['commit'][:12]} -> {target.relative_to(ROOT)}")


# --------------------------------------------------------------------------- lock


def read_lock() -> dict:
    return json.loads(LOCK_PATH.read_text())


def build_lock() -> dict:
    """Lock data for the current, verified state. Raises if pins and venv disagree."""
    pins = pyproject_pins()
    mismatched = {
        n: (v, installed_version(n)) for n, v in pins.items() if installed_version(n) != v
    }
    if mismatched:
        raise RuntimeError(f"installed versions differ from pyproject pins: {mismatched}")

    previous = read_lock() if LOCK_PATH.is_file() else {}
    renderer = previous.get("renderer") or {
        "package": "pyvista",
        "window": "vtkEGLRenderWindow",
        "decision": "D-013",
    }
    return {
        "schema": LOCK_SCHEMA,
        "updated": dt.date.today().isoformat(),
        "python": dict(sorted(pins.items())),
        "python_transitive": {n: installed_version(n) for n in PY_TRANSITIVE},
        "npm": npm_pins(),
        "vscode_extensions": {
            ext: version
            for ext, version in devcontainer_extension_pins().items()
            if ext in TOOLCHAIN_EXTENSIONS
        },
        "mcp": {
            "server": MCP_SERVER,
            "version": pins[normalize(MCP_SERVER)],
            "build123d": pins["build123d"],
        },
        "renderer": renderer,
        "vendored": {p.relative_to(ROOT).as_posix(): sha256_file(p) for p in vendored_files()},
        "docs": docs_state(),
        "golden_regression": previous.get(
            "golden_regression",
            {"date": None, "result": "not run yet: `cad toolchain golden`"},
        ),
    }


def write_lock() -> Path:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.write_text(json.dumps(build_lock(), indent=2) + "\n")
    return LOCK_PATH


def golden_regression(log: Callable[[str], None] = print) -> tuple[bool, dict]:
    """Build every golden example against expected.json (spec §7.3, §15).

    Runs the pytest golden test in a subprocess, so it uses the packages installed right now
    (also right after an upgrade re-synced the venv). Returns (passed, lock entry).
    """
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
           "tests/test_build.py::test_golden_example"]  # fmt: skip
    log("$ " + " ".join(cmd[2:]))
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=900)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    tail = (lines[-1] if lines else result.stderr.strip()[-200:]).strip("= ")
    passed = result.returncode == 0
    if not passed:
        for line in lines[-30:]:
            log(line)
    log(f"golden regression {'passed' if passed else 'FAILED'}: {tail}")
    importlib.invalidate_caches()
    entry = {
        "date": dt.date.today().isoformat(),
        "result": tail if passed else f"FAILED: {tail}",
        "examples": sorted(p.parent.name for p in (ROOT / "examples").glob("*/expected.json")),
        "build123d": installed_version("build123d"),
    }
    return passed, entry


def run_golden(log: Callable[[str], None] = print, record: bool = True) -> bool:
    """`cad toolchain golden`: run the golden regression and record it in the lock.

    Only the lock's `golden_regression` entry changes; pins, hashes and docs stay as they are.
    """
    passed, entry = golden_regression(log)
    if record and LOCK_PATH.is_file():
        lock = read_lock()
        lock["golden_regression"] = entry
        LOCK_PATH.write_text(json.dumps(lock, indent=2) + "\n")
        log(f"recorded in {LOCK_PATH.relative_to(ROOT)}")
    return passed


# --------------------------------------------------------------------------- doctor


@dataclasses.dataclass
class Check:
    status: str  # "ok" | "FAIL" | "skip"
    message: str
    fix: str = ""

    def line(self) -> str:
        text = f"{self.status:<5} {self.message}"
        return f"{text} -> {self.fix}" if self.fix else text


def _ok(msg: str) -> Check:
    return Check("ok", msg)


def _fail(msg: str, fix: str) -> Check:
    return Check("FAIL", msg, fix)


def _skip(msg: str) -> Check:
    return Check("skip", msg)


def check_container() -> list[Check]:
    if os.environ.get("CAD_WORKSPACE_CONTAINER") == "1":
        return [_ok("running inside the devcontainer")]
    return [_fail("not inside the devcontainer", "Reopen in Container")]


IMAGE_CONFIG_DIR = Path("/etc/cad-container")  # the Dockerfile copies its config here (D-063)
IMAGE_DEPS_DIR = Path("/tmp/cad-deps")  # pyproject.toml + uv.lock the image venv came from
REBUILD = "Dev Containers: Rebuild Container (or .devcontainer/container.sh rebuild on the host)"


def check_image(
    config_dir: Path = IMAGE_CONFIG_DIR, deps_dir: Path = IMAGE_DEPS_DIR, root: Path = ROOT
) -> list[Check]:
    """Was this container built from the current .devcontainer/ files? Answers whether a
    "rebuild" prompt is real (D-063)."""
    checks: list[Check] = []
    if not config_dir.is_dir():
        checks.append(
            _skip(
                "container config record missing (image older than D-063; the next rebuild adds it)"
            )
        )
    else:
        changed = [
            name
            for name in ("Dockerfile", "devcontainer.json")
            if not (config_dir / name).is_file()
            or (config_dir / name).read_bytes() != (root / ".devcontainer" / name).read_bytes()
        ]
        if changed:
            checks.append(
                _fail(
                    f".devcontainer/{', '.join(changed)} changed after this container was built",
                    REBUILD,
                )
            )
        else:
            checks.append(
                _ok(
                    "container built from the current .devcontainer/Dockerfile and "
                    "devcontainer.json: no rebuild needed"
                )
            )
    image_lock = deps_dir / "uv.lock"
    if image_lock.is_file() and (root / "uv.lock").is_file():
        if image_lock.read_bytes() == (root / "uv.lock").read_bytes():
            checks.append(_ok("image venv built from the current uv.lock"))
        else:
            checks.append(
                _ok(
                    "image venv built from an older uv.lock; post-create's `uv sync` added the rest"
                )
            )
    return checks


def check_venv_sync(root: Path = ROOT, timeout: float = 60) -> list[Check]:
    """Every package of uv.lock installed at its locked version, nothing missing (D-063)."""
    uv = shutil.which("uv")
    if uv is None:
        return [_skip("uv not found: venv not compared with uv.lock")]
    env = dict(os.environ)
    env.setdefault("UV_PROJECT_ENVIRONMENT", str(Path(sys.prefix)))
    try:
        proc = subprocess.run(
            [uv, "sync", "--frozen", "--check"],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=root,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return [_fail("`uv sync --frozen --check` timed out", "uv sync --frozen")]
    output = (proc.stdout + proc.stderr).strip()
    counted = re.search(r"Checked (\d+) packages", output)
    if proc.returncode == 0:
        n = f" (all {counted.group(1)} packages)" if counted else ""
        return [_ok(f"venv matches uv.lock{n}")]
    changes = [ln.strip() for ln in output.splitlines() if ln.strip()[:2] in ("+ ", "- ", "~ ")]
    shown = ", ".join(changes[:6]) + (f", … {len(changes) - 6} more" if len(changes) > 6 else "")
    return [_fail(f"venv differs from uv.lock: {shown or output[-200:]}", "uv sync --frozen")]


# Imported and exercised in a fresh interpreter: the packages Claude's own analysis relies on
# (photos, reference meshes, datasheets, numerics; D-061, D-062).
ANALYSIS_PROBE = """
import numpy as np, cv2, skimage, scipy, sympy, sklearn, shapely, networkx, rtree, manifold3d
import trimesh, pypdfium2, pillow_heif
from PIL import Image
pillow_heif.register_heif_opener()
square = np.zeros((60, 60), np.uint8); square[20:40, 20:40] = 255
assert len(cv2.findContours(square, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]) == 1
assert len(trimesh.creation.box((10, 10, 10)).section([0, 0, 1], [0, 0, 0]).discrete) == 1
print(f"cv2 {cv2.__version__}, skimage {skimage.__version__}, trimesh {trimesh.__version__}")
"""


def check_analysis(timeout: float = 120) -> list[Check]:
    try:
        proc = subprocess.run(
            [sys.executable, "-c", ANALYSIS_PROBE],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=ROOT,
        )
    except subprocess.TimeoutExpired:
        return [_fail("analysis packages: import timed out", "uv sync --frozen")]
    if proc.returncode != 0:
        last = (proc.stderr.strip().splitlines() or ["?"])[-1]
        return [_fail(f"analysis packages do not work ({last[:140]})", "uv sync --frozen")]
    return [_ok(f"photo and mesh analysis packages work ({proc.stdout.strip()})")]


def check_versions(lock: dict) -> list[Check]:
    checks: list[Check] = []
    pins = pyproject_pins()
    fix_pin = "restore the pin from toolchain.lock.json (upgrades: /cad-toolchain upgrade)"
    for name, locked in lock["python"].items():
        pinned = pins.get(name)
        installed = installed_version(name)
        if pinned != locked:
            checks.append(
                _fail(f"pyproject.toml pins {name}=={pinned}, lock says {locked}", fix_pin)
            )
        elif installed != locked:
            checks.append(
                _fail(f"{name} {installed} installed, lock says {locked}", "uv sync --frozen")
            )
        else:
            checks.append(_ok(f"{name} {locked}"))
    for name in sorted(set(pins) - set(lock["python"])):
        checks.append(_fail(f"pyproject.toml pins {name} but the lock does not know it", fix_pin))
    for name, locked in lock.get("python_transitive", {}).items():
        installed = installed_version(name)
        if installed != locked:
            checks.append(
                _fail(f"{name} {installed} installed, lock says {locked}", "uv sync --frozen")
            )
        else:
            checks.append(_ok(f"{name} {locked} (transitive)"))
    return checks


def check_extensions(lock: dict) -> list[Check]:
    checks: list[Check] = []
    pinned = devcontainer_extension_pins()
    for ext, locked in lock["vscode_extensions"].items():
        if pinned.get(ext) != locked:
            checks.append(
                _fail(
                    f"devcontainer.json pins {ext}@{pinned.get(ext)}, lock says {locked}",
                    "restore the pin in .devcontainer/devcontainer.json",
                )
            )
            continue
        installed = installed_vscode_extension(ext)
        if installed is False:
            checks.append(_skip(f"{ext} {locked} (VS Code not attached, not checked)"))
        elif installed != locked:
            checks.append(
                _fail(
                    f"VS Code extension {ext} {installed} installed, lock says {locked}",
                    "Dev Containers: Rebuild Container",
                )
            )
        elif error := vscode_activation_error(ext):
            checks.append(
                _fail(
                    f"VS Code extension {ext} {locked} failed to activate ({error})",
                    "Dev Containers: Rebuild Container (needs NODE_OPTIONS from "
                    "devcontainer.json, decisions D-016)",
                )
            )
        else:
            checks.append(_ok(f"VS Code extension {ext} {locked}"))
    for ext, package in TOOLCHAIN_EXTENSIONS.items():
        installed = installed_vscode_extension(ext)
        extension = installed if isinstance(installed, str) else pinned.get(ext)
        library = installed_version(package)
        if extension != library:
            checks.append(
                _fail(
                    f"{ext} {extension} does not match {package} {library}",
                    "both must equal the lock (Rebuild Container, uv sync --frozen)",
                )
            )
        else:
            checks.append(_ok(f"{ext} {extension} matches {package} {library}"))
    for ext, version in pinned.items():
        if ext in TOOLCHAIN_EXTENSIONS:
            continue
        installed = installed_vscode_extension(ext)
        if installed is False:
            checks.append(_skip(f"{ext} {version} (VS Code not attached, not checked)"))
        elif installed != version:
            checks.append(
                _fail(
                    f"VS Code extension {ext} {installed} installed, devcontainer.json pins "
                    f"{version}",
                    f"in a VS Code terminal: code --install-extension {ext}@{version} --force "
                    "(installs and pins it, so auto-update leaves it alone)",
                )
            )
        else:
            checks.append(_ok(f"VS Code extension {ext} {version}"))
    return checks


def check_npm(lock: dict) -> list[Check]:
    checks: list[Check] = []
    current = npm_pins()
    for name, locked in lock["npm"].items():
        if current.get(name) != locked:
            checks.append(
                _fail(
                    f"npm pin {name} {current.get(name)}, lock says {locked}",
                    "restore the pin in webapp/frontend/package.json",
                )
            )
        elif FRONTEND_PACKAGE.is_file():
            checks.append(_ok(f"npm {name} {locked}"))
        else:
            checks.append(_ok(f"npm {name} {locked} (pinned in the lock until M7)"))
    return checks


def check_vendored(lock: dict) -> list[Check]:
    locked: dict[str, str] = lock["vendored"]
    bad = []
    for rel, digest in locked.items():
        path = ROOT / rel
        if not path.is_file() or sha256_file(path) != digest:
            bad.append(rel)
    extra = sorted({p.relative_to(ROOT).as_posix() for p in vendored_files()} - set(locked))
    fix = "cad toolchain skills (re-installs the locked versions)"
    checks = [_fail(f"vendored file changed or missing: {rel}", fix) for rel in bad]
    checks += [_fail(f"vendored file not in the lock: {rel}", fix) for rel in extra]
    if not checks:
        checks.append(_ok(f"vendored skills and references ({len(locked)} files, hashes match)"))
    return checks


def check_docs(lock: dict) -> list[Check]:
    checks: list[Check] = []
    fix = "cad toolchain docs"
    for source in DOC_SOURCES:
        dirname = source.dirname()
        entry = lock["docs"].get(dirname)
        directory = DOCS_DIR / dirname
        if entry is None:
            checks.append(_fail(f"lock has no docs for {dirname} (installed version)", fix))
        elif not directory.is_dir():
            checks.append(_fail(f"docs missing: toolchain/docs/{dirname}", fix))
        elif tree_hash(directory)[1] != entry["sha256"]:
            checks.append(_fail(f"docs changed: toolchain/docs/{dirname}", fix))
        else:
            checks.append(_ok(f"docs {dirname} ({entry['files']} files)"))
    stale = (
        [
            p.name
            for p in DOCS_DIR.iterdir()
            if p.is_dir() and p.name not in {s.dirname() for s in DOC_SOURCES}
        ]
        if DOCS_DIR.is_dir()
        else []
    )
    checks += [_fail(f"docs for a version that is not installed: {name}", fix) for name in stale]

    from cadlib import apiindex

    if not API_INDEX.is_file():
        checks.append(_fail("build123d-api-index.md missing", fix))
    elif API_INDEX.read_text() != apiindex.generate("build123d"):
        checks.append(_fail("build123d-api-index.md does not match the installed build123d", fix))
    else:
        checks.append(_ok("build123d-api-index.md matches the installed build123d"))
    return checks


async def _mcp_versions(timeout: float) -> dict[str, str]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import get_default_environment, stdio_client

    command, args, env = mcp_command()
    params = StdioServerParameters(
        command=command, args=args, env={**get_default_environment(), **env}, cwd=str(ROOT)
    )
    with open(os.devnull, "w") as devnull:
        async with stdio_client(params, errlog=devnull) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), timeout)
                result = await asyncio.wait_for(session.call_tool("version", {}), timeout)
    text = "\n".join(getattr(c, "text", "") for c in result.content)
    return dict(re.findall(r"^([\w.\-]+):\s*(\S+)\s*$", text, flags=re.M))


def check_mcp(lock: dict, timeout: float = 60) -> list[Check]:
    expected = lock["mcp"]
    fix = "uv sync --frozen; check .mcp.json"
    try:
        versions = asyncio.run(asyncio.wait_for(_mcp_versions(timeout), timeout + 10))
    except Exception as exc:  # noqa: BLE001 - any failure means the server is unusable
        return [_fail(f"MCP server {expected['server']} did not start ({exc!r:.120})", fix)]
    got = versions.get(expected["server"]), versions.get("build123d")
    if got != (expected["version"], expected["build123d"]):
        return [
            _fail(
                f"MCP server reports {expected['server']} {got[0]} / build123d {got[1]}, lock "
                f"says {expected['version']} / {expected['build123d']}",
                fix,
            )
        ]
    return [_ok(f"MCP server {expected['server']} {got[0]} starts, uses build123d {got[1]}")]


def check_render(timeout: float = 120) -> list[Check]:
    """Off-screen render in a subprocess without any display variable."""
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    code = (
        "import sys; from pathlib import Path; from cadlib.render import smoke_test; "
        "print(smoke_test(Path(sys.argv[1])))"
    )
    with tempfile.TemporaryDirectory() as tmp:
        try:
            proc = subprocess.run(
                [sys.executable, "-c", code, str(Path(tmp) / "smoke.png")],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
                cwd=ROOT,
            )
        except subprocess.TimeoutExpired:
            return [_fail("off-screen render timed out", "check Mesa/EGL libraries in the image")]
    if proc.returncode != 0:
        last = (proc.stderr.strip().splitlines() or ["?"])[-1]
        return [
            _fail(
                f"off-screen render failed ({last[:120]})", "check Mesa/EGL libraries in the image"
            )
        ]
    window = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "?"
    return [_ok(f"off-screen PNG render works without a display ({window})")]


def doctor(quiet: bool = False, out: Callable[[str], None] = print, vscode: bool = True) -> int:
    """All checks; `vscode=False` leaves out the installed VS Code extensions (CI, and the
    upgrade's verify step, which runs before a container rebuild could install a new one)."""
    checks: list[Check] = []
    checks += check_container()
    if not LOCK_PATH.is_file():
        checks.append(_fail("toolchain/toolchain.lock.json missing", "cad toolchain lock"))
    else:
        try:
            lock = read_lock()
            if lock.get("schema") != LOCK_SCHEMA:
                raise ValueError(f"unknown schema {lock.get('schema')}")
        except (ValueError, KeyError) as exc:
            checks.append(_fail(f"toolchain.lock.json unreadable ({exc})", "git checkout it"))
        else:
            with ThreadPoolExecutor(max_workers=3) as pool:
                slow_mcp = pool.submit(check_mcp, lock)
                slow_render = pool.submit(check_render)
                slow_analysis = pool.submit(check_analysis)
                checks += check_image()
                checks += check_venv_sync()
                checks += check_versions(lock)
                if vscode:
                    checks += check_extensions(lock)
                checks += check_npm(lock)
                checks += check_vendored(lock)
                checks += check_docs(lock)
                checks += slow_mcp.result()
                checks += slow_render.result()
                checks += slow_analysis.result()

    failures = [c for c in checks if c.status == "FAIL"]
    for check in checks:
        if not quiet or check.status == "FAIL":
            out(check.line())
    if not quiet:
        out(f"{'FAIL' if failures else 'ok'}: {len(failures)} problem(s), {len(checks)} checks")
    return 1 if failures else 0


def status(out: Callable[[str], None] = print) -> int:
    """Human-readable overview of the lock against pins and the venv."""
    if not LOCK_PATH.is_file():
        out("toolchain/toolchain.lock.json missing (run `cad toolchain lock`)")
        return 1
    lock = read_lock()
    pins = pyproject_pins()
    out(f"Toolchain lock (updated {lock['updated']})")
    out("")
    out(f"{'component':<22} {'lock':<12} {'pinned':<12} {'installed':<12}")
    for name, locked in lock["python"].items():
        installed = installed_version(name) or "-"
        out(f"{name:<22} {locked:<12} {pins.get(name, '-'):<12} {installed:<12}")
    for name, locked in lock.get("python_transitive", {}).items():
        out(f"{name:<22} {locked:<12} {'(uv.lock)':<12} {installed_version(name) or '-':<12}")
    current_npm = npm_pins()
    for name, locked in lock["npm"].items():
        out(f"{name + ' (npm)':<22} {locked:<12} {current_npm.get(name, '-'):<12} {'-':<12}")
    ext_pins = devcontainer_extension_pins()
    for ext, locked in lock["vscode_extensions"].items():
        installed = installed_vscode_extension(ext)
        shown = "n/a" if installed is False else (installed or "missing")
        out(f"{ext:<22} {locked:<12} {ext_pins.get(ext, '-'):<12} {shown:<12}")
    out("")
    out(f"MCP server: {lock['mcp']['server']} {lock['mcp']['version']} (.mcp.json)")
    out(f"Renderer:   {lock['renderer']['package']} ({lock['renderer']['window']})")
    out(f"Vendored:   {len(lock['vendored'])} skill/reference files")
    out(f"Docs:       {', '.join(sorted(lock['docs']))}")
    golden = lock["golden_regression"]
    out(f"Golden regression: {golden.get('date') or 'never'} — {golden.get('result')}")
    out("")
    out("Run `cad doctor` to verify all of this.")
    return 0
