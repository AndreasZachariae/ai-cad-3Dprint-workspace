# Decisions log

Format: `## D-<nnn> <title> (<date>)` → Context · Decision · Consequences.

## D-001 Interview decisions (2026-12-18)
Context: Requirements interview with the owner before implementation.
Decision: See `spec.md` §3 (fixed decisions) and §17 (defaults chosen without explicit confirmation).
Consequences: Changes to these require owner confirmation and a new entry here.

## D-002 Base image and container tooling (2026-12-18)
Context: Spec §6 asks for an official devcontainers Python 3.12 image on bookworm. Verified on
2026-12-18: build123d 0.14.0 requires Python `>=3.11,<3.15`; build123d-mcp 0.3.92 requires
`>=3.11,<3.15`; `cadquery-ocp-novtk` 8.0.1.1.0 ships cp312 manylinux x86_64 wheels; the
devcontainers images README still lists the `3.12-bookworm` variant.
Decision: `mcr.microsoft.com/devcontainers/python:3.12-bookworm`, remote user `vscode`. Features:
`ghcr.io/devcontainers/features/node:2` (version `lts`) and
`ghcr.io/anthropics/devcontainer-features/claude-code:1.0` (declares `installsAfter` the node
feature). uv is pinned to 0.14.0 and copied from `ghcr.io/astral-sh/uv:0.14.0` (the official uv
Docker method). The project requires Python `>=3.12,<3.13`, so the lock resolves for the container
Python only.
Consequences: uv and the image tag are bumped deliberately, never implicitly. The spec's "Anthropic
reference devcontainer as starting point" is followed for persistence (volumes, `CLAUDE_CONFIG_DIR`)
and the firewall, but not for its `node:20` base image or its zsh/git-delta tooling.

## D-003 Venv location and dependency baking (2026-12-18)
Context: Spec §6 wants the venv in the image for fast startup, and `post-create.sh` runs
`uv sync --frozen`.
Decision: The venv is at `/opt/venv` (`UV_PROJECT_ENVIRONMENT`), created in the Dockerfile. When
`uv.lock` exists, the Dockerfile copies `pyproject.toml` + `uv.lock` and runs
`uv sync --frozen --no-install-project`, so the dependencies are baked into an image layer.
`post-create.sh` then installs only the project itself, as editable. If the Dev Containers
extension remaps the user's UID, `post-create.sh` takes ownership of `/opt/venv`. The build context
is the repo root (`"context": ".."`).
Consequences: Dependency changes require an image rebuild to be cached. `uv sync` inside the
container still works without a rebuild.

## D-004 Initial uv.lock generated on the host via Docker (2026-12-18)
Context: The M0 scaffold is written on the host. For setup, the owner allowed a one-time
exception from the container-only rule for creating `uv.lock` and fetching the Anthropic script.
`uv` is not installed on the host.
Decision: `uv.lock` was generated with the pinned uv 0.14.0 binary (from `ghcr.io/astral-sh/uv:0.14.0`)
run inside a throwaway `ghcr.io/astral-sh/uv:python3.12-bookworm` container (CPython 3.12.12),
with nothing installed on the host. (That derived image still ships uv 0.9.30, so only its Python
was used.) Result: 66 packages, including build123d 0.14.0, cadquery-ocp-novtk 8.0.1.1.0 and
ocp-vscode 4.4.0. These are not exact pins yet; M1 pins them. `post-create.sh` still creates the
lock if it is ever missing.
Consequences: The first container build already bakes the dependencies into the image. The lock is
the single source of truth from now on.

## D-005 Firewall fetched at a pinned commit, not vendored, disabled (2026-12-18)
Context: The owner opted out of the network firewall (spec §2, §11), but it should be easy to
enable later. The reference script lives in `anthropics/claude-code/.devcontainer/`. The latest
commit touching it is `d945a61bc6346abce607252d5667df8a3bf0461a` (2026-06-30). That repo is **not
open-source licensed** (`LICENSE.md`: "© Anthropic PBC. All rights reserved", Commercial Terms),
so copying the script into this public MIT repo would redistribute it without permission.
Decision: Commit `.devcontainer/fetch-firewall.sh` instead. It downloads the script at the pinned
commit, verifies its SHA-256 (`d6da27a1…27bae`), adds a provenance header, and extends the
allowlist with `pypi.org` and `files.pythonhosted.org`. The output `.devcontainer/init-firewall.sh`
is gitignored. The script is not run (no `runArgs` caps, no `postStartCommand`). Its packages
(`iptables ipset iproute2 dnsutils aggregate`) are already installed in the image, so enabling it
is a `devcontainer.json` change plus a rebuild (instructions in a comment there). The fetcher was
tested on 2026-12-18: hash verified, patched script passes `bash -n`.
Consequences: There is no egress restriction by default. If upstream changes the file, the pinned
commit keeps working; bump `COMMIT` and `SHA256` deliberately. Before enabling, extend the
allowlist if needed (e.g. GitHub raw content for the docs vendoring in M1, ghcr.io).

