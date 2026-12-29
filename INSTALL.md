# Installing kerbtap

## 1. Requirements

| Needed | For |
|---|---|
| Claude Code, git | the plugin, its hooks and the tool |
| Python 3.11+ for the tool, `python3` 3.9+ for the hooks | each hook runs as `python3 <hook>`. `init` and `install-machine` refuse an older `python3` |
| `codex` | the code review and the plan review |
| Node.js 22.12+ | the plan check, `npx @fission-ai/openspec` |
| `gh`, authenticated (optional) | pull-request evidence in the Evidence Pack |

## 2. What the commands do

- `pipx install kerbtap`: installs the `kerbtap` tool.
- `claude plugin marketplace add kerbtap/kerbtap`: adds the plugin marketplace to Claude Code.
- `claude plugin install kerbtap@kerbtap --scope user`: installs the plugin for every repository on this machine.
- `kerbtap init .`: installs the project tier into the current repository.
- `kerbtap doctor`: checks the two commit gates and the git hook.
- `kerbtap install-machine --marketplace kerbtap/kerbtap`: runs the plugin steps in one command, for the machine tier, and installs both plugins.

The research agent is a second plugin. It uses `pwm` when `pwm` is installed, and `WebSearch` and `WebFetch` when it is not:

```bash
claude plugin install kerbtap-research@kerbtap --scope user
```

## 3. What `kerbtap init` does

