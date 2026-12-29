# review Specification

## Purpose
Codex plan review and code review: input, criteria, Definition of Done, passes and review level.

## Requirements

### Requirement: REV-001 No scope creep
The builder and the reviewer SHALL add no deliverable that the source does not contain, except a direct
dependency: existing code the deliverable calls or uses that must change for the deliverable to work.
Verification: inspection of the review prompts in `global/review/review-contract.md`.

#### Scenario: Reviewer asks for unrelated work
- **WHEN** a finding asks for work outside the source and is not a direct dependency
- **THEN** it does not block; if P1 or P2 it goes to the owner as a candidate ticket, if P3 it is dropped

#### Scenario: Security exception
- **WHEN** the reviewer finds a security vulnerability outside the scope
- **THEN** it reports it; it blocks if this change introduced it, and goes to the owner as an urgent ticket if not

### Requirement: REV-002 What versus how
The plan review SHALL fail scope only for a new deliverable, never for a means the plan chose to deliver a
sourced one or for a record that the project requires for each change: the source decides what is delivered, the
plan decides how.
Verification: `python3 scripts/test_review_brief.py`; inspection of the plan-review prompt in `global/review/review-contract.md`.

#### Scenario: Plan adds a telemetry line to measure a sourced change
- **WHEN** the plan adds a mechanism that serves a sourced deliverable
- **THEN** the scope check does not fail on it

#### Scenario: Plan adds the record that the project requires
- **WHEN** a pass 1 plan brief is built
- **THEN** it says that a record the project requires for each change, such as a decision-log entry, is not a new deliverable
`Verification: test_contract_scope_and_shall_rules`

### Requirement: REV-003 Plan review
The plan review SHALL receive the proposal (the brief), the specs and `tasks.md`, and return a scope PASS or FAIL
followed by one PASS or FAIL per requirement ID.
Verification: `test_plan_brief_copies_source_verbatim` in `scripts/test_review_brief.py`.

#### Scenario: Plan adds an unrequested feature
- **WHEN** the plan includes a deliverable that traces to no source item and is not a direct dependency
- **THEN** the scope check fails

### Requirement: REV-004 Plan review Definition of Done
The plan review SHALL be done when scope is PASS, every requirement is PASS, Step 3 finds no missing requirement, and no P1 or P2 finding in the plan is open.
Verification: inspection of the Definition of Done in `global/review/review-contract.md` `## plan-pass1`.

#### Scenario: One requirement fails
- **WHEN** scope is PASS and one requirement is FAIL
- **THEN** the plan review is not done

### Requirement: REV-005 Code review
The code review SHALL receive the approved plan (the proposal as the brief, the specs and `tasks.md`) and the
diff, and return PASS or FAIL on each of eight criteria that the builder also receives before it builds.
Verification: `test_code_brief_has_eight_criteria` in `scripts/test_review_brief.py`.

#### Scenario: Criteria
- **WHEN** the reviewer scores the diff
- **THEN** each criterion is PASS only when:
  - Effectiveness: every requirement is delivered as the approved spec says
  - Efficiency: no code the spec does not need; no new layer where existing code does the job
  - Security: the change adds no exploitable vulnerability
  - Privacy: no secret, credential or personal data exposed in code, logs or output
  - Error handling: every error on a path the change adds or modifies is caught, has a clear message, and is logged
  - Tests: every code behaviour has a test that passes; every other requirement is proven as its Verification line
    states
  - Compatibility: existing callers, data and config still work, unless the spec says otherwise
  - Guidelines: the code that the change adds or modifies breaks no `shall` rule of the project's guidelines; PASS
    when the project has none

#### Scenario: Missing evidence
- **WHEN** the reviewer cannot find evidence for a criterion
- **THEN** that row is FAIL with the reason, never an assumed PASS

### Requirement: REV-006 Code review Definition of Done
The code review SHALL be done when all eight criteria are PASS, no P1 or P2 finding introduced by the change is
open, and CI is green on the reviewed commit.
Verification: inspection of the Definition of Done in `global/review/review-contract.md` `## code-pass1`.

#### Scenario: CI red after approval
- **WHEN** the reviewer passes all eight criteria and CI fails on that commit
- **THEN** the code review is not done

### Requirement: REV-007 Findings
Each finding SHALL name its requirement ID or criterion, its severity (P1-P3), and whether this change introduced
it; only an introduced P1 or P2 blocks.
Verification: inspection of the finding rules in `global/review/review-contract.md` `## pass1`.

#### Scenario: Pre-existing defect
- **WHEN** the reviewer finds a P2 defect in code the change did not touch
- **THEN** it does not block and goes to the owner as a candidate ticket

