"""What an install says matches what it has and what the gates do (SDOC-002, SDOC-003, SDOC-004).

The agent check reads the agent names out of the installed text with rules, and compares them with the
agent files that kerbtap installs. Nothing here is a hand-written list of agents.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from kerbtap.cli import main
from kerbtap.claude_md import governor_block
from kerbtap.init import derive_prefix, init
from tests.conftest import require_source
from tests.repo_factory import git

REPO = Path(__file__).resolve().parents[2]
TEXT_SUFFIXES = {".md", ".toml", ".json", ".py", ".txt", ".yml", ".yaml", ""}

# The rules that find an agent name in text. The scope says which folder the name must be in.
_AGENT_RULES = (
    ("kerbtap", re.compile(r"\bkerbtap:([a-z][a-z0-9-]*)")),
    ("kerbtap-research", re.compile(r"\bkerbtap-research:([a-z][a-z0-9-]*)")),
    ("", re.compile(r"`([a-z][a-z0-9-]*)` agents?\b")),
    ("", re.compile(r"""\bsubagent_type\s*[=:]\s*["']([a-z][a-z0-9-]*)["']""")),
)


def agent_refs(text: str) -> set[tuple[str, str]]:
    return {(scope, m.group(1)) for scope, rule in _AGENT_RULES for m in rule.finditer(text)}


def _names(*folders: Path) -> set[str]:
    names: set[str] = set()
    for folder in folders:
        if folder.is_dir():
            names |= {entry.stem if entry.is_file() else entry.name for entry in folder.iterdir()}
    return names


def installed_agents(root: Path) -> dict[str, set[str]]:
    """The agent names that each scope can name: `kerbtap:` the plugin, `kerbtap-research:` the research plugin."""
    scoped = {"kerbtap": _names(REPO / "global" / "agents"), "kerbtap-research": _names(REPO / "research" / "agents")}
    scoped[""] = _names(root / ".claude" / "agents", root / ".codex" / "agents") | scoped["kerbtap"] | scoped["kerbtap-research"]
    return scoped


def installed_text_files(root: Path) -> list[Path]:
    skip = {".git", ".kerbtap", ".governor"}
    found = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and not skip & set(path.relative_to(root).parts) and path.suffix in TEXT_SUFFIXES:
            found.append(path)
    return found


def unknown_agents(files: dict[str, str], known: dict[str, set[str]]) -> list[str]:
    return [
        f"{rel}: {scope + ':' if scope else ''}{name}"
        for rel, text in sorted(files.items())
        for scope, name in sorted(agent_refs(text))
        if name not in known[scope]
    ]


def _git_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    git(path, "config", "user.name", "Test Dev")
    git(path, "config", "user.email", "dev@example.com")
    git(path, "config", "commit.gpgsign", "false")
    (path / "docs").mkdir()
    (path / "docs" / "a.md").write_text("one\n", encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "base")
    return path


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    require_source(REPO / "starter")
    root = _git_repo(tmp_path_factory.mktemp("install") / "shop")
    init(root, REPO, run_tests=False, codex=True)
    return root


# --- SDOC-002 -------------------------------------------------------------------------------


def test_installed_files_name_only_installed_agents(installed: Path) -> None:
    files = {}
    for path in installed_text_files(installed):
        try:
            files[path.relative_to(installed).as_posix()] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    assert {"CLAUDE.md", "AGENTS.md"} <= set(files)
    known = installed_agents(installed)
    assert {"reviewer", "cloud-devsec", "planner", "builder", "researcher"} <= known[""]
    assert unknown_agents(files, known) == []


