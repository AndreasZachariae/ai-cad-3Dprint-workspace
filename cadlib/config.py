"""Repository paths and the owner-editable config files (spec §14).

`config/printers.yaml`, `config/materials.yaml` and `config/print_rules.yaml` are
validated with pydantic on load. Every material value carries a `source:` (spec §14.2).

`model.py` scripts may read the rules directly:

    from cadlib.config import print_rules
    wall = max(p.wall, print_rules().min_wall_mm)
"""

from __future__ import annotations

import functools
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
EXAMPLES_DIR = ROOT / "examples"


def projects_dir() -> Path:
    """`projects/`, or `$CAD_PROJECTS_DIR` (used by tests)."""
    return Path(os.environ.get("CAD_PROJECTS_DIR", ROOT / "projects"))


def inbox_dir() -> Path:
    """`inbox/`, or `$CAD_INBOX_DIR` (used by tests)."""
    return Path(os.environ.get("CAD_INBOX_DIR", ROOT / "inbox"))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- printers.yaml ----------------------------------------------------------------


class Printer(_Strict):
    id: str = ""  # filled from the mapping key
    name: str
    volume_mm: tuple[float, float, float]  # W x D x H
    enclosed: bool
    bed_max_c: float | None = None
    materials: list[str]
    source: str


class PrintersConfig(_Strict):
    printers: dict[str, Printer]
    selection_order: list[str]  # `printer: auto` tries these in order (smallest first)
    default: str
    margin_mm: float = Field(ge=0)  # free margin per side in X and Y
    nozzle_mm: float = Field(gt=0)

    @model_validator(mode="after")
    def _check(self) -> PrintersConfig:
        for key, printer in self.printers.items():
            object.__setattr__(printer, "id", key)
        unknown = [p for p in [*self.selection_order, self.default] if p not in self.printers]
        if unknown:
            raise ValueError(f"unknown printer ids: {unknown}")
        return self

    def ordered(self) -> list[Printer]:
        return [self.printers[key] for key in self.selection_order]


# --- materials.yaml ---------------------------------------------------------------


class Sourced(_Strict):
    """A number with its provenance. Never invent values (spec §14.2)."""

    value: float
    source: str
    note: str = ""


class Material(_Strict):
    id: str = ""
    name: str  # the reference filament the values come from
    density_g_cm3: Sourced
    tensile_strength_xy_mpa: Sourced
    youngs_modulus_xy_mpa: Sourced
    tensile_strength_z_mpa: Sourced | None = None
    flexural_strength_mpa: Sourced | None = None
    flexural_modulus_mpa: Sourced | None = None
    heat_deflection_c: Sourced | None = None
    derating_factor: Sourced  # allowable = TDS strength x derating
    cross_layer_factor: Sourced  # further factor for stress across layers (Z)
    max_overhang_deg: Sourced
    structural_walls: int = Field(ge=1)
    structural_infill_percent: int = Field(ge=0, le=100)
    enclosure_required: bool
    tds_url: str


class MaterialsConfig(_Strict):
    materials: dict[str, Material]
    default: str

    @model_validator(mode="after")
    def _check(self) -> MaterialsConfig:
        for key, material in self.materials.items():
            object.__setattr__(material, "id", key)
        if self.default not in self.materials:
            raise ValueError(f"default material {self.default!r} is not defined")
        return self


# --- print_rules.yaml -------------------------------------------------------------


class Fits(_Strict):
    press: float
    sliding: float
    loose: float


class ExportRules(_Strict):
    stl_tolerance_mm: float = Field(gt=0)
    stl_angular_tolerance_deg: float = Field(gt=0)


class AnalysisRules(_Strict):
    mesh_tolerance_mm: float = Field(gt=0)
    mesh_angular_tolerance_deg: float = Field(gt=0)
    wall_samples: int = Field(ge=50)
    bed_tolerance_mm: float = Field(gt=0)


class InsertRules(_Strict):
    brand: Literal["ruthex", "CNCKitchen"]
    length: Literal["standard", "short"]
    extra_depth_mm: float = Field(ge=0)


class DrawingRules(_Strict):
    projection: Literal["first-angle", "third-angle"] = "first-angle"
    font_size_mm: float = Field(default=3.0, ge=1.8, le=7.0)
    drawn_by: str = "cadlib"


class PrintRules(_Strict):
    min_wall_mm: float = Field(gt=0)
    min_feature_mm: float = Field(gt=0)
    max_overhang_deg: float = Field(gt=0, lt=90)
    # info: printing with support is fine, overhangs are reported only (D-056);
    # warning: every overhang must be fixed or explained.
    overhang_severity: Literal["info", "warning"] = "info"
    max_bridge_mm: float = Field(gt=0)
    clearance_mm: Fits
    hole_compensation_mm: float = Field(ge=0)
    first_layer_chamfer_mm: float = Field(ge=0)
    export: ExportRules
    analysis: AnalysisRules
    inserts: InsertRules
    drawing: DrawingRules = DrawingRules()


# --- loading ------------------------------------------------------------------------


def _load_yaml(path: Path) -> dict:
    from ruamel.yaml import YAML

    with path.open(encoding="utf-8") as fh:
        data = YAML(typ="safe").load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    return data


@functools.cache
def printers() -> PrintersConfig:
    return PrintersConfig.model_validate(_load_yaml(CONFIG_DIR / "printers.yaml"))


@functools.cache
def materials() -> MaterialsConfig:
    return MaterialsConfig.model_validate(_load_yaml(CONFIG_DIR / "materials.yaml"))


@functools.cache
def print_rules() -> PrintRules:
    return PrintRules.model_validate(_load_yaml(CONFIG_DIR / "print_rules.yaml"))
