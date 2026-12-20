# M1 — Toolchain spike and lock

**Goal:** All CAD-related components are pinned, proven to work together headless in the container, documented offline, and verified by `cad doctor` (spec §7).

## Tasks
1. **Research current versions** (web): build123d, build123d-mcp (stable only), ocp_vscode + VS Code extension, ocp_tessellate, three-cad-viewer (npm), bd_warehouse. Note the compatibility constraints of each package (e.g. build123d-mcp's build123d range, ocp_vscode ↔ extension ↔ three-cad-viewer protocol).
2. Pin them in `pyproject.toml` / `package.json` / extension list. `uv lock`.
3. **Spikes** (scratch folder, delete afterwards), each documented in `decisions.md`:
   - a) build123d-mcp started from the repo venv via `.mcp.json`: build a test part, render, measure, validate, export STEP/STL. Does rendering work headless? Which skills does `install_skill` offer at this version?
   - b) Off-screen PNG rendering: pick the renderer (build123d-mcp / VTK-pyvista / other). Must work without a display.
   - c) Tessellation → three-cad-viewer: produce a scene with ocp_tessellate and load it in a minimal HTML page with three-cad-viewer from npm. Measure tools work? Can extra objects (bed plane, ghosted refs, colored overhang faces) be added?
   - d) earthtojake/cad-skill: compatible with the pinned build123d? What is worth adopting? Decide and document.
   - e) OCP CAD Viewer in VS Code inside the container shows a part from a script.
4. Install the chosen vendored skills into `.claude/skills/` and `toolchain/third_party/` with provenance (source URL, version/SHA, license).
5. Implement `cad toolchain docs` (vendor docs at matching tags, generate `build123d-api-index.md` by introspection) and the `build123d-reference` skill.
6. Implement `toolchain.lock.json`, `cad doctor`, `cad toolchain status`, and the SessionStart hook (spec §7.3). `upgrade` comes in M8.

## Acceptance criteria
- [x] `cad doctor` passes in a fresh container and fails with a clear message if a version is changed by hand.
- [x] The build123d-mcp tools are visible in Claude Code (`/mcp`) and use the repo's build123d version (verified by version output).
- [x] A PNG render and a three-cad-viewer page with measuring work headless (screenshots in the M1 summary).
- [x] `toolchain/docs/` contains docs for exactly the installed versions; the API index is generated, not hand-written.
- [x] `decisions.md` documents renderer choice, skill adoption, and version pins with reasons.

Status (2026-12-20): owner review passed; all criteria met (decisions D-011 to D-019).
