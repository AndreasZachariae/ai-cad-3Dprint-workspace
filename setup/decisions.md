# Decisions log

Format: `## D-<nnn> <title> (<date>)` → Context · Decision · Consequences.

## D-001 Interview decisions (2026-12-18)
Context: Requirements interview with the owner before implementation.
Decision: See `spec.md` §3 (fixed decisions) and §17 (defaults chosen without explicit confirmation).
Consequences: Changes to these require owner confirmation and a new entry here.

## D-002 Base image and container tooling (2026-12-18)
Context: Spec §6 asks for an official devcontainers Python 3.12 image on bookworm. Verified on
2026-12-18: build123d 0.14.0 requires Python `>=3.11,<3.15`; build123d-mcp 0.3.92 requires
`>=3.11,<3.15`; `cadquery-ocp-novtk` 8.0.1.1.0 ships cp312 manylinux x86_64 wheels; the
devcontainers images README still lists the `3.12-bookworm` variant.
Decision: `mcr.microsoft.com/devcontainers/python:3.12-bookworm`, remote user `vscode`. Features:
`ghcr.io/devcontainers/features/node:2` (version `lts`) and
`ghcr.io/anthropics/devcontainer-features/claude-code:1.0` (declares `installsAfter` the node
feature). uv is pinned to 0.14.0 and copied from `ghcr.io/astral-sh/uv:0.14.0` (the official uv
Docker method). The project requires Python `>=3.12,<3.13`, so the lock resolves for the container
Python only.
Consequences: uv and the image tag are bumped deliberately, never implicitly. The spec's "Anthropic
reference devcontainer as starting point" is followed for persistence (volumes, `CLAUDE_CONFIG_DIR`)
and the firewall, but not for its `node:20` base image or its zsh/git-delta tooling.

## D-003 Venv location and dependency baking (2026-12-18)
Context: Spec §6 wants the venv in the image for fast startup, and `post-create.sh` runs
`uv sync --frozen`.
Decision: The venv is at `/opt/venv` (`UV_PROJECT_ENVIRONMENT`), created in the Dockerfile. When
`uv.lock` exists, the Dockerfile copies `pyproject.toml` + `uv.lock` and runs
`uv sync --frozen --no-install-project`, so the dependencies are baked into an image layer.
`post-create.sh` then installs only the project itself, as editable. If the Dev Containers
extension remaps the user's UID, `post-create.sh` takes ownership of `/opt/venv`. The build context
is the repo root (`"context": ".."`).
Consequences: Dependency changes require an image rebuild to be cached. `uv sync` inside the
container still works without a rebuild.

## D-004 Initial uv.lock generated on the host via Docker (2026-12-18)
Context: The M0 scaffold is written on the host. For setup, the owner allowed a one-time
exception from the container-only rule for creating `uv.lock` and fetching the Anthropic script.
`uv` is not installed on the host.
Decision: `uv.lock` was generated with the pinned uv 0.14.0 binary (from `ghcr.io/astral-sh/uv:0.14.0`)
run inside a throwaway `ghcr.io/astral-sh/uv:python3.12-bookworm` container (CPython 3.12.12),
with nothing installed on the host. (That derived image still ships uv 0.9.30, so only its Python
was used.) Result: 66 packages, including build123d 0.14.0, cadquery-ocp-novtk 8.0.1.1.0 and
ocp-vscode 4.4.0. These are not exact pins yet; M1 pins them. `post-create.sh` still creates the
lock if it is ever missing.
Consequences: The first container build already bakes the dependencies into the image. The lock is
the single source of truth from now on.

