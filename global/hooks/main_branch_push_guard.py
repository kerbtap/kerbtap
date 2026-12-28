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
- implicit: a plain ``git push`` while on main, or from a checkout whose
  upstream is ``<remote>/main``.

Runs in ``permissionDecision: "deny"`` mode — ``"ask"`` is silently
auto-approved when ``skipAutoPermissionPrompt: true`` is set in the user's
settings, which made the previous soft-block a no-op. Server-side branch
protection is the real control; this hook is the local fast-fail.
"""
from __future__ import annotations

import io
import json
import os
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
        source = _Source(command)
        lex = shlex.shlex(source, posix=True, punctuation_chars="".join(_PUNCTUATION))
        lex.whitespace = " \t\r"
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return []


# Global git options that take a separate value, and push options that do.
_GIT_VALUE_OPTS = {"-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"}
_PUSH_VALUE_OPTS = {"--push-option", "--repo", "--receive-pack", "--exec"}
_ALL_BRANCH_OPTS = {"--all", "--branches", "--mirror"}


def _pushes(tokens: list[str]) -> list[tuple[list[str], bool, list[str]]]:
    """Each ``git push`` in the command as (refspecs, pushes-each-branch, -C folders)."""
    pushes = []
    for i, token in enumerate(tokens):
        if token != "git":
            continue
        j = i + 1
        folders = []
        while j < len(tokens) and tokens[j].startswith("-"):
            if tokens[j] == "-C" and j + 1 < len(tokens):
                folders.append(tokens[j + 1])
                j += 2
            elif tokens[j] in _GIT_VALUE_OPTS:
                j += 2
            else:
                j += 1
        if tokens[j : j + 1] != ["push"]:
            continue
        j += 1
        positionals = []
        each_branch = False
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
            elif arg in _ALL_BRANCH_OPTS:
                each_branch = True
            elif arg in _PUSH_VALUE_OPTS or (
                arg.startswith("-") and arg[1:2] not in ("", "-") and arg.find("o", 1) == len(arg) - 1
            ):
                # A group of short options that ends in `o` takes the next argument.
                j += 1
            elif not arg.startswith("-"):
                positionals.append(arg)
        # First positional is the remote; the rest are refspecs.
        pushes.append((positionals[1:], each_branch, folders))
    return pushes


def _destination(refspec: str) -> str:
    """The branch name a refspec pushes to: no `+`, no text before the last `:`, no `refs/heads/`."""
    dest = refspec[1:] if refspec.startswith("+") else refspec
    dest = dest.rsplit(":", 1)[-1]
    for prefix in ("refs/heads/", "heads/"):
        if dest.startswith(prefix):
            return dest[len(prefix) :]
    return dest


def _lands_on_main(pushes, project_dir: str) -> bool:
    for refspecs, each_branch, folders in pushes:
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
            if dest == "main":
                return True
            if ":" not in refspec and dest in ("HEAD", "@"):
                if branch is None:
                    branch = current_branch()
                if branch == "main":
                    return True
        if not refspecs:
            # Implicit: the current branch and its upstream decide.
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
