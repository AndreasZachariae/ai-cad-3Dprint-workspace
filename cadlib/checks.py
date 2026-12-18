"""Check results and the requirement check framework (spec §9.2).

A check has a severity (error | warning | info) and a status (pass | fail | info | skip).
Requirement checks come from `check:` entries in project.yaml and are evaluated against
named params, named measurements (`measures()` in model.py) and geometry queries.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from cadlib.schema import (
    BBoxCheck,
    ClearanceCheck,
    DimensionCheck,
    HoleCheck,
    LoadCheck,
    ProjectFile,
    RefClearanceCheck,
    Requirement,
)

Severity = Literal["error", "warning", "info"]
Status = Literal["pass", "fail", "info", "skip"]


@dataclass
class CheckResult:
    id: str
    name: str
    severity: Severity
    status: Status
    message: str
    part: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def summarize(checks: list[dict[str, Any]]) -> dict[str, int]:
    out = {"passed": 0, "errors": 0, "warnings": 0, "info": 0, "skipped": 0}
    for c in checks:
        if c["status"] == "pass":
            out["passed"] += 1
        elif c["status"] == "fail":
            out["errors" if c["severity"] == "error" else "warnings"] += 1
        elif c["status"] == "skip":
            out["skipped"] += 1
        else:
            out["info"] += 1
    return out


# --- requirement evaluation ----------------------------------------------------------


class Unverifiable(Exception):
    """The check cannot be evaluated (missing measurement, unknown part, ...)."""


@dataclass
class EvalContext:
    params: Any  # the resolved Params instance
    parts: dict[str, Any]  # design orientation
    measures: dict[str, float] = field(default_factory=dict)
    measures_error: str | None = None
    load_ref: Callable[[str], Any] | None = None
    analysis: list[dict[str, Any]] | None = None  # resolved strength records


@dataclass
class Outcome:
    met: bool
    evidence: str


def _value(ref: str, ctx: EvalContext) -> float:
    kind, _, name = ref.partition(":")
    if kind == "param":
        if not hasattr(ctx.params, name):
            raise Unverifiable(f"unknown parameter {name!r}")
        return float(getattr(ctx.params, name))
    if ctx.measures_error:
        raise Unverifiable(f"measures() failed: {ctx.measures_error}")
    if name not in ctx.measures:
        raise Unverifiable(f"measures() returns no {name!r} (define it in model.py)")
    return float(ctx.measures[name])


def _part(name: str | None, ctx: EvalContext):
    if name is None:
        from build123d import Compound

        return Compound(list(ctx.parts.values()))
    if name not in ctx.parts:
        raise Unverifiable(f"unknown part {name!r} (parts: {sorted(ctx.parts)})")
    return ctx.parts[name]


def _fmt(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def eval_bbox(check: BBoxCheck, ctx: EvalContext) -> Outcome:
    size = _part(check.part, ctx).bounding_box().size
    dims = (size.X, size.Y, size.Z)
    problems = []
    for axis, value, hi, lo in zip(
        "xyz", dims, check.max_mm or (None,) * 3, check.min_mm or (None,) * 3, strict=True
    ):
        if hi is not None and value > hi + check.tol_mm:
            problems.append(f"{axis} {_fmt(value)} > {_fmt(hi)}")
        if lo is not None and value < lo - check.tol_mm:
            problems.append(f"{axis} {_fmt(value)} < {_fmt(lo)}")
    text = "size " + " × ".join(_fmt(v) for v in dims) + " mm"
    return Outcome(not problems, text + (f": {'; '.join(problems)}" if problems else ""))


def eval_dimension(check: DimensionCheck, ctx: EvalContext) -> Outcome:
    value = _value(check.value, ctx)
    problems = []
    if check.target_mm is not None and abs(value - check.target_mm) > check.tol_mm:
        problems.append(f"target {_fmt(check.target_mm)} ± {_fmt(check.tol_mm)}")
    if check.min_mm is not None and value < check.min_mm:
        problems.append(f"min {_fmt(check.min_mm)}")
    if check.max_mm is not None and value > check.max_mm:
        problems.append(f"max {_fmt(check.max_mm)}")
    text = f"{check.value} = {_fmt(value)} mm"
    return Outcome(not problems, text + (f", violates {', '.join(problems)}" if problems else ""))


def eval_clearance(check: ClearanceCheck, ctx: EvalContext) -> Outcome:
    if check.hole and check.shaft:
        hole, shaft = _value(check.hole, ctx), _value(check.shaft, ctx)
        what = f"{check.hole} {_fmt(hole)} − {check.shaft} {_fmt(shaft)}"
    elif check.value and check.target_mm is not None:
        hole, shaft = _value(check.value, ctx), check.target_mm
        what = f"{check.value} {_fmt(hole)} − mating {_fmt(shaft)}"
    else:
        raise Unverifiable("clearance check needs value + target_mm, or hole + shaft")
    gap = hole - shaft
    if check.per_side:
        gap /= 2
        what = f"({what}) / 2"
    ok = abs(gap - check.clearance_mm) <= check.tol_mm + 1e-9
    side = " per side" if check.per_side else ""
    return Outcome(
        ok,
        f"{what} = {_fmt(gap)} mm{side} (want {_fmt(check.clearance_mm)} ± {_fmt(check.tol_mm)})",
    )


def cylinder_radius(face) -> float:
    """Radius of a cylindrical face, also when its surface is trimmed.

    build123d's `Face.radius` returns None for a `Geom_RectangularTrimmedSurface` (e.g. the
    face left where two holes overlap); `axis_of_rotation` already unwraps it.
    """
    from OCP.Geom import Geom_OffsetSurface, Geom_RectangularTrimmedSurface

    surf = face.geom_adaptor()
    while isinstance(surf, (Geom_RectangularTrimmedSurface, Geom_OffsetSurface)):
        surf = surf.BasisSurface()
    return float(surf.Cylinder().Radius())


def _face_arc(face, radius: float, direction) -> float:
    """Angle (rad) a cylindrical face covers around its axis: area / (r · height)."""
    pts = [(v.X, v.Y, v.Z) for v in face.vertices()]
    if len(pts) < 2:
        bb = face.bounding_box()
        pts = [(bb.min.X, bb.min.Y, bb.min.Z), (bb.max.X, bb.max.Y, bb.max.Z)]
    along = [x * direction.X + y * direction.Y + z * direction.Z for x, y, z in pts]
    height = (max(along) - min(along)) or 1e-9
    return face.area / (radius * height)


CLOSED_HOLE_DEG = 270.0  # a hole goes at least 3/4 around; less is a slot or a corner round


def find_holes(shape, tol: float = 1e-3) -> list[dict[str, Any]]:
    """Cylindrical holes (inward-facing cylinder faces) grouped by axis.

    Each entry: `diameter_mm`, `axis`, `point` (on the axis, closest to the origin) and
    `arc_deg`, the angle the hole's faces cover around the axis (360 for a full hole; a hole
    cut open at an edge or a half-round channel has less, see `CLOSED_HOLE_DEG`).
    """
    import math

    from build123d import GeomType

    holes: list[dict[str, Any]] = []
    for face in shape.faces():
        if face.geom_type != GeomType.CYLINDER:
            continue
        axis = face.axis_of_rotation
        center = face.center()
        # Inward-facing: the surface normal points towards the axis.
        foot = axis.position + axis.direction * (center - axis.position).dot(axis.direction)
        if face.normal_at(center).dot(foot - center) <= 0:
            continue
        radius = cylinder_radius(face)
        diameter = 2 * radius
        direction = axis.direction.normalized()
        if direction.X + direction.Y + direction.Z < 0:
            direction = -direction
        # Point on the axis closest to the origin identifies the line.
        p = axis.position
        key_point = p - direction * p.dot(direction)
        arc = _face_arc(face, radius, direction)
        for hole in holes:
            if (
                abs(hole["diameter_mm"] - diameter) < tol
                and (hole["_dir"] - direction).length < 1e-6
                and (hole["_point"] - key_point).length < tol
            ):
                hole["_arc"] += arc
                break
        else:
            holes.append(
                {"diameter_mm": diameter, "_dir": direction, "_point": key_point, "_arc": arc}
            )
    return [
        {
            "diameter_mm": round(h["diameter_mm"], 4),
            "axis": [round(v, 4) for v in tuple(h["_dir"])],
            "point": [round(v, 3) for v in tuple(h["_point"])],
            "arc_deg": round(min(math.degrees(h["_arc"]), 360.0), 1),
        }
        for h in holes
    ]


def eval_hole(check: HoleCheck, ctx: EvalContext) -> Outcome:
    found = find_holes(_part(check.part, ctx))
    holes = [h for h in found if h["arc_deg"] >= check.min_arc_deg]
    matching = [h for h in holes if abs(h["diameter_mm"] - check.diameter_mm) <= check.tol_mm]
    others = sorted({h["diameter_mm"] for h in holes} - {h["diameter_mm"] for h in matching})
    open_ = [
        h
        for h in found
        if h["arc_deg"] < check.min_arc_deg
        and abs(h["diameter_mm"] - check.diameter_mm) <= check.tol_mm
    ]
    text = (
        f"{len(matching)} hole(s) Ø{_fmt(check.diameter_mm)} ± {_fmt(check.tol_mm)} in {check.part}"
    )
    if others:
        text += f" (other diameters: {', '.join(_fmt(d) for d in others)})"
    if open_:
        arcs = ", ".join(f"{h['arc_deg']:.0f}°" for h in open_)
        text += (
            f"; {len(open_)} not counted: open to an edge, only {arcs} of "
            f"≥ {check.min_arc_deg:.0f}° around"
        )
    ok = len(matching) == check.count if check.count is not None else bool(matching)
    if check.count is not None and not ok:
        text += f", expected {check.count}"
    return Outcome(ok, text)


def eval_ref_clearance(check: RefClearanceCheck, ctx: EvalContext) -> Outcome:
    if ctx.load_ref is None:
        raise Unverifiable("reference files are not available")
    try:
        ref = ctx.load_ref(check.ref)
    except Exception as exc:  # missing file, unsupported format
        raise Unverifiable(str(exc)) from exc
    part = _part(check.part, ctx)
    collision = 0.0
    if ref.solids():
        common = part.intersect(ref)
        collision = sum(s.volume for s in common.solids()) if common else 0.0
    distance = part.distance_to(ref)
    if collision > 1e-6:
        return Outcome(False, f"collides with {check.ref}: {collision:.2f} mm³ overlap")
    ok = distance >= check.min_mm - 1e-6
    return Outcome(ok, f"min gap to {check.ref} {_fmt(distance)} mm (want ≥ {_fmt(check.min_mm)})")


def eval_load(check: LoadCheck, ctx: EvalContext, requirement_id: str) -> Outcome:
    results = [r for r in (ctx.analysis or []) if r.get("requirement") == requirement_id]
    if not results:
        raise Unverifiable(
            "no strength calculation for this requirement: add a load case with "
            f"requirement={requirement_id!r} to analysis() in model.py (cadlib.strength)"
        )
    broken = [r for r in results if r.get("utilization") is None]
    if broken:
        raise Unverifiable(
            "; ".join(f"{r['name']}: {r.get('error', 'not evaluated')}" for r in broken)
        )
    worst = max(results, key=lambda r: r["utilization"])
    util = worst["utilization"]
    limit = 1.0 / check.safety_factor
    names = ", ".join(r["name"] for r in results)
    return Outcome(
        util <= limit + 1e-9,
        f"worst utilization {util:.2f} ({worst['name']}; limit {limit:.2f} for SF "
        f"{check.safety_factor:g}; {check.force_N:g} N; cases: {names})",
    )


def evaluate_requirement(
    req: Requirement, ctx: EvalContext
) -> tuple[dict[str, Any], CheckResult | None]:
    """Report entry for one requirement and, if it has a check, the CheckResult."""
    entry: dict[str, Any] = {
        "id": req.id,
        "text": req.text,
        "kind": req.kind,
        "source": req.source,
        "proposed": req.source == "claude",
        "declared_status": req.status,
        "check": req.check.model_dump() if req.check else None,
    }
    if req.check is None:
        if req.status == "open":
            entry["status"] = "unverifiable"
            entry["evidence"] = req.evidence or "no machine check and no justification yet"
        else:
            entry["status"] = req.status
            entry["evidence"] = req.evidence
        return entry, None

    check = req.check
    try:
        if isinstance(check, BBoxCheck):
            outcome = eval_bbox(check, ctx)
        elif isinstance(check, DimensionCheck):
            outcome = eval_dimension(check, ctx)
        elif isinstance(check, ClearanceCheck):
            outcome = eval_clearance(check, ctx)
        elif isinstance(check, HoleCheck):
            outcome = eval_hole(check, ctx)
        elif isinstance(check, RefClearanceCheck):
            outcome = eval_ref_clearance(check, ctx)
        elif isinstance(check, LoadCheck):
            outcome = eval_load(check, ctx, req.id)
        else:  # pragma: no cover - the schema is a closed union
            raise Unverifiable(f"unknown check type {check.type}")
    except Unverifiable as exc:
        entry["status"] = "unverifiable"
        entry["evidence"] = str(exc)
        result = CheckResult(
            f"requirement:{req.id}",
            f"Requirement {req.id}",
            "info",
            "skip",
            str(exc),
            None,
            {"type": check.type},
        )
        return entry, result
    except Exception as exc:  # a geometry query failed: report, don't crash the build
        entry["status"] = "unverifiable"
        entry["evidence"] = f"check failed: {type(exc).__name__}: {exc}"
        result = CheckResult(
            f"requirement:{req.id}",
            f"Requirement {req.id}",
            "info",
            "skip",
            entry["evidence"],
            None,
            {"type": check.type},
        )
        return entry, result

    entry["status"] = "met" if outcome.met else "violated"
    entry["evidence"] = outcome.evidence
    result = CheckResult(
        f"requirement:{req.id}",
        f"Requirement {req.id} ({check.type})",
        "error",
        "pass" if outcome.met else "fail",
        outcome.evidence,
        getattr(check, "part", None),
        {"type": check.type},
    )
    return entry, result


def evaluate_requirements(
    project: ProjectFile, ctx: EvalContext
) -> tuple[list[dict], list[CheckResult]]:
    entries, results = [], []
    for req in project.active_requirements():
        entry, result = evaluate_requirement(req, ctx)
        entries.append(entry)
        if result is not None:
            results.append(result)
    return entries, results


def requirement_summary(entries: list[dict[str, Any]]) -> dict[str, int]:
    out = {"met": 0, "violated": 0, "open": 0, "unverifiable": 0, "proposed": 0}
    for e in entries:
        out[e["status"]] = out.get(e["status"], 0) + 1
        out["proposed"] += 1 if e["proposed"] else 0
    return out
