#!/usr/bin/env python3
"""PreToolUse guard for Claude Code's Bash tool: the hard rules of spec §11.

1. Container only: every command is blocked unless CAD_WORKSPACE_CONTAINER=1.
2. No pushing: `git push`, `git send-pack`, `git http-push`, `git subtree push`,
   `git lfs push` (also as `git-push` etc.), git aliases that push (from `-c`,
   `--config-env`, `GIT_CONFIG_*` variables or git config), creating such aliases,
   git aliases that run shell commands, `gh` commands that push or create/merge pull
   requests, and `gh api` writes to refs, contents, merges and pulls.
3. No deletion or moving of project folders: `rm -r`/`rm -d`, `rmdir`, `git rm -r`,
   `git clean`, `git stash --all`, `mv`, `git mv`, `rename`, `find -delete`/`-exec rm`,
   `rsync --delete`, `tar --remove-files`, `zip -m`, and file operations in Python,
   Node, Perl or Ruby code (`shutil.rmtree`, `fs.rmSync`, ...) that target `projects/`,
   a project folder, a parent of `projects/`, or a folder inside a project other than
   `output/`. Files and folders inside `projects/<slug>/output/` may be deleted.
4. No writing into `.git/` from Bash (redirections, `tee`, `cp`, `sed -i`, ...); the
   Edit/Write tools are denied there by `permissions.deny`.

The command is tokenized with shlex and split into simple commands (`;`, `&&`, `||`,
pipes, subshells). `$(...)`, backticks and `<(...)` are analyzed on their own and
replaced by an unknown value, so a command word or target built at run time cannot be
verified and is blocked where it matters. Quoted arguments that contain shell syntax
(`bash -c '...'`, `eval "..."`) are analyzed recursively, and so are the script files a
shell or interpreter is asked to run (`bash x.sh`, `python x.py`, `./x.sh`), inline code
(`python -c`, `node -e`, heredocs) and argument lists in code (`["git", "push"]`).
Commands piped into a shell are blocked. Wrappers such as `sudo`, `env`, `timeout`,
`xargs` and `uv run` are looked through. `cd`, `VAR=value` and `export` are tracked, and
globs are expanded. This is a safety net, not a sandbox: it errs on the side of
blocking, and a block can be reworded as simpler commands.

Protocol: reads the hook JSON from stdin. Exit code 2 blocks the call and shows stderr
to Claude. Exit code 0 lets the normal permission flow continue. Standard library only.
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
MSG_GIT_DIR = "Writing into .git/ is not allowed ({what}). Use git commands instead."
MSG_SHELL_ALIAS = (
    "Git aliases that run shell commands are not allowed: they can hide a push. "
    "Run the commands directly."
)
MSG_UNVERIFIABLE = (
    "The guard cannot see what this command does ({what}). Run the commands directly, "
    "without building them at run time or piping them into a shell."
)

MAX_DEPTH = 8
MAX_SCRIPT_BYTES = 256_000
SUBST = "${__GUARD_SUBST__}"  # stands for $(...): never resolvable
PUNCT = set("();<>|&")
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
PUSH_WORD_RE = re.compile(r"\b(push|send-pack|http-push)\b")
PUSH_SUBCOMMANDS = {"push", "send-pack", "http-push"}
SHELL_SYNTAX_RE = re.compile(r"[\s;|&()$]")
PY_FILEOP_RE = re.compile(r"rmtree|removedirs|\brmdir\b|shutil\.move|os\.rename|os\.replace")
PROJECTS_MENTION_RE = re.compile(r"projects(?:/[^\s'\"(),;\]]*)?")

# Interpreter code (python -c, node -e, script files, heredocs).
CODE_FILEOP_RE = re.compile(
    r"rmtree|removedirs|\brmdir\b|shutil\.move|os\.rename|os\.replace|rmSync|rmdirSync|"
    r"renameSync|\bfs(?:\.promises)?\.(?:rm|rmdir|rename)\b|\brm_rf\b|\brm_r\b|"
    r"remove_dir_all|remove_entry|FileUtils\.(?:rm|mv|remove)"
)
CODE_DIR_CALL_RE = re.compile(
    r"(rmtree|removedirs|shutil\.move|os\.rename|os\.replace|rmSync|renameSync|"
    r"\bfs(?:\.promises)?\.(?:rm|rename)|\brm_rf|\brm_r|remove_dir_all|remove_entry_secure|"
    r"FileUtils\.(?:rm_rf|rm_r|mv|remove_dir))\b\s*\(?\s*"
)
STRING_LITERAL_RE = re.compile(r"""[rRbBuUfF]?(?:'([^'\n]*)'|"([^"\n]*)")""")
ARGLIST_RE = re.compile(
    r"""[\[(]\s*((?:[rRbBuUfF]?(?:'[^'\n]*'|"[^"\n]*")\s*,\s*)+"""
    r"""[rRbBuUfF]?(?:'[^'\n]*'|"[^"\n]*"))\s*,?\s*[\])]"""
)
GIT_PUSH_CODE_RE = re.compile(r"\bgit\b[\s'\",\[\]]{1,8}(?:push|send-pack|http-push)\b")
GIT_DIR_LITERAL_RE = re.compile(r"""['"](?:[^'"\n]*/)?\.git(?:/[^'"\n]*)?['"]""")
CODE_WRITE_RE = re.compile(
    r"""write_text|write_bytes|writeFile|appendFile|open\s*\([^)]*['"][wax+]|copy|symlink|"""
    r"""shutil\.move|os\.rename|os\.replace"""
)
# `cmd` → $(cmd); an escaped \` is a literal backtick for the shell.
BACKTICK_RE = re.compile(r"(?<!\\)`((?:[^`\\]|\\.)*?)(?<!\\)`", re.S)
# A heredoc: `<<[-]DELIM` (quoted: no expansion), the rest of its line, the body, DELIM.
HEREDOC_RE = re.compile(
    r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1([^\n]*)\n(.*?)"
    r"(?:\n[ \t]*\2[ \t]*(?=\n|$)|\Z)",
    re.S,
)

