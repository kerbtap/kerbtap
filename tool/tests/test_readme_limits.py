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


# --- SDOC-001: the public pages state the limits of the guards -----------------------------

PAGES = ("README.md", "tool/README.md")

# The exact sentences of the limits that the two pages share.
GUARD_LIMITS = {
    "a reason opens the commit gate": (
        "The commit gate does not check that a review took place. It opens when the commit command gives a "
        "reason, and it logs the reason."
    ),
    "no review gate without docs/": (
        "By default the review gate covers the `.md` and `.json` files in `docs/`. `kerbtap init --review-code` "
        "adds the folders `src/` and `tests/`, and `.py` files. A file in another folder, such as a top-level "
        "script, is not covered. A repository with code and no `docs/` folder other than `docs/guidelines/` has no review gate until you use "
        "that flag."
    ),
    "guards read the command": (
        "The guards read the command, not its effect. The push guard judges a push by the folder where the "
        "command starts, so `cd other-repo && git push` can reach `main` there. It does not see a push in a "
        "script or a variable. `git push --force-with-lease` and `git push origin +branch` are allowed. The "
        "credential guard is a partial list: it refuses `cat .env` and `env`, and allows `gh auth token`."
    ),
}

# The limit that only the PyPI page states, and the limits that only the README states.
PYPI_LIMITS = {
    "hooks see only the tool calls of an agent": (
        "The hooks see only the tool calls of an agent that runs them: Claude Code, Codex, Cursor or Copilot "
        "CLI. Outside them, the git `pre-commit` hook runs the commit gates, and `git commit --no-verify` "
        "skips that hook."
    ),
}


def page_limits(page: str) -> dict[str, str]:
    return {**(LIMITS if page == "README.md" else PYPI_LIMITS), **GUARD_LIMITS}


def check_page_limits(page: str, text: str) -> list[str]:
    section = limits_section(text)
    if not section:
        return [f"{page}: no Limits section"]
    return [f"{page}: missing limit: {label}" for label, sentence in page_limits(page).items() if sentence not in section]


def _page(page: str) -> str:
    require_source(REPO / page)
    return (REPO / page).read_text(encoding="utf-8")


def test_each_public_page_states_the_guard_limits() -> None:
    for page in PAGES:
        assert check_page_limits(page, _page(page)) == [], page


def test_a_missing_guard_limit_is_reported() -> None:
    for page in PAGES:
        text = _page(page)
        assert check_page_limits(page, text.replace("## Limits", "## Other")) == [f"{page}: no Limits section"]
        for label, sentence in page_limits(page).items():
            assert check_page_limits(page, text.replace(sentence, "")) == [f"{page}: missing limit: {label}"], (page, label)


# --- no page says that a record opens the commit gate --------------------------------------

RECORD_OPENS_GATE = (
    re.compile(r"until (?:a|the|an) (?:review|verdict)(?: or (?:a|the) verdict)? (?:is|was) recorded", re.I),
    re.compile(r"(?:with )?no recorded review", re.I),
    re.compile(r"without (?:a|the) recorded (?:review|verdict)", re.I),
)
PUBLIC_DOCUMENTS = (
    "README.md", "tool/README.md", "INSTALL.md", "USER-MANUAL.md", "starter/README.md",
    "docs/launch/phase-1-kit.md", "docs/public-launch-plan.md",
)


def record_claims(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    return [m.group(0) for pattern in RECORD_OPENS_GATE for m in pattern.finditer(flat)]


def test_no_page_says_a_record_opens_the_gate() -> None:
    found = {page: record_claims(_page(page)) for page in PUBLIC_DOCUMENTS}
    assert {page: claims for page, claims in found.items() if claims} == {}


def test_a_record_claim_is_found() -> None:
    assert record_claims("A commit is refused until a review is recorded.")
    assert record_claims("refused until the verdict is recorded")
    assert record_claims("a commit to reviewed paths with no recorded review")
    assert not record_claims("is refused until the command states, with a reason, that it was reviewed.")
