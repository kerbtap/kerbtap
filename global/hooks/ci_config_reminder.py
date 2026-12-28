#!/usr/bin/env python3
"""PostToolUse hook — remind about CI verification after editing config files.

Fires after Edit/Write (and an apply_patch text) to GitHub Actions workflows, pre-commit config,
pyproject.toml, or requirements.txt. Injects a reminder that local
pytest does not validate CI and new tools must be added to dep metadata.
"""
import json
import os
import re
import sys

CI_CONFIG_PATTERNS = [
    r"\.github/workflows/.*\.ya?ml$",
    r"\.pre-commit-config\.yaml$",
    r"pyproject\.toml$",
    r"requirements\.txt$",
]

REMINDER = """CI/BUILD CONFIG MODIFIED: {file}

Local pytest does NOT validate CI. You must push and watch the run:
  git push && gh run watch $(gh run list --branch <branch> --limit 1 --json databaseId -q '.[0].databaseId')

If you added a tool (ruff, mypy, etc.), confirm it's in the project's dep
management — CI will fail otherwise:
  - Runtime deps → requirements.txt
  - Dev deps → [dependency-groups].dev in pyproject.toml
  - Or explicit pip install in the workflow itself

Past failure: ruff added to CI but not to requirements → every push failed
until the fix was shipped."""


def patch_paths(tool_input):
    """The file each ``*** Add File``, ``*** Update File`` and ``*** Move to`` line of an apply_patch text names.

    Codex sends the text as ``tool_input.command``, Copilot CLI as ``tool_input`` itself. A moved file has
    its new path; a deleted file is not named. Any other value gives ``[]``.
    """
    text = tool_input.get("command") if isinstance(tool_input, dict) else tool_input
    if not isinstance(text, str):
        return []
    paths = []
    started = False
    for line in text.splitlines():
        if not started:
            started = line.strip() == "*** Begin Patch"
        elif line.startswith("*** End Patch"):
            break
        elif line.startswith(("*** Add File: ", "*** Update File: ")):
            paths.append(line.split(": ", 1)[1].strip())
        elif line.startswith("*** Delete File: "):
            paths.append("")
        elif line.startswith("*** Move to: ") and paths:
            paths[-1] = line.split(": ", 1)[1].strip()
    return [path for path in paths if path]


def edited_files(data):
    """The files this call wrote: ``file_path`` or ``path``, else each file of an apply_patch text."""
    tool_input = data.get("tool_input")
    if isinstance(tool_input, dict) and (tool_input.get("file_path") or tool_input.get("path")):
        file_path = tool_input.get("file_path") or tool_input.get("path")
        return [file_path] if isinstance(file_path, str) else []
    cwd = data.get("cwd")  # a patch path is relative to the payload cwd
    return [os.path.join(cwd, path) if isinstance(cwd, str) and cwd else path for path in patch_paths(tool_input)]


def main():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)
    if not isinstance(data, dict):
        sys.exit(0)

    tool_name = data.get("tool_name", "")
    if tool_name not in ("Edit", "Write", "apply_patch"):
        sys.exit(0)

    files = [f for f in edited_files(data) if any(re.search(p, f) for p in CI_CONFIG_PATTERNS)]
    if not files:
        sys.exit(0)

    text = REMINDER.format(file=", ".join(files))
    if os.environ.get("COPILOT_PROJECT_DIR"):
        output = {"additionalContext": text}
    else:
        output = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}
    print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
