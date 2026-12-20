# M6 — Web backend

**Goal:** FastAPI backend per spec §13.1, §13.3, §13.4, including headless Claude runs.

## Tasks
1. FastAPI app in `webapp/backend`, started by `cad serve` (serves the built frontend from `webapp/frontend/dist`, API under `/api`).
2. Endpoints per §13.4 with pydantic models shared with `cadlib.schema`. Traversal-safe file serving. Uploads with type detection and thumbnails.
3. Requirement/print/param changes write `project.yaml`, append to `requirements.md` and create `requests/*` entries (spec §13.3).
4. Rebuild endpoint (runs `cadlib.build` in a worker, progress via SSE). Only one build per project at a time.
5. `watchfiles` on `projects/` → SSE `project_changed` (debounced).
6. Claude runs: spawn `claude -p "/cad-apply <slug>" --output-format stream-json --verbose --permission-mode acceptEdits --max-turns N` (**VERIFY** flags); parse the stream into condensed log events; lock per project + global; cancel (SIGTERM → SIGKILL); store the run log under `projects/<slug>/output/runs/`.
7. API tests (pytest + httpx), including the traversal attack cases.

## Acceptance criteria
- [x] All endpoints are tested. Creating a project via the API produces the same structure as `cad new`.
- [x] Editing `model.py` on disk triggers an SSE event within ~1 s.
- [x] A headless Claude run started via the API processes a pending request end to end, streams its log, and can be cancelled.
- [x] Path traversal attempts return 400/404.

Status (2026-12-20): owner review passed; all criteria met. Implemented 2026-12-19. Decisions D-036 to D-040;
tests `tests/test_web_api.py`, `tests/test_web_units.py`; real headless run and cancel:
`setup/m6-evidence/` (D-038).
