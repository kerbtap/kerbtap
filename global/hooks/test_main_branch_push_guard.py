#!/usr/bin/env python3
"""Integration test for main_branch_push_guard.py.

Drives the actual hook as a subprocess: JSON payload on stdin,
``CLAUDE_PROJECT_DIR`` in the environment, deny decision (or silence) read
back from stdout.

Run: ``python3 global/hooks/test_main_branch_push_guard.py`` (exit 0 = all pass).
No pytest dependency — plain asserts so it runs anywhere the hook does.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "main_branch_push_guard.py"


def _git(args, cwd):
    subprocess.run(
        ["git", *args], cwd=cwd, check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _run_hook(project_dir, command):
    payload = json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": project_dir}
    )
    env = {**os.environ, "CLAUDE_PROJECT_DIR": project_dir}
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=payload, text=True,
        capture_output=True, env=env,
    )
    return '"permissionDecision": "deny"' in proc.stdout


def _make_repo(tmp, branch, upstream_main=False):
    _git(["init", "-b", branch], tmp)
    (Path(tmp) / "a.txt").write_text("x\n")
    _git(["add", "a.txt"], tmp)
    _git(["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "init"], tmp)
    if upstream_main:
        _git(["remote", "add", "origin", "https://example.invalid/r.git"], tmp)
        _git(["update-ref", "refs/remotes/origin/main", "HEAD"], tmp)
        _git(["config", f"branch.{branch}.remote", "origin"], tmp)
        _git(["config", f"branch.{branch}.merge", "refs/heads/main"], tmp)

GATE_LOG = Path(".kerbtap") / "gate-log" / "events.jsonl"


def check_deny_logged(command, gate, old_folder=False):
    """GEL-001: a deny inside a repository writes one deny line naming the gate."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "init"], cwd=tmp, check=True, capture_output=True)
        if old_folder:
            (Path(tmp) / ".governor").mkdir()
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": tmp})
        proc = subprocess.run(
            [sys.executable, str(HOOK)], input=payload, text=True, capture_output=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": tmp},
        )
        log = Path(tmp) / (".governor" / GATE_LOG.relative_to(".kerbtap") if old_folder else GATE_LOG)
        lines = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        stray = old_folder and (Path(tmp) / ".kerbtap").exists()
    ok = (
        not stray
        and '"permissionDecision": "deny"' in proc.stdout
        and len(lines) == 1 and lines[0]["gate"] == gate and lines[0]["decision"] == "deny"
    )
    return None if ok else f"FAIL: check_deny_logged\n  stdout={proc.stdout!r} log={lines}"


