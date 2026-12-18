"""Print orientation (spec §8.4).

Models are built in design orientation. The print orientation rotates a part, puts it
on z = 0 and centres it on the bed (XY origin = bed centre).

Orientation specs (project.yaml `print.orientation.<part>`):
  auto         cadlib picks among the six face-down candidates (below)
  as-modeled   design orientation, only moved onto the bed (same as face:-Z)
  face:+X      the side whose outward normal is +X goes down onto the bed (±X, ±Y, ±Z)
  rot:[rx,ry,rz]  Euler angles in degrees, as build123d `Rotation(rx, ry, rz)`

M2 scoring for `auto` is simple: fit on a supported printer, then the least overhang
area beyond the material's limit, then the smallest printer, the largest bed contact
(within 10 % counts as equal), the lowest height, as-modeled first.
M3 refines it (support estimate, load direction vs. layers).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from cadlib import mesh as meshlib

# Rotation that brings the named outward direction to -Z (down onto the bed).
FACE_ROTATIONS: dict[str, tuple[float, float, float]] = {
    "-Z": (0.0, 0.0, 0.0),
    "+Z": (180.0, 0.0, 0.0),
    "+X": (0.0, 90.0, 0.0),
    "-X": (0.0, -90.0, 0.0),
    "+Y": (-90.0, 0.0, 0.0),
    "-Y": (90.0, 0.0, 0.0),
}
CANDIDATES = tuple(f"face:{k}" for k in FACE_ROTATIONS)
_ROT_RE = re.compile(r"^rot:\[\s*(-?[0-9.]+)\s*,\s*(-?[0-9.]+)\s*,\s*(-?[0-9.]+)\s*\]$")


def rotation_for(name: str) -> tuple[float, float, float]:
    if name == "as-modeled":
        return FACE_ROTATIONS["-Z"]
    if name.startswith("face:"):
        return FACE_ROTATIONS[name[5:]]
    match = _ROT_RE.match(name)
    if match:
        return tuple(float(g) for g in match.groups())  # type: ignore[return-value]
    raise ValueError(f"unknown orientation {name!r}")


def rotation_location(rotation: tuple[float, float, float]):
    from build123d import Location

    return Location((0, 0, 0), rotation)


def placement(shape, rotation: tuple[float, float, float]):
    """Location that rotates `shape`, then puts it on z = 0 centred on the XY origin."""
    from build123d import Location, Pos

    rot = rotation_location(rotation)
    box = shape.moved(rot).bounding_box()
    return Pos(-box.center().X, -box.center().Y, -box.min.Z) * rot if box else Location()


def mesh_placement(mesh: meshlib.Mesh, rotation: tuple[float, float, float]) -> np.ndarray:
    """4x4 matrix equivalent of `placement()` computed on a mesh (fast, for scoring)."""
    rot = meshlib.location_matrix(rotation_location(rotation))
    pts = mesh.vertices @ rot[:3, :3].T
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    shift = np.eye(4)
    shift[:3, 3] = [-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]]
    return shift @ rot


@dataclass
class Candidate:
    name: str
    rotation_deg: tuple[float, float, float]
    size_mm: tuple[float, float, float]
    overhang_mm2: float
    bed_contact_mm2: float
    printer: str | None  # smallest printer that fits and supports the material

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "rotation_deg": list(self.rotation_deg),
            "size_mm": [round(v, 3) for v in self.size_mm],
            "overhang_mm2": round(self.overhang_mm2, 1),
            "bed_contact_mm2": round(self.bed_contact_mm2, 1),
            "printer": self.printer,
        }


@dataclass
class Orientation:
    spec: str  # as written in project.yaml (default auto)
    name: str  # the chosen orientation
    rotation_deg: tuple[float, float, float]
    rationale: str
    candidates: list[Candidate] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "spec": self.spec,
            "chosen": self.name,
            "rotation_deg": list(self.rotation_deg),
            "rationale": self.rationale,
            "candidates": [c.as_dict() for c in self.candidates],
        }


def evaluate(
    mesh: meshlib.Mesh,
    name: str,
    max_overhang_deg: float,
    bed_tolerance: float,
    printer_for_size,
) -> Candidate:
    rotation = rotation_for(name)
    placed = mesh.transformed(mesh_placement(mesh, rotation))
    size = tuple(float(v) for v in placed.vertices.max(axis=0) - placed.vertices.min(axis=0))
    result = meshlib.overhangs(placed, max_overhang_deg, bed_tolerance)
    return Candidate(
        name, rotation, size, result.area_mm2, result.bed_area_mm2, printer_for_size(size)
    )


def choose(
    mesh: meshlib.Mesh,
    spec: str,
    max_overhang_deg: float,
    bed_tolerance: float,
    printer_for_size,
    printer_rank: dict[str, int],
) -> Orientation:
    """Resolve an orientation spec. `printer_for_size(size) -> printer id | None`."""
    if spec != "auto":
        rotation = rotation_for(spec)
        reason = "set in project.yaml"
        if spec == "as-modeled":
            reason += " (design orientation)"
        return Orientation(spec, spec, rotation, reason)

    candidates = [
        evaluate(mesh, name, max_overhang_deg, bed_tolerance, printer_for_size)
        for name in CANDIDATES
    ]

    def primary(c: Candidate):
        return (c.printer is None, round(c.overhang_mm2, 0), printer_rank.get(c.printer or "", 99))

    best_primary = min(primary(c) for c in candidates)
    pool = [c for c in candidates if primary(c) == best_primary]
    # Bed contact within 10 % counts as equal, so a first-layer chamfer (which shrinks
    # the bottom face a little) does not flip the part; then the lowest height wins,
    # then the candidate order (face:-Z = as-modeled first).
    max_bed = max(c.bed_contact_mm2 for c in pool)
    pool = [c for c in pool if c.bed_contact_mm2 >= 0.9 * max_bed - 1e-9]
    best = min(pool, key=lambda c: round(c.size_mm[2], 2))
    as_modeled = candidates[0]
    parts = [
        f"{best.name}: overhang {best.overhang_mm2:.0f} mm² beyond {max_overhang_deg:g}°",
        f"bed contact {best.bed_contact_mm2:.0f} mm²",
        f"height {best.size_mm[2]:.1f} mm",
    ]
    if best.printer is None:
        parts.append("fits no printer that supports the material")
    if best is not as_modeled:
        parts.append(f"as-modeled: overhang {as_modeled.overhang_mm2:.0f} mm²")
    return Orientation("auto", best.name, best.rotation_deg, "; ".join(parts), candidates)
