#!/usr/bin/env python3
"""PreToolUse hook — deny pushes that land on main.

Per feedback_never_build_on_main: ALL work — features, bug fixes, docs —
goes via branch + PR; nothing is pushed directly to main (post-MVP,
2026-06-12). The guard denies any push whose target resolves to main:

- explicit: ``git push origin main``, ``git push origin HEAD:main``,
  any ``<ref>:main`` refspec (security audit M4 — the old regex matched
  only the literal ``origin main`` form), also ``refs/heads/main``, ``+main``,
  ``HEAD`` while on main, and ``--all`` / ``--branches`` / ``--mirror``;
  options between ``git`` and ``push`` (``-C`` sets the folder) are skipped;
  a long option may be shortened (``--mirr``), a redirect (``2>&1``) is not
  an argument, and a refspec that covers main is denied: ``:`` and a
  pattern such as ``refs/heads/*:refs/heads/*``;
- implicit: a plain ``git push`` while on main, or from a checkout whose
  upstream is ``<remote>/main``, or with ``push.default=matching``;
- ``--tags`` pushes only tags, so ``git push --tags`` is allowed on main.

Runs in ``permissionDecision: "deny"`` mode — ``"ask"`` is silently
auto-approved when ``skipAutoPermissionPrompt: true`` is set in the user's
settings, which made the previous soft-block a no-op. Server-side branch
protection is the real control; this hook is the local fast-fail.
"""
from __future__ import annotations

import fnmatch
import io
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# Characters shlex groups into operator tokens when punctuation_chars=True.
_PUNCTUATION = set("();<>|&\n")


