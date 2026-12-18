# M0 handoff: steps for the container session

The `M0: scaffold` commits were made on the host. The only host exceptions were fetching
the Anthropic firewall script and generating `uv.lock`. Finish M0 **inside the devcontainer** with these steps, then delete this file
in the `M0: bootstrap complete` commit.

## 1. Check that the container works

```bash
echo $CAD_WORKSPACE_CONTAINER          # 1
date                                   # Europe/Berlin time (CET/CEST)
python -c "import build123d, ocp_vscode; print(build123d.__version__)"
cad --version
claude --version
git status                             # clean (uv.lock was committed from the host, D-004)
```

## 2. Add `.claude/settings.json`

Use exactly this content. The syntax was verified against the Claude Code docs on
2026-12-18: `Bash(x:*)` is equivalent to `Bash(x *)`, `Edit(/…)` is relative to the
project root and also covers Write, and hook exit code 2 blocks the call.

```json
{
  "$schema": "https://json.schemastore.org/claude-code-settings.json",
  "permissions": {
    "allow": [
      "Bash(cad:*)",
      "Bash(uv run:*)",
      "Bash(python:*)",
      "Bash(git status:*)",
      "Bash(git diff:*)",
      "Bash(git log:*)",
      "Bash(git add:*)",
      "Bash(git commit:*)",
      "Read(/**)",
      "Edit(/**)"
    ],
    "deny": [
      "Bash(git push:*)",
      "Edit(/.git/**)"
    ]
  },
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"${CLAUDE_PROJECT_DIR}/.claude/hooks/guard_bash.py\""
          }
        ]
      }
    ],
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "bash \"${CLAUDE_PROJECT_DIR}/.claude/hooks/session_start.sh\""
          }
        ]
      }
    ]
  }
}
```

The build123d-mcp tool permissions are added in M1, together with `.mcp.json`.
Hooks are loaded at session start, so restart Claude (or check `/hooks`) after
adding the file.

## 3. Firewall (nothing to do)

The firewall stays disabled. It is not vendored (license, D-005): `.devcontainer/fetch-firewall.sh`
fetches it at a pinned commit when it is enabled. Optionally run it once to confirm it still works.

## 4. Run the M0 acceptance checks

- `uv run pytest tests/test_guard.py -v`
- `uv run ruff check . && uv run ruff format --check .`
- Manual checks in a **new** Claude session (after step 2):
  - Ask Claude to run `git push`: it must be blocked ("Pushing is done by the owner.").
  - Ask Claude to run `rm -r projects/x`: it must be blocked.
  - Start Claude with the variable unset (`env -u CAD_WORKSPACE_CONTAINER claude`) and ask it to run `ls`: it must be blocked.
- Login persistence: rebuild the container (Dev Containers: Rebuild Container) and
  check that `claude` is still logged in.
- `git status --ignored` shows no artifacts outside the ignored paths, and `git status` shows no build artifacts.

## 5. Commit

`git add` `.claude/settings.json` and any fixes, and `chmod +x` the scripts in
`.devcontainer/` and `.claude/hooks/` (they are committed without the executable bit,
but they are always invoked via `bash`/`python3`). Delete this file, update `CLAUDE.md`
"Build status", and commit `M0: bootstrap complete`. Do not push.
