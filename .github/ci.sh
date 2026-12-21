#!/usr/bin/env bash
# The CI checks of spec §15, run inside the devcontainer. No Claude calls, no network
# except package installs (uv, npm).
#
# GitHub Actions runs this in the devcontainer built from .devcontainer/ (workflow:
# .github/workflows/ci.yml). Run it locally the same way, in the container terminal:
#
#   bash .github/ci.sh
#
# It changes no tracked file: example outputs go to output/ (gitignored), and the step
# "golden examples" fails if a build rewrote a committed report.md.
set -euo pipefail
cd "$(dirname "$0")/.."

step() {
  if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::endgroup::"; echo "::group::$*"; fi
  echo; echo "=== $*"
}
trap 'if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::endgroup::"; fi' EXIT

[ "${CAD_WORKSPACE_CONTAINER:-}" = "1" ] || { echo "run this inside the devcontainer"; exit 2; }

step "uv.lock matches pyproject.toml; venv in sync"
uv lock --check
uv sync --frozen

step "ruff (lint + format)"
ruff check .
ruff format --check .

step "pytest"
pytest -q -p no:cacheprovider

step "golden examples and example projects: cad build"
for example in examples/*/ projects/example-*/; do
  cad build "$example"   # exit 1 (failed checks) or 2 (build failed) stops CI
done
if ! git diff --quiet -- 'examples/*/report.md' 'projects/example-*/report.md'; then
  git --no-pager diff --stat -- 'examples/*/report.md' 'projects/example-*/report.md'
  echo "A committed report.md differs from a fresh build: rebuild and commit it."
  exit 1
fi

step "frontend: npm ci, type-check, build"
npm ci --no-audit --no-fund --prefix webapp/frontend
npm run build --prefix webapp/frontend

if [ "${CI_SMOKE:-1}" = "1" ] && [ -f webapp/frontend/playwright.config.ts ]; then
  step "web UI smoke test (Playwright, headless Chromium)"
  npm run smoke --prefix webapp/frontend
fi

step "cad doctor (without VS Code extensions: VS Code is not attached in CI)"
cad doctor --no-vscode

echo; echo "CI checks passed."
