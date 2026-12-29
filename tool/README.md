# kerbtap

**The delivery discipline of a senior engineering team, installed into Claude Code.**

![kerbtap demo](https://raw.githubusercontent.com/kerbtap/kerbtap/main/demo.gif)

kerbtap installs one way of working into each repository. Each change goes through the same stages: spec, plan review, build, code review, done. A routine change skips the plan review, and a typo skips them all. Hooks run before the tool call and refuse what breaks the rules, every time.

Your company's development guidelines go in `docs/guidelines/` as Markdown, in the ISO/IEC Directives, Part 2 format. `kerbtap init` writes a template there, and the code review checks each change against them.

## Install

```bash
pipx install kerbtap
claude plugin marketplace add kerbtap/kerbtap
claude plugin install kerbtap@kerbtap --scope user
cd /path/to/your/repo
kerbtap init .
kerbtap doctor
```

Reviews need `codex`, and the plan check needs Node.js 22.12 or later.

## Limits

- The hooks see only the tool calls of an agent that runs them: Claude Code, Codex, Cursor or Copilot CLI. Outside them, the git `pre-commit` hook runs the commit gates, and `git commit --no-verify` skips that hook.
- The commit gate does not check that a review took place. It opens when the commit command gives a reason, and it logs the reason.
- By default the review gate covers the `.md` and `.json` files in `docs/`. `kerbtap init --review-code` adds the folders `src/` and `tests/`, and `.py` files. A file in another folder, such as a top-level script, is not covered. A repository with code and no `docs/` folder other than `docs/guidelines/` has no review gate until you use that flag.
- The guideline check is a model's reading of the rules. It can miss a broken rule. A change with no code review is not checked, and the check needs `codex`.
- The guards read the command, not its effect. The push guard judges a push by the folder where the command starts, so `cd other-repo && git push` can reach `main` there. It does not see a push in a script or a variable. `git push --force-with-lease` and `git push origin +branch` are allowed. The credential guard is a partial list: it refuses `cat .env` and `env`, and allows `gh auth token`.
- The skills are procedure, not enforcement: a hook holds the commit, not every stage before it.
- The gate log is a local file. It is not tamper-evident.

## Documentation

- [README](https://github.com/kerbtap/kerbtap#readme)
- [Install guide](https://github.com/kerbtap/kerbtap/blob/main/INSTALL.md)
- [User manual](https://github.com/kerbtap/kerbtap/blob/main/USER-MANUAL.md)
- [Issues](https://github.com/kerbtap/kerbtap/issues)
