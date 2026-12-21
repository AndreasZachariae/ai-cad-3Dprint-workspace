# Cable clip — changelog

One entry per iteration (newest first).

## iter 3 — 2026-12-21 — Parameter names on the drawing and in the 3D viewer

2 rounds · checks 10 ✔ 1 ⚠ 0 ✖ · requirements 7 met, 0 violated, 0 unverifiable, 4 proposed.
Requests: `requests/2026-12-21T0014-add-parameter-names-to-the-critical.md` (done)

- critical_dims() gives each dimension its parameter (D-052); 4 new lines: clip_width, arch_wall, flange_thickness, tab_length
- Derived lines show the measured value with the driving parameter, e.g. 6.4 (cable_diameter); no geometry change

## iter 2 — 2026-12-18 — Two cables side by side, still one screw

1 round · checks 10 ✔ 1 ⚠ 0 ✖ · requirements 7 met, 0 violated, 0 unverifiable, 4 proposed.
Requests: `requests/2026-12-18T1946-hold-two-6-mm-cables-side-by-side-still.md` (done)

- cable_count param (default 2); channels share one arch wall, pitch = channel width + arch wall = 8.4 mm
- R1/R2 reworded for several cables; R6 (two channels, user) and R7 (web ≥ 1.2 mm, proposed) added; measures report the worst channel

## iter 1 — 2026-12-18 — Cable clip for a 6 mm cable, one M4 screw

3 rounds · checks 8 ✔ 1 ⚠ 0 ✖ · requirements 5 met, 0 violated, 0 unverifiable, 3 proposed.

- Arch over the cable: channel 6.4 wide (0.2 mm per side) and 5.8 high, so it presses the cable 0.2 mm against the wall (R3, proposed)
- One Ø4.65 clearance hole for a 4 mm wall-plug screw with a pan head, 1.5 mm from the arch (R4, proposed); 4 mm tab on the other side
- Round 2 fixed the trim box that had cut the screw hole open at the flange edge (the hole check still passed: see the M4 decision log)
- Auto orientation lies the clip on its side (face:+Y): no support in the channel; the only overhang is the top of the horizontal screw hole, which bridges

## 2026-12-18 — project created

Scaffolded with `cad new`. `model.py` holds placeholder geometry.
