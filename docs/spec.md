# ai-cad-3Dprint-workspace — Specification

| | |
|---|---|
| Version | 0.1 (from interview, 2026-12-18); **implemented** M0–M8, released as **1.0** (2026-12-21) |
| Owner | Andreas Zachariae |
| Repo | `ai-cad-3Dprint-workspace` (GitHub, **public**) |
| Audience | Maintainers of the workspace itself (not needed to design parts) |

> **Status (1.0):** this is the original build specification, kept as the design reference
> that code comments cite as `spec §n`. Where the implementation differs, a decision in
> [`decisions.md`](decisions.md) says why, and the newer decision wins. In particular since
> 1.0 (D-053): your projects in `projects/` are **not** committed (only the `example-*`
> projects are), and the milestone files, bootstrap prompt and evidence folders were removed
> from `setup/` (see the git history before the 1.0 commit).

---

## 0. How to use this document (instructions for Claude Code)

1. This file plus `setup/milestones/M*.md` are the build instructions for the repository. Work through the milestones **in order**. Each milestone has acceptance criteria. Do not start the next milestone until all criteria pass. Then stop, summarize what you did, and wait for the owner's review.
2. Log every design decision or deviation from this spec in `docs/decisions.md` (short ADR style: context, decision, consequence).
3. Where this spec says **VERIFY**, check the current upstream docs or the installed package before implementing. Version numbers and APIs in this ecosystem change often. Never trust memory for build123d / build123d-mcp / ocp_vscode / three-cad-viewer APIs; use the vendored offline docs (§7) once they exist.
4. Everything in the repository is written in **English**: code, comments, docs, UI, commit messages.
5. Prefer existing, maintained open-source components (libraries, skills, MCP servers) over custom code. Write custom code only for glue and for this repo's specific workflow.

---

## 1. Goal

A single repository (a monorepo) that holds many small CAD projects for FDM 3D printing. For each project, the owner supplies inputs: photos, reference files, a text description of purpose, dimensions, loads and print preferences. Claude Code then writes and iterates a **parametric build123d Python script**. A closed feedback loop (build → export → render → measure → check → fix) runs until the model meets the requirements. The outputs are print-ready **STL**, editable **STEP**, a **technical drawing (SVG)** and a **report**.

There are two equivalent front ends:

- **VS Code** (inside the devcontainer). The Claude Code chat panel is the command interface, and OCP CAD Viewer is the 3D preview.
- **A local web app**. It shows a project browser, an input/requirements panel with editing, and a live 3D viewer with measuring. A button can run Claude Code headless to apply changes.

Both front ends work on the same files on disk and stay in sync.

## 2. Scope and non-goals

In scope: project management on disk, parametric modeling with build123d, automated verification, simple strength hand calculations, technical drawings, VS Code integration, the local web UI, headless Claude runs, and toolchain version management.

Non-goals (for now):
- Slicing / G-code / 3MF slicer projects (the owner slices manually)
- FEM simulation
- Parsing Fusion `.f3d` files (accepted as uploads, but the owner must export STEP from Fusion to use them as geometry)
- Multi-user use, authentication, cloud hosting, remote access
- Windows or macOS hosts (the host is Linux; other hosts may work but are untested)
- A network firewall in the container (the owner opted out; the optional script was removed, D-063)

## 3. Fixed decisions (from the interview, 2026-12-18)

| Topic | Decision |
|---|---|
| Where Claude Code runs | Inside the **devcontainer** (VS Code "Reopen in Container"). All tools, deps and commands live in the container. |
| Host | Linux, local only. The web UI is reached from the same machine only. |
| CAD kernel / language | build123d (OpenCascade via OCP), Python |
| Web "apply changes" button | Runs **headless Claude Code** (`claude -p`) in the container with the owner's subscription login. No API key. |
| Parameter sliders in web UI | **Yes.** They change parameters and rebuild without Claude. |
| Reference files | Used **as visual reference** (ghosted in the viewer) **and as base geometry** (STEP import + boolean modification). |
| Versioning | **One git commit per iteration**. Only the current output exists on disk; history comes from git plus a per-project `changelog.md`. |
| Git content | Commit **text only**: `model.py`, `project.yaml`, `requirements.md`, `requests/`, `changelog.md`, `report.md`. **Ignore** all outputs **and** all binary inputs (photos, STEP/STL/F3D references). |
| Printers | Default **Bambu Lab A1 mini**. Fall back to **X1 Carbon** or **H2S** if the part doesn't fit or the material needs an enclosure. Nozzle 0.4 mm. |
| Materials (dropdown) | PLA, PETG, ASA/ABS |
| Slicing | No. STL/STEP only. |
| Strength checks | **Hand calculation in the report** (beam bending etc., material values, layer direction, safety factor). |
| Technical drawing | Standard views + isometric with overall dimensions **plus critical dimensions** (holes, fits, dimensions named in requirements). |
| Parts per project | **Multiple parts + assembly** |
| Viewer features | Click-measure (distance/angle), permanent bounding-box dimensions, print bed + print orientation with overhang highlighting |
| Language | All English |
| Hard rules | **No `git push`** and **no deletion of project folders** without explicit user action. Plus: commands only inside the container (implied by the devcontainer, enforced by a hook as a safety net). |
| Feedback loop autonomy | Iterate until all checks pass, **max 5 rounds**, then report open points |
| Tooling strategy | Use official/maintained skills and MCP servers wherever possible. Build own skills only on top. Keep library versions, skills, MCP server and docs **locked together and verified** (§7). |
| Status bar buttons | "Reopen in Container" via the Dev Containers remote indicator. Task buttons for Web UI, Build, Doctor, Preview. |

