#!/usr/bin/env python3
"""PreToolUse guard for Claude Code's Bash tool: the hard rules of spec §11.

1. Container only: every command is blocked unless CAD_WORKSPACE_CONTAINER=1.
2. No pushing: `git push`, `git send-pack`, `git subtree push`, `git lfs push`,
   git aliases that push (from `-c alias.x=...` or git config), creating such
   aliases, and `gh` commands that push or create/merge pull requests.
3. No deletion or moving of project folders: `rm -r`/`rm -d`, `rmdir`,
   `git rm -r`, `git clean`, `mv`, `git mv`, `find -delete`/`-exec rm`, and
   Python `shutil.rmtree`-style calls that target `projects/`, a project
   folder, a parent of `projects/`, or a folder inside a project other than
   `output/`. Files and folders inside `projects/<slug>/output/` may be deleted.

The command is tokenized with shlex and split into simple commands (`;`,
`&&`, `||`, pipes, subshells, `$(...)`, backticks). Quoted arguments that
contain shell syntax (`bash -c '...'`, `eval "..."`) are analyzed
recursively. Wrappers such as `sudo`, `env`, `timeout` and `xargs` are
looked through. `cd` and simple `VAR=value` assignments are tracked, and
globs are expanded. This is a safety net, not a sandbox: it errs on the
side of blocking, and a block can be reworded as simpler commands.

Protocol: reads the hook JSON from stdin. Exit code 2 blocks the call and
shows stderr to Claude. Exit code 0 lets the normal permission flow continue.
Uses the standard library only.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

MSG_CONTAINER = "Run Claude inside the devcontainer (Reopen in Container)."
MSG_PUSH = "Pushing is done by the owner."
MSG_DELETE = (
    "Deleting or moving project folders is not allowed ({what}). Archive a project "
    "with `status: archived` in project.yaml instead. Files inside "
    "projects/<slug>/output/ may be deleted."
)

MAX_DEPTH = 4
PUNCT = set("();<>|&")
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
PUSH_WORD_RE = re.compile(r"\b(push|send-pack)\b")
SHELL_SYNTAX_RE = re.compile(r"[\s;|&()$]")
PY_FILEOP_RE = re.compile(r"rmtree|removedirs|\brmdir\b|shutil\.move|os\.rename|os\.replace")
PROJECTS_MENTION_RE = re.compile(r"projects(?:/[^\s'\"(),;\]]*)?")

# Tokens that may precede the command word of a simple command.
KEYWORDS = {"{", "}", "!", "if", "then", "else", "elif", "fi", "do", "done", "while", "until"}
# Commands that run another command given as their arguments.
WRAPPERS = {
    "sudo",
    "doas",
    "env",
    "command",
    "builtin",
    "exec",
    "nice",
    "ionice",
    "nohup",
    "time",
    "timeout",
    "stdbuf",
    "setsid",
    "xargs",
    "chronic",
    "unbuffer",
    "watch",
}
# Git builtins: aliases cannot shadow them, so no alias lookup is needed.
GIT_BUILTINS = {
    "add",
    "am",
    "apply",
    "archive",
    "bisect",
    "blame",
    "branch",
    "bundle",
    "cat-file",
    "checkout",
    "cherry",
    "cherry-pick",
    "clean",
    "clone",
    "commit",
    "config",
    "describe",
    "diff",
    "difftool",
    "fetch",
    "format-patch",
    "fsck",
    "gc",
    "grep",
    "help",
    "init",
    "log",
    "ls-files",
    "ls-remote",
    "ls-tree",
    "merge",
    "merge-base",
    "mv",
    "notes",
    "pull",
    "push",
    "range-diff",
    "rebase",
    "reflog",
    "remote",
    "reset",
    "restore",
    "rev-list",
    "rev-parse",
    "revert",
    "rm",
    "send-pack",
    "shortlog",
    "show",
    "sparse-checkout",
    "stash",
    "status",
    "submodule",
    "switch",
    "tag",
    "worktree",
    "lfs",
    "subtree",
}
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}


# --------------------------------------------------------------------------- parsing


def tokenize(text: str) -> list[str]:
    """Split a shell command into words and operator tokens (best effort)."""
    text = text.replace("\\\n", " ").replace("\r", "")
    text = re.sub(r"`([^`]*)`", r"$(\1)", text)  # backticks -> $( )
    text = text.replace("`", " ")
    text = text.replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""  # never drop text as a "comment": stay conservative
    try:
        return list(lexer)
    except ValueError:  # unbalanced quotes: fall back to a crude split
        crude = text.replace('"', " ").replace("'", " ")
        return re.findall(r"[();<>|&]+|[^\s();<>|&]+", crude)


def is_operator(token: str) -> bool:
    return bool(token) and all(c in PUNCT for c in token)


def split_simple_commands(tokens: list[str]) -> list[list[str]]:
    """Group tokens into simple commands; drop redirections and their targets."""
    commands: list[list[str]] = [[]]
    skip_next = False
    for token in tokens:
        if skip_next:
            skip_next = False
            continue
        if is_operator(token):
            if any(c in "();|" for c in token) or token in {"&", "&&"}:
                commands.append([])
            else:  # redirection such as >, >>, <, <<, >&, &>
                skip_next = True
            continue
        commands[-1].append(token)
    return [c for c in commands if c]


# --------------------------------------------------------------------------- paths


class Ctx:
    """Analysis context: repo root, environment, and every cwd seen so far."""

    def __init__(self, root: Path, cwd: str, env: Mapping[str, str]):
        self.root = Path(os.path.realpath(root))
        self.projects = self.root / "projects"
        self.cwds = [os.path.realpath(cwd)]
        self.vars = dict(env)

    @property
    def cwd(self) -> str:
        return self.cwds[-1]


def expand(arg: str, ctx: Ctx) -> tuple[str, bool]:
    """Expand $VAR and ~. Returns (value, fully_resolved)."""

    def repl(m: re.Match[str]) -> str:
        name = m.group(1) or m.group(2)
        return ctx.vars.get(name, m.group(0))

    value = VAR_RE.sub(repl, arg)
    if value.startswith("~"):
        value = os.path.expanduser(value)
    return value, "$" not in value


def candidates(arg: str, cwd: str) -> list[Path]:
    """Absolute candidate paths for an argument, with globs expanded."""
    if glob.has_magic(arg):
        matches = glob.glob(arg, root_dir=cwd)
        if matches:
            return [Path(os.path.realpath(os.path.join(cwd, m))) for m in matches]
    return [Path(os.path.realpath(os.path.join(cwd, arg)))]


def protected(path: Path, ctx: Ctx) -> str | None:
    """Describe why `path` must not be deleted or moved, or None if it may be."""
    projects = ctx.projects
    if path == projects or projects.is_relative_to(path):
        return f"{path} contains projects/"
    if path.is_relative_to(projects):
        parts = path.relative_to(projects).parts
        if len(parts) == 1:
            return f"project folder projects/{parts[0]}"
        if parts[1] == "output":
            return None
        if path.is_file():
            return None
        return f"projects/{'/'.join(parts)} is inside a project and outside output/"
    return None


def check_targets(targets: list[str], ctx: Ctx, *, files_ok: bool = True) -> str | None:
    for target in targets:
        value, resolved = expand(target, ctx)
        if not resolved:
            return MSG_DELETE.format(what=f"cannot verify the target '{target}'")
        for cwd in ctx.cwds:  # conservative: any cwd the chain may run in
            for path in candidates(value, cwd):
                what = protected(path, ctx)
                if what and not (files_ok and path.is_file()):
                    return MSG_DELETE.format(what=what)
    return None


# --------------------------------------------------------------------------- rules


def check_rm(args: list[str], ctx: Ctx) -> str | None:
    recursive, targets, opts_done = False, [], False
    for a in args:
        if not opts_done and a == "--":
            opts_done = True
        elif not opts_done and a.startswith("--"):
            recursive |= a in {"--recursive", "--dir"}
        elif not opts_done and a.startswith("-") and len(a) > 1:
            recursive |= bool(set(a[1:]) & set("rRd"))
        else:
            targets.append(a)
    return check_targets(targets, ctx) if recursive else None


def check_mv(args: list[str], ctx: Ctx) -> str | None:
    operands: list[str] = []
    target_dir_given = skip = False
    for a in args:
        if skip:
            skip = False
        elif a in {"-t", "--target-directory", "-S", "--suffix"}:
            target_dir_given |= a in {"-t", "--target-directory"}
            skip = True
        elif a.startswith("--target-directory="):
            target_dir_given = True
        elif not (a.startswith("-") and a != "-"):
            operands.append(a)
    sources = operands if target_dir_given else operands[:-1]
    return check_targets(sources, ctx)


RECURSIVE_RM_OPT_RE = re.compile(r"-[a-zA-Z]*[rRd][a-zA-Z]*|--recursive|--dir")


def check_find(args: list[str], ctx: Ctx) -> str | None:
    """Block `find` that can remove folders below a protected start path.

    `-delete` restricted to `-type f` and `-exec rm` without -r only remove
    files, so they are allowed.
    """
    only_files = any(a == "-type" and b == "f" for a, b in zip(args, args[1:], strict=False))
    execs = any(a in {"-exec", "-execdir", "-ok", "-okdir"} for a in args)
    names = [os.path.basename(a) for a in args]
    rm_args = args[names.index("rm") + 1 :] if "rm" in names else []
    removes_dirs = ("-delete" in args and not only_files) or (
        execs
        and (
            bool(set(names) & {"rmdir", "mv", "shred"})
            or any(RECURSIVE_RM_OPT_RE.fullmatch(a) for a in rm_args)
        )
    )
    if not removes_dirs:
        return None
    i = 0
    while i < len(args) and (args[i] in {"-H", "-L", "-P"} or args[i].startswith("-O")):
        i += 1
    if i < len(args) and args[i] == "-D":
        i += 2
    starts = []
    while i < len(args) and not args[i].startswith(("-", "(", "!")):
        starts.append(args[i])
        i += 1
    return check_targets(starts or ["."], ctx, files_ok=False)


def check_python_fileops(command: str, ctx: Ctx) -> str | None:
    """Block Python one-liners that delete or move folders under projects/."""
    if not PY_FILEOP_RE.search(command):
        return None
    for mention in PROJECTS_MENTION_RE.findall(command):
        parts = mention.split("/")
        if not (len(parts) >= 3 and parts[2] == "output"):
            return MSG_DELETE.format(what="Python file operation on projects/")
    return None


def git_config_alias(name: str, cwd: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "config", "--get", f"alias.{name}"],
            cwd=cwd if os.path.isdir(cwd) else None,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def check_git(words: list[str], ctx: Ctx, depth: int) -> str | None:
    i, aliases, git_cwd = 1, {}, ctx.cwd
    while i < len(words) and words[i].startswith("-"):
        opt = words[i]
        if opt in GIT_OPTS_WITH_ARG and i + 1 < len(words):
            value = words[i + 1]
            if opt == "-c":
                key, _, val = value.partition("=")
                if key.lower().startswith("alias."):
                    aliases[key[6:].lower()] = val
            elif opt == "-C":
                git_cwd = os.path.join(git_cwd, expand(value, ctx)[0])
            i += 2
        else:
            i += 1
    if i >= len(words):
        return None
    return check_git_sub(words[i], words[i + 1 :], ctx, aliases, git_cwd, depth)


def check_git_sub(
    sub: str, args: list[str], ctx: Ctx, aliases: dict[str, str], git_cwd: str, depth: int
) -> str | None:
    if sub in {"push", "send-pack"}:
        return MSG_PUSH
    if sub in {"subtree", "lfs"} and "push" in args:
        return MSG_PUSH
    if sub == "config":
        if any(a.lower().startswith("alias.") for a in args) and any(
            PUSH_WORD_RE.search(a) for a in args
        ):
            return MSG_PUSH
        return None
    if sub == "rm":
        if "--cached" in args:
            return None
        recursive = any(a == "-r" or (re.fullmatch(r"-[a-zA-Z]+", a) and "r" in a) for a in args)
        targets = [a for a in args if not a.startswith("-")]
        return check_targets(targets, ctx) if recursive else None
    if sub == "mv":
        return check_mv(args, ctx)
    if sub == "clean":
        dry = any(
            a in {"-n", "--dry-run"} or re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", a) for a in args
        )
        if dry:
            return None
        targets, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in {"-e", "--exclude"}:
                skip = True
            elif a != "--" and not a.startswith("-"):
                targets.append(a)
        return check_targets(targets or ["."], ctx, files_ok=False)
    if sub in GIT_BUILTINS or depth > MAX_DEPTH:
        return None
    alias = aliases.get(sub.lower()) or git_config_alias(sub, git_cwd)
    if not alias:
        return None
    if PUSH_WORD_RE.search(alias):
        return MSG_PUSH
    if alias.startswith("!"):
        return analyze(alias[1:], ctx, depth + 1)
    parts = alias.split()
    return check_git_sub(parts[0], parts[1:] + args, ctx, aliases, git_cwd, depth + 1)


def check_gh(words: list[str]) -> str | None:
    positional, skip = [], False
    for w in words[1:]:
        if skip:
            skip = False
        elif w in {"-R", "--repo"}:
            skip = True
        elif not w.startswith("-"):
            positional.append(w)
    group, action = (positional + ["", ""])[:2]
    pushing = {
        ("pr", "create"),
        ("pr", "merge"),
        ("repo", "sync"),
        ("release", "create"),
        ("release", "upload"),
    }
    if (group, action) in pushing:
        return MSG_PUSH
    if (group, action) == ("repo", "create") and "--push" in words:
        return MSG_PUSH
    return None


def check_simple(words: list[str], ctx: Ctx, depth: int) -> str | None:
    i = 0
    while i < len(words) and (words[i] in KEYWORDS or ASSIGN_RE.match(words[i])):
        i += 1
    words = words[i:]
    if not words:
        return None
    name = os.path.basename(words[0])
    if name in WRAPPERS:
        # Look through the wrapper: try every non-option position as the command word.
        for j in range(1, len(words)):
            if not words[j].startswith("-"):
                msg = check_simple(words[j:], ctx, depth)
                if msg:
                    return msg
        return None
    if name == "git":
        return check_git(words, ctx, depth)
    if name == "gh":
        return check_gh(words)
    if name == "rm":
        return check_rm(words[1:], ctx)
    if name == "rmdir":
        return check_targets([w for w in words[1:] if not w.startswith("-")], ctx)
    if name == "mv":
        return check_mv(words[1:], ctx)
    if name == "find":
        return check_find(words[1:], ctx)
    return None


def analyze(command: str, ctx: Ctx, depth: int = 0) -> str | None:
    if depth > MAX_DEPTH:
        return None
    tokens = tokenize(command)

    # Quoted strings that contain shell syntax may be code (bash -c, eval, ...).
    for token in tokens:
        if not is_operator(token) and token.strip() != command.strip():
            if SHELL_SYNTAX_RE.search(token):
                msg = analyze(token, ctx, depth + 1)
                if msg:
                    return msg

    for words in split_simple_commands(tokens):
        if all(ASSIGN_RE.match(w) for w in words):
            for w in words:
                key, _, value = w.partition("=")
                ctx.vars[key] = expand(value, ctx)[0]
            continue
        msg = check_simple(words, ctx, depth)
        if msg:
            return msg
        if words[0] in {"cd", "pushd"}:
            target = words[1] if len(words) > 1 else "~"
            if target != "-":
                value = expand(target, ctx)[0]
                ctx.cwds.append(os.path.realpath(os.path.join(ctx.cwd, os.path.expanduser(value))))
    return None


# --------------------------------------------------------------------------- entry points


def check(
    command: str,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    root: str | os.PathLike[str] = REPO_ROOT,
) -> str | None:
    """Return a block message for `command`, or None if it may run."""
    env = os.environ if env is None else env
    if env.get("CAD_WORKSPACE_CONTAINER") != "1":
        return MSG_CONTAINER
    ctx = Ctx(Path(root), str(cwd or os.getcwd()), env)
    try:
        return check_python_fileops(command, ctx) or analyze(command, ctx)
    except Exception as exc:  # a parser bug must never open the gate
        return (
            f"The guard hook could not analyze this command ({exc!r}). "
            "Split it into simpler commands."
        )


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        data = {}
    if data.get("tool_name", "Bash") != "Bash":
        return 0
    command = (data.get("tool_input") or {}).get("command", "")
    message = check(command, data.get("cwd") or os.getcwd())
    if message:
        print(f"Blocked by .claude/hooks/guard_bash.py: {message}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
