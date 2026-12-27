"""The README Limits section states what the gates do not cover.

`check_limits` returns a list of problems; the test of the shipped README expects an empty list, and
the fixture test edits one limit at a time and expects the check to name it.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import require_source

REPO = Path(__file__).resolve().parents[2]

# Each limit, by label, as its exact sentences in the README.
LIMITS = {
    "git hooks are off while /ship or /steward watches a pull request": (
        "Claude Code turns it off for its own commits while `/ship` or `/steward` watches a pull request."
    ),
    "shell command can still change the gate files": (
        "`kerbtap init` stops Claude's edit tools from changing the installed hooks, `.claude/settings.json` "
        "and `gate-mode.json`. A shell command, such as a script, can still change these files."
    ),
    "machine-wide guards do not run in a cloud session": (
        "In a Claude Code cloud session the plugin does not load, so the machine-wide guards do not run."
    ),
}


def limits_section(text: str) -> str:
    match = re.search(r"^## Limits\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return re.sub(r"\s+", " ", match.group(1)) if match else ""


def check_limits(readme: str) -> list[str]:
    section = limits_section(readme)
    if not section:
        return ["README has no Limits section"]
    return [f"missing limit: {label}" for label, sentence in LIMITS.items() if sentence not in section]


def _readme() -> str:
    require_source(REPO / "README.md")
    return (REPO / "README.md").read_text(encoding="utf-8")


def test_readme_states_the_three_limits() -> None:
    assert check_limits(_readme()) == []


def test_a_missing_limit_is_reported() -> None:
    readme = _readme()
    for label, sentence in LIMITS.items():
        problems = check_limits(readme.replace(sentence, ""))
        assert problems == [f"missing limit: {label}"], label
    edits = {
        "git hooks are off while /ship or /steward watches a pull request": [
            ("turns it off", "leaves it on"),
            ("turns it off", "never turns it off"),
        ],
        "shell command can still change the gate files": [
            ("installed hooks", "X"),
            ("`.claude/settings.json`", "X"),
            ("`gate-mode.json`", "X"),
        ],
    }
    for label, pairs in edits.items():
        for old, new in pairs:
            edited = readme.replace(LIMITS[label], LIMITS[label].replace(old, new))
            assert check_limits(edited) == [f"missing limit: {label}"], (label, old, new)