## D-005 Firewall fetched at a pinned commit, not vendored, disabled (2026-12-18)
Context: The owner opted out of the network firewall (spec §2, §11), but it should be easy to
enable later. The reference script lives in `anthropics/claude-code/.devcontainer/`. The latest
commit touching it is `d945a61bc6346abce607252d5667df8a3bf0461a` (2026-06-30). That repo is **not
open-source licensed** (`LICENSE.md`: "© Anthropic PBC. All rights reserved", Commercial Terms),
so copying the script into this public MIT repo would redistribute it without permission.
Decision: Commit `.devcontainer/fetch-firewall.sh` instead. It downloads the script at the pinned
commit, verifies its SHA-256 (`d6da27a1…27bae`), adds a provenance header, and extends the
allowlist with `pypi.org` and `files.pythonhosted.org`. The output `.devcontainer/init-firewall.sh`
is gitignored. The script is not run (no `runArgs` caps, no `postStartCommand`). Its packages
(`iptables ipset iproute2 dnsutils aggregate`) are already installed in the image, so enabling it
is a `devcontainer.json` change plus a rebuild (instructions in a comment there). The fetcher was
tested on 2026-12-18: hash verified, patched script passes `bash -n`.
Consequences: There is no egress restriction by default. If upstream changes the file, the pinned
commit keeps working; bump `COMMIT` and `SHA256` deliberately. Before enabling, extend the
allowlist if needed (e.g. GitHub raw content for the docs vendoring in M1, ghcr.io).

## D-006 Guard hook design (2026-12-18)
Context: Spec §11 asks for hard rules enforced by a PreToolUse hook: container only, no push, no
deletion of project folders.
Decision: `.claude/hooks/guard_bash.py` (stdlib only). It tokenizes commands with `shlex` instead of
using plain regexes, and it:
- splits chains, pipes, subshells, `$(...)` and backticks;
- recursively analyzes quoted strings that contain shell syntax (`bash -c`, `eval`);
- looks through wrappers (`sudo`, `env`, `timeout`, `xargs`, ...);
- tracks `cd` and `VAR=value`, and expands globs;
- resolves git aliases (from `-c alias.*` and `git config`).
Scope choices beyond the spec's literal text:
- Recursive deletion or moving is blocked for `projects/`, every project folder, every ancestor of
  `projects/` (e.g. `rm -rf .`), and every folder inside a project except `output/`. Binary inputs are
  not in git, so losing `input/` would be unrecoverable.
- `git clean` is blocked unless it is a dry run or limited to an `output/` folder.
- `find -delete` is allowed with `-type f`. Without it, the start paths are checked.
- Python one-liners with `rmtree`/`rmdir`/`rename`/`move` that mention `projects/` (outside
  `output/`) are blocked.
- `gh pr create|merge`, `gh repo sync`, `gh repo create --push` and `gh release create|upload`
  count as pushing.
- Unresolvable delete targets (unknown variables, command substitution) are blocked.
- If the hook crashes while parsing, it blocks rather than allowing.
Blocking uses exit code 2 with the message on stderr (verified in the hooks docs).
Consequences: Rare false positives are possible, e.g. a heredoc or quoted text that contains
`git push` as a command. Claude is told in `CLAUDE.md` to rephrase rather than work around a block.
The tests in `tests/test_guard.py` define the intended behavior.

## D-007 Package layout and build backend (2026-12-18)
Context: Spec §5 shows `cadlib/` at the repo root ("src layout ok").
Decision: Flat layout (`cadlib/` at the root), hatchling backend, `cad = cadlib.cli:main`. The M0 CLI
uses argparse with `--version` and a stub `doctor`. The CLI framework for the full command set is
chosen in M2.
Consequences: `import cadlib` from the repo root works without installation, which is convenient for
`model.py` scripts and tests.

## D-008 Known conflict for M1: build123d-mcp vs. build123d 0.14 (2026-12-18)
Context: Checked on PyPI on 2026-12-18: build123d-mcp 0.3.92 (latest stable) requires
`build123d<0.14,>=0.10`. Spec §7 names build123d 0.14.0 as latest and requires both in the same
venv. The only newer build123d-mcp releases are pre-releases (0.4.0a1, 0.4.0rc1), which the spec
forbids.
Decision: Deferred to M1. M0 leaves both unpinned (build123d-mcp is not yet a dependency).
Consequences: M1 must choose. Likely default: build123d 0.13.x + build123d-mcp 0.3.92, upgrading
both together once a compatible stable build123d-mcp is released.

