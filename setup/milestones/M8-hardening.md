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
- [ ] CI is green on GitHub.
- [ ] An upgrade dry run is documented; a deliberately incompatible pin is rejected and rolled back.
- [ ] A fresh clone → Reopen in Container → `cad doctor` → `cad serve` works by following only the README.
