"""``kerbtap init --codex``: the Codex project tier, its agents and its wiring (CDX-001 to CDX-006)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from kerbtap import init as init_module
from kerbtap.init import InitError, init
from tests.repo_factory import git, init_repo

SOURCE_REPO = Path(__file__).resolve().parents[2]
REVIEW, DOC, FACT, MANGLED = (
    "precommit_review_guard.py", "precommit_doc_consistency_guard.py", "fact_claim_guard.py", "mangled_text_guard.py",
)
AGENTS = ("planner", "builder", "scribe", "advisor", "reviewer")
CLAIM = "Roughly 60% of surveyed businesses reported an incident last year.\n"
LEDGER_ROW = (
    '| 60% | surveyed businesses | Example Org, 2026 | https://example.org/r | "60% of respondents" | Verified 2026-07-01 |\n'
)
USER_HOOKS = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}}


def codex_hook_command(filename: str) -> str:
    return init_module.codex_hook_command(filename)


def _repo(tmp_path: Path, *, docs: bool = True, code: bool = False) -> Path:
    repo = init_repo(tmp_path / "carbonLedger")
    if docs:
        (repo / "docs").mkdir()
    if code:
        (repo / "src").mkdir()
    return repo


def _init(repo: Path, **kwargs) -> object:
    return init(repo=repo, source_repo=SOURCE_REPO, run_tests=False, git_hook=False, **kwargs)


def _snapshot(repo: Path) -> dict[str, str]:
    return {
        str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(repo.rglob("*"))
        if p.is_file() and not p.is_symlink() and ".git" not in p.relative_to(repo).parts
    }


def _env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "COPILOT_PROJECT_DIR")}


def _commands(hooks_json: dict) -> dict[tuple[str, str], list[str]]:
    return {
        (event, entry["matcher"]): [h["command"] for h in entry["hooks"]]
        for event, entries in hooks_json["hooks"].items()
        for entry in entries
    }


def _backups(repo: Path) -> list[Path]:
    return sorted((repo / ".codex").glob("hooks.json.governor-backup-*"))


def test_init_codex_installs_the_project_tier(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _init(repo, codex=True)
    hooks = json.loads((repo / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    assert set(hooks) == {"hooks"}
    assert _commands(hooks) == {
        ("PreToolUse", "Bash"): [codex_hook_command(REVIEW), codex_hook_command(DOC)],
        ("PreToolUse", "Edit|Write"): [codex_hook_command(FACT)],
        ("PostToolUse", "Edit|Write"): [codex_hook_command(MANGLED)],
    }
    claude = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
    claude_timeouts = {
        h["command"].rsplit("/", 1)[-1].rstrip('"'): h["timeout"]
        for entries in claude["hooks"].values() for entry in entries for h in entry["hooks"]
    }
    for entries in hooks["hooks"].values():
        for entry in entries:
            for hook in entry["hooks"]:
                assert hook["timeout"] == claude_timeouts[hook["command"].rsplit("/", 1)[-1].rstrip('"')]
    skills = sorted(p for p in (repo / ".claude" / "skills").rglob("*") if p.is_file())
    assert skills, "no skills installed - the comparison would pass over nothing"
    for src in skills:
        twin = repo / ".agents" / "skills" / src.relative_to(repo / ".claude" / "skills")
        assert twin.read_bytes() == src.read_bytes(), twin
    for name in AGENTS:
        agent = tomllib.loads((repo / ".codex" / "agents" / f"{name}.toml").read_text(encoding="utf-8"))
        assert agent["name"] == name and agent["description"] and agent["developer_instructions"]
    assert "CLAUDE.md" in (repo / "AGENTS.md").read_text(encoding="utf-8")


def test_codex_wires_only_installed_gates(tmp_path: Path) -> None:
    repo = _repo(tmp_path, docs=False, code=True)
    result = _init(repo, codex=True)
    assert FACT in result.dropped and REVIEW in result.dropped
    text = (repo / ".codex" / "hooks.json").read_text(encoding="utf-8")
    assert FACT not in text and REVIEW not in text
    assert DOC in text and MANGLED in text


def test_init_without_codex_touches_no_codex_file(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _init(repo)
    for rel in (".codex", ".agents", "AGENTS.md"):
        assert not (repo / rel).exists(), rel
    _init(repo, codex=True)
    (repo / ".codex" / "agents" / "builder.toml").write_text("mine\n", encoding="utf-8")
    (repo / ".agents" / "skills" / "asd-ste100" / "SKILL.md").write_text("mine\n", encoding="utf-8")
    (repo / "AGENTS.md").unlink()
    before = {k: v for k, v in _snapshot(repo).items() if k.startswith((".codex", ".agents"))}
    _init(repo)
    after = {k: v for k, v in _snapshot(repo).items() if k.startswith((".codex", ".agents"))}
    assert after == before
    assert not (repo / "AGENTS.md").exists()


def test_a_second_init_codex_changes_nothing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".codex").mkdir()
    (repo / ".codex" / "hooks.json").write_text(json.dumps(USER_HOOKS), encoding="utf-8")
    (repo / "AGENTS.md").write_text("mine\n", encoding="utf-8")
    first = _init(repo, codex=True)
    assert ".codex/hooks.json" in first.installed
    assert len(_backups(repo)) == 1
    snapshot = _snapshot(repo)
    second = _init(repo, codex=True)
    assert _snapshot(repo) == snapshot
    assert len(_backups(repo)) == 1
    assert second.installed == [] and second.overwritten == []
    assert ".codex/hooks.json" in second.unchanged


def test_init_codex_keeps_user_files(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".codex").mkdir()
    (repo / ".codex" / "hooks.json").write_text(json.dumps(USER_HOOKS), encoding="utf-8")
    old = (repo / ".codex" / "hooks.json").read_bytes()
    (repo / "AGENTS.md").write_text("mine\n", encoding="utf-8")
    _init(repo, codex=True)
    hooks = json.loads((repo / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    assert "echo mine" in _commands(hooks)[("PreToolUse", "Bash")]
    assert codex_hook_command(REVIEW) in _commands(hooks)[("PreToolUse", "Bash")]
    assert [b.read_bytes() for b in _backups(repo)] == [old]
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "mine\n"


def test_init_codex_refuses_a_differing_file(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _init(repo, codex=True)
    for rel in (".codex/agents/planner.toml", ".agents/skills/asd-ste100/SKILL.md"):
        target = repo / rel
        original = target.read_bytes()
        target.write_text("mine\n", encoding="utf-8")
        snapshot = _snapshot(repo)
        (repo / ".claude" / "hooks" / "mangled_text_guard.py").unlink()
        snapshot.pop(".claude/hooks/mangled_text_guard.py")
        with pytest.raises(InitError, match=re.escape(rel)):
            _init(repo, codex=True)
        assert _snapshot(repo) == snapshot, "the refused install wrote a file"
        _init(repo, codex=True, force=True)
        assert target.read_bytes() == original
    assert (repo / ".claude" / "hooks" / "mangled_text_guard.py").exists()


def test_init_codex_refuses_an_unsafe_hooks_file(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    link = _repo(tmp_path / "a")
    (link / ".codex").mkdir()
    (link / ".codex" / "hooks.json").symlink_to(outside)
    dangling = _repo(tmp_path / "b")
    (dangling / ".codex").mkdir()
    (dangling / ".codex" / "hooks.json").symlink_to(tmp_path / "missing.json")
    broken = _repo(tmp_path / "c")
    (broken / ".codex").mkdir()
    (broken / ".codex" / "hooks.json").write_text("{not json", encoding="utf-8")
    not_text = _repo(tmp_path / "d")
    (not_text / ".codex").mkdir()
    (not_text / ".codex" / "hooks.json").write_text(
        json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": []}]}]}}),
        encoding="utf-8",
    )
    for repo in (link, dangling, broken, not_text):
        with pytest.raises(InitError, match=re.escape(str(repo / ".codex" / "hooks.json").replace(str(repo), ""))):
            _init(repo, codex=True)
        assert not (repo / ".claude").exists(), "the refused install wrote a Claude file"
        assert not (repo / ".agents").exists()
        assert not (repo / "AGENTS.md").exists()
    assert outside.read_text(encoding="utf-8") == "{}"
    assert (broken / ".codex" / "hooks.json").read_text(encoding="utf-8") == "{not json"


def _run(command: str, payload: dict, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["/bin/sh", "-c", command], input=json.dumps(payload), capture_output=True, text=True, cwd=cwd, env=_env(),
        check=False,
    )


def test_codex_commands_run_from_a_subfolder(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _init(repo, codex=True)
    sub = repo / "docs" / "deep"
    sub.mkdir()
    (repo / "docs" / "plan.md").write_text("plan\n", encoding="utf-8")
    git(repo, "add", "docs/plan.md")
    commit = {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}, "cwd": str(sub)}
    done = _run(codex_hook_command(REVIEW), commit, sub)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    (repo / "docs" / "sources-ledger.md").write_text(
        (repo / "docs" / "sources-ledger.md").read_text(encoding="utf-8") + LEDGER_ROW, encoding="utf-8"
    )
    edit = {"tool_name": "Edit", "tool_input": {"file_path": "docs/market.md", "new_string": CLAIM}, "cwd": str(sub)}
    backed = _run(codex_hook_command(FACT), edit, sub)
    assert backed.returncode == 0 and backed.stdout == "", backed.stdout + backed.stderr
    edit["tool_input"]["new_string"] = CLAIM.replace("60%", "75%")
    unbacked = _run(codex_hook_command(FACT), edit, sub)
    assert json.loads(unbacked.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def _body(path: Path) -> str:
    """The agent text after the front matter and the blank line that follows it."""
    text = path.read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1].lstrip("\n")


def test_codex_agents_match_the_roster() -> None:
    starter = SOURCE_REPO / "starter" / ".codex" / "agents"
    assert sorted(p.stem for p in starter.glob("*.toml")) == sorted(AGENTS)
    for name in AGENTS:
        agent = tomllib.loads((starter / f"{name}.toml").read_text(encoding="utf-8"))
        assert agent["name"] == name and agent["description"]
        assert "model" not in agent
    for name in ("planner", "builder", "scribe", "advisor"):
        agent = tomllib.loads((starter / f"{name}.toml").read_text(encoding="utf-8"))
        assert agent["developer_instructions"] == _body(SOURCE_REPO / "global" / "agents" / f"{name}.md"), name
    advisor = tomllib.loads((starter / "advisor.toml").read_text(encoding="utf-8"))
    assert advisor["description"] == "Second opinion on a plan, a design or a stuck problem."
    reviewer = tomllib.loads((starter / "reviewer.toml").read_text(encoding="utf-8"))["developer_instructions"]
    assert "claude -p" in reviewer and "kerbtap review-brief" in reviewer
    commands = reviewer.split("claude -p")[1:]
    assert len(commands) == 2, "one command for a code review, one for a plan review"
    for command in commands:
        assert '--tools "Read,Grep,Glob"' in command.split("`")[0], command
        assert "--strict-mcp-config" in command.split("`")[0], command
        assert "--permission-mode dontAsk" in command.split("`")[0], command
    assert "--allowedTools" not in reviewer
    assert (SOURCE_REPO / "starter" / "AGENTS.md").read_text(encoding="utf-8").count("CLAUDE.md") == 1


# --- kerbtap review-brief (CDX-005) and doctor (CDX-006) ----------------------------


def _kerbtap(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "kerbtap", *args], capture_output=True, text=True, env=_env(), cwd=cwd, check=False,
    )


def test_review_brief_command_runs_the_packaged_script() -> None:
    script = SOURCE_REPO / "global" / "review" / "review_brief.py"
    for args in (("required", "code", "--tier", "2"), ("required", "plan", "--tier", "2"), ("brief", "-h")):
        direct = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, env=_env())
        viakerbtap = _kerbtap("review-brief", *args)
        assert (viakerbtap.returncode, viakerbtap.stdout) == (direct.returncode, direct.stdout), args
    assert _kerbtap("review-brief", "required", "plan", "--tier", "2").returncode == 1
    assert "--out" in _kerbtap("review-brief", "brief", "-h").stdout


def test_review_brief_command_reports_a_missing_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kerbtap import cli

    monkeypatch.setattr(cli, "default_source_repo", lambda: tmp_path)
    assert cli.main(["review-brief", "required", "code", "--tier", "2"]) == 2


def _doctor_repo(tmp_path: Path) -> Path:
    repo = _repo(tmp_path)
    _init(repo, codex=True)
    return repo


def _results(repo: Path) -> tuple[dict[str, str], int]:
    from kerbtap.doctor import run_doctor

    lines, code = run_doctor(repo)
    return {line.split(": ", 1)[0]: line.split(": ", 1)[1] for line in lines}, code


def test_doctor_reports_codex_gates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", "/nonexistent")
    repo = _doctor_repo(tmp_path)
    results, code = _results(repo)
    assert results == {
        REVIEW[:-3]: "fires", DOC[:-3]: "fires (shadow)",
        f"codex {REVIEW[:-3]}": "fires", f"codex {DOC[:-3]}": "fires (shadow)",
        "git adapter": "not installed",
    }
    assert code == 0
    hook = repo / ".claude" / "hooks" / REVIEW
    kept = [ln for ln in hook.read_text(encoding="utf-8").splitlines() if re.match(r"(TRACKED_PATH_PREFIXES|TRACKED_SUFFIXES)\s*=", ln)]
    hook.write_text("\n".join(kept) + "\nimport sys\nsys.exit(0)\n", encoding="utf-8")
    results, code = _results(repo)
    assert results[f"codex {REVIEW[:-3]}"] == "silent"
    assert results[f"codex {DOC[:-3]}"] == "fires (shadow)"
    assert code == 1


def test_doctor_does_not_run_a_foreign_codex_command(tmp_path: Path) -> None:
    repo = _doctor_repo(tmp_path)
    sentinel = tmp_path / "sentinel"
    path = repo / ".codex" / "hooks.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data["hooks"]["PreToolUse"]:
        for hook in entry["hooks"]:
            if REVIEW in hook["command"]:
                hook["command"] = f'touch {sentinel}; python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/{REVIEW}"'
    path.write_text(json.dumps(data), encoding="utf-8")
    results, code = _results(repo)
    assert results[f"codex {REVIEW[:-3]}"] == "not wired"
    assert results[f"codex {DOC[:-3]}"] == "fires (shadow)"
    assert code == 1
    assert not sentinel.exists(), "doctor ran a command that init --codex does not write"


def _rewire(repo: Path, mutate) -> None:
    path = repo / ".codex" / "hooks.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data["hooks"]["PreToolUse"])
    path.write_text(json.dumps(data), encoding="utf-8")


def test_doctor_reads_the_whole_codex_entry(tmp_path: Path) -> None:
    exact = {"type": "command", "command": codex_hook_command(REVIEW)}

    def under_edit(entries: list) -> None:
        for entry in entries:
            entry["hooks"] = [h for h in entry["hooks"] if REVIEW not in h["command"]]
        entries.append({"matcher": "Edit", "hooks": [exact]})

    sentinel = tmp_path / "sentinel"

    def beside_foreign(entries: list) -> None:
        bash = next(e for e in entries if e["matcher"] == "Bash")
        bash["hooks"].append({"type": "command", "command": f"touch {sentinel}; echo {REVIEW}"})

    for mutate in (under_edit, beside_foreign):
        repo = _doctor_repo(tmp_path / mutate.__name__)
        _rewire(repo, mutate)
        results, code = _results(repo)
        assert results[f"codex {REVIEW[:-3]}"] == "not wired", mutate.__name__
        assert results[f"codex {DOC[:-3]}"] == "fires (shadow)"
        assert code == 1
        assert not sentinel.exists(), "doctor ran a command for a gate with a foreign entry"


def test_doctor_is_silent_without_codex(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _init(repo)
    assert not [k for k in _results(repo)[0] if k.startswith("codex")]
    (repo / ".codex").mkdir()
    for text in (json.dumps(USER_HOOKS), json.dumps({"hooks": {}})):
        (repo / ".codex" / "hooks.json").write_text(text, encoding="utf-8")
        results, code = _results(repo)
        assert not [k for k in results if k.startswith("codex")], text
        assert code == 0


def test_doctor_reports_an_unreadable_codex_file(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _init(repo)
    (repo / ".codex").mkdir()
    for text in ("{not json", "[]"):
        (repo / ".codex" / "hooks.json").write_text(text, encoding="utf-8")
        results, code = _results(repo)
        assert results["codex"] == ".codex/hooks.json is not readable", text
        assert code == 1


def test_init_codex_reports_a_hooks_file_it_cannot_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(path: Path, data: dict) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(init_module, "write_settings", refuse)
    repo = _repo(tmp_path)
    with pytest.raises(InitError, match=r"cannot write .*hooks\.json: disk full"):
        _init(repo, codex=True)
