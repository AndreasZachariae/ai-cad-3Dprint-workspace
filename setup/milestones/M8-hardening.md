# M8 — Hardening, docs and CI

**Goal:** A maintainable public repo with a tested upgrade path (spec §7.3, §15).

## Tasks
1. `cad toolchain upgrade` with full regression (golden examples), lock update only on success, rollback otherwise. Dry run: upgrade one component (or simulate it with a pin change) and document the result.
2. GitHub Actions CI per §15 (no Claude calls).
3. Optional: Playwright smoke test for the UI.
4. README: overview + screenshots, quick start, VS Code workflow, web UI workflow, headless-run usage note (separate Agent SDK credit on subscription plans), toolchain upgrade, privacy note for the public repo (projects/ is public, inputs are local).
5. Review the hard rules once more (try to bypass the guard with creative commands and extend the tests).
6. Clean up `setup/decisions.md`. Mark the spec version as implemented.

## Acceptance criteria
- [ ] CI is green on GitHub. *(GitHub could not run the workflow: the owner's
  account is blocked by a billing problem from elsewhere (2026-12-20). `bash .github/ci.sh`, the
  script the workflow runs, passes in the container and on a fresh clone.)*
- [x] An upgrade dry run is documented; a deliberately incompatible pin is rejected and rolled back.
- [ ] A fresh clone → Reopen in Container → `cad doctor` → `cad serve` works by following only the README.
  *(Partly verified: a fresh clone of the M8 files passes every CI check, including
  `cad doctor` and `cad serve` in the smoke test. Owner's check on 2026-12-20: the rebuild
  finished but VS Code did not attach until "Reload Window", and the Ruff extension was missing
  (stale cached VS Code server state). Fixed by caching only the extensions folder (D-048);
  waits for the owner's next rebuild.)*

Status (2026-12-20): implemented and reviewed by the owner except the two open criteria above. Decisions D-044 (upgrade
and dry runs), D-045 (guard bypass review), D-046 (CI, Playwright smoke test, live-sync
fix); evidence in `setup/m8-evidence/`. Task 3 (optional Playwright smoke test) is done and
runs in CI. Task 6: `setup/decisions.md` has an index with the later changes of each entry;
the spec is marked implemented.
