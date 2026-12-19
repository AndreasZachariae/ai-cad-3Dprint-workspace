# M8 evidence (2026-12-19)

Everything ran in the devcontainer. Decisions: D-044 (upgrade), D-045 (guard), D-046 (CI).

| File | What it shows |
|---|---|
| `outdated.txt` | `cad toolchain outdated`: only build123d has a newer stable release (0.15.0) |
| `upgrade-incompatible-pin.txt` | `cad toolchain upgrade build123d==0.15.0`: rejected at `uv lock` (bd_warehouse 0.4.0 needs build123d < 0.14), rolled back, exit 1 |
| `upgrade-dry-run.txt` | `cad toolchain upgrade pyvista==0.49.2 --dry-run`: every step passed (uv lock, uv sync, skills, docs, golden 4 passed, lock, doctor), then rolled back; sha256 of pyproject.toml, uv.lock and the lock file unchanged |
| `ci-local.txt` | `bash .github/ci.sh` in the container: uv lock check, ruff, pytest (620 passed), the four golden builds (reports unchanged), frontend build, Playwright smoke test, `cad doctor --no-vscode` |

Not verifiable from inside the container: the GitHub Actions run (needs the owner's push) and a
container built from scratch (no Docker in the container). A fresh clone of the M8 files passed
the same checks (see the M8 summary).