# Tokens that may precede the command word of a simple command.
KEYWORDS = {"{", "}", "!", "if", "then", "else", "elif", "fi", "do", "done", "while", "until"}
# Commands that run another command given as their arguments.
WRAPPERS = {
    "sudo", "doas", "env", "command", "builtin", "exec", "nice", "ionice", "nohup", "time",
    "timeout", "stdbuf", "setsid", "xargs", "chronic", "unbuffer", "watch", "flock",
}  # fmt: skip
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish", "source", "."}
SHELL_OPTS_WITH_ARG = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}
INTERPRETER_RE = re.compile(r"python(?:\d+(?:\.\d+)?)?|pypy3?|node(?:js)?|perl|ruby|deno|bun")
PY_OPTS_WITH_ARG = {"-W", "-X", "--check-hash-based-pycs"}
UV_RUN_OPTS_WITH_ARG = {
    "--with", "--with-editable", "--with-requirements", "--python", "-p", "--project",
    "--directory", "--package", "--extra", "--group", "--env-file", "--index", "--from",
}  # fmt: skip
# Git builtins: aliases cannot shadow them, so no alias lookup is needed.
GIT_BUILTINS = {
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file",
    "checkout", "cherry", "cherry-pick", "clean", "clone", "commit", "config", "describe",
    "diff", "difftool", "fetch", "format-patch", "fsck", "gc", "grep", "help", "init", "log",
    "ls-files", "ls-remote", "ls-tree", "merge", "merge-base", "mv", "notes", "pull", "push",
    "range-diff", "rebase", "reflog", "remote", "reset", "restore", "rev-list", "rev-parse",
    "revert", "rm", "send-pack", "http-push", "shortlog", "show", "sparse-checkout", "stash",
    "status", "submodule", "switch", "tag", "worktree", "lfs", "subtree",
}  # fmt: skip
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
GH_API_WRITE_PATH_RE = re.compile(
    r"(^|/)(git/(refs|commits|trees|blobs|tags)|contents|merges|pulls|merge-upstream)(/|$)"
)
GH_GRAPHQL_WRITE_RE = re.compile(
    r"createCommitOnBranch|createRef|updateRefs?\b|mergePullRequest|createPullRequest|"
    r"mergeBranch|updatePullRequestBranch"
)