# (description, current branch, upstream-is-main, command, expect_denied)
CASES = [
    ("explicit origin main → deny", "feature", False, "git push origin main", True),
    ("explicit HEAD:main → deny (audit M4)", "feature", False, "git push origin HEAD:main", True),
    ("explicit ref:main → deny", "feature", False, "git push origin fix:main", True),
    ("explicit with flags → deny", "feature", False, "git push --force-with-lease origin main", True),
    ("feature branch push → silent", "feature", False, "git push origin feature", False),
    ("main-lookalike ref → silent", "feature", False, "git push origin main-backup", False),
    ("plain push on main → deny", "main", False, "git push", True),
    ("plain push, upstream is main → deny (audit M4)", "feature", True, "git push", True),
    ("plain push on feature, no main upstream → silent", "feature", False, "git push", False),
    ("non-push command → silent", "main", False, "git status", False),
    ("two refspecs, one main → deny", "feature", False, "git push origin feature main", True),
    # Spelling of the ref.
    ("HEAD:refs/heads/main → deny", "feature", False, "git push origin HEAD:refs/heads/main", True),
    ("refs/heads/main → deny", "feature", False, "git push origin refs/heads/main", True),
    ("+main → deny", "feature", False, "git push origin +main", True),
    ("+HEAD:main → deny", "feature", False, "git push origin +HEAD:main", True),
    ("HEAD:heads/main → deny", "feature", False, "git push origin HEAD:heads/main", True),
    ("HEAD:refs/heads/feature → silent", "feature", False, "git push origin HEAD:refs/heads/feature", False),
    ("+feature → silent", "feature", False, "git push origin +feature", False),
    ("refs/tags/main → silent", "feature", False, "git push origin refs/tags/main", False),
    ("main:feature → silent", "feature", False, "git push origin main:feature", False),
    ("HEAD:refs/heads/feature/main → silent", "feature", False,
     "git push origin HEAD:refs/heads/feature/main", False),
    # Options between git and push.
    ("git -C . push origin main → deny", "feature", False, "git -C . push origin main", True),
    ("git -c a=b push origin main → deny", "feature", False, "git -c a=b push origin main", True),
    ("git --no-pager push origin main → deny", "feature", False, "git --no-pager push origin main", True),
    ("git -C . push origin feature → silent", "feature", False, "git -C . push origin feature", False),
    ("git -c a=b push origin feature → silent", "feature", False, "git -c a=b push origin feature", False),
    ("git --no-pager push origin feature → silent", "feature", False,
     "git --no-pager push origin feature", False),
    # A push of each branch.
    ("push --all → deny", "feature", False, "git push --all origin", True),
    ("push --branches → deny", "feature", False, "git push --branches origin", True),
    ("push --mirror → deny", "feature", False, "git push --mirror origin", True),
    # HEAD.
    ("push origin HEAD on main → deny", "main", False, "git push origin HEAD", True),
    ("push -u origin @ on main → deny", "main", False, "git push -u origin @", True),
    ("push origin HEAD feature on main → deny", "main", False, "git push origin HEAD feature", True),
    ("push origin HEAD on feature → silent", "feature", False, "git push origin HEAD", False),
    ("push -u origin @ on feature → silent", "feature", False, "git push -u origin @", False),
    ("push origin HEAD feature on feature → silent", "feature", False, "git push origin HEAD feature", False),
    ("push origin HEAD on feature, upstream main → silent", "feature", True, "git push origin HEAD", False),
    ("push -u origin @ on feature, upstream main → silent", "feature", True, "git push -u origin @", False),
    ("push origin HEAD feature on feature, upstream main → silent", "feature", True,
     "git push origin HEAD feature", False),
    # The value of an option.
    ("push -o ci.skip origin on main → deny", "main", False, "git push -o ci.skip origin", True),
    ("push --push-option ci.skip on main → deny", "main", False, "git push --push-option ci.skip", True),
    ("push -o ci.skip origin on feature → silent", "feature", False, "git push -o ci.skip origin", False),
    ("push --push-option ci.skip on feature → silent", "feature", False,
     "git push --push-option ci.skip", False),
    # A command on the next line.
    ("push, status on next line, on main → deny", "main", False, "git push\ngit status", True),
    ("push origin feature, checkout main on next line → silent", "feature", False,
     "git push origin feature\ngit checkout main", False),
    ("backslash-newline joins push origin main → deny", "feature", False, "git push origin \\\nmain", True),
    ("comment line, then push origin main → deny", "feature", False, "# publish it\ngit push origin main", True),
    ("trailing comment, then push origin main → deny", "feature", False,
     "git status # note\ngit push origin main", True),
    ("comment with apostrophe, then push origin main → deny", "feature", False,
     "# don't wait\ngit push origin main", True),
    ("push with comment, status on next line, on main → deny", "main", False, "git push # now\ngit status", True),
    ("blank line, push, trailing newline, on main → deny", "main", False, "git status\n\ngit push\n", True),
    ("push origin feature # not main, checkout main on next line → silent", "feature", False,
     "git push origin feature # not main\ngit checkout main", False),
    ("comment ending in a backslash, then push origin main → deny", "feature", False,
     "# publish \\\ngit push origin main", True),
    ("push origin backslash, main on next line → deny", "feature", False, "git push origin \\\nmain", True),
    ("push -vo ci.skip origin on main → deny", "main", False, "git push -vo ci.skip origin", True),
    ("push origin feature -vo main on feature → silent", "feature", False,
     "git push origin feature -vo main", False),
    # A redirect.
    ("push origin 2>&1 | tail -3 on main → deny", "main", False, "git push origin 2>&1 | tail -3", True),
    ("push origin 2>&1 on main → deny", "main", False, "git push origin 2>&1", True),
    ("push -u origin 2>/dev/null on main → deny", "main", False, "git push -u origin 2>/dev/null", True),
    ("push &>/dev/null origin on main → deny", "main", False, "git push &>/dev/null origin", True),
    ("push 2>/dev/null origin main on feature → deny", "feature", False,
     "git push 2>/dev/null origin main", True),
    ("push origin 2>&1 on feature → silent", "feature", False, "git push origin 2>&1", False),
    ("push origin feature > main on feature → silent", "feature", False,
     "git push origin feature > main", False),
    # A shortened option.
    ("push --mirr → deny", "feature", False, "git push --mirr origin", True),
    ("push --al → deny", "feature", False, "git push --al origin", True),
    ("push --bran → deny", "feature", False, "git push --bran origin", True),
    ("push --recurse-submodules check on main → deny", "main", False,
     "git push --recurse-submodules check origin", True),
    ("push --push-opt x on main → deny", "main", False, "git push --push-opt x origin", True),
    ("push --recurse-submodules check on feature → silent", "feature", False,
     "git push --recurse-submodules check origin", False),
    ("push --push-opt x on feature → silent", "feature", False, "git push --push-opt x origin", False),
    # A refspec that covers main.
    ("refspec : → deny", "feature", False, "git push origin :", True),
    ("refspec +: → deny", "feature", False, "git push origin +:", True),
    ("refspec refs/heads/*:refs/heads/* → deny", "feature", False,
     "git push origin 'refs/heads/*:refs/heads/*'", True),
    ("refspec refs/heads/m*:refs/heads/m* → deny", "feature", False,
     "git push origin 'refs/heads/m*:refs/heads/m*'", True),
    ("refspec refs/*:refs/* → deny", "feature", False, "git push origin 'refs/*:refs/*'", True),
    ("refspec refs/heads/feat*:refs/heads/feat* → silent", "feature", False,
     "git push origin 'refs/heads/feat*:refs/heads/feat*'", False),
    ("refspec refs/tags/* → silent", "feature", False, "git push origin 'refs/tags/*'", False),
    # push.default is matching.
    ("-c push.default=matching, plain push on feature → deny", "feature", False,
     "git -c push.default=matching push", True),
    ("-c push.default=current, plain push on feature → silent", "feature", False,
     "git -c push.default=current push", False),
    # Only tags.
    ("push --tags on main → silent", "main", False, "git push --tags", False),
    ("push origin --tags on main → silent", "main", False, "git push origin --tags", False),
    ("push --tags origin main → deny", "feature", False, "git push --tags origin main", True),
    ("push origin --tags --no-tags on main → deny", "main", False,
     "git push origin --tags --no-tags", True),
    ("push origin --no-tags --tags on main → silent", "main", False,
     "git push origin --no-tags --tags", False),
    # Operators and file descriptors.
    ("push origin &&>/dev/null echo done on main → deny", "main", False,
     "git push origin &&>/dev/null echo done", True),
    ("push -o 2 >/dev/null origin main on feature → deny", "feature", False,
     "git push -o 2 >/dev/null origin main", True),
    ("push origin 2, backslash-newline, >&1 on main → deny", "main", False, "git push origin 2\\\n>&1", True),
    ("push origin 2 >/dev/null on main → silent", "main", False, "git push origin 2 >/dev/null", False),
    # A pattern is compared with the full name.
    ("refspec refs/heads/*:refs/heads/refs/* on feature → silent", "feature", False,
     "git push origin 'refs/heads/*:refs/heads/refs/*'", False),
]


