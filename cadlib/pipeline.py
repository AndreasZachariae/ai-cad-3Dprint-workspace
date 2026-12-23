"""The build pipeline (spec §9.1). Runs inside the worker subprocess (`cadlib.worker`).

Modes:
  build   execute model.py → validate → orientation/printer → export STEP/STL →
          scene → renders → checks → report.json + report.md
  check   parts from output/<part>.step (no build()) → checks → report.json + report.md
  render  parts from output/<part>.step → renders only

Errors never escape: every failure becomes `build.error` (stage, file, line, excerpt)
in report.json, so the CLI, Claude and the web UI can show it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.metadata
import importlib.util
import json
import linecache
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cadlib import checks as checklib
from cadlib import config, printability
from cadlib import mesh as meshlib
from cadlib import orientation as orientlib
from cadlib import params as paramlib
from cadlib import report as reportlib
from cadlib import strength as strengthlib
from cadlib.project import (
    GEOMETRY_REF_SUFFIXES,
    MESH_REF_SUFFIXES,
    Project,
    ProjectError,
    active_project,
)
from cadlib.schema import PART_NAME_RE, LoadCheck, ProjectFile

TOOLCHAIN_PACKAGES = ("cadlib", "build123d", "bd_warehouse", "ocp-tessellate", "pyvista")
ALL_VIEWS = ("iso", "front", "top", "right", "print", "assembly")


class StageError(Exception):
    """A failure with a structured error record for report.json."""

    def __init__(self, error: dict[str, Any]):
        super().__init__(error["message"])
        self.error = error


# --- error records ------------------------------------------------------------------


def _rel(path: Path | str | None) -> str | None:
    if path is None:
        return None
    path = Path(path)
    try:
        return str(path.resolve().relative_to(config.ROOT))
    except ValueError:
        return str(path)


def excerpt(path: Path, line: int | None, context: int = 2) -> str:
    if not line or not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    lo, hi = max(1, line - context), min(len(lines), line + context)
    return "\n".join(
        f"{'>' if n == line else ' '} {n:4d} | {lines[n - 1]}" for n in range(lo, hi + 1)
    )


def error_record(stage: str, exc: BaseException, model_path: Path | None = None) -> dict[str, Any]:
    """file/line point at model.py when the error passed through it, else at the raiser."""
    file: Path | None = None
    line: int | None = None
    if isinstance(exc, SyntaxError) and exc.filename:
        file, line = Path(exc.filename), exc.lineno
    else:
        frames = traceback.extract_tb(exc.__traceback__)
        in_model = [
            f for f in frames if model_path and Path(f.filename).resolve() == model_path.resolve()
        ]
        frame = in_model[-1] if in_model else (frames[-1] if frames else None)
        if frame is not None:
            file, line = Path(frame.filename), frame.lineno
    tb = "".join(traceback.format_exception(exc)).splitlines()
    return {
        "stage": stage,
        "type": type(exc).__name__,
        "message": str(exc) or type(exc).__name__,
        "file": _rel(file),
        "line": line,
        "excerpt": excerpt(file, line) if file else "",
        "traceback": "\n".join(tb[-40:]),
    }


def simple_error(
    stage: str, message: str, file: Path | None = None, line: int | None = None
) -> dict:
    return {
        "stage": stage,
        "type": "Error",
        "message": message,
        "file": _rel(file),
        "line": line,
        "excerpt": excerpt(file, line) if file else "",
        "traceback": "",
    }


# --- model loading ------------------------------------------------------------------


def load_model(project: Project):
    path = project.model_path
    if not path.is_file():
        raise StageError(simple_error("model", "model.py not found", path))
    linecache.checkcache(str(path))
    name = f"cad_model_{project.slug.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(project.dir))  # helpers next to model.py (e.g. analysis.py)
    try:
        spec.loader.exec_module(module)
    except BaseException as exc:  # noqa: BLE001 - user code: report everything
        raise StageError(error_record("model", exc, path)) from exc
    finally:
        sys.path.remove(str(project.dir))
    if not callable(getattr(module, "build", None)):
        raise StageError(simple_error("model", "model.py defines no build(p) function", path))
    return module


def resolve_params(module, pf: ProjectFile, overrides: dict[str, Any], model_path: Path):
    cls = paramlib.find_params_class(vars(module))
    if cls is None:
        raise StageError(
            simple_error("params", "model.py defines no @params_dataclass class Params", model_path)
        )
    try:
        instance, warnings = paramlib.resolve(cls, pf.params, overrides)
    except paramlib.ParamError as exc:
        raise StageError(simple_error("params", str(exc), model_path)) from exc
    return cls, instance, warnings


def _as_shape(name: str, value: Any, model_path: Path):
    from build123d import Builder, Shape

    if isinstance(value, Builder):
        value = getattr(value, "part", None) or getattr(value, "sketch", None) or value.line
    if not isinstance(value, Shape):
        raise StageError(
            simple_error(
                "build",
                f"build() returned {type(value).__name__} for part {name!r}, expected a Part",
                model_path,
            )
        )
    return value


def run_build(module, instance, project: Project) -> dict[str, Any]:
    path = project.model_path
    try:
        with active_project(project.dir):
            result = module.build(instance)
    except BaseException as exc:  # noqa: BLE001
        raise StageError(error_record("build", exc, path)) from exc
    if not isinstance(result, dict) or not result:
        raise StageError(
            simple_error("build", "build() must return a non-empty dict[str, Part]", path)
        )
    parts = {}
    for name, value in result.items():
        if not isinstance(name, str) or not PART_NAME_RE.match(name):
            raise StageError(
                simple_error(
                    "build", f"part name {name!r}: use lowercase letters, digits, '-' and '_'", path
                )
            )
        parts[name] = _as_shape(name, value, path)
    return parts


def load_parts_from_output(project: Project) -> dict[str, Any]:
    from build123d import import_step

    previous = read_json(project.report_json)
    names = [p["name"] for p in previous.get("parts", [])] if previous else []
    if not names:
        raise StageError(
            simple_error("outputs", "no parts in output/report.json; run `cad build` first")
        )
    parts = {}
    for name in names:
        path = project.output_dir / f"{name}.step"
        if not path.is_file():
            raise StageError(
                simple_error("outputs", f"{_rel(path)} missing; run `cad build` first")
            )
        shape = import_step(path)
        solids = shape.solids()
        parts[name] = solids[0] if len(solids) == 1 else shape
    return parts


def run_measures(module, instance, parts, project: Project) -> tuple[dict[str, float], str | None]:
    fn = getattr(module, "measures", None)
    if not callable(fn):
        return {}, None
    try:
        with active_project(project.dir):
            values = fn(instance, parts)
        return {str(k): float(v) for k, v in dict(values).items()}, None
    except BaseException as exc:  # noqa: BLE001
        rec = error_record("measures", exc, project.model_path)
        where = f" ({rec['file']}:{rec['line']})" if rec["line"] else ""
        return {}, f"{rec['type']}: {rec['message']}{where}"


def _optional_call(name: str, module, instance, parts, project: Project):
    """Call an optional model.py function; (result, error text or None)."""
    fn = getattr(module, name, None)
    if not callable(fn):
        return None, None
    try:
        with active_project(project.dir):
            return fn(instance, parts), None
    except BaseException as exc:  # noqa: BLE001
        rec = error_record(name, exc, project.model_path)
        where = f" ({rec['file']}:{rec['line']})" if rec["line"] else ""
        return None, f"{rec['type']}: {rec['message']}{where}"


def run_analysis(module, instance, parts, project: Project):
    """Load cases from `analysis(p, parts)`; (cases, warnings)."""
    result, error = _optional_call("analysis", module, instance, parts, project)
    if error:
        return [], [f"analysis() failed: {error}"]
    cases, warnings = [], []
    for item in list(result or []):
        if not isinstance(item, strengthlib.LoadCase):
            warnings.append(
                f"analysis() returned a {type(item).__name__}; use the cadlib.strength helpers"
            )
        elif item.part not in parts:
            warnings.append(f"analysis(): load case {item.name!r} names unknown part {item.part!r}")
        else:
            cases.append(item)
    names = [c.name for c in cases]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        warnings.append(f"analysis(): duplicate load case names {dupes}")
    return cases, warnings


def run_critical_dims(module, instance, parts, project: Project):
    """Drawing items from `critical_dims(p, parts)`, or hole callouts by default."""
    from cadlib import drawing as drawinglib

    if not callable(getattr(module, "critical_dims", None)):
        items = []
        for name, shape in parts.items():
            try:
                items += drawinglib.holes(name, shape)
            except Exception:  # noqa: BLE001 - optional callouts
                pass
        return items, []
    result, error = _optional_call("critical_dims", module, instance, parts, project)
    if error:
        return [], [f"critical_dims() failed: {error}"]
    items, warnings = [], []
    for item in list(result or []):
        if not isinstance(item, (drawinglib.Linear, drawinglib.Diameter)):
            warnings.append(
                f"critical_dims() returned a {type(item).__name__}; use cadlib.drawing.Linear "
                "or Diameter"
            )
        elif item.part not in parts:
            warnings.append(f"critical_dims(): unknown part {item.part!r}")
        else:
            if item.param is not None:
                value = getattr(instance, item.param, None)
                if item.param.startswith("_") or not hasattr(instance, item.param):
                    warnings.append(
                        f"critical_dims(): {item.name or item.part}: unknown parameter "
                        f"{item.param!r} (not a field of Params)"
                    )
                    item.param = None
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    item.param_value = float(value)
            items.append(item)
    return items, warnings


# --- helpers ------------------------------------------------------------------------


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def toolchain_versions() -> dict[str, str]:
    out = {}
    for name in TOOLCHAIN_PACKAGES:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = "?"
    return out


def bbox_dict(box) -> dict[str, list[float]]:
    r = lambda v: [round(v.X, 4), round(v.Y, 4), round(v.Z, 4)]  # noqa: E731
    return {"min": r(box.min), "max": r(box.max), "size": r(box.size)}


def _check_guard(fn, check_id: str, name: str, severity: str, part: str | None, *args):
    """Run one check; a crash inside a check becomes a skipped result, not a failed build."""
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001
        return checklib.CheckResult(
            check_id, name, severity, "skip", f"check crashed: {type(exc).__name__}: {exc}", part
        )


# --- the pipeline ---------------------------------------------------------------------


def new_report(project: Project, mode: str) -> dict[str, Any]:
    return {
        "schema_version": reportlib.REPORT_SCHEMA,
        "mode": mode,
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "project": {
            "slug": project.slug,
            "name": project.slug,
            "status": None,
            "dir": _rel(project.dir),
        },
        "inputs": {
            "model_sha256": sha256(project.model_path),
            "project_sha256": sha256(project.yaml_path),
        },
        "toolchain": toolchain_versions(),
        "ok": False,
        "build": {
            "status": "error",
            "error": None,
            "warnings": [],
            "duration_s": None,
            "timing_s": {},
        },
        "params": {},
        "parts": [],
        "assembly": None,
        "checks": [],
        "requirements": [],
        "summary": {
            "checks": checklib.summarize([]),
            "requirements": checklib.requirement_summary([]),
        },
        "outputs": [],
    }


def run(
    project: Project,
    mode: str = "build",
    overrides: dict[str, Any] | None = None,
    views: list[str] | None = None,
    render: bool = True,
    drawings: bool = True,
    on_stage: Callable[[str, float], None] | None = None,
) -> dict[str, Any]:
    """Run the pipeline and write the report. Returns the report dict.

    `on_stage(name, seconds)` is called after each stage (build progress for the web UI).
    """
    started = time.perf_counter()
    report = new_report(project, mode)
    timing = report["build"]["timing_s"]

    def stage(name: str, t0: float) -> None:
        timing[name] = round(time.perf_counter() - t0, 3)
        if on_stage is not None:
            on_stage(name, timing[name])

    try:
        _run(project, mode, overrides or {}, views, render, drawings, report, stage)
        report["build"]["status"] = "ok"
    except StageError as exc:
        report["build"]["error"] = exc.error
    except BaseException as exc:  # noqa: BLE001 - a cadlib bug: still report it
        report["build"]["error"] = error_record("cadlib", exc)
    report["build"]["duration_s"] = round(time.perf_counter() - started, 3)
    report["summary"]["checks"] = checklib.summarize(report["checks"])
    report["summary"]["requirements"] = checklib.requirement_summary(report["requirements"])
    report["ok"] = report["build"]["status"] == "ok" and report["summary"]["checks"]["errors"] == 0
    if mode != "render":
        write_report(project, report)
    return report


def write_report(project: Project, report: dict[str, Any]) -> None:
    project.output_dir.mkdir(parents=True, exist_ok=True)
    if project.output_dir.is_dir():
        report["outputs"] = sorted(
            str(p.relative_to(project.dir))
            for p in project.output_dir.rglob("*")
            # run logs and Claude's scratch files are no build outputs (build.KEEP_IN_OUTPUT)
            if p.is_file() and p.relative_to(project.output_dir).parts[0] not in ("runs", "scratch")
        )
        if "output/report.json" not in report["outputs"]:
            report["outputs"].append("output/report.json")
    project.report_json.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    project.report_md.write_text(reportlib.markdown(report), encoding="utf-8")


def _run(project, mode, overrides, views, render, drawings, report, stage) -> None:
    t0 = time.perf_counter()
    try:
        pf = project.load()
    except ProjectError as exc:
        raise StageError(simple_error("project", str(exc), project.yaml_path)) from exc
    report["project"].update(name=pf.name, status=pf.status)
    report["print"] = pf.print.model_dump()

    material, printers, rules = print_config(project, pf)
    report["material"] = {
        "id": material.id,
        "name": material.name,
        "density_g_cm3": material.density_g_cm3.value,
    }
    if abs(pf.print.nozzle_mm - printers.nozzle_mm) > 1e-9:
        report["build"]["warnings"].append(
            f"nozzle {pf.print.nozzle_mm} mm differs from the {printers.nozzle_mm} mm "
            "the print rules assume"
        )

    module = load_model(project)
    cls, instance, warnings = resolve_params(module, pf, overrides, project.model_path)
    report["build"]["warnings"] += warnings
    report["params"] = {
        "values": paramlib.values(instance),
        "overrides": {**pf.params, **overrides},
    }
    if mode == "build":
        project.output_dir.mkdir(parents=True, exist_ok=True)
        params_json = {
            "schema": paramlib.schema(cls, instance),
            "overrides": report["params"]["overrides"],
        }
        (project.output_dir / "params.json").write_text(
            json.dumps(params_json, indent=2) + "\n", encoding="utf-8"
        )
    stage("load", t0)

    t0 = time.perf_counter()
    parts = (
        run_build(module, instance, project) if mode == "build" else load_parts_from_output(project)
    )
    stage("build" if mode == "build" else "import", t0)

    unknown = sorted(set(pf.print.orientation) - set(parts))
    if unknown:
        report["build"]["warnings"].append(f"orientation set for unknown part(s): {unknown}")

    # Strength load cases first: they are independent of the print orientation, and the
    # orientation scoring asks how each candidate changes their utilization.
    t0 = time.perf_counter()
    cases, analysis_warnings = run_analysis(module, instance, parts, project)
    report["build"]["warnings"] += analysis_warnings
    load_checks = {
        r.id: (r.check if isinstance(r.check, LoadCheck) else None)
        for r in pf.active_requirements()
    }
    evaluated = strengthlib.evaluate(cases, load_checks, material)
    stage("analysis", t0)

    # Per part: validity, orientation, printer, printability.
    t0 = time.perf_counter()
    max_overhang = material.max_overhang_deg.value
    an = rules.analysis
    part_info, placed, meshes, placed_meshes, overhang_faces, volumes = [], {}, {}, {}, {}, {}
    rotations: dict[str, tuple[float, float, float]] = {}
    check_results: list[checklib.CheckResult] = []
    for name, shape in parts.items():
        valid, vinfo = printability.validity(name, shape, name in pf.print.allow_multiple_solids)
        check_results.append(valid)
        pl = place_part(name, shape, pf, material, printers, rules, evaluated)
        orient, volume, choice, over = pl.orient, pl.volume_mm3, pl.choice, pl.overhang
        meshes[name], placed[name], placed_meshes[name] = pl.mesh, pl.placed, pl.placed_mesh
        pmesh, print_size = pl.placed_mesh, pl.print_size
        rotations[name] = orient.rotation_deg
        volumes[name] = pl.printer_volume
        check_results.append(
            checklib.CheckResult(
                f"fits_printer:{name}",
                "Fits printer",
                "error",
                "pass" if choice.ok else "fail",
                f"{choice.printer or 'none'}: {choice.reason}",
                name,
                choice.as_dict(),
            )
        )
        overhang_faces[name] = over.face_ids
        check_results.append(
            _check_guard(
                printability.overhang_check,
                f"overhang:{name}",
                "Overhangs",
                rules.overhang_severity,
                name,
                name,
                over,
                max_overhang,
                rules.overhang_severity,
            )
        )
        thickness = meshlib.wall_thickness(pmesh, rules.min_wall_mm, an.wall_samples)
        check_results.append(
            _check_guard(
                printability.wall_check,
                f"wall:{name}",
                "Min wall thickness",
                "warning",
                name,
                name,
                thickness,
                rules.min_wall_mm,
            )
        )
        check_results.append(
            _check_guard(
                printability.small_features_check,
                f"small:{name}",
                "Small features",
                "warning",
                name,
                name,
                shape,
                thickness,
                rules.min_feature_mm,
            )
        )
        check_results.append(
            _check_guard(
                printability.first_layer_check,
                f"first_layer:{name}",
                "First-layer chamfer",
                "info",
                name,
                name,
                placed[name],
                an.bed_tolerance_mm,
                rules.first_layer_chamfer_mm,
            )
        )
        part_info.append(
            {
                "name": name,
                "valid": vinfo["valid"],
                "solids": vinfo["solids"],
                "bbox": bbox_dict(shape.bounding_box()),
                "volume_mm3": round(volume, 3),
                "area_mm2": round(shape.area, 3),
                "mass_g": round(volume / 1000 * material.density_g_cm3.value, 2),
                "orientation": orient.as_dict(),
                "print_size_mm": [round(v, 4) for v in print_size],
                "printer": choice.as_dict(),
                "overhang": {
                    "area_mm2": round(over.area_mm2, 1),
                    "share": round(over.share, 4),
                    "faces": over.face_ids,
                },
                "wall": {
                    "min_mm": printability.finite_round(thickness.min_mm),
                    "p05_mm": printability.finite_round(thickness.p05_mm),
                },
                "files": {},
            }
        )
    report["parts"] = part_info
    strength_records = [
        strengthlib.resolve(ev, material, rotations.get(ev.case.part)) for ev in evaluated
    ]
    report["strength"] = strength_records
    for rec in strength_records:
        if rec["requirement"] and load_checks.get(rec["requirement"]) is not None:
            continue  # reported through the load requirement
        status = {"pass": "pass", "fail": "fail"}.get(rec["status"], "skip")
        message = (
            f"utilization {rec['utilization']:.2f} (limit {rec['limit']:.2f})"
            if rec["utilization"] is not None
            else rec.get("error", "")
        )
        check_results.append(
            checklib.CheckResult(
                f"strength:{rec['name']}",
                f"Strength {rec['name']}",
                "warning",
                status,
                message,
                rec["part"],
            )
        )
    from build123d import Compound

    asm = Compound(list(parts.values()))
    asm_volume = sum(p["volume_mm3"] for p in part_info)
    report["assembly"] = {
        "bbox": bbox_dict(asm.bounding_box()),
        "volume_mm3": round(asm_volume, 3),
        "mass_g": round(asm_volume / 1000 * material.density_g_cm3.value, 2),
        "files": {},
    }
    stage("analyze", t0)

    out = project.output_dir
    if mode == "build":
        from cadlib import export

        t0 = time.perf_counter()
        for info in part_info:
            name = info["name"]
            export.step(parts[name], out / f"{name}.step", name)
            export.stl(placed[name], out / f"{name}.stl")
            info["files"].update(step=f"output/{name}.step", stl=f"output/{name}.stl")
        export.assembly_step(parts, out / "assembly.step", pf.slug)
        report["assembly"]["files"]["step"] = "output/assembly.step"
        stage("export", t0)

        dim_items, dim_warnings = run_critical_dims(module, instance, parts, project)
        report["build"]["warnings"] += dim_warnings
        if drawings:
            t0 = time.perf_counter()
            report["drawings"] = _drawings(
                project, pf, dim_items, parts, part_info, material, rules, png=render, report=report
            )
            stage("drawings", t0)
    elif mode == "check":
        previous = read_json(project.report_json) or {}
        if previous.get("drawings"):
            report["drawings"] = previous["drawings"]

    refs, ref_warnings = load_refs(project) if mode in ("build", "render") else ({}, [])
    report["build"]["warnings"] += ref_warnings

    if mode == "build":
        from cadlib import drawing as drawinglib
        from cadlib import tessellate

        t0 = time.perf_counter()
        # Dimension lines with parameter names for the web viewer (D-052). Written before
        # scene.json, whose change makes the viewer fetch both.
        dims = drawinglib.scene_dims(dim_items, parts)
        (out / "viewer").mkdir(parents=True, exist_ok=True)
        (out / "viewer" / "dims.json").write_text(
            json.dumps({"schema": 1, "dims": dims}, indent=1) + "\n", encoding="utf-8"
        )
        scene = tessellate.build_scene(parts, placed, overhang_faces, volumes, refs)
        tessellate.write_scene(scene, out / "viewer" / "scene.json")
        stage("scene", t0)

    if (mode == "build" and render) or mode == "render":
        t0 = time.perf_counter()
        _render(
            project,
            parts,
            meshes,
            placed_meshes,
            volumes,
            part_info,
            refs,
            views or list(ALL_VIEWS),
            report,
            rules,
            max_overhang,
        )
        stage("render", t0)

    if mode in ("build", "check"):
        t0 = time.perf_counter()
        measures, measures_error = run_measures(module, instance, parts, project)
        if measures_error:
            report["build"]["warnings"].append(f"measures() failed: {measures_error}")
        report["measures"] = {k: round(v, 4) for k, v in measures.items()}
        ctx = checklib.EvalContext(
            params=instance,
            parts=parts,
            measures=measures,
            measures_error=measures_error,
            load_ref=lambda n: _load_ref(project, n),
            analysis=strength_records,
        )
        entries, req_results = checklib.evaluate_requirements(pf, ctx)
        report["requirements"] = entries
        check_results += req_results
        stage("checks", t0)
    report["checks"] = [c.as_dict() for c in check_results]


def _util_limit(ev, material, rotation) -> tuple[float, float, float]:
    util, cos_z = ev.utilization(material, rotation)
    return util, ev.limit, cos_z


# --- print placement (shared by the build and the OCP preview) ------------------------


def print_config(project: Project, pf: ProjectFile):
    """(material, printers config, print rules) for the project; StageError if unknown."""
    mats, printers, rules = config.materials(), config.printers(), config.print_rules()
    if pf.print.material not in mats.materials:
        raise StageError(
            simple_error(
                "project",
                f"unknown material {pf.print.material!r} (config/materials.yaml)",
                project.yaml_path,
            )
        )
    if pf.print.printer != "auto" and pf.print.printer not in printers.printers:
        raise StageError(
            simple_error(
                "project",
                f"unknown printer {pf.print.printer!r} (config/printers.yaml)",
                project.yaml_path,
            )
        )
    return mats.materials[pf.print.material], printers, rules


@dataclass
class Placement:
    """One part in print orientation: what the build reports and the preview shows."""

    orient: orientlib.Orientation
    placed: Any  # the shape in print orientation, standing on z = 0
    mesh: meshlib.Mesh  # design orientation
    placed_mesh: meshlib.Mesh
    print_size: tuple[float, float, float]
    choice: printability.PrinterChoice
    printer_volume: tuple[float, float, float] | None  # build volume of the chosen printer
    overhang: meshlib.OverhangResult
    volume_mm3: float


def place_part(name, shape, pf: ProjectFile, material, printers, rules, evaluated) -> Placement:
    """Orientation (spec or `auto`, scored by the part's load cases), printer, overhangs."""
    an = rules.analysis
    max_overhang = material.max_overhang_deg.value
    rank = {pid: i for i, pid in enumerate(printers.selection_order)}
    pick = printability.printer_for_size(material.id, pf.print.printer)
    volume = sum(s.volume for s in shape.solids())
    mesh = meshlib.mesh_shape(shape, an.mesh_tolerance_mm, an.mesh_angular_tolerance_deg)
    part_loads = [ev for ev in evaluated if ev.case.part == name and not ev.error]

    def scorer(rotation):
        return [(ev.case.name, *_util_limit(ev, material, rotation)) for ev in part_loads]

    orient = orientlib.choose(
        mesh,
        pf.print.orientation.get(name, "auto"),
        max_overhang,
        an.bed_tolerance_mm,
        pick,
        rank,
        loads=scorer if part_loads else None,
        part_volume=volume,
    )
    location = orientlib.placement(shape, orient.rotation_deg)
    placed = shape.moved(location)
    pmesh = mesh.transformed(meshlib.location_matrix(location))
    pbox = placed.bounding_box()
    print_size = (pbox.size.X, pbox.size.Y, pbox.size.Z)
    choice = printability.select_printer(print_size, material.id, pf.print.printer)
    return Placement(
        orient=orient,
        placed=placed,
        mesh=mesh,
        placed_mesh=pmesh,
        print_size=print_size,
        choice=choice,
        printer_volume=printers.printers[choice.printer].volume_mm if choice.printer else None,
        overhang=meshlib.overhangs(pmesh, max_overhang, an.bed_tolerance_mm),
        volume_mm3=volume,
    )


def print_layout(
    project: Project, pf: ProjectFile, module, instance, parts: dict[str, Any]
) -> tuple[dict[str, Placement], list[str]]:
    """Every part placed for printing, as `cad build` places it. Writes nothing."""
    material, printers, rules = print_config(project, pf)
    cases, warnings = run_analysis(module, instance, parts, project)
    load_checks = {
        r.id: (r.check if isinstance(r.check, LoadCheck) else None)
        for r in pf.active_requirements()
    }
    evaluated = strengthlib.evaluate(cases, load_checks, material)
    layout = {
        name: place_part(name, shape, pf, material, printers, rules, evaluated)
        for name, shape in parts.items()
    }
    return layout, warnings


def _drawings(project, pf, items, parts, part_info, material, rules, png, report):
    """SVG drawing per part; PNG previews in renders/ unless renders are off."""
    from cadlib import drawing as drawinglib

    settings = drawinglib.Settings(
        projection=rules.drawing.projection,
        font_size=rules.drawing.font_size_mm,
        drawn_by=rules.drawing.drawn_by,
    )
    revision = drawinglib.git_revision(project.dir)
    by_name = {p["name"]: p for p in part_info}
    out = []
    for name, shape in parts.items():
        info = drawinglib.TitleInfo(
            pf.name, pf.slug, name, material.id, by_name[name]["printer"]["id"] or "–", revision
        )
        svg = project.output_dir / f"drawing_{name}.svg"
        png_path = project.output_dir / "renders" / f"drawing_{name}.png" if png else None
        try:
            result = drawinglib.make_drawing(shape, name, items, info, svg, settings, png_path)
        except Exception as exc:  # noqa: BLE001 - a drawing must not fail the build
            report["build"]["warnings"].append(
                f"drawing of {name} failed: {type(exc).__name__}: {exc}"
            )
            out.append({"part": name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        entry = result.as_dict()
        entry["file"] = _rel_project(project, svg)
        entry["png"] = _rel_project(project, png_path) if png_path else None
        by_name[name]["files"]["drawing"] = entry["file"]
        out.append(entry)
    return out


def _load_ref(project: Project, name: str):
    from cadlib.project import load_ref

    return load_ref(name, project.dir)


def load_refs(project: Project) -> tuple[dict[str, Any], list[str]]:
    refs, warnings = {}, []
    for path in project.refs():
        suffix = path.suffix.lower()
        if suffix not in GEOMETRY_REF_SUFFIXES | MESH_REF_SUFFIXES:
            if suffix == ".f3d":
                warnings.append(
                    f"{path.name}: Fusion file; export it as STEP from Fusion to use it as geometry"
                )
            continue
        try:
            refs[path.name] = _load_ref(project, path.name)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{path.name}: could not be loaded ({type(exc).__name__}: {exc})")
    return refs, warnings


def _render(
    project,
    parts,
    meshes,
    placed_meshes,
    volumes,
    part_info,
    refs,
    views,
    report,
    rules,
    max_overhang,
) -> None:
    from cadlib import render as renderlib
    from cadlib.tessellate import part_color

    folder = project.output_dir / "renders"
    by_name = {p["name"]: p for p in part_info}
    part_views = [v for v in views if v in renderlib.PART_VIEWS]
    for i, name in enumerate(parts):
        color = part_color(i)
        files = by_name[name]["files"]
        for path in renderlib.render_part(meshes[name], name, color, folder, part_views):
            files[f"render_{path.stem.rsplit('_', 1)[1]}"] = _rel_project(project, path)
        if "print" in views:
            over = meshlib.overhangs(
                placed_meshes[name], max_overhang, rules.analysis.bed_tolerance_mm
            )
            bed = volumes.get(name)
            path = renderlib.render_print(
                placed_meshes[name],
                over.triangle_mask,
                name,
                color,
                bed[:2] if bed else None,
                folder / f"{name}_print.png",
            )
            files["render_print"] = _rel_project(project, path)
        shown = {
            k[len("render_") :]: project.dir / v
            for k, v in files.items()
            if k.startswith("render_")
        }
        info = by_name[name]
        sheet = renderlib.review_sheet(
            name,
            info["bbox"]["size"],
            info["orientation"]["chosen"],
            shown,
            folder / f"{name}_sheet.png",
        )
        if sheet is not None:
            files["review_sheet"] = _rel_project(project, sheet)
    if "assembly" in views:
        ref_meshes = []
        for ref in refs.values():
            try:
                ref_meshes.append(meshlib.mesh_shape(ref, 0.1, 15))
            except Exception:  # noqa: BLE001 - a ghost is optional
                pass
        path = renderlib.render_assembly(
            [(n, meshes[n], part_color(i)) for i, n in enumerate(parts)],
            ref_meshes,
            folder / "assembly_iso.png",
        )
        if report.get("assembly") is not None:
            report["assembly"]["files"]["render_iso"] = _rel_project(project, path)
    # The web UI's gallery; the review sheets repeat its views, so they are left out.
    report["renders"] = sorted(
        _rel_project(project, p) for p in folder.glob("*.png") if not p.stem.endswith("_sheet")
    )


def _rel_project(project: Project, path: Path) -> str:
    return str(path.relative_to(project.dir))
