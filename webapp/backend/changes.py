"""Edits from the web UI: project.yaml, requirements.md and change requests (spec §13.3).

Every requirement change, and every change of purpose or print settings, does three things:
writes `project.yaml` (minimal text edit, `cadlib.project.edit_project_file`), appends the
change to `requirements.md` under `## <date> — web UI`, and writes a pending
`requests/<ts>-<slug>.md` with `source: web`, so the next `/cad-apply` sees what changed.
Parameter overrides (sliders), the project name and its status only write `project.yaml`:
they need a rebuild, not Claude (decisions D-037).
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from collections import defaultdict
from typing import Any

from pydantic import TypeAdapter, ValidationError

from cadlib import config, requests
from cadlib.project import Project, ProjectError
from cadlib.schema import PART_NAME_RE, ProjectFile, Requirement, RequirementCheck

WEB_SECTION = "web UI"
_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)
_check_adapter = TypeAdapter(RequirementCheck)


def project_lock(project: Project) -> threading.Lock:
    """Serializes the backend's own writes to one project's text files."""
    return _locks[str(project.dir.resolve())]


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _short(text: str, n: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# --- ruamel helpers -------------------------------------------------------------------


def _block(node: Any) -> Any:
    """Turn a ruamel flow collection (`[]`, `{}` from the template) into block style."""
    fa = getattr(node, "fa", None)
    if fa is not None:
        fa.set_block_style()
    return node


def _restyle(node: Any) -> Any:
    """Block style while a collection has entries; flow (`{}`) once it is empty. An empty block
    map whose key carries a comment dumps as `key:  # comment` + `{}` on the next line, which
    does not load again."""
    fa = getattr(node, "fa", None)
    if fa is not None:
        if len(node):
            fa.set_block_style()
        else:
            fa.set_flow_style()
    return node


def _trailing_slot(node: Any) -> tuple[Any, Any, int] | None:
    """Where ruamel keeps the comment lines below a collection: on its deepest last element
    (map key → slot 2, sequence index → slot 0)."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq

    if isinstance(node, CommentedMap) and len(node):
        key = list(node)[-1]
        value = node[key]
        if isinstance(value, CommentedMap | CommentedSeq) and len(value):
            return _trailing_slot(value)
        return node, key, 2
    if isinstance(node, CommentedSeq) and len(node):
        index = len(node) - 1
        value = node[index]
        if isinstance(value, CommentedMap | CommentedSeq) and len(value):
            return _trailing_slot(value)
        return node, index, 0
    return None


def append_keeping_comments(container: Any, value: Any, key: Any = None) -> None:
    """Append to a ruamel map (`key`) or sequence and keep the comment block that followed
    the old last element below the new one. Without this, a comment such as the template's
    "# Requirement example" ends up between the old and the new entry. An end-of-line comment
    stays with its line."""
    from ruamel.yaml.error import CommentMark
    from ruamel.yaml.tokens import CommentToken

    before = _trailing_slot(container)
    block = ""
    if before is not None:
        holder, where, slot = before
        entry = holder.ca.items.get(where)
        token = entry[slot] if entry and len(entry) > slot else None
        if token is not None and "\n" in token.value:
            eol, _, block = token.value.partition("\n")
            if block:
                if eol.strip():
                    token.value = eol + "\n"
                else:
                    entry[slot] = None
    if key is None:
        container.append(value)
    else:
        container[key] = value
    after = _trailing_slot(container)
    if block and after is not None:
        holder, where, slot = after
        entry = holder.ca.items.setdefault(where, [None, None, None, None])
        entry[slot] = CommentToken("\n" + block, CommentMark(0), None)


def _flow(data: dict[str, Any]) -> Any:
    from ruamel.yaml.comments import CommentedMap, CommentedSeq

    m = CommentedMap()
    for k, v in data.items():
        if isinstance(v, list | tuple):
            seq = CommentedSeq(v)
            seq.fa.set_flow_style()
            v = seq
        m[k] = v
    m.fa.set_flow_style()
    return m