## 4. Architecture overview

```
┌──────────────────────────── Linux host ───────────────────────────────┐
│  VS Code (UI)  ──Dev Containers──┐          Browser ──► localhost:8765 │
└──────────────────────────────────┼────────────────────────────┬───────┘
                                   ▼                            │ port fwd
┌────────────────────────── devcontainer ───────────────────────┼───────┐
│  Claude Code CLI (+ VS Code extension)                         │       │
│     ├─ .claude/settings.json  (permissions, hooks)             │       │
│     ├─ .claude/skills/        (vendored official + own skills) │       │
│     └─ .mcp.json → build123d-mcp (same venv as cadlib)         │       │
│                                                                ▼       │
│  cadlib (Python pkg)  ◄────── cad CLI ◄──── webapp/backend (FastAPI)   │
│     build · export · tessellate · render · check · drawing ·   │ SSE   │
│     strength · orientation · printability · hardware           │       │
│                                                     webapp/frontend    │
│  projects/<slug>/  (single source of truth on disk)  (React + three-   │
│     model.py · project.yaml · input/ · output/ …      cad-viewer)      │
│                                                                        │
│  OCP CAD Viewer (VS Code extension, preview of model.py)               │
└────────────────────────────────────────────────────────────────────────┘
```

Principles:
- **Files on disk are the only state.** The web UI and Claude both read and write the same project files. No database.
- **`cadlib` is the only place with CAD logic.** The CLI, Claude, the MCP workflow and the web backend all call into it, so results are identical whatever the entry point.
- **Deterministic build, non-deterministic author.** `cad build` is pure (script + params → outputs). Only Claude edits `model.py`.

## 5. Repository layout

```
ai-cad-3Dprint-workspace/
├── .devcontainer/
│   ├── Dockerfile
│   ├── devcontainer.json
│   └── post-create.sh
├── .claude/
│   ├── settings.json            # permissions + hooks (hard rules, §11)
│   ├── hooks/
│   │   ├── guard_bash.py        # container check, no push, no project deletion
│   │   └── session_start.sh     # runs `cad doctor --quiet`
│   └── skills/
│       ├── cad-new/SKILL.md          # own workflow skills (§10)
│       ├── cad-apply/SKILL.md
│       ├── cad-build/SKILL.md
│       ├── cad-review/SKILL.md
│       ├── cad-toolchain/SKILL.md
│       ├── build123d-reference/SKILL.md   # points at vendored offline docs
│       └── <vendored official skills, e.g. from build123d-mcp install_skill>
├── .mcp.json                    # build123d-mcp, launched from repo venv
├── .vscode/
│   ├── extensions.json
│   ├── settings.json
│   └── tasks.json               # tasks shown as status bar buttons
├── CLAUDE.md                    # main agent guide (§10)
├── README.md
├── LICENSE                      # MIT (default, see §17)
├── docs/                        # design reference (since 1.0; was setup/)
│   ├── spec.md                  # this file
│   └── decisions.md
├── config/
│   ├── printers.yaml
│   ├── materials.yaml
│   └── print_rules.yaml
├── toolchain/
│   ├── toolchain.lock.json      # versions + hashes of everything that must match
│   ├── docs/                    # vendored offline docs per pinned version
│   │   ├── build123d-<ver>/
│   │   ├── build123d-api-index.md   # generated from the installed package
│   │   ├── build123d-mcp-<ver>/
│   │   └── ocp_vscode-<ver>/
│   └── third_party/             # vendored skills with provenance (repo, SHA, license)
├── cadlib/                      # Python package (src layout ok)
│   ├── project.py  schema.py  build.py  export.py  tessellate.py
│   ├── render.py   checks.py  orientation.py  printability.py
│   ├── drawing.py  strength.py  hardware.py  preview.py
│   ├── toolchain.py             # doctor / upgrade logic
│   └── cli.py                   # `cad` entry point
├── webapp/
│   ├── backend/                 # FastAPI app (imports cadlib)
│   └── frontend/                # Vite + React + TS, built to static files
├── projects/                    # one folder per CAD project (§8)
├── examples/                    # golden regression projects (§15)
├── inbox/                       # gitignored drop zone for files to attach
├── tests/
├── pyproject.toml
├── uv.lock
└── .gitignore
```

## 6. Container and environment

- **Base image**: an official devcontainers Python image (Debian bookworm, Python 3.12). **VERIFY** that 3.12 is within the supported range of build123d (≥3.11, <3.15 at spec time) and build123d-mcp.
- **Features**: Node LTS; Claude Code via `ghcr.io/anthropics/devcontainer-features/claude-code:1.0`. Use the official Anthropic reference devcontainer (`anthropics/claude-code/.devcontainer`) as the starting point, minus the firewall.
- **System packages**: whatever OCP/VTK need for headless operation (libGL/Mesa, libXrender, libXext, fonts), plus `xvfb` or EGL/OSMesa for off-screen rendering, `git`, `git-lfs` (not used for now, but available), `jq`.
- **Python deps**: managed by **uv** with `pyproject.toml` + `uv.lock` as the single source of truth. The venv lives in the image (e.g. `/opt/venv`) for fast startup. `post-create.sh` runs `uv sync --frozen`.
- **Node deps**: `webapp/frontend/package-lock.json`, installed with `npm ci`.
- **Mounts**: a named volume for `~/.claude` (persists the Claude login and settings; use `claude-code-config-${devcontainerId}` as in the reference) and one for shell history.
- **Environment**: `CAD_WORKSPACE_CONTAINER=1` (checked by the guard hook), `PYTHONUNBUFFERED=1`.
- **Ports** (`forwardPorts`): `8765` web app, `5173` Vite dev server (dev only), `3939` OCP standalone viewer (only if M1 decides to use it).
- **post-create**: `uv sync --frozen && npm ci --prefix webapp/frontend && npm run build --prefix webapp/frontend && cad doctor`.
- **Host requirements** (document in README): Linux, Docker Engine, VS Code with the Dev Containers extension. First start: open the folder → "Reopen in Container" → run `claude` once in the terminal to log in.

