# kerbtap: User Manual

For a developer who has just installed kerbtap. Install steps: [`INSTALL.md`](INSTALL.md).

## 1. What you get after the install

Skills (`.claude/skills/`):
- `/sprint-start`: runs a sprint with a plan-first routine.
- `/ticket`: takes one ticket from plan to merged pull request.
- `/wrap-up`: checks the session and writes a handoff.
- `/verify-claims`: checks a claim against its source.
- `frontend-design`: builds and reviews web front ends, with accessibility rules.
- `asd-ste100`: rewrites agent briefs in Simplified Technical English.

Agents: `planner`, `builder`, `reviewer`, `scribe`, `advisor` (plugin), and `researcher` (second plugin; it uses `pwm` when installed, else `WebSearch` and `WebFetch`). `kerbtap init` also adds two project agents: `reviewer`, which gives the verdict that you record for the review gate, and `cloud-devsec`.

Machine-wide gates (plugin):
- `destructive_git_guard`: refuses `git reset --hard`, `git push --force` and similar. It allows `--force-with-lease` and `+branch`.
- `secret_exposure_guard`: refuses common commands that would print a credential, such as `cat .env`. It is a partial list.
- `main_branch_push_guard`: refuses a push that lands on `main`, judged by the folder where the command starts.
- `inline_script_guard`: refuses a long inline `python -c` or `node -e`.
- `ci_config_reminder`: reminds you that local tests do not check CI.
- `session_start_context`: shows the branch, the tree and the last decision.
- `doctrine_context`: adds the working rules to each session.

Per-repository gates (from `kerbtap init`):
- `precommit_review_guard`: refuses a commit to reviewed paths until the command states, with a reason, that the change was reviewed.
- `precommit_doc_consistency_guard`: warns on a canonical doc with no consistency pass.
- `fact_claim_guard`: refuses a statistic with no verified source row.
- `mangled_text_guard`: warns about doubled words and typos.

## 2. How to use it

A typical day: start Claude Code in your repository, make one change with `/ticket <KEY>-NNN` (it plans, builds, reviews, then pushes, opens the PR and merges), and end with `/wrap-up`. `/sprint-start` runs the same discipline across a sprint. `/verify-claims` checks a claim before you write it down.

Each change goes through these stages:

| Stage | What happens | Held by |
|---|---|---|
| **Spec** | Each change becomes an OpenSpec change with one SHALL per requirement. | `planner` agent, `openspec/` from `kerbtap init` |
| **Mechanism check** | Before code, the plan verifies each mechanism the fix relies on. | `/ticket` |
| **Failure dimensions** | The plan lists what the change can break before it is built. | `/ticket` |
| **Plan review** | For architectural or high-risk work, Codex checks the plan; each requirement gets PASS or FAIL. | `reviewer` agent, review contract |
| **Build** | The builder builds from the approved plan and commits locally. | `builder` agent |
| **Code review** | Codex grades the diff on eight criteria, one of them your project guidelines. A serious new finding blocks, and a broken `shall` guideline blocks. | `reviewer` agent, review contract |
| **Commit** | A commit to reviewed paths is refused until the command states, with a reason, that the change was reviewed. Record the verdict first: it is the evidence. | `precommit_review_guard` hook |
| **Claims** | No status claim without a source checked in that turn. | `/verify-claims` |
| **Done** | Landed, tested at the named commit, docs reconciled, tracker matches. | `/ticket` |
| **Sessions** | Starts from measured state; ends with a compliance check and handoff. | `session_start_context` hook, `/wrap-up` |

## 3. Your development guidelines

If your company has development guidelines, kerbtap applies them to each change.

1. Run `kerbtap init`. It writes `docs/guidelines/TEMPLATE.md` when that file is absent. It never replaces a file in `docs/guidelines/`, also with `--force`.
2. Copy the template to `docs/guidelines/<topic>.md`, and replace the example rules with yours.
3. Check the format with `kerbtap review-brief guidelines`. It names each error with its file and line, and exits `2`.

Each rule is a numbered subclause, `### N.M <title>`, with one verbal form. Examples:

- `shall` (a requirement): "An error message shall name the value that caused the error."
- `should` (a recommendation): "A name should be 40 characters or less."
- `may` (a permission): "A function that calls a network service may retry the call."

