"""Printability checks on one part and printer selection (spec §8.4, §9.2).

Geometry checks use the exact B-rep. Overhang and wall thickness checks use a mesh of
the part in print orientation; they are estimates and are reported as such.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from cadlib import config
from cadlib import mesh as meshlib
from cadlib.checks import CheckResult, cylinder_radius

# --- printer selection ----------------------------------------------------------------


def fits(size: tuple[float, float, float], printer: config.Printer, margin: float) -> bool:
    """Fits the build volume with `margin` free per side in X and Y (a 90° turn is allowed)."""
    w, d, h = printer.volume_mm
    x, y, z = size
    flat = (x + 2 * margin <= w and y + 2 * margin <= d) or (
        y + 2 * margin <= w and x + 2 * margin <= d
    )
    return flat and z <= h


@dataclass
class PrinterChoice:
    requested: str
    printer: str | None
    fits: bool
    supports_material: bool
    reason: str
    tried: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.printer is not None and self.fits and self.supports_material

    def as_dict(self) -> dict[str, Any]:
        name = config.printers().printers[self.printer].name if self.printer else None
        return {
            "requested": self.requested,
            "id": self.printer,
            "name": name,
            "fits": self.fits,
            "supports_material": self.supports_material,
            "reason": self.reason,
            "tried": self.tried,
        }


def select_printer(
    size: tuple[float, float, float], material: str, requested: str = "auto"
) -> PrinterChoice:
    """The requested printer, or for `auto` the first in selection_order that fits and
    supports the material (A1 mini → X1C → H2S)."""
    cfg = config.printers()
    margin = cfg.margin_mm
    dims = " × ".join(f"{v:.1f}" for v in size)
    if requested != "auto":
        printer = cfg.printers[requested]
        ok_fit = fits(size, printer, margin)
        ok_mat = material in printer.materials
        problems = []
        if not ok_fit:
            problems.append(f"{dims} mm does not fit {printer.volume_mm} with {margin:g} mm margin")
        if not ok_mat:
            problems.append(f"{printer.name} does not support {material}")
        reason = "; ".join(problems) or f"set in project.yaml; {dims} mm fits"
        return PrinterChoice(requested, requested, ok_fit, ok_mat, reason)

    tried = []
    for printer in cfg.ordered():
        ok_mat = material in printer.materials
        ok_fit = fits(size, printer, margin)
        tried.append({"id": printer.id, "fits": ok_fit, "supports_material": ok_mat})
        if ok_mat and ok_fit:
            skipped = [t["id"] for t in tried[:-1]]
            why = f"smallest printer that fits {dims} mm and supports {material}"
            if skipped:
                why += f" (skipped: {', '.join(skipped)})"
            return PrinterChoice("auto", printer.id, True, True, why, tried)
    any_mat = [p for p in cfg.ordered() if material in p.materials]
    reason = f"{dims} mm fits no printer that supports {material}"
    largest = any_mat[-1].id if any_mat else None
    return PrinterChoice("auto", largest, False, bool(any_mat), reason, tried)


def printer_for_size(material: str, requested: str):
    """Callback for orientation scoring: printer id that would be used, or None."""

    def pick(size: tuple[float, float, float]) -> str | None:
        choice = select_printer(size, material, requested)
        return choice.printer if choice.ok else None

    return pick


# --- geometry validity ----------------------------------------------------------------


MAX_OPEN_EDGES_SHOWN = 4


def open_edges(solid) -> list:
    """Edges of a solid that bound only one face (where the surface is open)."""
    from build123d import Compound
    from OCP.ShapeAnalysis import ShapeAnalysis_Shell

    analysis = ShapeAnalysis_Shell()
    analysis.LoadShells(solid.wrapped)
    analysis.CheckOrientedShells(solid.wrapped, True, True)
    if not analysis.HasFreeEdges():
        return []
    return list(Compound(analysis.FreeEdges()).edges())


def open_edges_text(solids) -> str:
    """': open edges at (x, y, z) length L, ...' so the defect can be found without a script."""
    try:
        edges = [e for s in solids for e in open_edges(s)]
    except Exception:  # noqa: BLE001 - a diagnosis must never fail the check
        return ""
    if not edges:
        return ": no free edge found, so an edge is shared by more than two faces"
    edges.sort(key=lambda e: -e.length)
    shown = ", ".join(
        f"({c.X:.2f}, {c.Y:.2f}, {c.Z:.2f}) length {e.length:.2f}"
        for e in edges[:MAX_OPEN_EDGES_SHOWN]
        for c in [e.center()]
    )
    more = (
        f" and {len(edges) - MAX_OPEN_EDGES_SHOWN} more"
        if len(edges) > MAX_OPEN_EDGES_SHOWN
        else ""
    )
    return f": {len(edges)} open edge(s), centers at {shown}{more}"


def validity(name: str, shape, allow_multiple: bool) -> tuple[CheckResult, dict[str, Any]]:
    solids = shape.solids()
    problems = []
    if not shape.is_valid:
        problems.append("OCCT reports invalid geometry (BRepCheck)")
    if not solids:
        problems.append("no solid (faces or wires only?)")
    if len(solids) > 1 and not allow_multiple:
        problems.append(
            f"{len(solids)} separate solids (fuse them, or list the part in "
            "print.allow_multiple_solids)"
        )
    open_solids = [s for s in solids if not s.is_manifold]
    if open_solids:
        problems.append(
            f"{len(open_solids)} solid(s) not closed (edges without two faces)"
            + open_edges_text(open_solids)
        )
    bad_volume = sum(1 for s in solids if not s.volume > 1e-9)
    if bad_volume:
        problems.append(f"{bad_volume} solid(s) with zero or negative volume")
    info = {"solids": len(solids), "valid": not problems}
    if problems:
        return CheckResult(
            f"valid:{name}", "Geometry valid", "error", "fail", "; ".join(problems), name
        ), info
    return CheckResult(
        f"valid:{name}", "Geometry valid", "error", "pass", f"{len(solids)} closed solid(s)", name
    ), info


# --- mesh based checks ------------------------------------------------------------------


def overhang_check(
    name: str, result: meshlib.OverhangResult, limit: float, severity: str = "info"
) -> CheckResult:
    """Overhangs beyond `limit`. Severity `info` (the default, print_rules.yaml): support is
    an accepted way to print them (D-056); `warning`: they should be designed away."""
    details = {
        "limit_deg": limit,
        "max_angle_deg": round(result.max_angle_deg, 1),
        "area_mm2": round(result.area_mm2, 1),
        "share": round(result.share, 4),
        "bed_contact_mm2": round(result.bed_area_mm2, 1),
        "faces": result.face_ids,
    }
    if result.area_mm2 < 1.0:
        msg = f"no overhang beyond {limit:g}° (max {result.max_angle_deg:.0f}°)"
        return CheckResult(f"overhang:{name}", "Overhangs", severity, "pass", msg, name, details)
    msg = (
        f"{result.area_mm2:.0f} mm² ({result.share:.1%} of the surface) steeper than {limit:g}°, "
        f"max {result.max_angle_deg:.0f}°: needs support or bridging"
    )
    # As info it is a note (status "info", like the first-layer chamfer), not a failure that
    # counts as a warning.
    status = "info" if severity == "info" else "fail"
    return CheckResult(f"overhang:{name}", "Overhangs", severity, status, msg, name, details)


def wall_check(name: str, result: meshlib.ThicknessResult, min_wall: float) -> CheckResult:
    details = {
        "estimate": True,
        "threshold_mm": min_wall,
        "samples": result.samples,
        "min_mm": finite_round(result.min_mm),
        "p05_mm": finite_round(result.p05_mm),
        "median_mm": finite_round(result.median_mm),
        "below_share": round(result.below_share, 4),
        "worst_points": result.worst_points,
    }
    # Single samples below the limit happen at edges and fillets; flag 0.5 % and more.
    if result.below_share < 0.005:
        msg = f"estimated min wall ≈ {result.p05_mm:.2f} mm (5th percentile) ≥ {min_wall:g} mm"
        return CheckResult(
            f"wall:{name}", "Min wall thickness", "warning", "pass", msg, name, details
        )
    msg = (
        f"estimate: {result.below_share:.1%} of the surface has walls below {min_wall:g} mm "
        f"(thinnest ≈ {result.min_mm:.2f} mm near {result.worst_points[:1]})"
    )
    return CheckResult(f"wall:{name}", "Min wall thickness", "warning", "fail", msg, name, details)


def small_features_check(
    name: str, shape, thickness: meshlib.ThicknessResult, min_feature: float
) -> CheckResult:
    from build123d import GeomType
    from OCP.BRepTools import BRepTools

    def arc_span(face) -> float:
        umin, umax, _, _ = BRepTools.UVBounds_s(face.wrapped)
        return umax - umin

    # Pins and holes (half a circle or more). Small concave corner rounds are harmless:
    # the nozzle just prints a sharper corner.
    # cylinder_radius(), not Face.radius: that is None for a trimmed cylindrical surface.
    cylinders = [
        (f, 2 * cylinder_radius(f)) for f in shape.faces() if f.geom_type == GeomType.CYLINDER
    ]
    small_cyl = sorted(
        {round(d, 3) for f, d in cylinders if d < min_feature and arc_span(f) >= math.pi - 1e-6}
    )
    thin = int((thickness.distances < min_feature).sum()) if len(thickness.distances) else 0
    thin_share = thin / thickness.samples if thickness.samples else 0.0
    details = {
        "threshold_mm": min_feature,
        "small_cylinder_diameters_mm": small_cyl,
        "thin_share": round(thin_share, 4),
    }
    problems = []
    if small_cyl:
        problems.append(f"cylindrical features Ø {small_cyl} mm")
    if thin_share >= 0.005:
        problems.append(f"{thin_share:.1%} of the surface thinner than {min_feature:g} mm")
    if problems:
        msg = "below 2 × nozzle: " + "; ".join(problems)
        return CheckResult(f"small:{name}", "Small features", "warning", "fail", msg, name, details)
    return CheckResult(
        f"small:{name}",
        "Small features",
        "warning",
        "pass",
        f"none below {min_feature:g} mm",
        name,
        details,
    )


def first_layer_check(
    name: str, placed_shape, bed_tolerance: float, chamfer_mm: float
) -> CheckResult:
    """Info: are the edges on the bed chamfered against elephant's foot?"""
    from build123d import Face, GeomType
    from build123d.topology import topo_explore_connected_faces

    bottoms = [
        f
        for f in placed_shape.faces()
        if f.geom_type == GeomType.PLANE
        and f.bounding_box().max.Z <= bed_tolerance
        and f.normal_at(f.center()).Z < -0.99
    ]

    def treated_edges(bottom, edges) -> tuple[int, int]:
        total = treated = 0
        for edge in edges:
            neighbours = [
                Face(f)
                for f in topo_explore_connected_faces(edge, placed_shape)
                if not f.IsSame(bottom.wrapped)
            ]
            if not neighbours:
                continue
            total += 1
            nz = neighbours[0].normal_at(edge.position_at(0.5)).Z
            if -0.95 < nz < -0.05:  # sloped, down-facing: a chamfer
                treated += 1
        return total, treated

    total = treated = inner_total = inner_treated = 0
    for bottom in bottoms:
        outer = bottom.outer_wire().edges()
        t, c = treated_edges(bottom, outer)
        total, treated = total + t, treated + c
        inner = [e for w in bottom.inner_wires() for e in w.edges()]
        t, c = treated_edges(bottom, inner)
        inner_total, inner_treated = inner_total + t, inner_treated + c
    details = {
        "outline_edges": total,
        "outline_chamfered": treated,
        "opening_edges": inner_total,
        "opening_chamfered": inner_treated,
        "recommended_mm": chamfer_mm,
    }
    if total == 0:
        msg = "no flat face on the bed"
    elif treated == total:
        msg = f"bed outline chamfered ({total} edges)"
    else:
        msg = (
            f"{treated}/{total} bed outline edges chamfered "
            f"(recommended {chamfer_mm:g} mm against elephant's foot)"
        )
    if inner_total:
        msg += (
            f"; {inner_treated}/{inner_total} edges of openings on the bed chamfered "
            "(elephant's foot narrows them)"
        )
    return CheckResult(
        f"first_layer:{name}", "First-layer chamfer", "info", "info", msg, name, details
    )


def finite_round(value: float) -> float | None:
    return None if math.isinf(value) or math.isnan(value) else round(value, 3)


def size_of(mesh: meshlib.Mesh) -> tuple[float, float, float]:
    if len(mesh.vertices) == 0:
        return (0.0, 0.0, 0.0)
    span = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
    return tuple(float(v) for v in np.round(span, 6))  # type: ignore[return-value]
