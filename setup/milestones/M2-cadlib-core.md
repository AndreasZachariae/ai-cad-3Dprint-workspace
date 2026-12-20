# M2 — cadlib core and CLI

**Goal:** Projects can be created and built deterministically from the command line with all core outputs and checks (spec §8, §9.1, §9.2, §14).

## Tasks
1. `cadlib.schema` (pydantic models for `project.yaml`, requirements, requests) + `cadlib.project` (load/save, slug rules, inbox handling, reference loading).
2. `cadlib.params` (`Param`, `params_dataclass`, schema export to `params.json`, override merge).
3. `cadlib.build` (subprocess execution with timeout, structured error capture), `export` (STEP design orientation, STL print orientation, assembly STEP), `tessellate` (scene incl. bed/build volume, ghost refs, overhang group), `render` (renderer chosen in M1).
4. `cadlib.checks` + `printability` (validity, bed fit, wall thickness estimate, small features, overhangs, requirement checks framework). Simple orientation (as-modeled + face-down options) and printer auto-selection; scoring is refined in M3.
5. `config/printers.yaml`, `config/print_rules.yaml`, `config/materials.yaml`. Fill material values from the Bambu Lab TDS with `source:` links. **VERIFY** the printer volumes.
6. `cadlib.hardware` first version (metric clearance holes, hex nut traps, heat-set insert pockets) using bd_warehouse where it fits.
7. CLI: `cad new | build | check | render | report | list`, with `--json` output.
8. `report.json` + `report.md` generator (without strength/drawing sections yet).
9. Golden examples `mounting-plate` and `box-with-lid` (hand-written `model.py`), with expected metrics.

## Acceptance criteria
- [x] `cad new demo && cad build demo` works on an empty template and produces all outputs listed in spec §8.1 (except drawing).
- [x] Both golden examples build; metrics match within tolerance; pytest covers schema, params, checks.
- [x] A broken `model.py` produces a readable error in the summary and `report.json` (file, line, excerpt) instead of a crash.
- [x] STL is in print orientation on z = 0; STEP is in design orientation (verified by test).
- [x] An oversize part triggers printer fallback A1 mini → X1C → H2S. ASA/ABS never selects the A1 mini.

Status (2026-12-20): owner review passed; all criteria met (decisions D-020 to D-026).
