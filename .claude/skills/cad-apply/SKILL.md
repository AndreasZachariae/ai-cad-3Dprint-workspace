---
name: cad-apply
description: Apply changes to an existing CAD project. Processes every pending change request in projects/<slug>/requests/, the owner's answers to Claude's questions and any instruction given in the chat, updates the requirements, edits model.py, runs the feedback loop (max 5 rounds), marks the requests done and records one iteration in changelog.md (a commit only for a project git tracks). Use whenever the owner asks to change, fix, improve or resize an existing project ("make the clip wider", "the hole is too small"), or after edits in the web UI.
argument-hint: <slug> [change instruction]
---

# /cad-apply — process change requests for a project

Arguments: $ARGUMENTS

The first word is the project slug; anything after it is a change instruction from the chat.
Follow `CLAUDE.md` (design facts, workspace context and the feedback loop in section 3, git
in section 7). Order: **gather the facts yourself → ask the owner what is still open → build.**

## 1. Find the project and the work

1. If the session start reported "Toolchain out of sync", stop: `/cad-toolchain` first.
2. If there is a chat instruction, record it first so every change is traceable:
   `cad request add <slug> "<one-line summary>" --body "<the owner's words, verbatim>"`. It
   also appends the words to `requirements.md`. No slug, or "no project found": run
   `cad list` and ask which project is meant (headless: stop and report). Never create a
   project here (`/cad-new`).
3. `cad status <slug>` (in the same message as step 2, chained with `&&`, or alone): the
   settings, input files, last build, unmet and proposed requirements, **every pending
   request with its full text**, Claude's questions (open ones, and **answered ones with
   every answer**), the newest changelog entry, whether git tracks the project, and whether
   this is a headless web UI run. No pending request and no answered question set: say that
   there is nothing to apply and stop (no build, no commit). An open set the owner has not
   answered: do not ask it again; go on with what does not depend on it, or stop and say
   which answers are missing.
4. If it says `model.py` or `project.yaml` changed after the last build, those may be the
   owner's work in progress (or the web UI's requirement edits behind a request): keep them,
   build on them, and mention them in the reply. Never revert them.

## 2. Understand the current state

In one message, Read `model.py`, `project.yaml`, every file a request lists ("Files added
with this request": photos and reference files the owner attached in the web UI's change
dialog) and the photos in `input/images/` only when a request refers to them. If the change
needs a `cadlib` helper the model does not use yet (screws, inserts, load cases, check
types), Read `docs/model-api.md` (not the `cadlib/` sources). `cad status` names the review
sheet of the last build; Read it to see the current shape (no `output/` yet: `cad build
<slug>` first, which is not a round). Do not read `requirements.md`, `changelog.md`,
`report.md` or the request files: `cad status` already gave what matters.

**New facts a change needs** (a new mating part, a photo with a size, a product the owner
names): gather them as in `/cad-new` step 2 before editing: `cad ref <slug> <file> --plot`
for reference files, `cad photo` for photos (perspective first: `--find-rect`, `--plane ...
--rectify`, then `--crop`/`--seg` in mm; a ruler or caliper in the photo is a `--ref`;
Read the `-check.png` and keep decisive values with `--save <name>`), the web for
datasheets and standards. Another
project the owner refers to: `cad status <its slug>` (listed under "other projects
mentioned"). Still open and decisive: ask (step 3).

## 3. Update the requirements

For each pending request, oldest first:

- `requirements.md` is append-only and already has the owner's words (`cad request add` and
  the web UI write them). Append only what is missing, under `## <today> — request <file>`.
- `project.yaml`: add new requirements with the next free id (count archived ones too; ids
  are never reused), change `text`/`check` of the ones the request changes, set
  `status: archived` for removed ones (never delete them). A requirement the owner confirms
  gets `source: user`. Write `text` concise but complete (CLAUDE.md section 2): every number
  and assumption the owner needs to judge it, no filler; the owner's long request text
  belongs in `requirements.md`, not in `text`.