## 7. Toolchain management: versions, skills, MCP and docs locked together

The owner's main concern: build123d and its ecosystem change often, and skills or docs written for an older API make Claude produce broken code. The repo therefore treats these as **one versioned unit**:

| Component | Role | Pin policy |
|---|---|---|
| `build123d` | CAD library | exact pin in `pyproject.toml` (latest stable at spec time: 0.14.0, 2026-12-04, **VERIFY**) |
| `build123d-mcp` | MCP server for interactive build/render/measure/validate/export | exact pin. Latest stable at spec time: 0.3.92 (2026-12-11). 0.4.0 pre-releases exist; **do not use pre-releases**. It must resolve against the *same* pinned build123d in the same venv. |
| `ocp_vscode` (+ VS Code extension `bernhard-42.ocp-cad-viewer`) | VS Code viewer + tessellation protocol | Python package and extension version must match. Pin the extension version in `.vscode/extensions.json` / devcontainer customizations. |
| `ocp_tessellate` | tessellation for three-cad-viewer | exact pin, compatible with ocp_vscode |
| `three-cad-viewer` (npm) | web viewer component | exact pin, protocol-compatible with the ocp_tessellate output (**VERIFY** in M1) |
| `bd_warehouse` | fasteners, threads, standard parts | exact pin, compatible with build123d |
| Skills | agent know-how | vendored with provenance (source, version/SHA, license) |
| Offline docs | API reference for Claude | vendored per pinned version |

### 7.1 Skill and MCP sources (priority order)

