"""Strength hand calculations (spec §9.4). Units: N, mm, MPa (= N/mm²).

Two layers:

1. **Formulas**: cross-sections (`Rect`, `Round`, `Tube`, `RectTube`) and plain functions
   (`cantilever`, `simply_supported`, `axial`, `bearing`, `shear_cylinder`) that return
   numbers. They are unit-tested against hand calculations.
2. **Load cases** for `analysis(p, parts)` in model.py: `cantilever_bending`,
   `beam_bending`, `tension`, `bearing_pressure`, `pullout`. A load case knows its
   geometry and the direction of its governing stress in design coordinates, but not
   the material or the print orientation. cadlib resolves it (`resolve()`): the force
   (from the `load` requirement unless given), the allowable stress from
   `config/materials.yaml` and the cross-layer factor for the chosen print orientation.
   So `analysis()` stays independent of the orientation, and the orientation scoring
   can ask how each candidate would change the utilization.

    from cadlib import strength as st

    def analysis(p, parts):
        return [
            st.cantilever_bending(
                "arm_bending", "bracket", length=p.arm_length, stress_axis="X",
                section=st.Rect(b=p.width, h=p.arm_thickness), requirement="R2",
            ),
        ]

Allowable stress (spec §9.4):
    σ_allow = σ_TDS,XY × derating × f_layers
    f_layers = 1 − (1 − f_Z)·cos²θ, with θ the angle between the stress direction and the
    print Z axis (1 in the layer plane, f_Z straight across the layers), and
    f_Z = min(cross_layer_factor, σ_TDS,Z / σ_TDS,XY) (the more cautious of the two).
    Shear (pull-out, pull-through): τ_allow = 0.5 × σ_allow (Tresca).
A load requirement is met when utilization = σ / σ_allow ≤ 1 / SF.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

DEFAULT_SAFETY_FACTOR = 2.0
SHEAR_FACTOR = 0.5  # τ_allow = 0.5 σ_allow (Tresca; von Mises would give 0.577)
AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def _fmt(value: float, digits: int = 3) -> str:
    if value == 0:
        return "0"
    magnitude = math.floor(math.log10(abs(value)))
    decimals = max(0, digits - 1 - magnitude)
    return f"{value:.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:.0f}"


# --- cross-sections -------------------------------------------------------------------


@dataclass(frozen=True)
class Rect:
    """Solid rectangle. `h` is the depth in the bending plane (along the load)."""

    b: float
    h: float

    @property
    def area(self) -> float:
        return self.b * self.h

    @property
    def inertia(self) -> float:
        return self.b * self.h**3 / 12

    @property
    def extreme_fibre(self) -> float:
        return self.h / 2

    def describe(self) -> str:
        return f"rectangle b × h = {_fmt(self.b)} × {_fmt(self.h)} mm (h along the load)"


@dataclass(frozen=True)
class Round:
    """Solid round bar of diameter `d`."""

    d: float

    @property
    def area(self) -> float:
        return math.pi * self.d**2 / 4

    @property
    def inertia(self) -> float:
        return math.pi * self.d**4 / 64

    @property
    def extreme_fibre(self) -> float:
        return self.d / 2

    def describe(self) -> str:
        return f"round bar Ø{_fmt(self.d)} mm"


@dataclass(frozen=True)
class Tube:
    """Round tube, outer diameter `D`, inner diameter `d`."""

    D: float  # noqa: N815 - engineering notation
    d: float

    def __post_init__(self) -> None:
        if not 0 <= self.d < self.D:
            raise ValueError(f"tube needs 0 <= d < D (got D={self.D}, d={self.d})")

    @property
    def area(self) -> float:
        return math.pi * (self.D**2 - self.d**2) / 4

    @property
    def inertia(self) -> float:
        return math.pi * (self.D**4 - self.d**4) / 64

    @property
    def extreme_fibre(self) -> float:
        return self.D / 2

    def describe(self) -> str:
        return f"tube Ø{_fmt(self.D)} × Ø{_fmt(self.d)} mm"


@dataclass(frozen=True)
class RectTube:
    """Rectangular hollow section b × h with wall `t` (h along the load)."""

    b: float
    h: float
    t: float

    def __post_init__(self) -> None:
        if not 0 < 2 * self.t < min(self.b, self.h):
            raise ValueError(f"wall t={self.t} does not fit {self.b} × {self.h}")

    @property
    def area(self) -> float:
        return self.b * self.h - (self.b - 2 * self.t) * (self.h - 2 * self.t)

    @property
    def inertia(self) -> float:
        return (self.b * self.h**3 - (self.b - 2 * self.t) * (self.h - 2 * self.t) ** 3) / 12

    @property
    def extreme_fibre(self) -> float:
        return self.h / 2

    def describe(self) -> str:
        return (
            f"rectangular tube b × h = {_fmt(self.b)} × {_fmt(self.h)} mm, wall {_fmt(self.t)} mm"
        )


Section = Rect | Round | Tube | RectTube


def section_modulus(section: Section) -> float:
    """W = I / c in mm³."""
    return section.inertia / section.extreme_fibre


# --- formulas ---------------------------------------------------------------------------

BeamLoad = Literal["point", "uniform"]


def cantilever(
    force: float, length: float, section: Section, E: float | None = None, load: BeamLoad = "point"
) -> dict[str, float]:
    """Cantilever fixed at one end. `point`: F at the free end; `uniform`: F spread over L.

    Root moment M = F·L (point) or F·L/2 (uniform); σ = M / W.
    Tip deflection δ = F·L³/(3·E·I) (point) or F·L³/(8·E·I) (uniform).
    """
    moment = force * length * (1.0 if load == "point" else 0.5)
    out = {
        "moment_Nmm": moment,
        "inertia_mm4": section.inertia,
        "section_modulus_mm3": section_modulus(section),
        "stress_MPa": moment / section_modulus(section),
    }
    if E:
        k = 3.0 if load == "point" else 8.0
        out["deflection_mm"] = force * length**3 / (k * E * section.inertia)
    return out


def simply_supported(
    force: float, length: float, section: Section, E: float | None = None, load: BeamLoad = "point"
) -> dict[str, float]:
    """Beam on two supports, span L. `point`: F at mid-span; `uniform`: F spread over L.

    Max moment M = F·L/4 (point) or F·L/8 (uniform); σ = M / W.
    Mid-span deflection δ = F·L³/(48·E·I) (point) or 5·F·L³/(384·E·I) (uniform).
    """
    moment = force * length / (4.0 if load == "point" else 8.0)
    out = {
        "moment_Nmm": moment,
        "inertia_mm4": section.inertia,
        "section_modulus_mm3": section_modulus(section),
        "stress_MPa": moment / section_modulus(section),
    }
    if E:
        factor = 1 / 48 if load == "point" else 5 / 384
        out["deflection_mm"] = factor * force * length**3 / (E * section.inertia)
    return out


def axial(force: float, area: float) -> dict[str, float]:
    """Axial tension: σ = F / A."""
    return {"area_mm2": area, "stress_MPa": force / area}


def bearing(force: float, diameter: float, thickness: float) -> dict[str, float]:
    """Bearing pressure of a pin or screw in a hole: p = F / (d·t) (projected area)."""
    area = diameter * thickness
    return {"area_mm2": area, "stress_MPa": force / area}


def shear_cylinder(force: float, diameter: float, length: float) -> dict[str, float]:
    """Shear on a cylindrical surface: τ = F / (π·d·L).

    Pull-out of a heat-set insert (d = insert outer diameter, L = insert length), pull-
    through of a screw head (d = head diameter, L = material thickness under the head).
    """
    area = math.pi * diameter * length
    return {"area_mm2": area, "stress_MPa": force / area}


# --- load cases -----------------------------------------------------------------------------

Kind = Literal["bending", "tension", "bearing", "shear"]


def _axis(value: str | Sequence[float]) -> tuple[float, float, float]:
    if isinstance(value, str):
        key = value.upper().lstrip("+-")
        if key not in AXES:
            raise ValueError(f"stress_axis {value!r}: use 'X', 'Y', 'Z' or a vector")
        return AXES[key]
    vec = np.asarray(value, dtype=float)
    norm = float(np.linalg.norm(vec))
    if vec.shape != (3,) or norm == 0:
        raise ValueError(f"stress_axis {value!r} is not a 3D direction")
    return tuple(float(v) for v in vec / norm)  # type: ignore[return-value]


@dataclass
class LoadCase:
    """One strength calculation, independent of material and print orientation.

    `evaluate(F, E)` returns the results; `stress_MPa` is the governing stress.
    """

    name: str
    part: str
    kind: Kind
    title: str
    formula: str
    inputs: dict[str, Any]
    stress_axis: tuple[float, float, float]
    evaluate: Callable[[float, float], dict[str, float]] = field(repr=False)
    requirement: str | None = None
    force_N: float | None = None
    force_factor: float = 1.0
    force_note: str = ""
    assumptions: list[str] = field(default_factory=list)


def _case(
    name: str,
    part: str,
    kind: Kind,
    title: str,
    formula: str,
    inputs: dict[str, Any],
    stress_axis,
    evaluate,
    requirement: str | None,
    force_N: float | None,
    force_factor: float,
    force_note: str,
    assumptions: Sequence[str],
    defaults: Sequence[str],
) -> LoadCase:
    if force_N is None and requirement is None:
        raise ValueError(f"{name}: give force_N or a load requirement id")
    if force_factor <= 0:
        raise ValueError(f"{name}: force_factor must be positive")
    return LoadCase(
        name=name,
        part=part,
        kind=kind,
        title=title,
        formula=formula,
        inputs=inputs,
        stress_axis=_axis(stress_axis),
        evaluate=evaluate,
        requirement=requirement,
        force_N=force_N,
        force_factor=force_factor,
        force_note=force_note,
        assumptions=[*defaults, *assumptions],
    )


_SOLID = "the section prints solid (enough walls); sparse infill is covered by the derating"


def cantilever_bending(
    name: str,
    part: str,
    *,
    length: float,
    section: Section,
    stress_axis,
    requirement: str | None = None,
    force_N: float | None = None,
    force_factor: float = 1.0,
    force_note: str = "",
    load: BeamLoad = "point",
    title: str = "",
    assumptions: Sequence[str] = (),
    deflection: bool = True,
) -> LoadCase:
    """Bending of a cantilever arm, evaluated at its fixed end.

    `length` is the lever from the load to the section checked. `stress_axis` is the
    direction of the bending stress, i.e. the beam's long axis (design coordinates).
    """
    # deflection=False when `length` is a lever arm rather than the length of a beam.
    formula = (
        "M = F·L, σ = M / W, W = I / c, δ = F·L³ / (3·E·I)"
        if load == "point"
        else "M = F·L / 2, σ = M / W, W = I / c, δ = F·L³ / (8·E·I)"
    )
    if not deflection:
        formula = formula.rsplit(", δ", 1)[0]
    return _case(
        name,
        part,
        "bending",
        title or f"Cantilever bending ({'end load' if load == 'point' else 'uniform load'})",
        formula,
        {"L_mm": length, "section": section.describe()},
        stress_axis,
        lambda F, E: cantilever(F, length, section, E if deflection else None, load),
        requirement,
        force_N,
        force_factor,
        force_note,
        assumptions,
        ["linear elastic, small deflection", _SOLID],
    )


def beam_bending(
    name: str,
    part: str,
    *,
    span: float,
    section: Section,
    stress_axis,
    requirement: str | None = None,
    force_N: float | None = None,
    force_factor: float = 1.0,
    force_note: str = "",
    load: BeamLoad = "point",
    title: str = "",
    assumptions: Sequence[str] = (),
    deflection: bool = True,
) -> LoadCase:
    """Bending of a beam on two simple supports, evaluated at mid-span."""
    # deflection=False when `length` is a lever arm rather than the length of a beam.
    formula = (
        "M = F·L / 4, σ = M / W, W = I / c, δ = F·L³ / (48·E·I)"
        if load == "point"
        else "M = F·L / 8, σ = M / W, W = I / c, δ = 5·F·L³ / (384·E·I)"
    )
    if not deflection:
        formula = formula.rsplit(", δ", 1)[0]
    return _case(
        name,
        part,
        "bending",
        title or f"Simply supported beam ({'centre load' if load == 'point' else 'uniform load'})",
        formula,
        {"L_mm": span, "section": section.describe()},
        stress_axis,
        lambda F, E: simply_supported(F, span, section, E if deflection else None, load),
        requirement,
        force_N,
        force_factor,
        force_note,
        assumptions,
        ["linear elastic, small deflection", "supports free to rotate", _SOLID],
    )


def tension(
    name: str,
    part: str,
    *,
    area: float,
    stress_axis,
    requirement: str | None = None,
    force_N: float | None = None,
    force_factor: float = 1.0,
    force_note: str = "",
    title: str = "",
    assumptions: Sequence[str] = (),
) -> LoadCase:
    """Axial tension in a member of cross-section `area` (mm²)."""
    return _case(
        name,
        part,
        "tension",
        title or "Axial tension",
        "σ = F / A",
        {"A_mm2": area},
        stress_axis,
        lambda F, E: axial(F, area),
        requirement,
        force_N,
        force_factor,
        force_note,
        assumptions,
        ["uniform stress over the section", _SOLID],
    )


def bearing_pressure(
    name: str,
    part: str,
    *,
    diameter: float,
    thickness: float,
    stress_axis,
    requirement: str | None = None,
    force_N: float | None = None,
    force_factor: float = 1.0,
    force_note: str = "",
    title: str = "",
    assumptions: Sequence[str] = (),
) -> LoadCase:
    """Bearing pressure of a pin or screw on the wall of its hole. `stress_axis` is the
    direction of the force."""
    return _case(
        name,
        part,
        "bearing",
        title or "Bearing pressure in a hole",
        "p = F / (d·t)",
        {"d_mm": diameter, "t_mm": thickness},
        stress_axis,
        lambda F, E: bearing(F, diameter, thickness),
        requirement,
        force_N,
        force_factor,
        force_note,
        assumptions,
        [
            "pressure spread evenly over the projected area d·t",
            "allowable taken as the tensile allowable (compressive strength is higher)",
        ],
    )


def pullout(
    name: str,
    part: str,
    *,
    diameter: float,
    length: float,
    stress_axis,
    what: Literal["insert", "screw head"] = "insert",
    requirement: str | None = None,
    force_N: float | None = None,
    force_factor: float = 1.0,
    force_note: str = "",
    title: str = "",
    assumptions: Sequence[str] = (),
) -> LoadCase:
    """Shear-out of a cylinder of plastic: a heat-set insert pulled out (`diameter` =
    insert outer diameter, `length` = insert length) or a screw head pulled through
    (`diameter` = head diameter, `length` = material under the head). `stress_axis` is
    the pull direction (the screw or insert axis)."""
    default = (
        "plastic shears on a cylinder of the insert's outer diameter over its full length"
        if what == "insert"
        else "plastic under the head shears on a cylinder of the head diameter"
    )
    return _case(
        name,
        part,
        "shear",
        title or ("Insert pull-out" if what == "insert" else "Screw head pull-through"),
        "τ = F / (π·d·L)",
        {"d_mm": diameter, "L_mm": length},
        stress_axis,
        lambda F, E: shear_cylinder(F, diameter, length),
        requirement,
        force_N,
        force_factor,
        force_note,
        assumptions,
        [default, f"τ_allow = {SHEAR_FACTOR:g} × σ_allow (Tresca)", "rule of thumb, no test data"],
    )


# --- resolution: material, orientation, utilization ------------------------------------------


def layer_factor(material, cos_z: float) -> tuple[float, float, str]:
    """(factor, f_Z, note) for a stress direction at `cos_z` to the print Z axis."""
    f_cfg = material.cross_layer_factor.value
    xy = material.tensile_strength_xy_mpa.value
    z = material.tensile_strength_z_mpa.value if material.tensile_strength_z_mpa else None
    f_z, why = f_cfg, f"cross_layer_factor {f_cfg:g}"
    if z is not None and z / xy < f_cfg:
        f_z, why = z / xy, f"TDS Z/X-Y {z:g}/{xy:g}"
    elif z is not None:
        why += f" (TDS Z/X-Y would allow {z / xy:.2f})"
    factor = 1.0 - (1.0 - f_z) * cos_z**2
    return factor, f_z, why


def rotation_matrix(rotation_deg: Sequence[float] | None) -> np.ndarray:
    """3×3 matrix of a print orientation (build123d `Rotation(rx, ry, rz)`)."""
    if rotation_deg is None:
        return np.eye(3)
    from cadlib import mesh as meshlib
    from cadlib import orientation as orientlib

    return meshlib.location_matrix(orientlib.rotation_location(tuple(rotation_deg)))[:3, :3]


@dataclass
class Evaluated:
    """A load case with its force and stress resolved (orientation not yet applied)."""

    case: LoadCase
    force_N: float | None
    force_text: str
    safety_factor: float
    results: dict[str, float]
    error: str | None = None

    @property
    def stress(self) -> float:
        return self.results.get("stress_MPa", math.nan)

    def utilization(self, material, rotation: np.ndarray) -> tuple[float, float]:
        """(utilization, |cos| of the stress direction to print Z) for an orientation."""
        if self.error:
            return math.inf, 0.0
        axis = rotation @ np.asarray(self.case.stress_axis)
        cos_z = min(1.0, abs(float(axis[2])))
        factor, _, _ = layer_factor(material, cos_z)
        allow = material.tensile_strength_xy_mpa.value * material.derating_factor.value * factor
        if self.case.kind == "shear":
            allow *= SHEAR_FACTOR
        return self.stress / allow, cos_z

    @property
    def limit(self) -> float:
        return 1.0 / self.safety_factor


def evaluate(cases: Sequence[LoadCase], requirements: dict[str, Any], material) -> list[Evaluated]:
    """Resolve forces (from `load` requirements) and stresses. `requirements` maps a
    requirement id to its LoadCheck (or None when it has no load check)."""
    out = []
    E = material.youngs_modulus_xy_mpa.value
    for case in cases:
        check = requirements.get(case.requirement) if case.requirement else None
        sf = check.safety_factor if check is not None else DEFAULT_SAFETY_FACTOR
        base = case.force_N
        source = "given"
        if base is None:
            if check is None:
                out.append(
                    Evaluated(
                        case,
                        None,
                        "",
                        sf,
                        {},
                        f"requirement {case.requirement} has no load check (force_N)",
                    )
                )
                continue
            base, source = check.force_N, f"{case.requirement}"
        force = base * case.force_factor
        if case.force_factor != 1.0:
            text = f"F = {_fmt(base)} N ({source}) × {_fmt(case.force_factor, 4)}"
            if case.force_note:
                text += f" ({case.force_note})"
            text += f" = {_fmt(force)} N"
        else:
            text = f"F = {_fmt(force)} N ({source})"
        try:
            results = case.evaluate(force, E)
        except Exception as exc:  # noqa: BLE001 - user geometry, e.g. zero section
            out.append(Evaluated(case, force, text, sf, {}, f"{type(exc).__name__}: {exc}"))
            continue
        out.append(Evaluated(case, force, text, sf, results))
    return out


def resolve(ev: Evaluated, material, rotation_deg: Sequence[float] | None) -> dict[str, Any]:
    """Report record for one load case in the chosen print orientation."""
    case = ev.case
    record: dict[str, Any] = {
        "name": case.name,
        "title": case.title,
        "part": case.part,
        "requirement": case.requirement,
        "kind": case.kind,
        "formula": case.formula,
        "inputs": {**case.inputs, "F_N": ev.force_N, "force": ev.force_text},
        "assumptions": case.assumptions,
        "stress_axis_design": [round(v, 4) for v in case.stress_axis],
        "safety_factor": ev.safety_factor,
        "limit": round(ev.limit, 4),
    }
    if ev.error:
        record.update(status="error", error=ev.error, utilization=None)
        return record
    rot = rotation_matrix(rotation_deg)
    util, cos_z = ev.utilization(material, rot)
    factor, f_z, why = layer_factor(material, cos_z)
    xy = material.tensile_strength_xy_mpa
    derate = material.derating_factor.value
    allow = xy.value * derate * factor * (SHEAR_FACTOR if case.kind == "shear" else 1.0)
    if cos_z < 0.01:
        layers = "in the layer plane"
    elif cos_z > 0.99:
        layers = "across the layers"
    else:
        layers = f"at {math.degrees(math.acos(cos_z)):.0f}° to print Z"
    E = material.youngs_modulus_xy_mpa.value
    record["inputs"]["E_MPa"] = E
    record["results"] = {k: round(v, 4) for k, v in ev.results.items()}
    record["stress_axis_print"] = [round(float(v), 4) for v in rot @ np.asarray(case.stress_axis)]
    record["allowable"] = {
        "tds_MPa": xy.value,
        "source": xy.source,
        "derating": derate,
        "layer_factor": round(factor, 4),
        "layer_note": f"stress {layers}"
        + (f"; f_Z = {f_z:.2f} from {why}" if cos_z >= 0.01 else ""),
        "across_layers_cos": round(cos_z, 4),
        "shear_factor": SHEAR_FACTOR if case.kind == "shear" else None,
        "value_MPa": round(allow, 4),
    }
    record["utilization"] = round(util, 4)
    record["status"] = "pass" if util <= ev.limit + 1e-9 else "fail"
    return record
