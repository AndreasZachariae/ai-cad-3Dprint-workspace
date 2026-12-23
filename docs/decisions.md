# Decisions log

Format: `## D-<nnn> <title> (<date>)` → Context · Decision · Consequences. Entries are a log:
they are not rewritten when a later decision changes them; the index says where that
happened, and the newer entry wins. Evidence (screenshots, logs) was kept in `setup/m<n>-evidence/`
until 1.0; it is in the git history before the 1.0 commit (D-053).

## Index

| ID | Decision | Milestone | Later changes |
|---|---|---|---|
| D-001 | Interview decisions | M0 | projects no longer committed: D-053 |
| D-002 | Base image and container tooling | M0 |  |
| D-003 | Venv location and dependency baking | M0 |  |
| D-004 | Initial uv.lock generated on the host via Docker | M0 |  |
| D-005 | Firewall fetched at a pinned commit, not vendored, disabled | M0 | removed by D-063 |
| D-006 | Guard hook design | M0 | extended by D-045 (bypass review) |
| D-007 | Package layout and build backend | M0 |  |
| D-008 | Known conflict for M1: build123d-mcp vs. build123d 0.14 | M0 | resolved by D-011 |
| D-009 | Owner confirmations after the M0 scaffold | M0 |  |
| D-010 | M0 completion fixes in the container | M0 |  |
| D-011 | Toolchain version pins | M1 | upgrade path: D-044; build123d-mcp 0.3.93: D-051 |
| D-012 | build123d-mcp from the repo venv | M1 |  |
| D-013 | Off-screen PNG renderer: pyvista on VTK EGL | M1 |  |
| D-014 | Web viewer data path: ocp_tessellate → three-cad-viewer 5.2.2 | M1 | Playwright smoke test: D-046 |
| D-015 | Skill adoption | M1 |  |
| D-016 | OCP CAD Viewer in VS Code | M1 |  |
| D-017 | Offline docs format and location | M1 |  |
| D-018 | Lock file and `cad doctor` design | M1 | `upgrade` and `doctor --no-vscode`: D-044 |
| D-019 | Container helper script and cached VS Code server | M1 | cache only the extensions: D-048 |
| D-020 | cadlib dependencies and CLI | M2 |  |
| D-021 | Printer volumes and material values verified | M2 |  |
| D-022 | Hardware data from bd_warehouse, insert brand default | M2 |  |
| D-023 | Build pipeline in a worker subprocess | M2 |  |
| D-024 | Requirement checks and `measures()` | M2 |  |
| D-025 | Print orientation and printer selection, M2 version | M2 | extended by D-028 |
| D-026 | Outputs: renders, scene, checks | M2 |  |
| D-027 | Drawings: build123d projection + drafting helpers | M3 | both libraries locked: D-049; parameter names: D-052 |
| D-028 | Print orientation, M3 version | M3 |  |
| D-029 | Strength hand calculations | M3 |  |
| D-030 | M3 golden examples | M3 |  |
| D-031 | CLAUDE.md and the workflow skills | M4 | commit only tracked projects: D-053 |
| D-032 | Change requests | M4 |  |
| D-033 | Iterations, changelog and commits | M4 | `cad toolchain golden` is the upgrade's regression step (D-044) |
| D-034 | M4 dry runs and what they found | M4 | M6 item resolved by D-036 |
| D-035 | VS Code integration | M5 | `cad serve` placeholder replaced in M6 (D-037) |
| D-036 | project.yaml: minimal text edits | M6 |  |
| D-037 | Web backend: structure and API | M6 |  |
| D-038 | Headless Claude runs | M6 |  |
| D-039 | Local-only guards without login | M6 |  |
| D-040 | Live sync | M6 | build output held until a server build ends: D-046 |
| D-041 | Web frontend: stack and structure | M7 | CI frontend check: D-046 |
| D-042 | Viewer integration | M7 | dimension overlay: D-052 |
| D-043 | `cad serve` options, stale-build hint, emptied YAML maps | M7 |  |
| D-044 | `cad toolchain upgrade` with rollback; upgrade dry run | M8 |  |
| D-045 | Guard hook: bypass review | M8 |  |
| D-046 | CI, web UI smoke test, deterministic live sync | M8 |  |
| D-047 | Viewer grid through the origin; print view origin at the bed corner | M8 |  |
| D-048 | Cache only the VS Code extensions across rebuilds | M8 |  |
| D-049 | Drawing libraries in the locked toolchain; copyable run log | M8 |  |
| D-050 | Failed builds blanked the web UI; error boundaries | M8 |  |
| D-051 | Upgrade build123d-mcp 0.3.92 → 0.3.93 | M8 |  |
| D-052 | Parameter names on drawings and in the 3D viewer | M8 |  |
| D-053 | Release 1.0: projects stay local, two example projects, setup/ → docs/ | 1.0 |  |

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
(`docs/spec.md`).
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
libasound2 libatspi2.0-0`; since M7 the Dockerfile installs these and the other libraries the
browser links against (the browser itself is not in the image; the optional Playwright smoke
test is M8). The OCP standalone viewer moved to a separate `ocp_viewer`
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

## D-020 cadlib dependencies and CLI (2026-12-18)
Context: M2 needs YAML and validated models. D-007 left the CLI framework open.
Decision: Two dependencies, as ranges (they are not part of the CAD toolchain unit; `uv.lock`
pins them): `pydantic` (already in the venv through build123d-mcp, now explicit) and
`ruamel.yaml`, chosen over PyYAML because it round-trips `project.yaml` with the owner's
comments and key order (`Project.edit()`; the web UI needs this in M6). The CLI stays on
argparse (as D-018). Project commands accept a slug or a path (folder or a file inside it), so
`cad build examples/<slug>` and the VS Code task with `${fileDirname}` work. Exit codes:
0 ok, 1 an error-severity check failed, 2 the build failed or bad usage. Tests point
`$CAD_PROJECTS_DIR` / `$CAD_INBOX_DIR` at a temp folder.
Consequences: `cad doctor` ignores range dependencies (it checks exact pins only), as before.

## D-021 Printer volumes and material values verified (2026-12-18)
Context: Spec §14 asks to VERIFY the printer volumes and to fill materials from the Bambu Lab
TDS with sources. Read on 2026-12-18 from Bambu's CDN (`store.bblcdn.com`); the Bambu wiki and
`public-cdn.bambulab.com` refused automated access.
Decision:
- Volumes as in the spec: A1 mini 180³ (spec sheet PDF), X1C 256³, H2S 340 × 320 × 340 (spec
  sheet PDF; single nozzle, no footnote on the volume). The X1C sheet could not be opened; its
  values come from search-index extracts of the official PDF (flagged in `printers.yaml`).
  Bambu rates ABS/ASA "Not Recommended" on the A1 mini, which confirms the enclosure rule.
- `printers.yaml` nests the printers under `printers:` and adds `selection_order` and `default`
  (the spec's flat layout mixed printers and settings in one mapping).
- Materials: PLA = PLA Basic TDS V3.0; PETG = first PETG HF V1.0 as the cautious choice
  (34 MPa), replaced by PETG Basic V3.0 after the owner's answer (see update below);
  **ASA/ABS = the ABS V3.0 values**
  (lower than ASA V3.0). The TDS gives Z (across layers) values too; they are recorded, but
  `cross_layer_factor` stays at the spec default 0.5 until M3 decides how to use them.
  Older V2.0 sheets (on a Shopify CDN) list different values; V3.0 is used.
Update (owner, 2026-12-18): the owner prints **Bambu PETG Basic**, so PETG now uses the PETG
Basic V3.0 sheet (density 1.25, tensile 51 / 35 MPa X-Y / Z, modulus 2780 MPa, HDT 68 °C).
Using the ABS values for ASA/ABS is confirmed.
Consequences: M3 strength calculations use these values.

## D-022 Hardware data from bd_warehouse, insert brand default (2026-12-18)
Context: Spec §14.3: hardware from `cadlib.hardware` via bd_warehouse where possible; VERIFY the
insert dimensions against the owner's brand.
Decision: `cadlib.hardware` reads bd_warehouse 0.4.0's data tables (ISO 273 clearance holes,
ISO 4032 nuts, ISO 4762 / ISO 10642 heads, heat-set inserts by brand) and builds simple
cutters itself (cylinders, cones, hex prisms on the -Z axis from z = 0, with 0.5 mm overshoot);
bd_warehouse's own `ClearanceHole`/`InsertHole` are builder-mode objects and model the threads.
The CSV files are read directly: bd_warehouse's reader keys rows by size, so for the insert table
(one row per brand and size) the last brand overwrote ruthex for M3 × 5.7 and M5 × 9.5. Checked
against ruthex's table (via reseller copies; ruthex.de rate-limited): all hole diameters, lengths
and wall thicknesses match except M2.5, where bd_warehouse lists 3.9 mm (the insert's tip
diameter); ruthex specifies a 4.0 mm hole, so cadlib corrects that one value. Default brand
ruthex, length "standard" (`print_rules.yaml: inserts`); CNC Kitchen is also available.
Vertical clearance holes get `hole_compensation_mm` (0.15) added.
Update (owner, 2026-12-18): the owner does not know the insert brand yet, so ruthex stays the
default. The risk is small: ruthex and CNC Kitchen use the same hole diameters for M2-M5, and
only the M2 and M2.5 standard lengths differ (CNC Kitchen 3.0 / 4.0 mm vs. ruthex 4.0 / 5.7 mm).
A pocket sized for ruthex is deeper, so it also takes the shorter insert.
Consequences: Change `inserts.brand` once the brand is known. Re-check `_INSERT_HOLE_FIXES` when
bd_warehouse is upgraded.

## D-023 Build pipeline in a worker subprocess (2026-12-18)
Context: Spec §9.1: run `build()` with a timeout and capture errors with file, line, excerpt.
Decision: `cadlib.build.run_worker` starts `python -m cadlib.worker <mode> <project>` (new
session, killed with its process group on timeout, default 120 s) and reads the report from a
marked stdout line; everything else goes to `output/build.log`. The worker runs
`cadlib.pipeline.run` for one of three modes: `build` (execute model.py, everything),
`check` (parts from `output/<part>.step`, checks and report only), `render` (PNGs only).
Errors never escape the pipeline: each becomes `build.error` with `stage` (project, model,
params, build, outputs, timeout, crash, cadlib), and `file`/`line` point at the deepest frame
inside model.py, with a 5-line excerpt. A crash of a single check is recorded as a skipped check,
not a failed build. `cad build` empties `output/` first, so no stale file survives a failed build.
Determinism: STEP files get a fixed header timestamp, and `report.md` has no timestamps (they are
in `report.json`), so rebuilding unchanged inputs gives byte-identical STEP, STL and report.md
(verified). The worker writes no `__pycache__` into project folders.
Deviation from spec §8.2: `cad build` does **not** write requirement `status`/`evidence` back to
`project.yaml`. The computed status is in `report.json`/`report.md`; `project.yaml` keeps the
declared status (set by the owner or Claude, e.g. `met` with a justification for a requirement
without a machine check). Reason: the build stays a pure function of its inputs, and a build
never races with the web UI or Claude editing `project.yaml`.
Consequences: The web UI (M7) reads requirement status from `report.json`.

## D-024 Requirement checks and `measures()` (2026-12-18)
Context: Spec §9.2 lists requirement checks against bbox, hole diameters, distances (named params
or geometry), clearance against references, and load.
Decision: `check:` types `bbox`, `dimension`, `clearance`, `hole`, `ref_clearance`, `load`
(a pydantic discriminated union; unknown types and keys are rejected). Values are referenced as
`param:<name>` or `measure:<name>`. `measure:` values come from a new **optional** model.py
function `measures(p, parts) -> dict[str, float]`, which should measure the geometry (not
recompute the parameters). The spec's example `{type: clearance, target_mm: 16, clearance_mm:
0.2}` gets a `value:` (the receiving feature); a second form compares `hole` with `shaft`, with
`per_side` for radial gaps. `hole` finds inward cylinder faces and groups them by axis to count
holes. `load` is `unverifiable` until `analysis()` results exist (M3). A requirement without a
check keeps its declared status; `open` is shown as `unverifiable` with the reason, `archived`
is skipped, `source: claude` is flagged as proposed.
Consequences: `measures()` extends the spec §8.3 contract (documented in CLAUDE.md).

## D-025 Print orientation and printer selection, M2 version (2026-12-18)
Context: Spec §8.4 and M2 task 4: simple orientation and printer auto-selection; M3 refines it.
Decision:
- `face:+X` means the side whose outward normal is +X goes down; `as-modeled` = `face:-Z`;
  `rot:[rx,ry,rz]` uses build123d `Rotation`. Print orientation is centred on the XY origin
  (bed centre) on z = 0.
- `auto` scores the six face-down candidates in this order: fits a printer that supports the
  material; least overhang area beyond the limit (a face at exactly the limit, e.g. a 45°
  chamfer, is allowed: 0.1° tolerance); smallest printer; largest bed contact (within 10 % counts
  as equal, so a first-layer chamfer does not flip a part); lowest height; as-modeled first.
- Printer fit: the part in print orientation plus `margin_mm` per side in X and Y, a 90° turn on
  the bed allowed; Z has no margin. `auto` takes the first printer in `selection_order` that
  fits and supports the material; ASA/ABS never selects the A1 mini.
- Overhang angle is measured from vertical; triangles lying on the bed are excluded. Faces with
  at least half their area overhanging form the scene's highlight group.
Consequences: Tall thin parts lie down (larger bed contact). Stability, support volume and load
direction vs. layers come in M3.

## D-026 Outputs: renders, scene, checks (2026-12-18)
Context: Spec §8.1, §9.1, §9.2.
Decision:
- Renders (pyvista, orthographic, camera fitted to the part): `<part>_{iso,front,top,right}.png`
  in design orientation, `assembly_iso.png` with ghosted references, and an extra
  `<part>_print.png`, a two-panel image (on the bed from above; from below with overhangs in
  red), because down-facing overhangs are invisible from above.
- `viewer/scene.json`: the ocp_tessellate tree `/Group/design/...` (parts, `refs` ghosted) and
  `/Group/print/<part>/{<part>,overhangs,bed,volume}`, print groups side by side along X.
- Checks: wall thickness = inward ray casting from 1500 area-weighted surface samples (numpy
  Möller-Trumbore, no extra dependency), flagged when ≥ 0.5 % of the samples are below
  `min_wall_mm`; small features = full-ish cylinders (pins, holes ≥ half a circle) below
  `min_feature_mm` plus thin regions (small concave corner rounds are ignored); first-layer
  chamfer (info) reports the bed outline and openings separately.
- Mass = solid volume × density (an upper bound; infill not modelled).
- Golden examples live in `examples/<slug>/` with `expected.json` (bbox, print size, volume,
  orientation, printer, measures, requirement statuses, check counts; hand-checked values in
  `hand_check`). Their `report.md` is committed like a project's. `tests/test_build.py` builds
  copies in a temp folder.
Consequences: `cad build` takes about 3 s for the examples (1.5 s of it is importing build123d
in the worker).

## D-027 Drawings: build123d projection + drafting helpers (2026-12-18, deviation)
Context: Spec §9.3, M3 task 1 ("use the build123d drafting API and the vendored drawing skill").
The build123d-mcp `drawing` skill is deprecated upstream and was not installed (D-015); its
successor draftwright (`make_drawing`) is AGPL-3.0-only, which this repo cannot take on.
Decision:
- **Deviation:** cadlib draws with build123d's own HLR projection
  (`Shape.project_to_viewport`, visible + hidden lines) and the Apache-2.0 package
  build123d-drafting-helpers 0.15.5 (`Dimension`, `Leader`, `CenterMark`, `TitleBlock`,
  `ProjectionSymbol`), exported with `ExportSVG`. Both it and resvg-py 0.5.0 (SVG → PNG
  preview) came in through build123d-mcp. Because cadlib imports them directly, they are now
  declared in `pyproject.toml` (ranges `<0.16` / `<0.6`; `uv.lock` unchanged apart from the
  metadata). They are not in `toolchain.lock.json`; the owner can add them to
  `PY_TRANSITIVE` if drawings should be part of the locked unit.
- One sheet per part: `output/drawing_<part>.svg`, plus `output/renders/drawing_<part>.png`
  when renders are on. Front/top/right views plus an isometric view. **First-angle projection**
  (ISO 128, European default) unless `print_rules.yaml` `drawing.projection: third-angle`.
- Page and scale: the first of A4 5:1, 2:1, 1:1, A3 1:1, A4 1:2, ... (ISO 5455 scales) where
  the three views, dimension space (7 mm to the first dimension line, 7 mm per further tier,
  21 mm margin per view) and the title block fit. The isometric view goes in the free corner,
  at a standard scale no smaller than 0.3 × the sheet scale.
- Title block (3 rows): title, part, scale, material, printer; drawing number, date, revision
  (git short hash, `+` when dirty), projection symbol; drawn by (`drawing.drawn_by`).
- Dimensions: overall X/Y/Z, then `critical_dims(p, parts)` from model.py, a list of
  `drawing.Linear(part, p1, p2, axis, view, label, name, requirement)` and
  `drawing.Diameter(part, at, diameter, axis, centers, count, ...)`, in design coordinates.
  Without `critical_dims()` cadlib calls out holes (`drawing.holes()`: inward cylinders of
  ≥ 270°, so corner rounds are not holes). `view="auto"` prefers the view in which both points
  are nearest the viewer (seen edges, not hidden lines).
- Overlap: a dimension goes on the nearest side, tier 0 to 3; if every placement collides with
  geometry, another dimension, a leader, the title block or the frame, it is **skipped and
  logged** (report "Drawings" section, `report.json` `drawings[].dims`), never drawn on top.
- Drawing errors do not fail the build: they become warnings. `cad build --no-drawing` skips
  drawings; `cad check` keeps the previous build's drawing entries.
Consequences: Drawings add about 1–1.5 s per part to `cad build`. They are readable
reference drawings for checking a print, not ISO-complete production drawings (no
tolerances, surface finish or section views).

## D-028 Print orientation, M3 version (2026-12-18, extends D-025)
Context: Spec §8.4, M3 task 2: support estimate and load direction vs. layers.
Decision:
- Candidates: the six face-down options plus each planar face that is not axis-aligned and has
  ≥ 5 % of the surface (largest first, at most 6), laid down as `rot:[rx,ry,rz]`.
- Support estimate: rays cast straight down from the overhanging triangles (area-weighted
  sample of at most 512) to the part or the bed; volume = Σ area × drop height.
- Ranking (lexicographic): fits a printer → fewest failing load cases → support volume in bands
  of 1 % of the part volume → worst load utilization (rounded to 0.01) → smallest printer →
  bed contact (within 10 % equal) → height → candidate order (as-modeled first). Load
  feasibility comes before support: a part that breaks is worse than one that needs support.
- The rationale names the winner, why it beats the next best distinct candidate, twins with
  equal scores, and the as-modeled score; the report adds a candidate table. An explicit
  `face:`/`rot:`/`as-modeled` in project.yaml is used as is, but the candidates are still
  scored so the report says what `auto` would pick.
Consequences: Overhang area is still reported and still drives the overhang check, but is no
longer a ranking key of its own (support volume replaces it).

## D-029 Strength hand calculations (2026-12-18)
Context: Spec §9.4, §14.2, M3 task 3.
Decision:
- model.py may define `analysis(p, parts) -> list[LoadCase]` (`cadlib.strength`). Load cases
  describe geometry only (lever, section, stress axis in design coordinates) and are resolved by
  cadlib per candidate orientation, so the orientation choice can use them (no circularity).
  The force comes from the linked `load` requirement (`requirement="R2"`) × `force_factor`
  (e.g. a lever ratio for screw pull-out), or from `force_N` for a case without requirement.
- Formulas: cantilever and simply supported beams (point or uniform load) with bending stress
  and deflection; sections `Rect`, `Round`, `Tube`, `RectTube`; tension; bearing pressure;
  pull-out of an insert or screw head as shear on a cylinder (π·d·l). Each record carries the
  formula, inputs (with units), results, assumptions, allowable and utilization.
- Allowable: σ_allow = σ_TDS,XY × derating × f_layers, with
  f_layers = 1 − (1 − f_Z)·cos²θ, θ the angle between the stress axis and the print Z axis
  and f_Z = min(`cross_layer_factor`, σ_TDS,Z / σ_TDS,XY when the TDS has a Z value). Shear
  allowable = 0.5 × σ_allow (von Mises ≈ 0.577, rounded down for layer bonding). A case passes
  when utilization ≤ 1 / safety factor (the requirement's `safety_factor`, default 2).
- `load` requirement checks take the worst case linked to the requirement; no case → 
  unverifiable with a hint to add one. Cases without requirement become warnings when they fail.
Consequences: These are hand calculations with stated assumptions (linear-elastic, solid
infill, no stress concentration), shown in the report; they rank designs and orientations and
are not a substitute for a test print under load.

## D-030 M3 golden examples (2026-12-18)
Context: M3 task 5.
Decision:
- `examples/shelf-bracket`: wall plate + arm + 45° gusset, 20 N at the tip (R2, SF 2), PETG.
  Three load cases: arm bending, plate bending at the arm root, screw pull-through. As modeled
  (plate on the bed) the plate's bending stress runs across the layers: utilization 0.87 >
  0.5, R2 fails. `auto` picks `face:+Y` (bracket on its side, both bending stresses in the
  layer plane, worst utilization 0.44), and the report says why. A test keeps the failing
  as-modeled case.
- `examples/adapter-from-step`: imports `input/refs/flange.step`, fills its bore and adds a
  sleeve with a bore for `tube.step` (0.2 mm per side) and a radial M3 set screw. Checks:
  hole/shaft fit, clearance against the tube reference, 4 flange holes, engagement length.
  The STEP fixtures are committed (only `projects/*/input/refs` is gitignored) and are
  generated by `tests/fixtures/make_adapter_refs.py`; a test checks that they are reproducible.
- `mounting-plate` and `box-with-lid` gained `critical_dims()`; all four `expected.json` files
  record the strength utilizations, and the golden test requires drawings with no skipped
  dimensions.
- Both new examples keep one overhang warning each (small horizontal holes, which print fine
  bridged); it is recorded in `expected.json`.

## D-031 CLAUDE.md and the workflow skills (2026-12-18)
Context: Spec §10.1, §10.2, M4 tasks 1–2.
Decision:
- `CLAUDE.md` follows the §10.1 outline in eight sections and holds the **feedback loop once**
  (section 3). The skills `cad-new`, `cad-apply`, `cad-build`, `cad-review`, `cad-toolchain`
  (`.claude/skills/<name>/SKILL.md`) add only their own steps (when to use, exact steps,
  reply, failure handling) and point to CLAUDE.md, the spec and `build123d-reference`; none
  repeats the build123d API.
- Frontmatter: `name`, `description`, `argument-hint`; the body uses `$ARGUMENTS`. Checked
  against the Claude Code skills docs on 2026-12-18: `allowed-tools` only pre-approves tools
  and does not restrict them, so the read-only skills (`cad-build`, `cad-review`) say "no edits,
  no commit" in their text instead of using `disallowed-tools`: the owner may ask for changes
  right after a review, in the same session. All five stay model-invocable, so "make me a
  cable clip" in the chat also reaches `cad-new`.
- Headless (`claude -p "/cad-apply <slug>"`, M6): `cad-apply` never asks there; it decides
  designer details as `source: claude` requirements and leaves contradictory requests pending
  with an explanation. The docs check also found that `--permission-mode acceptEdits` does
  not pre-approve shell commands: the `permissions.allow` list (`Bash(cad:*)`,
  `git add/commit`, ...) is what lets a headless run build and commit. M6 must verify this with
  a real run.
- `tests/test_skills.py` keeps the skills and CLAUDE.md consistent with the CLI: frontmatter
  present, every `cad <command> [<action>]` they mention exists (except ones marked as later
  milestones), and the commit format matches `cadlib.changelog`.
Consequences: Changing the loop means editing CLAUDE.md only. A renamed CLI command fails a
test until the skills are updated.

## D-032 Change requests (2026-12-18)
Context: Spec §8.1, §13.3, M4 task 3.
Decision:
- `cadlib/requests.py` and `cad request add|list|done <slug>`. A request is
  `requests/<YYYY-MM-DDTHHMM>-<summary-slug>.md` (local time, clash → `-2`), with front
  matter `status` (pending | done), `source` (chat | web), `summary`, `created`, **`iteration`**
  (new: the changelog iteration that handled it) and `result`, then the owner's words as the
  body. Values are written as JSON-quoted YAML strings so any text round-trips. Processing
  order is the file name (oldest first). Requests are never deleted: done ones are history.
- `/cad-apply` first records a chat instruction as a request (`source: chat`), so chat and web
  changes leave the same trace. The web UI (M6/M7) writes `project.yaml` and `requirements.md`
  itself plus a `source: web` request; `cad-apply` then appends nothing a second time.
- `cad request done` defaults `iteration` to the next changelog iteration, so the changelog
  entry written right after it lists the requests it handled.
- `cad list` shows the number of pending requests per project.
Consequences: The M6 backend calls `cadlib.requests.create_request(..., source="web")`.

## D-033 Iterations, changelog and commits (2026-12-18)
Context: Spec §3 (one commit per iteration), §10.3, M4 task 4.
Decision:
- Terms: an **iteration** is one `/cad-new` or `/cad-apply` run = one feedback loop = one
  commit. A **round** is one `cad build` of a changed model; at most 5 per iteration.
- `cadlib/changelog.py` and `cad changelog <slug> --summary ... [--rounds N] [--note ...]
  [--wip]`: writes `## iter <n> — <date> — <summary>` at the top of `changelog.md` (numbered
  from the existing `## iter` headings) with rounds, check and requirement counts, the handled
  requests and the notes, and prints the commit message `<slug>: iter <n> — <summary>`, or
  `wip: <slug>: iter <n> — <summary>` after 5 rounds without success.
- It refuses (unless `--force`) when `output/report.json` does not belong to the files being
  committed: missing, older than `model.py`/`project.yaml`/`analysis.py`, from `cad check`,
  built with `--no-drawing` (that build drops the Drawings section from `report.md`), built with
  `--param` overrides that are not in `project.yaml`, or failed (allowed only with `--wip`).
- Git stays with Claude: `git add projects/<slug>` and `git commit -m "<message>"`, so each
  commit is visible in the transcript and passes the guard hook. Attribution trailers come
  from the Claude Code environment, not from the skill.
- `cad toolchain golden` (new) builds the golden examples against `expected.json` and records
  date, result, examples and build123d version in the lock's `golden_regression` (spec §7.3),
  which until now said "arrives in M4". It is the regression step M8's upgrade will call.
Consequences: A commit can no longer carry a `report.md` from a different model state.

## D-034 M4 dry runs and what they found (2026-12-18)
Context: M4 task 5: two projects from scratch through `/cad-new` with text and an inbox
photo, then one change request each.
Decision:
- `inbox/` was empty, and Claude has no camera, so the photos are **synthetic sketches**
  (`cable-clip-sketch.png`, `wall-hook-sketch.png`, drawn with Pillow and labelled as
  stand-ins). They are gitignored inputs like any photo. The owner should repeat one
  `/cad-new` with a real photo to close that acceptance criterion.
- Results (all in the session transcript, renders read every round):
  - `cable-clip`: iter 1 (3 rounds) one 6 mm cable, one M4 screw; iter 2 (1 round, chat
    request) two cables side by side (`cable_count`), still one screw.
  - `wall-hook`: iter 1 (2 rounds) 2 kg bag, two M4 screws, auto orientation on its side
    (plate bending in the layer plane: 0.32, as modelled 0.63 across the layers would
    fail); iter 2 (1 round, web-style
    request) R1 2 → 3 kg, arm 6 → 7 mm and plate 7 → 8 mm, worst utilization 0.36.
  - `/cad-review wall-hook` with parameter probes; no file changed afterwards.
- Findings fixed in cadlib (commit "M4: hole check counts only closed holes ..."):
  a hole cut open at an edge passed the `hole` requirement (now: ≥ 270° of arc,
  `min_arc_deg`); `find_holes()` crashed on trimmed cylinders from overlapping holes
  (`Face.radius` is None).
- Findings left for later:
  - **M6**: `edit_project_file()` (ruamel round trip, width 100) re-wraps every long plain
    scalar it re-emits, so a one-field change from the web UI also rewrites unrelated lines
    (and left one trailing space). Fix before the web UI writes `project.yaml`: keep the
    original text of untouched scalars, or write the change as a minimal text edit.
  - The wall-hook review found that the strength cases assume no stress concentration while
    the arm's critical section sits at the sharp gusset corner, and that the model does not
    guard against screw holes overlapping on a short plate. Both are owner proposals, not
    applied.
Consequences: Both projects stay in `projects/` with `status: in-progress`; the owner can
archive them (`status: archived`) or keep them as real parts.
Owner review (2026-12-19): the M4 tasks were successful; M4 is complete.

## D-035 VS Code integration (2026-12-18)
Context: Spec §12, M5. The host runs VS Code 1.98.2 and cannot be updated (D-016).
Decision:
- **Task Buttons** = `spencerwmiles.vscode-task-buttons` (verified on the Marketplace on
  2026-12-18: display name "Task Buttons", ~74k installs). Its latest release 1.4.2 needs VS
  Code ^1.107, so it is pinned at **1.4.1** (engine ^1.96.2), the last release for 1.98. It
  runs `workbench.action.tasks.runTask` with the task label; the buttons are configured in
  `.vscode/settings.json` (`VsCodeTaskButtons.tasks`). Labels use codicons (`$(play) Web UI`,
  `$(tools) Build`, `$(eye) Preview`, `$(pulse) Doctor`) instead of the spec's emojis: they
  follow the theme color like the rest of the status bar.
- `.vscode/tasks.json`: `CAD: Web UI | Build | Preview | Doctor`, shell tasks calling `cad`.
  Build and Preview pass `${fileDirname}`; `cadlib.project.resolve` walks up to the project,
  so any file inside a project works. VS Code refuses to start them when no editor is active
  (it cannot resolve the variable); that is acceptable and documented in the README.
- `cad serve` exists as a placeholder that explains that the web UI arrives in M6 (exit 2),
  so the Web UI button is wired now and M6 only fills in the command.
- **Preview** (`cadlib.preview`, `cad preview`): runs model.py like the build but writes
  nothing to `output/`, and shows the same tree as the web scene (`tessellate.scene_groups`,
  split out of `build_scene`): `design` (parts + ghosted refs) and `print` (each part in its
  print orientation on its printer's bed, build volume, overhangs). Both groups are shown at
  once, so the print group starts beside the design along +X. The orientation and printer
  come from `pipeline.place_part`, extracted from `_run` and used by both, so the preview
  cannot disagree with `cad build` (test: all four golden examples). The viewer must be open;
  `OcpCadViewer.advanced.autostartTriggers` gets `from cadlib.preview import`, so opening any
  model.py opens it. Without a viewer the preview says how to open it (exit 2). ocp_vscode's
  own messages go to stderr, so `cad preview --json` stays parseable.
- **Pinned extensions** (`devcontainer.json`): the versions installed and working on 1.98.2:
  Python 2026.14.0, Pylance 2025.4.1, Ruff 2026.102.0, YAML 2.0.0, Task Buttons 1.4.1, OCP CAD
  Viewer 4.4.0. Claude Code stays unpinned: it should follow the Claude Code CLI that the
  devcontainer feature installs. Only OCP CAD Viewer is in `toolchain.lock.json`
  (`toolchain.TOOLCHAIN_EXTENSIONS`, it must equal ocp_vscode); the others are editor tools,
  so `cad doctor` checks them against the pin in devcontainer.json, not against the lock.
  `cad doctor` also checks the OCP extension against the installed ocp_vscode directly.
- Workspace settings: venv interpreter, Ruff from the venv (`ruff.importStrategy:
  fromEnvironment`, the version uv.lock pins) with format on save, `**/output/**` out of
  search, viewer theme dark, Z up, XY grid, camera `CENTER` (keeps the view angle between runs).
  The viewer has no unit setting; everything is mm by convention (build123d, printers.yaml).
Consequences: Upgrading the host VS Code allows newer extension pins; change them in
devcontainer.json and rebuild. The README screenshot has to come from the owner: Claude cannot
capture the VS Code window.
Update (owner review, 2026-12-19):
- **Preview layout.** Showing every part twice (design + print layout) was more than needed.
  The preview now shows each part once, as assembled, with two groups the tree can toggle:
  `refs` (ghosted) and `printer <id>` (bed plate under the parts' lowest point, centred, plus
  the build volume edges) of the largest printer the parts were assigned to. The print
  orientation per part is printed in the summary; the `*_print.png` renders show it. The
  web scene (`tessellate.build_scene`) keeps its design/print groups.
- **Build button → "Build Model"** (owner's name). `cad build` itself ran fine in the task
  environment; the button failed when the active file was outside every project (a note in
  `setup/`, a screenshot): `${fileDirname}` then resolves to no project. The tasks now pass
  `--active` (`cad build|preview --active <dir>`): outside a project it uses the most recently
  changed project (`project.last_changed`: model, yaml, requirements, requests, report.json)
  and prints a note naming it. Without `--active` the CLI stays strict.
- **Pins and auto-update.** `devcontainer.json` pins only take effect when Dev Containers
  installs an extension; ones already on disk (Python, Pylance, Ruff, YAML from M1) kept
  `pinned: false`, and overnight auto-update put Pylance 2026.4.1 (needs VS Code ^1.107) next
  to 2025.4.1. VS Code 1.98 refuses to load it and keeps 2025.4.1, but `cad doctor` took the
  highest folder version and failed. Now `installed_vscode_extension` counts only versions whose
  `engines.vscode` fits the server version, and its fix hint is
  `code --install-extension <id>@<version> --force`. The existing installs were reinstalled
  with `@version` (uninstall + install), which sets `pinned: true`. The incompatible Copilot
  updates on disk are the owner's own extensions and stay untouched.
- **Rebuild hang.** After "Rebuild Container" the container started at 10:17:53 but the VS
  Code server only at 10:22:20, after the owner's "Reload Window"; nothing ran in the
  container in between (no post-create, no server). The stall is on the host side (Dev
  Containers extension), which is not visible from inside. Next time: Dev Containers: Show
  Container Log, to find the step it waits on.
Owner check (2026-12-19): after Reload Window the status bar shows Web UI, Build Model, Preview
and Doctor and all four work; the preview shows the part once with the `printer` group; `cad
doctor` passes. Screenshot: `setup/m5-evidence/vscode-preview.png` (its terminal still shows
the doctor run from before the fix); `vscode.png` is the first layout (part twice).

## D-036 project.yaml: minimal text edits (2026-12-19, resolves the M6 item of D-034)
Context: D-034 found that `edit_project_file()` re-wraps every long scalar ruamel re-emits, so a
one-field change from the web UI rewrote unrelated lines.
Decision: `cadlib.project.minimal_yaml_edit` does a three-way line merge: ruamel dumps the file
before and after the change; the diff between the two dumps is the semantic change, and it is
applied to the original text. Where a changed line falls into a region that ruamel reformats,
that whole region is taken from the new dump. Trailing spaces ruamel leaves at wrap points are
dropped. The merged text must load to exactly the new data; otherwise the plain dump is written
(never wrong, only less minimal). The backend appends with `append_keeping_comments`, which
moves the comment block that followed the old last entry (the template's "# Requirement
example") below the new entry; ruamel would otherwise put the new entry after that comment.
Tested on every project and example yaml with random edits (`tests/test_web_units.py`).
Consequences: a web UI edit shows up in `git diff` as only the lines it changed.

## D-037 Web backend: structure and API (2026-12-19)
Context: Spec §13.1, §13.3, §13.4, M6 tasks 1–5, 7.
Decision:
- `webapp/backend` is a package (importable because the editable install puts the repo root
  on `sys.path`; it is not in the wheel): `app.py` (`create_app()`, routes), `changes.py`
  (edits), `files.py` (paths, uploads, thumbnails), `jobs.py` (builds), `claude_runs.py`,
  `events.py` (bus, watcher), `models.py` (request bodies; responses reuse `cadlib.schema`
  and cadlib's own JSON). New dependencies (ranges, uv.lock pins): fastapi 0.168, uvicorn
  [standard], watchfiles, python-multipart, pillow (already present); httpx for tests.
  SSE uses FastAPI's built-in `EventSourceResponse`, no sse-starlette.
- `cad serve [--port 8765] [--host 0.0.0.0] [--no-watch]`; `--dev` waits for M7.
- Endpoints: the §13.4 sketch, plus `GET /api/health`, `/api/config` (dropdown values),
  `/api/claude` (availability and the Agent SDK credit note), `GET|POST .../requests`,
  `GET .../thumbs/{name}`, `GET .../outputs.zip` (spec §13.3 downloads), `GET .../build`,
  `GET .../claude-runs[/{id}]` (metadata + condensed log, `?after=<seq>`).
  `GET /api/projects/{slug}` returns project.yaml plus the report, params.json, inputs,
  outputs, requests and the active build/run.
- What leaves a trace (spec §13.3, milestone task 3): requirement add/edit/confirm/archive and
  changes of purpose or print settings write project.yaml, a bullet under `## <date> — web UI`
  in requirements.md (the owner's optional note as a quote) and a pending `source: web`
  request. **Parameter overrides, name and status only write project.yaml**: a slider change
  needs a rebuild, not Claude, and a request per slider move would bury the real ones. An
  owner's rewrite of a `source: claude` requirement makes it `source: user`, like a confirm.
  Archive is `DELETE` (soft); ids are never reused.
- Creating a project calls `new_project(..., root=)` (new parameter), so the scaffold is the
  same as `cad new` (tested file by file); initial requirements and uploads follow, then one
  pending "Create the first model" request (form field `first_request`, default true), which
  the "Generate with Claude" run processes with `/cad-apply`. The skill now says what to do
  when model.py is still the placeholder.
- Uploads: the type is detected from the content and must match the extension (PNG/JPEG/GIF/
  WebP/BMP/TIFF/HEIC, STEP, STL ASCII or binary by size, BREP, IGES, F3D/3MF zip, OBJ,
  .md/.txt → `input/notes.md`); 415 otherwise, 413 above 200 MB. All files of a request are
  checked before anything is written; names are reduced to `[A-Za-z0-9._-]`; never
  overwrites (`-2` suffix). Thumbnails: PNG, 320 px, `input/images/.thumbs/` (gitignored with
  the images), made on upload and on demand; HEIC has none without a Pillow plugin.
- Files: only `input/`, `output/` (not `output/runs/`), `requests/` and the top-level text
  files of a project; `..`, `.`, empty segments, backslashes, NUL, absolute paths, drive
  letters and symlinks that leave the project are 400, missing files 404.
- Builds: `run_worker` in a thread; one per project (409), parallel across projects. The worker
  prints a marker line per finished stage (`--progress`), streamed as `build_progress`.
  Builds use the project.yaml overrides only, so `cad changelog` accepts their report.
- While Claude runs on a project, the backend refuses edits to it and builds of it (409):
  Claude edits the same files and builds itself.
Consequences: M7 builds on these endpoints; the OpenAPI schema is at `/api/openapi.json`.

## D-038 Headless Claude runs (2026-12-19)
Context: Spec §10.4, M6 task 6 (**VERIFY** flags), D-031 (permissions must be verified).
Decision:
- Command, verified with Claude Code 2.1.353: `claude -p "/cad-apply <slug>[ <instruction>]"
  --output-format stream-json --verbose --permission-mode acceptEdits --max-turns <N>`.
  `--max-turns` works but is not listed in `--help`. Default 100 turns (the e2e run needed 10;
  a 5-round iteration with render reads needs far more), per run 1–500.
- The run starts in the repository that holds `projects/` (CLAUDE.md, `.claude/`), with stdin
  closed, its own process group and `CLAUDECODE` removed from the environment.
- Stream parsing: `system/init` → init, assistant `text` and `tool_use` (Bash command, file
  path, first code line) → text/tool, `tool_result` → 400-character preview, `result` →
  result (turns, duration, cost); thinking, rate-limit and other events stay in the raw stream
  only. Files: `output/runs/<id>.stream.jsonl` (raw), `<id>.log.jsonl` (condensed, numbered),
  `<id>.json` (metadata). `cad build` now keeps `output/runs/` (`build.KEEP_IN_OUTPUT`) and
  `report.json` does not list it, so a run's own builds do not delete its log.
- Locks: one run per project and one globally, held by the backend process; `output/runs/
  active.json` shows the running run and is cleared at the end. On startup a leftover
  `running` run becomes `interrupted`.
- Cancel: SIGTERM to the process group, SIGKILL after 5 s. Status `cancelled`.
- End-to-end check (2026-12-19), with the real CLI, in a git worktree on the scratch branch
  `m6-e2e-scratch` so main stayed clean: R5 of `wall-hook` was edited through the API (strap
  40 → 45 mm), then `POST .../claude-runs`. Claude processed the request, widened the hook to
  48 mm, built, read the renders, marked the request done, wrote the changelog and committed
  `wall-hook: iter 3` (10 turns, 36 s). The browser stream had 23 `run_log` and 5
  `project_changed` events. A second run was cancelled after its first tool call (exit 143,
  no process left). Evidence: `setup/m6-evidence/`.
- Finding (answers D-031): `acceptEdits` plus the allow list are enough for `cad`, `python`,
  Read/Edit and `git add/commit`. Refused in `-p` mode: `cd <dir> && git ...` (a built-in
  check against repository configuration from another directory) and `git -C <dir> ...`
  (not in the allow list). Claude recovered by itself; the `cad-apply` skill now says to stay
  in the repository root. The allow list is unchanged.
- Finding: the e2e run re-pointed the venv's editable `cadlib` install to the worktree. The
  build123d-mcp server, which every Claude session starts, ran `uv run --frozen`, and
  `uv run` syncs `/opt/venv` to the checkout it runs in; after the worktree was removed, `cad`
  could not import `cadlib` (restored with `uv sync --frozen`). `.mcp.json` now has
  `uv run --frozen --no-sync` (amends D-012): the venv is synced by post-create and checked by
  `cad doctor`; the server only uses it. Checked: a session in a second checkout leaves the
  install alone, and `cad doctor` passes. Any second checkout sharing `/opt/venv` (also Claude
  Code's `--worktree`) had this problem.
Consequences: Builds started by Claude inside a cancelled run may outlive it (the worker has
its own session); its timeout still ends it. Which of the two runs re-pointed the install
first cannot be told afterwards; both run logs are complete (all events numbered from 1).

## D-039 Local-only guards without login (2026-12-19)
Context: Spec §2 and §13.1: single user, no authentication. But any web page open in the same
browser can send requests to `localhost:8765`, and this server edits files and starts Claude.
Decision: middleware refuses (403) any request whose `Host` is not `localhost`, `127.0.0.1`
or `[::1]` (any port; blocks DNS rebinding) and any POST/PUT/PATCH/DELETE whose `Origin` is
present but not one of those hosts, or `null` (blocks cross-site form posts). Requests without
`Origin` (curl, the CLI) are allowed. `create_app(allowed_hosts=...)` can widen the list.
Consequences: Opening the app through the container's IP address instead of the forwarded
localhost port is refused.

## D-040 Live sync (2026-12-19)
Context: Spec §13.1 (watchfiles → SSE), M6 task 5: a `model.py` edit must reach the browser
within about a second.
Decision: `watchfiles.awatch` on `projects/` (debounce 300 ms), changes grouped per project
into one `project_changed {slug, areas, files, count}`. Ignored: `output/runs/` (streamed as
`run_log`), `.thumbs`, `__pycache__`, hidden files. Changes that only touch build results
(`output/`, `report.md`) are held until they have been quiet for 1 s, so a build gives 1–3
events instead of a dozen. `GET /api/events?slug=` filters to one project. Measured in the
test: a `model.py` write arrives in about 0.08 s.
Consequences: A UI reload on `project_changed` with area `output` reloads the viewer once
per build.

## D-041 Web frontend: stack and structure (2026-12-19)
Context: Spec §13.1–13.3, M7 tasks 1–3 and 5.
Decision:
- `webapp/frontend`: Vite 8, React 19, TypeScript 7, Tailwind CSS 4. All npm versions are exact
  pins in `package.json` with `package-lock.json` committed; `npm ci` + `npm run build` run in
  post-create; `dist/` stays gitignored and is served by `cad serve`. shadcn/ui is used the way
  it is meant to be: its component pattern (Radix primitives via the `radix-ui` package,
  `class-variance-authority`, `tailwind-merge`, CSS variables), written into
  `src/components/ui/` by hand instead of with the shadcn CLI. Dropdowns are native `<select>`
  elements (dense, keyboard friendly). Icons: lucide-react. Panes: react-resizable-panels 4
  (layout kept in localStorage).
- No client-side cache library: `src/store.tsx` holds the config, the project list, the
  selected project's detail and build/run activity, and re-reads them from the API on SSE
  `project_changed`, `build_progress` and `run_log` (one EventSource for the app). Files stay
  the only state; the browser keeps nothing but view preferences (view mode, toggles, tab).
  The selected project is in the URL hash (`#/p/<slug>`).
- What the UI changes and what it leaves: requirement add/edit/confirm/archive and print
  settings go through the M6 endpoints (each leaves the trace of D-037); print settings are
  edited locally and saved with one button and an optional note, so a request is created per
  decision, not per dropdown click. Slider changes are saved as overrides only when
  **Rebuild** is pressed; an override equal to the model's default is removed (`null`). A
  free-text change request can be added for Claude without touching a requirement.
- Requirement status shown: the computed status from report.json, the declared one for
  requirements without a check; `source: claude` shows as *proposed*. The check editor has a
  form per check type (`bbox`, `dimension`, `clearance`, `hole`, `ref_clearance`, `load`).
- The iteration in the status line is the newest `## iter N` heading of `changelog.md`.
- Dark/light: CSS variables switched by `prefers-color-scheme`; the viewer uses
  `theme: "browser"`. English UI texts.
Consequences: `npm run build` (tsc + vite) is the frontend check CI needs in M8. The bundle is
about 2 MB (three.js inside three-cad-viewer); it is served locally, so no code splitting.

## D-042 Viewer integration (2026-12-19)
Context: Spec §13.3 "Viewer", M7 task 4, D-014.
Decision:
- `CadViewer.tsx` follows OCP CAD Viewer's own host code (ocp-viewer-core 1.3.0 `page.js`,
  `render.js` in the installed extension): one `Display` and one `Viewer` per page, built with
  the same display options object, glass mode, `clear()` + `render()` per scene,
  `resizeCadView()` only after the first render (it throws before), on a ResizeObserver.
- Design vs. print view renders only `/Group/design` or `/Group/print` of `scene.json` (bounds,
  grid and camera fit what is shown). Bed + build volume, overhangs, all refs and single refs
  are leaf visibility states (`setStates`), toggled without a new render.
- Reloads: the scene is fetched again on every `project_changed` of the project that touches
  `output/`, on the `scene` stage of a running build (the model appears before renders and
  checks are done) and when a build or Claude run ends; an identical scene is not rendered
  again. On a rebuild in the same view the camera (position, quaternion, target, zoom) and an
  active measure tool are carried over.
- Measure: the toolbar buttons call `display.setTool("distance" | "properties")`, the same
  handler as the viewer's own buttons (D-014: `viewer.activateTool()` alone only sets state);
  `viewer.state.subscribe("activeTool" | "activeTab")` keeps both toolbars in sync. Angles
  are part of the distance tool since three-cad-viewer 3.5.0 (no separate angle button
  upstream). Clip opens the viewer's Clip tab.
- The bbox overlay is drawn by the UI from report.json: per part and the assembly in design
  view; per part in print orientation (the chosen candidate's size) with orientation and
  printer in print view.
- The viewer element is its own stacking context (`isolation: isolate`); otherwise its toolbar
  and tree are drawn above the app's dialogs.
Consequences: Measurements are mesh based (built-in backend, no Python measure server), as in
D-014: a tessellated hole measures slightly differently from the exact B-rep value.

## D-043 `cad serve` options, stale-build hint, emptied YAML maps (2026-12-19)
Context: M7 acceptance needs the golden examples in the browser, live sync from VS Code
needs to show an unbuilt `model.py` edit, and testing the UI found a backend bug.
Decision:
- `cad serve --projects-dir <dir>` serves another folder (sets `CAD_PROJECTS_DIR`, which the
  build worker reads too); `cad serve --projects-dir examples` shows the golden examples.
  `cad serve --dev` starts `npm run dev` (Vite on 5173, proxying `/api` to the backend with
  `changeOrigin`, so the D-039 guards accept it) and stops it with the server. Without a
  built frontend, `cad serve` prints how to build it.
- `GET /api/projects/{slug}` has `stale`: the source files newer than `output/report.json`
  (`model.py`, `project.yaml`, `analysis.py`), the same rule `cad changelog` applies. The UI
  shows "… changed after the last build" with a Rebuild button.
- Bug fixed: removing the last parameter override (or orientation entry) returned 500 when
  the map's key carried a comment, as the template's `params: {}  # ...` does. ruamel dumps an
  emptied block map as `params:  # ...` + `{}` on the next line, which it cannot load again,
  so the D-036 merge had no valid target. `changes._restyle` switches an emptied collection
  back to flow style; test `test_emptied_collections_with_comments_round_trip` (fails without
  the fix) checks that set + remove gives back the original text.
Consequences: The examples' `params: {}` has no comment, which is why the M6 tests missed it.

## D-044 `cad toolchain upgrade` with rollback; upgrade dry run (2026-12-19)
Context: Spec §7.3, M8 task 1. Upstream on 2026-12-19 (`cad toolchain outdated`): every locked
component is at its latest stable release except build123d (0.15.0), which build123d-mcp 0.3.92
and bd_warehouse 0.4.0 still cap at `<0.14` (as in D-011).
Decision:
- `cadlib/upgrade.py`, `cad toolchain upgrade [NAME[==VERSION] ...] [--dry-run]`. Components are
  the lock's `python` and `npm` entries; no name means all of them at their latest stable
  release (PyPI: newest non-yanked, non-pre-release; npm: the `latest` tag). It refuses to start
  when the pins already differ from the lock.
- Order: snapshot (pyproject.toml, uv.lock, the lock, devcontainer.json, package.json +
  package-lock.json, `toolchain/docs`, `toolchain/third_party`, `.claude/skills/b123d-*`) →
  pins → `uv lock` → `uv sync --frozen` → `npm install` + frontend build (npm pins only) →
  `cad toolchain skills` → `cad toolchain docs` (+ API index) → golden regression →
  `cad toolchain lock` (refuses unless installed = pinned) + the golden result → `cad doctor
  --no-vscode`. Any failure, Ctrl+C or a bad pin edit restores the snapshot, re-syncs the venv
  (`npm ci` + build if npm moved) and verifies with `cad doctor --no-vscode`. A failed rollback
  keeps the snapshot and says where (exit 2). Exit 1 = rejected and rolled back.
- Steps after the venv changes run in subprocesses: the running process keeps the old modules.
  `toolchain.golden_regression()` is split out of `run_golden()` so the upgrade can record the
  golden result in the lock it writes.
- `ocp_vscode` moves the `bernhard-42.ocp-cad-viewer@` pin in devcontainer.json with it (D-011).
  The extension's own compatibility with the host's VS Code is not checked; the upgrade says
  to rebuild the container.
- `cad doctor --no-vscode` skips the installed VS Code extensions: they cannot match before a
  container rebuild, and CI has no VS Code.
- `cad toolchain outdated` shows locked vs. latest stable and changes nothing.
Dry runs (output in `setup/m8-evidence/`):
- Incompatible pin, `cad toolchain upgrade build123d==0.15.0`: rejected at `uv lock` after 2 s
  with uv's reason (bd-warehouse 0.4.0 needs build123d `>=0.12,<0.14`), rolled back, doctor
  green; pyproject.toml, uv.lock and the lock file byte-identical (sha256).
- Full path, simulated with a pin change (nothing is upgradable upstream):
  `cad toolchain upgrade pyvista==0.49.2 --dry-run` ran every step in 152 s: `uv lock`,
  `uv sync` (pyvista 0.49.2 installed: `cad toolchain lock` only succeeds when installed =
  pinned), skills and docs fetched again, golden regression 4 passed, lock written, doctor green;
  then rolled back and re-synced (pyvista 0.49.3), files byte-identical, `git status` clean.
- `tests/test_upgrade.py` (20 tests) fails every step in turn with fake steps and checks that
  the repo tree is restored byte for byte, including new skill and docs folders.
Consequences: The cad-toolchain skill drives upgrades (plan with `outdated`, `--dry-run` first,
log the result here). An upgrade re-syncs the shared venv: restart `cad serve` and MCP sessions.

## D-045 Guard hook: bypass review (2026-12-19, extends D-006)
Context: M8 task 5. Probing the M0 guard with 31 commands that should be blocked let 28
through, among them `shutil.rmtree('.')` from the repo root, `GIT_CONFIG_COUNT=1
GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push git p`, `git --config-env=alias.p=VAR p`,
`$(echo git) push`, `git-push`, `subprocess.run(['rm','-rf','projects/x'])`,
`rsync --delete`, `tar --remove-files`, `bash evil.sh` and every Bash write into `.git/`.
Decision:
- `$(...)`, backticks and `<(...)` are analyzed on their own and replaced by an unresolvable
  value, so a command word, git subcommand or target built at run time is judged as unknown
  (blocked where it matters). A variable as command word is expanded; dashed `git-<cmd>` and
  `git http-push` are git pushes; `export` and `VAR=` prefixes feed the alias lookup, which
  now runs `git config` with the command's `-c`, `--config-env` and environment (so
  `GIT_CONFIG_*`, `include.path`, `GIT_CONFIG_GLOBAL` are seen). Git aliases that run shell
  commands (`!...`) are blocked, both when created and when used.
- Scripts are read: `bash|sh|source|. FILE`, `./FILE`, `python|node|perl|ruby FILE`, `< FILE`
  and heredocs are checked as shell commands or as code. A program piped into a shell or
  interpreter, `sh -c "$(...)"` and `eval "$(...)"` are blocked as unverifiable. Quoted
  heredocs fed to other commands (`cat > f <<'EOF'`) are data and not checked as commands.
- Code (inline, scripts, heredocs): string lists such as `["git", "push"]` and string
  literals with shell syntax are analyzed as commands; `git … push` in code is a push;
  `rmtree`/`rmSync`/`rm_rf`/`os.rename`/... must have a literal path argument (a variable or
  `'proj' + 'ects'` cannot be verified and is blocked), and the path is checked like `rm -r`.
- New deletion paths: `rsync --delete*` (destination), `tar --remove-files`, `zip -m`,
  `rename`, `git stash --all` (takes the gitignored inputs), `xargs rm -r|rmdir|mv` with
  stdin targets, a `cd` to an unknown folder before a relative delete.
- Rule 4 in Bash: redirections, `tee`, `cp`/`install`/`ln` (destination), `mv`, `sed -i`,
  `dd of=`, `truncate`, `touch`, `chmod` into `.git/`, and file writes in code. `rm` inside
  `.git/` stays allowed (a stale `index.lock`).
- `gh api` writes (non-GET, or fields without `-X GET`) to `git/refs|commits|trees|blobs|tags`,
  `contents`, `merges`, `pulls`, and GraphQL mutations such as `createCommitOnBranch` count
  as pushes.
- Nesting deeper than 8 levels is blocked (it was allowed before).
Tests: `tests/test_guard.py` 148 → 258 cases: every probe, scripts and heredocs, commands
that look similar but must stay allowed (`git stash -u`, `cp .git/config /tmp`, `a.push(1)`
in Node, `rm -f .git/index.lock`, quoted heredocs with backticks), and the repo's own scripts
(`post-create.sh`, `ci.sh`, `session_start.sh`, `container.sh`).
Consequences: More false positives: a grep pattern or message that contains `$(...)` with a
push or delete is analyzed as code; a script with `rmtree(variable)` is blocked; the guard's
own source cannot be run as a script. Claude rewords (the block message says how) or uses the
Edit/Write tools. It stays a safety net: a program that builds its commands from data (base64,
network) cannot be verified statically. VS Code forwards the host's git credentials into the
container, so the guard and `permissions.deny` are what stand between Claude and a push.
Two false positives found while writing this milestone were fixed and are tested: a path in
command position is read as a script only if it is executable (a quoted `Path('x.md')` in
`python -c` made the guard read a Markdown file as shell), and an escaped \` is a literal
backtick.

## D-046 CI, web UI smoke test, deterministic live sync (2026-12-19)
Context: Spec §15, M8 tasks 2 and 3.
Decision:
- `.github/workflows/ci.yml` (push to main, pull requests, manual): `devcontainers/ci@v0.3`
  builds `.devcontainer/` (image + features, postCreateCommand) and runs `.github/ci.sh` in it
  as the remote user. One script for CI and local runs: `uv lock --check`, `uv sync --frozen`,
  `ruff check` + `ruff format --check`, `pytest`, `cad build` of every golden example (fails if
  a committed `examples/*/report.md` changes), `npm ci` + `npm run build`, the smoke test, and
  `cad doctor --no-vscode`. No Claude calls; no secrets; `permissions: contents: read`. The
  image is not cached between runs (it would need a registry push), so every run builds it.
- Playwright smoke test (`webapp/frontend/e2e/`, `npm run smoke`, `@playwright/test` 1.66.1
  pinned): a temporary copy of `examples/mounting-plate` is built and served by `cad serve`;
  the test opens the project, waits for the viewer canvas and the bbox overlay, adds a
  requirement in the UI and checks `project.yaml`, `requirements.md` and the pending request
  on disk, with no page errors. Headless Chromium with SwiftShader; `playwright install
  --only-shell chromium` downloads the browser (not in the image; its libraries are, D-014).
- A flaky test surfaced while preparing CI: `test_sse_build_output_is_coalesced` got 4 events
  instead of at most 3 under load, because a build that paused for more than 1 s between writes
  flushed its held output early (D-040). `watch_projects` now holds build output while the
  server's own build of that project runs (`BuildManager.is_running`) and flushes it when the
  build ends; the 1 s quiet timer still covers terminal builds. Passed 3 × in parallel.
Local result (this container, 2026-12-19): `bash .github/ci.sh` passed in 2.5 min (610 tests,
4 examples, reports unchanged, doctor 20/20). The GitHub run needs the owner's push.
Consequences: A pin change without `uv lock`, an unformatted file, a changed golden report or
a broken UI flow fails CI. The README links the CI badge relative to the repo, so it works for
any owner or fork.

## D-047 Viewer grid through the origin; print view origin at the bed corner (2026-12-19)
Context: Owner feedback: the model always seemed to float in the air, away from the origin.
The parts were not: every model stands on z = 0 in design coordinates. three-cad-viewer and
OCP CAD Viewer draw the XY grid as a floor by default (`centerGrid: false`), half the grid size
below the origin, so the parts hovered tens of millimetres above it. In the print view the bed
spanned x 0..w but y -d/2..d/2, so the origin sat in the middle of its left edge.
Decision:
- Web viewer (`CadViewer.tsx`) and VS Code preview (`show(..., axes0=True, center_grid=True)`):
  the XY grid lies in z = 0 through the origin, where the parts stand.
- Print view (`tessellate.build_scene`): the origin is the front-left corner of the bed, as on
  the printer; the bed spans x 0..w, y 0..d, the part stands in its middle. Without a fitting
  printer, the part's footprint starts at the origin. Several parts keep one bed each along X.
  Test: `test_print_view_origin_is_the_front_left_bed_corner`.
- Not changed: design coordinates (each model.py's choice, mostly centred in XY on z = 0), the
  STL (centred in XY on z = 0; slicers place it themselves) and the VS Code preview's bed,
  which stays centred under the assembled parts as context.
Consequences: Grid labels in the print view read bed coordinates. Existing projects need a
rebuild (`cad build`) for the new print scene; the grid change needs no rebuild.

## D-048 Cache only the VS Code extensions across rebuilds (2026-12-20)
Context: Owner's rebuild check (M8): the container was rebuilt, but VS Code waited forever and
attached only after **Developer: Reload Window**. The Ruff extension was also missing again:
`cad doctor` found no `charliermarsh.ruff` folder, while `code --install-extension` answered
"already installed". The server log shows why: on 2026-12-19 VS Code deleted Ruff 2026.102.0
from disk ("Deleting extensions marked as removed"), but its entry stayed in
`extensions/extensions.json`. The logs do not say why it was marked as removed. Both
problems come from state of the old container that the D-019 volume carried over: it held all
of `~/.vscode-server` (server binaries, server data, logs, extension registry).
Decision:
- The volume holds only `~/.vscode-server/extensions` (`vscode-extensions-${devcontainerId}`),
  as the VS Code docs ("Avoiding extension reinstalls on container rebuild") show. The server
  itself (about 100 MB) is downloaded again for each new container. The Dockerfile creates
  `~/.vscode-server` and the mount point owned by `vscode`.
- `container.sh reset-vscode-server` now removes the extensions volume; `status` lists it.
- The stale Ruff entry in the running container was repaired with
  `code --uninstall-extension charliermarsh.ruff` and a pinned reinstall; doctor 27/27.
Consequences: The new volume name starts empty, so the first rebuild installs the extensions
once; the old `vscode-server-<id>` volume stays unused until removed by hand (`docker volume
ls`, `docker volume rm`). That this fixes the attach hang is an inference from the logs and
the VS Code docs: it was not reproduced, because a rebuild cannot be run from inside the
container. The owner's next rebuild is the check (M8 criterion 3).

## D-049 Drawing libraries in the locked toolchain; copyable run log (2026-12-20)
Context: The owner asked to add the drawing libraries to the locked toolchain (offered in
D-027), and to make the web UI's run log copyable, after a headless run showed "A variable in
this command can't be checked before it runs".
Decision:
- `build123d-drafting-helpers==0.15.5` and `resvg-py==0.5.0`, the installed versions, are exact
  pins in `pyproject.toml`; `uv lock` changed only the two specifiers, nothing was reinstalled.
  `cad toolchain lock` adds them to `toolchain.lock.json` → `python`, so `cad doctor` checks
  them (29 checks) and `cad toolchain outdated` / `upgrade` treat them as components. Golden
  regression re-recorded: 4 passed.
- The message came from Claude Code's own permission check, not from the guard hook: headless
  runs cannot ask for approval, so a command outside the allow list is refused (a `for` loop
  over `$f` paths, `sed -i` or a heredoc chained with other commands, a file in `/tmp`). Claude
  saw the refusal and retried with plain commands; the run succeeded (4 refusals in 49 turns).
  `condense()` now marks such results `denied` (from `tool_result_meta` →
  `permission_decision.decision == "reject"`), and the run log shows them in amber as "Not
  run" instead of as an error. CLAUDE.md §6 tells Claude to prefer plain commands in headless
  runs.
- Run log: a **Copy** button puts the whole log on the clipboard as plain text (header with
  run id, status and the path of the full `stream.jsonl`; results indented under their call;
  errors and refusals tagged). Tool calls wrap instead of being cut off, and error results
  start expanded so they can be selected.
- The `cad-new` and `cad-apply` skill descriptions list more ways of asking, and CLAUDE.md §3
  maps requests to skills, so the owner does not need to type the slash commands.
Consequences: Refused calls cost a turn but do not fail a run. Widening the allow list in
`.claude/settings.json` would avoid them; it is left as is, because every entry there also
applies to interactive sessions.

## D-050 Failed builds blanked the web UI; error boundaries (2026-12-20)
Context: Owner report: after a "New project" run with Claude, the web UI went completely white
and stayed white. Replaying the real run (a stand-in `claude` on `PATH` that replays its
`stream.jsonl` and files) found it: round 1 of that run wrote an invalid `project.yaml`, so the
build failed. A failed build stores `report.json` → `build.error` as an object (`stage`,
`type`, `message`, `file`, `line`, `excerpt`, `traceback`; `cadlib.pipeline`), but the
frontend typed it as a string and rendered it as a React child (React error #31). With no
error boundary, React unmounted the whole app. Every failed build did this (a model.py error
too), and reopening the project crashed again as long as that report stayed. The same object
made the build toast read "Build failed: [object Object]".
Decision:
- `BuildError` type; `buildErrorLine()` (toast) and `buildErrorText()` (status panel: message,
  file:line, excerpt, traceback; selectable) in `lib/utils.ts`.
- An `ErrorBoundary` around each pane (project list, project panel, viewer), reset on a
  project switch: a render error now shows the message with **Copy error** and **Try again**
  in that pane, and the rest of the page keeps working.
- The Playwright smoke test now breaks `model.py`, presses Rebuild, and expects the error in
  the status panel with no page error.
Consequences: The replay was run with the fixed build: the failed build shows its YAML
error, the page stays up. The bug was in M7 (D-041); the tests had only checked failed
builds through the API, not in the browser.

## D-051 Upgrade build123d-mcp 0.3.92 → 0.3.93 (2026-12-20)
Context: `cad toolchain outdated` showed 0.3.93; the owner ran the dry run (passed in 77 s) and
asked for the upgrade.
Decision: `cad toolchain upgrade build123d-mcp==0.3.93`: uv lock, uv sync, skills and docs
refreshed, golden regression 4 passed, lock rewritten, doctor green; 81 s, exit 0. Upstream
changes: support for build123d 0.15 (`nanocct` bindings; the published requirement stays
`build123d<0.14` until bd_warehouse allows newer), `render_view` of imported STL fixed,
sandbox import fix. The vendored `b123d-modeling` and `b123d-repair` skills gained a note on
`nanocct` for build123d 0.15+ (not relevant at the locked 0.13.0). Offline docs:
`toolchain/docs/build123d-mcp-0.3.93/`.
Consequences: Running sessions keep the old MCP server process until Claude Code restarts.
build123d 0.15 itself stays blocked by bd_warehouse 0.4.0 (`build123d<0.14`).

## D-052 Parameter names on drawings and in the 3D viewer (2026-12-20)
Context: The owner asked to see which named parameter belongs to which line, and chose
options A (names on the drawing) and B (named dimension lines in the 3D viewer) of three; C
(rebuild with a nudged value and colour the faces that move) was left for later.
Decision:
- One source: `critical_dims()` in model.py. `Linear` and `Diameter` (and `holes()`) take
  `param="<Params field>"`. The build checks the name (unknown → warning, the dimension stays
  without it) and fills in the parameter's value.
- Label: "width = 50" when the measured length equals the parameter (±0.005 mm), "34 (gap)"
  when the parameter only drives it (gap plus clearance), "Ø4.65 (screw)" for a string
  parameter. The measured value is always what is shown.
- Drawing: a longer label that finds no room falls back to the plain value (reason in the
  report). If dimensions are skipped, placement is retried with them first (up to 3 orders;
  the order that draws the most wins): longer labels had pushed the shelf bracket's gusset
  off the sheet. An overall dimension that a critical one already shows is not drawn twice.
- Viewer: the build writes `output/viewer/dims.json` (`drawing.scene_dims()`, design
  coordinates) before `scene.json`. A linear dimension's line lies outside the part's
  bounding box on the side nearest its points, never out along a thin direction (a plate's
  thickness) while a wide one is left; further lines on that side step outwards. Holes: centres,
  axis, diameter.
- `DimOverlay` draws them as SVG over the three-cad-viewer canvas, projected with the
  viewer's camera matrices and redrawn only when the camera or the canvas moved (a
  requestAnimationFrame check). Not three.js objects: three-cad-viewer bundles its own
  three.js, and objects from a second copy in its scene are fragile; SVG labels also stay
  sharp and clickable. Named lines blue, others grey; labels are kept on the canvas and moved
  apart when they overlap.
- Interaction: **Dims** toggle (design view, saved with the viewer settings). Hovering a
  parameter row highlights its line in orange and fades the rest, also with Dims off (then
  only that line shows). Hovering a label highlights the row; clicking it scrolls to the
  slider and focuses it. A tag icon marks parameters that have a line.
- The golden examples name their dimensions (mounting plate: length, width, thickness,
  hole_inset, screw; box: length, width, height, wall, floor, lip_height; bracket:
  arm_length, width, arm_thickness, plate_thickness, gusset, screw_spacing; adapter:
  sleeve_height). CLAUDE.md §4, `cad-new` and `cad-review` ask for `param=` on every length
  parameter.
Consequences: Existing projects show their dimensions without names until their
`critical_dims()` gets `param=` (a model change, so an iteration). Lines are drawn on top of
the model, also where the part hides them, as in most CAD annotation views. Print view shows
no lines (dims are in design coordinates). Tests: label rules, fallback, placement,
unknown parameter, golden `dims.json`, and the smoke test hovers `thickness`.

## D-053 Release 1.0: projects stay local, two example projects, setup/ → docs/ (2026-12-21)
Context: The repo is meant to be cloned by other people who design their own parts. Until
now every project in `projects/` was committed (one commit per iteration, D-001), so a fork
carried the owner's projects and every user's own projects ended up in their public history.
`setup/` held the bootstrap material (milestones, bootstrap prompt, 4.7 MB of evidence),
which a user of the workspace does not need.
Decision:
- `.gitignore` ignores `projects/*` except `projects/example-*/`. Two finished projects ship
  as examples: `example-cable-clip` and `example-wall-hook` (copies of `cable-clip` iter 3 and
  `wall-hook` iter 3 with the new slug and name, their synthetic input sketches included, no
  parameter overrides). The owner's projects were untracked with `git rm --cached` and stay on
  disk; the guard still forbids deleting or moving project folders, which matters more now
  that git cannot restore them.
- The workflow (CLAUDE.md §3 and §7, `cad-new`, `cad-apply`) still writes `changelog.md` with
  `cad changelog` every iteration, and commits only when the project is tracked by git
  (`git check-ignore -q projects/<slug>` fails): the examples, or every project if a user
  removes the ignore rule or keeps `projects/` in a repository of its own.
- `setup/spec.md` and `setup/decisions.md` move to `docs/` (code cites `spec §n` and `D-nnn`
  in many places); milestones, bootstrap prompt and evidence are removed (git history before
  the 1.0 commit). README rewritten short; three new screenshots in `docs/screenshots/`.
- Version 1.0.0 in `pyproject.toml` and `webapp/frontend/package.json`, tag `v1.0.0`.
Consequences: A fresh clone shows the two examples in the web UI right away. Users back up
`projects/` themselves; `changelog.md` and `requests/` remain the per-project history. The
golden examples in `examples/` stay the regression suite (expected values); CI also builds
the `example-*` projects and fails if their committed `report.md` changes. Ruff skips
gitignored files, so a user's own `model.py` never fails CI.

## D-054 Change dialog with photos, model and effort per Claude run (2026-12-22)
Context: Owner feedback after testing the workflow: the "+ instruction" field was one line,
too small for a real change description; photos could not be attached to a change; and
neither the new-project dialog nor the change field said which model and effort level the
run would use.
Decision:
- "Apply changes with Claude…" (and "Generate with Claude…" before the first build) opens a
  change dialog like the new-project dialog: a large text field, drag-and-drop photos and
  reference files, the pending requests (Claude handles them too), and the model and effort.
  "Save as request" writes one request; "Apply with Claude" writes it and starts the run.
  The one-line instruction field and the separate request box are gone.
- The text and the files become one request (`POST …/requests/with-files`, multipart): the
  files go to `input/` like any upload (type checked by content, all checked before anything
  is written), the request body lists them under "Files added with this request (read
  them)". The run prompt stays `/cad-apply <slug>`; `cad-apply` reads every listed file.
  Files on disk stay the only state: the VS Code chat and the next session see the same.
- `RunCreate` takes `model` (CLI alias: fable, opus, sonnet, haiku) and `effort` (low …
  max); the backend passes `--model`/`--effort` to `claude -p`, refuses unknown values (422)
  and stores both in the run metadata and its first log event. `/api/claude` lists the
  choices with a hint and the cost relative to Opus (API list prices 2026-11: Fable 2×,
  Sonnet 0.5×, Haiku 0.025×), and three recommended presets (`claude_runs.RECOMMENDED`):
  new model → Opus · high; small change → Opus · medium; change with photos, more than 400
  characters or 3+ pending requests → Opus · high. Opus is the default model line; Fable is
  offered for hard cases Opus got wrong (about twice the cost), Sonnet and Haiku for small
  edits. The dialog preselects the preset, says why, and offers "recommended" again after
  the owner picks another. The run log header and the "last run" line show the model alias,
  effort and the exact model id from the init event.
Consequences: Aliases follow the CLI (an alias names the latest model of its line), so the
labels carry no version numbers; the init event shows what actually ran. Older runs
without model/effort show the CLI default. The smoke test saves a change with a photo
through the dialog (it never starts a run: that would use the plan's usage limits).

## D-055 Requirements: concise but complete, always shown in full (2026-12-22)
Context: The owner found the requirement list too wordy to scan (one assumption note ran to
five lines). A first answer (one short line in `text`, the background in a `detail` field
shown on hover) was rejected before it was committed: the owner reads the whole text to
spot hidden faults, so nothing may be hidden; the texts must get simpler, not shorter at
the cost of information, and may take more than one line.
Decision: No new field. `text` is concise but complete: what must hold and its numbers,
plus each assumption and limit the owner must judge ("size assumed, not measured"); no
filler, repeated context, arithmetic, parameter names or description of how the model
solves it; verification stays in `evidence`. Usually one sentence, at most two or three;
a requirement that covers several things is split. CLAUDE.md §2, `cad-new`, `cad-apply` and
`cad-review` say so. The web UI shows every word of `text` (no clamp); the editor's text
field is multi-line (Ctrl+Enter saves).
Consequences: Existing projects keep their texts until an iteration rewrites them (a
requirement edit, so a pending request and a rebuild). The golden examples need no change.

## D-056 Overhangs are info: support is fine (2026-12-22)
Context: The owner: "don't be too critical about overhangs, sometimes it is fine to print
with support". The overhang check was a warning, and CLAUDE.md asks for every warning to be
fixed or explained, so runs spent effort (and design compromises) on removing support.
Decision: `print_rules.yaml` → `overhang_severity: info` (new rule; `warning` restores the
old behaviour). As info, a part with overhangs gets status `info` (ℹ, counted as info like
the first-layer chamfer note), not `fail`: a failed check counts as a warning whatever its
severity, which would have kept the project's dot amber. The message is unchanged ("needs
support or bridging"); the print render still shows overhangs in red, and
`orientation: auto` still prefers less support.
CLAUDE.md §4 and `cad-review`: avoid support only when it costs nothing, never weaken,
distort or complicate a part or spend a round on it; say where support is needed.
Consequences: The golden `report.md` files change in the Overhangs rows (warning → info)
and, for the adapter, the bracket, the cable clip and the wall hook, in the status line
(one warning fewer, one info more); rebuilt with this change, and `expected.json` of the
bracket and the adapter expects 0 warnings. Local projects show the new severity after
their next build.

## D-057 Dimension lines: tick boxes per row, measured lines, lag-free overlay (2026-12-22)
Context: Owner feedback on D-052: the labels trailed the model while rotating; some lines
had names and sliders and others did not, without saying why; all lines were drawn at once.
Decision:
- Lag: three-cad-viewer calls `viewer.onAfterRender` at the end of every paint. CadViewer
  exposes it as `ViewerHandle.onRender`; DimOverlay writes the line and label positions
  straight into the DOM there (same task as the WebGL draw) and after each React commit,
  instead of polling the camera in requestAnimationFrame and re-rendering through React
  state, which painted a frame or more late. The smoke test drags the camera and checks the
  label has moved before the event handlers return.
- Which lines: a tick box at the end of each parameter row shows that parameter's lines
  (on by default, "–" when `critical_dims()` draws none). "Measured dimensions" below the
  parameters lists the lines without a parameter (results of the geometry, often a
  requirement check): a lock icon, the name, the requirement id, the value, a tick box (on
  by default when the line checks a requirement, else off), "show all / hide all", and an
  explanation that no slider sets them. The ticks are a view setting per project in
  localStorage.
- Long parameter lists: the parameters with a dimension line stay at the top; when 4 or
  more have none (construction details, sizes of the surroundings: 23 of 28 in a battery
  rack), those fold into "More parameters (n)", which opens by itself while one of them is
  overridden or edited. All of them can still be changed; the fold only shortens the list. Hovering a row or a label still shows and
  highlights its line, ticked or not; the toolbar's Dims toggle switches all ticked lines
  off (then only the hovered one shows) and shows "ticked/total".
- Labels: parameter lines "width = 50" (blue, solid); measured lines show their name, e.g.
  "pitch 8.4" (grey, dashed); a requirement id chip ("R6") on every line that checks one;
  generated names (`dim_5`, `hole_d4_65`) are not shown. A parameter that sets its line
  only indirectly ("26 (grip_gap)") gets an info mark and a tooltip with both values.
- Side effects: after a rebuild, lines whose value changed are marked amber in the list
  ("was 64") and on the viewer label; the list opens by itself when one changed.
Consequences: Option C of D-052 (nudge each parameter and rebuild to find what it moves)
is still not done; the marks after a real rebuild show the same thing for the change made.

## D-058 Headless runs use the Claude plan's usage limits (2026-12-22)
Context: The spec (§10.4) and the web UI said that since 2026-06-15 `claude -p` on a
subscription plan draws from a separate monthly Agent SDK credit. The owner asked whether
runs from the web UI use the API and cost extra. Checked against the support articles
"Use the Claude Agent SDK with your plan" (updated 2026-10-30) and the Claude Code
authentication docs: the Agent SDK change was paused on 2026-06-15; signed in with a Claude
plan, the Agent SDK and `claude -p` still draw from the plan's usage limits (shared with
Claude and Claude Code, including the VS Code extension). Monthly API credits of some plans
apply only to API-key use, not to Claude Code. An `ANTHROPIC_API_KEY` in the environment
always wins in `-p` mode and bills the API.
Decision: `/api/claude` returns `billing` (`plan` | `api_key`, from `ANTHROPIC_API_KEY` /
`ANTHROPIC_AUTH_TOKEN` in the server's environment, which the run inherits) and a matching
note, shown under the model choice in the new-project and change dialogs (amber for an API
key, never with its value). The model list says "× usage" instead of "× cost": the API
price ratio, which on a plan is how much faster a model uses the limits (the support pages
say Opus uses "meaningfully more of your quota" than Sonnet; no exact ratio is published).
Consequences: Nothing changes in how runs start. When the limit is reached a run stops
like an interactive session, unless usage credits (extra usage, billed at API rates) are
turned on for the plan; on Team plans the organization's owner controls that.

## D-059 Opus 5.6 by exact model id; Claude Code 2.1.355 (2026-12-22)
Context: Claude Code 2.1.354 added Opus 5.6 (`claude-opus-5-6`) and Sonnet 5.6
(`claude-sonnet-5-6`) and made them what `opus` and `sonnet` mean on most plans (Enterprise
only once an admin allows them); prices as 5.5 ($4/$20 and $2/$10 per Mtok). The container
had 2.1.353. The owner also did not see the model and effort in the dialogs: the running
`cad serve` predated D-054, so `/api/claude` sent no choices and the box stayed hidden.
Decision:
- `claude_runs.MODELS` gives each entry its exact model id and a label with the version
  (Fable 5.2, Opus 5.6, Sonnet 5.6, Haiku 5.5) and passes the id to `--model`, so the dialog
  shows exactly what runs, whatever the plan maps an alias to. The run's first log event
  records `model_id`; the init event still shows what the API ran.
- `/api/claude` reports `cli_version` (`claude --version`, asked once per server),
  `min_cli` 2.1.354 and `cli_outdated`; the dialog then says how to update.
- The Claude box in the status panel names the model and effort the next run uses ("Claude
  runs with Opus 5.6 · medium effort"). A server without the choices gets, in the panel and
  the dialogs, a note that runs use the Claude Code defaults and that `cad serve` needs a
  restart.
- Claude Code in this container updated 2.1.353 → 2.1.355 with `sudo npm install -g
  @anthropic-ai/claude-code@2.1.355` (the devcontainer feature installs it root-owned). The
  feature stays unpinned, so a container rebuild installs the newest CLI.
Consequences: A new model needs an entry in `MODELS` (and `MIN_CLI`) instead of following
an alias by itself: the price of showing exactly what runs. Requests with an exact id fail
on a plan without access to that model; the run log shows the CLI's error.


## D-060 Less context per Claude run: `cad status`, review sheet, API page (2026-12-22)
Context: The owner asked to streamline the workflow so Claude does not gather a large
context before changing or building a model. Measured on four real web UI runs
(`/cad-apply`, 47–75 turns, $2.0–2.9, peak context 110–145k tokens) and on a fresh baseline
(`/cad-new` of a flashlight wall clip: 64 turns, $2.23, peak 157k; `/cad-apply` of a small
change: 42 turns, $0.91, peak 90k). Cost is mostly cache reads: every turn re-reads the
whole context, so both the context size and the number of calls count. Where it went:
- Learning the `cadlib` API from its sources and other projects before the first build:
  about half of a new model's context growth (cat `strength.py`/`hardware.py`, greps of
  `schema.py`, `checks.py`, `drawing.py`, two example models).
- Gathering an existing project: `ls -R`, `cad request list`, every request file,
  `changelog.md`, `requirements.md`, `report.md` (twice per run, 10k characters each).
- Renders: 3–5 single views per round at about 1.7k tokens each, plus an `ls` to find them.
- `ruff` is not in the allow list: 2–8 calls per run spent on approval refusals and
  workarounds (awk for line length), then an extra build after formatting.
- Reading the other skill (`cad-apply`'s first-model path pointed at `/cad-new` steps).
- A crash in the small-features check (`Face.radius` is None for a trimmed cylinder) sent
  a run into `printability.py`.
Decision:
- `cad status <slug>` (`cadlib/overview.py`): settings, inputs, the last build and whether
  `model.py`/`project.yaml` changed after it (by hash), the requirements that are not met
  or only proposed, every pending request with its full text, the newest changelog entry,
  and whether git tracks the project. With `model.py` and `project.yaml` it is all a change
  needs.
- `docs/model-api.md`: the model.py contract and every `cadlib` helper on one page (exact
  signatures, cutter orientation, hardware and material values, check types and fields).
  `tests/test_context.py` checks names, arguments, check fields and table values against
  the code, so it cannot drift silently.
- `cad build` writes `renders/<part>_sheet.png`: iso, front, top, right, and the print
  orientation on the bed and from below with overhangs in red, in one 1568 × 1176 image.
  It is recorded as `parts[].files.review_sheet` and left out of `report.renders` (the web
  UI's gallery already shows the single views).
- The build summary carries what a round needs: the orientation's reason, every unmet
  requirement with its evidence, the proposed ids, all strength cases, skipped drawing
  dimensions, the info checks (where support is needed), the drawing image and the sheet.
  `report.md` is for detail only.
- `cad changelog` formats `model.py` with ruff once the report is known to be current.
  Formatting keeps the syntax tree (docstring whitespace aside; `cadlib/fmt.py` checks it
  and restores the file otherwise), so the build stays valid: the report's model hash and
  `report.md` are updated instead of rebuilding. Lint findings are printed, not fixed (a fix
  can change the code). It also says whether the project is local or tracked, so no
  `git check-ignore` call is needed. `--no-format` skips it.
- `cad request add` appends the owner's words to `requirements.md` (`--no-log` skips it);
  `cad new --words` quotes the owner's request. Claude no longer reads and edits
  `requirements.md` for that.
- CLAUDE.md §3 "Gather little, in few calls", the new loop steps, and the skills follow
  them; `/cad-apply`'s first-model path is self-contained.
- `small_features_check` uses `checks.cylinder_radius()`.
Consequences: Same fresh `/cad-new`, same prompt and settings (Opus 5.6, high effort):
64 → 43 turns, $2.23 → $1.52, cache reads 2.07M → 1.11M tokens, peak context 157k → 107k,
tool calls before the first model edit 18 → 8, text read before it 104k → 20k characters.
Same `/cad-apply` request (34 mm body, 50 mm clip, rounded edges; medium effort): tool calls
before the first edit 15 → 6, text read 38k → 21k characters, 42 → 35 turns; the cost stayed
at $0.91–0.92 because that run chose a second round. The build summary now also lists the
`measures()` values, which that run still looked up in `report.md`. `cad changelog` now changes
`model.py` (formatting only); an editor holding the file must re-read it. `ruff` stays out
of the allow list: `cad` runs it.


## D-061 Information first: questions to the owner, reference and photo tools, fewer dead ends (2026-12-22)
Context: The owner wants Claude to gather everything a design needs (photos, reference files,
the web) and to ask what is still open before it models, and asked to remove what keeps a
run from modelling well. The three web UI runs of `herrnhuter-star` (Opus 5.6, high effort;
91, 46 and 26 turns) showed:
- WebSearch and WebFetch are not in the allow list, so a headless run refused them (four
  calls: a Thingiverse page, two product pages). The sizes came from estimates instead.
- No way to ask in a headless run: the first run ended with a "please measure these first"
  table in its reply, which the owner had to answer as a new free-text request.
- `cad build` empties `output/`, where CLAUDE.md told Claude to put scratch scripts: three
  scripts were deleted mid-run and written again (`fit.py`, `fit_check.py`, `scratch_point.py`).
- trimesh's optional packages were missing: `mesh.section().discrete`, `slice_mesh_plane`
  and `.split()` failed (shapely, networkx) in all three runs.
- Each run wrote its own mesh analysis script (bounds, sections, hole sizes, plots), 3–8 tool
  calls each, and zoomed into photos with ad-hoc PIL one-liners.
- Scratch scripts could not load the model (`import model`) or a reference
  (`load_ref(): no active project`).
- Raw OCP guesses: OCP 8 has `TopoDS.Shell`, not `TopoDS.Shell_s`, and no
  `TopTools_IndexedDataMapOfShapeListOfShape`; a script hunted the open edges that the
  "Geometry valid" check reported without a location.
- Refusals for `sed -i`, heredocs and `&` + `wait`; run 1 used 91 of 100 turns.
Decision:
- **Questions** (`cadlib/questions.py`, `docs/questions.md`): one YAML set per ask in
  `projects/<slug>/questions/`, types `measure` (unit, estimate, plausible range), `choice`
  (options, recommendation, "other", multiple) and `text`, optional image per question.
  `cad questions add` validates Claude's draft (pydantic, unknown fields are errors) and
  copies images from outside `input/` next to the set; `answer` (chat answers, also what the
  web UI calls), `done`, `list`. Every question needs an answer or a remark ("cannot
  measure"). Answers are logged in `requirements.md`. One open set at a time. `cad status`
  prints open sets and answered ones in full; `cad changelog` lists the sets used.
- Web UI: the set is a form (banner on the project, opens once by itself, `?N` in the
  project list): number field with unit, "use estimate" and a range warning (not a refusal);
  options with the recommendation; "Other"; text; a remark per question; a general comment;
  model and effort; "Save answers" or "Send answers and continue" (starts `/cad-apply`).
  `POST /api/projects/{slug}/questions/{file}/answers`. A run may start with answered sets
  and no pending request. Runs get `CAD_RUN_ID`, so `cad status` and `cad questions add` tell
  Claude it is headless: ask through the form, then stop (no build, no changelog).
- **Information first** in CLAUDE.md §3 and the skills: design facts are gathered fully and
  first (owner's words, `cad ref`, `cad photo`, the web), workspace context stays small (D-060
  unchanged). Then one question set for what is open and decisive; design choices are
  Claude's; low-impact values are `source: claude` assumptions. Values still needed go into a
  question set, not into a table in the reply.
- `cad ref <slug> [file] [--axis] [--sections|--at] [--plot]` (`cadlib/refs.py`): bounds,
  volume, bodies, sections with outline and hole sizes (round holes as Ø, symmetric regions
  grouped), and two images in `output/scratch/refs/` (sections; four views in the review
  sheet layout). `cadlib.project.load_ref_solid()` / `cadlib.refs.mesh_solid()`: a watertight
  mesh as an exact solid (planar faces, coplanar merged; 1136 triangles → 614 faces in 2 s).
- `cad photo <slug> <image>` (`cadlib/photo.py`): the upright photo with a pixel grid in
  original coordinates, `--crop` to zoom, `--seg` lengths in pixels and ratios, scaled by
  `--ref` (a known length) or `--plane` (four corners of a known rectangle, homography). Writes
  a marked image with labelled arrows that also serves as a question's image.
- `output/scratch/` is kept by `cad build` (with `runs/`) and left out of `report.outputs`, the
  output list and the zip. `cadlib.scratch.open_model(slug, **params)` loads and builds the
  model and activates the project; `load_ref()` also finds the project of a script inside it;
  `cadlib.project.use_project()` activates one explicitly.
- The "Geometry valid" check names up to four open edges with their centers and lengths.
- trimesh is a direct dependency with shapely, networkx, rtree and manifold3d (ranges; not
  part of the locked CAD toolchain).
- The build123d-reference skill lists the OCP 8 names and the trimesh calls that work.
- Headless runs: `--max-turns` default 100 → 200 (gathering and asking take turns; the
  5-round loop still bounds the modelling).
- Web access in `.claude/settings.json` is the owner's decision: proposed, not applied here.
Consequences: A first model can take two runs (ask, then build) and the owner answers in a
form instead of writing a request. Question sets are history like requests. The skills
assume web access; when it is refused, Claude says so and continues without it.

## D-062 Web access on, perspective-free photo measurement, analysis packages, rules tested (2026-12-22)
Context: The owner approved web access for Claude (proposed in D-061), asked for every
package that may help Claude analyse photos and sources, and asked that photos be measured
with the perspective removed first, then zoomed. The next headless run of `herrnhuter-star`
(still on the old server: 100 turns, no question support) had one failed call: an `ls` of
`questions/` and `output/scratch/` (not there yet) and of the renders of `torch-holder-a/b`,
which the owner's words mention ("like the torch holder"); `cad status` showed neither.
Older runs (`robotrainer-battery`, `stadia-controller-holder`) were refused `ruff`, `grep`
with braces, `sed -i`, heredocs and `/tmp` files: commands the rules of that time recommended
or did not rule out.
Decision:
- `.claude/settings.json` allows `WebSearch` and `WebFetch` (all domains). The guard still
  blocks pushing, deleting projects and writing into `.git/`. The optional devcontainer
  firewall (off by default, spec §11) would still block most sites.
- New direct dependencies (ranges; not part of the locked CAD toolchain):
  `opencv-python-headless`, `scikit-image`, `pillow-heif` (HEIC photos in `cad photo` and the
  web thumbnails), `pypdfium2` (datasheet pages as images); `scipy`, `sympy` and
  `scikit-learn` were indirect and are now named so an upgrade cannot drop them.
  `docs/model-api.md` lists what is installed, so a run does not probe or give up.
- `cad photo`, perspective first: `--find-rect` proposes rectangles (contours of edges and
  Otsu masks, four convex corners, snapped sub-pixel; kept only if their corners are right
  angles in space for the EXIF focal length, ±10°, which drops shadows and other
  quadrilaterals) with their side ratio and a ready `--plane` value. `--plane` takes
  `=WxH`, `=W` or no size: the missing side comes from the side ratio, which the focal length
  (EXIF "35 mm equivalent", else estimated from the corners) gives exactly (Zhang & He 2007);
  without any size the plane is in relative units until a `--ref` scales it. `--snap R`
  moves the corners onto the strongest image corner within R px. `--rectify` warps the
  photo onto the plane (homography, OpenCV) and shows it with a mm grid; `--crop`, `--seg`
  and `--ref` then take plane mm, and a crop is drawn from the photo at up to 4× its own
  resolution. The output names the resolution the photo has in that plane (mm/px). Tested
  on a synthetic A4 photo at 35° tilt: 120.00 and 180.00 mm measured for 120 and 180.
- `cad status` lists the files in `output/scratch/` (newest first) and other projects
  whose slug words appear in the purpose, a pending request or an answer ("torch holder" →
  `torch-holder-a`, `torch-holder-b`), with "`cad status <slug>` gives their files and review
  sheet". CLAUDE.md §3 says to use that for another project instead of listing folders.
- `tests/test_rules.py`: every command CLAUDE.md, the `cad-*` skills, `docs/questions.md` and
  `docs/model-api.md` name in code is allowed by `.claude/settings.json` and passes the
  guard (97 concrete commands), unless the docs name it as forbidden or as the owner's
  command; web access stays allowed and pushing denied. A rule that recommends a refused
  command now fails CI instead of a headless run.
Consequences: Photo measurements are true to scale in the chosen plane; what stands above it
is not, and the output says so. Asking the owner for one photo of a part on a sheet of paper
can replace several measurement questions (docs/questions.md). The venv grows by about
230 MB (1.8 → 2.0 GB), mostly OpenCV.

## D-063 Photo check images, saved measurements, no firewall, "does this container need a rebuild?" (2026-12-22)
Context: The owner (1) will not turn on the devcontainer firewall and asked to remove what is
not needed; (2) wants to see, for every photo measurement, what it was taken from (corners,
grid, points) to catch a point on an artifact, ideally in the question form, and a ruler or
caliper in a photo used as a reference; (3) asked to verify that every package is installed
after a rebuild; (4) reported that after the last rebuild VS Code again did not reconnect by
itself, and that after **Reload Window** it at once asked to rebuild again.
Findings for (4), from the logs inside the container (the host side is not visible from
here): the image was built at about 17:13–17:14, but the VS Code server in the new container
started only at 17:26 and ran 31 s before the window closed; the next server start was 20:51.
So the 12 minutes passed on the host, before the server was installed (the Dev Containers
extension's handoff after a rebuild), not in the container. The container side started
clean: `post-create` ok, `cad doctor` 0 problems. The `.devcontainer/` files had not changed
since 2026-12-21, so the rebuild prompt after the reload was not caused by a file change in
the repo (most likely state the extension kept from the interrupted rebuild: an inference).
Seen in the server logs, not the cause but noise: the extensions volume holds Copilot
versions this VS Code (1.98.2) cannot run (copilot 1.388.0 needs ^1.103, copilot-chat 0.48.1
needs ^1.120), and the unpinned Claude Code extension updates itself on each attach. The build
context was the whole repository: about 360 MB (node_modules 231 MB, projects 102 MB) sent to
Docker on every rebuild, which slows the step where the extension waits.
Decision:
- Firewall removed: `.devcontainer/fetch-firewall.sh` (D-005), the ignored
  `init-firewall.sh`, its commented block in `devcontainer.json`, its `.gitignore` entry and the
  packages only it needed (`iptables ipset iproute2 dnsutils aggregate`). Spec §2 and §11 say
  so; §11's allow list names WebSearch/WebFetch (D-062).
- `.dockerignore` (whitelist): the build context is `pyproject.toml`, `uv.lock`,
  `.devcontainer/Dockerfile` and `devcontainer.json`, a few hundred kB.
- The image records what it was built from: `COPY .devcontainer/Dockerfile
  .devcontainer/devcontainer.json /etc/cad-container/` (last layer). `cad doctor` compares
  them with the workspace: "no rebuild needed", or which file changed after the build (FAIL,
  fix: rebuild). A rebuild prompt can now be checked with **Run Doctor** before rebuilding.
- `cad doctor` also runs `uv sync --frozen --check` (every package of `uv.lock` installed at
  its locked version: "venv matches uv.lock (all 143 packages)") and an import-and-use probe
  of the analysis stack (OpenCV contours, scikit-image, SciPy, SymPy, scikit-learn, Shapely,
  trimesh section with manifold3d and rtree, pypdfium2, pillow-heif), in parallel: 26
  checks, about 3.5 s. Verified here: a fresh venv from `pyproject.toml` + `uv.lock` the way
  the Dockerfile builds it (`uv sync --frozen --no-install-project`, 19 s) passes the probe,
  and `ldd` finds every shared library of cv2, pillow-heif, scikit-image, pypdfium2,
  manifold3d and rtree in the base image (their wheels bring their own), so the Dockerfile
  needs no new apt packages.
- `container.sh logs` (host) reads the Dev Containers logs of VS Code from the last 3 days:
  for the newest four window sessions (`remoteContainers-*.log`, the main log) the pauses of
  20 s or more (with the line VS Code waited after), the steps that took 5 s or more, and
  the error and rebuild lines; then which containers VS Code stopped when a window closed
  (`shutdownMonitor-*.log`). Lines are cut at 220 characters (one holds the whole host
  environment). The first version printed only the newest log of any kind, which was a
  shutdown monitor's, not the main log.
- First evidence from the owner's 2026-12-23 rebuild (markers in this container): the image
  was built at 11:49:02 (Berlin), the container started at 11:49:34, but VS Code's first
  command in it (`/var/devcontainer/.patchEtc*Marker`) ran at 11:58:48, followed by the
  server install and post-create. So the 9 minutes passed on the host between the container
  start and the first exec; the main log will show the step. The container was then stopped
  and started again (PID 1 at 11:59:22), as the shutdown monitor does 10 s after a window
  closes when no other VS Code session is in the container yet. Doctor in the new container:
  "no rebuild needed", so the rebuild prompt after the reload was not real. The owner's
  `container.sh logs` confirmed the restart: the first connected session ended at 10:59:08Z,
  the shutdown monitor ran `docker stop 3a00c9556c4f` at 10:59:18 while the next session
  (10:59:11–10:59:20) was still connecting, and the session after it started the container
  again. The owner keeps the default `shutdownAction` (a `none` would avoid this race).
  `container.sh logs [N]` shows the last N sessions (default 6, the rebuild session was the
  fifth) and leaves out what an idle connected session logs (extension-cache checks every
  60 s, port forwarding, probe exit codes). `logs 8` then showed the rebuild window's
  session (10:48:03–10:58:46Z): it logged "Internal initialization of dev container support
  package..." and then nothing for 638 s, until `docker version` at 10:58:45; it built and
  started nothing. The image build (10:48:44–10:49:27Z) and the container start (10:49:34Z)
  are in no VS Code log, and post-create ran only once (by VS Code, 10:58:53Z). The same
  host-side step took 23 s at a later Reload Window (12:49:33–12:49:56Z), longer than the
  shutdown monitor's 10 s, so that reload also stopped and restarted the container. The stall
  is in VS Code on the host, before any Docker or container command; nothing in this
  repository runs there. The host's `exthost.log` and `renderer.log` for 11:48–11:58
  (Berlin) show what that window was: at 11:48:01 the remote window closed and reopened as a
  *local* window (local extension host, local extensions activated by the folder), which
  then did nothing until 11:58:46, when it reopened in the container and connected in
  5.1 s. So VS Code did not try and fail to reconnect for 10 minutes: it was not trying. The
  same log lists about 80 downloaded extension updates VS Code 1.98.2 cannot load, among
  them Dev Containers 0.409–0.491 (need ^1.99/^1.101): the host's VS Code has not been
  updated since March 2025, so the extension is stuck at 0.401.0.
- Photo check image: every `cad photo ... --seg` writes `output/scratch/photos/<stem>-check.png`
  (1600 px wide): a header with the values, how they were scaled, the plane and the
  resolution; left the photo with the rectangle corners (green, numbered), the reference
  (white) and each segment drawn; right the view it was measured in (rectified with its
  grid, or the photo crop with its pixel grid); below, an enlarged close-up of every point
  used with a crosshair and its pixel coordinates. A point on a shadow, a rounded corner or a
  reflection shows at once. Claude reads it before using a value.
- `--save <name>` keeps a measurement: `measurements/<name>.yaml` (values in mm or plane
  units, method, plane note, corners, resolution, the command that reproduces it) and
  `<name>.png` (the check image). `cad status` lists them; the web UI shows them under
  "Photo measurements" (check image, values, method, plane, resolution; nothing hidden), and
  a question set's new `measurements: [<name>]` shows them in the question form above the
  questions ("Measured in your photos: check the marked points"). `cad questions add`
  rejects a name with no saved record. The check images show the photos, so a tracked
  project keeps them local like `input/images/` (`.gitignore`).
- A ruler or caliper in a photo is a known length: crop to its scale, take two graduation
  marks far apart as `--ref` (10 and 90 mm → `=80`); a caliper's display is a reading, its
  jaws a known gap (CLAUDE.md §3, the skills, docs/questions.md).
- Fixes found on the way: the text and the check image use DejaVu Sans (Pillow's default
  font has no × or –); a plane in relative units printed lengths as "px" (the unit key was
  overwritten); after a `--ref` the plane note no longer says "give =W or --ref for mm".
Consequences: The owner sees on one image which pixels a value came from. The next rebuild
is needed (Dockerfile and devcontainer.json changed here); after it, doctor's first lines
say whether the container matches the files, whether every locked package is installed and
whether the photo tools work. If the reconnect still hangs, `container.sh logs` shows the
host side, which this container cannot see. Clearing the incompatible Copilot extensions is
`container.sh reset-vscode-server` (optional).