- Derives the bypass prefix from the directory name: `carbonLedger` gets `CARBONLEDGER_REVIEWED`. `--prefix` overrides it.
- Points each gate at the surfaces it finds, and drops any gate with no surface. It prints the dropped gates.
- Writes `CLAUDE.md`, with a hook table, only when the repository has none.
- Writes `docs/guidelines/TEMPLATE.md` when that file is absent. It never replaces a file in `docs/guidelines/`, also with `--force`. The template is Markdown with the clauses `1 Scope`, `2 Normative references` and `3 Terms and definitions`, then numbered rules, each with one of `shall`, `should` and `may`. Steps and limits: [USER-MANUAL.md](USER-MANUAL.md#3-your-development-guidelines).
- In a git work tree, installs a `pre-commit` hook that runs the commit gates on commits made outside Claude Code.
- Runs the installed gate tests and exits `1` if any fail. Flags: `kerbtap init --help`.
- Surface `docs/`: the review gate covers `.md` and `.json` under `docs/`. The fact-claim gate is installed, and `docs/sources-ledger.md` is created.
- Surface code (`src/`, `tests/` or a top-level `.py`): `--review-code` adds the folders `src/` and `tests/`, and `.py` files, to the review gate. Without a `docs/` folder other than `docs/guidelines/`, the gate then covers only the `.py` files in `src/` and `tests/`. A top-level script is not covered. With no `docs/` folder other than `docs/guidelines/` and without the flag, `init` installs no review gate.

## 4. An existing `.claude/` or `CLAUDE.md`

- `init` merges `.claude/settings.json`: it replaces the kerbtap hook entries, keeps your other entries, and saves the old file as `settings.json.governor-backup-<UTC time>`.
- A changed scaffold file under `.claude/hooks`, `.claude/git-hooks`, `rules`, `agents` or `skills`, or under `openspec/` (with `--codex`, also `.codex/agents` and `.agents/skills`), stops the install and writes nothing. Diff the named files and commit, then use `--force`, which overwrites only those files.
- `init` never replaces your `CLAUDE.md`. Run `kerbtap merge-claude-md`: it adds the kerbtap block at the end of the file, keeps a backup, and shows the diff.

## 5. Check the install

`kerbtap doctor` shows whether the review gate, the doc gate and the git hook fire as wired, and exits `1` when one is broken. It does not check `fact_claim_guard`, `mangled_text_guard` or the machine-wide hooks. In a repository with no review gate, a correct install shows `precommit_review_guard: not installed` and `git adapter: fires (shadow)`, and exits `0`. It does not check a live session: `/hooks` inside Claude Code lists the wired hooks. `claude plugin list` shows `kerbtap@kerbtap`.

## 6. Upgrade

```bash
pipx upgrade kerbtap
claude plugin marketplace update kerbtap
claude plugin update kerbtap@kerbtap
kerbtap init
kerbtap doctor
```

When `init` names a file, diff it, then re-run with `--force`. An upgrade also adds `docs/guidelines/TEMPLATE.md` when that file is absent.

## 7. Older installs

A release before 0.3 needs `kerbtap install-machine`. It installs the plugin, removes the kerbtap hook wiring from `~/.claude/settings.json` (the old file is kept as `settings.json.governor-backup-<UTC time>`), and moves the files an earlier release copied into `~/.claude/` to `~/.claude/governor-legacy-<UTC time>/`. It moves files and never deletes them. A machine that holds the plugin under the old name `governor` stops before any change.

Run these two commands in order, then start a new Claude Code session. `claude plugin marketplace remove governor` also uninstalls `governor@governor` and `governor-research@governor`, and deletes their saved plugin data:

```bash
claude plugin marketplace remove governor
kerbtap install-machine --marketplace kerbtap/kerbtap
```

## 8. From source (contributors)

```bash
git clone https://github.com/kerbtap/kerbtap.git
cd kerbtap/tool
pipx install --editable .
```

To install a wheel built from the checkout, run `python -m pip wheel --no-deps -w dist ./tool` from the checkout root, then `pipx install <wheel>`.

## 9. Troubleshooting

- **`error: externally-managed-environment`**: install with `pipx install --editable .`.
- **`scaffold not found at … — is this the kerbtap repository?`**: rebuild the wheel from a checkout.
- **`… need Python 3.9+`** (or `no python3 on PATH`): put a Python 3.9+ `python3` first on `PATH`, then re-run.
- **`these files in … differ from kerbtap's copies`**: diff the named file before you use `--force`.
- **`cannot derive an env-var prefix from directory name …`**: pass `--prefix NAME`.
- **`hook tests … FAILED`** (exit code 1): run each failing `test_*.py` directly to see the case that failed.

## 10. Other agents

The gates are the same files in `.claude/hooks/`. After an upgrade, run `kerbtap init` for them too.

**Codex**

```bash
codex plugin marketplace add kerbtap/kerbtap
codex plugin add kerbtap@kerbtap
kerbtap init --codex
```

Start Codex in the repository, trust the project, open `/hooks` and review each kerbtap hook. Until you do, Codex skips the hooks, and only the git `pre-commit` hook runs the commit gates. Codex asks for a new review when a hook changes.

- The plugin adds the machine-wide gates and the working rules.
- `kerbtap init --codex` does all that `kerbtap init` does. It also writes `.codex/hooks.json`, the skills in `.agents/skills/`, the agents in `.codex/agents/`, and an `AGENTS.md` that points to `CLAUDE.md`. It keeps your own hooks and your own `AGENTS.md`. With your own `AGENTS.md`, add a line that tells Codex to read `CLAUDE.md`.
- To upgrade, run `kerbtap init --codex` again. Plain `kerbtap init` does not change the Codex files.
- The `reviewer` agent runs `claude`, so a review needs Claude Code. In Codex, a skill is `$ticket`, not `/ticket`.
- `kerbtap doctor` checks the Codex commit gates too. It cannot see if you trusted the project or reviewed the hooks.
- Codex can edit the files in `.claude/hooks/`. The rules that stop Claude's edit tools do not apply to it.

**GitHub Copilot CLI**

```bash
copilot plugin marketplace add kerbtap/kerbtap
copilot plugin install kerbtap@kerbtap
kerbtap init .
```

- The plugin adds the machine-wide gates and the working rules. `kerbtap init` adds the project gates.
- Copilot CLI runs the hooks of a repository only in a folder that you trust.

**Cursor**

Run `kerbtap init .`. Cursor runs the hooks in `.claude/settings.json` when **Include Third-Party Plugins, Skills, and Other Configs** is on, in Settings, Agents, Third-Party Imports. It is on by default.

- Cursor sends the whole file for each edit, so `fact_claim_guard` checks each figure in the document, not only the new ones.
- Cursor allows the action when a hook crashes or times out.
- The machine-wide gates are not tested in Cursor.

## 11. See also

- [`README.md`](README.md): what kerbtap is, how to install it, and its limits.
- [`USER-MANUAL.md`](USER-MANUAL.md): how to use it: the lifecycle, every gate and the Evidence Pack.
