"""cadlib.params: Param declarations, override merge, schema export (spec §8.3)."""

from __future__ import annotations

import dataclasses

import pytest

from cadlib.params import (
    Param,
    ParamError,
    find_params_class,
    params_dataclass,
    parse_cli_overrides,
    resolve,
    schema,
    values,
)


@params_dataclass
class Params:
    wall: float = Param(4.0, min=2.0, max=8.0, step=0.2, unit="mm", doc="Wall thickness")
    holes: int = Param(4, min=1, max=12)
    rounded: bool = Param(True)
    screw: str = Param("M4", choices=["M3", "M4"])
    plain: float = 1.5


def test_defaults_and_frozen():
    p = Params()
    assert (p.wall, p.holes, p.rounded, p.screw, p.plain) == (4.0, 4, True, "M4", 1.5)
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.wall = 3.0  # type: ignore[misc]


def test_resolve_order_and_coercion():
    p, warnings = resolve(
        Params, {"wall": 3, "holes": 6.0}, {"wall": "5.5", "rounded": "false", "screw": "M3"}
    )
    assert p.wall == 5.5 and isinstance(p.wall, float)
    assert p.holes == 6 and isinstance(p.holes, int)
    assert p.rounded is False and p.screw == "M3"
    assert warnings == []


def test_unknown_override_is_a_warning():
    p, warnings = resolve(Params, {"wal": 3})
    assert p.wall == 4.0
    assert warnings == ["unknown parameter 'wal' ignored"]


@pytest.mark.parametrize(
    "override, message",
    [
        ({"wall": 1.0}, "below the minimum"),
        ({"wall": 9}, "above the maximum"),
        ({"wall": "thick"}, "expected a number"),
        ({"holes": 2.5}, "expected an integer"),
        ({"holes": True}, "expected an integer"),
        ({"rounded": "maybe"}, "true/false"),
        ({"screw": "M5"}, "not one of"),
    ],
)
def test_invalid_overrides(override, message):
    with pytest.raises(ParamError, match=message):
        resolve(Params, override)


def test_declaration_errors():
    with pytest.raises(ParamError, match="needs a default"):

        @params_dataclass
        class NoDefault:
            x: float

    with pytest.raises(ParamError, match="below the minimum"):

        @params_dataclass
        class BadDefault:
            x: float = Param(1.0, min=2.0)

    with pytest.raises(ParamError, match="not supported"):

        @params_dataclass
        class BadType:
            x: complex = Param(1j)


def test_schema_export():
    p, _ = resolve(Params, {"wall": 6})
    entries = {e["name"]: e for e in schema(Params, p)}
    assert list(entries) == ["wall", "holes", "rounded", "screw", "plain"]
    wall = entries["wall"]
    assert wall == {
        "name": "wall",
        "type": "float",
        "default": 4.0,
        "value": 6.0,
        "min": 2.0,
        "max": 8.0,
        "step": 0.2,
        "unit": "mm",
        "doc": "Wall thickness",
        "choices": None,
    }
    assert entries["screw"]["choices"] == ["M3", "M4"]
    assert entries["plain"]["min"] is None and entries["plain"]["value"] == 1.5
    assert values(p)["wall"] == 6.0


def test_find_params_class():
    assert find_params_class({"Params": Params}) is Params
    assert find_params_class({"Other": Params, "x": 1}) is Params
    assert find_params_class({"x": 1}) is None


def test_cli_overrides():
    assert parse_cli_overrides(["wall=3", " label = a=b "]) == {"wall": "3", "label": "a=b"}
    with pytest.raises(ParamError):
        parse_cli_overrides(["wall"])
