# CLAUDE.md

> Skeleton from M0. The full agent guide is written in M4 (spec §10.1).

## What this repo is

A monorepo of small parametric CAD projects for FDM 3D printing. Each project in
`projects/<slug>/` has a build123d script (`model.py`) that is built into STL, STEP,
an SVG drawing and a report by the `cad` CLI (package `cadlib`).

Golden rule: **files on disk are the only state.** The VS Code chat and the web UI both
read and write the same project files.

The full specification is `setup/spec.md`. Milestones are in `setup/milestones/`, and
decisions and deviations are logged in `setup/decisions.md`.

## Build status

The repo is being built milestone by milestone. M0 (bootstrap), M1 (toolchain, decisions
D-011 to D-019) and M2 (cadlib core and CLI, D-020 to D-026) are complete. **M3 (drawings,
orientation, strength) is implemented and waits for the owner's review** (decisions D-027 to
D-030). Next: M4.

## Projects and the `cad` CLI (M2)

- `cad new <slug> [--from-inbox]` scaffolds `projects/<slug>/`; `cad build <slug> [--param k=v]`
  runs `model.py` in a subprocess and writes `output/` (STEP, STL, scene, renders, report.json)
  and `report.md`; `cad check | render | report | list`. Add `--json` for machine output.
  Exit codes: 0 ok, 1 checks failed, 2 build failed.
- `model.py` contract: `@params_dataclass class Params`, `build(p) -> dict[str, Part]` in
  design orientation, optional `measures(p, parts) -> dict[str, float]` for requirement checks.
- Use `cadlib.hardware` for screw holes, nut traps and insert pockets, and
  `cadlib.config.print_rules()` for clearances, walls and chamfers.
- Golden examples: `examples/mounting-plate`, `examples/box-with-lid`, `examples/shelf-bracket`,
  `examples/adapter-from-step` (`expected.json`).

## Drawings, orientation, strength (M3)

- Optional `critical_dims(p, parts) -> list` in model.py: `cadlib.drawing.Linear(part, p1, p2,
  axis=..., requirement=...)` and `Diameter(part, at, diameter, axis, ...)` in design
  coordinates; `drawing.holes(part, shape)` calls out holes. `cad build` writes
  `output/drawing_<part>.svg` (first-angle, title block); dims that do not fit are skipped and
  listed in the report, never drawn on top. `--no-drawing` skips drawings.
- Optional `analysis(p, parts) -> list[LoadCase]` with `cadlib.strength` constructors
  (`cantilever_bending`, `beam_bending`, `tension`, `bearing_pressure`, `pullout`; sections
  `Rect`, `Round`, `Tube`, `RectTube`). Give the stress axis in design coordinates and link
  the `load` requirement (`requirement="R2"`); cadlib applies the force, derating and the
  cross-layer factor for each orientation. `load` checks use these results.
- `print.orientation.<part>: auto` ranks candidates by printer fit, failing load cases, support
  volume, utilization, printer, bed contact, height (D-028); the report explains the choice.

## Toolchain (M1)

- The CAD toolchain is pinned and locked together: `toolchain/toolchain.lock.json`.
  `cad doctor` verifies it; `cad toolchain status` shows it. Never change a pin by hand.
- Before writing build123d code you are not sure about, use the `build123d-reference` skill:
  the offline docs in `toolchain/docs/` match the installed versions exactly.
- The `build123d-mcp` MCP server (`.mcp.json`) runs from the repo venv, with the skills
  `b123d-modeling`, `b123d-edit` and `b123d-repair`.

## Environment

- Everything runs inside the devcontainer (`CAD_WORKSPACE_CONTAINER=1`). On the host,
  every Bash command is blocked by the guard hook.
- Python dependencies: `pyproject.toml` + `uv.lock` only (venv at `/opt/venv`).
  Change dependencies there and rebuild. Never `pip install` ad hoc.
- `cad doctor` checks the toolchain.

## Hard rules (enforced by `.claude/settings.json` + `.claude/hooks/guard_bash.py`)

1. Commands run only inside the devcontainer.
2. **Never push** (`git push`, `gh pr create`, ...). Pushing is done by the owner.
3. **Never delete or move project folders** (`projects/`, `projects/<slug>`, or folders
   inside a project other than `output/`). Archive a project with `status: archived`.
   Deleting files inside `projects/<slug>/output/` is fine.
4. Never write into `.git/`.

If the guard blocks a harmless command, rephrase it as simpler commands. Do not try to
work around the guard.

## Soft rules

- Never modify binary inputs (photos, reference files).
- `requirements.md` is append-only.
- Outputs must stay regenerable from `model.py` + `project.yaml`.
- No toolchain upgrades unless the owner asks.
- Everything in the repo is written in English.