def test_an_unknown_agent_is_reported() -> None:
    known = {"kerbtap": {"builder", "reviewer"}, "kerbtap-research": {"researcher"},
             "": {"builder", "reviewer", "researcher", "cloud-devsec"}}
    skill = "Hand the plan to the `architect` agent."
    assert unknown_agents({".claude/skills/x/SKILL.md": skill}, known) == [".claude/skills/x/SKILL.md: architect"]
    assert unknown_agents({"CLAUDE.md": skill}, known) == ["CLAUDE.md: architect"]
    assert unknown_agents({"a.md": "Send it to kerbtap:docker-expert."}, known) == ["a.md: kerbtap:docker-expert"]
    assert unknown_agents({"a.md": "kerbtap-research:oracle, the `docker-expert` agent"}, known) == [
        "a.md: docker-expert", "a.md: kerbtap-research:oracle"]
    assert unknown_agents({"a.md": 'Agent(subagent_type="docker-expert", prompt=x)'}, known) == ["a.md: docker-expert"]
    assert unknown_agents({"a.md": "kerbtap:builder and the `reviewer` agent"}, known) == []
    # An agent of the other plugin, or of the project, is not an agent of this scope.
    assert unknown_agents({"a.md": "kerbtap:researcher"}, known) == ["a.md: kerbtap:researcher"]
    assert unknown_agents({"a.md": "kerbtap-research:builder"}, known) == ["a.md: kerbtap-research:builder"]
    # Any word can be before the name in backticks.
    assert unknown_agents({"a.md": "the project's `architect` agent reviews the package"}, known) == ["a.md: architect"]
    assert unknown_agents({"a.md": "send it to the other `architect` agents"}, known) == ["a.md: architect"]
    # Each of the four forms counts, and a plain word in prose does not.
    forms = ("the `a1` agent", "kerbtap:a2", "kerbtap-research:a3", 'subagent_type="a4"')
    assert unknown_agents({"a.md": "\n".join(forms)}, known) == [
        "a.md: a1", "a.md: a4", "a.md: kerbtap:a2", "a.md: kerbtap-research:a3"]
    assert unknown_agents({"a.md": "The architect agent reviews it. Ask the docker-expert agent. An `architect`."}, known) == []
    # A placeholder is not a name.
    assert unknown_agents({"a.md": 'kerbtap:<name>, the `<name>` agent, subagent_type="<name>"'}, known) == []


def test_block_states_how_each_gate_is_cleared() -> None:
    text = governor_block("X", "| table |")
    flat = " ".join(text.split())
    assert re.search(r'`X_REVIEWED=1 X_REVIEWED_REASON="<why>"` goes before `git commit`', flat)
    assert "`X_CLAIM_VERIFIED=1` and `X_CLAIM_VERIFIED_REASON` go in the environment of the session" in flat
    assert "The doc gate only warns and needs no bypass" in flat
    assert "X_DOC_REVIEWED" not in text


# --- SDOC-003 -------------------------------------------------------------------------------


def _ticket(installed: Path) -> str:
    return (installed / ".claude" / "skills" / "ticket" / "SKILL.md").read_text(encoding="utf-8")


def _sections(text: str) -> dict[int, str]:
    parts = re.split(r"^## (\d+)\b", text, flags=re.M)
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def test_ticket_names_the_agents_and_reviews(installed: Path) -> None:
    text = _ticket(installed)
    sections = _sections(text)
    assert {3, 5, 6} <= set(sections)
    for number in (3, 6):
        assert "kerbtap review-brief required" in sections[number], number
    assert "kerbtap review-brief required plan" in sections[3]
    assert "kerbtap review-brief required code" in sections[6]
    assert "kerbtap:planner" in sections[3] and "kerbtap:reviewer" in sections[3]
    assert "kerbtap:builder" in sections[5]
    assert "kerbtap:reviewer" in sections[6]
    for number in (3, 6):
        for code in ("0", "1", "2"):
            assert re.search(rf"\bExit code {code}\b", sections[number]), (number, code)
    flat = " ".join(text.split())
    assert ("When `codex` is not installed, the project's `reviewer` agent reviews each staged change before its "
            "commit. The plan gets no independent review. The pull request says so.") in flat
    assert "--tier" in text


