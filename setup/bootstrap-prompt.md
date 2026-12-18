# Bootstrap prompt

Paste this into Claude Code after creating the empty repo with the `setup/` folder:

---

You are building the repository described in `setup/spec.md`. Read the spec fully, then all files in `setup/milestones/`.

Rules for this build:
- Work milestone by milestone, starting with M0. Do not skip ahead.
- Before each milestone, give me a short plan (max 10 bullets) and the questions you need answered. Then implement.
- Where the spec says VERIFY, check current upstream docs or the installed packages before implementing. Do not rely on memory for build123d, build123d-mcp, ocp_vscode or three-cad-viewer APIs.
- Prefer maintained open-source components and official skills/MCP servers over custom code.
- Log decisions and deviations in `setup/decisions.md`.
- At the end of each milestone: run all acceptance checks, show me the results (including screenshots where the milestone asks for them), commit with message `M<n>: <title>`, and stop for my review. Never push.

Start with M0. Note: until the container exists you are running on the host. On the host, only create files and use `git`; run nothing else. Order for M0:
1. Create all M0 files **except** `.claude/settings.json` (the guard hook would block your Bash commands on the host).
2. Commit them as `M0: scaffold` and stop. I will "Reopen in Container" and start a new Claude session there.
3. In the container session: add `.claude/settings.json`, run the M0 acceptance checks, commit `M0: bootstrap complete`, and stop for review.
