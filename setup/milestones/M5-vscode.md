# M5 — VS Code integration

**Goal:** One-click operation from VS Code (spec §12).

## Tasks
1. `.vscode/tasks.json`: Web UI (`cad serve`), Build (active project from `${fileDirname}`), Preview (`cad preview`), Doctor.
2. Status bar buttons for these tasks via a task-buttons extension (**VERIFY** the marketplace ID of "Task Buttons"; otherwise use `seunlanlege.vscode-action-buttons`). Install it via devcontainer customizations.
3. `cadlib.preview.show_project`: parts + ghosted refs + optional bed in OCP CAD Viewer. `if __name__ == "__main__"` in the `model.py` template.
4. Workspace settings (interpreter, Ruff, OCP viewer defaults). Pinned extension list.
5. README section "Working in VS Code" with a screenshot.

## Acceptance criteria
- [x] After "Reopen in Container", the status bar shows the buttons. Each one works for the project of the active file.
- [x] Running a `model.py` shows parts, refs and bed in OCP CAD Viewer.
- [x] Extension versions are pinned and `cad doctor` checks the OCP extension ↔ ocp_vscode match.

Status (2026-12-20): owner review passed; all criteria met (decision D-035).
