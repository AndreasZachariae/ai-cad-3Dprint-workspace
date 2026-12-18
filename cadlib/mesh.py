"""Triangle meshes of build123d shapes for the mesh-based checks and renders.

`mesh_shape()` follows build123d's `Shape.tessellate()` but keeps, for every triangle,
the index of the B-rep face it came from, so mesh results (overhangs) can be mapped
back to faces (viewer highlight). Everything is numpy; no extra dependency.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Mesh:
    vertices: np.ndarray  # (N, 3) float
    triangles: np.ndarray  # (M, 3) int, counter-clockwise seen from outside
    face_ids: np.ndarray  # (M,) int, index into shape.faces()

    @property
    def corners(self) -> np.ndarray:
        """(M, 3, 3): the three corner points of each triangle."""
        return self.vertices[self.triangles]

    @property
    def cross(self) -> np.ndarray:
        c = self.corners
        return np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])

    @property
    def areas(self) -> np.ndarray:
        return 0.5 * np.linalg.norm(self.cross, axis=1)

    @property
    def normals(self) -> np.ndarray:
        cross = self.cross
        length = np.linalg.norm(cross, axis=1, keepdims=True)
        return np.divide(cross, length, out=np.zeros_like(cross), where=length > 0)

    def transformed(self, matrix: np.ndarray) -> Mesh:
        """Apply a 4x4 affine transform."""
        homo = np.hstack([self.vertices, np.ones((len(self.vertices), 1))])
        return Mesh((homo @ matrix.T)[:, :3], self.triangles, self.face_ids)


def mesh_shape(shape, tolerance: float = 0.05, angular_tolerance_deg: float = 10) -> Mesh:
    """Tessellate a shape; triangles keep the index of their B-rep face."""
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_Orientation
    from OCP.TopLoc import TopLoc_Location

    shape.mesh(tolerance, math.radians(angular_tolerance_deg))
    vertices: list[np.ndarray] = []
    triangles: list[np.ndarray] = []
    face_ids: list[np.ndarray] = []
    offset = 0
    for index, face in enumerate(shape.faces()):
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face.wrapped, loc)
        if poly is None:
            continue
        trsf = loc.Transformation()
        nodes = np.array(
            [
                (p.X(), p.Y(), p.Z())
                for p in (poly.Node(i).Transformed(trsf) for i in range(1, poly.NbNodes() + 1))
            ],
            dtype=float,
        )
        tris = np.array(
            [(t.Value(1), t.Value(2), t.Value(3)) for t in poly.Triangles()], dtype=np.int64
        )
        if face.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED:
            tris = tris[:, [0, 2, 1]]
        vertices.append(nodes)
        triangles.append(tris - 1 + offset)
        face_ids.append(np.full(len(tris), index, dtype=np.int64))
        offset += len(nodes)
    if not triangles:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), np.zeros(0, dtype=np.int64))
    return Mesh(np.vstack(vertices), np.vstack(triangles), np.concatenate(face_ids))


def location_matrix(location) -> np.ndarray:
    """4x4 numpy matrix of a build123d Location."""
    trsf = location.wrapped.Transformation()
    return np.array(
        [[trsf.Value(r, c) for c in range(1, 5)] for r in range(1, 4)] + [[0.0, 0.0, 0.0, 1.0]]
    )


# --- ray casting -------------------------------------------------------------------------


def ray_hits(
    mesh: Mesh, origins: np.ndarray, directions: np.ndarray, chunk: int = 64, eps: float = 1e-6
) -> np.ndarray:
    """Distance to the first triangle hit along each ray (Möller-Trumbore), inf if none.

    Hits closer than `eps` are ignored, so a ray may start on the surface.
    """
    corners = mesh.corners
    v0 = corners[:, 0]
    e1 = corners[:, 1] - v0
    e2 = corners[:, 2] - v0
    result = np.full(len(origins), np.inf)
    for start in range(0, len(origins), chunk):
        o = origins[start : start + chunk, None, :]  # (R, 1, 3)
        d = directions[start : start + chunk, None, :]
        p = np.cross(d, e2[None])  # (R, M, 3)
        det = np.einsum("ij,rij->ri", e1, p)
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / det
            t_vec = o - v0[None]
            u = np.einsum("rij,rij->ri", t_vec, p) * inv
            q = np.cross(t_vec, e1[None])
            v = np.einsum("rij,rij->ri", d, q) * inv
            t = np.einsum("ij,rij->ri", e2, q) * inv
            valid = (np.abs(det) > 1e-12) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > eps)
        t = np.where(valid, t, np.inf)
        result[start : start + chunk] = t.min(axis=1)
    return result


def sample_surface(mesh: Mesh, count: int, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Area-weighted points on the surface and their outward normals (deterministic)."""
    areas = mesh.areas
    if len(areas) == 0 or areas.sum() <= 0:
        return np.zeros((0, 3)), np.zeros((0, 3))
    rng = np.random.default_rng(seed)
    tri = rng.choice(len(areas), size=count, p=areas / areas.sum())
    r1 = np.sqrt(rng.random(count))
    r2 = rng.random(count)
    c = mesh.corners[tri]
    points = (
        (1 - r1)[:, None] * c[:, 0]
        + (r1 * (1 - r2))[:, None] * c[:, 1]
        + (r1 * r2)[:, None] * c[:, 2]
    )
    return points, mesh.normals[tri]


