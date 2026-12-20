#!/usr/bin/env bash
# Start, rebuild and enter the devcontainer from a HOST terminal (decisions D-019).
#
#   .devcontainer/container.sh up                  start the container (build the image if needed)
#   .devcontainer/container.sh rebuild             rebuild the image and recreate the container
#   .devcontainer/container.sh rebuild --no-cache  same, without the Docker layer cache
#   .devcontainer/container.sh open                open VS Code attached to the container
#   .devcontainer/container.sh shell               bash inside the running container
#   .devcontainer/container.sh stop                stop the container
#   .devcontainer/container.sh status              show the container and its volumes
#   .devcontainer/container.sh reset-vscode-server remove the cached VS Code extensions volume
#
# The container is the same one VS Code's "Reopen in Container" uses (it is found by the
# devcontainer.local_folder label), so both ways can be mixed freely. The volumes (Claude
# login, shell history, VS Code extensions) survive "rebuild".
#
# Needs Docker and the devcontainer CLI for up/rebuild/shell. The CLI is looked up in this order:
#   1. `devcontainer` on PATH
#   2. the copy VS Code installs with "Dev Containers: Install devcontainer CLI"
#   3. `npx @devcontainers/cli` (only if Node is installed on the host)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE="/workspaces/$(basename "$REPO")"
LABEL="devcontainer.local_folder=$REPO"

die() {
  echo "container.sh: $*" >&2
  exit 1
}

CLI=()
find_cli() {
  if command -v devcontainer >/dev/null 2>&1; then
    CLI=(devcontainer)
    return
  fi
  local c
  for c in "$HOME"/.config/Code*/User/globalStorage/ms-vscode-remote.remote-containers/cli-bin/devcontainer; do
    if [ -x "$c" ]; then
      CLI=("$c")
      return
    fi
  done
  if command -v npx >/dev/null 2>&1; then
    CLI=(npx --yes @devcontainers/cli)
    return
  fi
  die "no devcontainer CLI found.
  Install it from VS Code: F1 -> 'Dev Containers: Install devcontainer CLI',
  or use VS Code directly: F1 -> 'Dev Containers: Rebuild Container'."
}

container_ids() {
  docker ps -aq --filter "label=$LABEL"
}

running_ids() {
  docker ps -q --filter "label=$LABEL"
}

cmd_up() {
  find_cli
  "${CLI[@]}" up --workspace-folder "$REPO" "$@"
}

cmd_rebuild() {
  local args=(--remove-existing-container)
  case "${1:-}" in
    "") ;;
    --no-cache) args+=(--build-no-cache) ;;
    *) die "unknown option for rebuild: $1" ;;
  esac
  if [ -n "$(running_ids)" ]; then
    echo "container.sh: VS Code windows attached to the container will disconnect;"
    echo "              reconnect afterwards with 'Reopen in Container' or '$0 open'."
  fi
  cmd_up "${args[@]}"
}

cmd_open() {
  command -v code >/dev/null 2>&1 || die "'code' is not on PATH."
  local hex
  hex="$(printf '%s' "$REPO" | od -An -tx1 | tr -d ' \n')"
  code --folder-uri "vscode-remote://dev-container+${hex}${WORKSPACE}"
}

cmd_shell() {
  [ -n "$(running_ids)" ] || die "the container is not running. Start it with '$0 up'."
  find_cli
  "${CLI[@]}" exec --workspace-folder "$REPO" bash
}

cmd_stop() {
  local ids
  ids="$(running_ids)"
  if [ -z "$ids" ]; then
    echo "container.sh: not running."
    return
  fi
  # shellcheck disable=SC2086  # one id per word
  docker stop $ids
}

cmd_status() {
  local ids id
  ids="$(container_ids)"
  if [ -z "$ids" ]; then
    echo "No container for $REPO yet. Create it with '$0 up'."
    return
  fi
  docker ps -a --filter "label=$LABEL" --format 'table {{.ID}}\t{{.Status}}\t{{.Image}}'
  for id in $ids; do
    echo
    echo "Volumes of $id:"
    docker inspect -f '{{range .Mounts}}{{if eq .Type "volume"}}  {{.Name}} -> {{.Destination}}{{println}}{{end}}{{end}}' "$id"
  done
}

cmd_reset_vscode_server() {
  local ids id vol vols=()
  ids="$(container_ids)"
  [ -n "$ids" ] || die "no container found, so the volume name is unknown. See 'docker volume ls'."
  for id in $ids; do
    vol="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/home/vscode/.vscode-server/extensions"}}{{.Name}}{{end}}{{end}}' "$id")"
    if [ -n "$vol" ]; then
      vols+=("$vol")
    fi
  done
  [ "${#vols[@]}" -gt 0 ] || die "the container has no VS Code extensions volume (rebuild it first)."
  echo "container.sh: removing the container and the VS Code extensions cache: ${vols[*]}"
  echo "              (the Claude login and the shell history volumes are kept)"
  # shellcheck disable=SC2086  # one id per word
  docker rm -f $ids >/dev/null
  docker volume rm "${vols[@]}"
  echo "container.sh: done. Run '$0 up' (or 'Reopen in Container'); VS Code re-installs its extensions once."
}

if [ "${CAD_WORKSPACE_CONTAINER:-}" = "1" ]; then
  die "run this on the host, not inside the devcontainer."
fi
command -v docker >/dev/null 2>&1 || die "docker is not on PATH."

sub="${1:-}"
if [ $# -gt 0 ]; then
  shift
fi
case "$sub" in
  up) cmd_up "$@" ;;
  rebuild) cmd_rebuild "$@" ;;
  open) cmd_open ;;
  shell) cmd_shell ;;
  stop) cmd_stop ;;
  status) cmd_status ;;
  reset-vscode-server) cmd_reset_vscode_server ;;
  *)
    sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
    [ -z "$sub" ] || exit 1
    ;;
esac