1. **build123d-mcp** as MCP server (`.mcp.json`, launched via `uv run --frozen build123d-mcp` from the repo venv so it uses the repo's build123d). Its bundled skills (`install_skill`: e.g. modeling / edit / repair / drawing, **VERIFY** current names) are installed into `.claude/skills/` and recorded in the lock file.
2. **earthtojake/cad-skill** (MIT, part of text-to-cad): evaluated in M1. Adopt it if it is compatible with the pinned build123d and doesn't fight the repo structure. Otherwise borrow conventions (export targets, render views, geometry references). Vendor it into `toolchain/third_party/` with its commit SHA.
3. **Own skills** (§10) for this repo's workflow only. Own skills must not re-document the build123d API. They point to `toolchain/docs/` and the vendored skills.

### 7.2 Offline docs

`cad toolchain docs` populates `toolchain/docs/` for the pinned versions:
- the build123d docs source and examples at the matching git tag (rst/md, converted to markdown where needed), plus the cheat sheet;
- `build123d-api-index.md`, **generated by introspecting the installed package** (public names, signatures, first docstring line). This is guaranteed to match the installed version;
- build123d-mcp `llms.md` / README / skill sources at the pinned version;
- ocp_vscode README (show/measure API) at the pinned version.

The `build123d-reference` skill tells Claude to grep these files before writing unfamiliar API calls, and to use web search only if the offline docs don't answer the question.

### 7.3 Lock file and checks

`toolchain/toolchain.lock.json` records: versions of all components above; the VS Code extension version; hashes of every vendored skill file; the docs versions; the date and the result of the last golden regression run.

- `cad doctor` checks that installed versions match the lock, skill hashes match, docs exist for the installed versions, the MCP server starts and reports the expected version, off-screen rendering works, and the container env var is set. Exit code ≠ 0 on mismatch, with a one-line fix suggestion.
- A **SessionStart hook** runs `cad doctor --quiet`. On mismatch it injects a warning into Claude's context: "Toolchain out of sync — run /cad-toolchain before modeling."
- `cad toolchain upgrade [--component X]`: bump pins → `uv lock` → reinstall → re-install skills → re-vendor docs → regenerate the API index → run the golden regression suite (§15) → update the lock file **only if everything passes**. Otherwise roll back and report what broke.
- Upgrades happen only on explicit request (`/cad-toolchain upgrade`), never silently.

## 8. CAD project model

### 8.1 Folder layout

```
projects/<slug>/
├── project.yaml          # metadata, print settings, structured requirements, param overrides
├── requirements.md       # owner's requirements in their own words, dated, append-mostly
├── requests/             # change requests (from web UI or chat), one file each, with status
│   └── 2026-12-18T1430-add-cable-slot.md
├── questions/            # Claude's questions to the owner + answers, one YAML set each (D-061)
│   └── 2026-12-22T2140-socket-size.yaml
├── measurements/         # photo measurements kept by `cad photo --save` (D-063)
│   ├── socket-length.yaml   # values, method, plane, corners, the command
│   └── socket-length.png    # check image: points used, rectified grid, close-ups
├── input/                # binaries gitignored
│   ├── images/           # photos (+ generated thumbnails in .thumbs/)
│   ├── refs/             # STEP / STL / F3D reference files
│   └── notes.md          # optional extra text input (committed)
├── model.py              # parametric build123d script (committed)
├── analysis.py           # optional: strength hand calcs, if not inside model.py
├── report.md             # generated, committed (human-readable status)
├── changelog.md          # one entry per iteration (committed)
└── output/               # gitignored, fully regenerable
    ├── <part>.step       # design orientation
    ├── <part>.stl        # print orientation, on z=0, centered
    ├── assembly.step
    ├── drawing_<part>.svg
    ├── renders/<part>_{iso,front,top,right,print,sheet}.png, assembly_iso.png
    ├── viewer/scene.json # tessellated for three-cad-viewer (+ bed, overhangs, refs)
    ├── params.json       # param schema + current values (for UI sliders)
    ├── report.json       # machine-readable checks and measurements
    ├── scratch/          # Claude's scratch scripts and images: kept by `cad build` (D-061)
    └── runs/             # web UI Claude run logs: kept by `cad build` (D-038)
```

Slugs are kebab-case and unique. Creating a project never overwrites an existing slug.

### 8.2 `project.yaml` schema (validated with pydantic)

```yaml
schema_version: 1
name: Shelf bracket
slug: shelf-bracket
created: 2026-12-18
status: draft            # draft | in-progress | done | archived
purpose: >
  Bracket that holds a 16 mm shelf board on a wall, two screws.
print:
  printer: auto          # auto | a1-mini | x1c | h2s
  material: PETG         # PLA | PETG | ASA/ABS
  nozzle_mm: 0.4
  orientation:           # per part; auto = suggestion by cadlib
    bracket: auto        # auto | as-modeled | face:-Z | rot:[rx,ry,rz]
requirements:
  - id: R1
    text: Shelf board 16 mm thick must slide in with light friction
    kind: fit            # dimension | fit | load | feature | constraint | note
    added: 2026-12-18
    source: user         # user | claude (proposed, needs confirmation)
    check: {type: clearance, target_mm: 16.0, clearance_mm: 0.2}   # optional, machine-checkable
    status: open         # open | met | violated | unverifiable
    evidence: ""         # filled by build: measured value / calc reference
  - id: R2
    text: Must hold at least 20 N at the shelf tip
    kind: load
    check: {type: load, force_N: 20, safety_factor: 2.0}
    status: open
params:                  # overrides from the web UI sliders (merged onto model defaults)
  wall_thickness: 4.0
```

Rules:
- Requirement IDs are stable and never reused. Removing a requirement sets `status: archived` (soft delete, keeps history).
- Requirements Claude infers (e.g. "assumed screw M4") are added with `source: claude` and shown as "proposed" in the UI until the owner confirms them.
- `requirements.md` keeps the owner's original wording (append-only by Claude). `project.yaml` holds the structured version.

### 8.3 `model.py` contract

```python
"""<Project name> — <one-line purpose>. Units: mm."""
from build123d import *
from cadlib.params import Param, params_dataclass

@params_dataclass
class Params:
    wall_thickness: float = Param(4.0, min=2.0, max=8.0, step=0.2, unit="mm",
                                  doc="Wall thickness of the bracket arms")
    # … every dimension that matters is a named parameter …

def build(p: Params) -> dict[str, Part]:
    """Return named parts, positioned as assembled (design coordinates)."""
    ...

def critical_dims(p: Params, parts: dict[str, Part]) -> list:   # optional
    """Dimensions to show on the drawing (references to edges/faces/holes)."""
    ...

def analysis(p: Params, parts: dict[str, Part]) -> list:        # optional
    """Strength hand calculations using cadlib.strength helpers."""
    ...

if __name__ == "__main__":            # VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project
    show_project(__file__)
```

- All dimensions in mm, forces in N. No magic numbers inside `build()`; derive from `Params`, `config/print_rules.yaml` and `cadlib.hardware`.
- `cadlib.params` exposes the schema to `output/params.json` (name, type, default, current, min, max, step, unit, doc). The web UI renders sliders from it.
- Reference geometry: `cadlib.project.load_ref("<file>.step")` returns a shape for ghost display or boolean use. STL refs are display/collision only (mesh).
- Fusion `.f3d` uploads are stored but flagged: "Export as STEP from Fusion to use as geometry."

### 8.4 Print orientation and printer selection

- Models are built in **design orientation** (as assembled). STEP exports use design orientation. STL exports use **print orientation**: rotated, placed on z = 0, centered on the bed.
- `orientation: auto`: `cadlib.orientation` scores candidate orientations (at least the 6 axis-aligned "face down" options, plus large planar faces down). Score inputs: overhang area beyond the material's limit, estimated support need, height, bed fit, and **load direction vs. layer direction** (avoid tension across layers for `load` requirements). The best candidate and its rationale go into the report. The owner can override per part.
- `printer: auto`: choose the smallest printer that fits the part in print orientation with ≥ 5 mm margin per side and supports the material. ASA/ABS require an enclosed printer (X1C or H2S). Default preference: A1 mini.

## 9. Build and verification pipeline (`cad` CLI)

Entry point `cad` (installed from `cadlib`). All commands work on `projects/<slug>` and print a short human summary, plus `--json` for machine use.

| Command | Purpose |
|---|---|
| `cad new <slug> [--name] [--from-inbox]` | scaffold a project; move files from `inbox/` into `input/` |
| `cad build <slug> [--param k=v]` | run `model.py` in a subprocess (timeout, default 120 s) → export, tessellate, render, drawing, checks, report |
| `cad check <slug>` | checks only, on existing outputs |
| `cad render <slug> [--views …]` | PNG renders only |
| `cad report <slug>` | regenerate `report.md` / `report.json` |
| `cad list` | projects with status and check summary |
| `cad preview <slug>` | push to OCP CAD Viewer (VS Code) |
| `cad serve [--dev]` | start the web app (backend + built frontend) on 8765 |
| `cad doctor [--quiet]` | toolchain/environment check (§7.3) |
| `cad toolchain {status,docs,upgrade}` | toolchain management (§7) |

### 9.1 Build steps (`cad build`)

1. Load `project.yaml`, merge param overrides, validate.
2. Execute `build()` in a subprocess with a timeout. Capture the traceback on failure and return it in `report.json` (`build.error` with file, line, excerpt).
3. Validate solids (`is_valid`, one solid per part unless allowed, closed shells, positive volume).
4. Determine printer and orientation per part (§8.4).
5. Export STEP (per part + assembly), STL (per part, print orientation, tolerance tuned for printing), drawing SVGs (§9.3), renders (iso/front/top/right per part + assembly iso).
6. Tessellate the scene for the web viewer: parts, reference geometry (ghost), print bed and build volume of the selected printer, and overhang faces as a separate highlighted group.
7. Run checks (§9.2) and strength calcs (§9.4). Write `report.json` + `report.md`.
8. Print a compact summary: per-part bbox, volume, mass estimate (material density), printer, orientation, check counts, requirement status, and a list of failing items.

### 9.2 Checks

| Check | Method | Severity |
|---|---|---|
| Geometry valid | OCP validity, closed shells | error |
| Fits printer | bbox in print orientation vs. `printers.yaml` minus margin | error |
| Min wall thickness | sampled ray-casting thickness estimate vs. `print_rules.min_wall_mm` (heuristic, report as estimate) | warning |
| Small features | features below 2 × nozzle | warning |
| Overhangs | face normals vs. build direction > `max_overhang_deg`, area + share; zero for faces on the bed | info (`overhang_severity` in `print_rules.yaml`; support is fine, D-056) |
| First-layer chamfer | bottom edges have elephant-foot chamfer per rules (if applicable) | info |
| Requirement checks | each `check:` entry in `project.yaml`, evaluated against measurements (bbox, hole diameters, distances via named params or geometry queries, clearance vs. ref geometry, load via `analysis()`) | error if violated |
| Requirements without checks | listed as `unverifiable` with Claude's justification in the report | info |

### 9.3 Technical drawing

`cadlib.drawing` creates one SVG per part (A4 or A3 landscape, auto-scaled): front/top/right projections (hidden lines dashed) + isometric, title block (project, part, material, printer, date, git short SHA), overall dimensions, and the **critical dimensions** from `critical_dims()` (holes with Ø, fit dimensions, dimensions referenced by requirements). Build on build123d's drafting/projection tools and the drawing skill of build123d-mcp where available (**VERIFY** current API). Keep drawings readable: skip a dimension rather than overlap labels, and log skipped dimensions in the report.

### 9.4 Strength hand calculations

`cadlib.strength` provides simple, documented formulas: cantilever / simply supported beam bending stress and deflection; rectangular, round and hollow sections; screw/insert pull-out rules of thumb; bearing pressure. Inputs are material values from `materials.yaml` (allowable stress = TDS value × derating factor; a further anisotropy factor if stress acts across layers given the chosen print orientation) and the safety factor from the requirement (default 2.0). Each calculation records formula, inputs, assumptions and result → `report.md` section "Strength". A `load` requirement is `met` only if utilization ≤ 1 / SF.

## 10. Claude Code workflow

### 10.1 `CLAUDE.md` (outline, to be written in M4)

1. What this repo is; the golden rule "files on disk are the only state".
2. Project layout and `project.yaml` schema (short; link to this spec).
3. The **feedback loop** (below) and the `cad` CLI.
4. Modeling conventions: params first, mm/N, design vs. print orientation, use `cadlib.hardware` for screws/inserts/nuts, use `config/print_rules.yaml` for clearances and walls.
5. Toolchain rules: check `cad doctor`. For API questions, grep `toolchain/docs/` first (`build123d-reference` skill), then the web.
6. Hard rules (§11) and soft rules.
7. Git conventions: commit per iteration, message format `<slug>: iter <n> — <summary>`. Never push.
8. Images pasted into chat are not files: ask the owner to drop files into `inbox/` or upload them via the web UI. Then use `cad new --from-inbox` or move them into `input/`.

### 10.2 Skills (invocable as slash commands)

| Skill | Behavior |
|---|---|
| `/cad-new <name>` | Create a project from the chat description and the `inbox/` files. Ask only for **missing essentials** (purpose, key dimensions, material if not default, load if structural). Write `requirements.md` + structured requirements, then run the feedback loop. |
| `/cad-apply <slug>` | Process all `requests/*` with `status: pending` and any chat instruction: update requirements → edit `model.py` → feedback loop → mark requests `done` with a summary. |
| `/cad-build <slug>` | Build + checks only, summarize. No edits. |
| `/cad-review <slug>` | Critical engineering review (printability, strength, fits, simplifications, cost/time). Proposals only, no edits unless asked. |
| `/cad-toolchain [status\|upgrade\|docs]` | Wraps §7 commands and explains results. |
| `build123d-reference` (auto) | How to look things up in the vendored docs |
| vendored skills | e.g. build123d-mcp modeling/repair/drawing, cad-skill (§7.1) |

### 10.3 Feedback loop (max 5 rounds)

```
round = 0
loop:
  round += 1
  edit model.py (and project.yaml statuses/proposed requirements)
  cad build <slug> --json         # or build123d-mcp tools for interactive steps
  read report.json; LOOK at renders (Read the PNGs) and compare with input photos
  if build error → fix (repair skill), continue
  if all errors resolved and every requirement met/unverifiable-with-reason → done
  if round == 5 → stop: report open points + best current state
write changelog.md entry; update report.md
git add projects/<slug>; git commit -m "<slug>: iter <n> — <summary>"
reply: short summary, key dims, printer/material/orientation, open points
```

- Use build123d-mcp for incremental feature-by-feature work and measurements when helpful. The final state must always be reproducible by `cad build` from `model.py`.
- After round 5 without success: commit with the `wip:` prefix, list blockers and propose options. Do not keep going.

### 10.4 Headless runs (from the web UI)

The backend runs, inside the container:

```
claude -p "/cad-apply <slug>" --output-format stream-json --verbose \
       --permission-mode acceptEdits --max-turns <N>
```

The same `.claude/settings.json` (rules, hooks, allowed tools) applies. **VERIFY** the current CLI flags. The run gets `CAD_RUN_ID` in its environment: `cad status` tells Claude it is headless, so it asks the owner only through a question set (`cad questions add`, docs/questions.md) and stops; the web UI shows the set as a form whose answers start the next run (D-061). Billing (D-058): with the Claude plan login, `claude -p` counts against the same plan usage limits as interactive Claude Code (the Agent SDK credit announced for 2026-06-15 was paused); with `ANTHROPIC_API_KEY` set it bills that API key. The UI says which applies and offers "Copy command for VS Code chat" as the alternative.

## 11. Hard rules (`.claude/settings.json` + hooks)

Enforced (cannot be talked around):

1. **Container only**: `PreToolUse` hook on Bash blocks every command if `CAD_WORKSPACE_CONTAINER != 1`, with the message "Run Claude inside the devcontainer (Reopen in Container)."
2. **No `git push`** (any remote, any flags, also via `git -c … push`, aliases, `gh` pushes / PR creation): hook regex + `permissions.deny: ["Bash(git push:*)"]`. Message: "Pushing is done by the owner."
3. **No deletion of project folders**: the hook blocks `rm -r`, `rmdir`, `git rm -r`, `mv`/`find -delete`/`shutil.rmtree` patterns that target `projects/<slug>` or `projects/` itself. Deleting single files inside `output/` is allowed (regenerable). The web UI has no delete action. Projects are archived via `status: archived`.
4. Writing into `.git/` is denied (`permissions.deny` for Edit/Write on `.git/**`).

Allowed without prompt (`permissions.allow`): `Bash(cad:*)`, `Bash(uv run:*)`, `Bash(python:*)`, `Bash(git status:*)`, `Bash(git diff:*)`, `Bash(git log:*)`, `Bash(git add:*)`, `Bash(git commit:*)`, the build123d-mcp tools, `WebSearch` and `WebFetch` (D-062), and Read/Edit/Write within the repo. The full list is `.claude/settings.json`; `tests/test_rules.py` checks that every command the docs recommend is on it.

Soft rules (in `CLAUDE.md`, not enforced): dependencies only via `pyproject.toml`/Dockerfile + rebuild; never modify binary inputs; `requirements.md` append-only; outputs must stay regenerable; no toolchain upgrades without request.

No network firewall: the owner does not plan to use one, so the optional Anthropic `init-firewall.sh` (fetched at a pinned commit, D-005) and its packages were removed (D-063).

The guard hook has unit tests (`tests/test_guard.py`) covering positive and negative command examples.

## 12. VS Code integration

- **Extensions** (installed in the container via `devcontainer.json` customizations): Python, Pylance, Ruff, OCP CAD Viewer (`bernhard-42.ocp-cad-viewer`, pinned), Claude Code (`anthropic.claude-code`), YAML, a status-bar task-buttons extension (the owner mentioned "Task Buttons"; **VERIFY** the marketplace ID; alternatives: `seunlanlege.vscode-action-buttons`).
- **Status bar**: the Dev Containers remote indicator (bottom left) is the "enter container" button. Task buttons: `▶ Web UI` (`cad serve`), `🔨 Build` (builds the project of the active file), `👁 Preview` (`cad preview` for the active project), `🩺 Doctor`.
- **`tasks.json`**: the tasks above. `${fileDirname}` resolves the active project.
- **OCP preview**: running a `model.py` shows all parts, reference geometry (ghosted) and optionally the print bed via `cadlib.preview.show_project`.
- **Settings**: interpreter = container venv, Ruff format on save, OCP viewer settings (dark theme, mm).

## 13. Web application

### 13.1 Stack (decided)

| Layer | Choice | Rationale |
|---|---|---|
| Backend | **FastAPI** + uvicorn + `watchfiles`, in the container venv | Imports `cadlib` directly (no second CAD stack), async, SSE for live logs/events. A backend is unavoidable: the browser cannot write project files or run builds. |
| Frontend | **Vite + React + TypeScript**, Tailwind CSS (+ shadcn/ui components) | Mainstream, very well known to Claude, same stack as text-to-cad's explorer. Built to static files and served by FastAPI on one port. |
| 3D viewer | **three-cad-viewer** (npm, by the OCP CAD Viewer author) | Same component as the VS Code OCP CAD Viewer: identical look and identical **measure tools** (distance, angle, properties), clipping, object tree, bbox. Consumes ocp_tessellate output from the backend. |
| Live sync | `watchfiles` → SSE `project_changed` | Changes made by Claude in VS Code appear in the browser immediately. |

Bind uvicorn to `0.0.0.0` inside the container but forward only to `localhost` on the host. No auth (single user, local). All file endpoints are protected against path traversal (only `projects/<slug>/…`).

### 13.2 Layout

```
┌──────────────┬───────────────────────────┬──────────────────────────────────────────┐
│ PROJECTS     │ shelf-bracket   ● in-prog │  [Design view | Print view] [Bed][Overh.] │
│ ⌕ filter     │ ─ Inputs ──────────────── │  [Refs][Clip][Measure][Drawing][Renders] │
│ + New        │ [img][img][img] [+ upload]│                                          │
│              │ refs: wall_mount.step     │          three-cad-viewer                │
│ ▸ shelf-brkt │ ─ Requirements ────────── │          (parts, ghost refs, bed,        │
│ ▸ cable-clip │ R1 fit  16 mm slide   ✔   │           overhang highlight)            │
│ ▸ enclosure  │ R2 load ≥20 N        ✖   │                                          │
│   ├ case     │ R3 (proposed) M4 screw ?  │  bbox: 62.0 × 40.0 × 85.5 mm             │
│   └ lid      │ [+ Add requirement]       │                                          │
│              │ ─ Print ───────────────── │                                          │
│              │ Printer [auto ▾] Material │                                          │
│              │ [PETG ▾] Orientation      │                                          │
│              │ [auto ▾] → suggested: …   │                                          │
│              │ ─ Parameters ──────────── │                                          │
│              │ wall_thickness ──●── 4.0  │                                          │
│              │ [Rebuild]                 │                                          │
│              │ ─ Status ──────────────── │                                          │
│              │ checks 7✔ 1⚠ 1✖ · iter 3  │                                          │
│              │ [Apply changes with Claude]│ ─ Run log (collapsible, live) ───────── │
│              │ [Copy cmd for VS Code]    │                                          │
│              │ downloads: STL STEP SVG   │                                          │
└──────────────┴───────────────────────────┴──────────────────────────────────────────┘
   ~15 %              ~30 % (resizable)                    rest
```

### 13.3 Functions

- **Project browser** (left, Fusion-style data panel): list/tree of projects with their parts, status dot, filter, "New project" dialog (name, purpose text, uploads, initial requirements). Creating a project is done by the backend via `cadlib` (no Claude). After creation, "Generate with Claude" triggers a headless run.
- **Inputs**: thumbnail grid with lightbox; upload by drag-and-drop (images → `input/images`, STEP/STL/F3D → `input/refs`); reference file list with "show in viewer" toggles.
- **Requirements**: list with kind badge, status icon (open/met/violated/unverifiable/proposed), evidence tooltip. The whole text is always shown, so it must be concise but complete (D-055). Inline edit, add, archive. Confirming a proposed requirement sets `source: user`. Every change writes `project.yaml` (+ appends to `requirements.md`) **and** creates a `requests/<ts>.md` entry with `status: pending`, so Claude knows what changed since the last run.
- **Print settings**: printer (auto, A1 mini, X1C, H2S), material (PLA, PETG, ASA/ABS), orientation per part (auto shows the suggestion + reason, as-modeled, choose face down). Incompatible combinations are flagged (e.g. ASA/ABS on A1 mini).
- **Parameters**: sliders/number inputs from `params.json` → "Rebuild" runs `cad build` with overrides (no Claude), shows progress, and reloads the viewer. A tick box per parameter shows its dimension line in the viewer (on by default); parameters without a line fold into "More parameters" when there are 4 or more. "Measured dimensions" lists the lines no parameter sets (on by default when they check a requirement, others can be ticked) and marks the values the last rebuild changed (D-057).
- **Viewer**: three-cad-viewer with measure tools; **permanent bbox overlay** (per part and assembly); toggles for print bed + build volume of the selected printer, design vs. print orientation, overhang highlighting, ghosted refs, clipping. Tabs for the drawing (SVG, zoomable) and renders.
- **Claude run**: "Apply changes with Claude" opens the change dialog (D-054): a large text field, drag-and-drop photos and reference files, the pending requests, and the model and effort of the run (recommended preset preselected, changeable; models by exact id, e.g. Opus 5.6 = `claude-opus-5-6`, D-059). The Claude box in the status panel names the model and effort the next run uses. "Save as request" writes `requests/<ts>.md` (listing the attached files, saved to `input/`); "Apply with Claude" also starts `POST /api/projects/{slug}/claude-runs` → headless run (§10.4). Live log via SSE (assistant text + tool calls, condensed), cancel button, one run per project (lock file) and one globally. On completion the viewer reloads and the status updates. Fallback button: copy `/cad-apply <slug>` to the clipboard for the VS Code chat.
- **Claude's questions** (D-061): an open question set (`questions/*.yaml`) shows as a banner on the project and opens once by itself as a form: per measurement a number field with the unit, Claude's estimate ("use estimate") and its plausible range (a value outside it is flagged, not refused), the marked photo; per decision the options with Claude's recommendation and "Other"; otherwise a text field; a remark per question ("cannot measure") counts as an answer. "Save answers" writes them into the set and logs them in `requirements.md`; "Send answers and continue" also starts the headless run. The project list shows `?N` for open questions.
- **Downloads**: STL per part (print orientation), STEP per part/assembly, SVG drawings, a zip of all outputs.

### 13.4 API (sketch)

```
GET    /api/projects                         list (+status, check summary)
POST   /api/projects                         create (multipart: meta + files)
GET    /api/projects/{slug}                  project.yaml + derived info
PATCH  /api/projects/{slug}                  print settings, status, params
POST   /api/projects/{slug}/requirements     add      PATCH/DELETE(archive) …/{id}
POST   /api/projects/{slug}/uploads          images/refs
POST   /api/projects/{slug}/requests/with-files   change request: text + files (multipart)
GET    /api/projects/{slug}/files/{path}     inputs/outputs (traversal-safe)
POST   /api/projects/{slug}/build            rebuild with current overrides
GET    /api/projects/{slug}/scene            viewer scene.json
POST   /api/projects/{slug}/claude-runs      start headless run {model, effort}   DELETE …/{id} cancel
POST   /api/projects/{slug}/questions/{file}/answers   the owner's answers {answers, comments, comment, run?}
GET    /api/events                           SSE: project_changed, build_progress, run_log
```

## 14. Configuration files

### 14.1 `config/printers.yaml`

```yaml
a1-mini: {name: Bambu Lab A1 mini, volume_mm: [180, 180, 180], enclosed: false, bed_max_c: 80,
          materials: [PLA, PETG], default: true}
x1c:     {name: Bambu Lab X1 Carbon, volume_mm: [256, 256, 256], enclosed: true,
          materials: [PLA, PETG, ASA/ABS]}
h2s:     {name: Bambu Lab H2S, volume_mm: [340, 320, 340], enclosed: true,
          materials: [PLA, PETG, ASA/ABS]}
margin_mm: 5
nozzle_mm: 0.4
```

(Volumes from manufacturer specs as of 2026-12. **VERIFY** in M2; the H2S volume is W × D × H.)

### 14.2 `config/materials.yaml`

Per material: density, tensile strength and Young's modulus (XY, from the **Bambu Lab filament TDS**; fill in during M2 with source links), derating factor for printed parts (default 0.5), cross-layer (Z) factor (default 0.5), max overhang angle, recommended walls/infill for structural parts, enclosure required (ASA/ABS: yes). Never invent values: each number carries a `source:` field.

### 14.3 `config/print_rules.yaml` (defaults, owner-editable)

Min wall 1.2 mm (3 perimeters at 0.4 mm nozzle); min feature 0.8 mm; max overhang 45°; max unsupported bridge 15 mm; clearances: sliding fit 0.2 mm, loose fit 0.3–0.4 mm, press fit 0.05–0.1 mm; vertical hole compensation +0.1–0.2 mm; first-layer chamfer 0.4 mm; heat-set insert pockets and screw clearances from `cadlib.hardware` (M2–M5, **VERIFY** insert dimensions against the insert brand the owner uses). The owner tunes these values after test prints.

## 15. Testing and CI

- **Unit tests** (pytest): schema, params, orientation scoring, checks, strength formulas (against hand-calculated cases), guard hook.
- **Golden examples** (`examples/`), each with `model.py` + `project.yaml` + expected metrics (bbox, volume ± tolerance, check results):
  1. `mounting-plate`: plate with holes (simple, single part)
  2. `shelf-bracket`: load requirement 20 N, orientation matters
  3. `box-with-lid`: two parts + assembly, fit clearance
  4. `adapter-from-step`: modifies an imported reference STEP (a small generated STEP committed as a test fixture)
  The examples are the regression suite for toolchain upgrades (§7.3).
- **Frontend**: type-check + build in CI; a Playwright smoke test (open project, viewer renders, add requirement) is optional (M8).
- **CI** (GitHub Actions, public repo): build the devcontainer image, `uv sync --frozen`, ruff, pytest, `cad build` all examples, frontend build. No Claude calls in CI.

## 16. Milestones

| ID | Title | Result |
|---|---|---|
| M0 | Repo + devcontainer bootstrap | Container opens, Claude logged in, hard rules active |
| M1 | Toolchain spike + lock | Versions pinned and verified, offline docs, skills vendored, `cad doctor` |
| M2 | cadlib core + CLI | `cad new/build/check/list` with exports, renders, checks, configs |
| M3 | Drawings, orientation, strength | SVG drawings with critical dims, auto orientation, strength report |
| M4 | Claude workflow | CLAUDE.md, skills, feedback loop, golden examples built by Claude |
| M5 | VS Code integration | Tasks, status bar buttons, OCP preview with bed/refs |
| M6 | Web backend | FastAPI API, SSE, file watch, rebuild, headless Claude runs |
| M7 | Web frontend | Full UI per §13 |
| M8 | Hardening + docs + CI | Tests, CI, README, toolchain upgrade dry run |

Details and acceptance criteria: `setup/milestones/M0…M8`.

## 17. Defaults chosen without explicit confirmation (owner may change)

- **License**: MIT.
- **Public repo and personal projects**: `projects/` is committed, so requirements and `model.py` of every project are public (photos and reference files stay local because they are gitignored). If some projects should stay private, put `projects/` in a separate private repo (git submodule) or use a `projects-private/` folder that is gitignored. Decide before the first real project.
- **Backups**: binary inputs are not in git. Back them up separately.
- **Ports**: 8765 (web), 5173 (vite dev), 3939 (OCP standalone, optional).
- **Units**: mm, N, degrees.
- **Hardware library**: ISO metric screws M2–M5, hex nuts, heat-set inserts, magnets (via `bd_warehouse` where possible).
- **Renderer** for PNGs: decided in M1 (candidates: build123d-mcp's renderer, VTK/pyvista off-screen, ocp_vscode screenshot). It must work headless in the container.

## 18. References (starting points to study before implementing)

- build123d — https://github.com/gumyr/build123d · docs https://build123d.readthedocs.io
- build123d-mcp — https://github.com/pzfreo/build123d-mcp (`llms.md`, skills via `install_skill`)
- OCP CAD Viewer / ocp_vscode — https://github.com/bernhard-42/vscode-ocp-cad-viewer
- three-cad-viewer — https://github.com/bernhard-42/three-cad-viewer
- text-to-cad (harness, CAD Explorer, skills) — https://github.com/earthtojake/text-to-cad · cad-skill https://github.com/earthtojake/cad-skill
- cadsmith (Claude Code skill suite for build123d, reviewer/fixer loop) — https://github.com/JonFermin/cadsmith
- CADAM (UI ideas: prompt + image input, parameter sliders) — https://github.com/Adam-CAD/CADAM
- bd_warehouse (fasteners, threads) — https://github.com/gumyr/bd_warehouse
- Claude Code devcontainer reference — https://code.claude.com/docs/en/devcontainer
- Claude Code headless mode — https://code.claude.com/docs/en/headless
