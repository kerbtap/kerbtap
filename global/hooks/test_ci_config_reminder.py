#!/usr/bin/env python3
"""Integration test for ci_config_reminder.py.

Drives the real hook as a subprocess with a PostToolUse payload on stdin and reads the reminder back from
stdout. Each case that must warn is paired with one that must stay silent. ``COPILOT_PROJECT_DIR`` and
``CLAUDE_PROJECT_DIR`` are set or removed in each case, so the result never depends on the shell that runs it.

Run: ``python3 global/hooks/test_ci_config_reminder.py`` (exit 0 = all pass).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "ci_config_reminder.py"
WORKFLOW = ".github/workflows/ci.yml"


def run(payload: dict, copilot: bool = False):
    env = {k: v for k, v in os.environ.items() if k not in ("COPILOT_PROJECT_DIR", "CLAUDE_PROJECT_DIR")}
    if copilot:
        env["COPILOT_PROJECT_DIR"] = "/nonexistent"
    return subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload), text=True, capture_output=True, env=env
    )


def check_claude_edit_warns() -> str | None:
    p = run({"tool_name": "Edit", "tool_input": {"file_path": WORKFLOW}})
    try:
        text = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        return f"out={p.stdout!r}"
    return None if WORKFLOW in text else f"out={p.stdout!r}"


def check_other_file_is_silent() -> str | None:
    p = run({"tool_name": "Edit", "tool_input": {"file_path": "src/app.py"}})
    return None if p.returncode == 0 and p.stdout == "" else f"out={p.stdout!r}"


def check_copilot_edit_warns() -> str | None:
    """OH-002: a Copilot `create` and `edit` payload names its file as `path`."""
    problems = []
    for name, tool in (("create", "Write"), ("edit", "Edit")):
        p = run({"tool_name": tool, "tool_input": {"path": WORKFLOW}})
        if WORKFLOW not in p.stdout:
            problems.append(f"{name}: out={p.stdout!r}")
    return "; ".join(problems) or None


def check_wrong_type_is_silent() -> str | None:
    problems = []
    for tool_input in ({"file_path": 5}, {"path": ["x"]}, "text", None):
        p = run({"tool_name": "Edit", "tool_input": tool_input})
        if p.returncode != 0 or p.stdout != "":
            problems.append(f"{tool_input!r}: rc={p.returncode} out={p.stdout!r}")
    return "; ".join(problems) or None


def check_copilot_context_shape() -> str | None:
    """OH-003: with COPILOT_PROJECT_DIR the text is a top-level additionalContext; without it, as before."""
    payload = {"tool_name": "Edit", "tool_input": {"file_path": WORKFLOW}}
    copilot = json.loads(run(payload, copilot=True).stdout)
    claude = json.loads(run(payload).stdout)
    text = claude["hookSpecificOutput"]["additionalContext"]
    if set(copilot) != {"additionalContext"} or copilot["additionalContext"] != text:
        return f"copilot out={copilot!r}"
    if claude["hookSpecificOutput"]["hookEventName"] != "PostToolUse":
        return f"claude out={claude!r}"
    return None


# --- an apply_patch text (CDX-004) ---------------------------------------------


def _patch(*blocks) -> str:
    return "*** Begin Patch\n" + "\n".join(blocks) + "\n*** End Patch\n"


def _forms(patch: str, cwd: str) -> dict:
    """Codex: the text in tool_input.command. Copilot CLI: the text is tool_input itself."""
    return {
        "codex": {"tool_name": "apply_patch", "tool_input": {"command": patch}, "cwd": cwd},
        "copilot": {"tool_name": "Edit", "tool_input": patch, "cwd": cwd},
    }


def check_patch_warns() -> str | None:
    """One warning names each CI file of the patch, a moved file by its new path; the paths start at cwd."""
    patch = _patch(
        "*** Add File: src/app.py", "+x",
        "*** Update File: .github/workflows/ci.yml", "@@", "+x",
        "*** Update File: old.txt", "*** Move to: pyproject.toml", "@@", "+x",
        "*** Delete File: requirements.txt",
    )
    problems = []
    for form, payload in _forms(patch, "/work/repo").items():
        p = run(payload)
        try:
            text = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
        except (ValueError, KeyError, TypeError):
            problems.append(f"{form}: out={p.stdout!r}")
            continue
        for name in ("/work/repo/" + WORKFLOW, "/work/repo/pyproject.toml"):
            if name not in text:
                problems.append(f"{form}: {name} not named: {text!r}")
        for name in ("/work/repo/src/app.py", "/work/repo/requirements.txt"):
            if name in text:
                problems.append(f"{form}: {name} is no CI file here: {text!r}")
    return "; ".join(problems) or None


def check_patch_other_files_are_silent() -> str | None:
    patch = _patch("*** Update File: src/app.py", "@@", "+x", "*** Add File: docs/a.md", "+x")
    problems = []
    for form, payload in _forms(patch, "/work/repo").items():
        p = run(payload)
        if p.returncode != 0 or p.stdout != "":
            problems.append(f"{form}: rc={p.returncode} out={p.stdout!r}")
    return "; ".join(problems) or None


def check_patch_wrong_types_are_silent() -> str | None:
    problems = []
    for tool_input in ({"command": 5}, {"command": ["x"]}, {"command": "not a patch"}, 7):
        p = run({"tool_name": "apply_patch", "tool_input": tool_input, "cwd": "/work/repo"})
        if p.returncode != 0 or p.stdout != "":
            problems.append(f"{tool_input!r}: rc={p.returncode} out={p.stdout!r}")
    patch = _patch("*** Update File: " + WORKFLOW, "@@", "+x")
    p = run({"tool_name": "apply_patch", "tool_input": {"command": patch}, "cwd": 5})
    if p.returncode != 0:
        problems.append(f"cwd 5: rc={p.returncode} out={p.stdout!r}")
    return "; ".join(problems) or None


TESTS = [
    check_claude_edit_warns,
    check_other_file_is_silent,
    check_copilot_edit_warns,
    check_wrong_type_is_silent,
    check_copilot_context_shape,
    check_patch_warns,
    check_patch_other_files_are_silent,
    check_patch_wrong_types_are_silent,
]


def main() -> None:
    failures = []
    for test in TESTS:
        try:
            result = test()
        except Exception as exc:  # a crashed test is a failed test
            result = f"{type(exc).__name__}: {exc}"
        if result is None:
            print(f"pass: {test.__name__}")
        else:
            failures.append(f"FAIL: {test.__name__}: {result}")
    if failures:
        print("\n".join(failures), file=sys.stderr)
        print(f"\n{len(failures)}/{len(TESTS)} case(s) failed", file=sys.stderr)
        sys.exit(1)
    print(f"\nall {len(TESTS)} cases passed")


if __name__ == "__main__":
    main()