def run(cmd, cwd):
    try:
        return subprocess.check_output(
            cmd, cwd=cwd, stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip()
    except (subprocess.SubprocessError, OSError):
        return ""


def _is_separator(token: str) -> bool:
    return bool(token) and all(c in _PUNCTUATION for c in token)


class _Source(io.StringIO):
    """Text for shlex. A backslash with a newline after it is skipped, but not in a comment.

    shlex reads a comment with `readline`, and with the newline after it. The newline goes back,
    because it ends the command.
    """

    def read(self, size=-1):
        char = super().read(size)
        while char == "\\":
            position = self.tell()
            if super().read(1) != "\n":
                self.seek(position)
                break
            char = super().read(size)
        return char

    def readline(self, *args):
        line = super().readline(*args)
        if line.endswith("\n"):
            self.seek(self.tell() - 1)
        return line


def _tokenize(command: str) -> list[str]:
    """Shell tokens. A newline outside quotes is a separator; a backslash before a newline joins the lines."""
    try:
        # A file descriptor is digits at the start of a word, then a redirect operator, with only
        # line continuations (a backslash and a new line) between them. Other digits are arguments.
        source = _Source(re.sub(r"(?<![^\s;&|()])\d+(?=(?:\\\n)*[<>])", "", command))
        lex = shlex.shlex(source, posix=True, punctuation_chars="".join(_PUNCTUATION))
        lex.whitespace = " \t\r"
        lex.whitespace_split = True
        return _without_redirects(list(lex))
    except ValueError:
        return []


_OPERATOR = re.compile(r"&>>|<<<|&&|\|\||\|&|;;|&>|>>|<<|>&|<&|<>|>\||.", re.S)


def _without_redirects(tokens: list[str]) -> list[str]:
    """The tokens with no redirect: `2>&1` and `> file` are not arguments, and do not end the command.

    A token of punctuation is divided into shell operators. A redirect has `<` or `>`; each other
    operator stays, and ends the command.
    """
    out: list[str] = []
    skip = False
    for token in tokens:
        if _is_separator(token):
            for operator in _OPERATOR.findall(token):
                skip = "<" in operator or ">" in operator
                if not skip:
                    out.append(operator)
        elif skip:
            skip = False
        else:
            out.append(token)
    return out


# Global git options that take a separate value, and push options that do.
_GIT_VALUE_OPTS = {"-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"}
_PUSH_VALUE_OPTS = {"--push-option", "--repo", "--receive-pack", "--exec", "--recurse-submodules"}
_ALL_BRANCH_OPTS = {"--all", "--branches", "--mirror"}


def _is_option(arg: str, options: set[str]) -> bool:
    """Is `arg` one of these long options? Git accepts the start of a name, such as `--mirr`."""
    return arg.startswith("--") and any(option.startswith(arg) for option in options)


def _pushes(tokens: list[str]) -> list[tuple[list[str], bool, list[str], list[str]]]:
    """Each ``git push`` in the command as (refspecs, pushes-each-branch, -C folders, -c settings)."""
    pushes = []
    for i, token in enumerate(tokens):
        if token != "git":
            continue
        j = i + 1
        folders = []
        settings = []
        while j < len(tokens) and tokens[j].startswith("-"):
            if tokens[j] == "-C" and j + 1 < len(tokens):
                folders.append(tokens[j + 1])
                j += 2
            elif tokens[j] in _GIT_VALUE_OPTS:
                if tokens[j] == "-c" and tokens[j + 1 : j + 2] and tokens[j + 1].lower().startswith("push.default="):
                    settings += tokens[j : j + 2]  # no other setting: it can hold a credential
                j += 2
            else:
                j += 1
        if tokens[j : j + 1] != ["push"]:
            continue
        j += 1
        positionals = []
        each_branch = False
        tags = False
        literal = False
        while j < len(tokens):
            arg = tokens[j]
            j += 1
            if _is_separator(arg):
                break
            if literal:
                positionals.append(arg)
            elif arg == "--":
                literal = True
            elif _is_option(arg, _ALL_BRANCH_OPTS):
                each_branch = True
            elif _is_option(arg, {"--no-tags"}):
                tags = False
            elif _is_option(arg, {"--tags"}):
                tags = True
            elif _is_option(arg, _PUSH_VALUE_OPTS) or (
                arg.startswith("-") and arg[1:2] not in ("", "-") and arg.find("o", 1) == len(arg) - 1
            ):
                # A group of short options that ends in `o` takes the next argument.
                j += 1
            elif not arg.startswith("-"):
                positionals.append(arg)
        # First positional is the remote; the rest are refspecs. `--tags` is a refspec of its own.
        refspecs = positionals[1:] + (["refs/tags/*"] if tags else [])
        pushes.append((refspecs, each_branch, folders, settings))
    return pushes


def _destination(refspec: str) -> str:
    """The branch name a refspec pushes to: no `+`, no text before the last `:`, no `refs/heads/`."""
    dest = refspec[1:] if refspec.startswith("+") else refspec
    dest = dest.rsplit(":", 1)[-1]
    for prefix in ("refs/heads/", "heads/"):
        if dest.startswith(prefix):
            return dest[len(prefix) :]
    return dest


def _covers_main(refspec: str) -> bool:
    """`main`, a pattern that matches `refs/heads/main`, or the empty destination of `:`, which pushes each matching branch."""
    full = (refspec[1:] if refspec.startswith("+") else refspec).rsplit(":", 1)[-1]
    if "*" in full:
        return fnmatch.fnmatchcase("refs/heads/main", full)
    return _destination(refspec) in ("main", "")


def _lands_on_main(pushes, project_dir: str) -> bool:
    for refspecs, each_branch, folders, settings in pushes:
        if each_branch:
            return True
        folder = project_dir
        for part in folders:
            folder = os.path.join(folder, part)
        branch = None

        def current_branch():
            return run(["git", "rev-parse", "--abbrev-ref", "HEAD"], folder)

        for refspec in refspecs:
            dest = _destination(refspec)
            if _covers_main(refspec):
                return True
            if ":" not in refspec and dest in ("HEAD", "@"):
                if branch is None:
                    branch = current_branch()
                if branch == "main":
                    return True
        if not refspecs:
            # Implicit: `push.default=matching` pushes each branch; else the current branch and its upstream decide.
            if run(["git", *settings, "config", "push.default"], folder) == "matching":
                return True
            upstream = run(
                ["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"],
                folder,
            )
            if current_branch() == "main" or upstream.endswith("/main"):
                return True
    return False


def _state_folder(root):
    """The state folder name below `root` (SF-001): `.governor` when it exists, else `.kerbtap`."""
    old = Path(root) / ".governor"
    return ".governor" if old.exists() or old.is_symlink() else ".kerbtap"


def _log_deny(directory, gate, reason_code):
    """Append one deny line to `<main worktree>/<state folder>/gate-log/events.jsonl` (GEL-001).

    Same line format as `record_event` in the project gates' `commit_scope.py`. The log is
    a local file that any local user can edit. Never raises: the deny does not depend on it.
    """

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=directory, stderr=subprocess.DEVNULL, text=True, timeout=2
        ).strip()

    try:
        common = Path(git("rev-parse", "--git-common-dir"))
        root = (common if common.is_absolute() else Path(directory) / common).resolve().parent
        try:
            branch, head = git("rev-parse", "--abbrev-ref", "HEAD"), git("rev-parse", "HEAD")
        except (subprocess.SubprocessError, OSError, ValueError):
            branch = head = None
        line = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "gate": gate,
            "decision": "deny",
            "reason_code": reason_code,
            "bypass_form": None,
            "bypass_reason": None,
            "expires": None,
            "branch": branch,
            "head": head,
        }
        log = root / _state_folder(root) / "gate-log" / "events.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        ignore = log.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        with log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
    except (subprocess.SubprocessError, OSError, ValueError, TypeError):
        pass


def _shell_call(data):
    """(command, folder) of a Bash or Shell call, or None for any other payload.

    The folder is the first that is not empty: tool_input working_directory, tool_input cwd,
    the payload cwd, CLAUDE_PROJECT_DIR, then ".". A value that is not a string is skipped.
    """
    if not isinstance(data, dict) or data.get("tool_name") not in ("Bash", "Shell"):
        return None
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    if not isinstance(command, str) or not command:
        return None
    for folder in (
        tool_input.get("working_directory"),
        tool_input.get("cwd"),
        data.get("cwd"),
        os.environ.get("CLAUDE_PROJECT_DIR"),
    ):
        if isinstance(folder, str) and folder:
            return command, folder
    return command, "."


def main():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    call = _shell_call(data)
    if call is None:
        sys.exit(0)
    command, project_dir = call
    if "push" not in command:
        sys.exit(0)

    if not _lands_on_main(_pushes(_tokenize(command)), project_dir):
        sys.exit(0)

    # project_dir is where the push runs; CLAUDE_PROJECT_DIR stays the
    # main checkout when the session works in a worktree.

    _log_deny(project_dir, "main_branch_push_guard", "push-to-main")
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "Push targets main. Per feedback_never_build_on_main: ALL work "
                "(features, bug fixes, docs) goes via branch + PR — a direct "
                "push to main is a policy violation. Push a feature branch and "
                "open a PR instead."
            ),
        }
    }
    print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