def check_dash_c_folder():
    """`git -C <dir> push` is judged in <dir>, an absolute one or one relative to the command folder."""
    problems = []
    with tempfile.TemporaryDirectory() as parent:
        on_main, on_feature = Path(parent) / "m", Path(parent) / "f"
        for path, branch in ((on_main, "main"), (on_feature, "feature")):
            path.mkdir()
            _make_repo(str(path), branch)
        cases = (
            ("feature", f"git -C {on_main} push", True),
            ("main", f"git -C {on_feature} push", False),
            (None, "git -C m push", True),
            (None, "git -C f push", False),
        )
        for where, command, want in cases:
            folder = {"feature": on_feature, "main": on_main, None: Path(parent)}[where]
            got = _run_hook(str(folder), command)
            if got != want:
                problems.append(f"{command!r} in {where}: expected denied={want}, got {got}")
    return None if not problems else "FAIL: check_dash_c_folder\n  " + "; ".join(problems)


def _decision(command, cwd, project_dir, with_cwd=True):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    if with_cwd:
        payload["cwd"] = str(cwd)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project_dir)}
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload), text=True,
        capture_output=True, env=env,
    )
    return '"permissionDecision": "deny"' in proc.stdout


def _worktree_cases():
    """A main checkout on main and a worktree on feature, both tracking origin.

    The payload's cwd decides; CLAUDE_PROJECT_DIR is only the fallback.
    """
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        origin, main, wt = tmp / "origin.git", tmp / "main", tmp / "wt"
        _git(["init", "--bare", "-b", "main", str(origin)], tmp)
        _git(["clone", str(origin), str(main)], tmp)
        _git(["-c", "user.name=t", "-c", "user.email=t@example.com",
              "commit", "--allow-empty", "-m", "init"], main)
        _git(["push", "-u", "origin", "main"], main)
        _git(["worktree", "add", "-b", "feature", str(wt)], main)
        _git(["push", "-u", "origin", "feature"], wt)
        cases = [
            ("bare push from feature worktree, project dir on main → silent",
             _decision("git push", wt, main), False),
            ("bare push from main checkout, project dir is worktree → deny",
             _decision("git push", main, wt), True),
            ("explicit HEAD:main from worktree → deny",
             _decision("git push origin HEAD:main", wt, main), True),
            ("no cwd in payload → falls back to project dir on main → deny",
             _decision("git push", wt, main, with_cwd=False), True),
        ]
        for desc, got, want in cases:
            results.append((desc, got == want, f"expected denied={want}, got {got}"))
    return results