Write `shall`, not `must`. A rule uses one verbal form only.

The planner lists the rules that apply to each change. The builder follows them and reports each rule that it did not meet. In the code review, a broken `shall` rule blocks, and a broken `should` rule is reported. A plan review or a code review does not start while a guideline has a format error.

Limits:

- kerbtap reads `.md` files only. It refuses Word, PDF, text and HTML files in `docs/guidelines/`.
- A model makes the rule check, so it can miss a broken rule. A naming rule that a tool can check also belongs in a linter.
- A change with no code review is not checked, for example a typo, or a commit made without `/ticket`.
- The check needs `codex`.

## 4. When a gate stops you

A deny message names the rule and the way through. Two gates have a bypass, `precommit_review_guard` and `fact_claim_guard`. It takes a reason:

```bash
MYREPO_REVIEWED=1 MYREPO_REVIEWED_REASON="<why>" git commit …
```

A bypass with no reason is refused. For `fact_claim_guard`, set `MYREPO_CLAIM_VERIFIED=1` and `MYREPO_CLAIM_VERIFIED_REASON` in the environment of the session, because an edit has no command. The machine-wide gates have no bypass: run the command yourself. Each deny and bypass is one line in `.kerbtap/gate-log/events.jsonl`. Shadow mode shows what the review gate would block, without a block: set `precommit_review_guard` to `shadow` in `.kerbtap/gate-mode.json`.

That file is in the main worktree; an older install has it in `.governor/`. Change it, a hook or `.claude/settings.json` in your own editor: `kerbtap init` denies these files to Claude's edit tools. To let Claude edit one, first remove its rule from `permissions.deny` in `.claude/settings.json`: `Edit(//**/.kerbtap/gate-mode.json)` or `Edit(//**/.governor/gate-mode.json)` for the mode file, `Edit(/.claude/hooks/**)` or `Edit(/.claude/git-hooks/**)` for a hook, `Edit(/.claude/settings.json)` for the settings. The next `kerbtap init` puts the rules back.

## 5. Check that it works

Run `kerbtap doctor`. The two commit gates and the git hook report `fires`, `silent`, `stuck`, `crashed`, `not wired` or `not installed`. `(shadow)` after a result means that the gate warns and does not block: the doc gate always works this way. Doctor does not check `fact_claim_guard`, `mangled_text_guard` or the machine-wide hooks. Doctor does not show whether Claude Code runs the hooks in a live session. Doctor runs the gate files of the repository, so use it only in a repository that you trust. A gate with a command that kerbtap did not write is `not wired`.

## 6. Limits, and `/ship` and `/steward`

- `/ship` and `/steward`: the kerbtap hooks do not examine a git command that Claude Code runs outside a tool call. The other limits are in the [README Limits section](README.md#limits).
- Codex, Cursor and Copilot CLI run the same project gates. Their steps and limits are in [INSTALL.md](INSTALL.md#10-other-agents).

## 7. Extras

`kerbtap change-record` prints the Agentic Change Record for one change: commits, then five headings. It shows how the change was authorized, bound to policy, verified and approved, with every bypass on the way. Paste it into the PR body before you merge. A PR number needs `gh`; a branch name does not. Example: `kerbtap change-record 42`.

`kerbtap generate` writes the Evidence Pack, six files built from the repository's history, for whoever asks how AI-written code gets checked. Paths and author emails are stripped unless you pass `--internal`.

```bash
kerbtap generate /path/to/your/repo -o ./evidence-pack
```

This Evidence Pack is evidence reviewed and packaged from named systems. It does not claim to be tamper-evident, audit-grade or certified.

## 8. Troubleshooting

- **`HONESTY GUARD TRIPPED — pack not written`** (exit 3): a generated file has a barred word. The error names it.
- **Pull-request evidence is missing**: `gh` is not installed or not authenticated.
- **`git commit` was blocked**: read the deny message. It names the rule and the way through.
- **`unverified empirical claim`**: add the primary source's row to the sources ledger, then retry.

## 9. See also

- [`README.md`](README.md): what kerbtap is, how to install it, and its limits.
- [`INSTALL.md`](INSTALL.md): install and verify the machine and project tiers.
