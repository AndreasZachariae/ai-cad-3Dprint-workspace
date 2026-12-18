"""`cad` command-line entry point.

M1: `cad doctor` and `cad toolchain status|docs|skills|lock` (spec §7.3). The project
commands (spec §9) arrive in M2; `cad toolchain upgrade` arrives in M8.
"""

from __future__ import annotations

import argparse
import sys

from cadlib import __version__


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
    if args.action == "lock":
        path = toolchain.write_lock()
        print(f"Wrote {path.relative_to(toolchain.ROOT)}. Run `cad doctor` to verify.")
        return 0
    raise AssertionError(args.action)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cad", description="CAD workspace toolchain")
    parser.add_argument("--version", action="version", version=f"cad (cadlib) {__version__}")
    sub = parser.add_subparsers(dest="command")

    doctor = sub.add_parser("doctor", help="verify the toolchain against toolchain.lock.json")
    doctor.add_argument("--quiet", action="store_true", help="print problems only")

    tool = sub.add_parser("toolchain", help="toolchain lock, docs and skills (spec §7)")
    tool_sub = tool.add_subparsers(dest="action", required=True)
    tool_sub.add_parser("status", help="show locked, pinned and installed versions")
    tool_sub.add_parser("docs", help="vendor offline docs for the installed versions (network)")
    tool_sub.add_parser("skills", help="install vendored skills and references (network)")
    tool_sub.add_parser("lock", help="record the current verified state in the lock file")

    args = parser.parse_args(argv)
    if args.command == "doctor":
        from cadlib import toolchain

        return toolchain.doctor(quiet=args.quiet)
    if args.command == "toolchain":
        return _toolchain(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