# --------------------------------------------------------------------------- parsing


class Cmd:
    """One simple command: its words, its redirections and whether stdin is a pipe."""

    def __init__(
        self,
        words: list[str],
        redirects: list[tuple[str, str]] | None = None,
        piped_in: bool = False,
    ):
        self.words = words
        self.redirects = [] if redirects is None else redirects
        self.piped_in = piped_in

    def with_words(self, words: list[str]) -> Cmd:
        return Cmd(words, self.redirects, self.piped_in)


def extract_substitutions(text: str) -> tuple[str, list[str]]:
    """Replace `$(...)` by SUBST and `<(...)`/`>(...)` by a /dev/fd path.

    Returns the new text and the inner commands, which are analyzed on their own.
    """
    out: list[str] = []
    inners: list[str] = []
    i = 0
    while i < len(text):
        dollar = text.startswith("$(", i)
        process = (
            text[i] in "<>" and text.startswith("(", i + 1) and (i == 0 or text[i - 1] in " \t;|&(")
        )
        if not (dollar or process):
            out.append(text[i])
            i += 1
            continue
        depth, j = 1, i + 2
        while j < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        inners.append(text[i + 2 : j - 1] if depth == 0 else text[i + 2 :])
        out.append(SUBST if dollar else " /dev/fd/63 ")
        i = j
    return "".join(out), inners


def tokenize(text: str) -> list[str]:
    """Split a shell command into words and operator tokens (best effort)."""
    text = text.replace("\\\n", " ").replace("\r", "")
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


def split_commands(tokens: list[str]) -> list[Cmd]:
    """Group tokens into simple commands with their redirections."""
    commands = [Cmd([])]
    pending: str | None = None
    for token in tokens:
        if pending is not None:
            commands[-1].redirects.append((pending, token))
            pending = None
            continue
        if is_operator(token):
            if any(c in "();|" for c in token) or token in {"&", "&&"}:
                commands.append(Cmd([], piped_in=token in {"|", "|&"}))
            else:  # redirection such as >, >>, <, <<, <<<, >&, &>
                pending = token
            continue
        commands[-1].words.append(token)
    return [c for c in commands if c.words or c.redirects]


def split_simple_commands(tokens: list[str]) -> list[list[str]]:
    """Words of each simple command, redirections dropped (kept for callers and tests)."""
    return [c.words for c in split_commands(tokens) if c.words]


# --------------------------------------------------------------------------- paths


class Ctx:
    """Analysis context: repo root, environment, and every cwd seen so far."""

    def __init__(self, root: Path, cwd: str, env: Mapping[str, str]):
        self.root = Path(os.path.realpath(root))
        self.projects = self.root / "projects"
        self.cwds = [os.path.realpath(cwd)]
        self.vars = dict(env)
        self.cwd_unknown = False
        self.heredocs: dict[str, tuple[str, bool]] = {}  # delimiter -> (body, quoted)

    @property
    def cwd(self) -> str:
        return self.cwds[-1]

    def copy(self) -> Ctx:
        """For code that runs in a child process: its cd and variables stay there."""
        other = Ctx.__new__(Ctx)
        other.__dict__.update(self.__dict__)
        other.cwds, other.vars = list(self.cwds), dict(self.vars)
        return other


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
        if ctx.cwd_unknown and not os.path.isabs(value):
            return MSG_DELETE.format(
                what=f"cannot verify '{target}' after a cd to an unknown folder"
            )
        for cwd in ctx.cwds:  # conservative: any cwd the chain may run in
            for path in candidates(value, cwd):
                what = protected(path, ctx)
                if what and not (files_ok and path.is_file()):
                    return MSG_DELETE.format(what=what)
    return None


def in_git_dir(target: str, ctx: Ctx) -> bool:
    value, _ = expand(target, ctx)
    return any(".git" in path.parts for cwd in ctx.cwds for path in candidates(value, cwd))


def operands(args: list[str]) -> list[str]:
    out, opts_done = [], False
    for a in args:
        if not opts_done and a == "--":
            opts_done = True
        elif opts_done or not (a.startswith("-") and a != "-"):
            out.append(a)
    return out


# --------------------------------------------------------------------------- rule 3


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
    ops: list[str] = []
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
            ops.append(a)
    sources = ops if target_dir_given else ops[:-1]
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


