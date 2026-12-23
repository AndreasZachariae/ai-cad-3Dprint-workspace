"""A stand-in for the `claude` CLI in the web backend tests (no network, no credits).

Accepts the headless flags the backend passes, records its argv and cwd in
$FAKE_CLAUDE_RECORD, and prints a short stream-json conversation like Claude Code 2.1:
system/init, an assistant text, a Bash tool_use, its tool_result, a result. Words in the
prompt change its behaviour:

    SLEEP        sleep 60 s before the result (to test cancel)
    IGNORE_TERM  also ignore SIGTERM (to test the SIGKILL fallback)
    FAIL         exit 1 with an error result
    DONE         mark every pending request of the project done (like /cad-apply would)
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time


def emit(obj: dict) -> None:
    print(json.dumps(obj), flush=True)


def main() -> int:
    args = sys.argv[1:]
    if args == ["--version"]:
        print(os.environ.get("FAKE_CLAUDE_VERSION", "2.1.355") + " (Claude Code)")
        return 0
    prompt = args[args.index("-p") + 1]
    record = os.environ.get("FAKE_CLAUDE_RECORD")
    if record:
        with open(record, "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "argv": args,
                    "cwd": os.getcwd(),
                    "pid": os.getpid(),
                    "run_id": os.environ.get("CAD_RUN_ID"),
                },
                fh,
            )
    if "IGNORE_TERM" in prompt:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    session = "00000000-0000-4000-8000-000000000000"
    emit(
        {
            "type": "system",
            "subtype": "init",
            "cwd": os.getcwd(),
            "session_id": session,
            "model": "fake-model",
            "permissionMode": args[args.index("--permission-mode") + 1],
            "claude_code_version": "0.0.0-fake",
            "tools": ["Bash", "Read", "Edit"],
        }
    )
    emit(
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": f"Working on: {prompt}"}]},
            "session_id": session,
        }
    )
    emit(
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "Bash",
                        "input": {"command": "cad request list demo --json"},
                    }
                ]
            },
            "session_id": session,
        }
    )
    emit(
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "[]"}]
            },
            "session_id": session,
        }
    )
    print("a line that is not JSON", flush=True)
    print("fake: stderr line", file=sys.stderr, flush=True)
    if "SLEEP" in prompt:
        time.sleep(60)
    if "DONE" in prompt:
        slug = prompt.split()[1]
        listing = subprocess.run(
            [sys.executable, "-m", "cadlib.cli", "request", "list", slug, "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        for req in json.loads(listing.stdout):
            subprocess.run(
                [sys.executable, "-m", "cadlib.cli", "request", "done", slug, req["file"]]
                + ["--result", "fake run", "--iteration", "1"],
                check=True,
                capture_output=True,
            )
    failed = "FAIL" in prompt
    emit(
        {
            "type": "result",
            "subtype": "error_during_execution" if failed else "success",
            "is_error": failed,
            "num_turns": 2,
            "duration_ms": 12,
            "total_cost_usd": 0.0,
            "result": "failed" if failed else "done",
            "session_id": session,
        }
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
