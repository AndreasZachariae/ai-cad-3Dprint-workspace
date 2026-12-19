# ai-cad-3Dprint-workspace

A monorepo for small, parametric CAD projects for FDM 3D printing, written with
[build123d](https://github.com/gumyr/build123d) and iterated by
[Claude Code](https://code.claude.com). For each project you describe the part (text,
photos, reference files, dimensions, loads, print preferences). Claude writes a
parametric build123d script and runs a build → render → measure → check → fix loop
until the requirements are met. The outputs are print-ready STL, editable STEP, a
technical drawing (SVG) and a report.

> **Status:** under construction (milestone M5: VS Code integration). See `setup/spec.md`
> for the full design.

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

## Working with projects

Every project lives in `projects/<slug>/` (spec §8): `project.yaml` (metadata, print
settings, requirements), `model.py` (the parametric build123d script), `requirements.md`,
`changelog.md`, `input/` (photos and reference files, not in git) and `output/`
(generated, not in git).

```bash
cad new shelf-bracket --purpose "Holds a 16 mm shelf board" --material PETG
cad new cable-clip --from-inbox      # moves the files in inbox/ into input/
cad build shelf-bracket              # model.py → STEP, STL, renders, viewer scene, checks, report
cad build shelf-bracket --param wall_thickness=5
cad check shelf-bracket              # checks only, on the existing output/ files
cad render shelf-bracket --views iso,print
cad report shelf-bracket             # rewrite report.md from output/report.json
cad list                             # all projects with their last build result
```

A project argument can also be a path, e.g. `cad build examples/mounting-plate`.
Add `--json` for machine-readable output. Exit codes: 0 ok, 1 checks failed, 2 build failed.

Printers, materials and print rules are in `config/` and can be edited. Material values come
from the Bambu Lab data sheets (each value has its source).

## Working in VS Code

After **Reopen in Container**, the status bar has four buttons
(the Task Buttons extension runs the tasks in `.vscode/tasks.json`):

| Button | Runs | Acts on |
|---|---|---|
| **Web UI** | `cad serve` | the web app on port 8765 (backend now; the UI arrives in M7) |
| **Build Model** | `cad build <project>` | the project of the active editor file |
| **Preview** | `cad preview <project>` | the project of the active editor file |
| **Doctor** | `cad doctor` | the toolchain |

"The project of the active file" means any file inside `projects/<slug>/` or
`examples/<name>/`: `model.py`, `project.yaml`, `report.md`, a render in `output/`, ...
If the active file is outside every project (a note in `setup/`, a screenshot), Build Model
and Preview use the most recently changed project and say so in the terminal. With no editor
open at all, VS Code cannot start them ("Please open an editor").
**Ctrl+Shift+B** also runs Build Model, and **Tasks: Run Task** lists all four.

**3D preview (OCP CAD Viewer).** Opening a `model.py` opens the viewer by itself. Then
either press **Preview**, or run the file (**Run Python File**, ▷ at the top right): its
`if __name__ == "__main__":` block calls `cadlib.preview.show_project(__file__)`. The viewer
shows each part once, as assembled, plus two groups you can switch off in its tree:

- `refs`: the reference geometry from `input/refs/`, ghosted;
- `printer`: the bed and build volume of the printer `cad build` chooses, under the parts.

The terminal lists each part's print orientation; `output/renders/<part>_print.png` shows it
(after Build Model). The preview runs `model.py` with the parameters from `project.yaml` and
writes nothing. From a terminal: `cad preview <project> --param width=60 --no-bed --no-refs`.

![VS Code: status bar buttons (bottom), OCP CAD Viewer with the part and the printer group (right)](setup/m5-evidence/vscode-preview.png)

Settings that come with the workspace (`.vscode/settings.json`): the container venv as
interpreter, Ruff formatting on save (the same Ruff version as the CLI), dark viewer theme
with a grid on the bed plane (all units are mm). Extension versions are pinned in
`.devcontainer/devcontainer.json` (they must run on VS Code 1.98), and `cad doctor` checks them,
including that OCP CAD Viewer matches the `ocp_vscode` library.

## Web app (backend)

`cad serve` (or the **Web UI** button) starts the web app on <http://localhost:8765>. VS Code
forwards the port from the container to `localhost` on the host only. The browser UI arrives
in M7; until then `/` says so and the API is live: interactive docs at
<http://localhost:8765/docs>, the project list at `/api/projects`, live events at
`/api/events`.

The web app works on the same files as the chat. Every edit from it is traceable:

- A requirement change (add, edit, confirm, archive), or a change of purpose or print settings,
  writes `project.yaml` (only the changed lines), adds a dated `— web UI` section to
  `requirements.md`, and creates a pending `requests/*.md` with `source: web`.
- Parameter overrides (sliders), the project name and its status only change `project.yaml`:
  **Rebuild** runs `cad build` with them; no Claude needed.
- **Apply changes with Claude** runs `claude -p "/cad-apply <slug>"` headless in the container,
  streams its log and can be cancelled. Its logs are kept in `output/runs/`. Only one run at a
  time; while it runs, the project cannot be edited or rebuilt from the web app.
  Headless runs on a subscription plan draw from the separate monthly **Agent SDK credit**,
  not from the interactive limits. The alternative is to type `/cad-apply <slug>` in the
  Claude Code chat in VS Code.
- Changes made in VS Code (by you or by Claude) reach the browser within about a second.

The app has no login: it is meant for this machine only. It refuses requests whose `Host` is
not `localhost`/`127.0.0.1` and changes coming from other web sites (by their `Origin`).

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
