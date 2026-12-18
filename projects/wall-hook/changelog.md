# Wall hook — changelog

One entry per iteration (newest first).

## iter 1 — 2026-12-18 — Wall hook for a 2 kg bag, two M4 screws

2 rounds · checks 9 ✔ 1 ⚠ 0 ✖ · requirements 7 met, 0 violated, 0 unverifiable, 3 proposed.

- Back plate 70 × 40 × 7, arm 6 thick reaching 92 mm to a 15 mm round-top lip, 15 mm gusset at the root; two Ø4.65 holes at 27 and 60 mm
- Load 19.6 N at the lip (worst case), SF 2: arm 0.33, plate 0.32, screw head pull-through 0.02 (limit 0.50)
- Auto orientation prints it on its side (face:+Y): plate bending in the layer plane; as modelled it would be 0.63 across the layers and fail
- Round 2: plate 6 → 7 mm for reserve, arm 8 → 6 mm (was 0.19), 66.9 → 60.9 g

## 2026-12-18 — project created

Scaffolded with `cad new`. `model.py` holds placeholder geometry.