def check_deny_logged_to_old_folder(command, gate):
    """SF-001: in a repository that has `.governor/`, the deny line goes there, and no `.kerbtap/` is made."""
    problem = check_deny_logged(command, gate, old_folder=True)
    return problem.replace("check_deny_logged", "check_deny_logged_to_old_folder", 1) if problem else None


def check_cursor_shell_call_denies():
    """OH-001: a Cursor `Shell` call with an empty cwd is denied, and the deny is logged in CLAUDE_PROJECT_DIR."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "init"], cwd=tmp, check=True, capture_output=True)
        payload = json.dumps({"tool_name": "Shell", "tool_input": {"command": "git push origin main"}, "cwd": ""})
        env = {k: v for k, v in os.environ.items() if k != "COPILOT_PROJECT_DIR"}
        env["CLAUDE_PROJECT_DIR"] = tmp
        proc = subprocess.run(
            [sys.executable, str(HOOK)], input=payload, text=True, capture_output=True, env=env,
        )
        log = Path(tmp) / ".kerbtap" / "gate-log" / "events.jsonl"
        logged = log.exists() and "main_branch_push_guard" in log.read_text(encoding="utf-8")
    if '"permissionDecision": "deny"' in proc.stdout and logged:
        return None
    return f"FAIL: check_cursor_shell_call_denies\n  stdout={proc.stdout!r} logged={logged}"

def check_cursor_command_folder_is_judged():
    """OH-001: the folder in tool_input, as working_directory or as cwd, decides; CLAUDE_PROJECT_DIR does not."""
    problems = []
    for key in ("working_directory", "cwd"):
        with tempfile.TemporaryDirectory() as on_main, tempfile.TemporaryDirectory() as on_feature:
            _make_repo(on_main, "main")
            _make_repo(on_feature, "feature")
            payload = json.dumps({"tool_name": "Shell", "tool_input": {"command": "git push", key: on_main}, "cwd": ""})
            env = {k: v for k, v in os.environ.items() if k != "COPILOT_PROJECT_DIR"}
            env["CLAUDE_PROJECT_DIR"] = on_feature
            proc = subprocess.run(
                [sys.executable, str(HOOK)], input=payload, text=True, capture_output=True, env=env,
            )
            if '"permissionDecision": "deny"' not in proc.stdout:
                problems.append(f"{key}: stdout={proc.stdout!r}")
    return None if not problems else "FAIL: check_cursor_command_folder_is_judged\n  " + "; ".join(problems)


def check_push_default_matching_in_repository():
    """A plain push on `feature` is denied when the repository sets push.default=matching, and allowed when it sets current."""
    problems = []
    for value, want in (("matching", True), ("current", False)):
        with tempfile.TemporaryDirectory() as tmp:
            _make_repo(tmp, "feature")
            _git(["config", "push.default", value], tmp)
            got = _run_hook(tmp, "git push")
            if got != want:
                problems.append(f"push.default={value}: expected denied={want}, got {got}")
    return None if not problems else "FAIL: check_push_default_matching_in_repository\n  " + "; ".join(problems)


def check_only_push_default_setting_is_kept():
    """Of the `-c` settings, only `push.default` is kept: another one can hold a credential."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("main_branch_push_guard", HOOK)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    command = "git -c http.extraHeader=x -c Push.Default=matching push"
    settings = guard._pushes(guard._tokenize(command))[0][3]
    if settings == ["-c", "Push.Default=matching"]:
        return None
    return f"FAIL: check_only_push_default_setting_is_kept\n  settings={settings}"


