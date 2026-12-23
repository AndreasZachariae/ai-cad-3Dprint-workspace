---
name: cad-new
description: Create a new CAD project in projects/<slug>/ from a description in the chat and the files in inbox/, write its requirements, then model it with the feedback loop (max 5 rounds) and record iteration 1 in changelog.md. Use whenever the owner asks for a new part, model, design or project, in any wording ("make me a cable clip", "create a new model of ...", "I need a holder for ...", "design a ..."), and no project for it exists yet.
argument-hint: <name or description of the part>
---

# /cad-new — new project from a description and inbox files

Input from the owner: $ARGUMENTS

Follow `CLAUDE.md` (design facts, workspace context and the feedback loop in section 3,
conventions in section 4, git in section 7). This skill adds the steps before and after the
loop. Order: **gather the facts yourself → ask the owner what is still open → build.**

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

## 2. Gather the facts, then ask

You need: **purpose**, **key dimensions** (what it attaches to or holds, sizes of mating
parts), **material** (default PLA from `config/materials.yaml`; PETG for outdoor or warm
places, ASA/ABS needs an enclosed printer), and a **load** if the part is structural (force
in N or a mass in kg → N with g = 9.81, plus where it acts).

1. **List what the geometry depends on**: every mating size, clearance-critical length,
   position and angle, and every decision that changes the part's shape.
2. **Get each value yourself**, best source first (CLAUDE.md section 3, "Design facts"):
   - the owner's words and notes;
   - reference files (after scaffolding, step 3): `cad ref <slug> <file> --plot` gives
     bounds, bodies, sections with hole sizes and two images; to remix a printed part,
     `load_ref_solid()` gives an exact solid to cut or extend;
   - photos, **perspective first, then zoom**: `cad photo <slug> <image> --find-rect`
     draws a pixel grid and proposes rectangles (paper, card, box face) with their corners;
     pick one in the plane you measure (or read four corners of a flat rectangular face
     yourself), then `--plane x1,y1,...,x4,y4=<first side mm> --snap 10 --rectify`: the
     plane straight on with a mm grid (the other side from the focal length in EXIF).
     Zoom there with `--crop x0,y0,x1,y1` (mm) and measure with `--seg name=x1,y1,x2,y2`
     (mm). Without a rectangle in that plane: `--ref x1,y1,x2,y2=<mm> --seg ...` in photo
     pixels (same plane, square to the camera). Only points in the plane are true to
     scale. Known lengths: what the owner gave, a coin, a standard part, a datasheet, a
     ruler or caliper in the photo (crop to its scale, take two graduation marks far
     apart as `--ref`, e.g. the 10 and 90 mm marks → `=80`; a caliper's display is a
     reading, its jaws a known gap). Each `--seg` writes a check image
     (`-check.png`: the photo with the corners, reference and points used, the
     rectified grid, close-ups of every point): Read it and fix any point on a shadow,
     rounded corner or reflection. Keep a value the model depends on with
     `--save <name>` (`measurements/<name>.yaml` + `.png`, shown to the owner in the
     web UI);
   - the web: WebSearch / WebFetch for datasheets, standards (thread, socket, connector
     sizes), product pages (search the product name or model number on a label), the
     original of a remixed model. Prefer the manufacturer's drawing to a shop page.
     If web access is refused, say so in the reply and go on with the other sources.
   Keep a short list: value, source, how sure (± mm).
3. **Ask the owner what is still open and matters** (`docs/questions.md`): measurements
   where your estimate could miss the fit (often one reference length is enough: derive the
   others from the photo), and decisions only the owner can make, with your
   recommendation. One question set, usually 1–5 questions, each with the place to
   measure, the tool, why it matters, your estimate, and a marked photo when the place is
   not obvious (`cad photo ... --seg A=...` → `-marked.png`). Values you measured in a
   photo and the owner should confirm: list them in the set's `measurements: [<name>]`
   (saved with `--save`); the form shows their check images. Never ask about design
   choices (wall thickness, fillets, screw size when only "screw-mounted" is said,
   clearances, orientation): decide them.
   - Write the draft to `projects/<slug>/output/scratch/questions.yaml`, then
     `cad questions add <slug> projects/<slug>/output/scratch/questions.yaml`
     (after `cad new` in step 3 when the project does not exist yet).
   - **Headless** (`cad status` names a web UI run): stop after asking. Write
     `requirements.md` and `project.yaml` (steps 3.3–3.4) with what you know, but no
     `model.py`, no build, no changelog; reply with what you found and that you wait.
   - **Chat**: ask the same questions in the chat (AskUserQuestion for decisions; a short
     numbered list for measurements) and wait; record the answers with
     `cad questions answer <slug> <file> --set id=value ...`.
4. Nothing important open, or the owner said "just do it": assume. Every assumption becomes
   a requirement with `source: claude` (the text names it: "size assumed, not measured").
5. Answers arrive: requirements with `source: user` for what the owner measured or
   decided; then build. After the build, `cad questions done <slug> <file> --result ...`.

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

1. Mark answered question sets you used done:
   `cad questions done <slug> <file> --result "<value → what it set>"`. Then
   `cad changelog <slug> --summary "<what was made>" --rounds <N> --note "<key decision>" ...`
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
   why, the sources of the key sizes (measured, photo, datasheet, assumed), and the next
   step (print a test, or `/cad-apply <slug>` with changes). Values you still need belong in
   a question set, not in a table in the reply.

## Failure handling

- `cad new` refuses an existing slug: pick another slug or ask whether to `/cad-apply` the
  existing project instead. Never delete or overwrite a project.
- The build keeps failing on the same error after two rounds: simplify the feature (e.g. a
  chamfer instead of a fillet), check the API in the offline docs, or use build123d-mcp to
  build the feature step by step. Note it in the changelog.
- 5 rounds used: stop, `cad changelog --wip` (and commit if tracked), list the blockers with options for the owner.
- Never push, never delete project folders, never edit input files.