## D-009 Owner confirmations after the M0 scaffold (2026-12-18)
Context: Open questions from the M0 plan.
Decision:
- Timezone `Europe/Berlin` (container `TZ`, `tzdata` installed). This affects request and
  changelog timestamps.
- The guard's broader deletion scope (D-006) is confirmed.
- License: MIT, copyright "2026 Andreas Zachariae" (spec §17 default) is confirmed.
- The container-only rule applies to normal use. For setup, the owner allowed one-time host
  actions: fetching the Anthropic script and generating `uv.lock` (D-004, D-005).
Consequences: None beyond the entries referenced.

## D-010 M0 completion fixes in the container (2026-12-18)
Context: The M0 acceptance checks in the container found three problems in the scaffold:
`tests/test_guard.py` used `str.format` on commands that contain `find -exec ... {}`, which raised
`IndexError` (4 failing cases); one comment line was longer than 100 characters; and
`ruff format --check .` failed, partly because ruff 0.17 also formats Python code blocks in Markdown
(`setup/spec.md`).
Decision: The tests substitute `{root}` with `str.replace`. `guard_bash.py` and the tests are
formatted with `ruff format` (layout only, no logic change). `[tool.ruff.format]` excludes `*.md`,
so the formatter never rewrites code blocks in the spec, notes or other documentation.
Consequences: All 133 guard tests pass; `ruff check` and `ruff format --check` are clean.
Code blocks in Markdown are not format-checked.

## D-011 Toolchain version pins (2026-12-18, resolves D-008)
Context: Spec §7 asks for exact pins of components that work together. Checked on PyPI, npm and
GitHub on 2026-12-18. build123d 0.14.0 is the latest release, but the latest stable releases of
build123d-mcp (0.3.92), bd_warehouse (0.4.0) and augura (0.1.8, a build123d-mcp dependency) all
require `build123d<0.14`. The only newer build123d-mcp releases are pre-releases (0.4.0a1,
0.4.0rc1), which the spec forbids. text-to-cad 0.11.30 also pins `build123d>=0.13,<0.14`.
Decision: Pin exactly (pyproject.toml):

| Component | Pin | Constraint |
|---|---|---|
| build123d | 0.13.0 | newest version all of the above accept; `cadquery-ocp-novtk>=8.0,<8.1` |
| build123d-mcp | 0.3.92 | latest stable |
| bd_warehouse | 0.4.0 | `build123d>=0.12,<0.14` |
| ocp_vscode | 4.4.0 | requires `ocp-viewer-core>=1.3,<1.4` |
| ocp-viewer-core | 1.3.0 | requires `ocp-tessellate>=3.7,<3.8`; pinned so the protocol cannot move |
| ocp-tessellate | 3.7.0 | |
| pyvista | 0.49.3 | renderer (D-013); `vtk>=9.3.1,<9.8` |
| VS Code extension `bernhard-42.ocp-cad-viewer` | 4.4.0 | its `package.json` at tag v4.4.0 pins ocp-viewer-core 1.3.0 and three-cad-viewer 5.2.2 |
| three-cad-viewer (npm) | 5.2.2 | same version as the extension bundles |

Transitive versions that matter are recorded in the lock and checked too: cadquery-ocp-novtk
8.0.1.1.0 (OCCT kernel) and vtk 9.7.2 (pulled in by build123d-mcp; EGL rendering).
The extension is pinned with `@4.4.0` in `devcontainer.json`.
Consequences: build123d 0.14.0 features are not available. Upgrade both together once a stable
build123d-mcp (and bd_warehouse) accepts 0.14, via `cad toolchain upgrade` (M8).

