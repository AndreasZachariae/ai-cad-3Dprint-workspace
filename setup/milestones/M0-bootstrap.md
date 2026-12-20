# M0 — Repo and devcontainer bootstrap

**Goal:** The repo opens in VS Code via "Reopen in Container", Claude Code runs inside it, and the hard rules are active.

## Tasks
1. `git init`, `.gitignore` per spec §3 (ignore `projects/*/output/`, `projects/*/input/images/`, `projects/*/input/refs/`, `inbox/`, venvs, `node_modules`, `webapp/frontend/dist`, caches). Keep `input/notes.md` tracked.
2. `.devcontainer/` per spec §6, based on the Anthropic reference devcontainer (copy the firewall script but leave it disabled). Python 3.12, uv, Node LTS, Claude Code feature, headless GL libs, `CAD_WORKSPACE_CONTAINER=1`, `~/.claude` volume, forwarded ports.
3. Minimal `pyproject.toml` (package `cadlib`, `cad` entry point stub that prints its version, dependencies `build123d` and `ocp_vscode`; exact pins come in M1), `uv.lock`.
4. `.claude/settings.json` + `.claude/hooks/guard_bash.py` + `session_start.sh` (doctor stub) per spec §11.
5. `tests/test_guard.py` with positive and negative examples for all three hard rules.
6. Skeleton `CLAUDE.md` (purpose, pointer to `setup/spec.md`, hard rules), `README.md` (host requirements, first start), `LICENSE` (MIT).
7. Create `setup/decisions.md` if missing. Log the base image and any deviations.

## Acceptance criteria
- [x] "Reopen in Container" builds and opens without errors on a clean Linux host.
- [x] Inside the container: `python -c "import build123d, ocp_vscode"` works; `cad --version` works; `claude --version` works; the Claude login persists across container rebuilds.
- [x] `pytest tests/test_guard.py` passes. Manual check: Claude asked to `git push` is blocked; asked to `rm -r projects/x` is blocked; with `CAD_WORKSPACE_CONTAINER` unset, Bash is blocked.
- [x] `git status` shows no ignored artifacts.

Status (2026-12-20): owner review passed; all criteria met (decisions D-001 to D-010).
