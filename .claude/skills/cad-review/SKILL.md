---
name: cad-review
description: Critical engineering review of a CAD project — requirements coverage, printability, strength, fits and tolerances, parametric robustness, simplifications, material and print time — with concrete, ranked proposals. Read-only; edits nothing unless the owner asks afterwards. Use when the owner asks for a review, a second opinion or "what could go wrong".
argument-hint: <slug>
---

# /cad-review — engineering review, proposals only

Project: $ARGUMENTS

**Do not edit any file** in this skill: no `model.py`, `project.yaml`, `requirements.md`,
`requests/`, `changelog.md`, no commit. Proposals only. Only `cad build` may regenerate
`output/` and `report.md`.

## 1. Gather the evidence

1. No slug → `cad list` and ask. `cad status <slug>`: settings, inputs (with
   `input/notes.md`), last build and whether the files changed after it, unmet and proposed
   requirements, pending requests, the newest changelog entry. Then, in one message, Read
   `project.yaml`, `requirements.md` (the owner's words: the review checks them against the
   requirements), `model.py`, `changelog.md` and the photos in `input/images/`.
2. Make sure the outputs are current: if there is no build, or `cad status` says
   `model.py`/`project.yaml` changed after it, run `cad build <slug>` (it only regenerates
   generated files).
3. Read `report.md` and, in one message, the review sheets `<part>_sheet.png` (all views;
   print orientation with overhangs red), `drawing_<part>.png` and `assembly_iso.png`.
4. Optional robustness probe: `cad build <slug> --param <name>=<min or max> --no-drawing` for
   the parameters most likely to break the geometry, then a plain `cad build <slug>` at the
   end so `output/` and `report.md` match the saved model again.

## 2. Review, point by point

- **Requirements**: is every statement of the owner in `requirements.md` a requirement in
  `project.yaml`? Is each `text` concise but complete (no hidden assumption, no filler)? Do
  the checks test what the text says (right part, value, tolerance)?
  Unverifiable ones: is the reason sound? Proposed (`source: claude`) ones still waiting?
- **Printability**: orientation and its rationale, support volume, overhangs, bridges longer
  than `max_bridge_mm`, horizontal holes, walls and small features, first-layer chamfer,
  elephant foot at fits, sharp internal corners, printer and material match. Support is
  acceptable (D-056): flag it only where it is hard to remove, scars a functional surface,
  or a free change (orientation, a chamfer) avoids it.
- **Strength**: are the load cases the real failure modes (also screws, clips, snap arms,
  layer bonding)? Lever arms, sections and stress axes right? Safety factor and layer
  direction handled? Missing cases → name them.
- **Fits and hardware**: clearances vs. `config/print_rules.yaml`, hole compensation, screw
  head/nut/insert sizes from `cadlib.hardware`, assembly order (can it be screwed and
  printed?), tolerance stack in assemblies.
- **Model quality**: magic numbers in `build()`, param ranges that produce invalid geometry,
  `measures()` that echo params instead of measuring, missing `critical_dims`, length
  parameters without a `param=` dimension (the owner cannot see what their slider moves).
- **Simplify, cost, time**: mass, material use, height (print time grows with height and
  layer count), support that is easy to avoid, features with no requirement behind them.

## 3. Reply

A ranked list (most important first), each item:
`[critical | important | minor] <finding>` — evidence (report line, render, code line) —
proposal (concrete: new value, new requirement with check, changed orientation).

End with what is good (briefly), then offer: "Shall I write these as requests and run
`/cad-apply <slug>`?" Only if the owner agrees, create them with `cad request add`.