@dataclass
class ThicknessResult:
    samples: int
    min_mm: float
    p05_mm: float
    median_mm: float
    below: int  # samples thinner than the threshold
    below_share: float
    worst_points: list[list[float]]  # up to 5 locations of the thinnest samples
    distances: np.ndarray = field(default_factory=lambda: np.zeros(0), repr=False)


def wall_thickness(
    mesh: Mesh, threshold: float, samples: int = 1500, seed: int = 0
) -> ThicknessResult:
    """Estimate local wall thickness: cast a ray inward from surface samples.

    A heuristic (spec §9.2): the distance to the opposite surface along the inward
    normal. It underestimates on steep curvature, so treat the result as an estimate.
    """
    points, normals = sample_surface(mesh, samples, seed)
    if len(points) == 0:
        return ThicknessResult(0, math.inf, math.inf, math.inf, 0, 0.0, [])
    start = points - normals * 1e-4
    dist = ray_hits(mesh, start, -normals)
    finite = np.isfinite(dist)
    dist = dist[finite]
    pts = points[finite]
    if len(dist) == 0:
        return ThicknessResult(0, math.inf, math.inf, math.inf, 0, 0.0, [])
    below = dist < threshold
    order = np.argsort(dist)[:5]
    return ThicknessResult(
        samples=int(len(dist)),
        min_mm=float(dist.min()),
        p05_mm=float(np.percentile(dist, 5)),
        median_mm=float(np.median(dist)),
        below=int(below.sum()),
        below_share=float(below.mean()),
        worst_points=[[round(float(x), 2) for x in pts[i]] for i in order if dist[i] < threshold],
        distances=dist,
    )


# --- overhangs ---------------------------------------------------------------------------

# A face exactly at the limit (e.g. a 45° chamfer) is printable; mesh noise must not flip it.
ANGLE_TOLERANCE_DEG = 0.1


@dataclass
class OverhangResult:
    max_angle_deg: float
    area_mm2: float  # area steeper than the limit (not on the bed)
    share: float  # of the total surface area
    downward_area_mm2: float  # all down-facing area not on the bed
    bed_area_mm2: float  # area resting on the bed
    face_ids: list[int]  # B-rep faces mostly overhanging (for highlighting)
    triangle_mask: np.ndarray  # per triangle: overhanging


def overhangs(mesh: Mesh, max_angle_deg: float, bed_tolerance: float = 0.01) -> OverhangResult:
    """Down-facing area steeper than `max_angle_deg` from vertical, in print orientation.

    The angle is measured from the vertical wall: 0° = vertical, 90° = flat ceiling.
    Triangles lying on the bed (z ≈ 0) are not overhangs.
    """
    normals = mesh.normals
    areas = mesh.areas
    nz = np.clip(normals[:, 2], -1.0, 1.0)
    angle = np.degrees(np.arcsin(np.clip(-nz, 0.0, 1.0)))
    on_bed = (mesh.corners[:, :, 2].max(axis=1) <= bed_tolerance) & (nz < -0.99)
    down = (nz < -1e-6) & ~on_bed
    mask = down & (angle > max_angle_deg + ANGLE_TOLERANCE_DEG)
    total = float(areas.sum()) or 1.0
    face_ids = []
    for fid in np.unique(mesh.face_ids[mask]):
        in_face = mesh.face_ids == fid
        if areas[in_face & mask].sum() >= 0.5 * areas[in_face].sum():
            face_ids.append(int(fid))
    return OverhangResult(
        max_angle_deg=float(angle[down].max()) if down.any() else 0.0,
        area_mm2=float(areas[mask].sum()),
        share=float(areas[mask].sum() / total),
        downward_area_mm2=float(areas[down].sum()),
        bed_area_mm2=float(areas[on_bed].sum()),
        face_ids=face_ids,
        triangle_mask=mask,
    )


def support_volume(mesh: Mesh, mask: np.ndarray, max_rays: int = 512) -> float:
    """Estimated support volume (mm³) under the overhanging triangles in `mask`.

    For each overhanging triangle: its area projected onto the bed × the distance
    straight down to the part below it, or to the bed. With more than `max_rays`
    triangles, an area-weighted sample estimates the mean height (deterministic).
    An estimate: slicers add interface gaps and may use tree supports.
    """
    if not mask.any():
        return 0.0
    centroids = mesh.corners[mask].mean(axis=1)
    projected = mesh.areas[mask] * np.abs(mesh.normals[mask][:, 2])
    total = float(projected.sum())
    if total <= 0:
        return 0.0
    if len(centroids) > max_rays:
        rng = np.random.default_rng(0)
        pick = rng.choice(len(centroids), size=max_rays, p=projected / total)
        origins = centroids[pick]
    else:
        origins = centroids
    down = np.tile([0.0, 0.0, -1.0], (len(origins), 1))
    hits = ray_hits(mesh, origins, down, eps=1e-4)
    height = np.minimum(hits, np.maximum(origins[:, 2], 0.0))
    if len(centroids) > max_rays:
        return total * float(height.mean())
    return float((projected * height).sum())