def _required_commands(text: str) -> dict[str, list[str]]:
    commands = {}
    for kind in ("plan", "code"):
        match = re.search(rf"`(kerbtap review-brief required {kind} --tier [^`]*)`", text)
        assert match, f"no `kerbtap review-brief required {kind}` command in the skill"
        commands[kind] = shlex.split(match.group(1))[1:]
    return commands


def _required(args: list[str], tier: int, level: str) -> bool:
    argv = [str(tier) if re.fullmatch(r"N|<[^>]*>|\$\{?\w+\}?", token) else token for token in args]
    env = {key: value for key, value in os.environ.items() if key not in ("KERBTAP_REVIEW_LEVEL", "GOVERNOR_REVIEW_LEVEL")}
    env["KERBTAP_REVIEW_LEVEL"] = level
    proc = subprocess.run([sys.executable, "-m", "kerbtap", *argv], capture_output=True, text=True, env=env,
                          cwd=REPO / "tool", check=False)
    assert proc.returncode in (0, 1), proc.stderr
    return proc.returncode == 0


def test_ticket_command_follows_the_review_level(installed: Path) -> None:
    commands = _required_commands(_ticket(installed))
    expected = {  # (tier, level) -> (plan review, code review)
        (2, "1"): (True, True), (2, "2"): (False, True), (2, "3"): (False, False),
        (1, "1"): (True, True), (1, "2"): (True, True), (1, "3"): (True, True),
    }
    got = {key: (_required(commands["plan"], *key), _required(commands["code"], *key)) for key in expected}
    assert got == expected


def _skill_command(flat: str, pattern: str) -> list[str]:
    match = re.search(pattern, flat)
    assert match, f"the skill has no command that matches {pattern}"
    return shlex.split(match.group(1))


def _run(argv: list[str], repo: Path, verdict: Path | None = None) -> subprocess.CompletedProcess:
    """Run a command of the skill in the install: `kerbtap` is this checkout's, `<verdict.md>` is the saved message."""
    argv = [str(verdict) if verdict and token == "<verdict.md>" else token for token in argv]
    if argv[0] == "kerbtap":
        argv = [sys.executable, "-m", "kerbtap", *argv[1:]]
    env = {**os.environ, "PYTHONPATH": str(REPO / "tool")}
    return subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env, check=False)