- Answered questions (`cad status`): what the owner measured or decided becomes a
  requirement (or changes one) with `source: user`; a remark instead of a value ("cannot
  measure") means: use your estimate and say so.
- A request that contradicts another requirement or is physically impossible, or a value
  that decides the fit and that you cannot get yourself: ask the owner with one question
  set (`docs/questions.md`: draft in `projects/<slug>/output/scratch/questions.yaml`, then
  `cad questions add <slug> <draft>`), with your estimate or recommendation. Headless: then
  stop (no build, no changelog; the requests stay pending) and say in the reply what you
  found and what you wait for. Chat: ask in the chat as well (AskUserQuestion for
  decisions) and record the answers with `cad questions answer`. Fully ambiguous details
  you can decide as a designer: decide and add a `source: claude` requirement.
- Params the owner changed with web UI sliders are in `project.yaml` `params:` (`cad status`
  lists them). Keep them unless a request says otherwise; if a new default in `model.py`
  makes an override pointless, say so in the reply instead of removing it silently.

## 4. Change the model and run the feedback loop

**First model** (a web UI project: the request "Create the first model" and a `model.py` that
is still the scaffold's placeholder box): Read `docs/model-api.md`, look at every file in
`input/` (all photos in one message), gather the facts and ask what is still open (as in
`/cad-new` step 2: `cad ref --plot` for each reference file, `cad photo` to scale the photos,
the web for named products and standards; then one question set, and in a headless run stop
there), then:
- `requirements.md`: append one line per input file with what it shows and the dimensions
  you read from it (later runs then need not open the photos again);
- `project.yaml`: `status: in-progress`, `print.orientation: {<part>: auto}`, and
  structured requirements (the owner's are already there: keep their ids). One per
  testable statement; `kind` dimension | fit | load | feature | constraint | note; `added:`
  today; `source: claude` for your assumptions and design decisions; `text` concise but
  complete (CLAUDE.md section 2); a machine `check:` wherever possible (types and fields:
  `docs/model-api.md`; a `load` requirement gets `{type: load, force_N, safety_factor}` and
  an `analysis()` case; fits use the `print_rules.yaml` clearances). One without a check
  gets its declared `status` and `evidence` at the end of the loop;
- write `model.py` from scratch with the contract in `docs/model-api.md` (docstring with the
  design coordinates, `Params`, `build()`, `measures()`, `critical_dims()` with
  `param="<field>"` per length parameter, `analysis()` for loads);
then continue here.

Edit `model.py` (params first: prefer changing or adding a `Param` over new literals), then
the loop from CLAUDE.md section 3, at most 5 rounds: `cad build <slug>`, read the summary,
**Read the review sheet** (`output/renders/<part>_sheet.png`) and compare it with the
request and the photos. Also re-check requirements the change could break (fits, loads,
printer size): the summary lists every requirement that is not met. Before the final build,
update declared `status` / `evidence` of unchecked requirements.

## 5. Finish the iteration

1. For each request you handled (several chained with `&&` in one call):
   `cad request done <slug> <file> --result "<what changed, with the new values>"`, and for
   each answered question set you used:
   `cad questions done <slug> <file> --result "<value → what it set>"`.
   A request you could not do (contradiction, impossible): mark it done only if the result
   explains why and the owner has an answer to act on; leave it pending if it still needs work.
2. `cad changelog <slug> --summary "<the change>" --rounds <N> --note ...` (`--wip` after 5
   rounds without success). It lists the requests marked done for this iteration, formats
   `model.py` (no rebuild needed) and prints lint findings (fix them only for a tracked
   project, then build again).
3. Commit only if `cad changelog` says git tracks the project: `git status --short
   projects/<slug>` (text files only), `git add projects/<slug>`,
   `git commit -m "<message printed by cad changelog>"`. One commit for all requests of this
   run. A local project: no commit; say so in the reply.
4. Reply: per request, what changed (old → new values); requirement status; where support
   is needed; open points and proposed requirements; the sources of new sizes (measured,
   photo, datasheet, assumed); anything left pending and why. Values you still need from the
   owner go into a question set, not into a table in the reply.

## Headless runs

The web UI runs `claude -p "/cad-apply <slug>"` (spec §10.4); `cad status` then says
"headless web UI run". Nobody can answer in the chat there (no AskUserQuestion): ask only
with `cad questions add`, which the web UI shows as a form, and stop; the owner's answers
start the next run. Everything else the owner needs goes into the final reply and the
request results.

Nobody can approve a permission prompt either: a command outside the allow list in
`.claude/settings.json` is refused. Stay in the repository root (use paths like
`projects/<slug>/model.py`; never `cd` into the project) and run git as plain
`git status`, `git add projects/<slug>`, `git commit -m ...`: `cd <dir> && git ...` and
`git -C <dir> ...` are refused in a headless run.

## Failure handling

As in `/cad-new`: two failed rounds on one error → simplify or build it step by step with
build123d-mcp; 5 rounds → `cad changelog --wip` (commit if tracked) with blockers and options. Never push, never delete
project folders, never edit input files, never touch other projects.
