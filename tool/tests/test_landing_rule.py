"""The shipped /ticket and /sprint-start merge only when CI is green on the reviewed commit.

Each check returns a list of problems. The tests of the shipped text expect an empty list; the
fixture tests edit the shipped text and expect the check to name the problem.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import require_source

REPO = Path(__file__).resolve().parents[2]
TICKET = "starter/.claude/skills/ticket/SKILL.md"
SPRINT = "starter/.claude/skills/sprint-start/SKILL.md"
ROOT_TICKET = ".claude/skills/ticket/SKILL.md"
ROOT_CLAUDE = "CLAUDE.md"

MERGE_RULE = (
    "the session pushes the branch, opens the PR, and merges it only when its CI checks are green "
    "on the reviewed commit"
)
LANDING_ORDER = (
    "A commit made after the review",
    "gets its own §6 review",
    "gh pr checks <n> --watch",
    "`headRefOid` must be the reviewed commit",
    "read its log, fix the cause",
    "--match-head-commit <reviewed commit>",
)
NO_CHECKS_ORDER = (
    '"no checks reported"',
    "no CI configuration and the default branch head has no checks",
    "five reads in total",
    "leave the PR open and report it",
)
DONE_PHRASES = (
    "the merged head is the reviewed commit",
    "its CI checks are green",
    "headRefOid,mergedAt,statusCheckRollup",
    "A PR with no CI is stated as such",
)


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Join wrapped lines, so a phrase that continues on the next line still matches."""
    return re.sub(r"\s+", " ", text)


def section8(text: str) -> str:
    match = re.search(r"\n## 8 .*?(?=\n## Done)", text, re.S)
    return match.group(0) if match else ""


def done_item1(text: str) -> str:
    match = re.search(r"\n1\. \*\*.*?(?=\n2\. \*\*)", text[text.find("\n## Done"):], re.S)
    return match.group(0) if match else ""


def landing_text(text: str) -> str:
    match = re.search(r"When the battery is green, the session pushes.*?or why none\.", text, re.S)
    return match.group(0) if match else ""


def _in_order(flat: str, phrases: tuple[str, ...], where: str) -> list[str]:
    problems = []
    pos = 0
    for phrase in phrases:
        found = flat.find(phrase, pos)
        if found < 0:
            problems.append(f"{where}: missing or out of order: {phrase}")
        else:
            pos = found + len(phrase)
    return problems


def landing_problems(ticket: str) -> list[str]:
    flat = _flat(section8(ticket))
    problems = _in_order(flat, LANDING_ORDER, "§8")
    if re.search(r"needs no review", flat):
        problems.append("§8: a path is exempt from review")
    return problems


def no_checks_problems(ticket: str) -> list[str]:
    return _in_order(_flat(section8(ticket)), NO_CHECKS_ORDER, "§8 no-checks step")


def done_problems(ticket: str) -> list[str]:
    flat = _flat(done_item1(ticket))
    return [f"Done item 1: missing: {p}" for p in DONE_PHRASES if p not in flat]


def sprint_problems(ticket: str, sprint: str) -> list[str]:
    problems = []
    for name, text in (("ticket", ticket), ("sprint-start", sprint)):
        flat = _flat(text)
        if MERGE_RULE not in flat:
            problems.append(f"{name}: missing the merge rule")
        if re.search(r"(push|merge) is <OWNER>", flat, re.I):
            problems.append(f"{name}: gives the push or the merge to <OWNER>")
    if "`/ticket` §8" not in _flat(sprint):
        problems.append("sprint-start: does not name `/ticket` §8")
    return problems


NO_WAIT_SENTENCE = "Do not wait for an approval of the plan"


