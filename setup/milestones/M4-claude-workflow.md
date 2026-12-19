# M4 — Claude workflow

**Goal:** In the VS Code chat the owner can create and change projects. Claude runs the feedback loop autonomously (max 5 rounds) and commits each iteration (spec §10).

## Tasks
1. Write the full `CLAUDE.md` (outline spec §10.1). Keep it concise. Link to the spec and skills instead of duplicating them.
2. Skills: `cad-new`, `cad-apply`, `cad-build`, `cad-review`, `cad-toolchain` (spec §10.2). Each skill: when to use it, exact steps, what to report back, failure handling.
3. Requests mechanism: `requests/<ts>-<slug>.md` with front matter (`status: pending|done`, `source: web|chat`, `summary`). `cad-apply` processes pending requests and marks them done with a result summary.
4. Feedback loop per spec §10.3, including commit conventions, the `wip:` fallback after 5 rounds, and changelog entries.
5. Dry runs: let Claude create two new projects from scratch through `/cad-new`, using text + an inbox photo (e.g. "cable clip for 6 mm cable, screw-mounted" and "wall hook for a 2 kg bag"). Then apply one change request each.

## Acceptance criteria
- [x] `/cad-new` with a short description + inbox photo produces a complete project (all files per §8.1) and a green or clearly reported build within ≤ 5 rounds.
- [x] `/cad-apply` processes a pending request, updates requirements, rebuilds, commits once per iteration with the correct message format, and marks the request done.
- [x] Claude looks at the renders (Read PNG) during the loop. Visible in the transcript.
- [x] No push and no project deletion happened. Hook blocks are covered by tests.
- [x] `/cad-review` produces a useful review without editing files.

Status (2026-12-19): owner review passed; all criteria met (decisions D-031 to D-034).