@pytest.mark.parametrize("form", ["json-only", "fenced"])
def test_ticket_gate_steps_give_a_verified_record(installed: Path, tmp_path: Path, form: str) -> None:
    flat = " ".join(_ticket(installed).split())
    package = _skill_command(flat, r"`(kerbtap review package --staged[^`]*)`")
    record = _skill_command(flat, r"`(kerbtap review record [^`]*)`")
    stage = _skill_command(flat, r"`(git add \.kerbtap/reviews)`")
    bypass = _skill_command(flat, r'`(\w+_REVIEWED=1 \w+_REVIEWED_REASON="<why>")`')
    assert "--from-message" in record and "<verdict.md>" in record

    repo = _git_repo(tmp_path / "shop")
    init(repo, REPO, run_tests=False)  # with the git hook
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "scaffold")
    (repo / "docs" / "a.md").write_text("two\n", encoding="utf-8")
    git(repo, "add", "docs/a.md")

    done = _run(package, repo)
    assert done.returncode == 0, done.stderr
    manifests = list(repo.glob(".kerbtap/review-packages/**/*.json"))
    assert manifests and "docs/a.md" in manifests[0].read_text(encoding="utf-8")

    verdict = {"verdict": "PASS", "subject": ["docs/a.md"], "findings": []}
    message = tmp_path / "verdict.md"
    body = json.dumps(verdict) if form == "json-only" else "Done.\n\n```json\n" + json.dumps(verdict) + "\n```\n"
    message.write_text(body, encoding="utf-8")
    done = _run(record, repo, message)
    assert done.returncode == 0, done.stderr
    trailers = done.stdout[done.stdout.index("Governor-Review"):].strip()
    assert "Governor-Review: PASS" in trailers
    assert _run(stage, repo).returncode == 0

    note = tmp_path / "commit.txt"
    note.write_text("Change a\n\n" + trailers + "\n", encoding="utf-8")
    refused = subprocess.run(["git", "-C", str(repo), "commit", "-q", "-F", str(note)], capture_output=True, text=True)
    assert refused.returncode != 0, "the git hook let a commit of a reviewed path through with no bypass"
    names = dict(item.split("=", 1) for item in bypass)
    assert set(names) == {f"{derive_prefix(repo)}_REVIEWED", f"{derive_prefix(repo)}_REVIEWED_REASON"}
    env = {**os.environ, **{key: ("reviewed" if key.endswith("_REASON") else value) for key, value in names.items()}}
    done = subprocess.run(["git", "-C", str(repo), "commit", "-q", "-F", str(note)], capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stderr
    assert main(["review", "verify", "HEAD", "--repo", str(repo)]) == 0


def _gate_message(installed: Path, tmp_path: Path) -> str:
    """The refusal that the installed review gate gives for a staged change below `docs/`."""
    repo = _git_repo(tmp_path / "gate")
    init(repo, REPO, run_tests=False, git_hook=False)
    (repo / "docs" / "a.md").write_text("two\n", encoding="utf-8")
    git(repo, "add", "docs/a.md")
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}, "cwd": str(repo)})
    done = subprocess.run([sys.executable, str(repo / ".claude/hooks/precommit_review_guard.py")], input=payload,
                          capture_output=True, text=True, cwd=repo, check=False,
                          env={**os.environ, "CLAUDE_PROJECT_DIR": str(repo)})
    reason = json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    return " ".join(reason.split())


def test_the_session_owns_the_review_record(installed: Path, tmp_path: Path) -> None:
    gate = _gate_message(installed, tmp_path)
    skill = " ".join(_ticket(installed).split())
    gate_record = re.search(r"`(kerbtap review record [^`]*)`", gate)
    skill_record = re.search(r"`(kerbtap review record [^`]*)`", skill)
    assert gate_record and skill_record
    assert gate_record.group(1) == skill_record.group(1)
    assert "--from-message <verdict.md>" in gate_record.group(1)
    assert "--review-output" not in gate
    assert "append all of its lines to the commit message" in gate
    assert re.search(r"all (?:of )?(?:its|the) lines of the printed trailer block", skill)
    reviewer = (installed / ".codex" / "agents" / "reviewer.toml").read_text(encoding="utf-8")
    assert "kerbtap review record" not in reviewer
    assert "git add" not in reviewer


# --- SDOC-004 -------------------------------------------------------------------------------


def test_plugin_manifests_name_the_licence() -> None:
    require_source(REPO / "global" / ".claude-plugin" / "plugin.json")
    licence = tomllib.loads((REPO / "tool" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["license"]
    assert licence == "Apache-2.0"
    for rel in ("global/.claude-plugin/plugin.json", "research/.claude-plugin/plugin.json"):
        assert json.loads((REPO / rel).read_text(encoding="utf-8"))["license"] == licence, rel


def test_init_prints_the_enforcement_sentence_only_with_the_review_gate(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    docs = _git_repo(tmp_path / "with-docs")
    assert main(["init", str(docs), "--no-tests"]) == 0
    out = capsys.readouterr().out
    assert "Enforcement begins on this repository's first commit" in out
    assert "bypass prefix" in out and "DOC_REVIEWED" not in out
    assert "No review gate is installed" not in out

    code = tmp_path / "code-only"
    code.mkdir()
    subprocess.run(["git", "init", "-q", str(code)], check=True)
    (code / "src").mkdir()
    (code / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert main(["init", str(code), "--no-tests"]) == 0
    out = capsys.readouterr().out
    assert "Enforcement begins" not in out
    assert "No review gate is installed: add docs/, or use --review-code." in out

