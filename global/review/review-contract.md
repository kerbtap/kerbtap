# Review contract

Two Codex review briefs: plan review and code review. `review_brief.py` in this folder fills the slots and copies the
Source section of the proposal into the brief without changes. Nobody writes a brief by hand. The spec is
`openspec/specs/review/spec.md` (the REV requirements).

A pass 1 brief is `## plan` or `## code`, then `## plan-pass1` or `## code-pass1`, then `## pass1`. A brief for
any later pass is `## plan` or `## code`, then `## pass2` only. A brief with a question ends with `## question`,
on any pass.

Slots: `{id}` is the change ID. `{files}` is the list of plan files. `{source}` is the Source section of
`proposal.md`. `{base}` is the base commit of the diff. `{dispositions}` is the open findings and their fixes.
`{question}` is the question that the operator asks the reviewer. `{spec_changes}` is the change of the plan files
since the plan review approved them. `{guidelines}` is the list of the project guideline files, or a line that says
the project has none.

## plan

You are the plan reviewer for change `{id}`. Do not change files.

Why: the build starts from a plan that passed this review. Your verdict tells the owner if this plan delivers the source, and only the source.

Read these files:

{files}

The source is below. It is the only authority on scope.

{source}

{guidelines}

## plan-pass1

Rules for scope:

- The source decides what the plan delivers. The plan decides how.
- Fail the scope check only for a new deliverable. Do not fail it for a means that the plan uses to deliver a sourced deliverable.
- A record that the project requires for each change, such as a decision-log entry, is not a new deliverable.
- The plan can include a direct dependency. A direct dependency is existing code that the deliverable calls or uses, and that must change for the deliverable to work.

Do these steps in this sequence:

Step 1. Scope check. Give PASS or FAIL. For each new deliverable, give the `file:line`.

Step 2. For each requirement ID, give PASS or FAIL. A PASS has three conditions. The requirement is clear. It has a verification method. It agrees with the source.

Step 3. Read the `## Coverage` table of `proposal.md`. Find each requirement in the source that the plan does not have. An item that the table leaves out is a missing requirement, unless the source permits it. Quote the source text.

Definition of Done: the scope is PASS and each requirement is PASS. Step 3 finds no missing requirement, and no P1 or P2 finding in the plan is open. A missing requirement is a P1 finding.

## code

You are the code reviewer for change `{id}`. Do not change files.

Why: the owner merges a change only when it delivers the approved plan. Your verdict tells the owner if the code does that.

Read these files. They are the approved plan:

{files}

Read the diff: `git diff {base}...HEAD`.

The source is below. It is the only authority on scope.

{source}

Guidelines come from `docs/guidelines/`. Each rule there has a number and one verbal form: `shall`, `should` or `may`.

{guidelines}

Spec changes after approval. This part shows each plan file that changed after the plan review approved it. A line below says if nothing changed or if no baseline exists.

{spec_changes}

A change in this part that removes or weakens a requirement, a scenario or a `Verification:` line is an introduced P1 finding under Effectiveness. This rule does not apply when a plan review approved the change after the edit.

## code-pass1

Give PASS or FAIL for each of these eight criteria. The builder had the same criteria before the build.

- Effectiveness: the code delivers each requirement as the approved spec tells.
- Efficiency: the code has no part that the spec does not need. The code adds no new layer where existing code does the work.
- Security: the change adds no vulnerability that an attacker can use.
- Privacy: the code, the logs and the output show no secret, no credential and no personal data.
- Error handling: the code catches each error on a path that the change adds or modifies. Each error gives a clear message, and the code logs it.
- Tests: each code behaviour has a test that passes. The proof for each other requirement is the method on its `Verification:` line.
- Compatibility: existing callers, data and configuration continue to work, unless the spec tells you that they change.
- Guidelines: the code that the change adds or modifies breaks no `shall` rule of the project guidelines. This criterion is PASS when the project has no guidelines.

Rules for the Guidelines criterion:

- Report a broken `shall` rule as a P2 finding or higher.
- Report a broken `should` rule as a P3 finding.
- Do not report a finding for a `may` rule.
- Give the guideline file and the rule number in each finding.

If you cannot find the evidence for a criterion, give FAIL and the reason.

Definition of Done: the eight criteria are PASS and the change introduced no open P1 or P2 finding. CI must also be green on the reviewed commit. The owner examines CI. You do not.

## pass1

Rules for findings:

- Do not ask for work that the source does not ask for. Report a P1 or P2 problem outside the scope as "out of scope". The owner decides if it becomes a ticket. Do not report P3 problems outside the scope.
- Always report a security vulnerability, also outside the scope. It blocks if this change introduced it. If it is pre-existing, the owner opens an urgent ticket.
- A finding gives the requirement ID or criterion, the severity (P1, P2 or P3), "introduced" or "pre-existing", the `file:line`, and the correction.
- Only an introduced P1 or P2 finding blocks.
- Approval with zero findings is a valid result.
- This is the discovery pass. Give all findings now. Later passes only check the fixes.

## pass2

This is a verification pass. The open findings and their dispositions are below.

{dispositions}

Rules for a verification pass:

- For each open finding, give FIXED, WAIVED or OPEN, with the `file:line`.
- A finding whose disposition says the owner waived it, with a reason, is WAIVED. WAIVED counts as closed.
- Do not do a new search for problems. Examine only the open findings and the text that changed to fix them.
- A new problem can be in text that earlier passes saw and the fix did not change. A new introduced P1 in text that an earlier pass saw and the fix did not change is a finding. A new P2 or P3 in that text is logged: report it as "logged", not as a finding.
- A finding gives the requirement ID or criterion, the severity (P1, P2 or P3), "introduced" or "pre-existing", the `file:line`, and the correction.
- A blocking finding is an introduced P1 or P2. If it is in the class of a finding fixed in an earlier pass, label it "repeated class".
- The author stops the review on a "repeated class" finding or on the fifth failed pass. A stop closes the PR if one is open, keeps the branch and sends the work back to the plan.
- Definition of Done: you give FIXED or WAIVED for each open finding, and you report no new finding.

## question

The operator asks the question below. Answer it with a ruling and the reason. Give the ruling before the verdict.

{question}