def plan_approval_problems(sprint: str) -> list[str]:
    flat = _flat(sprint)
    problems = []
    if NO_WAIT_SENTENCE not in flat:
        problems.append(f"sprint-start: missing: {NO_WAIT_SENTENCE}")
    rest = flat.replace(NO_WAIT_SENTENCE, "")
    if re.search(r"approv", rest, re.I):
        problems.append("sprint-start: a word that starts with 'approv'")
    if "waits for the call" in rest:
        problems.append("sprint-start: waits for the call")
    if "let <OWNER> decide" in rest:
        problems.append("sprint-start: lets <OWNER> decide")
    return problems


# --- the shipped text -------------------------------------------------------------------


def test_shipped_ticket_waits_for_green_ci() -> None:
    assert landing_problems(_read(TICKET)) == []


def test_shipped_done_names_the_ci_proof() -> None:
    assert done_problems(_read(TICKET)) == []


def test_shipped_ticket_handles_a_pr_with_no_checks() -> None:
    assert no_checks_problems(_read(TICKET)) == []


def test_shipped_sprint_start_follows_the_ticket_rule() -> None:
    assert sprint_problems(_read(TICKET), _read(SPRINT)) == []


def test_shipped_sprint_start_waits_for_no_plan_approval() -> None:
    assert plan_approval_problems(_read(SPRINT)) == []


def test_this_repository_merges_only_on_green_ci() -> None:
    require_source(ROOT_TICKET, ROOT_CLAUDE)
    shipped, root = _read(TICKET), _read(ROOT_TICKET)
    assert landing_text(shipped) and landing_text(shipped) == landing_text(root)
    assert done_item1(shipped) and done_item1(shipped) == done_item1(root)
    assert "merge it when its CI checks are green" in _flat(_read(ROOT_CLAUDE))


# --- the checks refuse what they must ---------------------------------------------------


def test_ticket_text_without_ci_wait_is_reported() -> None:
    fixture = "\n## 8 — Land\n\nWhen the battery is green, push the branch, open the PR and merge it.\n\n## Done"
    problems = landing_problems(fixture + "\n")
    assert any("gh pr checks <n> --watch" in p for p in problems)
    assert any("--match-head-commit" in p for p in problems)


def test_ticket_text_without_the_commit_comparison_is_reported() -> None:
    text = _read(TICKET).replace("`headRefOid` must be the reviewed commit", "the head is fine")
    assert landing_problems(text) == ["§8: missing or out of order: `headRefOid` must be the reviewed commit"]


def test_ticket_text_with_an_unreviewed_later_commit_is_reported() -> None:
    text = _read(TICKET).replace("gets its own §6 review", "needs no review when it changes only `openspec/`")
    problems = landing_problems(text)
    assert "§8: missing or out of order: gets its own §6 review" in problems
    assert "§8: a path is exempt from review" in problems


def test_done_text_without_the_reviewed_commit_is_reported() -> None:
    text = _read(TICKET).replace("the merged head is the reviewed commit", "the merge happened")
    assert done_problems(text) == ["Done item 1: missing: the merged head is the reviewed commit"]


def test_sprint_start_text_with_an_approval_stop_is_reported() -> None:
    old = (
        "## Phase 2 — Approval gate (hard stop)\n\nWrite nothing until <OWNER> explicitly approves. "
        "You are a disciplined orchestrator who waits for the call.\n"
        "Plan deeply, and let <OWNER> decide."
    )
    problems = plan_approval_problems(old)
    assert problems == [
        "sprint-start: missing: Do not wait for an approval of the plan",
        "sprint-start: a word that starts with 'approv'",
        "sprint-start: waits for the call",
        "sprint-start: lets <OWNER> decide",
    ]


def test_sprint_start_text_with_owner_push_is_reported() -> None:
    old = "- Push is <OWNER>'s — surface the exact command, never run it."
    problems = sprint_problems(_read(TICKET), old)
    assert "sprint-start: missing the merge rule" in problems
    assert "sprint-start: gives the push or the merge to <OWNER>" in problems
    assert "sprint-start: does not name `/ticket` §8" in problems
    assert "sprint-start: gives the push or the merge to <OWNER>" in sprint_problems(
        _read(TICKET), "Merge is <OWNER>'s."
    )
