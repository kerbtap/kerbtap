"""Install a kerbtap wheel into a new venv under an isolated HOME and run a normal day on a real repository."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parents[1]
SYSTEM_PATH = "/usr/bin:/bin"


def _run(step, cmd, cwd, env, stdin=None, expect_ok=True):
    done = subprocess.run(cmd, cwd=cwd, env=env, input=stdin, capture_output=True, text=True)
    if expect_ok:
        assert done.returncode == 0, f"step '{step}' exited {done.returncode}:\n{done.stdout[-800:]}\n{done.stderr[-800:]}"
    return done


def _wheel(tmp_path):
    named = os.environ.get("KERBTAP_E2E_WHEEL")
    if named:
        assert Path(named).is_file(), f"KERBTAP_E2E_WHEEL is not a file: {named}"
        return Path(named)
    wheels = tmp_path / "wheels"
    built = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", str(wheels), str(TOOL_DIR)],
        capture_output=True, text=True,
    )
    assert built.returncode == 0, f"the wheel did not build:\n{built.stdout[-800:]}\n{built.stderr[-800:]}"
    return next(wheels.glob("kerbtap-*.whl"))


def test_install_runs_a_normal_day(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\temail = t@example.com\n\tname = t\n", encoding="utf-8")
    base = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    base.update(HOME=str(home), GIT_CONFIG_GLOBAL=str(gitconfig), GIT_CONFIG_NOSYSTEM="1")

    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    bindir = venv / ("Scripts" if sys.platform == "win32" else "bin")
    _run("pip install", [str(bindir / "python"), "-m", "pip", "install", "--no-index", "--no-deps", str(_wheel(tmp_path))],
         tmp_path, base)
    kerbtap = str(bindir / "kerbtap")

    repo = tmp_path / "repo"
    (repo / "docs" / "decisions").mkdir(parents=True)
    _run("git init", ["git", "init", "-q"], repo, base)
    (repo / "CLAUDE.md").write_text(
        "# Orders service\n\nService for the internal orders API.\n\n## Commands\n\n```bash\nmake build\n```\n\nNo tests yet.\n",
        encoding="utf-8")
    (repo / "docs" / "decisions" / "log.md").write_text("# log\n", encoding="utf-8")
    (repo / "docs" / "notes.md").write_text("# notes\n", encoding="utf-8")
    _run("git add", ["git", "add", "."], repo, base)
    _run("first commit", ["git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "init"], repo, base)

    _run("1 kerbtap init", [kerbtap, "init", "."], repo, base)

    no_claude = dict(base, PATH=f"{bindir}{os.pathsep}{SYSTEM_PATH}")
    _run("2 merge-claude-md", [kerbtap, "merge-claude-md", "."], repo, no_claude)
    text = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert "```bash\nmake build\n```" in text, f"step '2 merge-claude-md' lost the bash block:\n{text[:600]}"
    begin, end = text.find("<!-- GOVERNOR:BEGIN -->"), text.find("<!-- GOVERNOR:END -->")
    assert 0 <= begin < end, f"step '2 merge-claude-md' wrote no complete gate block (BEGIN to END):\n{text[:600]}"

    again = _run("2 merge-claude-md again", [kerbtap, "merge-claude-md", "."], repo, no_claude)
    assert "already carries this gate block" in again.stdout + again.stderr, (
        f"step '2 merge-claude-md again' did not find the gate block equal to the rendered one:\n{again.stdout[-600:]}{again.stderr[-600:]}")

    hook_path = repo / ".claude" / "hooks" / "precommit_review_guard.py"
    assert hook_path.is_file(), "step '1 kerbtap init' installed no review hook"
    hook_env = dict(base, CLAUDE_PROJECT_DIR=str(repo))

    def hook(command):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(repo)})
        return _run(f"hook {command!r}", [sys.executable, str(hook_path)], repo, hook_env, stdin=payload).stdout

    _run("3 git mv", ["git", "mv", "docs/decisions/log.md", "docs/decision-log.md"], repo, base)
    with (repo / "docs" / "decision-log.md").open("a", encoding="utf-8") as fh:
        fh.write("## entry\n")
    _run("3 git add", ["git", "add", "docs/decision-log.md"], repo, base)
    out = hook("git commit -m wrapup")
    assert '"deny"' not in out, f"step '3 wrap-up log commit' was denied:\n{out[:800]}"
    _run("3 commit", ["git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "wrapup"], repo, base)

    with (repo / "docs" / "notes.md").open("a", encoding="utf-8") as fh:
        fh.write("more\n")
    _run("4 git add", ["git", "add", "docs/notes.md"], repo, base)
    out = hook("git commit -m notes")
    assert '"deny"' in out, f"step '4 docs/notes.md commit' was not denied:\n{out[:800]}"

    name = re.search(r'^BYPASS_ENV\s*=\s*["\']([A-Z0-9_]+)["\']', hook_path.read_text(encoding="utf-8"), re.M)
    assert name, "step '5 bypass' found no BYPASS_ENV in the installed hook"
    out = hook("rtk git commit -m notes")
    assert '"deny"' in out, f"step '5 rtk git commit without bypass' was not denied:\n{out[:800]}"
    out = hook(f"{name.group(1)}=1 {name.group(1)}_REASON=test rtk git commit -m notes")
    assert '"deny"' not in out, f"step '5 bypass behind rtk' was denied:\n{out[:800]}"

    doctor = _run("6 kerbtap doctor", [kerbtap, "doctor", "."], repo, base, expect_ok=False)
    line = next((l for l in doctor.stdout.splitlines() if "review" in l.lower() and "guard" in l.lower()), "")
    assert "fires" in line, f"step '6 kerbtap doctor' does not report the review guard as fires:\n{doctor.stdout[-800:]}{doctor.stderr[-400:]}"
