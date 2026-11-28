# kerbtap

**The delivery discipline of a senior engineering team, installed into Claude Code.**

![kerbtap demo](https://raw.githubusercontent.com/kerbtap/kerbtap/main/demo.gif)

kerbtap installs one way of working into each repository. Each change goes through the same stages: spec, plan review, build, code review, done. Hooks run before the tool call and refuse what breaks the rules, every time.

## Install

```bash
pipx install kerbtap
claude plugin marketplace add kerbtap/kerbtap
claude plugin install kerbtap@kerbtap --scope user
cd /path/to/your/repo
kerbtap init .
kerbtap doctor
```

Reviews need `codex` installed.

## Limits

- The hooks see only what Claude Code does. Outside it, the git `pre-commit` hook runs the commit gates, and `git commit --no-verify` skips it.
- The skills are procedure, not enforcement: a hook holds the commit, not every stage before it.
- The gate log is a local file. It is not tamper-evident.

## Documentation

- [README](https://github.com/kerbtap/kerbtap#readme)
- [Install guide](https://github.com/kerbtap/kerbtap/blob/main/INSTALL.md)
- [User manual](https://github.com/kerbtap/kerbtap/blob/main/USER-MANUAL.md)
- [Issues](https://github.com/kerbtap/kerbtap/issues)