## D-006 Guard hook design (2026-12-18)
Context: Spec §11 asks for hard rules enforced by a PreToolUse hook: container only, no push, no
deletion of project folders.
Decision: `.claude/hooks/guard_bash.py` (stdlib only). It tokenizes commands with `shlex` instead of
using plain regexes, and it:
- splits chains, pipes, subshells, `$(...)` and backticks;
- recursively analyzes quoted strings that contain shell syntax (`bash -c`, `eval`);
- looks through wrappers (`sudo`, `env`, `timeout`, `xargs`, ...);
- tracks `cd` and `VAR=value`, and expands globs;
- resolves git aliases (from `-c alias.*` and `git config`).
Scope choices beyond the spec's literal text:
- Recursive deletion or moving is blocked for `projects/`, every project folder, every ancestor of
  `projects/` (e.g. `rm -rf .`), and every folder inside a project except `output/`. Binary inputs are
  not in git, so losing `input/` would be unrecoverable.
- `git clean` is blocked unless it is a dry run or limited to an `output/` folder.
- `find -delete` is allowed with `-type f`. Without it, the start paths are checked.
- Python one-liners with `rmtree`/`rmdir`/`rename`/`move` that mention `projects/` (outside
  `output/`) are blocked.
- `gh pr create|merge`, `gh repo sync`, `gh repo create --push` and `gh release create|upload`
  count as pushing.
- Unresolvable delete targets (unknown variables, command substitution) are blocked.
- If the hook crashes while parsing, it blocks rather than allowing.
Blocking uses exit code 2 with the message on stderr (verified in the hooks docs).
Consequences: Rare false positives are possible, e.g. a heredoc or quoted text that contains
`git push` as a command. Claude is told in `CLAUDE.md` to rephrase rather than work around a block.
The tests in `tests/test_guard.py` define the intended behavior.

## D-007 Package layout and build backend (2026-12-18)
Context: Spec §5 shows `cadlib/` at the repo root ("src layout ok").
Decision: Flat layout (`cadlib/` at the root), hatchling backend, `cad = cadlib.cli:main`. The M0 CLI
uses argparse with `--version` and a stub `doctor`. The CLI framework for the full command set is
chosen in M2.
Consequences: `import cadlib` from the repo root works without installation, which is convenient for
`model.py` scripts and tests.

## D-008 Known conflict for M1: build123d-mcp vs. build123d 0.14 (2026-12-18)
Context: Checked on PyPI on 2026-12-18: build123d-mcp 0.3.92 (latest stable) requires
`build123d<0.14,>=0.10`. Spec §7 names build123d 0.14.0 as latest and requires both in the same
venv. The only newer build123d-mcp releases are pre-releases (0.4.0a1, 0.4.0rc1), which the spec
forbids.
Decision: Deferred to M1. M0 leaves both unpinned (build123d-mcp is not yet a dependency).
Consequences: M1 must choose. Likely default: build123d 0.13.x + build123d-mcp 0.3.92, upgrading
both together once a compatible stable build123d-mcp is released.

## D-009 Owner confirmations after the M0 scaffold (2026-12-18)
Context: Open questions from the M0 plan.
Decision:
- Timezone `Europe/Berlin` (container `TZ`, `tzdata` installed). This affects request and
  changelog timestamps.
- The guard's broader deletion scope (D-006) is confirmed.
- License: MIT, copyright "2026 Andreas Zachariae" (spec §17 default) is confirmed.
- The container-only rule applies to normal use. For setup, the owner allowed one-time host
  actions: fetching the Anthropic script and generating `uv.lock` (D-004, D-005).
Consequences: None beyond the entries referenced.

## D-010 M0 completion fixes in the container (2026-12-18)
Context: The M0 acceptance checks in the container found three problems in the scaffold:
`tests/test_guard.py` used `str.format` on commands that contain `find -exec ... {}`, which raised
`IndexError` (4 failing cases); one comment line was longer than 100 characters; and
`ruff format --check .` failed, partly because ruff 0.17 also formats Python code blocks in Markdown
(`setup/spec.md`).
Decision: The tests substitute `{root}` with `str.replace`. `guard_bash.py` and the tests are
formatted with `ruff format` (layout only, no logic change). `[tool.ruff.format]` excludes `*.md`,
so the formatter never rewrites code blocks in the spec, notes or other documentation.
Consequences: All 133 guard tests pass; `ruff check` and `ruff format --check` are clean.
Code blocks in Markdown are not format-checked.