def check_archivers(name: str, args: list[str], ctx: Ctx) -> str | None:
    """rsync --delete, tar --remove-files, zip -m and rename can remove or move folders."""
    ops = operands(args)
    if name == "rsync" and any(a.startswith("--del") for a in args) and ops:
        return check_targets(ops[-1:], ctx, files_ok=False)
    if name == "tar" and "--remove-files" in args:
        return check_targets(ops, ctx)
    if name == "zip" and any(
        a == "--move" or re.fullmatch(r"-[a-zA-Z]*m[a-zA-Z]*", a) for a in args
    ):
        return check_targets(ops, ctx)
    if name in {"rename", "prename", "file-rename", "perl-rename"}:
        return check_targets(ops[1:], ctx)
    return None


def check_python_fileops(command: str, ctx: Ctx) -> str | None:
    """Block one-liners that delete or move folders under projects/ (any text)."""
    if not (PY_FILEOP_RE.search(command) or CODE_FILEOP_RE.search(command)):
        return None
    for mention in PROJECTS_MENTION_RE.findall(command):
        parts = mention.split("/")
        if not (len(parts) >= 3 and parts[2] == "output"):
            return MSG_DELETE.format(what="Python file operation on projects/")
    return None


# --------------------------------------------------------------------------- rule 4


def check_git_dir_write(name: str, args: list[str], ctx: Ctx) -> str | None:
    ops = operands(args)
    if name in {"cp", "install", "ln", "rsync"}:
        targets = ops[-1:]
        for i, a in enumerate(args):
            if a in {"-t", "--target-directory"} and i + 1 < len(args):
                targets = [args[i + 1]]
            elif a.startswith("--target-directory="):
                targets = [a.split("=", 1)[1]]
    elif name in {"mv", "tee", "truncate", "touch", "chmod", "chown", "shred"}:
        targets = ops
    elif name == "sed" and any(a.startswith("-i") or a.startswith("--in-place") for a in args):
        targets = ops
    elif name == "dd":
        targets = [a[3:] for a in args if a.startswith("of=")]
    else:
        return None
    for target in targets:
        if in_git_dir(target, ctx):
            return MSG_GIT_DIR.format(what=f"{name} {target}")
    return None


def check_redirects(redirects: list[tuple[str, str]], ctx: Ctx) -> str | None:
    for op, target in redirects:
        if ">" in op and not (op.endswith("&") and target.isdigit()) and in_git_dir(target, ctx):
            return MSG_GIT_DIR.format(what=f"redirection {op} {target}")
    return None


# --------------------------------------------------------------------------- rule 2


