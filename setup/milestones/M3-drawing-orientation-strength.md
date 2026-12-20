# M3 — Drawings, orientation and strength

**Goal:** Engineering outputs: dimensioned drawings, justified print orientation, strength hand calculations (spec §8.4, §9.3, §9.4).

## Tasks
1. `cadlib.drawing`: standard views + isometric, title block, overall dimensions, critical dimensions from `critical_dims()`. Use the build123d drafting API and the vendored drawing skill (check `toolchain/docs/` first). Overlap avoidance: skip and log dimensions instead of cluttering.
2. `cadlib.orientation`: candidate generation + scoring (overhang area, support estimate, height, bed fit, load direction vs. layers). The rationale goes into the report. Per-part overrides from `project.yaml`.
3. `cadlib.strength`: beam formulas (cantilever, simply supported; rect/round/hollow sections), deflection, insert/screw rules of thumb. Allowables from `materials.yaml` with derating and the cross-layer factor depending on orientation. Each result records formula, inputs, assumptions and utilization.
4. Wire `analysis()` and `critical_dims()` from `model.py` into `cad build`. `load` requirement checks use strength results.
5. Golden examples `shelf-bracket` (20 N, orientation-sensitive) and `adapter-from-step` (STEP fixture, boolean modification).

## Acceptance criteria
- [x] Drawings for all golden examples are readable (screenshots in the summary) and contain the critical dimensions defined in their models.
- [x] `shelf-bracket`: auto orientation puts the layers so the bending stress is not across layers, or the report explains why not. The strength section shows the calculation and status for R2.
- [x] Strength formulas are unit-tested against hand-calculated reference values.
- [x] `adapter-from-step` builds from the reference STEP and passes its fit check.

Status (2026-12-20): owner review passed; all criteria met (decisions D-027 to D-030).