def main():
    failures = []
    for desc, ok, detail in _worktree_cases():
        if ok:
            print(f"pass: {desc}")
        else:
            failures.append(f"FAIL: {desc}\n  {detail}")
    for desc, branch, upstream_main, command, expect_denied in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            _make_repo(tmp, branch, upstream_main)
            denied = _run_hook(tmp, command)
            if denied != expect_denied:
                failures.append(
                    f"FAIL: {desc}\n  expected denied={expect_denied}, got {denied}"
                )
            else:
                print(f"pass: {desc}")

    problem = check_deny_logged("git push origin main", "main_branch_push_guard")
    if problem:
        failures.append(problem)
    else:
        print("pass: check_deny_logged")
    problem = check_deny_logged_to_old_folder("git push origin main", "main_branch_push_guard")
    if problem:
        failures.append(problem)
    else:
        print("pass: check_deny_logged_to_old_folder")

    for check in (
        check_cursor_shell_call_denies, check_cursor_command_folder_is_judged, check_dash_c_folder,
        check_push_default_matching_in_repository, check_only_push_default_setting_is_kept,
    ):
        problem = check()
        if problem:
            failures.append(problem)
        else:
            print(f"pass: {check.__name__}")
    total = 2 + len(CASES) + 5 + 4
    if failures:
        print("\n".join(failures), file=sys.stderr)
        print(f"\n{len(failures)}/{total} case(s) failed", file=sys.stderr)
        sys.exit(1)
    print(f"\nall {total} cases passed")


if __name__ == "__main__":
    main()
