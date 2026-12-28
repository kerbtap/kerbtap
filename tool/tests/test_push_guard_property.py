"""HOOK-012: real git judges the push guard.

A generator builds `git push` commands. A `git` wrapper turns each push into a dry run against a
local bare repository and records the refs that git would update. The guard must deny each command
that reaches `refs/heads/main`, and must allow each other command that git accepts.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import _REPO_ROOT, require_source

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, Phase, assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

GUARD = _REPO_ROOT / "global" / "hooks" / "main_branch_push_guard.py"
REAL_GIT = shutil.which("git")

_WRAPPER = """#!/bin/bash
# Record what each `git push` would do: a dry run whose output goes to $PUSH_LOG.
# `-q` after push is dropped: a quiet porcelain push prints no refs.
args=(); found=
for a in "$@"; do [ -n "$found" ] && [ "$a" = -q ] && continue; args+=("$a"); if [ -z "$found" ] && [ "$a" = push ]; then found=1; args+=(--dry-run --porcelain); fi; done
[ -z "$found" ] && exec "$REAL_GIT" "$@"
"$REAL_GIT" "${args[@]}" >> "$PUSH_LOG" 2>&1
"""

_ALLOW_ALL_GUARD = "import sys\nsys.stdin.read()\n"

_QUOTE = st.sampled_from(
    [lambda t: t, lambda t: "'" + t + "'", lambda t: '"' + t + '"', lambda t: t[:1] + '"' + t[1:] + '"']
)
_SPEC = st.sampled_from([
    "main", "feature", "HEAD", "@", "HEAD:main", "HEAD:refs/heads/main", "+main", "+HEAD:main",
    "refs/heads/main", "heads/main", "main:feature", "feature:main", ":main", ":feature", "v1",
    "refs/tags/v1", "HEAD:feature", "refs/heads/*:refs/heads/*", "refs/heads/feature", "@:main",
    "main:main-backup", ":", "+:", "refs/heads/m*:refs/heads/m*", "tag v1",
])
_GLOBAL = st.sampled_from([
    "-C .", "-c user.name=x", "--no-pager", "-C ../main", "-C ../feature", "-C .. -C main",
    "-c push.default=current", "-c push.default=matching", "-c Push.Default=matching", "-p",
])
_OPTION = st.sampled_from([
    "-u", "--force", "-f", "-v", "-q", "--tags", "--all", "--branches", "--mirror", "-o x",
    "--push-option=x", "-ox", "-vo x", "--no-verify", "--force-with-lease", "--atomic",
    "--follow-tags", "-d", "--delete", "--repo origin", "--repo=origin", "--prune", "--al",
    "--mirr", "--set-upstream", "-uf", "--tag", "--no-tags", "--recurse-submodules check", "--recu check",
    "-o 2 >/dev/null", "2\\\n>&1", "2 >/dev/null", "2>&1", ">/dev/null", "2>/dev/null", "&>/dev/null", "--",
])
_BEFORE = st.sampled_from(
    ["", "# note\n", "# don't\n", "git status\n", "true && ", "echo 'a\nb'; ", "X=1 ", "(true); "]
)
_AFTER = st.sampled_from(["", "\ngit status", " && true", " # main", " 2>&1 | tail -3", " &&>/dev/null true", "; echo main", " \\\n", " || true"])
_TAIL = st.sampled_from(
    ["-u", "--force", "-o main", "--no-verify", "2>&1", "2>/dev/null", "> out.txt", "2>&1 | cat", "2>&1 | tail -3 # x"]
)


@st.composite
def _command(draw):
    """(branch the command runs on, text before, words after `git`, text after)."""

    def quoted(text):
        return " ".join(draw(_QUOTE)(word) for word in text.split(" "))

    words = [*draw(st.lists(_GLOBAL, max_size=2)), "push", *draw(st.lists(_OPTION, max_size=2))]
    if draw(st.booleans()):
        words += ["origin", *[quoted(spec) for spec in draw(st.lists(_SPEC, max_size=2))]]
    words += draw(st.lists(_TAIL, max_size=1))
    return draw(st.sampled_from(["feature", "main"])), draw(_BEFORE), words, draw(_AFTER)


class _World:
    """A bare remote, two clones (`main` on main, `feature` on feature), a `git` wrapper, all in `root`."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "COPILOT_", "GIT_"))}
        self.env.update(
            HOME=str(root), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0"
        )
        bin_dir = root / "bin"
        bin_dir.mkdir()
        wrapper = bin_dir / "git"
        wrapper.write_text(_WRAPPER, encoding="utf-8")
        wrapper.chmod(0o755)
        self.bin_dir = bin_dir
        self.log = root / "push.log"
        bare = root / "r.git"
        subprocess.run([REAL_GIT, "init", "-q", "--bare", str(bare)], check=True, env=self.env)
        self._git(bare, "config", "receive.advertisePushOptions", "true")
        self.dirs = {}
        for name in ("main", "feature"):
            self.dirs[name] = self._clone(name, bare)

    def _git(self, folder, *args):
        subprocess.run([REAL_GIT, "-C", str(folder), *args], check=True, env=self.env, capture_output=True)

    def _clone(self, name, bare):
        folder = self.root / name
        folder.mkdir()
        git = lambda *args: self._git(folder, *args)  # noqa: E731
        git("init", "-q", "-b", "main")
        git("config", "user.email", "p@example.invalid")
        git("config", "user.name", "p")
        git("remote", "add", "origin", str(bare))
        git("commit", "-q", "--allow-empty", "-m", "a")
        if name == "main":
            git("push", "-q", "origin", "main", "main:feature")
        else:
            git("fetch", "-q")
            git("reset", "-q", "--hard", "origin/main")
        git("branch", "-q", "feature")
        git("fetch", "-q")
        git("branch", "-q", "-u", "origin/main", "main")
        git("branch", "-q", "-u", "origin/feature", "feature")
        git("tag", "v1")
        for branch in ("main", "feature"):
            git("checkout", "-q", branch)
            git("commit", "-q", "--allow-empty", "-m", "new " + branch)
        git("checkout", "-q", name)
        return folder

    def reaches_main(self, where, before, words, after):
        """(git would update refs/heads/main, git accepted the push)."""
        self.log.write_text("", encoding="utf-8")
        env = {
            **self.env, "PATH": f"{self.bin_dir}:{self.env['PATH']}",
            "REAL_GIT": REAL_GIT, "PUSH_LOG": str(self.log),
        }
        script = before + "git " + " ".join(words) + after
        subprocess.run(["bash", "-c", script], cwd=self.dirs[where], env=env, capture_output=True, timeout=20)
        text = self.log.read_text(encoding="utf-8")
        refs = [line.split("\t")[1] for line in text.splitlines() if line.count("\t") >= 2]
        return any(ref.endswith(":refs/heads/main") for ref in refs), bool(refs) or "Everything up-to-date" in text

    def denied(self, guard, where, command):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.dirs[where])}
        proc = subprocess.run(
            [sys.executable, str(guard)], input=json.dumps(payload), env=self.env, capture_output=True, text=True
        )
        assert proc.returncode == 0 and not proc.stderr, proc.stderr
        return '"deny"' in proc.stdout


