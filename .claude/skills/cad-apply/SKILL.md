---
name: cad-apply
description: Apply changes to an existing CAD project. Processes every pending change request in projects/<slug>/requests/ plus any instruction given in the chat, updates the requirements, edits model.py, runs the feedback loop (max 5 rounds), marks the requests done and records one iteration in changelog.md (a commit only for a project git tracks). Use whenever the owner asks to change, fix, improve or resize an existing project ("make the clip wider", "the hole is too small"), or after edits in the web UI.
argument-hint: <slug> [change instruction]
---

# /cad-apply — process change requests for a project

Arguments: $ARGUMENTS

The first word is the project slug; anything after it is a change instruction from the chat.
Follow `CLAUDE.md` (feedback loop in section 3, git in section 7).

## 1. Find the project and the work

1. No slug, or `cad build <slug>` says "no project found": run `cad list` and ask which
   project is meant (headless: stop and report). Never create a project here (`/cad-new`).
2. If the session start reported "Toolchain out of sync", stop: `/cad-toolchain` first.
3. Changes to `model.py` or `project.yaml` that you did not make may be the owner's work in
   progress: keep them, build on them, and mention them in the reply. Never revert them.
   Projects are gitignored and stay local (except `projects/example-*`), so git shows nothing
   for them: compare `model.py` with the newest `changelog.md` entry and `report.md`. For a
   tracked project, `git status --short projects/<slug>` shows the uncommitted changes.
4. If there is a chat instruction, record it first so every change is traceable:
   `cad request add <slug> "<one-line summary>" --body "<the owner's words, verbatim>"`.
5. `cad request list <slug> --json` — the pending requests, oldest first. None: say that
   there is nothing to apply and stop (no build, no commit).

## 2. Understand the current state

Read `project.yaml`, `requirements.md`, `model.py`, the newest `changelog.md` entries and
`report.md`. **Read every file a request lists** ("Files added with this request": photos and
reference files the owner attached in the web UI's change dialog), and `input/images/` when a
request refers to the photos. Look at the current renders (`cad build <slug>` first if
`output/` is missing — that build is not a round).

## 3. Update the requirements

For each pending request, oldest first:

- `requirements.md` (append-only): add a section `## <today> — request <file name>` with
  the owner's words, **unless** the text is already there (the web UI writes it itself).
- `project.yaml`: add new requirements with the next free id (count archived ones too; ids
  are never reused), change `text`/`check` of the ones the request changes, set
  `status: archived` for removed ones (never delete them). A requirement the owner confirms
  gets `source: user`. Write `text` concise but complete (CLAUDE.md section 2): every number
  and assumption the owner needs to judge it, no filler; the owner's long request text
  belongs in `requirements.md`, not in `text`.
- A request that contradicts another requirement or is physically impossible: ask the owner
  (headless: do not guess; leave that request pending and explain in the reply). Fully
  ambiguous details you can decide as a designer: decide and add a `source: claude`
  requirement.
- Params the owner changed with web UI sliders are in `project.yaml` `params:`. Keep them
  unless a request says otherwise; if a new default in `model.py` makes an override pointless,
  say so in the reply instead of removing it silently.

## 4. Change the model and run the feedback loop

**First model** (a web UI project: the request "Create the first model" and a `model.py` that
is still the scaffold's placeholder box): do what `/cad-new` does in its steps 1.3 (look at
every file in `input/`), 3.3 (status, structured requirements with checks; the owner's
requirements are already in `project.yaml`, keep their ids) and 3.4 (write `model.py` from
scratch), then continue here.

Edit `model.py` (params first: prefer changing or adding a `Param` over new literals), then
the loop from CLAUDE.md section 3, at most 5 rounds. **Read the renders every round** and
compare them with the request and the photos. Also re-check requirements the change could
break (fits, loads, printer size). Before the final build, update declared `status` /
`evidence` of unchecked requirements. Then run `ruff format projects/<slug>/model.py` and `ruff check --fix projects/<slug>/model.py` (CI fails on unformatted code; the final build must come after this, or `cad changelog` sees a stale report).

## 5. Finish the iteration

1. For each request you handled:
   `cad request done <slug> <file> --result "<what changed, with the new values>"`.
   A request you could not do (contradiction, impossible): mark it done only if the result
   explains why and the owner has an answer to act on; leave it pending if it still needs work.
2. `cad changelog <slug> --summary "<the change>" --rounds <N> --note ...` (`--wip` after 5
   rounds without success). It lists the requests marked done for this iteration.
3. Commit only if git tracks the project: `git check-ignore -q projects/<slug>` succeeds →
   it is a local project, no commit (say so in the reply). Otherwise
   `git status --short projects/<slug>` (text files only), `git add projects/<slug>`,
   `git commit -m "<message printed by cad changelog>"`. One commit for all requests of this
   run.
4. Reply: per request, what changed (old → new values); requirement status; open points and
   proposed requirements; anything left pending and why.

## Headless runs

The web UI runs `claude -p "/cad-apply <slug>"` (spec §10.4). Nobody can answer questions
there: never ask, decide or leave pending as described above, and put everything the owner
needs into the final reply and the request results.

Nobody can approve a permission prompt either: a command outside the allow list in
`.claude/settings.json` is refused. Stay in the repository root (use paths like
`projects/<slug>/model.py`; never `cd` into the project) and run git as plain
`git check-ignore -q projects/<slug>`, `git status`, `git add projects/<slug>`, `git commit -m ...`: `cd <dir> && git ...` and
`git -C <dir> ...` are refused in a headless run.

## Failure handling

As in `/cad-new`: two failed rounds on one error → simplify or build it step by step with
build123d-mcp; 5 rounds → `cad changelog --wip` (commit if tracked) with blockers and options. Never push, never delete
project folders, never edit input files, never touch other projects.
