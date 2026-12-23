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
#   .devcontainer/container.sh logs [N]            the last N (6) Dev Containers sessions of VS Code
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

LOG_WIDTH=220 # long log lines (one holds the whole host environment) are cut to this
LOG_SHOWN=6   # at most this many pauses / slow steps / errors per session
# Lines a connected, idle session writes all the time: not what a hang waits for.
LOG_NOISE='Extensions cache, remote removals|Port forwarding|is not compatible with Code|has reconnected|/node -e|^\[[^]]*\] Exit code [0-9]+$'

# Pauses of MIN seconds or more between two timestamped lines of a Dev Containers log
# ("[2026-12-23T10:47:34.837Z] ..."): the line before a pause is what VS Code waited for.
log_pauses() {
  grep -v -E "$LOG_NOISE" "$2" | awk -v min="$1" -v w="$LOG_WIDTH" -v n="$LOG_SHOWN" '
    substr($0, 1, 1) == "[" && substr($0, 12, 1) == "T" {
      t = substr($0, 13, 2) * 3600 + substr($0, 16, 2) * 60 + substr($0, 19, 6)
      if (seen && t - last >= min && shown++ < n) {
        printf "   %d s pause after: %s\n            then: %s\n", t - last, substr(prev, 1, w), substr($0, 1, w)
      }
      last = t; prev = $0; seen = 1
    }'
}

# Steps the log times itself ("Stop (12345 ms): ...") that took MIN ms or more.
log_slow_steps() {
  grep -v -E "$LOG_NOISE" "$2" | awk -v min="$1" -v w="$LOG_WIDTH" -v n="$LOG_SHOWN" '
    match($0, /Stop \([0-9]+ ms\)/) {
      if (substr($0, RSTART + 6, RLENGTH - 10) + 0 >= min && shown++ < n) print "   " substr($0, 1, w)
    }'
}

cmd_logs() {
  # VS Code writes the Dev Containers extension's logs per window on the host (D-063):
  # remoteContainers-*.log is the main log of one window session (build, container start,
  # server install, connect: where a rebuild or reconnect hangs); shutdownMonitor-*.log says
  # when VS Code stopped a container because the window that used it closed.
  local dirs=("$HOME/.config/Code/logs" "$HOME/.config/Code - Insiders/logs"
    "$HOME/Library/Application Support/Code/logs")
  local files=() mains=() monitors=() d f i
  for d in "${dirs[@]}"; do
    [ -d "$d" ] || continue
    while IFS= read -r f; do
      files+=("$f")
    done < <(find "$d" -path '*ms-vscode-remote.remote-containers*' -name '*.log' -mtime -3 2>/dev/null)
  done
  [ "${#files[@]}" -gt 0 ] || die "no Dev Containers log of the last 3 days under ${dirs[*]}."
  while IFS= read -r f; do # newest first
    case "${f##*/}" in
      remoteContainers-*) mains+=("$f") ;;
      shutdownMonitor-*) monitors+=("$f") ;;
    esac
  done < <(ls -t "${files[@]}")
  [ "${#mains[@]}" -gt 0 ] || die "no remoteContainers-*.log (the main log) of the last 3 days."

  # The newest N sessions (default 6), oldest first: a rebuild is one session, each reload
  # or reconnect another.
  local want="${1:-6}"
  [[ "$want" =~ ^[0-9]+$ ]] || die "logs takes a number of sessions, e.g. 'logs 10'."
  local shown=$((${#mains[@]} < want ? ${#mains[@]} : want))
  for ((i = shown - 1; i >= 0; i--)); do
    f="${mains[$i]}"
    echo "== ${f#"$HOME"/}"
    echo "   from $(head -1 "$f" | cut -c2-25) to $(grep '^\[' "$f" | tail -1 | cut -c2-25) (UTC)"
    echo "   pauses of 20 s or more:"
    log_pauses 20 "$f"
    echo "   steps that took 5 s or more:"
    log_slow_steps 5000 "$f"
    echo "   errors and rebuild/config messages:"
    grep -i -E 'error|rebuild|changed|timed? ?out|exit code [1-9]' "$f" | grep -v -E "$LOG_NOISE" |
      grep -v '"type":"configure"' | cut -c1-"$LOG_WIDTH" | sed 's/^/   /' | head -"$LOG_SHOWN" || true
  done
  echo "== last 25 lines of the newest session:"
  tail -25 "${mains[0]}" | cut -c1-"$LOG_WIDTH"
  if [ "${#monitors[@]}" -gt 0 ]; then
    echo "== containers VS Code stopped after a window closed (shutdownMonitor, last 3 days):"
    grep -h -E 'Received message: \[\{"type":"cleanup"|Run: docker stop' "${monitors[@]}" |
      cut -c1-120 | sort | tail -16 || true
  fi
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

sub="${1:-}"
if [ $# -gt 0 ]; then
  shift
fi
case "$sub" in
  logs | open | "") ;;
  *) command -v docker >/dev/null 2>&1 || die "docker is not on PATH." ;;
esac
case "$sub" in
  logs) cmd_logs "$@" ;;
  up) cmd_up "$@" ;;
  rebuild) cmd_rebuild "$@" ;;
  open) cmd_open ;;
  shell) cmd_shell ;;
  stop) cmd_stop ;;
  status) cmd_status ;;
  reset-vscode-server) cmd_reset_vscode_server ;;
  *)
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
    [ -z "$sub" ] || exit 1
    ;;
esac