def _compare(guard: Path, root: Path, examples: int, shrink: bool = True) -> None:
    """Raise AssertionError at the first command on which the guard and git differ."""
    world = _World(root)

    @settings(
        max_examples=examples, deadline=None, database=None, derandomize=True,
        suppress_health_check=list(HealthCheck),
        phases=[Phase.generate, Phase.shrink] if shrink else [Phase.generate],
    )
    @given(_command())
    def check(drawn):
        where, before, words, after = drawn
        command = before + "git " + " ".join(words) + after
        hits, ran = world.reaches_main(where, before, words, after)
        assume(ran)
        denied = world.denied(guard, where, command)
        assert denied or not hits, f"on {where}: {command!r} reaches main, the guard allows it"
        assert hits or not denied, f"on {where}: {command!r} does not reach main, the guard refuses it"

    check()


@pytest.fixture(autouse=True)
def _need_sources():
    require_source("global/hooks/main_branch_push_guard.py")
    if REAL_GIT is None:
        pytest.skip("git is not installed")


def test_guard_agrees_with_git(tmp_path):
    _compare(GUARD, tmp_path, examples=200)


def test_comparison_finds_a_gap(tmp_path):
    assert _World(tmp_path / "q").reaches_main("feature", "", ["push", "-q", "origin", "main"], "") == (True, True)
    allow_all = tmp_path / "allow_all.py"
    allow_all.write_text(_ALLOW_ALL_GUARD, encoding="utf-8")
    with pytest.raises(AssertionError, match="reaches main, the guard allows it"):
        _compare(allow_all, tmp_path / "w", examples=200, shrink=False)
