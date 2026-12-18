---
name: cad-build
description: Build a CAD project with `cad build` and summarize the result (parts, printer, orientation, checks, requirements, strength, drawings, renders). No edits to model.py, project.yaml or requirements. Use when the owner asks to build, rebuild or check a project.
argument-hint: <slug> [--param name=value ...]
---

# /cad-build — build and summarize, no edits

Arguments: $ARGUMENTS

1. No slug given: `cad list`, then ask which project (or use the project of the file the
   owner has open). Extra arguments are passed on (`--param k=v`, `--no-drawing`).
2. `cad build <slug> [args]`. Exit code: 0 all good, 1 checks failed, 2 build failed.
3. Read `report.md` for detail, and Read `output/renders/<part>_iso.png` and
   `<part>_print.png` for every part (`assembly_iso.png` for several parts). Look for shapes
   that do not match the purpose even when the numbers pass.
4. Reply, compact:
   - build status and time; per part: size, mass, printer, orientation (auto: the reason);
   - failing checks and warnings with their message;
   - requirements: met / violated / unverifiable (with reason) / proposed;
   - strength: worst utilization vs. limit per load requirement;
   - drawings: skipped dimensions, if any;
   - what you saw in the renders;
   - suggested next step (`/cad-apply <slug> ...`, `/cad-review <slug>`), as a proposal.
5. Build failed (exit 2): show the error (file, line, message) and the likely cause. Do not
   fix it here; offer `/cad-apply <slug>` with the fix.

Rules: do not edit `model.py`, `project.yaml`, `requirements.md`, `requests/` or
`changelog.md`, and do not commit. The build regenerates `output/` and `report.md`; with
`--param` overrides they no longer match the committed model, so say so and offer a plain
`cad build <slug>` to restore them.
