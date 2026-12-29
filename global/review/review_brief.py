#!/usr/bin/env python3
"""Build a Codex review brief from `review-contract.md` beside this file, and log each review.

Nobody writes a review brief by hand: the brief is the contract template with its slots filled, and the
proposal's Source section copied into it unchanged (spec REV-001 to REV-009, change INLINE-001).

    review_brief.py brief <ID> plan|code [--pass N --dispositions FILE] [--question FILE] [--base REF] [-o OUT]
    review_brief.py log   <ID> plan|code --passes N --blockers N --out-of-scope N [--root DIR]
    review_brief.py required plan|code --tier N      (exit 0 = required under KERBTAP_REVIEW_LEVEL)
    review_brief.py scope <ID> [--base REF] [--root DIR]   (plan files against the branch diff, SCP-001)
    review_brief.py guidelines [--root DIR]   (format check of `docs/guidelines/`, GDL-002 to GDL-004)

`brief` runs `openspec validate --strict` on the change first (pinned version, telemetry off) and refuses an
invalid change. `log` appends one JSON line to `<state folder>/telemetry/reviews.jsonl` (REV-009). A plan pass
with no open blocker also copies the approved plan to `telemetry/approved-specs/<ID>/` (REV-013); a code brief
shows each plan-file change since that copy (REV-014, REV-017).

The default root is the current directory: run it from the project directory. The default log is the main
worktree's `<state folder>/telemetry/reviews.jsonl` (the current directory when git cannot say).
`scripts/review_brief.py` in the kerbtap repository runs this file with that repository as the root.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "review-contract.md"
OPENSPEC = "@fission-ai/openspec@1.16.0"
KINDS = ("plan", "code")
SLOT = re.compile(r"\{(id|files|source|base|dispositions|question|spec_changes|guidelines)\}")


class BriefError(Exception):
    """A refusal with a message the caller can act on."""


def sections(text: str, level: str = "## ") -> dict[str, str]:
    """Map each `## name` heading to its body, up to the next heading of the same level."""
    out: dict[str, str] = {}
    name = None
    body: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.startswith(level):
            if name is not None:
                out[name] = "".join(body)
            name, body = line[len(level):].strip(), []
        elif name is not None:
            body.append(line)
    if name is not None:
        out[name] = "".join(body)
    return out


def change_dir(root: Path, change_id: str) -> Path:
    path = root / "openspec" / "changes" / change_id
    if not (path / "proposal.md").is_file():
        raise BriefError(f"no proposal at {path / 'proposal.md'}")
    return path


def plan_files(root: Path, path: Path) -> list[str]:
    files = [path / "proposal.md"]
    files += sorted((path / "specs").glob("*/spec.md"))
    files += [p for p in (path / "design.md", path / "tasks.md") if p.is_file()]
    return [str(f.relative_to(root)) for f in files]


def source_section(path: Path, proposal: str) -> str:
    source = sections(proposal).get("Source", "").strip("\n")
    if not source.strip():
        raise BriefError(f"{path / 'proposal.md'} has no '## Source' section; quote the source verbatim (PLAN-002)")
    return source


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise BriefError(f"{path} is not valid UTF-8 ({exc.reason} at byte {exc.start})") from exc


def read_exact(path: Path) -> str:
    """Like `read`, but with no newline change: a CRLF file comes back with its CRLF."""
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return handle.read()
    except UnicodeDecodeError as exc:
        raise BriefError(f"{path} is not valid UTF-8 ({exc.reason} at byte {exc.start})") from exc


def coverage_rows(proposal: str) -> int:
    """The filled rows of the `## Coverage` table: text in the first two cells, below the separator line."""
    lines = sections(proposal).get("Coverage", "").splitlines()
    rows = 0
    seen_separator = False
    for line in lines:
        text = line.strip()
        if "|" not in text:
            seen_separator = False  # a line with no pipe ends the table
            continue
        text = text[1:] if text.startswith("|") else text
        text = text[:-1] if re.search(r"(?<!\\)\|$", text) else text
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", text)]
        if all(c and set(c) <= set("-: ") for c in cells):
            seen_separator = True
        elif seen_separator and len(cells) >= 2 and cells[0] and cells[1]:
            rows += 1
    return rows


REQUIREMENT = re.compile(r"^### Requirement:\s*(.*)$", re.M)
STATEMENT_END = re.compile(r"^(?:#{1,6} |`?Verification:)", re.M)
BACKTICKS = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
SHALL = re.compile(r"\bSHALL\b")


def plan_refusals(root: Path, path: Path, proposal: str) -> None:
    """Refuse a plan with no filled `## Coverage` table or a requirement with more than one SHALL (PLAN-005, PLAN-006)."""
    if coverage_rows(proposal) == 0:
        raise BriefError(f"{path / 'proposal.md'} has no filled row under '## Coverage'; add one row for each item "
                         "of the source: the requirement or task that delivers it, or the reason the plan leaves it out")
    many = []
    for spec in sorted((path / "specs").glob("*/spec.md")):
        text = read(spec)
        matches = list(REQUIREMENT.finditer(text))
        for i, m in enumerate(matches):
            body = text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)]
            end = STATEMENT_END.search(body.lstrip("\n"))
            statement = body.lstrip("\n")[:end.start()] if end else body
            if len(SHALL.findall(BACKTICKS.sub("", statement))) > 1:
                many.append(f"{m.group(1).strip()} ({spec.relative_to(root)})")
    if many:
        raise BriefError("a requirement statement has more than one SHALL: " + "; ".join(many)
                         + ". Keep one `SHALL` in each statement: split the requirement, or write the statement with one `SHALL`")


GUIDELINES_DIR = "docs/guidelines"
GUIDELINES_TEMPLATE = "TEMPLATE.md"
# A file here that an agent cannot read as a guideline (GDL-003).
NOT_MARKDOWN = (".doc", ".docx", ".pdf", ".rtf", ".odt", ".txt", ".html")
CLAUSES = ((1, "scope"), (2, "normative references"), (3, "terms and definitions"))
CLAUSE_HEADING = re.compile(r"^## (\d+)\.?\s+(\S.*?)\s*#*\s*$")
RULE_HEADING = re.compile(r"^### (\d+\.\d+)\.?\s+(\S.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
NOTE_PARAGRAPH = re.compile(r"^\s*(NOTE|EXAMPLE)\b")
VERBAL_FORM = re.compile(r"\b(shall|should|may|must)\b", re.I)


def next_fence(fence: str | None, line: str) -> tuple[str | None, bool]:
    """Track a fenced code block: (the open fence after `line`, whether `line` is a fence line or inside a block)."""
    mark = FENCE.match(line)
    if fence is None:
        return (mark.group(1), True) if mark else (None, False)
    closes = mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence)
    return (None if closes else fence), True


def rule_text(lines: list[str]) -> str:
    """The statement of a rule: its lines without code blocks, text in backticks, and `NOTE` or `EXAMPLE` paragraphs."""
    kept: list[str] = []
    fence = None
    skipping = False
    for line in lines:
        fence, in_code = next_fence(fence, line)
        if in_code:
            continue
        if not line.strip():
            skipping = False
        elif NOTE_PARAGRAPH.match(line):
            skipping = True
        if not skipping:
            kept.append(line)
    return BACKTICKS.sub("", "\n".join(kept))


def check_guideline_text(rel: str, text: str) -> list[str]:
    """The format errors of one guideline document, as `path:line: message` (GDL-002, GDL-003)."""
    errors: list[str] = []
    clauses: list[tuple[int, int, str]] = []  # (line, number, title) of each numbered `##` heading
    rules: dict[int, list[tuple[int, str, list[str]]]] = {}  # clause line -> (line, number, body lines)
    clause = None
    rule = None
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        fence, in_code = next_fence(fence, line)
        heading = None if in_code else CLAUSE_HEADING.match(line)
        if heading:
            clause = n
            clauses.append((n, int(heading.group(1)), heading.group(2)))
            rules[n], rule = [], None
        elif not in_code and line.startswith("## "):
            clause, rule = None, None  # an unnumbered clause, such as a foreword: it holds no rule
        elif not in_code and clause is not None and RULE_HEADING.match(line):
            rule = (n, RULE_HEADING.match(line).group(1), [])
            rules[clause].append(rule)
        elif rule is not None:
            rule[2].append(line)

    found = {num: (n, title) for n, num, title in clauses}
    last = 0
    for num, name in CLAUSES:
        if num not in found:
            errors.append(f"{rel}:1: missing clause `## {num} {name.capitalize()}`")
        elif found[num][1].lower() != name:
            errors.append(f"{rel}:{found[num][0]}: clause {num} is `{found[num][1]}`; it shall be `{name.capitalize()}`")
        elif found[num][0] < last:
            errors.append(f"{rel}:{found[num][0]}: clause {num} comes after a later clause; keep clauses 1, 2 and 3 in sequence")
        else:
            last = found[num][0]
    later = [c for c in clauses if c[1] > 3]
    last_numbered = max((found[num][0] for num, _ in CLAUSES if num in found), default=None)
    for n, num, _title in later:
        if last_numbered is not None and n < last_numbered:
            errors.append(f"{rel}:{n}: clause {num} comes before clause 1, 2 or 3; put clauses 1, 2 and 3 first")
    if not later:
        errors.append(f"{rel}:1: no numbered clause after clause 3; add `## 4 <group>` with its rules")
    for n, num, title in later:
        if not rules[n]:
            errors.append(f"{rel}:{n}: clause {num} `{title}` has no numbered rule; add `### {num}.1 <title>`")
        for rn, number, body in rules[n]:
            forms = {m.group(1).lower() for m in VERBAL_FORM.finditer(rule_text(body))}
            if "must" in forms:
                errors.append(f"{rel}:{rn}: rule {number} uses `must`; use `shall` for a requirement")
            elif not forms:
                errors.append(f"{rel}:{rn}: rule {number} has no verbal form; use `shall`, `should` or `may`")
            if len(forms - {"must"}) > 1:
                errors.append(f"{rel}:{rn}: rule {number} has two verbal forms "
                              f"({' and '.join(sorted(forms - {'must'}))}); keep one")
    return errors


def check_guidelines(root: Path) -> tuple[list[str], list[str]]:
    """(the guideline documents, every format error) of the project at `root`, with paths from `root` (GDL-002 to GDL-004).

    The documents are each `.md` file below `docs/guidelines/` except the template.
    """
    folder = root / GUIDELINES_DIR
    names: list[str] = []
    errors: list[str] = []
    for f in sorted(p for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []:
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() in NOT_MARKDOWN:
            errors.append(f"{rel}:1: an agent cannot read this file as a guideline; "
                          f"write it as Markdown from {GUIDELINES_DIR}/{GUIDELINES_TEMPLATE}")
        elif f.suffix.lower() == ".md" and f != folder / GUIDELINES_TEMPLATE:
            names.append(rel)
            try:
                errors += check_guideline_text(rel, read(f))
            except BriefError as exc:
                errors.append(f"{rel}:1: {exc}")
    return names, errors


def guidelines_text(names: list[str]) -> str:
    """The `{guidelines}` text of a brief."""
    if not names:
        return "This project has no guidelines."
    return "The project guidelines are in these files:\n\n" + "\n".join(f"- `{n}`" for n in names)


def guidelines(args: argparse.Namespace) -> int:
    """The `guidelines` command: the documents on stdout and exit 0, or each format error on stderr and exit 2."""
    names, errors = check_guidelines(Path(args.root).resolve())
    for line in errors:
        print(line, file=sys.stderr)
    if not errors:
        print("\n".join(names) if names else "no guidelines")
    return 2 if errors else 0


def validate(root: Path, change_id: str, timeout: int) -> None:
    if shutil.which("npx") is None:
        raise BriefError("npx not found; install Node 22.12+ to run openspec validate")
    try:
        proc = subprocess.run(
            ["npx", "-y", OPENSPEC, "validate", change_id, "--strict"],
            cwd=root, capture_output=True, text=True, check=False, timeout=timeout,
            env={**os.environ, "OPENSPEC_TELEMETRY": "0"},
        )
    except subprocess.TimeoutExpired as exc:
        raise BriefError(f"openspec validate did not finish in {timeout}s; npx needs network access "
                         "on its first run") from exc
    if proc.returncode != 0:
        raise BriefError(f"openspec validate failed for {change_id}:\n{proc.stdout}{proc.stderr}")


def build(args: argparse.Namespace) -> str:
    root = Path(args.root).resolve()
    path = change_dir(root, args.id)
    template = sections(read(Path(args.template)))
    # Pass 1: the review's own steps, then the discovery rules. Pass 2 and later: the verification rules only.
    parts = [args.kind, f"{args.kind}-pass1", "pass1"] if args.pass_ == 1 else [args.kind, "pass2"]
    missing = [s for s in parts if s not in template]
    if args.question and "question" not in template:
        missing.append("question")
    if missing:
        raise BriefError(f"{args.template} has no section(s): {', '.join(missing)}")

    dispositions = ""
    if args.pass_ >= 2:
        if not args.dispositions:
            raise BriefError(f"pass {args.pass_} needs --dispositions: the open findings and what was done to each")
        dispositions = read(Path(args.dispositions)).strip("\n")
    question = read_exact(Path(args.question)) if args.question else ""
    proposal = read(path / "proposal.md")
    if args.kind == "plan":
        source_section(path, proposal)  # a proposal with no Source gets that refusal first
        plan_refusals(root, path, proposal)
    names, errors = check_guidelines(root)
    if errors:
        raise BriefError("the guideline documents have format errors; correct them first (GDL-004):\n"
                         + "\n".join(errors))
    if not args.no_validate:
        validate(root, args.id, args.validate_timeout)

    spec_changes = ""
    if args.kind == "code":
        spec_changes = spec_changes_section(root, path, args)
    body = "\n\n".join(template[p].strip("\n") for p in parts)
    values = {
        "id": args.id,
        "files": "\n".join(f"- `{f}`" for f in plan_files(root, path)),
        "source": source_section(path, proposal),
        "base": args.base,
        "dispositions": dispositions,
        "question": question,
        "spec_changes": spec_changes,
        "guidelines": guidelines_text(names),
    }
    # One substitution pass: text copied in (source, dispositions, question) is never scanned for slots.
    brief = SLOT.sub(lambda m: values[m.group(1)], body).strip("\n") + "\n"
    if args.question:
        # After the final strip, so that the question text is copied in unchanged.
        section = SLOT.sub(lambda m: values[m.group(1)], template["question"].strip("\n"))
        brief += "\n## question\n\n" + section
    return brief


def default_log() -> Path:
    """The telemetry file in the main worktree, so a line from a linked worktree outlives it; the current directory when git fails."""
    here = Path.cwd()
    try:
        common = Path(subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"], cwd=here, stderr=subprocess.DEVNULL, text=True, timeout=5,
        ).strip())
        base = (common if common.is_absolute() else here / common).resolve().parent
    except (subprocess.SubprocessError, OSError):
        base = here
    old = base / ".governor"  # SF-001: an install made before the rename keeps `.governor`
    state = ".governor" if old.exists() or old.is_symlink() else ".kerbtap"
    return base / state / "telemetry" / "reviews.jsonl"


def approved_files(path: Path) -> dict[str, Path]:
    """The plan files the approval covers, keyed by their path under the change folder: proposal.md and each specs/*/spec.md."""
    files = {"proposal.md": path / "proposal.md"}
    for spec in sorted((path / "specs").glob("*/spec.md")):
        files[spec.relative_to(path).as_posix()] = spec
    return {rel: f for rel, f in files.items() if f.is_file()}


