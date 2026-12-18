---
name: cad-toolchain
description: Check, explain and maintain the locked CAD toolchain (build123d, build123d-mcp, ocp_vscode, three-cad-viewer, vendored skills and offline docs) with `cad doctor` and `cad toolchain`. Use when the session start says "Toolchain out of sync", when the owner asks about versions, or asks to refresh docs or upgrade.
argument-hint: [status | docs | skills | golden | upgrade]
---

# /cad-toolchain — locked toolchain (spec §7)

Action: $ARGUMENTS (empty means `status`)

The pins in `pyproject.toml`, `uv.lock`, the VS Code extension and npm versions, the vendored
skills (hashes) and the offline docs in `toolchain/docs/` form one unit, recorded in
`toolchain/toolchain.lock.json`. **Never change a pin, reinstall a package or edit a vendored
skill by hand**, and never upgrade unless the owner asked for it in this conversation.

## status (default)

1. `cad doctor` and `cad toolchain status`.
2. Explain the result in plain words: what is installed vs. locked, each failing check and its
   one-line fix (doctor prints it), and the date and result of the last golden regression.
3. Common causes and fixes, as proposals for the owner:
   - versions differ from the lock → the venv was changed: rebuild the container, or run
     `bash .devcontainer/post-create.sh` (runs `uv sync --frozen`);
   - vendored skill hash mismatch → someone edited a skill: `cad toolchain skills` restores it
     (network), then `cad doctor`;
   - docs missing → `cad toolchain docs` (network);
   - MCP server or renderer fails → show the error; check `.mcp.json` and the EGL setup.
   Ask before running anything that changes files or uses the network.

## docs / skills

`cad toolchain docs` (or `skills`) fetches the docs (or skills) for the **installed**
versions, then `cad toolchain lock` records the hashes, then `cad doctor` must pass. Use only
when doctor says docs or skills are missing or changed. Commit the result as
`toolchain: <what>` only if the owner asks for a commit.

## golden

`cad toolchain golden` builds the four `examples/` against their `expected.json` and records
the date and result in the lock file. Report what failed (example, metric, expected vs. got).

## upgrade

The automated `cad toolchain upgrade` (bump → `uv lock` → reinstall → skills → docs → API index
→ golden regression → lock, with rollback) arrives in M8. Until then:

1. Say that it is not automated yet, and show what would change: the current pins
   (`cad toolchain status`) and, if the owner wants, the latest releases (web search; no
   pre-releases, spec §7).
2. Do not edit `pyproject.toml` or `uv.lock` in this skill. A manual upgrade is a separate,
   explicit task from the owner, logged in `setup/decisions.md`, and must end with
   `cad toolchain docs`, `cad toolchain skills`, `cad toolchain lock`,
   `cad toolchain golden` and a green `cad doctor`.

## Reply

What is in sync, what is not, what you ran, and the exact next step for the owner.
