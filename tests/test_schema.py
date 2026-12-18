"""project.yaml schema (spec §8.2)."""

from __future__ import annotations

import datetime as dt

import pytest
from pydantic import ValidationError

from cadlib.schema import ProjectFile, RequestMeta, check_slug

BASE = {"name": "Shelf bracket", "slug": "shelf-bracket", "created": "2026-12-18"}


def make(**extra) -> ProjectFile:
    return ProjectFile.model_validate({**BASE, **extra})


def test_minimal_defaults():
    pf = make()
    assert pf.schema_version == 1
    assert pf.status == "draft"
    assert pf.print.printer == "auto" and pf.print.material == "PLA" and pf.print.nozzle_mm == 0.4
    assert pf.requirements == [] and pf.params == {}
    assert pf.created == dt.date(2026, 12, 18)


def test_spec_example_validates():
    pf = make(
        purpose="Bracket that holds a 16 mm shelf board on a wall, two screws.",
        print={
            "printer": "auto",
            "material": "PETG",
            "nozzle_mm": 0.4,
            "orientation": {"bracket": "auto"},
        },
        requirements=[
            {
                "id": "R1",
                "text": "Shelf board 16 mm thick must slide in with light friction",
                "kind": "fit",
                "added": "2026-12-18",
                "source": "user",
                "check": {
                    "type": "clearance",
                    "value": "param:slot_width",
                    "target_mm": 16.0,
                    "clearance_mm": 0.2,
                },
                "status": "open",
                "evidence": "",
            },
            {
                "id": "R2",
                "text": "Must hold at least 20 N at the shelf tip",
                "kind": "load",
                "check": {"type": "load", "force_N": 20, "safety_factor": 2.0},
                "status": "open",
            },
        ],
        params={"wall_thickness": 4.0},
    )
    assert pf.requirements[0].check.type == "clearance"
    assert pf.requirements[1].check.force_N == 20


@pytest.mark.parametrize("slug", ["a", "shelf-bracket", "box2", "m3-insert-test"])
def test_good_slugs(slug):
    check_slug(slug)


@pytest.mark.parametrize(
    "slug", ["", "Shelf", "shelf_bracket", "-a", "a-", "a--b", "a b", "x" * 65, "../x"]
)
def test_bad_slugs(slug):
    with pytest.raises(ValueError):
        check_slug(slug)


def test_bad_slug_in_file():
    with pytest.raises(ValidationError):
        make(slug="Bad Slug")


def test_unknown_keys_are_rejected():
    with pytest.raises(ValidationError):
        make(colour="red")
    with pytest.raises(ValidationError):
        make(print={"printer": "auto", "speed": 3})


def test_duplicate_requirement_ids():
    with pytest.raises(ValidationError, match="duplicate"):
        make(requirements=[{"id": "R1", "text": "a"}, {"id": "R1", "text": "b"}])


def test_requirement_id_format():
    with pytest.raises(ValidationError):
        make(requirements=[{"id": "req1", "text": "a"}])


@pytest.mark.parametrize(
    "spec", ["auto", "as-modeled", "face:-Z", "face:+X", "rot:[90,0,0]", "rot:[0, -45.5, 10]"]
)
def test_good_orientations(spec):
    assert make(print={"orientation": {"p": spec}}).print.orientation["p"] == spec


@pytest.mark.parametrize("spec", ["down", "face:Z", "face:-W", "rot:[90,0]", "rot:90,0,0"])
def test_bad_orientations(spec):
    with pytest.raises(ValidationError):
        make(print={"orientation": {"p": spec}})


def test_check_discriminator_and_value_refs():
    with pytest.raises(ValidationError):
        make(requirements=[{"id": "R1", "text": "a", "check": {"type": "magic"}}])
    with pytest.raises(ValidationError):
        make(
            requirements=[
                {"id": "R1", "text": "a", "check": {"type": "dimension", "value": "slot_width"}}
            ]
        )
    pf = make(
        requirements=[
            {"id": "R1", "text": "a", "check": {"type": "dimension", "value": "measure:gap"}}
        ]
    )
    assert pf.requirements[0].check.value == "measure:gap"


def test_archived_requirements_are_inactive():
    pf = make(
        requirements=[{"id": "R1", "text": "a", "status": "archived"}, {"id": "R2", "text": "b"}]
    )
    assert [r.id for r in pf.active_requirements()] == ["R2"]


def test_request_meta():
    meta = RequestMeta.model_validate(
        {"status": "pending", "source": "web", "summary": "Add a cable slot"}
    )
    assert meta.status == "pending"
    with pytest.raises(ValidationError):
        RequestMeta.model_validate({"status": "later"})
