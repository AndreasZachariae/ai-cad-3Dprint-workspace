#!/usr/bin/env bash
# Claude Code SessionStart hook (spec §7.3).
# Runs `cad doctor --quiet`. Anything printed to stdout is added to Claude's
# context, so this prints nothing when the toolchain is fine.
set -u
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0

if [ "${CAD_WORKSPACE_CONTAINER:-}" != "1" ]; then
  echo "WARNING: This Claude session is not running inside the devcontainer." \
       "Bash commands are blocked by the guard hook. Reopen in Container and start Claude there."
  exit 0
fi

if ! command -v cad >/dev/null 2>&1; then
  echo "WARNING: Toolchain out of sync — run /cad-toolchain before modeling." \
       "(The 'cad' command was not found: run 'bash .devcontainer/post-create.sh' or rebuild the container.)"
  exit 0
fi

if ! output="$(cad doctor --quiet 2>&1)"; then
  echo "WARNING: Toolchain out of sync — run /cad-toolchain before modeling."
  echo "cad doctor --quiet reported:"
  echo "$output"
fi
exit 0