def parse_check(check: dict[str, Any] | None) -> dict[str, Any] | None:
    """A requirement check from the API, validated; only the keys the owner set."""
    if check is None:
        return None
    try:
        model = _check_adapter.validate_python(check)
    except ValidationError as exc:
        raise ProjectError(
            "check: "
            + "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
        ) from exc
    return model.model_dump(mode="json", exclude_unset=True)


def _requirement_node(req: Requirement, check: dict[str, Any] | None) -> Any:
    from ruamel.yaml.comments import CommentedMap
    from ruamel.yaml.scalarstring import DoubleQuotedScalarString

    m = CommentedMap()
    m["id"] = req.id
    m["text"] = req.text
    m["kind"] = req.kind
    m["added"] = req.added
    m["source"] = req.source
    if check is not None:
        m["check"] = _flow(check)
    m["status"] = req.status
    m["evidence"] = DoubleQuotedScalarString(req.evidence)
    return m


def next_requirement_id(pf: ProjectFile) -> str:
    """Ids are never reused: archived requirements count too."""
    numbers = [int(r.id[1:]) for r in pf.requirements]
    return f"R{max(numbers, default=0) + 1}"


# --- requirements.md ------------------------------------------------------------------


def append_requirements_log(
    project: Project, lines: list[str], note: str = "", today: dt.date | None = None
) -> None:
    """Append lines as bullets under `## <date> — web UI` (reusing it if it is the last
    section); the owner's note follows as a quote."""
    path = project.dir / "requirements.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    heading = f"## {(today or dt.date.today()).isoformat()} — {WEB_SECTION}"
    headings = [ln for ln in text.splitlines() if ln.startswith("## ")]
    block = "\n".join(f"- {ln}" for ln in lines)
    if note.strip():
        block += "\n\n" + "\n".join(f"> {ln}" if ln else ">" for ln in note.strip().splitlines())
    text = text.rstrip("\n")
    if headings and headings[-1] == heading:
        text += "\n\n" + block + "\n"
    else:
        text += ("\n\n" if text else "") + heading + "\n\n" + block + "\n"
    path.write_text(text, encoding="utf-8")


def _record(project: Project, summary: str, lines: list[str], note: str) -> requests.Request:
    append_requirements_log(project, lines, note)
    body = "\n".join(f"- {ln}" for ln in lines)
    if note.strip():
        body += "\n\nThe owner's note:\n\n" + note.strip()
    body += "\n\n(Already written to project.yaml and requirements.md by the web UI.)"
    return requests.create_request(project, summary, body, source="web")


# --- requirements ---------------------------------------------------------------------


def add_requirement(
    project: Project,
    text: str,
    kind: str = "note",
    check: dict[str, Any] | None = None,
    note: str = "",
    record: bool = True,
) -> tuple[Requirement, requests.Request | None]:
    """Add a requirement with the next free id. `record=False` skips requirements.md and the
    request (the new-project form records all its requirements in one go)."""
    text = " ".join(text.split())
    if not text:
        raise ProjectError("a requirement needs a text")
    parsed = parse_check(check)
    with project_lock(project):
        pf = project.load()
        try:
            req = Requirement(
                id=next_requirement_id(pf),
                text=text,
                kind=kind,
                added=dt.date.today(),
                source="user",
                check=parsed,
            )
        except ValidationError as exc:
            raise ProjectError(str(exc.errors()[0]["msg"])) from exc

        def mutate(data: Any) -> None:
            if data.get("requirements") is None:
                data["requirements"] = []
            append_keeping_comments(_block(data["requirements"]), _requirement_node(req, parsed))

        project.edit(mutate)
        if not record:
            return req, None
        line = f"{req.id} added ({req.kind}): {_quote(req.text)}"
        if parsed:
            line += f" — check `{json.dumps(parsed)}`"
        request = _record(project, f"{req.id} added: {_short(req.text)}", [line], note)
    return req, request


UNSET = object()