def approved_dir(target: Path, change_id: str) -> Path:
    return target.parent / "approved-specs" / change_id


def read_lines(path: Path) -> list[dict]:
    """Every JSON-object line of the telemetry file; a missing file or a bad line is skipped."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise BriefError(f"cannot read the review telemetry {path}: {exc}") from exc
    out = []
    for raw in text.splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def snapshot_specs(root: Path, change_id: str, target: Path) -> dict[str, str]:
    """Copy the approved plan files beside the telemetry file, replacing an earlier copy; return path -> SHA-256 (REV-013)."""
    files = approved_files(change_dir(root, change_id))
    dest = approved_dir(target, change_id)
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{change_id}-", dir=dest.parent))
    hashes = {}
    try:
        for rel, src in files.items():
            data = src.read_bytes()
            out = stage / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            hashes[rel] = hashlib.sha256(data).hexdigest()
        shutil.rmtree(dest, ignore_errors=True)
        os.replace(stage, dest)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return hashes


def log(args: argparse.Namespace) -> str:
    entry = {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "change": args.id,
        "review": args.kind,
        "passes": args.passes,
        "blockers": args.blockers,
        "out_of_scope": args.out_of_scope,
    }
    target = Path(args.log) if args.log else default_log()
    target.parent.mkdir(parents=True, exist_ok=True)
    if args.kind == "plan" and args.blockers == 0:
        try:
            entry["specs"] = snapshot_specs(Path(args.root).resolve(), args.id, target)
        except BriefError as exc:
            # No change folder here (a caller that only counts passes): log the pass, keep no copy.
            print(f"review_brief: warning: approved plan not copied: {exc}", file=sys.stderr)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return f"logged {args.kind} review of {args.id} to {target}"


def first_commit_baseline(root: Path, change_id: str, base: str) -> tuple[dict[str, str], str | None, str]:
    """Each plan file as first committed in `base...HEAD`: (path -> text, short SHA of the earliest such commit, note)."""
    prefix = f"openspec/changes/{change_id}/"
    proc = git_out(root, "log", "--reverse", "--diff-filter=A", "--name-only", "--format=%x00%H", f"{base}..HEAD", "--",
                   prefix + "proposal.md", prefix + "specs")
    if proc.returncode != 0:
        return {}, None, f"git log {base}..HEAD failed: {proc.stderr.decode('utf-8', 'replace').strip()}"
    texts: dict[str, str] = {}
    first = None
    for block in proc.stdout.decode("utf-8", "surrogateescape").split("\0")[1:]:
        sha, *names = block.split("\n")
        for name in (n for n in names if n):
            rel = name[len(prefix):]
            if rel != "proposal.md" and not re.fullmatch(r"specs/[^/]+/spec\.md", rel):
                continue
            if rel in texts:
                continue
            shown = git_out(root, "show", f"{sha}:{name}")
            if shown.returncode != 0:
                raise BriefError(f"git show {sha[:7]}:{name} failed: {shown.stderr.decode('utf-8', 'replace').strip()}")
            texts[rel] = shown.stdout.decode("utf-8", "replace")
            first = first or sha
    return texts, (first[:7] if first else None), ""


def spec_changes_section(root: Path, path: Path, args: argparse.Namespace) -> str:
    """The `{spec_changes}` text: a unified diff per changed, added or removed plan file, or one line that says why not (REV-014, REV-017)."""
    target = Path(args.log) if args.log else default_log()
    copy = approved_dir(target, args.id)
    approvals = [r for r in read_lines(target)
                 if r.get("change") == args.id and r.get("review") == "plan" and isinstance(r.get("specs"), dict)]
    baseline: dict[str, str] = {}
    if copy.is_dir():
        raw: dict[str, bytes] = {}
        for f in sorted(copy.rglob("*")):
            if f.is_file():
                raw[f.relative_to(copy).as_posix()] = f.read_bytes()
        baseline = {rel: data.decode("utf-8", "replace") for rel, data in raw.items()}
        if approvals:
            approved = approvals[-1]["specs"]
            have = {rel: hashlib.sha256(data).hexdigest() for rel, data in raw.items()}
            if have != approved:
                print(f"review_brief: spec baseline: none, approved copy {copy} does not agree with the approval",
                      file=sys.stderr)
                return (f"The approved copy does not agree with the approval: the plan was approved at "
                        f"{approvals[-1].get('ts', 'an unknown time')}, but the files in {copy} differ from the "
                        "hashes logged then (a file is missing or extra, or a hash differs). The reviewer cannot "
                        "tell what changed in the plan files.")
        stamp = approvals[-1].get("ts", "no telemetry line") if approvals else "no telemetry line"
        print(f"review_brief: spec baseline: approved copy {copy} ({stamp})", file=sys.stderr)
        had, same = "approval", "since approval"
    elif approvals:
        print(f"review_brief: spec baseline: none, approved copy missing at {copy}", file=sys.stderr)
        return (f"The approved copy is missing: the plan was approved at {approvals[-1].get('ts', 'an unknown time')}, "
                f"but {copy} does not exist. The reviewer cannot tell what changed in the plan files.")
    else:
        baseline, short, note = first_commit_baseline(root, args.id, args.base)
        if not baseline:
            print(f"review_brief: spec baseline: none{' (' + note + ')' if note else ''}", file=sys.stderr)
            return ("No baseline exists: no plan review was logged for this change, and no plan file is committed in "
                    f"`{args.base}...HEAD`. The reviewer cannot tell what changed in the plan files.")
        print(f"review_brief: spec baseline: first branch commit {short}", file=sys.stderr)
        same = "since its first commit on the branch"

    current = {rel: read(f) for rel, f in approved_files(path).items()}
    diffs = []
    for rel in sorted(set(baseline) | set(current)):
        old, new = baseline.get(rel), current.get(rel)
        if old == new:
            continue
        diffs.append("".join(difflib.unified_diff(
            (old or "").splitlines(keepends=True), (new or "").splitlines(keepends=True),
            fromfile=f"a/{rel}" if old is not None else "/dev/null",
            tofile=f"b/{rel}" if new is not None else "/dev/null")))
    if not diffs:
        return f"The spec has no change {same}."
    return "\n".join(d if d.endswith("\n") else d + "\n" for d in diffs).rstrip("\n")


FILE_BULLET = re.compile(r"^- `([^`]+)`")


def git_out(root: Path, *argv: str) -> subprocess.CompletedProcess:
    """Run git and return its raw bytes; a path in the output need not be UTF-8."""
    try:
        return subprocess.run(["git", "-c", "core.quotePath=false", *argv], cwd=root, capture_output=True,
                              check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BriefError(f"cannot run git in {root}: {exc}") from exc


def scope(args: argparse.Namespace) -> str:
    """Compare the `## Files` section of the change's tasks.md with the whole branch diff (SCP-001)."""
    root = Path(args.root).resolve()
    tasks = root / "openspec" / "changes" / args.id / "tasks.md"
    if not tasks.is_file():
        raise BriefError(f"no tasks.md at {tasks}")
    body = sections(read(tasks)).get("Files")
    if body is None:
        raise BriefError(f"{tasks} has no '## Files' section; list each path the change touches there")
    planned = [m.group(1) for m in map(FILE_BULLET.match, body.splitlines()) if m]

    base = args.base
    if base is None:
        base = "origin/main" if git_out(root, "rev-parse", "--verify", "--quiet", "origin/main").returncode == 0 \
            else "main"
    proc = git_out(root, "diff", "--name-only", "-z", f"{base}...HEAD")
    if proc.returncode != 0:
        reason = proc.stderr.decode("utf-8", "replace").strip()
        raise BriefError(f"git diff --name-only {base}...HEAD failed in {root}: {reason}")
    changed = [c for c in proc.stdout.decode("utf-8", "surrogateescape").split("\0") if c]

    def covers(entry: str, path: str) -> bool:
        return path.startswith(entry) if entry.endswith("/") else path == entry

    lines = [f"changed, not planned: {c}" for c in sorted(changed) if not any(covers(e, c) for e in planned)]
    lines += [f"planned, not changed: {e}" for e in sorted(set(planned)) if not any(covers(e, c) for c in changed)]
    text = "\n".join(lines) if lines else "scope: plan and diff agree"
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


