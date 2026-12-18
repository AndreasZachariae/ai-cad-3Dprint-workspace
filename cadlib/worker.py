"""Subprocess entry point: `python -m cadlib.worker <mode> <project_dir> [...]`.

Runs `cadlib.pipeline.run` and prints the report as the last stdout line, prefixed
with RESULT_MARKER. Started by `cadlib.build`, which owns timeouts and crash handling.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RESULT_MARKER = "@@CADLIB_RESULT@@ "


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cadlib.worker")
    parser.add_argument("mode", choices=["build", "check", "render"])
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--overrides", default="{}")
    parser.add_argument("--views", default="")
    parser.add_argument("--no-render", action="store_true")
    parser.add_argument("--no-drawing", action="store_true")
    args = parser.parse_args(argv)

    from cadlib import render
    from cadlib.pipeline import run
    from cadlib.project import Project

    render.ensure_headless()
    report = run(
        Project(args.project_dir.resolve()),
        mode=args.mode,
        overrides=json.loads(args.overrides),
        views=[v for v in args.views.split(",") if v] or None,
        render=not args.no_render,
        drawings=not args.no_drawing,
    )
    sys.stdout.flush()
    print(RESULT_MARKER + json.dumps(report, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
