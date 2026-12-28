#!/usr/bin/env python3
"""Integration test for mangled_text_guard.py.

Drives the real hook as a subprocess with a PostToolUse payload on stdin and reads the warning back from stdout.
Each case that must warn is paired with one that must stay silent. ``COPILOT_PROJECT_DIR`` and
``CLAUDE_PROJECT_DIR`` are set or removed in each case, so the result never depends on the shell that runs it.

Run: ``python3 .claude/hooks/test_mangled_text_guard.py`` (exit 0 = all pass).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "mangled_text_guard.py"
MANGLED = "Start the free free trial today.\n"
CLEAN = "Start the free trial today.\n"


def run(payload: dict, copilot: bool = False):
    env = {k: v for k, v in os.environ.items() if k not in ("COPILOT_PROJECT_DIR", "CLAUDE_PROJECT_DIR")}
    if copilot:
        env["COPILOT_PROJECT_DIR"] = "/nonexistent"
    return subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload), text=True, capture_output=True, env=env
    )


def written(tmp: Path, text: str) -> str:
    target = tmp / "note.md"
    target.write_text(text, encoding="utf-8")
    return str(target)


def check_claude_edit_warns(tmp: Path) -> str | None:
    p = run({"tool_name": "Edit", "tool_input": {"file_path": written(tmp, MANGLED)}})
    try:
        text = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        return f"out={p.stdout!r}"
    return None if "doubled word" in text else f"out={p.stdout!r}"


def check_clean_file_is_silent(tmp: Path) -> str | None:
    p = run({"tool_name": "Edit", "tool_input": {"file_path": written(tmp, CLEAN)}})
    return None if p.returncode == 0 and p.stdout == "" else f"out={p.stdout!r}"


def check_copilot_edit_warns(tmp: Path) -> str | None:
    """OH-002: a Copilot `create` and `edit` payload names its file as `path`."""
    target = written(tmp, MANGLED)
    problems = []
    for name, tool in (("create", "Write"), ("edit", "Edit")):
        p = run({"tool_name": tool, "tool_input": {"path": target}})
        if "doubled word" not in p.stdout:
            problems.append(f"{name}: out={p.stdout!r}")
    return "; ".join(problems) or None


def check_wrong_type_is_silent(tmp: Path) -> str | None:
    problems = []
    for tool_input in ({"file_path": 5}, {"path": ["x"]}, "text", None):
        p = run({"tool_name": "Edit", "tool_input": tool_input})
        if p.returncode != 0 or p.stdout != "":
            problems.append(f"{tool_input!r}: rc={p.returncode} out={p.stdout!r}")
    return "; ".join(problems) or None


def check_copilot_context_shape(tmp: Path) -> str | None:
    """OH-003: with COPILOT_PROJECT_DIR the text is a top-level additionalContext; without it, as before."""
    payload = {"tool_name": "Edit", "tool_input": {"file_path": written(tmp, MANGLED)}}
    copilot = json.loads(run(payload, copilot=True).stdout)
    claude = json.loads(run(payload).stdout)
    text = claude["hookSpecificOutput"]["additionalContext"]
    if set(copilot) != {"additionalContext"} or copilot["additionalContext"] != text:
        return f"copilot out={copilot!r}"
    if claude["hookSpecificOutput"]["hookEventName"] != "PostToolUse":
        return f"claude out={claude!r}"
    return None


# --- an apply_patch text (CDX-004) ---------------------------------------------


def _patch(*blocks):
    return "*** Begin Patch\n" + "\n".join(blocks) + "\n*** End Patch\n"


def _forms(patch, cwd):
    """Codex: the text in tool_input.command. Copilot CLI: the text is tool_input itself."""
    return {
        "codex": {"tool_name": "apply_patch", "tool_input": {"command": patch}, "cwd": cwd},
        "copilot": {"tool_name": "Edit", "tool_input": patch, "cwd": cwd},
    }


def check_patch_warns(tmp: Path) -> str | None:
    """The paths of the patch are relative to the payload cwd; one warning names each damaged file."""
    (tmp / "a.md").write_text(MANGLED, encoding="utf-8")
    (tmp / "moved.md").write_text(MANGLED, encoding="utf-8")
    (tmp / "clean.md").write_text(CLEAN, encoding="utf-8")
    patch = _patch(
        "*** Update File: a.md", "@@", "-old", "+" + MANGLED.rstrip("\n"),
        "*** Update File: clean.md", "@@", " " + CLEAN.rstrip("\n"),
        "*** Update File: before.md", "*** Move to: moved.md", "@@", "+x",
        "*** Delete File: gone.md",
    )
    problems = []
    for form, payload in _forms(patch, str(tmp)).items():
        p = run(payload)
        try:
            text = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
        except (ValueError, KeyError, TypeError):
            problems.append(f"{form}: out={p.stdout!r}")
            continue
        if "doubled word" not in text or str(tmp / "a.md") not in text or str(tmp / "moved.md") not in text:
            problems.append(f"{form}: must name a.md and moved.md: {text!r}")
        if "clean.md" in text or "gone.md" in text:
            problems.append(f"{form}: named a file that has no damage: {text!r}")
    return "; ".join(problems) or None


def check_patch_clean_is_silent(tmp: Path) -> str | None:
    (tmp / "clean.md").write_text(CLEAN, encoding="utf-8")
    patch = _patch("*** Update File: clean.md", "@@", "+" + CLEAN.rstrip("\n"), "*** Add File: missing.md", "+x")
    problems = []
    for form, payload in _forms(patch, str(tmp)).items():
        p = run(payload)
        if p.returncode != 0 or p.stdout != "":
            problems.append(f"{form}: rc={p.returncode} out={p.stdout!r}")
    return "; ".join(problems) or None


def check_patch_wrong_types_are_silent(tmp: Path) -> str | None:
    problems = []
    for tool_input in ({"command": 5}, {"command": ["x"]}, {"command": "not a patch"}, 7):
        p = run({"tool_name": "apply_patch", "tool_input": tool_input, "cwd": str(tmp)})
        if p.returncode != 0 or p.stdout != "":
            problems.append(f"{tool_input!r}: rc={p.returncode} out={p.stdout!r}")
    patch = _patch("*** Update File: a.md", "@@", "+x")
    p = run({"tool_name": "apply_patch", "tool_input": {"command": patch}, "cwd": 5})
    if p.returncode != 0 or p.stdout != "":
        problems.append(f"cwd 5: rc={p.returncode} out={p.stdout!r}")
    return "; ".join(problems) or None


TESTS = [
    check_claude_edit_warns,
    check_clean_file_is_silent,
    check_copilot_edit_warns,
    check_wrong_type_is_silent,
    check_copilot_context_shape,
    check_patch_warns,
    check_patch_clean_is_silent,
    check_patch_wrong_types_are_silent,
]


def main() -> None:
    failures = []
    for test in TESTS:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                result = test(Path(tmp))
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
