# ai-cad-3Dprint-workspace

A monorepo for small, parametric CAD projects for FDM 3D printing, written with
[build123d](https://github.com/gumyr/build123d) and iterated by
[Claude Code](https://code.claude.com). For each project you describe the part (text,
photos, reference files, dimensions, loads, print preferences). Claude writes a
parametric build123d script and runs a build → render → measure → check → fix loop
until the requirements are met. The outputs are print-ready STL, editable STEP, a
technical drawing (SVG) and a report.

> **Status:** under construction (milestone M0). See `setup/spec.md` for the full design.

## Host requirements

- Linux (other hosts may work, but are untested)
- [Docker Engine](https://docs.docker.com/engine/install/)
- [VS Code](https://code.visualstudio.com/) with the
  [Dev Containers](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
  extension
- A Claude subscription (Pro/Max) or another Claude Code login

Nothing else is installed on the host. Python, Node, uv, Claude Code and all CAD
libraries live in the devcontainer.

## First start

1. Clone the repo and open the folder in VS Code.
2. Run **Dev Containers: Reopen in Container** (or click the remote indicator in the
   bottom-left corner). The first build takes a few minutes.
3. In the container terminal, run `claude` once and log in. The login is stored in a
   Docker volume and survives container rebuilds.
4. Check the toolchain: `cad doctor`.

## Safety rules for Claude

Claude Code runs with hooks (`.claude/hooks/guard_bash.py`) that it cannot talk around.
They block every command outside the container, all `git push` / PR creation, and the
deletion or moving of project folders. Pushing is always done by you.

## Privacy

This repository is public. Everything committed under `projects/` (requirements,
`model.py`, reports) is public too. Photos and reference files in `projects/*/input/`
are gitignored and stay on your machine, so back them up separately.

## License

[MIT](LICENSE)
