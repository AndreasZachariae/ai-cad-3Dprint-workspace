"""Generate the reference STEP files of the `adapter-from-step` golden example.

    python tests/fixtures/make_adapter_refs.py [target_dir]

The files stand in for a vendor's STEP downloads (spec §15: "a small generated STEP
committed as a test fixture"). They are committed in
`examples/adapter-from-step/input/refs/`; `tests/test_examples.py` checks that this
script still produces the same geometry. STEP export uses cadlib's fixed header
timestamp, so the files are reproducible.

- flange.step: an existing round flange, Ø60 × 5 mm, central bore Ø22 mm,
  4 holes Ø4.5 mm on a Ø46 mm pitch circle (at 45°). Bottom face on z = 0.
- tube.step: the Ø16 mm tube (Ø12 mm inside, 60 mm long) that will sit in the adapter,
  in its assembled position: standing on z = 5 (the flange's top face), on the Z axis.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from build123d import Align, Cylinder, Pos

from cadlib import export

BOTTOM = (Align.CENTER, Align.CENTER, Align.MIN)
DEFAULT_TARGET = Path(__file__).resolve().parents[2] / "examples/adapter-from-step/input/refs"


def flange():
    part = Cylinder(30, 5, align=BOTTOM) - Cylinder(11, 5, align=BOTTOM)
    for k in range(4):
        a = math.radians(45 + 90 * k)
        part -= Pos(23 * math.cos(a), 23 * math.sin(a), 0) * Cylinder(2.25, 5, align=BOTTOM)
    return part


def tube():
    return Pos(0, 0, 5) * (Cylinder(8, 60, align=BOTTOM) - Cylinder(6, 60, align=BOTTOM))


def main(target: Path = DEFAULT_TARGET) -> list[Path]:
    target.mkdir(parents=True, exist_ok=True)
    return [
        export.step(flange(), target / "flange.step", "flange"),
        export.step(tube(), target / "tube.step", "tube"),
    ]


if __name__ == "__main__":
    for path in main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TARGET):
        print(path)