def update_requirement(
    project: Project,
    rid: str,
    *,
    text: str | None = None,
    kind: str | None = None,
    check: Any = UNSET,  # a dict, None to remove it, UNSET to keep it
    status: str | None = None,
    evidence: str | None = None,
    confirm: bool = False,
    note: str = "",
) -> tuple[Requirement, requests.Request | None]:
    parsed = parse_check(check) if check is not UNSET else UNSET
    with project_lock(project):
        pf = project.load()
        old = next((r for r in pf.requirements if r.id == rid), None)
        if old is None:
            raise KeyError(rid)
        lines: list[str] = []
        changes: dict[str, Any] = {}
        if text is not None and " ".join(text.split()) != old.text:
            changes["text"] = " ".join(text.split())
            if not changes["text"]:
                raise ProjectError("a requirement needs a text")
            lines.append(f"{rid} changed: {_quote(old.text)} → {_quote(changes['text'])}")
        if kind is not None and kind != old.kind:
            changes["kind"] = kind
            lines.append(f"{rid} kind: {old.kind} → {kind}")
        old_check = old.check.model_dump(mode="json", exclude_unset=True) if old.check else None
        if parsed is not UNSET and parsed != old_check:
            changes["check"] = parsed
            lines.append(
                f"{rid} check removed" if parsed is None else f"{rid} check: `{json.dumps(parsed)}`"
            )
        if status is not None and status != old.status:
            if status == "archived":
                lines.append(f"{rid} archived: {_quote(old.text)}")
            else:
                lines.append(f"{rid} status: {old.status} → {status}")
            changes["status"] = status
        if evidence is not None and evidence != old.evidence:
            changes["evidence"] = evidence
            lines.append(f"{rid} evidence: {_quote(evidence)}")
        if old.source == "claude" and (confirm or "text" in changes or "check" in changes):
            # confirmed, or rewritten by the owner: from now on it is the owner's requirement
            changes["source"] = "user"
            if confirm:
                lines.append(f"{rid} confirmed (proposed by Claude): {_quote(old.text)}")
        if not changes:
            return old, None

        def mutate(data: Any) -> None:
            node = next(r for r in data["requirements"] if r.get("id") == rid)
            for key, value in changes.items():
                if key == "check":
                    if value is None:
                        node.pop("check", None)
                    elif "check" in node:
                        node["check"] = _flow(value)
                    else:  # keep the documented key order: check before status
                        pos = list(node).index("status") if "status" in node else len(node)
                        node.insert(pos, "check", _flow(value))
                elif key == "evidence":
                    from ruamel.yaml.scalarstring import DoubleQuotedScalarString

                    node[key] = DoubleQuotedScalarString(value)
                else:
                    node[key] = value

        pf = project.edit(mutate)
        new = next(r for r in pf.requirements if r.id == rid)
        if changes.get("status") == "archived" and len(changes) == 1:
            summary = f"{rid} archived: {_short(old.text)}"
        elif changes.get("source") == "user" and len(changes) == 1:
            summary = f"{rid} confirmed: {_short(old.text)}"
        else:
            summary = f"{rid} changed: {_short(new.text)}"
        request = _record(project, summary, lines, note)
    return new, request


# --- project settings -----------------------------------------------------------------


def compatibility_warnings(pf: ProjectFile) -> list[str]:
    """Combinations the UI should flag (spec §13.3), e.g. ASA/ABS on the A1 mini."""
    warnings = []
    printers, materials = config.printers(), config.materials()
    material = materials.materials.get(pf.print.material)
    printer = printers.printers.get(pf.print.printer)
    if printer and material:
        if material.id not in printer.materials:
            warnings.append(f"{printer.name} does not support {material.id}")
        if material.enclosure_required and not printer.enclosed:
            warnings.append(f"{material.id} needs an enclosed printer; {printer.name} is open")
    if pf.print.nozzle_mm != printers.nozzle_mm:
        warnings.append(
            f"nozzle {pf.print.nozzle_mm} mm differs from the configured {printers.nozzle_mm} mm"
        )
    return warnings


