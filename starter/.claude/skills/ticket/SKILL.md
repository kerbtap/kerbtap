---
name: ticket
description: "Drive one <KEY> ticket through the delivery discipline: verify live state, verify the fix's mechanism, enumerate the failure dimensions, plan (the planner writes an OpenSpec change; `kerbtap review-brief` decides which reviews it gets), build with the builder agent, self-review, run the review gate's review before the commit and the Codex code review before the push, transition the tracker before the commit, run the pre-push battery, then push, open the PR and merge it when its CI checks are green. Use whenever the user says /ticket <KEY>-NNN, asks to work or pick up a ticket, or starts a sprint ticket. This is the authority for everything inside a single ticket."
---

<!-- Installed example — this file contains project-specific assumptions. Adapt it to this repository or delete it before relying on it. -->
<!-- Placeholders: <KEY> is the tracker project key, <OWNER> the person who decides business and product questions. -->
<!-- The battery table in section 8 names this scaffold's own checks; replace the rows with yours. -->

# Ticket

One ticket per invocation, never batched. This file is the **sequencer and the authority** for a single ticket;
`/sprint-start` wraps it for sprint-wide sequencing and must not restate anything here. Every step ends in one artifact
naming the later step that consumes it. None is a control — nothing verifies a pasted command ran, only that a missing
paste is visible in the transcript.

**Weight first.** A typo, a stale path or a one-line correction skips this skill: make the change, show it, batch it
onto the open branch. Otherwise the tier sets the work:

- **Tier 1:** architectural work, a gate, a reviewed deliverable, or an action that you cannot undo. Every step runs.
- **Tier 2:** each other change that this skill runs.

`kerbtap review-brief required plan|code --tier N` names the reviews each tier gets (REV-010). In Codex, the agent
names have no `kerbtap:` prefix.

## 1 — Verify, never remember

- The <KEY> ticket from the tracker: status, parent, acceptance criteria, the **full description and every comment**.
  Tracker unreachable → say so; never work from a remembered spec. Re-query the moment <OWNER> reports a state change.
- **Name the reader.** Which decision or measurement changes when this lands, and who reads the output? No answer → the
  ticket is closed, not planned.
- `git status`, `git branch -avv` (full reconciliation, not `--short`), `git log --oneline -5`, and the project's latest
  decision record.
- Read every target file whole before planning against it, and confirm every symbol the plan will name with a search.
  A read path returning zero means naming two others, never probing IDs.
- Resuming a branch, stash or worktree older than this session: search its key across the project's logs, then list
  every path its diff touches against the default branch. A WIP dies by ruling or by deletion, and its own notes record
  neither.

A log hit is **context only**, never the evidence for an assertion about current state; a current source read is.

Artifact: those outputs plus each target's path and line count — §1b keys its reads on them.

## 1b — Verify the ticket's mechanism, not only its defect

§1 establishes the defect is real. This establishes the proposed **fix** closes it. A ticket's expected fix is a
hypothesis written by whoever saw the symptom — wrong exactly when the defect is structural.

For every mechanism the fix relies on, read it and write one line naming the `file:line` and what it guarantees:

- **Its predicate**, in full. A filter, a glob or a cutoff decides what the fix reaches; a fix that runs and matches
  nothing looks exactly like a fix that worked.
- **Where its inputs come from** — a clock at execution, a stored value, a constant, a hand-written list.
- **Whether it runs once or repeatedly**, and whether anything re-drives it.
- **What it is barred from touching** — the project's rules may put the surface it needs out of reach.

Then answer in the plan: does this close the defect for **every** case, or only the ones the ticket named? Name the
population it does not reach, or state that none exists. "Pre-existing", "also true elsewhere", "out of scope" and
"harmless" are load-bearing claims, not asides — check what each implicates before using it.

If the mechanism does not hold, re-plan here. Found after a build, it costs the build, the review and the plan.

