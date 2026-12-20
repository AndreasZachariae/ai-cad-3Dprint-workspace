# ai-cad-3Dprint-workspace

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

A monorepo for small, parametric CAD projects for FDM 3D printing, written with
[build123d](https://github.com/gumyr/build123d) and iterated by
[Claude Code](https://code.claude.com). For each project you describe the part (text,
photos, reference files, dimensions, loads, print preferences). Claude writes a
parametric build123d script and runs a build → render → measure → check → fix loop
until the requirements are met. The outputs are print-ready STL, editable STEP, a
technical drawing (SVG) and a report.

You work with it in two places that share the same files: the Claude Code chat in VS Code,
and a local web app with a 3D viewer, measure tools, requirement editor and parameter
sliders.

![Web UI: project browser, project panel with requirements, 3D viewer and the log of a finished Claude run](setup/m7-evidence/13-claude-done.png)

| | |
|---|---|
| ![Print view: the part in print orientation on the printer bed, overhangs in red](setup/m7-evidence/03-shelf-bracket-print-view.png) | ![Measuring the angle between two faces in the viewer](setup/m7-evidence/05-measure-angle.png) |
| ![Technical drawing with the critical dimensions](setup/m7-evidence/07-drawing-tab.png) | ![VS Code: OCP CAD Viewer preview and the status bar buttons](setup/m5-evidence/vscode-preview.png) |

> **Status:** all milestones of [`setup/spec.md`](setup/spec.md) (M0–M8) are implemented.
> Design decisions and deviations: [`setup/decisions.md`](setup/decisions.md).

## Quick start

1. Clone the repo and open the folder in VS Code (the host needs only Docker and VS Code,
   see below).
2. **Dev Containers: Reopen in Container**. The first build takes a few minutes (CAD
   libraries, Node, Claude Code, then `uv sync`, the web frontend build and `cad doctor`).
3. In the container terminal: `claude`, and log in once (stored in a Docker volume).
4. `cad doctor`: every line should say `ok` (it prints a one-line fix for anything else).
5. `cad serve` (or the **Web UI** button in the status bar) and open
   <http://localhost:8765>. To see something right away: `cad serve --projects-dir examples`
   shows the four golden examples.
6. Start your first part in the Claude Code chat:
   `/cad-new A clip that holds three 6 mm cables under a desk, PETG` (put photos in `inbox/`
   first), or use **New project** in the web app.

## Host requirements

- Linux (other hosts may work, but are untested)
- [Docker Engine](https://docs.docker.com/engine/install/)
- [VS Code](https://code.visualstudio.com/) with the
  [Dev Containers](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
  extension
- A Claude subscription (Pro/Max) or another Claude Code login

Nothing else is installed on the host. Python, Node, uv, Claude Code and all CAD
libraries live in the devcontainer.

If `cad doctor` reports a VS Code extension with a different version than the pin (VS Code
sometimes installs or updates extensions on its own), run the `code --install-extension …`
command it prints in a VS Code terminal. Everything else it checks (Python packages, the MCP
server, off-screen rendering, skills and docs) comes from the image and `uv.lock`.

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
./.devcontainer/container.sh reset-vscode-server # drop the cached VS Code extensions (if broken)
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
(`~/.claude`), the shell history, and the VS Code extensions (`~/.vscode-server/extensions`).
The VS Code server itself (about 100 MB) is downloaded again for each new container. Caching
it too made rebuilds hang until **Developer: Reload Window** (decisions D-048).

## Working with Claude

Talk to Claude Code in the VS Code chat (inside the container). The workflow skills in
`.claude/skills/` do the repetitive parts; [`CLAUDE.md`](CLAUDE.md) holds the rules Claude
follows.

| Ask | Skill | What happens |
|---|---|---|
| "Make me a cable clip for three 6 mm cables" | `/cad-new` | new `projects/<slug>/` from your text and the files in `inbox/`, requirements written down, first model, iteration 1 committed |
| "Make the slot 1 mm wider", or edits made in the web app | `/cad-apply <slug>` | pending change requests + your instruction, model updated, iteration committed |
| "Build the bracket" | `/cad-build <slug>` | `cad build` and a summary; changes nothing |
| "What could go wrong with this part?" | `/cad-review <slug>` | an engineering review with ranked proposals; changes nothing |
| "Are the CAD libraries up to date?" | `/cad-toolchain` | `cad doctor`, versions, upgrades on request |

One **iteration** is at most five build rounds: Claude edits `model.py`, runs `cad build`,
reads the report and looks at the renders, and repeats until every requirement is met (or
explains what is still open). Then it writes `changelog.md` and makes one commit,
`<slug>: iter <n> — <summary>`. It never pushes. Requirements Claude adds on its own are
shown as *proposed* until you confirm them.

Photos pasted into the chat are not files: drop them into `inbox/` (or upload them in the
web app) so that the build, the web app and later sessions can use them.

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
| **Web UI** | `cad serve` | the web app on port 8765 |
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

## Web app

`cad serve` (or the **Web UI** button) starts the web app on <http://localhost:8765>. VS Code
forwards the port from the container to `localhost` on the host only. It has three panes you
can resize:

- **Projects** (left): projects with their parts, a status dot (green: all good, yellow:
  warnings or open requirements, red: failed checks or build, spinner: building or Claude at
  work), a filter and **New project** (name, purpose, material, printer, first requirements,
  photos and reference files; optionally "Generate the first model with Claude" right away).
- **Project** (middle): inputs (photo thumbnails with a lightbox, upload by drag and drop,
  reference files with a show/hide toggle for the viewer), requirements (status icon, evidence
  on hover, add / edit / archive, confirm a *proposed* one), print settings (printer, material,
  orientation per part with the automatic suggestion and its reason; incompatible combinations
  are flagged), parameter sliders with **Rebuild**, the status (checks, iteration, mass),
  pending change requests, **Apply changes with Claude**, **Copy cmd for VS Code** and the
  downloads (STL, STEP, SVG, zip). A small tag next to a parameter means it has a dimension
  line in the viewer; hovering the parameter highlights that line.
- **Viewer** (right): the same three-cad-viewer as OCP CAD Viewer in VS Code, with its measure
  tools (**Measure**: distance and angle between two faces, edges or vertices; **Properties**:
  one element). Design view (parts as assembled, ghosted refs) or print view (print
  orientation on the printer's bed with the build volume, overhangs in red), clipping, and a
  permanent bounding-box overlay per part. **Dims** (design view) draws the model's critical
  dimensions with the parameter that sets them ("width = 50"; "34 (gap)" when the parameter
  only drives the length); click a label to jump to its slider. With Dims off, hovering a
  parameter still shows its line. Tabs show the technical drawing (zoom with the
  wheel, drag to pan) and the renders. The Claude run log opens at the bottom.

Light or dark follows the system setting. The API has interactive docs at
<http://localhost:8765/docs>.

![Web UI: project browser, project panel, viewer with the run log of a finished Claude run](setup/m7-evidence/13-claude-done.png)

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
- Changes made in VS Code (by you or by Claude) reach the browser within about a second: a
  changed `model.py` shows a "changed after the last build" note, and every build reloads the
  viewer (the camera stays where it was).

Other commands: `cad serve --projects-dir examples` shows the golden examples instead of
`projects/` (edits there change the regression suite, so only look). `cad serve --dev` also
starts the Vite dev server with hot reload on port 5173 for work on the frontend
(`webapp/frontend`, React + TypeScript; `npm run build --prefix webapp/frontend` rebuilds what
`cad serve` serves; the container does this once when it is created).

The app has no login: it is meant for this machine only. It refuses requests whose `Host` is
not `localhost`/`127.0.0.1` and changes coming from other web sites (by their `Origin`).

## Toolchain: versions and upgrades

build123d and its ecosystem change often, and docs or skills written for another version
make Claude write broken code. So the CAD libraries (build123d, build123d-mcp, bd_warehouse,
ocp_vscode, ocp-viewer-core, ocp-tessellate, pyvista, and the drawing libraries
build123d-drafting-helpers and resvg-py), the web viewer (three-cad-viewer), the
OCP CAD Viewer extension, the vendored skills and the offline API docs in `toolchain/docs/`
are pinned **together** and recorded in `toolchain/toolchain.lock.json`.

```bash
cad doctor                   # everything installed matches the lock? (also runs at every Claude session start)
cad toolchain status         # locked, pinned and installed versions; last golden regression
cad toolchain outdated       # newer stable releases upstream (changes nothing)
# for example, once a stable build123d-mcp release accepts build123d 0.15:
cad toolchain upgrade build123d==0.15.0 build123d-mcp==<that version> --dry-run
cad toolchain upgrade build123d==0.15.0 build123d-mcp==<that version>
```

`cad toolchain upgrade` bumps the pins, re-resolves `uv.lock`, re-installs the venv (and the
npm package, if it changed), re-installs the skills, re-downloads the docs for the new
versions, builds the four golden examples against their expected results and then writes
the lock and runs `cad doctor`. If any step fails, it restores everything from a snapshot it
took first and re-syncs the venv: the toolchain stays as it was. `--dry-run` runs every step
and rolls back anyway. Without component names it tries everything at its latest stable
release. Upgrades happen only when you ask (in the chat: `/cad-toolchain upgrade`). Example
runs, including a rejected one: [`setup/m8-evidence/`](setup/m8-evidence/).

## Tests and CI

```bash
bash .github/ci.sh           # what CI runs, in the container (about 3 minutes)
pytest -q                    # unit tests, golden examples, web API, guard hook
npm run smoke --prefix webapp/frontend   # web UI smoke test (headless Chromium)
```

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) builds the
devcontainer image and runs `.github/ci.sh` in it: `uv.lock` check, Ruff, pytest, `cad build`
of every golden example (the committed reports must not change), the frontend type-check and
build, the Playwright smoke test (open a project, the viewer renders, add a requirement) and
`cad doctor`. CI never calls Claude.

## Safety rules for Claude

Claude Code runs with a hook (`.claude/hooks/guard_bash.py`) that checks every shell command
before it runs; Claude cannot talk it around. It blocks every command outside the container,
all ways to push (`git push`, aliases, `gh pr create`, API writes, ...), deleting or moving
project folders (`rm -r`, `mv`, `rsync --delete`, file operations in Python or Node, ...) and
writing into `.git/`. It also reads the scripts a command runs, and it blocks commands it
cannot verify (built at run time, or piped into a shell); Claude then runs the commands
directly. Pushing is always done by you. This is a safety net, not a sandbox:
`tests/test_guard.py` lists what it catches.

## Privacy

This repository is public. Everything committed under `projects/` (requirements in your
words, `model.py`, reports, change requests, changelogs and the commit history) is public
too. Photos and reference files in `projects/*/input/images/` and `input/refs/`, and
everything in `inbox/` and `output/`, are gitignored and stay on your machine, so back them up
separately. If some projects must stay private, keep `projects/` in a separate private
repository (for example as a git submodule) before you commit the first one.

The Claude login lives in a Docker volume on your machine, not in the repository. The web app
listens inside the container, and VS Code forwards it to `localhost` only.

## License

[MIT](LICENSE)
