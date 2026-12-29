# claude-starter

A reusable per-repo Claude Code scaffold. `kerbtap init` installs it into a project.

## Promote vs copy — what lives where

Claude Code merges two layers. The **user level** (`~/.claude/`) applies to *every* project
automatically — you never copy it. This scaffold is only the **per-repo** layer (`<repo>/.claude/`
+ `<repo>/CLAUDE.md`) that a project carries in its own git history.

| Layer | Location | Action |
|---|---|---|
| Settings, plugins, global agents/hooks/skills, global doctrine | the kerbtap plugin | Install it once: `claude plugin install kerbtap@kerbtap --scope user` |
| Project hook wiring, project agents/skills/rules, project rules | `<repo>/.claude/` + `<repo>/CLAUDE.md` | `kerbtap init` installs it. Then fill the project sections of `CLAUDE.md` |

## Already global (no action needed)

- **Plugins** (your code-review tool, issue tracker, etc.).
- **Generic safety hooks** (destructive-git, secret-exposure, inline-script, main-branch-push, ci-config-reminder) and the **session-start context injector** (`session_start_context.py`, which opens every session with the branch, working tree, recent commits, and newest decision-log entry) in the kerbtap plugin — they fire in every repo, so this scaffold's `settings.json` does NOT re-wire them.
- **Universal ways-of-working** live in the kerbtap plugin. Keep the per-repo `CLAUDE.md` about *this* project only.

## New-project recipe

```
cd <newrepo> && kerbtap init
```

That is the supported path, and the only one. `kerbtap init` copies this scaffold and then **adapts** it: it derives the bypass env prefix from the repository directory name and renames every `PROJECT_*` occurrence across the hooks, `settings.json` and `CLAUDE.md`; it detects which surfaces the repo actually has and points each gate at those; it **drops** the gates whose surface is absent rather than leaving them wired at defaults, and prints what it dropped; and it runs the installed gate tests, failing the install if any fail.

**Copying this directory by hand is not supported.** The `TODO` markers below are *choices*, not unfinished code. Skip them and you install a gate pointed at paths your repository does not have: `precommit_review_guard.py` denies, but only for the paths in its constants. A gate pointed at nothing reads as coverage; a gate that never fires reads as coverage too.

`.mcp.json` is **project-scoped** (MCP servers in it are NOT inherited from `~/.claude/` — unlike plugins). It ships the `code-review-graph` server only with `kerbtap init --with-code-review-graph`, so the graph MCP loads in the new repo. The graph is per-repo data: build it once in the new repo (needs `uvx` / `code-review-graph` installed). Plugin-delivered MCPs (your code-review tool, issue tracker) are already global — not in this file.

## What's inside

```
.claude/rules/    docker.md, python_runtime.md         (copied as-is, generic)
.claude/agents/   reviewer/, cloud-devsec.md           (genericized + TODOs)
.claude/skills/   verify-claims, wrap-up, sprint-start, ticket, frontend-design (templates + TODOs),
                  asd-ste100 (vendored upstream, unchanged)
.claude/hooks/    precommit_review_guard.py, precommit_doc_consistency_guard.py,
                  fact_claim_guard.py, mangled_text_guard.py, commit_scope.py (shared by both commit gates)
                  (+ test_*.py for the gates that ship with tests)
.claude/git-hooks/  pre_commit.py                      (git pre-commit hook for commits outside Claude Code)
.claude/settings.json   per-repo hook wiring template
CLAUDE.md         project-rules skeleton
AGENTS.md         points Codex to CLAUDE.md (with --codex)
.codex/agents/    agents for Codex (with --codex)
openspec/         the spec workspace that init installs
docs/guidelines/  TEMPLATE.md (your development guidelines, ISO/IEC Directives Part 2 format; init writes it when absent)
.mcp.json         project-scoped MCP servers (code-review-graph)
```
