"""Pydantic models for `project.yaml`, requirement checks and change requests (spec §8.2).

Printer and material ids are plain strings here: they are validated against the
owner-editable config files (`cadlib.config`) when a project is built, so adding a
printer to `config/printers.yaml` needs no code change.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SLUG_MAX = 64
PART_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
REQ_ID_RE = re.compile(r"^R[0-9]+$")
ORIENTATION_RE = re.compile(
    r"^(auto|as-modeled|face:[+-][XYZ]|rot:\[\s*-?[0-9.]+\s*,\s*-?[0-9.]+\s*,\s*-?[0-9.]+\s*\])$"
)
# A value reference in a requirement check: a Params field or a named measurement
# from the optional `measures()` function in model.py.
VALUE_REF_RE = re.compile(r"^(param|measure):[A-Za-z_][A-Za-z0-9_]*$")

ProjectStatus = Literal["draft", "in-progress", "done", "archived"]
RequirementKind = Literal["dimension", "fit", "load", "feature", "constraint", "note"]
RequirementStatus = Literal["open", "met", "violated", "unverifiable", "archived"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _value_ref(value: str | None) -> str | None:
    if value is not None and not VALUE_REF_RE.match(value):
        raise ValueError("must be 'param:<name>' or 'measure:<name>'")
    return value


# --- requirement checks (spec §9.2) -------------------------------------------------


class BBoxCheck(_Model):
    """Overall size of a part (or of the assembly when `part` is omitted)."""

    type: Literal["bbox"]
    part: str | None = None
    max_mm: tuple[float | None, float | None, float | None] | None = None
    min_mm: tuple[float | None, float | None, float | None] | None = None
    tol_mm: float = 0.01


class DimensionCheck(_Model):
    """A named value against a target (± tol) and/or a range."""

    type: Literal["dimension"]
    value: str
    target_mm: float | None = None
    tol_mm: float = 0.05
    min_mm: float | None = None
    max_mm: float | None = None

    _ref = field_validator("value")(_value_ref)


class ClearanceCheck(_Model):
    """A fit gap. Either `value` (the receiving feature) against an external `target_mm`
    (e.g. a 16 mm board in a slot), or `hole` against `shaft`, both measured.
    `per_side` halves the difference (diametral → radial)."""

    type: Literal["clearance"]
    clearance_mm: float
    value: str | None = None
    target_mm: float | None = None
    hole: str | None = None
    shaft: str | None = None
    per_side: bool = False
    tol_mm: float = 0.05

    _refs = field_validator("value", "hole", "shaft")(_value_ref)


class HoleCheck(_Model):
    """Cylindrical holes of a diameter in a part, found by geometry query."""

    type: Literal["hole"]
    part: str
    diameter_mm: float
    count: int | None = None  # exact number of holes (distinct axes) expected
    tol_mm: float = 0.02
    min_arc_deg: float = 270.0  # less is a slot, a notch or a hole cut open at an edge


class RefClearanceCheck(_Model):
    """No collision with a reference file, and at least `min_mm` gap."""

    type: Literal["ref_clearance"]
    part: str
    ref: str  # file name in input/refs
    min_mm: float = 0.0


class LoadCheck(_Model):
    """Evaluated from `analysis()` strength results (M3)."""

    type: Literal["load"]
    force_N: float
    safety_factor: float = 2.0


RequirementCheck = Annotated[
    BBoxCheck | DimensionCheck | ClearanceCheck | HoleCheck | RefClearanceCheck | LoadCheck,
    Field(discriminator="type"),
]


class Requirement(_Model):
    id: str
    text: str
    kind: RequirementKind = "note"
    added: dt.date | None = None
    source: Literal["user", "claude"] = "user"
    check: RequirementCheck | None = None
    status: RequirementStatus = "open"
    evidence: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not REQ_ID_RE.match(value):
            raise ValueError("requirement ids look like R1, R2, ...")
        return value


# --- project.yaml -------------------------------------------------------------------


class PrintSettings(_Model):
    printer: str = "auto"  # auto | a printer id from config/printers.yaml
    material: str = "PLA"  # a material id from config/materials.yaml
    nozzle_mm: float = 0.4
    orientation: dict[str, str] = Field(default_factory=dict)  # per part
    allow_multiple_solids: list[str] = Field(default_factory=list)  # part names

    @field_validator("orientation")
    @classmethod
    def _orientation(cls, value: dict[str, str]) -> dict[str, str]:
        for part, spec in value.items():
            if not ORIENTATION_RE.match(str(spec)):
                raise ValueError(
                    f"{part}: {spec!r} is not auto | as-modeled | face:±X|Y|Z | rot:[rx,ry,rz]"
                )
        return value


ParamValue = bool | int | float | str


class ProjectFile(_Model):
    schema_version: Literal[1] = 1
    name: str
    slug: str
    created: dt.date
    status: ProjectStatus = "draft"
    purpose: str = ""
    print: PrintSettings = Field(default_factory=PrintSettings)
    requirements: list[Requirement] = Field(default_factory=list)
    params: dict[str, ParamValue] = Field(default_factory=dict)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        check_slug(value)
        return value

    @field_validator("requirements")
    @classmethod
    def _unique_ids(cls, value: list[Requirement]) -> list[Requirement]:
        ids = [r.id for r in value]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate requirement ids: {dupes}")
        return value

    def active_requirements(self) -> list[Requirement]:
        return [r for r in self.requirements if r.status != "archived"]


def check_slug(slug: str) -> None:
    if len(slug) > SLUG_MAX or not SLUG_RE.match(slug):
        raise ValueError(
            f"invalid slug {slug!r}: use kebab-case (a-z, 0-9, single hyphens), "
            f"at most {SLUG_MAX} characters"
        )


# --- requests/<ts>-<slug>.md front matter (cadlib.requests, M4) ---------------------


class RequestMeta(_Model):
    status: Literal["pending", "done"] = "pending"
    source: Literal["web", "chat"] = "chat"
    summary: str = ""
    created: dt.datetime | None = None
    iteration: int | None = None  # the changelog iteration that handled it
    result: str = ""  # what was changed, or why not