## D-012 build123d-mcp from the repo venv (2026-12-18)
Context: Spike (a). The server must use the repo's build123d (spec §7.1).
Decision: `.mcp.json` launches `uv run --frozen build123d-mcp --allow-imports cadlib` with
`UV_PROJECT_ENVIRONMENT=${UV_PROJECT_ENVIRONMENT:-/opt/venv}` and
`VTK_DEFAULT_OPENGL_WINDOW=vtkEGLRenderWindow` in its `env`. Setting `UV_PROJECT_ENVIRONMENT`
explicitly matters: an MCP client may start the server with a minimal environment (the Python MCP
SDK passes only HOME, PATH, SHELL, USER), and `uv run` then silently builds a second 1.6 GB venv in
`.venv` (seen in the spike). `.claude/settings.json` enables the server
(`enabledMcpjsonServers`) and allows its tools (`mcp__build123d-mcp`).
Spike results (stdio, no DISPLAY): 47 tools; `version` reports build123d-mcp 0.3.92 / build123d
0.13.0; `health_check` passes (PNG, SVG, STEP, STL); execute → measure → validate → render_view →
export STEP+STL work. Rendering is headless: VTK falls back to Mesa EGL. Server start + first call
takes about 0.6 s. Skills offered by `install_skill` at 0.3.92: `modeling`, `edit`, `repair`,
`drawing` (deprecated, moved to draftwright). Screenshot: `setup/m1-evidence/a-*.png`.
Consequences: `--allow-imports cadlib` lets `execute_file` run `model.py` scripts that import
cadlib. `cad doctor` starts the server with the same command and checks the reported versions.

## D-013 Off-screen PNG renderer: pyvista on VTK EGL (2026-12-18)
Context: Spike (b). Spec §17 candidates: build123d-mcp's renderer, VTK/pyvista off-screen,
ocp_vscode screenshot. It must work without a display.
Decision: `cadlib.render` uses pyvista 0.49.3 (`Plotter(off_screen=True)`) on the VTK that
build123d-mcp already installs, with `VTK_DEFAULT_OPENGL_WINDOW=vtkEGLRenderWindow` (set in
`devcontainer.json` and by `cadlib.render.ensure_headless()`).
Reasons: build123d-mcp's renderer is reachable only through MCP or its private modules, so cadlib
(the deterministic `cad build`, spec §4) cannot use it as a library. ocp_vscode screenshots need a
running viewer. pyvista is a maintained public API, and the spike showed what M2/M3 need: 3 views
in 0.6–0.9 s, feature edges, a print bed plane, a ghosted reference (opacity) and per-triangle
overhang colouring (red faces). Without the env var VTK first tries X11, warns, then uses EGL.
Screenshots: `setup/m1-evidence/b-*.png`.
Consequences: Interactive renders in the Claude loop may still use build123d-mcp's `render_view`;
reports and the web UI use `cadlib.render`. Both run on the same VTK. `cad doctor` renders a test
part in a subprocess with DISPLAY removed.

## D-014 Web viewer data path: ocp_tessellate → three-cad-viewer 5.2.2 (2026-12-18)
Context: Spike (c) for the web viewer (spec §13).
Decision: The backend produces the viewer's `shapes` data (protocol version 3) with
`ocp_tessellate.convert.export_three_cad_viewer_js(None, *objects, names=, colors=, alphas=)`.
The frontend imports `Display` and `Viewer` from `three-cad-viewer` and the CSS from
`three-cad-viewer/css` (`./dist/...css` is not exported).
Spike results (headless Chromium, SwiftShader WebGL): a scene with the part, its overhang faces
as a separate red face group, a ghosted reference (alpha 0.25) and a semi-transparent bed plate
renders correctly. The distance tool, activated from the toolbar and used with two real mouse
clicks on two faces, reported 30.000 mm (exact). It uses the built-in mesh backend
(`externalMeasurementBackend: false`), so no Python measure server is needed. Screenshot:
`setup/m1-evidence/c-three-cad-viewer-measure.png`.
Notes for M7: activate tools through the toolbar (`viewer.activateTool()` alone only sets state);
do not import `three` separately from three-cad-viewer (it warns about two Three.js instances).
Headless Chromium needs `libatk1.0-0 libatk-bridge2.0-0 libdbus-1-3 libxcomposite1 libxdamage1
libasound2 libatspi2.0-0`, which are not in the image; add them to the Dockerfile if the optional
Playwright smoke test (M8) is built. The OCP standalone viewer moved to a separate `ocp_viewer`
package; it is not used, so port 3939 is not forwarded.
Consequences: Extra viewer objects (bed, references, overhangs) are plain parts with colour and
alpha. three-cad-viewer stays at the extension's version so both viewers behave the same.