LEVEL_VAR = "KERBTAP_REVIEW_LEVEL"
OLD_LEVEL_VAR = "GOVERNOR_REVIEW_LEVEL"  # read only when LEVEL_VAR is unset or empty
# Level -> the highest tier number each review covers (Tier 1 is the most critical; architectural work counts as 1).
LEVELS = {"1": {"plan": 2, "code": 2}, "2": {"plan": 1, "code": 2}, "3": {"plan": 1, "code": 1}}


def required(kind: str, tier: int) -> bool:
    """Is a Codex `kind` review required for work of `tier` under KERBTAP_REVIEW_LEVEL (default 2)? (REV-010)"""
    level = os.environ.get(LEVEL_VAR, "").strip() or os.environ.get(OLD_LEVEL_VAR, "").strip() or "2"
    if level not in LEVELS:
        raise BriefError(f"{LEVEL_VAR}={level!r} is not valid; use 1 (all Tier 2+), 2 (code review Tier 2+, "
                         "plan review Tier 1 only) or 3 (Tier 1 only)")
    return tier <= LEVELS[level][kind]


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, got {value}")
    return value


def count(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {value}")
    return value


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("brief", help="print the Codex brief for a change")
    b.add_argument("id")
    b.add_argument("kind", choices=KINDS)
    b.add_argument("--pass", dest="pass_", type=positive, default=1)
    b.add_argument("--dispositions", help="file listing the open findings and their dispositions (pass 2 and later)")
    b.add_argument("--question", help="file with a question for the reviewer to answer (any pass)")
    b.add_argument("--base", default="origin/main", help="diff base for a code review")
    b.add_argument("--root", default=str(Path.cwd()), help="the project directory (default: the current directory)")
    b.add_argument("--log", default=None, help="telemetry file that holds the plan approval (default: the main worktree's <state folder>/telemetry/reviews.jsonl)")
    b.add_argument("--template", default=str(TEMPLATE))
    b.add_argument("--no-validate", action="store_true", help="skip openspec validate (tests only)")
    b.add_argument("--validate-timeout", type=int, default=300, help="seconds before openspec validate is abandoned")
    b.add_argument("-o", "--out", help="write the brief here instead of stdout")

    sc = sub.add_parser("scope", help="list files changed but not planned, and planned but not changed")
    sc.add_argument("id")
    sc.add_argument("--base", default=None, help="diff base (default: origin/main, else main)")
    sc.add_argument("--root", default=str(Path.cwd()), help="the project directory (default: the current directory)")

    g = sub.add_parser("guidelines", help="check the format of the guideline documents below docs/guidelines/")
    g.add_argument("--root", default=str(Path.cwd()), help="the project directory (default: the current directory)")

    r = sub.add_parser("required", help=f"exit 0 if the review is required under {LEVEL_VAR}, 1 if not")
    r.add_argument("kind", choices=KINDS)
    r.add_argument("--tier", type=int, required=True, choices=(1, 2, 3),
                   help="the work's tier; architectural work counts as 1")

    lg = sub.add_parser("log", help="append the REV-009 telemetry line")
    lg.add_argument("id")
    lg.add_argument("kind", choices=KINDS)
    lg.add_argument("--passes", type=positive, required=True)
    lg.add_argument("--blockers", type=count, required=True)
    lg.add_argument("--out-of-scope", type=count, required=True)
    lg.add_argument("--root", default=str(Path.cwd()), help="the project directory (default: the current directory)")
    lg.add_argument("--log", default=None, help="telemetry file (default: the main worktree's <state folder>/telemetry/reviews.jsonl)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.cmd == "log":
            print(log(args), file=sys.stderr)
            return 0
        if args.cmd == "required":
            needed = required(args.kind, args.tier)
            print(f"{args.kind} review {'required' if needed else 'not required'} for Tier {args.tier}")
            return 0 if needed else 1
        if args.cmd == "guidelines":
            return guidelines(args)
        if args.cmd == "scope":
            print(scope(args))
            return 0
        brief = build(args)
        if args.out:
            Path(args.out).write_text(brief, encoding="utf-8")
            print(f"wrote {args.out}", file=sys.stderr)
        else:
            sys.stdout.write(brief)
    except (BriefError, OSError) as exc:
        print(f"review_brief: error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
