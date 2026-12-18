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

## Starting and rebuilding the container

**From VS Code** (F1 / Ctrl+Shift+P):

| Goal | Command |
|---|---|
| Start and connect | **Dev Containers: Reopen in Container** |
| Rebuild after changing `.devcontainer/`, `pyproject.toml` or `uv.lock` | **Dev Containers: Rebuild Container** |
| Rebuild from scratch (no Docker layer cache) | **Dev Containers: Rebuild Without Cache and Reopen in Container** |
| Back to the host | **Dev Containers: Reopen Folder Locally** |

**From a host terminal**, with `.devcontainer/container.sh`. It drives the same container
as VS Code, so you can mix both ways:

```bash
./.devcontainer/container.sh up                  # start (builds the image the first time)
./.devcontainer/container.sh rebuild             # rebuild the image, recreate the container
./.devcontainer/container.sh rebuild --no-cache  # same, without the Docker layer cache
./.devcontainer/container.sh open                # open VS Code attached to the container
./.devcontainer/container.sh shell               # bash inside the container
./.devcontainer/container.sh stop                # stop it
./.devcontainer/container.sh status              # container state and its volumes
./.devcontainer/container.sh reset-vscode-server # drop the cached VS Code server (if broken)
```

`up`, `rebuild` and `shell` need the devcontainer CLI. The easiest way to get it is
**Dev Containers: Install devcontainer CLI** in VS Code. The script also finds that copy when
it is not on `PATH`, and it falls back to `npx @devcontainers/cli` if Node is installed.

**With plain Docker only** (no CLI): remove the container, then use **Reopen in Container**
in VS Code, which builds a new one. The volumes are kept.

```bash
docker rm -f $(docker ps -aq --filter "label=devcontainer.local_folder=$PWD")  # run in the repo root
```

**What survives a rebuild:** three Docker volumes stay in place: the Claude login
(`~/.claude`), the shell history, and the VS Code server with its extensions
(`~/.vscode-server`). The VS Code server is downloaded only once, so later reconnects are
fast. It is downloaded again only when VS Code on the host is updated, because the server
must match the host's exact VS Code version.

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