def _check_param(name: str, value: Any, schema: dict[str, dict]) -> None:
    if not schema:
        return
    spec = schema.get(name)
    if spec is None:
        raise ProjectError(f"params.{name}: no such parameter in model.py ({sorted(schema)})")
    typ = spec.get("type")
    ok = {
        "float": isinstance(value, int | float) and not isinstance(value, bool),
        "int": isinstance(value, int) and not isinstance(value, bool),
        "bool": isinstance(value, bool),
        "str": isinstance(value, str),
    }.get(typ, True)
    if not ok:
        raise ProjectError(f"params.{name}: expected {typ}, got {value!r}")
    if spec.get("choices") and value not in spec["choices"]:
        raise ProjectError(f"params.{name}: choose one of {spec['choices']}")
    lo, hi = spec.get("min"), spec.get("max")
    if typ in ("float", "int"):
        if lo is not None and value < lo:
            raise ProjectError(f"params.{name}: {value} is below the minimum {lo}")
        if hi is not None and value > hi:
            raise ProjectError(f"params.{name}: {value} is above the maximum {hi}")


def param_schema(project: Project) -> dict[str, dict]:
    path = project.output_dir / "params.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {p["name"]: p for p in data.get("schema", [])}


def update_project(
    project: Project, patch: dict[str, Any], note: str = ""
) -> tuple[ProjectFile, requests.Request | None]:
    """Apply a PATCH: name, purpose, status, print.{printer,material,nozzle_mm,orientation},
    params (a value sets an override, null removes it)."""
    printers, materials = config.printers(), config.materials()
    with project_lock(project):
        pf = project.load()
        lines: list[str] = []
        print_patch = patch.get("print") or {}
        if "printer" in print_patch:
            value = print_patch["printer"]
            if value != "auto" and value not in printers.printers:
                raise ProjectError(
                    f"unknown printer {value!r}: auto or {sorted(printers.printers)}"
                )
            if value != pf.print.printer:
                lines.append(f"Print: printer {pf.print.printer} → {value}")
        if "material" in print_patch:
            value = print_patch["material"]
            if value not in materials.materials:
                raise ProjectError(f"unknown material {value!r}: {sorted(materials.materials)}")
            if value != pf.print.material:
                lines.append(f"Print: material {pf.print.material} → {value}")
        if "nozzle_mm" in print_patch and print_patch["nozzle_mm"] != pf.print.nozzle_mm:
            lines.append(f"Print: nozzle {pf.print.nozzle_mm} → {print_patch['nozzle_mm']} mm")
        for part, spec in (print_patch.get("orientation") or {}).items():
            if not PART_NAME_RE.match(part):
                raise ProjectError(f"print.orientation: invalid part name {part!r}")
            old = pf.print.orientation.get(part)
            if spec != old:
                lines.append(f"Print: orientation of {part} {old or 'unset'} → {spec or 'unset'}")
        if "purpose" in patch and (patch["purpose"] or "").strip() != pf.purpose.strip():
            lines.append(f"Purpose changed: {_quote((patch['purpose'] or '').strip())}")
        schema = param_schema(project)
        for name, value in (patch.get("params") or {}).items():
            if value is not None:
                _check_param(name, value, schema)

        def mutate(data: Any) -> None:
            for key in ("name", "status"):
                if key in patch and patch[key] is not None:
                    data[key] = patch[key]
            if "purpose" in patch:
                data["purpose"] = (patch["purpose"] or "").strip()
            if print_patch:
                section = data.setdefault("print", {})
                for key in ("printer", "material", "nozzle_mm"):
                    if key in print_patch and print_patch[key] is not None:
                        section[key] = print_patch[key]
                for part, spec in (print_patch.get("orientation") or {}).items():
                    if section.get("orientation") is None:
                        section["orientation"] = {}
                    orient = _block(section["orientation"])
                    if spec is None:
                        orient.pop(part, None)
                    elif part in orient:
                        orient[part] = spec
                    else:
                        append_keeping_comments(orient, spec, part)
                    _restyle(orient)
            if "params" in patch:
                if data.get("params") is None:
                    data["params"] = {}
                params = data["params"]
                for name, value in (patch["params"] or {}).items():
                    if value is None:
                        params.pop(name, None)
                    elif name in params:
                        params[name] = value
                    else:
                        append_keeping_comments(params, value, name)
                _restyle(params)

        pf = project.edit(mutate)
        request = None
        if lines:
            summary = "; ".join(ln.removeprefix("Print: ") for ln in lines)
            request = _record(project, _short(summary, 70), lines, note)
    return pf, request
