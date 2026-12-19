---
name: cad-toolchain
description: Check, explain and maintain the locked CAD toolchain (build123d, build123d-mcp, ocp_vscode, three-cad-viewer, vendored skills and offline docs) with `cad doctor` and `cad toolchain`. Use when the session start says "Toolchain out of sync", when the owner asks about versions, or asks to refresh docs or upgrade.
argument-hint: [status | docs | skills | golden | outdated | upgrade]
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

## outdated

`cad toolchain outdated` lists the locked and the latest stable version of every component
(network, changes nothing). A newer release is usable only if all components accept it
together; say which constraint blocks it if you know (`setup/decisions.md`, D-011).

## upgrade

Only when the owner asked for an upgrade in this conversation (spec §7.3).

1. Show the plan first: `cad toolchain outdated`, then propose the exact components, e.g.
   `cad toolchain upgrade build123d==0.15.0 build123d-mcp==0.4.0`. Components that constrain
   each other must move together (build123d with build123d-mcp and bd_warehouse; ocp_vscode
   with ocp-viewer-core, ocp-tessellate, three-cad-viewer and the OCP CAD Viewer extension).
2. Recommend `--dry-run` first: it runs every step and rolls back anyway. Then the real run.
   Both take several minutes (network: PyPI, npm, GitHub) and re-sync the shared venv, so a
   running `cad serve` or MCP session should be restarted afterwards.
3. The command does everything: snapshot → pins → `uv lock` → `uv sync --frozen` → npm
   install + frontend build (npm pins only) → skills → docs + API index → golden regression →
   lock → `cad doctor --no-vscode`. Any failure rolls back to the snapshot and re-syncs the
   venv. Exit 0 upgraded (or dry run passed), 1 rejected and rolled back, 2 bad request or
   rollback incomplete (the snapshot path is printed: report it, change nothing else).
4. On a rejection, report the step and the quoted reason (for `uv lock` it names the
   conflicting requirement). Do not edit pins by hand to get around it.
5. After a real upgrade: log it in `setup/decisions.md` (versions, what the golden run said,
   anything the docs diff shows that matters for modeling), tell the owner to rebuild the
   container if the OCP CAD Viewer pin moved, and commit only if asked, as
   `toolchain: upgrade <summary>` (the command prints it).

## Reply

What is in sync, what is not, what you ran, and the exact next step for the owner.
