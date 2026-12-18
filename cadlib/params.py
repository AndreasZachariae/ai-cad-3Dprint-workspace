"""Named model parameters (spec §8.3).

    @params_dataclass
    class Params:
        wall_thickness: float = Param(4.0, min=2.0, max=8.0, step=0.2, unit="mm",
                                      doc="Wall thickness of the bracket arms")

`schema()` exports the parameters for `output/params.json` (web UI sliders), and
`resolve()` merges overrides (project.yaml `params:`, then `--param k=v`) onto the
defaults with type coercion and range checks.
"""

from __future__ import annotations

import dataclasses
from typing import Any

_META_KEY = "cad_param"
_MARKER = "__cad_params__"
SUPPORTED_TYPES = (bool, int, float, str)


class ParamError(ValueError):
    """An invalid parameter definition or override."""


@dataclasses.dataclass(frozen=True)
class ParamSpec:
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str = ""
    doc: str = ""
    choices: tuple[Any, ...] | None = None


def Param(  # noqa: N802 - reads like a type in model.py, as in the spec
    default: Any,
    *,
    min: float | None = None,  # noqa: A002 - spec names
    max: float | None = None,  # noqa: A002
    step: float | None = None,
    unit: str = "",
    doc: str = "",
    choices: list | tuple | None = None,
) -> Any:
    """Declare a parameter with its default value and UI metadata."""
    spec = ParamSpec(min, max, step, unit, doc, tuple(choices) if choices is not None else None)
    return dataclasses.field(default=default, metadata={_META_KEY: spec})


def params_dataclass(cls: type) -> type:
    """Make `cls` a frozen dataclass and validate its parameter declarations."""
    cls = dataclasses.dataclass(frozen=True)(cls)
    for field in dataclasses.fields(cls):
        typ = _field_type(cls, field)
        if field.default is dataclasses.MISSING:
            raise ParamError(f"{cls.__name__}.{field.name}: every parameter needs a default")
        spec = field.metadata.get(_META_KEY, ParamSpec())
        _check_value(field.name, _coerce(field.name, field.default, typ), typ, spec)
    setattr(cls, _MARKER, True)
    return cls


def is_params_class(obj: Any) -> bool:
    return isinstance(obj, type) and getattr(obj, _MARKER, False) is True


def find_params_class(namespace: dict[str, Any]) -> type | None:
    """`Params` from a model module's namespace, else the only @params_dataclass class."""
    if is_params_class(namespace.get("Params")):
        return namespace["Params"]
    found = [v for v in namespace.values() if is_params_class(v)]
    return found[0] if len(found) == 1 else None


def _field_type(cls: type, field: dataclasses.Field) -> type:
    typ = field.type
    if isinstance(typ, str):  # `from __future__ import annotations` in model.py
        typ = {"float": float, "int": int, "bool": bool, "str": str}.get(typ, typ)
    if typ not in SUPPORTED_TYPES:
        raise ParamError(
            f"{cls.__name__}.{field.name}: type {typ!r} is not supported (float, int, bool, str)"
        )
    return typ


def _spec(field: dataclasses.Field) -> ParamSpec:
    return field.metadata.get(_META_KEY, ParamSpec())


def _coerce(name: str, value: Any, typ: type) -> Any:
    if typ is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false", "yes", "no", "1", "0"):
            return value.lower() in ("true", "yes", "1")
        raise ParamError(f"{name}: expected true/false, got {value!r}")
    if typ is int:
        if isinstance(value, bool):
            raise ParamError(f"{name}: expected an integer, got {value!r}")
        if isinstance(value, int):
            return value
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ParamError(f"{name}: expected an integer, got {value!r}") from None
        if not number.is_integer():
            raise ParamError(f"{name}: expected an integer, got {value!r}")
        return int(number)
    if typ is float:
        if isinstance(value, bool):
            raise ParamError(f"{name}: expected a number, got {value!r}")
        try:
            return float(value)
        except (TypeError, ValueError):
            raise ParamError(f"{name}: expected a number, got {value!r}") from None
    return str(value)


def _check_value(name: str, value: Any, typ: type, spec: ParamSpec) -> None:
    if spec.choices is not None and value not in spec.choices:
        raise ParamError(f"{name}: {value!r} is not one of {list(spec.choices)}")
    if typ in (int, float):
        if spec.min is not None and value < spec.min:
            raise ParamError(f"{name}: {value} is below the minimum {spec.min}")
        if spec.max is not None and value > spec.max:
            raise ParamError(f"{name}: {value} is above the maximum {spec.max}")


def resolve(cls: type, *overrides: dict[str, Any]) -> tuple[Any, list[str]]:
    """Defaults ← each override dict in order. Returns (instance, warnings).

    Unknown keys are warnings (a stale override after a rename), not errors.
    Wrong types and out-of-range values raise ParamError.
    """
    fields = {f.name: f for f in dataclasses.fields(cls)}
    values: dict[str, Any] = {}
    warnings: list[str] = []
    for override in overrides:
        for name, raw in (override or {}).items():
            if name not in fields:
                warnings.append(f"unknown parameter {name!r} ignored")
                continue
            field = fields[name]
            typ = _field_type(cls, field)
            value = _coerce(name, raw, typ)
            _check_value(name, value, typ, _spec(field))
            values[name] = value
    return cls(**values), warnings


def schema(cls: type, instance: Any | None = None) -> list[dict[str, Any]]:
    """One entry per parameter for `output/params.json` (web UI sliders)."""
    out = []
    for field in dataclasses.fields(cls):
        spec = _spec(field)
        typ = _field_type(cls, field)
        out.append(
            {
                "name": field.name,
                "type": typ.__name__,
                "default": field.default,
                "value": getattr(instance, field.name) if instance is not None else field.default,
                "min": spec.min,
                "max": spec.max,
                "step": spec.step,
                "unit": spec.unit,
                "doc": spec.doc,
                "choices": list(spec.choices) if spec.choices is not None else None,
            }
        )
    return out


def values(instance: Any) -> dict[str, Any]:
    return dataclasses.asdict(instance)


def parse_cli_overrides(items: list[str]) -> dict[str, Any]:
    """`["wall=3", "label=abc"]` → `{"wall": "3", "label": "abc"}`.

    Values stay strings here; `resolve()` coerces them to each parameter's type.
    """
    result: dict[str, Any] = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name.strip():
            raise ParamError(f"--param expects name=value, got {item!r}")
        result[name.strip()] = value.strip()
    return result
