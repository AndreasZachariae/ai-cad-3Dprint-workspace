---
name: cad-new
description: Create a new CAD project in projects/<slug>/ from a description in the chat and the files in inbox/, write its requirements, then model it with the feedback loop (max 5 rounds) and record iteration 1 in changelog.md. Use whenever the owner asks for a new part, model, design or project, in any wording ("make me a cable clip", "create a new model of ...", "I need a holder for ...", "design a ..."), and no project for it exists yet.
argument-hint: <name or description of the part>
---

# /cad-new — new project from a description and inbox files

Input from the owner: $ARGUMENTS

Follow `CLAUDE.md` (feedback loop in section 3, conventions in section 4, git in section 7).
This skill adds the steps before and after the loop.

## 1. Check the ground

1. If the session start reported "Toolchain out of sync", stop and tell the owner to run
   `/cad-toolchain` first.
2. `ls -la inbox/` — these files will be moved into the new project. If the owner pasted
   images into the chat instead, say that they are not files (CLAUDE.md section 8) and ask
   them to drop the files into `inbox/`. Continue without them only if the owner says so.
3. Look at every inbox file before deciding anything: Read each image; for STEP/STL
   references note the file name (they become `input/refs/` and can be loaded with
   `cadlib.project.load_ref`). Write down what each photo shows and any dimensions you can
   read from it, and what scale reference it has (ruler, coin, known object).
4. `cad list` — do not reuse an existing slug or duplicate an existing project.

## 2. Collect the essentials

You need: **purpose**, **key dimensions** (what it attaches to or holds, sizes of mating
parts), **material** (default PLA from `config/materials.yaml`; PETG for outdoor or warm
places, ASA/ABS needs an enclosed printer), and a **load** if the part is structural (force
in N or a mass in kg → N with g = 9.81, plus where it acts).

- Ask only for what is missing **and** cannot be reasonably assumed, in one short question
  round (AskUserQuestion with concrete options). Never ask about things you can decide as a
  designer (wall thickness, fillets, screw size when only "screw-mounted" is said).
- If you cannot ask (headless run, or the owner said "just do it"), assume. Every assumption
  becomes a requirement with `source: claude` so the owner can confirm or correct it.

## 3. Scaffold and write the requirements

1. Pick a short kebab-case slug from the part name (`cable-clip`, `wall-hook`).
   `cad new <slug> --name "<Name>" --purpose "<one paragraph>" --material <M> --from-inbox`
   (`--from-inbox` only when inbox has files). Check the moved files in its output.
2. `requirements.md`: the scaffold has today's section with the purpose. Append the owner's
   request **in their own words** (quote the chat text), and one line per inbox file with
   what it shows. Never rewrite existing text (append-only).
3. `project.yaml`: set `status: in-progress` and write structured requirements `R1, R2, ...`:
   - one requirement per testable statement; `kind` from dimension | fit | load | feature |
     constraint | note; `added:` today; `source: user` for what the owner said,
     `source: claude` for assumptions and design decisions the owner should confirm;
   - `text`: concise but complete (CLAUDE.md section 2): what must hold and its numbers
     ("Fits a 6 mm cable", "Tilted 30° (15–45°)"), plus each assumption the owner must
     judge ("controller size assumed, not measured"). No filler, arithmetic or parameter
     names; usually one sentence, at most two or three;
   - a machine `check:` wherever possible (D-024 types; `measure:` values come from
     `measures()` in model.py). A `load` requirement gets `{type: load, force_N, safety_factor}`
     and an `analysis()` load case. Use `print_rules.yaml` clearances for fits;
   - a requirement that cannot be checked by geometry stays without `check`; you will set its
     declared `status` and `evidence` at the end of the loop.
   - `print.orientation: {<part>: auto}` unless the owner asked for something specific.
4. Replace the placeholder `model.py`: module docstring (`"""<Name> — <purpose>. Units: mm."""`
   plus design coordinates: where the wall/floor is, which axis points where), `Params`,
   `build()`, `measures()` for the checks, `critical_dims()` for fit and hole dimensions and
   one dimension per length parameter, each with `param="<field>"` (the owner sees in the web
   viewer which line a slider moves; `examples/mounting-plate`), `analysis()` for load
   requirements. Copy patterns from `examples/*/model.py`. Check
   unfamiliar build123d calls with the `build123d-reference` skill.

## 4. Run the feedback loop

CLAUDE.md section 3, at most 5 rounds. Each round: `cad build <slug>`, read the summary and
`report.md`, **Read the renders** (`output/renders/<part>_iso.png`, `<part>_print.png`, and
the views that show the feature you changed) and compare them with the inbox photos. Say in
one line per round what you saw and what you change next.

Before the final build, set the declared `status`/`evidence` in `project.yaml` for
requirements without a check (e.g. `met` + "rounded edges r=1 on all outside edges, see
model.py `edge_round`"), so the final report is complete.
Then run `ruff format projects/<slug>/model.py` and `ruff check --fix projects/<slug>/model.py` (CI fails on unformatted code; the final build must come after this, or `cad changelog` sees a stale report).

## 5. Finish the iteration

1. `cad changelog <slug> --summary "<what was made>" --rounds <N> --note "<key decision>" ...`
   (`--wip` after 5 rounds without success). If it refuses, fix what it names (usually:
   rebuild after the last edit) — do not use `--force` to skip a real problem.
2. Commit only if git tracks the project. Projects are gitignored (they stay on the owner's
   machine) except `projects/example-*`: `git check-ignore -q projects/<slug>` succeeds →
   no commit, say so in the reply. Otherwise: `git status --short projects/<slug>` (only text
   files should show), `git add projects/<slug>` and
   `git commit -m "<message printed by cad changelog>"`.
4. Reply to the owner (CLAUDE.md section 3 step 7): what was built, key dimensions, material /
   printer / orientation and why, mass, requirement table (met / violated / unverifiable),
   the `source: claude` requirements to confirm, warnings left and why, and the next step
   (print a test, or `/cad-apply <slug>` with changes).

## Failure handling

- `cad new` refuses an existing slug: pick another slug or ask whether to `/cad-apply` the
  existing project instead. Never delete or overwrite a project.
- The build keeps failing on the same error after two rounds: simplify the feature (e.g. a
  chamfer instead of a fillet), check the API in the offline docs, or use build123d-mcp to
  build the feature step by step. Note it in the changelog.
- 5 rounds used: stop, `cad changelog --wip` (and commit if tracked), list the blockers with options for the owner.
- Never push, never delete project folders, never edit input files.