Artifact: the per-mechanism lines and the "closes it for X, does not reach Y" sentence — §3 carries both.

## 2 — Enumerate the failure dimensions, before building

The expensive defects were never ones a reviewer missed; nobody had named the dimension. Write the matched rows only.

| The diff touches | Enumerate |
|---|---|
| A reviewed deliverable (the review gate's surface) | Each figure's source; agreement with every other document carrying it; only decided decisions relied on. |
| A gate or hook | The violating input it must deny, driven through the real hook. The bypass matrix: env-assignment prefix, the token quoted inside an argument, a message whose quoting breaks the tokenizer, a command run from another worktree or with `git -C`. Fail-closed on unreadable git state. The deny message names only its recorded override. |
| Removal of a capability | Every alternate entry point — env var, CLI flag, direct module call — fails closed. |
| A rule or skill file | Every path it cites resolves; every skill it invokes ships alongside it. |
| "X is safe because Y exists", or any filter, glob or allowlist | Which direction an omission fails, and whether the set is derived or hand-written. Before calling a check strict, run its exact CI command and ask what it declined to judge. |

Each row names its expected observable; the builder runs it and pastes the command, the observation, and what would have
failed had the work been wrong. Every plan also carries a testing, performance and logging section, or an
`N/A because…`.

Artifact: the matched rows.

## 3 — Plan

Decompose. Simplest thing that works first. The plan carries an explicit blocked-on — `build` / `review` / `merge` /
`nothing`, or a decision that is <OWNER>'s. Before promoting a "new risk" into a ticket or a gate, search the project's
decisions and rules for the general class; a re-discovery folds into what already covers it.

The `kerbtap:planner` agent writes the plan as an OpenSpec change in `openspec/changes/<ID>/`, as `openspec/README.md`
describes. Run `kerbtap review-brief required plan --tier N`. Exit code 0: the review is necessary, so send the plan to `kerbtap:reviewer`. Exit code 1: skip this review. Exit code 2: stop and report the message. Ask for
**findings** — severity, the `file:line` proving each, the correction — never "is this ready?". Verify each finding
against source before acting on it and correct what it names, no more.

Artifact: the plan carrying §1b's lines and any findings table.

## 4 — Start

Record the plan and build.

Artifact: the recorded plan. §5 dispatches against it.

## 5 — Build

- **`kerbtap:builder` builds from the plan**, and works only from the planner's plan. The reviewer reviews and never
  authors. Run one builder at a time on the feature branch. Parallel file-mutating agents each get their own worktree:
  for a feature branch, create it yourself (`git worktree add -b <branch> <path> <sha>`) and hand the agent the path,
  because the `isolation: worktree` flag cuts from the default branch.
- The brief carries §2's matched rows verbatim, and any population as the command and its output, never a list typed
  from memory. It says "commit locally, hand me the commit", every round. Exception: when the change touches a path
  that `precommit_review_guard.py` names, or `codex` is not installed, the brief says "stage the change, do not commit,
  and tell me". §6 then reviews the staged change, and the commit comes after it.
- Follow up with an agent that has context, never a fresh dispatch. Review what comes back as if a stranger wrote it
  and re-run at least one binding proof yourself.
- Tests, performance and structured logging ship with the change.

Artifact: the builder's diff and its pasted binding proofs — §6 reviews them; §8 re-runs them.

## 6 — Self-review, then review

Every path confirmed, every symbol
searched, every count beside its population, one mutation per asserted property with its own pasted red.

**Before the commit, a change on the review gate's surface** (the paths that `precommit_review_guard.py` names) gets the project's
`reviewer` agent's adversarial review. In this sequence:

1. Stage the change, and run `kerbtap review package --staged`.
2. Give the two printed paths to the project's `reviewer` agent. Save its final message in `<verdict.md>`. In Codex, the
   agent saves the message and returns the path: use that file as `<verdict.md>`.
3. On `NEEDS-CHANGES`, correct the change, stage it, and start again at step 1.
4. On `PASS`, run `kerbtap review record --from-message <verdict.md> --verdict PASS --reviewer reviewer`.
5. Stage the record: `git add .kerbtap/reviews` (`.governor/reviews` in an older install).
6. Add all the lines of the printed trailer block to the end of the commit message, and commit with
   `PROJECT_REVIEWED=1 PROJECT_REVIEWED_REASON="<why>"`. Never use this with no review.

**After the last build commit and before the push**, run `kerbtap review-brief required code --tier N`. Exit code 0:
the review is necessary, so send the committed change to `kerbtap:reviewer`, which runs Codex on the diff against the base. Exit code 1: skip this review. Exit code 2: stop and report the message. When `codex` is not
installed, the project's `reviewer` agent reviews each staged change before its commit. The plan gets no independent
review. The pull request says so.

**At the second round returning the same class of finding, go back to §1b.**

Artifact: per round, the class named.

## 7 — Tracker before the commit

The transition and its status comment land **before** the matching commit, never after. If the commit is then blocked,
revert the transition. Filing a new ticket needs <OWNER>'s ask; something found while working this ticket is worked in
this ticket.

Artifact: the re-queried ticket — never the write's success response.

## 8 — Commit, the pre-push battery, then land

Feature branch always. One git operation per shell call. Read every modified file end-to-end first, then run the battery
rows the diff matches; a matched row deliberately skipped owes an `N/A because…`.

| The diff touches | Last commands before the push |
|---|---|
| `.claude/hooks/` | `for t in .claude/hooks/test_*.py; do [ -f "$t" ] \|\| continue; python3 "$t"; done` — paste the suite count. |
| Source code | The project's test suite — paste the pass count. |
| A reviewed deliverable | The recorded review, staged in the commit (§6 step 4): `kerbtap review verify HEAD` after the commit. |

Commit with `git commit -F <message-file>`, not a heredoc: an apostrophe in a heredoc breaks the gates' tokenizer, and
the bypass prefix is then not seen.

When the battery is green, the session pushes the branch, opens the PR, and merges it only when its CI checks are green
on the reviewed commit. A commit made after the review, such as the OpenSpec archive, gets its own §6 review before the
push; the new head is then the reviewed commit. On GitHub:

1. Run `gh pr checks <n> --watch` in the background until it ends.
2. Read `gh pr view <n> --json headRefOid,statusCheckRollup`. `headRefOid` must be the reviewed commit, and each check
   must have passed or been skipped. If the head is another commit, stop and find out why.
3. A check did not pass: read its log, fix the cause, run the battery and the §6 review again on the new commit, push,
   and go back to step 1. If the same check fails again for the same cause, leave the PR open and report it.
4. "no checks reported" also exits 1, and is not a failure. If the repository has no CI configuration and the default
   branch head has no checks, say that there is no CI and merge on the battery. If not, read again each minute, five
   reads in total. If there is still no check, leave the PR open and report it.
5. Merge with `gh pr merge <n> --match-head-commit <reviewed commit>` and the repository's merge method.

On another host, use its equivalent of each step. End the turn naming the next buildable ticket, or why none.

Artifact: the pasted battery. `## Done` re-reads it against the landed head.

## Done

Four conditions, each with its own pasted proof; any one failing is stated as failing, never "essentially Done".

1. **Reviewed, green and landed** — the merged head is the reviewed commit (§8), named by its SHA, and its CI
   checks are green: `gh pr view <n> --json headRefOid,mergedAt,statusCheckRollup`. A PR with no CI is stated as such.
2. **Tests verified** — the battery's pass counts at that head, run rather than assumed.
3. **Docs reconciled** — a dated entry in the project's decision record.
4. **Board matches reality** — the re-queried ticket, a clean `git status --short`, `git branch -avv` and the open PRs.
