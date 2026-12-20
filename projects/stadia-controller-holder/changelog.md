# stadia-controller-holder — changelog

One entry per iteration (newest first).

## iter 2 — 2026-12-21 — Parameter names on the drawing and in the 3D viewer

2 rounds · checks 11 ✔ 1 ⚠ 0 ✖ · requirements 9 met, 0 violated, 1 unverifiable, 6 proposed.
Requests: `requests/2026-12-21T0014-add-parameter-names-to-the-critical.md` (done)

- critical_dims() gives param= to the screw holes, screw_spacing, width (grip_gap) and plate_thickness; new dimension screw_top_margin
- plate_thickness moved to the top view so the overall X dimension keeps its place on the front view
- Tongue, seat and lip are tilted by display_angle: no X/Y/Z dimension can name them; geometry unchanged

## iter 1 — 2026-12-20 — first model: wall plate with an angled tongue and lip, controller shown at 30°

4 rounds · checks 11 ✔ 1 ⚠ 0 ✖ · requirements 9 met, 0 violated, 1 unverifiable, 6 proposed.
Requests: `requests/2026-12-20T2303-create-the-first-model.md` (done)

- Tongue goes between the grips; the controller's top leans on the plate; display angle is a param (15-45°)
- Plate and tongue are one 26 mm profile so the part prints flat on its side (face:+Y): no support, all bending in the layer plane
- Overhang warning: 30 mm² at the tops of the two horizontal countersinks, prints fine as a short bridge
- Controller dimensions are estimates (R5): grip gap 30, centre body 32 thick, top to crotch 60 mm

## 2026-12-20 — project created

Scaffolded with `cad new`. `model.py` holds placeholder geometry.
