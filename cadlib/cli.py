"""`cad` command-line entry point.

M0 stub: `cad --version` and a minimal `cad doctor`. The full command set
(spec §9) is added from M1 on.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys

from cadlib import __version__


def _doctor(quiet: bool) -> int:
    """Minimal environment check (M0). Full toolchain checks come in M1 (spec §7.3)."""
    problems: list[str] = []
    lines: list[str] = []

    if os.environ.get("CAD_WORKSPACE_CONTAINER") == "1":
        lines.append("ok    running inside the devcontainer")
    else:
        problems.append("not inside the devcontainer -> Reopen in Container")

    for module in ("build123d", "ocp_vscode"):
        try:
            mod = importlib.import_module(module)
            lines.append(f"ok    {module} {getattr(mod, '__version__', '?')}")
        except Exception as exc:  # noqa: BLE001 - report any import failure
            problems.append(f"cannot import {module} ({exc}) -> run `uv sync --frozen`")

    if not quiet:
        for line in lines:
            print(line)
    for problem in problems:
        print(f"FAIL  {problem}")
    if not quiet:
        print("note  M0 stub: version lock, skills, docs and MCP checks arrive in M1.")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cad", description="CAD workspace toolchain")
    parser.add_argument("--version", action="version", version=f"cad (cadlib) {__version__}")
    sub = parser.add_subparsers(dest="command")

    doctor = sub.add_parser("doctor", help="check toolchain and environment")
    doctor.add_argument("--quiet", action="store_true", help="print problems only")

    args = parser.parse_args(argv)
    if args.command == "doctor":
        return _doctor(args.quiet)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