### Requirement: REV-009 Telemetry
Each run of `review_brief.py log` SHALL append one line to `<state folder>/telemetry/reviews.jsonl` with the change ID,
review type, passes, open blockers and out-of-scope findings.
Verification: `python3 scripts/test_review_brief.py`, the log cases.

#### Scenario: Pilot read-out
- **WHEN** the owner reads the file after two runs of `log` for one change
- **THEN** it has one line for each run, with the change ID, the review type and the counts

### Requirement: REV-010 Review level
`KERBTAP_REVIEW_LEVEL` SHALL set which work gets each Codex review: 1 all Tier 2+ work gets both; 2 (default)
the code review covers Tier 2+ and the plan review Tier 1 and architectural work only; 3 both cover Tier 1 and
architectural work only. `GOVERNOR_REVIEW_LEVEL`, the old name, counts only when `KERBTAP_REVIEW_LEVEL` is unset or empty.
Verification: `python3 scripts/test_review_brief.py`, the review-level matrix.

#### Scenario: Variable unset
- **WHEN** the two variables are unset or empty and the work is Tier 2
- **THEN** the code review is required and the plan review is not

#### Scenario: Variable unset, Tier 1
- **WHEN** the two variables are unset or empty and the work is Tier 1
- **THEN** both reviews are required

#### Scenario: Unknown value
- **WHEN** `KERBTAP_REVIEW_LEVEL` is `4`
- **THEN** `review_brief.py required` exits 2 and names the valid values

### Requirement: REV-011 A repeated finding class stops the review
A review SHALL stop on a failed pass whose blocking finding is in a class already fixed on this change, or on the fifth failed pass, and on a stop the author closes the PR if one is open, keeps the branch and goes back to the plan.
Verification: inspection of `CLAUDE.md` `## Codex` and ticket skill §6.

#### Scenario: Same class again
- **WHEN** a pass fails with a blocking finding in the class that an earlier fix on this change closed
- **THEN** the review stops, the PR closes if one is open, the branch stays, and the work goes back to the plan

#### Scenario: Fifth failed pass
- **WHEN** the fifth pass fails, with blocking findings in classes not fixed before
- **THEN** the review stops the same way

#### Scenario: A new class before the fifth failed pass
- **WHEN** the third pass fails with a blocking finding in a class not fixed before
- **THEN** the author fixes the class and the review continues

### Requirement: REV-012 The contract carries the stop rule
The `## pass2` rules of `global/review/review-contract.md` SHALL tell the reviewer to label a blocking finding "repeated class" when it is in the class of a finding fixed in an earlier pass, and SHALL state that the author stops the review on a repeated class or on the fifth failed pass.
Verification: `check("pass 2 brief carries the stop rule (REV-012)", ...)` in `scripts/test_review_brief.py`.

#### Scenario: Pass 2 brief
- **WHEN** `review_brief.py brief <ID> code --pass 2` builds a brief
- **THEN** the brief contains "repeated class" and "fifth failed pass"
`Verification: the check above`

### Requirement: REV-013 A plan-review log keeps a copy of the approved plan
`review_brief.py log <ID> plan` with `--blockers 0` SHALL copy the change's `proposal.md` and each `specs/*/spec.md` to `<state folder>/telemetry/approved-specs/<ID>/`, replacing any earlier copy for that ID, and add the SHA-256 of each copied file to the telemetry line.
Verification: `python3 scripts/test_review_brief.py`.

#### Scenario: a plan pass with no blocker is logged
- **WHEN** `log CHG-1 plan --blockers 0` runs on a change with a proposal and one spec file
- **THEN** both files are under `approved-specs/CHG-1/` with their bytes unchanged, and the telemetry line has a `specs` map from each path to its SHA-256
`Verification: test_plan_log_copies_approved_plan`

#### Scenario: a later approved pass replaces the copy
- **WHEN** a spec file is edited and `log CHG-1 plan --blockers 0` runs again
- **THEN** the copy holds the edited text, and a file deleted from the change since the first pass is gone from the copy
`Verification: test_plan_log_replaces_copy`

#### Scenario: a failed pass after approval keeps the approved copy
- **WHEN** `log CHG-1 plan --blockers 0` ran, a spec file was then edited, and `log CHG-1 plan --blockers 1` runs
- **THEN** the copy still holds the text of the approved pass, and the new line has no `specs` map
`Verification: test_failed_plan_pass_keeps_copy`

#### Scenario: a code-review log copies nothing
- **WHEN** `log CHG-1 code` runs
- **THEN** `approved-specs/CHG-1/` is unchanged and the line has no `specs` map
`Verification: test_code_log_copies_nothing`

