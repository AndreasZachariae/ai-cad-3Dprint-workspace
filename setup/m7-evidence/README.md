# M7 evidence (2026-12-19)

Screenshots: headless Chromium (Playwright, SwiftShader WebGL), 1600 × 950, driven by real
clicks. Golden examples served with `cad serve --projects-dir examples`; every test that
writes ran on `projects/` of a git worktree on the scratch branch `m7-e2e-scratch` (removed
afterwards; main was not touched), like the M6 end-to-end check (D-038).

| File | State |
|---|---|
| 01–04 | Each golden example in design view: parts, bbox overlay, grid (04: ghosted refs) |
| 03 | Print view: print orientation on the A1 mini bed with build volume |
| 05, 06 | Measure: top face ↔ side face 90.000°; hole wall ↔ hole wall 59.353 mm (mesh based; 64 mm spacing minus the hole) |
| 07, 08 | Drawing tab (SVG, pan/zoom) and renders tab |
| 09, 10 | First build from the UI, then `width` 40 → 50 + Rebuild (no Claude) |
| 11 | Adding R8 with a `bbox` check in the requirement editor |
| 12, 13 | "Apply changes with Claude": the log streaming, then the finished run |
| 14, 15 | `model.py` edited outside the browser (stale note), then `cad build` in a terminal |
| 16, 17 | New project dialog; uploaded photo in the lightbox |
| 18 | Dark mode (system setting), print view of box-with-lid |

Measured:
- Slider + Rebuild: 5.3 s from the click to the updated viewer (bbox 98 × 40 → 98 × 50 × 70 mm);
  only `project.yaml` (`params:`) and the regenerated `report.md` changed.
- Requirement added in the UI: `project.yaml` gained only the R8 lines, `requirements.md` a
  `## 2026-12-19 — web UI` bullet with the owner's note as a quote, and
  `requests/2026-12-19T1215-r8-added-….md` is `status: pending`, `source: web`.
- Claude run from the UI button: succeeded in 46 s, 27 log events streamed into the drawer
  (`e2e-run-wall-hook.log.jsonl`, `e2e-ui-poll.txt`). Claude lengthened the seat (reach
  92 → 105 mm), built, marked the request done and committed `wall-hook: iter 3`
  (`e2e-commit.diff`). The open viewer updated by itself to 111 × 40 × 70 mm.
- VS Code path: the stale note appeared 0.19 s after the `model.py` write; the viewer showed the
  new model 1.3 s after a terminal `cad build` ended (cable-clip with 3 cables: 34.8 → 43.2 mm
  wide). The page was never reloaded (one navigation: the initial load).
- No JavaScript errors in any run (only the expected 404 of the scene before a first build).

Found and fixed while testing: removing the last parameter override returned 500 (D-043);
a never-built project blanked the page (summaries without `parts`); the viewer's toolbar sat
above dialogs (D-042).
