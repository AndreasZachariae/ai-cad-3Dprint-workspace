#!/usr/bin/env bash
# Runs once after the devcontainer has been created (spec §6).
set -euo pipefail
cd "$(dirname "$0")/.."

VENV="${UV_PROJECT_ENVIRONMENT:-/opt/venv}"

# The venv is created in the image for uid 1000. If the Dev Containers
# extension remapped the remote user to a different host uid, take ownership.
if [ ! -w "$VENV" ]; then
  echo "post-create: fixing ownership of $VENV"
  sudo chown -R "$(id -u):$(id -g)" "$VENV"
fi

# The workspace is a bind mount owned by the host user.
git config --global --add safe.directory "$PWD" || true

# Python: pyproject.toml + uv.lock are the single source of truth.
if [ -f uv.lock ]; then
  uv sync --frozen
else
  echo "post-create: uv.lock missing, creating it now. Commit uv.lock afterwards."
  uv lock
  uv sync --frozen
fi

# Frontend (exists from M7 on).
if [ -f webapp/frontend/package.json ]; then
  npm ci --prefix webapp/frontend
  npm run build --prefix webapp/frontend
else
  echo "post-create: webapp/frontend not present yet, skipping npm."
fi

mkdir -p inbox projects

# Report toolchain state, but do not fail container creation because of it. Without the
# VS Code extensions: VS Code installs them after this script (and CI has none); the
# SessionStart hook checks them once Claude starts.
cad doctor --no-vscode || echo "post-create: 'cad doctor' reported problems (see above)."
