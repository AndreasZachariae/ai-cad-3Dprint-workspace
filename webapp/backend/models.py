"""Request bodies of the API. Responses reuse `cadlib.schema` (ProjectFile, Requirement) or
plain dicts that mirror cadlib's own JSON (report.json, params.json, `cad list --json`)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cadlib.schema import ParamValue, ProjectStatus, RequirementKind, RequirementStatus


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PrintPatch(_Body):
    printer: str | None = None
    material: str | None = None
    nozzle_mm: float | None = Field(default=None, gt=0)
    orientation: dict[str, str | None] | None = None  # part → spec; null removes it


class ProjectPatch(_Body):
    name: str | None = None
    purpose: str | None = None
    status: ProjectStatus | None = None
    print: PrintPatch | None = None
    params: dict[str, ParamValue | None] | None = None  # null removes an override
    note: str = ""  # the owner's words for requirements.md and the request


class RequirementCreate(_Body):
    text: str = Field(min_length=1)
    kind: RequirementKind = "note"
    check: dict[str, Any] | None = None
    note: str = ""


class RequirementPatch(_Body):
    text: str | None = None
    kind: RequirementKind | None = None
    check: dict[str, Any] | None = None  # null removes the check (only if sent)
    status: RequirementStatus | None = None
    evidence: str | None = None
    confirm: bool = False  # a proposed (source: claude) requirement becomes source: user
    note: str = ""


class InitialRequirement(_Body):
    text: str = Field(min_length=1)
    kind: RequirementKind = "note"
    check: dict[str, Any] | None = None


class RunCreate(_Body):
    instruction: str = Field(default="", max_length=4000)
    max_turns: int | None = Field(default=None, ge=1, le=500)
    model: str | None = None  # a CLI alias from claude_runs.MODELS; None: the CLI default
    effort: str | None = None  # low | medium | high | xhigh | max; None: the CLI default


class RequestCreate(_Body):
    summary: str = Field(min_length=1, max_length=200)
    body: str = ""


class RunOptions(_Body):
    model: str | None = None
    effort: str | None = None


class AnswersCreate(_Body):
    """The owner's answers to one question set (D-061): per question id a number (measure),
    an option label or a list of them (choice), or text; plus optional remarks."""

    answers: dict[str, float | str | list[str] | None] = Field(default_factory=dict)
    comments: dict[str, str] = Field(default_factory=dict)
    comment: str = Field(default="", max_length=4000)
    run: RunOptions | None = None  # start Claude (/cad-apply) right after saving