## D-015 Skill adoption (2026-12-18)
Context: Spike (d) and spec §7.1.
Decision:
- build123d-mcp skills `b123d-modeling`, `b123d-edit` and `b123d-repair` are installed into
  `.claude/skills/` with build123d-mcp's own installer (`cad toolchain skills`). `b123d-drawing` is
  not installed: it is deprecated upstream (drawings moved to draftwright, off by default from
  0.4.0). M3 decides how drawings are made.
- earthtojake/cad-skill is deprecated (moved into earthtojake/text-to-cad on 2026-05-19). The
  text-to-cad `cad` skill is **not adopted**: it is built around text-to-cad's own `cad` CLI,
  server and document model (`from cad import model`, `cad model export ...`), which conflict with
  this repo's `cad` CLI and its "files on disk are the only state" rule. It is compatible with
  build123d 0.13 (it pins `>=0.13,<0.14`), so three of its references are vendored as reading
  material (MIT, commit `5ee29e3b`): `build123d-modeling.md`, `positioning.md`,
  `manufacturing-printing.md` (in `toolchain/third_party/text-to-cad/`). M2/M3 can borrow its
  FDM rules for `config/print_rules.yaml`.
- Own skill `build123d-reference` points to the offline docs (spec §7.2).
Provenance: `toolchain/third_party/<source>/PROVENANCE.md` + LICENSE; hashes in the lock.
Consequences: Vendored skill files must not be edited by hand (`cad doctor` checks hashes).

## D-016 OCP CAD Viewer in VS Code (2026-12-18)
Context: Spike (e): the extension shows a part from a script inside the container.
Decision: Extension 4.4.0 is installed in the container and matches ocp_vscode 4.4.0. `show()`
without an open viewer fails gracefully (prints an error, returns). Opening the viewer panel needs
the VS Code UI, so the visual check is done by the owner (M1 summary).
Update (owner check, 2026-12-18): the extension did not activate. Its log shows
`ERR_REQUIRE_ESM: require() of ES Module .../node_modules/proper-lockfile/index.js`. The host runs
VS Code 1.98.2, whose extension host uses Node 20.18.2; extension 4.4.0 `require()`s an ES module
(every version since 3.3 bundles the same ESM lockfile), which Node supports unflagged only from
20.19 / 22.12. The extension still declares `vscode ^1.85.0` (upstream packaging bug). The owner
cannot update VS Code on the host. Fix: `remoteEnv.NODE_OPTIONS=--experimental-require-module` in
`devcontainer.json`. Verified: VS Code 1.98's environment filter for the extension host removes only
DEBUG, LD_PRELOAD and some VSCODE_*/SNAP* variables, so the flag reaches it; with the flag, the
server's Node 20.18.2 loads the module; Node 26, npm and the Claude CLI start normally with it.
`remoteEnv` (not `containerEnv`) limits it to the VS Code server and its children. `cad doctor`
now fails when the newest extension host log shows an activation error for a locked extension.
Fallback if this stops working: the standalone `ocp_viewer` 1.4.0 (compatible with
ocp-viewer-core 1.3.x) on port 3939, shown in VS Code's Simple Browser.
Verified by the owner (2026-12-18): with the flag, the extension activates and the viewer shows
the test part; all M1 checks passed.
Consequences: `cadlib.preview` (M5) uses `ocp_vscode.show`. Drop the flag once the host runs
VS Code with Node >= 20.19.

