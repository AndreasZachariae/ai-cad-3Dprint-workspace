#!/usr/bin/env bash
# Fetch the Anthropic reference firewall script (optional, disabled by default; spec §11).
#
# The script is NOT vendored into this repo: anthropics/claude-code is not
# open-source licensed ("All rights reserved"), so it may not be redistributed
# in a public MIT repo (setup/decisions.md D-005). Instead this fetches it at a
# pinned commit, verifies its SHA-256, and extends the domain allowlist for
# this repo. The result (.devcontainer/init-firewall.sh) is gitignored.
set -euo pipefail
cd "$(dirname "$0")"

COMMIT=d945a61bc6346abce607252d5667df8a3bf0461a
SHA256=d6da27a11b17bd9b1effa1d8d695e8e223c2214e85949f3afc6b6381d5327bae
URL="https://raw.githubusercontent.com/anthropics/claude-code/${COMMIT}/.devcontainer/init-firewall.sh"
EXTRA_DOMAINS="pypi.org files.pythonhosted.org"
MARKER='"update.code.visualstudio.com"; do'

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

curl -fsSL "$URL" -o "$tmp"
echo "${SHA256}  ${tmp}" | sha256sum --check --quiet -
grep -qF "$MARKER" "$tmp" || { echo "fetch-firewall: allowlist marker not found" >&2; exit 1; }

awk -v extra="$EXTRA_DOMAINS" -v url="$URL" -v marker="$MARKER" '
  NR == 1 {
    print
    print "# Fetched by .devcontainer/fetch-firewall.sh from:"
    print "#   " url
    print "# Copyright Anthropic PBC; not redistributed with this repo."
    print "# Local change: allowlist extended with " extra "."
    next
  }
  index($0, marker) {
    n = split(extra, domains, " ")
    for (i = 1; i <= n; i++) printf "    \"%s\" \\\n", domains[i]
  }
  { print }
' "$tmp" > init-firewall.sh
chmod +x init-firewall.sh
echo "fetch-firewall: wrote .devcontainer/init-firewall.sh (commit ${COMMIT:0:7}, sha256 verified)"