### Requirement: REV-014 The code brief shows each spec change since approval
`review_brief.py brief <ID> code` SHALL fill the `{spec_changes}` slot with a unified diff of each file of `proposal.md` and `specs/*/spec.md` that differs from its approved copy, or, when no approved copy exists, from the file as first committed in `{base}...HEAD`.
Verification: `python3 scripts/test_review_brief.py`.

#### Scenario: a SHALL line edited after approval
- **WHEN** the plan was logged, then a SHALL line was edited
- **THEN** the brief's spec-changes section holds the old and the new SHALL line
`Verification: test_code_brief_shows_edited_shall`

#### Scenario: a Verification line edited after approval
- **WHEN** the plan was logged, then a scenario's `Verification:` line was edited
- **THEN** the section holds the old and the new line
`Verification: test_code_brief_shows_edited_verification`

#### Scenario: a requirement deleted after approval
- **WHEN** the plan was logged, then one requirement block was deleted
- **THEN** the section holds each deleted line with a `-` prefix
`Verification: test_code_brief_shows_deleted_requirement`

#### Scenario: a spec file deleted or added after approval
- **WHEN** the plan was logged, then one spec file was deleted and another added
- **THEN** the section holds the whole deleted file as removed and the whole added file as added
`Verification: test_code_brief_shows_deleted_and_added_file`

#### Scenario: no plan review, spec edited after its first commit
- **WHEN** no plan was logged, the spec was committed on the branch, and a later commit edited it
- **THEN** the section holds that edit
`Verification: test_code_brief_uses_first_branch_commit`

#### Scenario: no approved copy and no committed spec
- **WHEN** no plan was logged and the spec is not committed in `{base}...HEAD`
- **THEN** the section says that no baseline exists, and does not say that the spec has no change
`Verification: test_code_brief_without_baseline`

#### Scenario: the approved copy is missing but the log line exists
- **WHEN** the telemetry has a plan line for the ID with a `specs` map and the copy folder is deleted
- **THEN** the section says that the approved copy is missing, and does not say that the spec has no change
`Verification: test_code_brief_missing_copy`

#### Scenario: no change since approval
- **WHEN** the plan was logged and no plan file changed after it
- **THEN** the section says that the spec has no change since approval
`Verification: test_code_brief_no_spec_change`

### Requirement: REV-017 The code brief names its baseline
`review_brief.py brief <ID> code` SHALL print to stderr the baseline it compared against: the approved copy with its telemetry timestamp, the first branch commit with its short SHA, or no baseline.
Verification: `python3 scripts/test_review_brief.py`.

#### Scenario: each baseline is named
- **WHEN** the code brief is built with an approved copy, then with only a committed spec, then with neither
- **THEN** stderr names the approved copy and its timestamp, then the commit's short SHA, then no baseline
`Verification: test_code_brief_names_baseline`

### Requirement: REV-015 A weakened spec is a P1 finding
The `## code` section of `review-contract.md` SHALL carry the `{spec_changes}` slot and the rule that a change in it that removes or weakens a requirement, a scenario or a `Verification:` line is an introduced P1 finding under Effectiveness.
Verification: `python3 scripts/test_review_brief.py`.

#### Scenario: the code brief carries the rule on each pass
- **WHEN** a code brief is built for pass 1 and for pass 2
- **THEN** both carry the spec-changes section and the P1 rule
`Verification: test_code_brief_carries_spec_rule`

### Requirement: REV-018 A new P1 in old text blocks a later review
The `## pass2` rules of `global/review/review-contract.md` SHALL make a new introduced P1 a finding that blocks, also when it is in text that earlier passes saw and the fix did not change.
Verification: `python3 scripts/test_review_brief.py`.

#### Scenario: pass 2 brief
- **WHEN** a plan brief and a code brief are built for pass 2
- **THEN** each one says that such a P1 is a finding, and that a P2 or P3 in that text is "logged"
`Verification: test_pass2_new_p1_blocks`

### Requirement: REV-019 The script owns the SHALL count
Step 2 of the plan review in `global/review/review-contract.md` SHALL give the conditions of a PASS without a count of the SHALLs.
Verification: `python3 scripts/test_review_brief.py`.

#### Scenario: pass 1 plan brief
- **WHEN** a pass 1 plan brief is built
- **THEN** Step 2 names three conditions and has no `SHALL`
`Verification: test_contract_scope_and_shall_rules`

### Requirement: REV-020 The verbal form sets the severity
The review contract SHALL tell the reviewer to report a broken `shall` rule as P2 or higher, a broken `should` rule as P3, and no finding for a `may` rule, each finding with the guideline file and the rule number.
Verification: `test_contract_guideline_severity` in `scripts/test_review_brief.py`.

#### Scenario: Pass 1 code brief
- **WHEN** a pass 1 code brief is built
- **THEN** it has the three rules and asks for the file and the rule number