## D-017 Offline docs format and location (2026-12-18)
Context: Spec §7.2.
Decision: `cad toolchain docs` downloads each component's GitHub tag archive (`v<version>`) and
keeps text files only (rst, md, py, txt, LICENSE) from the documented paths: build123d and
bd_warehouse `docs/` + `examples/`; build123d-mcp README, llms.md, CHANGELOG, skill sources;
ocp_vscode (vscode-ocp-cad-viewer) README and CHANGELOG; three-cad-viewer Readme, Data Format,
Changes. Images are left out (31 MB for build123d alone; the text is 1.2 MB). reStructuredText is
kept as is, not converted: it greps fine. Each folder has a `SOURCE.md` with repo, tag and commit.
`build123d-api-index.md` is generated by introspection (`cadlib.apiindex`). The docs are committed
(about 2 MB), so they work offline right after a clone, and the output is deterministic
(re-vendoring reproduces the locked hashes). Ruff ignores `toolchain/docs` and
`toolchain/third_party`. bd_warehouse and three-cad-viewer docs go beyond the spec's list; they
are pinned components that later milestones code against.
Consequences: Upstream repos moved: build123d and bd_warehouse live under the `build123d` GitHub
org now (`gumyr/...` redirects).

## D-018 Lock file and `cad doctor` design (2026-12-18)
Context: Spec §7.3.
Decision: `toolchain/toolchain.lock.json` (schema 1) records the Python pins, the transitive
OCCT/VTK versions, npm and VS Code extension pins, the MCP server and the build123d version it must
report, the renderer, sha256 of every vendored skill/reference file, the docs folders (tag, commit,
file count, tree hash) and the golden regression result (none yet: examples arrive in M4).
`cad toolchain lock` writes it from the current state and refuses if the venv differs from the
pins; `cad toolchain upgrade` (M8) will call it only after the regression suite passes.
`cad doctor` runs 21 checks in about 3 s (MCP start and test render run in parallel) and prints
one line per check with a fix for each failure; `--quiet` prints failures only, which the
SessionStart hook turns into the "Toolchain out of sync" warning. Until `webapp/frontend/package.json`
exists (M7), the three-cad-viewer pin lives in `cadlib.toolchain.NPM_PINS`. The extension check is
skipped when VS Code is not attached (e.g. CI). The CLI stays on argparse (D-007).
Consequences: Hand edits of a pin, a vendored file or a docs folder make `cad doctor` fail (tested
in `tests/test_toolchain.py` and manually).

## D-019 Container helper script and cached VS Code server (2026-12-18)
Context: The owner asked for a simple way to start and rebuild the container from a terminal, and
for faster connects: after each rebuild, VS Code downloaded its server and every extension again.
Decision:
- `.devcontainer/container.sh` (host only) wraps the official devcontainer CLI (`up`,
  `up --remove-existing-container [--build-no-cache]`, `exec`) and plain `docker` (stop, status,
  volume cleanup). It finds the container through the `devcontainer.local_folder` label, which VS
  Code sets too, so the script and "Reopen in Container" share one container. No
  `docker-compose.yml`: plain compose would skip the devcontainer features (Node, Claude Code)
  and duplicate `devcontainer.json`.
- The VS Code server is not baked into the image. Each server build matches one VS Code commit
  exactly, so a baked copy goes stale with every host VS Code update, and `devcontainer.json`
  cannot read the host's VS Code commit. Instead `~/.vscode-server` is a named volume
  (`vscode-server-${devcontainerId}`). The VS Code docs ("Avoiding extension reinstalls on container
  rebuild") mount only `~/.vscode-server/extensions`; mounting the whole folder keeps the server
  binaries too. The Dockerfile creates the mount point owned by `vscode`, so the new volume is
  writable.
Consequences: The first connect after this change still downloads the server once. After that,
rebuilds reuse it until the host's VS Code version changes. If the cache ever breaks,
`container.sh reset-vscode-server` removes that volume only. The script has not been run yet,
because Bash is blocked on the host for Claude.
