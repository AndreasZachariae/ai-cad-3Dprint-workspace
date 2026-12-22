---
name: cad-new
description: Create a new CAD project in projects/<slug>/ from a description in the chat and the files in inbox/, write its requirements, then model it with the feedback loop (max 5 rounds) and record iteration 1 in changelog.md. Use whenever the owner asks for a new part, model, design or project, in any wording ("make me a cable clip", "create a new model of ...", "I need a holder for ...", "design a ..."), and no project for it exists yet.
argument-hint: <name or description of the part>
---

# /cad-new — new project from a description and inbox files

Input from the owner: $ARGUMENTS

Follow `CLAUDE.md` (feedback loop and "gather little" in section 3, conventions in section 4,
git in section 7). This skill adds the steps before and after the loop.

## 1. Check the ground

1. If the session start reported "Toolchain out of sync", stop and tell the owner to run
   `/cad-toolchain` first.
2. In one message: `ls -la inbox/`, `cad list` (do not reuse an existing slug or duplicate a
   project) and Read `docs/model-api.md` (the whole
   `model.py`/`project.yaml` API on one page: do not read `cadlib/` sources or other
   projects for it).
3. The inbox files will be moved into the new project. If the owner pasted images into the
   chat instead, say that they are not files (CLAUDE.md section 8) and ask them to drop the
   files into `inbox/`. Continue without them only if the owner says so.
4. Look at every inbox file before deciding anything: Read each image (all in one message);
   for STEP/STL references note the file name (they become `input/refs/` and can be loaded
   with `cadlib.project.load_ref`). Write down what each photo shows and any dimensions you
   can read from it, and what scale reference it has (ruler, coin, known object).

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
   `cad new <slug> --name "<Name>" --purpose "<one paragraph>" --material <M> --words "<the
   owner's request, verbatim>" --from-inbox` (`--from-inbox` only when inbox has files).
   `--words` quotes the owner's words in `requirements.md`. Check the moved files in its
   output.
2. Read `project.yaml`, `requirements.md` and `model.py` of the scaffold (one message; they
   are short, and Edit/Write need the Read).
3. `requirements.md` (append-only): if there were inbox files, append one line per file with
   what it shows and the dimensions you read from it, so later runs need not open the
   photos again. Never rewrite existing text.
4. `project.yaml`: set `status: in-progress` and write structured requirements `R1, R2, ...`:
   - one requirement per testable statement; `kind` from dimension | fit | load | feature |
     constraint | note; `added:` today; `source: user` for what the owner said,
     `source: claude` for assumptions and design decisions the owner should confirm;
   - `text`: concise but complete (CLAUDE.md section 2): what must hold and its numbers
     ("Fits a 6 mm cable", "Tilted 30° (15–45°)"), plus each assumption the owner must
     judge ("controller size assumed, not measured"). No filler, arithmetic or parameter
     names; usually one sentence, at most two or three;
   - a machine `check:` wherever possible (types and fields: `docs/model-api.md`;
     `measure:` values come from `measures()` in model.py). A `load` requirement gets
     `{type: load, force_N, safety_factor}` and an `analysis()` load case. Use
     `print_rules.yaml` clearances for fits;
   - a requirement that cannot be checked by geometry stays without `check`; you will set its
     declared `status` and `evidence` at the end of the loop.
   - `print.orientation: {<part>: auto}` unless the owner asked for something specific.
5. Replace the placeholder `model.py` (Write the whole file), following the contract in
   `docs/model-api.md`: module docstring (`"""<Name> — <purpose>. Units: mm."""` plus design
   coordinates: where the wall/floor is, which axis points where), `Params`, `build()`,
   `measures()` for the checks, `critical_dims()` for fit and hole dimensions and one
   dimension per length parameter, each with `param="<field>"` (the owner sees in the web
   viewer which line a slider moves), `analysis()` for load requirements. Check unfamiliar
   build123d calls with the `build123d-reference` skill.

## 4. Run the feedback loop

CLAUDE.md section 3, at most 5 rounds. Each round: `cad build <slug>`, read the summary,
**Read the review sheet** (`output/renders/<part>_sheet.png`: all views and the print
orientation with overhangs in red) and compare it with the inbox photos. Say in one line
per round what you saw and what you change next.

Before the final build, set the declared `status`/`evidence` in `project.yaml` for
requirements without a check (e.g. `met` + "rounded edges r=1 on all outside edges, see
model.py `edge_round`"), so the final report is complete.

## 5. Finish the iteration

1. `cad changelog <slug> --summary "<what was made>" --rounds <N> --note "<key decision>" ...`
   (`--wip` after 5 rounds without success). It formats `model.py` (no rebuild needed) and
   lists lint findings: fix them only if the project is tracked (then build again). If it
   refuses, fix what it names (usually: rebuild after the last edit) — do not use `--force`
   to skip a real problem.
2. Commit only if `cad changelog` says the project is tracked by git (only
   `projects/example-*` are; the others stay on the owner's machine): then
   `git status --short projects/<slug>` (only text files should show),
   `git add projects/<slug>` and `git commit -m "<message printed by cad changelog>"`.
   Otherwise say in the reply that nothing was committed.
3. Reply to the owner (CLAUDE.md section 3 step 7): what was built, key dimensions, material /
   printer / orientation and why, mass, requirement table (met / violated / unverifiable),
   the `source: claude` requirements to confirm, where support is needed, warnings left and
   why, and the next step (print a test, or `/cad-apply <slug>` with changes).

## Failure handling

- `cad new` refuses an existing slug: pick another slug or ask whether to `/cad-apply` the
  existing project instead. Never delete or overwrite a project.
- The build keeps failing on the same error after two rounds: simplify the feature (e.g. a
  chamfer instead of a fillet), check the API in the offline docs, or use build123d-mcp to
  build the feature step by step. Note it in the changelog.
- 5 rounds used: stop, `cad changelog --wip` (and commit if tracked), list the blockers with options for the owner.
- Never push, never delete project folders, never edit input files.
