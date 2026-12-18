# M7 — Web frontend

**Goal:** The UI per spec §13.2 and §13.3.

## Tasks
1. Vite + React + TS + Tailwind (+ shadcn/ui). Three resizable panes: project browser, project panel, viewer.
2. Project browser: tree (projects → parts), status, filter, "New project" dialog with uploads.
3. Project panel: inputs (thumbnails, lightbox, upload, refs), requirements (list, add, edit, archive, confirm proposed), print settings (printer/material/orientation with compatibility warnings and the auto suggestion), parameter sliders + Rebuild, status/check summary, Claude run button + live log drawer + cancel, "copy command" fallback, downloads.
4. Viewer: three-cad-viewer integration (scene from `/api/projects/{slug}/scene`), measure tools, permanent bbox overlay, toggles (bed/build volume, design/print orientation, overhangs, refs, clipping), drawing tab (SVG pan/zoom), renders tab. Auto reload on SSE `project_changed`.
5. Visual style: clean, dense, dark/light following the system setting. English UI texts.

## Acceptance criteria
- [ ] Clicking through all golden examples works. The viewer shows parts, the bbox overlay and the bed. Distance and angle measuring work.
- [ ] Adding a requirement in the UI creates the files per §13.3. "Apply changes with Claude" runs, the log streams, and the viewer updates at the end.
- [ ] Moving a slider + Rebuild updates the model in a few seconds without Claude.
- [ ] Changing `model.py` via VS Code chat updates the open browser view automatically.
- [ ] Screenshots of each main state are in the M7 summary.
