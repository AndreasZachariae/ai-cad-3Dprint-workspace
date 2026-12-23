"""`cad` command-line entry point (spec §9).

Project commands take a slug (→ projects/<slug>) or a path to a project folder or a
file inside it (e.g. `cad build examples/mounting-plate`, `cad build ${fileDirname}`).
Every project command prints a short summary, or JSON with `--json`.

Exit codes: 0 ok · 1 checks failed (error severity) · 2 build failed or bad usage.
`cad request` and `cad changelog` support the Claude workflow (M4, spec §10); `cad status`
gives Claude a project's state in one call (D-060). `cad questions` holds Claude's questions
to the owner, `cad ref` and `cad photo` measure reference files and photos (D-061).
`cad preview` shows a project in OCP CAD Viewer (M5, spec §12). `cad serve` starts the
web UI (M6/M7, spec §13; `webapp/`). `cad toolchain upgrade` changes the locked toolchain with
a full regression and rolls back on failure (M8, spec §7.3).
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from cadlib import __version__

EXIT_OK, EXIT_CHECKS, EXIT_FAILED = 0, 1, 2


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _exit_code(report: dict[str, Any]) -> int:
    if report["build"]["status"] != "ok":
        return EXIT_FAILED
    return EXIT_OK if report["ok"] else EXIT_CHECKS


def _project(arg: str, active: bool = False):
    from cadlib.project import resolve, resolve_active

    if not active:
        return resolve(arg)
    project, note = resolve_active(arg)
    if note:
        print(f"note: {note}", file=sys.stderr)
    return project


def _toolchain(args: argparse.Namespace) -> int:
    from cadlib import toolchain

    if args.action == "status":
        return toolchain.status()
    if args.action == "docs":
        toolchain.vendor_all_docs()
        print("Docs vendored. Run `cad toolchain lock` to record them, then `cad doctor`.")
        return 0
    if args.action == "skills":
        toolchain.install_skills()
        print("Skills installed. Run `cad toolchain lock` to record them, then `cad doctor`.")
        return 0
    if args.action == "golden":
        return 0 if toolchain.run_golden(record=not args.no_record) else 1
    if args.action in ("upgrade", "outdated"):
        from cadlib import upgrade

        if args.action == "outdated":
            return upgrade.outdated()
        return upgrade.upgrade(args.components, dry_run=args.dry_run)
    if args.action == "lock":
        path = toolchain.write_lock()
        print(f"Wrote {path.relative_to(toolchain.ROOT)}. Run `cad doctor` to verify.")
        return 0
    raise AssertionError(args.action)


def cmd_new(args: argparse.Namespace) -> int:
    from cadlib.project import new_project

    result = new_project(
        args.slug,
        name=args.name,
        purpose=args.purpose or "",
        material=args.material,
        printer=args.printer,
        from_inbox=args.from_inbox,
        words=args.words or "",
    )
    moved = [{"from": str(a), "to": str(b)} for a, b in result.moved]
    if args.json:
        _print_json({"slug": result.project.slug, "dir": str(result.project.dir), "moved": moved})
        return EXIT_OK
    print(f"Created {result.project.dir}")
    for item in moved:
        print(f"  moved {item['from']} → {item['to']}")
    print(f"Next: edit model.py and project.yaml, then `cad build {result.project.slug}`.")
    return EXIT_OK


def cmd_status(args: argparse.Namespace) -> int:
    from cadlib import overview

    data = overview.overview(_project(args.project))
    if args.json:
        _print_json(data)
    else:
        print(overview.text(data))
    return EXIT_OK


def cmd_build(args: argparse.Namespace) -> int:
    from cadlib import build, params, report

    project = _project(args.project, args.active)
    overrides = params.parse_cli_overrides(args.param or [])
    result = build.run_worker(
        project,
        "build",
        overrides,
        render=not args.no_render,
        timeout=args.timeout,
        drawings=not args.no_drawing,
    )
    if args.json:
        _print_json(result)
    else:
        print(report.summary_text(result))
    return _exit_code(result)


def cmd_check(args: argparse.Namespace) -> int:
    from cadlib import build, report

    project = _project(args.project)
    result = build.run_worker(project, "check", timeout=args.timeout)
    if args.json:
        _print_json(result)
    else:
        print(report.summary_text(result))
    return _exit_code(result)


def cmd_render(args: argparse.Namespace) -> int:
    from cadlib import build
    from cadlib.pipeline import ALL_VIEWS

    project = _project(args.project)
    views = (
        [v.strip() for v in args.views.split(",") if v.strip()] if args.views else list(ALL_VIEWS)
    )
    unknown = sorted(set(views) - set(ALL_VIEWS))
    if unknown:
        print(f"unknown view(s) {unknown}; choose from {list(ALL_VIEWS)}", file=sys.stderr)
        return EXIT_FAILED
    result = build.run_worker(project, "render", views=views, timeout=args.timeout)
    renders = result.get("renders", [])
    if args.json:
        _print_json(
            {
                "ok": result["build"]["status"] == "ok",
                "renders": renders,
                "error": result["build"]["error"],
            }
        )
    elif result["build"]["status"] != "ok":
        from cadlib.report import error_block

        print("\n".join(error_block(result["build"]["error"])))
    else:
        print("\n".join(f"{project.dir / r}" for r in renders))
    return EXIT_OK if result["build"]["status"] == "ok" else EXIT_FAILED


def cmd_report(args: argparse.Namespace) -> int:
    from cadlib import build, report

    project = _project(args.project)
    data = build.read_report(project)
    if data is None:
        print(
            f"no output/report.json in {project.dir}; run `cad build {project.slug}`",
            file=sys.stderr,
        )
        return EXIT_FAILED
    project.report_md.write_text(report.markdown(data), encoding="utf-8")
    if args.json:
        _print_json(data)
    else:
        print(report.summary_text(data))
        print(f"  wrote {project.report_md}")
    return _exit_code(data)


def cmd_preview(args: argparse.Namespace) -> int:
    from cadlib import params
    from cadlib.preview import PreviewError, preview

    overrides = params.parse_cli_overrides(args.param or [])
    try:
        target = _project(args.project, args.active).dir
        result = preview(target, refs=not args.no_refs, bed=not args.no_bed, overrides=overrides)
    except PreviewError as exc:
        if args.json:
            _print_json({"error": str(exc)})
        else:
            print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    if args.json:
        _print_json(result.as_dict())
    else:
        print(result.summary())
    return EXIT_OK


def cmd_serve(args: argparse.Namespace) -> int:
    import os
    import shutil
    import subprocess
    from pathlib import Path

    import uvicorn

    from cadlib import config

    if args.projects_dir:
        root = Path(args.projects_dir).resolve()
        if not root.is_dir():
            print(f"error: {root} is not a folder", file=sys.stderr)
            return EXIT_FAILED
        os.environ["CAD_PROJECTS_DIR"] = str(root)  # the build worker reads it too
    from webapp.backend import create_app
    from webapp.backend.app import FRONTEND_DIST

    frontend = config.ROOT / "webapp" / "frontend"
    vite = None
    if args.dev:
        npm = shutil.which("npm")
        if npm is None or not (frontend / "node_modules").is_dir():
            print("error: --dev needs npm and `npm ci --prefix webapp/frontend`", file=sys.stderr)
            return EXIT_FAILED
        env = {**os.environ, "CAD_BACKEND_URL": f"http://localhost:{args.port}"}
        vite = subprocess.Popen([npm, "run", "dev"], cwd=frontend, env=env)
    elif not (FRONTEND_DIST / "index.html").is_file():
        print(
            "note: the web UI is not built; run `npm ci --prefix webapp/frontend && "
            "npm run build --prefix webapp/frontend` (or use --dev)",
            file=sys.stderr,
        )

    app = create_app(watch=not args.no_watch)
    url_host = "localhost" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{url_host}:5173" if args.dev else f"http://{url_host}:{args.port}"
    print(f"CAD workspace web UI: {url}  (projects: {config.projects_dir()})")
    if args.dev:
        print(f"Vite dev server with hot reload on 5173; API on port {args.port}")
    print("API docs: /docs · events: /api/events · stop with Ctrl+C")
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)
    finally:
        if vite is not None:
            vite.terminate()
            try:
                vite.wait(5)
            except subprocess.TimeoutExpired:
                vite.kill()
    return EXIT_OK


def cmd_request(args: argparse.Namespace) -> int:
    from cadlib import requests

    project = _project(args.project)
    if args.action == "add":
        body = args.body or ""
        if args.body_file:
            body = open(args.body_file, encoding="utf-8").read()  # noqa: SIM115
        request = requests.create_request(project, args.summary, body, source=args.source)
        if not args.no_log:
            requests.log_words(project, request)
        if args.json:
            _print_json(request.to_dict())
        else:
            print(f"Created {request.path}")
            if not args.no_log:
                print("  logged the owner's words in requirements.md")
        return EXIT_OK
    if args.action == "done":
        request = requests.mark_done(project, args.file, args.result, args.iteration)
        if args.json:
            _print_json(request.to_dict())
        else:
            print(f"Marked done (iter {request.meta.iteration}): {request.path}")
        return EXIT_OK
    # list
    found = requests.list_requests(project, None if args.all else "pending")
    if args.json:
        _print_json([r.to_dict() for r in found])
        return EXIT_OK
    if not found:
        print("no pending requests" if not args.all else "no requests")
        return EXIT_OK
    for r in found:
        print(f"{r.meta.status:<8} {r.meta.source:<5} {r.name}  {r.meta.summary}")
        if args.all and r.meta.result:
            print(f"{'':15}→ iter {r.meta.iteration}: {r.meta.result}")
    return EXIT_OK


def cmd_questions(args: argparse.Namespace) -> int:
    import os
    from pathlib import Path

    from cadlib import questions

    project = _project(args.project)
    if args.action == "add":
        qf = questions.add(project, Path(args.draft), run=os.environ.get("CAD_RUN_ID") or None)
        if args.json:
            _print_json(qf.to_dict())
            return EXIT_OK
        print(f"Created {qf.path} ({len(qf.data.questions)} question(s)):")
        for line in questions.set_text(qf, with_answers=False)[1:]:
            print(line)
        if os.environ.get("CAD_RUN_ID"):
            print(
                "Headless web UI run: the owner answers in the web UI's question form, which "
                "starts the next run. Stop here: no build, no changelog; leave the requests "
                "pending; say in the reply what you found and that you wait for the answers."
            )
        else:
            print(
                "The owner can answer in the web UI (question form) or in the chat; record "
                "chat answers with `cad questions answer`."
            )
        return EXIT_OK
    if args.action == "answer":
        answers, comments = {}, {}
        for item in args.set or []:
            key, sep, value = item.partition("=")
            if not sep:
                print(f"error: --set {item!r}: use ID=VALUE", file=sys.stderr)
                return EXIT_FAILED
            answers[key.strip()] = value
        for item in args.comment or []:
            key, sep, value = item.partition("=")
            if not sep:
                print(f"error: --comment {item!r}: use ID=TEXT", file=sys.stderr)
                return EXIT_FAILED
            comments[key.strip()] = value
        qf = questions.answer(project, args.file, answers, comments, args.note or "")
        if args.json:
            _print_json(qf.to_dict())
        else:
            print(f"Answered: {qf.path} (logged in requirements.md)")
            for line in questions.set_text(qf, with_answers=True)[1:]:
                print(line)
        return EXIT_OK
    if args.action == "done":
        qf = questions.mark_done(project, args.file, args.result, args.iteration)
        if args.json:
            _print_json(qf.to_dict())
        else:
            print(f"Marked done (iter {qf.data.iteration}): {qf.path}")
        return EXIT_OK
    # list
    found = questions.list_sets(project)
    if not args.all:
        found = [q for q in found if q.data.status != "done"]
    if args.json:
        _print_json([q.to_dict() for q in found])
        return EXIT_OK
    if not found:
        print("no open or answered question sets" if not args.all else "no question sets")
        return EXIT_OK
    for qf in found:
        print("\n".join(questions.set_text(qf, with_answers=qf.data.status != "open")))
    return EXIT_OK


def cmd_ref(args: argparse.Namespace) -> int:
    from cadlib import refs

    project = _project(args.project)
    names = args.files or [p.name for p in project.refs()]
    if not names:
        print(f"no reference files in {project.refs_dir}")
        return EXIT_OK
    at = [float(v) for v in args.at.split(",")] if args.at else None
    sections = bool(args.files) and args.sections != 0
    results = []
    for name in names:
        path = refs.resolve_ref(project, name)
        data = refs.analyse(path, args.axis, args.sections, at, sections=sections)
        if args.plot:
            out = refs.scratch_dir(project) / "refs"
            levels = [s["level"] for s in data["sections"]] or None
            data["images"] = [
                str(
                    refs.sections_png(
                        path, args.axis, levels or [], out / f"{path.stem}-sections-{args.axis}.png"
                    )
                ),
                str(refs.views_png(path, out / f"{path.stem}-views.png")),
            ]
        results.append(data)
    if args.json:
        _print_json([refs.to_json(d) for d in results])
        return EXIT_OK
    for data in results:
        print(refs.text(data))
        for image in data.get("images", []):
            print(f"  look: {image}")
    if not args.files:
        print("Sections and plots: `cad ref <slug> <file> [--axis z] [--at 5,12.5] --plot`.")
    return EXIT_OK


def cmd_photo(args: argparse.Namespace) -> int:
    from cadlib import photo

    project = _project(args.project)
    data = photo.run(
        project,
        args.image,
        crop=args.crop,
        grid=args.grid,
        segs=args.seg,
        ref=args.ref,
        plane=args.plane,
        rectify_view=args.rectify,
        snap=args.snap,
        find_rect=args.find_rect,
        margin=args.margin,
        save=args.save,
    )
    if args.json:
        _print_json(data)
    else:
        print(photo.text(data, project))
    return EXIT_OK


def cmd_changelog(args: argparse.Namespace) -> int:
    from cadlib import changelog

    project = _project(args.project)
    entry = changelog.add_entry(
        project,
        args.summary,
        args.note or [],
        rounds=args.rounds,
        wip=args.wip,
        force=args.force,
        format_code=not args.no_format,
    )
    if args.json:
        print(changelog.to_json(entry))
        return EXIT_OK
    for problem in entry.problems:
        print(f"warning (forced): {problem}", file=sys.stderr)
    print(f"Wrote iter {entry.iteration} to {entry.path}")
    fmt = entry.formatted
    if fmt is not None:
        if fmt.problem:
            print(f"warning: {fmt.problem}", file=sys.stderr)
        elif not fmt.available:
            print("note: ruff not found; model.py not formatted", file=sys.stderr)
        elif fmt.reformatted:
            print(
                "model.py formatted with ruff"
                + ("; report updated, no rebuild needed" if fmt.report_updated else "")
            )
        if fmt.lint:
            print(
                "lint findings in model.py (CI lints tracked projects only; after a fix, build "
                "again):"
            )
            for line in fmt.lint:
                print(f"  {line}")
    if entry.git_tracked is False:
        print("Local project (gitignored): no commit. Iteration:")
    else:
        if entry.git_tracked:
            print(f"Tracked by git: `git add {entry.git_path}`, then commit with this message.")
        print("Commit message:")
    print(entry.message)
    return EXIT_OK


def cmd_list(args: argparse.Namespace) -> int:
    from cadlib import config
    from cadlib.project import list_projects
    from cadlib.status import project_summary

    projects = list_projects()
    if args.examples:
        projects += list_projects(config.EXAMPLES_DIR)
    entries = [project_summary(p) for p in projects]
    if args.json:
        _print_json(entries)
        return EXIT_OK
    if not entries:
        print("no projects yet; create one with `cad new <slug>`")
        return EXIT_OK
    rows = [
        ("slug", "status", "build", "checks ✔/⚠/✖", "requirements met/viol/?", "requests", "name")
    ]
    for e in entries:
        c, r = e.get("checks"), e.get("requirements")
        rows.append(
            (
                e["slug"],
                e["status"],
                e["build"],
                f"{c['passed']}/{c['warnings']}/{c['errors']}" if c else "–",
                f"{r.get('met', 0)}/{r.get('violated', 0)}/"
                f"{r.get('unverifiable', 0) + r.get('open', 0)}"
                if r
                else "–",
                f"{e['pending_requests']} pending" if e.get("pending_requests") else "–",
                e["name"],
            )
        )
    widths = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        print("  ".join(str(c).ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cad", description="Parametric CAD workspace for FDM printing"
    )
    parser.add_argument("--version", action="version", version=f"cad (cadlib) {__version__}")
    sub = parser.add_subparsers(dest="command")

    def project_cmd(
        name: str, help_text: str, timeout: bool = True, active: bool = False
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("project", help="slug, project folder, or a file inside it")
        p.add_argument("--json", action="store_true", help="machine-readable output")
        if timeout:
            p.add_argument("--timeout", type=float, default=120.0, help="seconds (default 120)")
        if active:
            p.add_argument(
                "--active",
                action="store_true",
                help="PROJECT is the active editor's folder (VS Code task): if it is not inside "
                "a project, use the most recently changed project",
            )
        return p

    new = sub.add_parser("new", help="scaffold projects/<slug>")
    new.add_argument("slug")
    new.add_argument("--name")
    new.add_argument("--purpose")
    new.add_argument("--material", help="PLA | PETG | ASA/ABS (config/materials.yaml)")
    new.add_argument("--printer", default="auto", help="auto | a1-mini | x1c | h2s")
    new.add_argument("--from-inbox", action="store_true", help="move inbox/ files into input/")
    new.add_argument(
        "--words", help="the owner's request, verbatim: quoted in requirements.md (append-only)"
    )
    new.add_argument("--json", action="store_true")

    project_cmd(
        "status",
        "what Claude needs before changing a project: settings, inputs, last build, unmet "
        "requirements, pending requests in full, last changelog entry, git state",
        timeout=False,
    )
    b = project_cmd("build", "run model.py → exports, scene, renders, checks, report", active=True)
    b.add_argument(
        "--param", action="append", metavar="NAME=VALUE", help="override a parameter (repeatable)"
    )
    b.add_argument("--no-render", action="store_true", help="skip PNG renders")
    b.add_argument("--no-drawing", action="store_true", help="skip the SVG drawings")
    project_cmd("check", "re-run checks on the existing output/ STEP files")
    r = project_cmd("render", "PNG renders from the existing output/ STEP files")
    r.add_argument("--views", help="comma list of iso,front,top,right,print,assembly (default all)")
    project_cmd("report", "regenerate report.md from output/report.json", timeout=False)
    pv = project_cmd(
        "preview", "show the project in OCP CAD Viewer (VS Code)", timeout=False, active=True
    )
    pv.add_argument(
        "--param", action="append", metavar="NAME=VALUE", help="override a parameter (repeatable)"
    )
    pv.add_argument("--no-bed", action="store_true", help="design view only, no print layout")
    pv.add_argument("--no-refs", action="store_true", help="hide the reference geometry")
    serve = sub.add_parser("serve", help="start the web UI (backend + built frontend)")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument(
        "--host",
        default="0.0.0.0",
        help="bind address (default 0.0.0.0 inside the container; VS Code forwards the port "
        "to localhost on the host only)",
    )
    serve.add_argument(
        "--dev", action="store_true", help="also run the Vite dev server (hot reload, port 5173)"
    )
    serve.add_argument(
        "--projects-dir",
        help="serve another projects folder, e.g. examples (default: projects/ or "
        "$CAD_PROJECTS_DIR)",
    )
    serve.add_argument("--no-watch", action="store_true", help="no live sync of file changes")
    serve.add_argument(
        "--log-level", default="info", choices=["critical", "error", "warning", "info", "debug"]
    )
    lst = sub.add_parser("list", help="projects with status and check summary")
    lst.add_argument("--examples", action="store_true", help="include examples/")
    lst.add_argument("--json", action="store_true")

    req = sub.add_parser("request", help="change requests in projects/<slug>/requests/")
    req_sub = req.add_subparsers(dest="action", required=True)
    r_add = req_sub.add_parser("add", help="write a new pending request")
    r_add.add_argument("project", help="slug, project folder, or a file inside it")
    r_add.add_argument("summary", help="one-line summary")
    r_add.add_argument("--body", help="the request in the owner's words")
    r_add.add_argument("--body-file", help="read the body from a file")
    r_add.add_argument("--source", choices=["chat", "web"], default="chat")
    r_add.add_argument(
        "--no-log", action="store_true", help="do not append the words to requirements.md"
    )
    r_add.add_argument("--json", action="store_true")
    r_list = req_sub.add_parser("list", help="pending requests (oldest first)")
    r_list.add_argument("project", help="slug, project folder, or a file inside it")
    r_list.add_argument("--all", action="store_true", help="include done requests")
    r_list.add_argument("--json", action="store_true")
    r_done = req_sub.add_parser("done", help="mark a request done with a result summary")
    r_done.add_argument("project", help="slug, project folder, or a file inside it")
    r_done.add_argument("file", help="request file name (or a unique prefix)")
    r_done.add_argument("--result", required=True, help="what was changed, or why not")
    r_done.add_argument(
        "--iteration", type=int, help="handling iteration (default: the next changelog iter)"
    )
    r_done.add_argument("--json", action="store_true")

    qs = sub.add_parser(
        "questions", help="Claude's questions to the owner in projects/<slug>/questions/"
    )
    qs_sub = qs.add_subparsers(dest="action", required=True)
    q_add = qs_sub.add_parser(
        "add", help="validate a draft (docs/questions.md) and write it as an open question set"
    )
    q_add.add_argument("project", help="slug, project folder, or a file inside it")
    q_add.add_argument("draft", help="the draft YAML, e.g. projects/<slug>/output/scratch/q.yaml")
    q_add.add_argument("--json", action="store_true")
    q_list = qs_sub.add_parser("list", help="open and answered question sets with the answers")
    q_list.add_argument("project", help="slug, project folder, or a file inside it")
    q_list.add_argument("--all", action="store_true", help="include done sets")
    q_list.add_argument("--json", action="store_true")
    q_ans = qs_sub.add_parser("answer", help="record the owner's answers (given in the chat)")
    q_ans.add_argument("project", help="slug, project folder, or a file inside it")
    q_ans.add_argument("file", help="question set file name (or a unique prefix)")
    q_ans.add_argument(
        "--set",
        action="append",
        metavar="ID=VALUE",
        help="an answer: a number, an option label (several: A|B) or text (repeatable)",
    )
    q_ans.add_argument(
        "--comment", action="append", metavar="ID=TEXT", help="a remark per question"
    )
    q_ans.add_argument("--note", help="the owner's general remark")
    q_ans.add_argument("--json", action="store_true")
    q_done = qs_sub.add_parser("done", help="mark a set done once its answers are used")
    q_done.add_argument("project", help="slug, project folder, or a file inside it")
    q_done.add_argument("file", help="question set file name (or a unique prefix)")
    q_done.add_argument("--result", required=True, help="how the answers were used")
    q_done.add_argument(
        "--iteration", type=int, help="handling iteration (default: the next changelog iter)"
    )
    q_done.add_argument("--json", action="store_true")

    ref = sub.add_parser(
        "ref", help="measure reference files (input/refs): size, bodies, sections, plots"
    )
    ref.add_argument("project", help="slug, project folder, or a file inside it")
    ref.add_argument("files", nargs="*", help="reference file names (default: all, no sections)")
    ref.add_argument("--axis", choices=["x", "y", "z"], default="z", help="section axis")
    ref.add_argument("--sections", type=int, default=6, help="evenly spaced sections (0: none)")
    ref.add_argument("--at", help="section levels in mm along the axis, comma-separated")
    ref.add_argument(
        "--plot",
        action="store_true",
        help="write sections and four views as images to output/scratch/refs/",
    )
    ref.add_argument("--json", action="store_true")

    ph = sub.add_parser(
        "photo",
        help="photo with a grid; perspective removed on a plane; crops; lengths in mm",
        description=(
            "Perspective first, then zoom: --find-rect proposes rectangles, --plane takes four "
            "corners of one (--snap refines them), --rectify shows the plane straight on with "
            "a mm grid; then --crop to zoom and --seg to measure in those mm coordinates."
        ),
    )
    ph.add_argument("project", help="slug, project folder, or a file inside it")
    ph.add_argument("image", help="image in input/images (name or unique prefix)")
    ph.add_argument(
        "--crop",
        metavar="X0,Y0,X1,Y1",
        help="zoom into this box (photo pixels; with --rectify: plane mm)",
    )
    ph.add_argument("--grid", type=float, help="grid spacing in view units (0: none)")
    ph.add_argument(
        "--seg",
        action="append",
        metavar="NAME=X1,Y1,X2,Y2",
        help="a length to measure (repeatable)",
    )
    ph.add_argument(
        "--ref", metavar="X1,Y1,X2,Y2=MM", help="a known length in the same plane: scales --seg"
    )
    ph.add_argument(
        "--plane",
        metavar="X1,Y1,...,X4,Y4[=W[xH]]",
        help="corners of a rectangle in order around it (perspective removed); "
        "W: first side in mm (H from the side ratio if left out)",
    )
    ph.add_argument(
        "--rectify",
        action="store_true",
        help="show the plane straight on with a mm grid; --crop/--seg/--ref then in plane mm",
    )
    ph.add_argument(
        "--snap", type=float, metavar="PX", help="move each --plane corner onto the image corner"
    )
    ph.add_argument(
        "--find-rect",
        action="store_true",
        help="find rectangles (sheet, card, box face): corners, side ratio, --plane value",
    )
    ph.add_argument(
        "--margin", type=float, metavar="MM", help="plane area around the rectangle (--rectify)"
    )
    ph.add_argument(
        "--save",
        metavar="NAME",
        help="keep the measured lengths and their check image in measurements/ (web UI)",
    )
    ph.add_argument("--json", action="store_true")

    cl = sub.add_parser(
        "changelog", help="write the iteration's changelog entry and print the commit message"
    )
    cl.add_argument("project", help="slug, project folder, or a file inside it")
    cl.add_argument("--summary", required=True, help="one line; also the commit summary")
    cl.add_argument("--note", action="append", help="a bullet for the entry (repeatable)")
    cl.add_argument("--rounds", type=int, help="build rounds used in this iteration (1-5)")
    cl.add_argument("--wip", action="store_true", help="stopped after 5 rounds with open points")
    cl.add_argument("--force", action="store_true", help="write even if the report is stale")
    cl.add_argument(
        "--no-format", action="store_true", help="do not format model.py with ruff (D-060)"
    )
    cl.add_argument("--json", action="store_true")

    doctor = sub.add_parser("doctor", help="verify the toolchain against toolchain.lock.json")
    doctor.add_argument("--quiet", action="store_true", help="print problems only")
    doctor.add_argument(
        "--no-vscode",
        action="store_true",
        help="skip the installed VS Code extensions (CI; right after an upgrade)",
    )

    tool = sub.add_parser("toolchain", help="toolchain lock, docs and skills (spec §7)")
    tool_sub = tool.add_subparsers(dest="action", required=True)
    tool_sub.add_parser("status", help="show locked, pinned and installed versions")
    tool_sub.add_parser("docs", help="vendor offline docs for the installed versions (network)")
    tool_sub.add_parser("skills", help="install vendored skills and references (network)")
    tool_sub.add_parser("lock", help="record the current verified state in the lock file")
    golden = tool_sub.add_parser(
        "golden", help="build the golden examples against expected.json and record the result"
    )
    golden.add_argument("--no-record", action="store_true", help="do not update the lock file")
    tool_sub.add_parser(
        "outdated", help="show locked vs. latest stable versions (network, changes nothing)"
    )
    upg = tool_sub.add_parser(
        "upgrade",
        help="bump pins, re-vendor skills and docs, run the golden regression, lock — or roll back",
        description="Upgrade toolchain components together (spec §7.3). Only on the owner's "
        "request. Every failure rolls back to the snapshot taken before the first change.",
    )
    upg.add_argument(
        "components",
        nargs="*",
        metavar="NAME[==VERSION]",
        help="components to change (default: all, to their latest stable release)",
    )
    upg.add_argument("--dry-run", action="store_true", help="run every step, then roll back anyway")
    return parser


COMMANDS = {
    "new": cmd_new,
    "status": cmd_status,
    "build": cmd_build,
    "check": cmd_check,
    "render": cmd_render,
    "report": cmd_report,
    "preview": cmd_preview,
    "serve": cmd_serve,
    "list": cmd_list,
    "request": cmd_request,
    "questions": cmd_questions,
    "ref": cmd_ref,
    "photo": cmd_photo,
    "changelog": cmd_changelog,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        from cadlib import toolchain

        return toolchain.doctor(quiet=args.quiet, vscode=not args.no_vscode)
    if args.command == "toolchain":
        return _toolchain(args)
    if args.command in COMMANDS:
        from cadlib.hardware import HardwareError
        from cadlib.params import ParamError
        from cadlib.project import ProjectError

        try:
            return COMMANDS[args.command](args)
        except (ProjectError, ParamError, HardwareError) as exc:
            if getattr(args, "json", False):
                _print_json({"error": str(exc)})
            else:
                print(f"error: {exc}", file=sys.stderr)
            return EXIT_FAILED
    parser.print_help()
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
