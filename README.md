# kerbtap

[![PyPI](https://img.shields.io/pypi/v/kerbtap)](https://pypi.org/project/kerbtap/)
[![CI](https://github.com/kerbtap/kerbtap/actions/workflows/ci.yml/badge.svg)](https://github.com/kerbtap/kerbtap/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://pypi.org/project/kerbtap/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

**The delivery discipline of a senior engineering team, installed into Claude Code.**

![kerbtap demo](demo.gif)

## Why

- **Every project works differently.** kerbtap installs one way of working into each repository, so all your projects follow the same process.
- **Teaching Claude a new project takes too long.** `kerbtap init .` adds the agents, skills and rules in one command.
- **Claude can ignore the rules you write.** A rule in `CLAUDE.md` is text that Claude can skip. A hook runs before the tool call and refuses the command every time.
- **Requirements and process change from project to project.** Each change goes through the same stages: spec, plan review, build, code review, done. A routine change skips the plan review, and a typo skips them all.

## What it does

Once installed, Claude Code in your repository:
- plans each change before it writes code. A second model (Codex) reviews the code, and also the plan when the change is architectural or high-risk;
- cannot commit to your reviewed paths until it states, with a reason, that the change was reviewed. Each refusal and each statement is logged;
- cannot push to `main`, run `git push --force` or `git reset --hard`, or print a credential with a command such as `cat .env`;
- checks each change against your development guidelines in `docs/guidelines/`, written in the ISO/IEC Directives, Part 2 format. A broken `shall` rule blocks the code review;
- starts each session from the branch, the working tree and the last decision, and ends it with a handoff.

## Install

```bash
pipx install kerbtap
claude plugin marketplace add kerbtap/kerbtap
claude plugin install kerbtap@kerbtap --scope user
cd /path/to/your/repo
kerbtap init .
kerbtap doctor
```

The plugin adds the agents, the review contract and the machine-wide hooks to every Claude Code session. `kerbtap init` adds the project gates, the skills, `openspec/` and a git `pre-commit` hook to one repository. Reviews need `codex`, and the plan check needs Node.js 22.12 or later. Details: [INSTALL.md](INSTALL.md).

## Other agents

- **Codex:** `kerbtap init --codex` adds the project gates, the skills and the agents. Claude Code then reviews what Codex builds.
- **Cursor and GitHub Copilot CLI:** both read `.claude/settings.json`, so the project gates that `kerbtap init` installs run there too.

Steps and limits: [INSTALL.md](INSTALL.md#10-other-agents).

## Limits

- The hooks see only the tool calls of an agent that runs them: Claude Code, Codex, Cursor or Copilot CLI. Outside them, the git `pre-commit` hook runs the commit gates, and `git commit --no-verify` skips that hook. Claude Code turns it off for its own commits while `/ship` or `/steward` watches a pull request.
- The commit gate does not check that a review took place. It opens when the commit command gives a reason, and it logs the reason.
- By default the review gate covers the `.md` and `.json` files in `docs/`. `kerbtap init --review-code` adds the folders `src/` and `tests/`, and `.py` files. A file in another folder, such as a top-level script, is not covered. A repository with code and no `docs/` folder other than `docs/guidelines/` has no review gate until you use that flag.
- The guideline check is a model's reading of the rules. It can miss a broken rule. A change with no code review is not checked, and the check needs `codex`.
- The guards read the command, not its effect. The push guard judges a push by the folder where the command starts, so `cd other-repo && git push` can reach `main` there. It does not see a push in a script or a variable. `git push --force-with-lease` and `git push origin +branch` are allowed. The credential guard is a partial list: it refuses `cat .env` and `env`, and allows `gh auth token`.
- `kerbtap init` stops Claude's edit tools from changing the installed hooks, `.claude/settings.json` and `gate-mode.json`. A shell command, such as a script, can still change these files.
- In a Claude Code cloud session the plugin does not load, so the machine-wide guards do not run. The project gates run in a session that starts with one repository, and not in a project thread.
- The skills are procedure, not enforcement: a hook holds the commit, not every stage before it.
- The gate log is a local file. It is not tamper-evident.
- Copilot CLI ignores `permissions.deny`, so its edit tools can change the installed hooks. The Cursor behaviour is tested with the tool calls that Cursor documents, not in a live Cursor session.
- Codex runs the hooks only in a project that you trust, and only after you review them in `/hooks`. It can edit the files in `.claude/hooks/`.

## Documentation

- [INSTALL.md](INSTALL.md): install, upgrade and verify.
- [USER-MANUAL.md](USER-MANUAL.md): how to use it: the lifecycle stage by stage, every gate, and the Evidence Pack.
- [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [LICENSE](LICENSE) (Apache 2.0)