def git_config_alias(name: str, cwd: str, config: list[str], env: Mapping[str, str]) -> str | None:
    try:
        result = subprocess.run(
            ["git", *config, "config", "--get", f"alias.{name}"],
            cwd=cwd if os.path.isdir(cwd) else None,
            capture_output=True,
            text=True,
            timeout=5,
            env=dict(env),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def check_git(words: list[str], ctx: Ctx, depth: int, prefix: Mapping[str, str]) -> str | None:
    i, aliases, git_cwd, config = 1, {}, ctx.cwd, []
    env = {**os.environ, **ctx.vars, **prefix}
    while i < len(words) and words[i].startswith("-"):
        opt, eq, inline = words[i].partition("=")
        if eq and opt in GIT_OPTS_WITH_ARG:
            value, i = inline, i + 1
        elif words[i] in GIT_OPTS_WITH_ARG and i + 1 < len(words):
            opt, value, i = words[i], words[i + 1], i + 2
        else:
            i += 1
            continue
        value = expand(value, ctx)[0]
        if opt == "-c":
            config += ["-c", value]
            key, _, val = value.partition("=")
            if key.lower().startswith("alias."):
                aliases[key[6:].lower()] = val
        elif opt == "--config-env":
            config.append(f"--config-env={value}")
            key, _, var = value.partition("=")
            if key.lower().startswith("alias."):
                if var not in env:
                    return MSG_UNVERIFIABLE.format(what=f"git alias from ${var}")
                aliases[key[6:].lower()] = env[var]
        elif opt == "-C":
            git_cwd = os.path.join(git_cwd, value)
    if i >= len(words):
        return None
    sub, resolved = expand(words[i], ctx)
    if not resolved:
        if any(PUSH_WORD_RE.fullmatch(w) for w in words[i + 1 :]):
            return MSG_PUSH
        return MSG_UNVERIFIABLE.format(what="a git subcommand built at run time")
    return check_git_sub(sub, words[i + 1 :], ctx, aliases, git_cwd, depth, config, env)


def check_git_sub(
    sub: str,
    args: list[str],
    ctx: Ctx,
    aliases: dict[str, str],
    git_cwd: str,
    depth: int,
    config: list[str],
    env: Mapping[str, str],
) -> str | None:
    if sub in PUSH_SUBCOMMANDS:
        return MSG_PUSH
    if sub in {"subtree", "lfs"} and "push" in args:
        return MSG_PUSH
    if sub == "config":
        if any(a.lower().startswith("alias.") for a in args):
            if any(PUSH_WORD_RE.search(a) for a in args):
                return MSG_PUSH
            if any(a.lstrip().startswith("!") for a in args):
                return MSG_SHELL_ALIAS
        return None
    if sub == "rm":
        if "--cached" in args:
            return None
        recursive = any(a == "-r" or (re.fullmatch(r"-[a-zA-Z]+", a) and "r" in a) for a in args)
        targets = [a for a in args if not a.startswith("-")]
        return check_targets(targets, ctx) if recursive else None
    if sub == "mv":
        return check_mv(args, ctx)
    if sub == "stash":
        if any(a in {"-a", "--all"} or re.fullmatch(r"-[kpqu]*a[kpqu]*", a) for a in args):
            return MSG_DELETE.format(what="git stash --all also takes the ignored project inputs")
        return None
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
    alias = aliases.get(sub.lower()) or git_config_alias(sub, git_cwd, config, env)
    if not alias:
        return None
    if PUSH_WORD_RE.search(alias):
        return MSG_PUSH
    if alias.lstrip().startswith("!"):
        return MSG_SHELL_ALIAS
    parts = alias.split()
    return check_git_sub(parts[0], parts[1:] + args, ctx, aliases, git_cwd, depth + 1, config, env)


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
    if group == "api":
        return check_gh_api(words[words.index("api") + 1 :])
    return None


def check_gh_api(args: list[str]) -> str | None:
    method, fields, endpoint, i = None, False, None, 0
    while i < len(args):
        a = args[i]
        if a in {"-X", "--method"} and i + 1 < len(args):
            method, i = args[i + 1].upper(), i + 2
            continue
        if a.startswith("--method="):
            method = a.split("=", 1)[1].upper()
        elif a in {"-f", "-F", "--field", "--raw-field", "--input"} or a.startswith(
            ("--field=", "--raw-field=", "--input=")
        ):
            fields = True
            i += 1 if "=" in a else 2
            continue
        elif a in {"-H", "--header", "-q", "--jq", "-t", "--template", "--hostname", "--cache"}:
            i += 2
            continue
        elif not a.startswith("-") and endpoint is None:
            endpoint = a
        i += 1
    writes = (method or ("POST" if fields else "GET")) != "GET"
    if not writes or endpoint is None:
        return None
    if endpoint == "graphql":
        return MSG_PUSH if GH_GRAPHQL_WRITE_RE.search(" ".join(args)) else None
    return MSG_PUSH if GH_API_WRITE_PATH_RE.search(endpoint) else None


# --------------------------------------------------------------------------- code and scripts


def string_literals(code: str) -> list[str]:
    return [
        m.group(1) if m.group(1) is not None else m.group(2)
        for m in STRING_LITERAL_RE.finditer(code)
    ]


def check_code(code: str, ctx: Ctx, depth: int) -> str | None:
    """Python/Node/Perl/Ruby code: shell commands in it, pushes, and file operations."""
    if depth > MAX_DEPTH:
        return MSG_UNVERIFIABLE.format(what="code nested too deeply")
    # Argument lists such as subprocess.run(["git", "push"]) or ("rm", "-rf", path).
    for match in ARGLIST_RE.finditer(code):
        command = shlex.join(string_literals(match.group(1)))
        if msg := analyze(command, ctx.copy(), depth + 1):
            return msg
    # Strings that are shell commands: os.system("..."), execSync('...').
    for literal in string_literals(code):
        if SHELL_SYNTAX_RE.search(literal) and (msg := analyze(literal, ctx.copy(), depth + 1)):
            return msg
    if GIT_PUSH_CODE_RE.search(code):
        return MSG_PUSH
    if GIT_DIR_LITERAL_RE.search(code) and CODE_WRITE_RE.search(code):
        return MSG_GIT_DIR.format(what="file write in code")
    if not CODE_FILEOP_RE.search(code):
        return None
    if msg := check_python_fileops(code, ctx):
        return msg
    for match in CODE_DIR_CALL_RE.finditer(code):
        literal = STRING_LITERAL_RE.match(code, match.end())
        target = None if literal is None else (literal.group(1) or literal.group(2) or "")
        # Only a whole literal argument can be verified, not 'proj' + 'ects'.
        whole = literal is not None and re.match(r"\s*[,)]", code[literal.end() :] or ")")
        if target is None or "{" in target or not whole:
            return MSG_DELETE.format(
                what=f"cannot verify the target of {match.group(1)}(): give a literal path"
            )
        if msg := check_targets([target], ctx):
            return msg
    return None


def read_script(path_arg: str, ctx: Ctx) -> tuple[str | None, str | None]:
    """(content, block message). Content None and no message: nothing to check."""
    value, resolved = expand(path_arg, ctx)
    if not resolved or (ctx.cwd_unknown and not os.path.isabs(value)):
        return None, MSG_UNVERIFIABLE.format(what=f"script {path_arg}")
    path = Path(ctx.cwd) / value
    if value.startswith(("/dev/fd", "/proc/")):
        return None, MSG_UNVERIFIABLE.format(what=f"script from {value}")
    if not path.is_file():
        return None, None  # the command will fail: nothing runs
    try:
        data = path.read_bytes()[:MAX_SCRIPT_BYTES]
    except OSError:
        return None, MSG_UNVERIFIABLE.format(what=f"unreadable script {path_arg}")
    if data.startswith(b"\x7fELF") or b"\0" in data[:1024]:
        return None, None  # a binary program, not a script
    return data.decode("utf-8", "replace"), None


def check_script(path_arg: str, ctx: Ctx, depth: int, kind: str) -> str | None:
    content, msg = read_script(path_arg, ctx)
    if content is None:
        return msg
    if kind == "auto":
        first = content.split("\n", 1)[0]
        kind = "code" if first.startswith("#!") and INTERPRETER_RE.search(first) else "shell"
    if kind == "shell":
        return analyze(content, ctx.copy(), depth + 1)
    return check_code(content, ctx, depth + 1)


def check_stdin(cmd: Cmd, ctx: Ctx, depth: int, kind: str) -> str | None:
    """A shell or interpreter that reads its program from stdin."""
    for op, target in cmd.redirects:
        if op == "<<<":
            return (
                analyze(target, ctx.copy(), depth + 1)
                if kind == "shell"
                else check_code(target, ctx, depth + 1)
            )
        if op in {"<<", "<<-"}:
            body = ctx.heredocs.get(target, ("", True))[0]
            if kind == "shell":
                return analyze(body, ctx.copy(), depth + 1)
            return check_code(body, ctx, depth + 1)
        if op == "<":
            return check_script(target, ctx, depth, kind)
    if cmd.piped_in:
        return MSG_UNVERIFIABLE.format(
            what=f"a program piped into {os.path.basename(cmd.words[0])}"
        )
    return None


def check_shell(cmd: Cmd, ctx: Ctx, depth: int) -> str | None:
    name, args = os.path.basename(cmd.words[0]), cmd.words[1:]
    if name in {"source", "."}:
        return check_script(args[0], ctx, depth, "shell") if args else None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-c" or re.fullmatch(r"-[a-zA-Z]*c", a):
            if i + 1 >= len(args):
                return None
            code, resolved = expand(args[i + 1], ctx)
            if not resolved:
                return MSG_UNVERIFIABLE.format(what=f"{name} -c with a command built at run time")
            return analyze(code, ctx.copy(), depth + 1)
        if a == "-s":
            break
        if a in SHELL_OPTS_WITH_ARG:
            i += 2
            continue
        if a == "--":
            if i + 1 < len(args):
                return check_script(args[i + 1], ctx, depth, "shell")
            break
        if a.startswith(("-", "+")):
            i += 1
            continue
        return check_script(a, ctx, depth, "shell")
    return check_stdin(cmd, ctx, depth, "shell")


def check_interpreter(cmd: Cmd, ctx: Ctx, depth: int) -> str | None:
    name, args = os.path.basename(cmd.words[0]), cmd.words[1:]
    python = name.startswith(("python", "pypy"))
    i = 0
    while i < len(args):
        a = args[i]
        takes_code = (
            (a == "-c" or bool(re.fullmatch(r"-[a-zA-Z]*c", a)))
            if python
            else (
                a in {"-e", "-E", "--eval", "-p", "--print"}
                or bool(re.fullmatch(r"-[a-zA-Z]+[eE]", a))
            )
        )
        if takes_code:
            if i + 1 >= len(args):
                return None
            code = expand(args[i + 1], ctx)[0]  # `$x` may be the language's own syntax
            if SUBST in code:
                return MSG_UNVERIFIABLE.format(what=f"{name} code built at run time")
            return check_code(code, ctx, depth)
        if python and a == "-m":
            return None  # a module: pytest, json.tool, ...
        if python and a in PY_OPTS_WITH_ARG:
            i += 2
            continue
        if a == "-":
            break
        if a.startswith("-"):
            i += 1
            continue
        return check_script(a, ctx, depth, "code")
    return check_stdin(cmd, ctx, depth, "code")


def check_xargs(args: list[str], ctx: Ctx) -> str | None:
    """`... | xargs CMD`: arguments come from stdin and cannot be verified."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in {"-I", "-n", "-P", "-d", "-L", "-s", "-E", "-a"} else 1
    inner = args[i:]
    if not inner:
        return None
    name = os.path.basename(inner[0])
    if name == "git" and len(operands(inner[1:])) == 0:
        return MSG_UNVERIFIABLE.format(what="a git subcommand read from stdin")
    if name == "rm" and any(RECURSIVE_RM_OPT_RE.fullmatch(a) for a in inner[1:]):
        return MSG_DELETE.format(what="rm -r with targets read from stdin")
    if name in {"rmdir", "mv"}:
        return MSG_DELETE.format(what=f"{name} with targets read from stdin")
    if name in SHELLS or INTERPRETER_RE.fullmatch(name):
        if len(inner) == 1:
            return MSG_UNVERIFIABLE.format(what=f"{name} run by xargs")
    return None


# --------------------------------------------------------------------------- dispatch


def check_dynamic(words: list[str], ctx: Ctx) -> str | None:
    """A command word that is not known before run time: judge it by its arguments."""
    if any(PUSH_WORD_RE.fullmatch(w) for w in words[1:]):
        return MSG_PUSH
    return check_rm(words[1:], ctx)


def check_simple(cmd: Cmd, ctx: Ctx, depth: int) -> str | None:
    words, prefix, i = cmd.words, {}, 0
    while i < len(words) and (words[i] in KEYWORDS or ASSIGN_RE.match(words[i])):
        if ASSIGN_RE.match(words[i]):
            key, _, value = words[i].partition("=")
            prefix[key] = expand(value, ctx)[0]
        i += 1
    words = words[i:]
    if msg := check_redirects(cmd.redirects, ctx):
        return msg
    for op, target in cmd.redirects:  # an unquoted heredoc runs its $(...) and `...`
        body, quoted = ctx.heredocs.get(target, ("", True)) if op == "<<" else ("", True)
        if not quoted:
            for inner in extract_substitutions(BACKTICK_RE.sub(r"$(\1)", body))[1]:
                if msg := analyze(inner, ctx.copy(), depth + 1):
                    return msg
    if not words:
        return None
    first, resolved = expand(words[0], ctx)
    if not resolved:
        return check_dynamic(words, ctx)
    words = [first, *words[1:]]
    cmd = cmd.with_words(words)
    name = os.path.basename(first)
    if name in WRAPPERS:
        if name == "xargs" and (msg := check_xargs(words[1:], ctx)):
            return msg
        # Look through the wrapper: try every non-option position as the command word.
        for j in range(1, len(words)):
            if not words[j].startswith("-"):
                msg = check_simple(cmd.with_words(words[j:]), ctx, depth)
                if msg:
                    return msg
        return None
    if name == "uv" and len(words) > 1 and words[1] == "run":
        j = 2
        while j < len(words) and words[j].startswith("-"):
            j += 2 if words[j] in UV_RUN_OPTS_WITH_ARG else 1
        return check_simple(cmd.with_words(words[j:]), ctx, depth) if j < len(words) else None
    if name == "git":
        return check_git(words, ctx, depth, prefix)
    if name.startswith("git-") and len(name) > 4:
        return check_git(["git", name[4:], *words[1:]], ctx, depth, prefix)
    if name == "gh":
        return check_gh(words)
    if name == "eval":
        code, resolved = expand(" ".join(words[1:]), ctx)
        if not resolved:
            return MSG_UNVERIFIABLE.format(what="eval of a command built at run time")
        return analyze(code, ctx, depth + 1)
    if name in SHELLS:
        return check_shell(cmd, ctx, depth)
    if INTERPRETER_RE.fullmatch(name):
        return check_interpreter(cmd, ctx, depth)
    if msg := check_git_dir_write(name, words[1:], ctx):
        return msg
    if name == "rm":
        return check_rm(words[1:], ctx)
    if name == "rmdir":
        return check_targets([w for w in words[1:] if not w.startswith("-")], ctx)
    if name == "mv":
        return check_mv(words[1:], ctx)
    if name == "find":
        return check_find(words[1:], ctx)
    if msg := check_archivers(name, words[1:], ctx):
        return msg
    if "/" in first and os.access(os.path.join(ctx.cwd, first), os.X_OK):
        return check_script(first, ctx, depth, "auto")  # ./script.sh: check what it runs
    return None


def cut_heredoc(match: re.Match[str], ctx: Ctx) -> str:
    quoted, delim, rest, body = match.groups()
    ctx.heredocs[delim] = (body, bool(quoted))
    return f"<< {delim}{rest}"


def analyze(command: str, ctx: Ctx, depth: int = 0) -> str | None:
    if depth > MAX_DEPTH:
        return MSG_UNVERIFIABLE.format(what="commands nested too deeply")
    # Heredoc bodies are cut out first: data for most commands, checked by check_simple for
    # their $(...) and by check_stdin when a shell or interpreter reads them.
    text = HEREDOC_RE.sub(lambda m: cut_heredoc(m, ctx), command)
    text = BACKTICK_RE.sub(r"$(\1)", text)  # unescaped backticks -> $( )
    text, inners = extract_substitutions(text)
    for inner in inners:
        if msg := analyze(inner, ctx.copy(), depth + 1):
            return msg
    tokens = tokenize(text)

    # Quoted strings that contain shell syntax may be code (bash -c, eval, ...).
    for token in tokens:
        if not is_operator(token) and token.strip() != text.strip() and token != SUBST:
            if SHELL_SYNTAX_RE.search(token):
                msg = analyze(token, ctx.copy(), depth + 1)
                if msg:
                    return msg

    for cmd in split_commands(tokens):
        words = cmd.words
        if words and all(ASSIGN_RE.match(w) for w in words) and not cmd.redirects:
            for w in words:
                key, _, value = w.partition("=")
                ctx.vars[key] = expand(value, ctx)[0]
            continue
        if words and words[0] == "export":
            for w in words[1:]:
                if ASSIGN_RE.match(w):
                    key, _, value = w.partition("=")
                    ctx.vars[key] = expand(value, ctx)[0]
            continue
        msg = check_simple(cmd, ctx, depth)
        if msg:
            return msg
        if words and words[0] in {"cd", "pushd"}:
            target = words[1] if len(words) > 1 else "~"
            if target != "-":
                value, resolved = expand(target, ctx)
                if not resolved:
                    ctx.cwd_unknown = True
                else:
                    path = os.path.join(ctx.cwd, os.path.expanduser(value))
                    ctx.cwds.append(os.path.realpath(path))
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
