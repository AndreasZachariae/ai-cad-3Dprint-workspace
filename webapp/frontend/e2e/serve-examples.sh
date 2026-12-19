#!/usr/bin/env bash
# Started by playwright.config.ts: copies the mounting-plate golden example into a temporary
# projects folder, builds it, and serves that folder with `cad serve` (built frontend).
set -euo pipefail
dir="$1"
port="$2"
repo="$(cd "$(dirname "$0")/../../.." && pwd)"

mkdir -p "$dir"
cp -r "$repo/examples/mounting-plate" "$dir/"
cad build "$dir/mounting-plate" >/dev/null
exec cad serve --projects-dir "$dir" --port "$port" --host 127.0.0.1 --log-level warning
