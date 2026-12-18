"""Print orientation (spec §8.4).

Models are built in design orientation. The print orientation rotates a part, puts it
on z = 0 and centres it on the bed (XY origin = bed centre).

Orientation specs (project.yaml `print.orientation.<part>`):
  auto         cadlib scores the candidates below and picks the best
  as-modeled   design orientation, only moved onto the bed (same as face:-Z)
  face:+X      the side whose outward normal is +X goes down onto the bed (±X, ±Y, ±Z)
  rot:[rx,ry,rz]  Euler angles in degrees, as build123d `Location((0,0,0), (rx,ry,rz))`
               (R = Rx·Ry·Rz)

Candidates for `auto`: the six face-down options plus each large planar face that is
not axis-aligned (≥ 5 % of the surface), laid down as `rot:[...]`.

Ranking (lexicographic, decisions D-028):
  1. fits a printer that supports the material
  2. fewest load cases that fail in this orientation (strength, `cadlib.strength`:
     stress across the layers lowers the allowable stress)
  3. least estimated support volume, in bands of 1 % of the part volume
  4. lowest worst-case load utilization (layers in the strong direction)
  5. smallest printer
  6. largest bed contact (within 10 % counts as equal)
  7. lowest height, then the candidate order (as-modeled first)
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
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

PLANAR_MIN_SHARE = 0.05  # a planar face of at least this share of the surface is a candidate
PLANAR_MAX = 6  # at most this many extra candidates (largest first)
SUPPORT_BAND = 0.01  # support volume is compared in bands of 1 % of the part volume
BED_CONTACT_BAND = 0.9  # bed contact within 10 % counts as equal

# Callback: rotation matrix (3x3) → per load case (name, utilization, limit, |cos| to Z).
LoadScorer = Callable[[np.ndarray], list[tuple[str, float, float, float]]]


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


def rotation_matrix(rotation: tuple[float, float, float]) -> np.ndarray:
    return meshlib.location_matrix(rotation_location(rotation))[:3, :3]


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


def euler_down(normal) -> tuple[float, float, float]:
    """Euler angles (build123d convention, R = Rx·Ry·Rz) that turn `normal` to -Z."""
    n = np.asarray(normal, dtype=float)
    n = n / np.linalg.norm(n)
    target = np.array([0.0, 0.0, -1.0])
    axis = np.cross(n, target)
    s, c = np.linalg.norm(axis), float(np.dot(n, target))
    if s < 1e-12:
        r = np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    else:
        k = axis / s
        kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        r = np.eye(3) + s * kx + (1 - c) * kx @ kx
    b = math.asin(max(-1.0, min(1.0, r[0, 2])))
    if abs(math.cos(b)) > 1e-9:
        a = math.atan2(-r[1, 2], r[2, 2])
        cz = math.atan2(-r[0, 1], r[0, 0])
    else:  # gimbal lock: put everything into a
        a, cz = math.atan2(r[2, 1], r[1, 1]), 0.0
    return tuple(round(math.degrees(v), 3) + 0.0 for v in (a, b, cz))  # type: ignore[return-value]


def rot_name(rotation: tuple[float, float, float]) -> str:
    return "rot:[" + ",".join(f"{v:g}" for v in rotation) + "]"


def planar_candidates(mesh: meshlib.Mesh) -> list[str]:
    """Large planar faces that are not axis-aligned, as `rot:[...]` candidates."""
    normals, areas = mesh.normals, mesh.areas
    total = float(areas.sum()) or 1.0
    found: list[tuple[float, np.ndarray]] = []
    for fid in np.unique(mesh.face_ids):
        sel = mesh.face_ids == fid
        area = float(areas[sel].sum())
        if area < PLANAR_MIN_SHARE * total:
            continue
        mean = (normals[sel] * areas[sel, None]).sum(axis=0)
        if np.linalg.norm(mean) == 0:
            continue
        mean = mean / np.linalg.norm(mean)
        if np.any(normals[sel] @ mean < math.cos(math.radians(0.1))):
            continue  # curved
        if np.max(np.abs(mean)) > 1 - 1e-6:
            continue  # axis-aligned: already a face:±X/Y/Z candidate
        if any(float(mean @ other) > 1 - 1e-6 for _, other in found):
            continue
        found.append((area, mean))
    found.sort(key=lambda t: -t[0])
    return [rot_name(euler_down(n)) for _, n in found[:PLANAR_MAX]]


@dataclass
class Candidate:
    name: str
    rotation_deg: tuple[float, float, float]
    size_mm: tuple[float, float, float]
    overhang_mm2: float
    support_mm3: float
    bed_contact_mm2: float
    printer: str | None  # smallest printer that fits and supports the material
    loads: list[dict] = field(default_factory=list)

    @property
    def failing(self) -> list[dict]:
        return [ld for ld in self.loads if ld["utilization"] > ld["limit"] + 1e-9]

    @property
    def worst(self) -> dict | None:
        return max(self.loads, key=lambda ld: ld["utilization"]) if self.loads else None

    def as_dict(self) -> dict:
        worst = self.worst
        return {
            "name": self.name,
            "rotation_deg": list(self.rotation_deg),
            "size_mm": [round(v, 3) for v in self.size_mm],
            "overhang_mm2": round(self.overhang_mm2, 1),
            "support_mm3": round(self.support_mm3, 0),
            "bed_contact_mm2": round(self.bed_contact_mm2, 1),
            "printer": self.printer,
            "worst_utilization": round(worst["utilization"], 3) if worst else None,
            "failing_loads": [ld["name"] for ld in self.failing],
            "loads": self.loads,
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
    loads: LoadScorer | None = None,
) -> Candidate:
    rotation = rotation_for(name)
    placed = mesh.transformed(mesh_placement(mesh, rotation))
    size = tuple(float(v) for v in placed.vertices.max(axis=0) - placed.vertices.min(axis=0))
    result = meshlib.overhangs(placed, max_overhang_deg, bed_tolerance)
    support = meshlib.support_volume(placed, result.triangle_mask)
    scored = []
    if loads is not None:
        for load_name, util, limit, cos_z in loads(rotation_matrix(rotation)):
            scored.append(
                {
                    "name": load_name,
                    "utilization": round(util, 4),
                    "limit": round(limit, 4),
                    "across_layers_cos": round(cos_z, 3),
                }
            )
    return Candidate(
        name,
        rotation,
        size,
        result.area_mm2,
        support,
        result.bed_area_mm2,
        printer_for_size(size),
        scored,
    )


def _layers_text(c: Candidate) -> str:
    worst = c.worst
    if worst is None:
        return ""
    where = (
        "in the layer plane"
        if worst["across_layers_cos"] < 0.01
        else (
            "across the layers"
            if worst["across_layers_cos"] > 0.99
            else f"at {math.degrees(math.acos(worst['across_layers_cos'])):.0f}° to print Z"
        )
    )
    text = f"worst load {worst['name']} utilization {worst['utilization']:.2f} ({where})"
    if c.failing:
        text += f", fails {', '.join(ld['name'] for ld in c.failing)}"
    return text


def describe(c: Candidate, max_overhang_deg: float) -> str:
    parts = [
        (
            f"overhang {c.overhang_mm2:.0f} mm² beyond {max_overhang_deg:g}°, "
            f"support ≈ {c.support_mm3:.0f} mm³"
            if c.overhang_mm2 >= 0.5
            else f"no overhang beyond {max_overhang_deg:g}°"
        ),
    ]
    layers = _layers_text(c)
    if layers:
        parts.append(layers)
    parts += [f"bed contact {c.bed_contact_mm2:.0f} mm²", f"height {c.size_mm[2]:.1f} mm"]
    if c.printer is None:
        parts.append("fits no printer that supports the material")
    return "; ".join(parts)


def rank(
    candidates: list[Candidate], printer_rank: dict[str, int], part_volume: float
) -> list[Candidate]:
    """Candidates best first (see the module docstring for the order)."""
    band = max(SUPPORT_BAND * part_volume, 1e-9)

    def primary(c: Candidate):
        worst = c.worst
        return (
            c.printer is None,
            len(c.failing),
            round(c.support_mm3 / band),
            round(worst["utilization"], 2) if worst else 0.0,
            printer_rank.get(c.printer or "", 99),
        )

    order = {c.name: i for i, c in enumerate(candidates)}
    groups: dict[tuple, list[Candidate]] = {}
    for c in candidates:
        groups.setdefault(primary(c), []).append(c)
    ranked: list[Candidate] = []
    for key in sorted(groups):
        pool = groups[key]
        # Bed contact within 10 % counts as equal, so a first-layer chamfer (which
        # shrinks the bottom face a little) does not flip the part; then the lowest
        # height wins, then the candidate order (face:-Z = as-modeled first).
        while pool:
            max_bed = max(c.bed_contact_mm2 for c in pool)
            top = [c for c in pool if c.bed_contact_mm2 >= BED_CONTACT_BAND * max_bed - 1e-9]
            top.sort(key=lambda c: (round(c.size_mm[2], 2), order[c.name]))
            ranked.append(top[0])
            pool.remove(top[0])
    return ranked


def choose(
    mesh: meshlib.Mesh,
    spec: str,
    max_overhang_deg: float,
    bed_tolerance: float,
    printer_for_size,
    printer_rank: dict[str, int],
    loads: LoadScorer | None = None,
    part_volume: float | None = None,
) -> Orientation:
    """Resolve an orientation spec. `printer_for_size(size) -> printer id | None`.

    `loads(rotation)` scores the part's load cases in a rotation (see `LoadScorer`).
    For an explicit spec the candidates are scored too, so the report can say what
    `auto` would pick.
    """
    names = list(CANDIDATES) + planar_candidates(mesh)
    if spec != "auto" and spec not in names and spec != "as-modeled":
        names.append(spec)
    candidates = [
        evaluate(mesh, name, max_overhang_deg, bed_tolerance, printer_for_size, loads)
        for name in names
    ]
    volume = part_volume if part_volume is not None else _mesh_volume(mesh)
    ranked = rank(candidates, printer_rank, volume)
    best = ranked[0]
    as_modeled = candidates[0]

    if spec != "auto":
        chosen_name = "face:-Z" if spec == "as-modeled" else spec
        chosen = next(c for c in candidates if c.name == chosen_name)
        reason = "set in project.yaml" + (" (design orientation)" if spec == "as-modeled" else "")
        reason += f"; {describe(chosen, max_overhang_deg)}"
        if best.name != chosen.name:
            reason += f"; auto would pick {best.name} ({describe(best, max_overhang_deg)})"
        return Orientation(spec, spec, rotation_for(spec), reason, candidates)

    reason = f"{best.name}: {describe(best, max_overhang_deg)}"
    twins = [
        c.name
        for c in ranked[1:]
        if describe(c, max_overhang_deg) == describe(best, max_overhang_deg)
    ]
    if twins:
        reason += f" (equal: {', '.join(twins)})"
    if best is not as_modeled:
        reason += f"; as-modeled (face:-Z): {describe(as_modeled, max_overhang_deg)}"
    best_text = describe(best, max_overhang_deg)
    runner_up = next(
        (
            c
            for c in ranked[1:]
            if c is not as_modeled and describe(c, max_overhang_deg) != best_text
        ),
        None,
    )
    if runner_up is not None and len(candidates) > 2:
        reason += f"; next best {runner_up.name}: {describe(runner_up, max_overhang_deg)}"
    return Orientation("auto", best.name, best.rotation_deg, reason, candidates)


def _mesh_volume(mesh: meshlib.Mesh) -> float:
    c = mesh.corners
    return float(abs(np.einsum("ij,ij->i", c[:, 0], np.cross(c[:, 1], c[:, 2])).sum()) / 6)
