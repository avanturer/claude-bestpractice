"""Acceptance tests frozen before the code, in their own worktree, until the founder says otherwise.

The failure this closes: an implementer "makes the tests pass" by editing the tests, a conftest,
a fixture or the runner's configuration. So, before any product code, `claude-bp freeze` records
in Tier B, for this worktree and one card, every file that decides what the tests check — the
acceptance tests, everything under a test directory (`TEST_DIRS`), every runner file
(`frozen_by_name`) — by git blob hash, and the runner sections of shared config files
(`_SECTIONS`) by the hash of the section alone. Product code is never frozen.

A freeze is only recorded over tests that fail now (`_not_failing`): a test that passes before the
code tests nothing the card adds. Failing on an import of a symbol the project does not have yet
counts; failing on anything the code will not fix does not. A refactor's freeze asks the opposite:
green on the baseline code, with no product file changed since the baseline.

Binding three ways: `pre-tool` refuses a write to a frozen path (`refusal`, one small Tier B read,
hashing only a section file that is itself being written); the Stop gate's verdict over a moved
freeze is not a pass (`moved`); and only the founder's `+refreeze` lifts or replaces it. Only
pytest and go tests are run here; other runners' tests are frozen by hash and answered for by the
repository's own `make ci` (decision 0121).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any

from . import config, plan, store, witness
from .gitctx import GitContext, changed_files, quiet_env

DIRNAME = "freezes"

# Directories whose every file is the tests' own: helpers, fixtures, snapshots, data.
TEST_DIRS = frozenset({"tests", "test", "__tests__", "__snapshots__", "testdata", "fixtures",
                       "e2e"})

# Files that configure a runner by existing: frozen where they are, refused where they would be
# new. A `conftest.py` written beside the tests can patch the bug away before every test runs.
_RUNNER_FILES = frozenset({"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml",
                           ".pytest.toml"})
_RUNNER_CONFIG = re.compile(
    r"^(?:(?:jest|vitest|playwright|cypress)\.config|vitest\.workspace)\.[cm]?[jt]s(?:on)?$"
    r"|^\.mocharc(?:\.\w+)?$|^karma\.conf\.[cm]?[jt]s$")

# Shared config files, frozen by the runner's part of them only: a version bump in
# `pyproject.toml` is product work, `addopts = --deselect …` is rigging. `package.json` by its
# `jest` key; the others by their pytest section, each header named as pytest reads it.
_SECTIONS = {"pyproject.toml": "[tool.pytest", "setup.cfg": "[tool:pytest]", "tox.ini": "[pytest]",
             "package.json": "jest"}
_HEADER = re.compile(r"^\s*\[\[?[^\[\]=\"']+\]\]?\s*(?:#.*)?$")

_TEST_NAME = re.compile(r"(?:^test_.*\.py|_test\.py|_test\.go|\.(?:test|spec)\.[cm]?[jt]sx?)$")

# What a run that cannot import a symbol says, in Python: the module it looked in.
_MISSING = re.compile(r"cannot import name '\w+' from '(?P<module>[\w.]+)'"
                      r"|No module named '(?P<missing>[\w.]+)'"
                      r"|module '(?P<owner>[\w.]+)' has no attribute '\w+'")
# And in Go: the compiler naming what does not exist yet.
_GO_UNDEFINED = re.compile(r"undefined: \w+|has no field or method \w+")
_GO_TEST = re.compile(r"^func (Test\w+)\(\s*\w+\s+\*testing\.T\s*\)", re.M)

# The longest a freeze waits on the acceptance tests it runs.
_RUN_SECONDS = 900

_NOT_RUN = ("not run here: {}. Only pytest and go tests are run at a freeze; the repository's "
            "own `make ci` answers for the rest.")


def record_path(ctx: GitContext) -> Path:
    """Where this worktree's freeze is kept: Tier B, one file per tree."""
    tag = hashlib.sha1(os.path.realpath(ctx.worktree_root).encode("utf-8")).hexdigest()[:12]
    return store.tier_b(ctx, DIRNAME, f"{tag}.json")


def _tree_id(ctx: GitContext) -> str:
    """This checkout's own `.git`, by inode: a tree removed and made again at the same path is a
    new tree, and inherits no freeze from the one before it."""
    try:
        return str(os.stat(ctx.worktree_root / ".git").st_ino)
    except OSError:
        return ""


def live(ctx: GitContext) -> dict[str, Any] | None:
    """The freeze standing in this tree, or None. One small read: this is on the write path."""
    record = store.read_json(record_path(ctx), default=None)
    if not isinstance(record, dict) or record.get("tree") != _tree_id(ctx):
        return None
    return record


def frozen_by_name(rel: str) -> bool:
    """Whether `rel` is a runner's file by its name alone, wherever it is and whether or not it
    exists yet."""
    name = PurePosixPath(rel).name
    return name in _RUNNER_FILES or bool(_RUNNER_CONFIG.match(name))


def _in_test_dir(rel: str) -> bool:
    return any(part in TEST_DIRS for part in PurePosixPath(rel).parts[:-1])


def _a_test_file(rel: str) -> bool:
    return bool(_TEST_NAME.search(PurePosixPath(rel).name))


def _bookkeeping(rel: str) -> bool:
    return rel.startswith(".claude/")


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return None


def _listed(ctx: GitContext) -> list[str]:
    """Every file of this tree git tracks or would add: the tests a planner has not committed
    yet are the ones being frozen."""
    proc = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"],
                          cwd=str(ctx.worktree_root), capture_output=True, encoding="utf-8",
                          errors="surrogateescape", timeout=120, env=quiet_env())
    return sorted({rel for rel in proc.stdout.split("\0")
                   if rel and not _bookkeeping(rel) and not _byproduct(rel)})


def _byproduct(rel: str) -> bool:
    """What a run writes beside the tests where no `.gitignore` keeps it out: frozen, the next
    run's bytecode would read as a test edited."""
    path = PurePosixPath(rel)
    return path.suffix in (".pyc", ".pyo") or any(
        part in ("__pycache__", ".pytest_cache", "node_modules") for part in path.parts)


def blob_hashes(ctx: GitContext, rels: list[str], write: bool = False) -> dict[str, str]:
    """Git's blob hash of each file of `rels` that is there; a missing one is left out, so it
    reads as moved. `write` also stores the blobs, which is what `restore` puts back."""
    present = [rel for rel in rels if (ctx.worktree_root / rel).is_file()]
    if not present:
        return {}
    proc = subprocess.run(["git", "hash-object", *(["-w"] if write else []), "--stdin-paths"],
                          cwd=str(ctx.worktree_root), input="\n".join(present) + "\n",
                          capture_output=True, encoding="utf-8", errors="surrogateescape",
                          timeout=120, env=quiet_env())
    hashes = proc.stdout.split()
    return dict(zip(present, hashes)) if len(hashes) == len(present) else {}


def section_hash(rel: str, text: str) -> str:
    """The hash of the runner's part of a shared config file (`_SECTIONS`), from its text."""
    name = PurePosixPath(rel).name
    if name == "package.json":
        try:
            data = json.loads(text)
        except ValueError:
            return "unreadable"
        body = json.dumps(data.get("jest") if isinstance(data, dict) else None, sort_keys=True)
    else:
        body = _ini_section(text, _SECTIONS[name])
    return hashlib.sha1(body.encode("utf-8", "surrogateescape")).hexdigest()


def _blank(rel: str) -> str:
    """The section hash of a file that carries no runner section: what a new file is held to."""
    return section_hash(rel, "{}" if rel.endswith(".json") else "")


def _ini_section(text: str, prefix: str) -> str:
    kept: list[str] = []
    inside = False
    for line in text.splitlines():
        if _HEADER.match(line):
            inside = line.strip().startswith(prefix)
        if inside and line.strip():
            kept.append(line.rstrip())
    return "\n".join(kept)


# ---------------------------------------------------------------------------------------------
# The write path: `pre-tool`, on every call that writes.


def refusal(ctx: GitContext, writing: list[str], tool_name: str, tool_input: dict) -> str:
    """Why this call may not write `writing` (paths relative to this tree), or "" when it may.

    Reads one Tier B file. Hashes nothing but a section file that is itself among `writing`."""
    if not writing:
        return ""
    record = live(ctx)
    if record is None:
        return ""
    hit = _touched(record, writing) or _section_moved(ctx, record, writing, tool_name, tool_input)
    return _refused(record, hit) if hit else ""


def _touched(record: dict[str, Any], writing: list[str]) -> str:
    """The first of `writing` that is frozen whole, holds frozen files, or is a runner's file."""
    frozen = {rel.casefold() for rel in record.get("paths") or {}}
    for rel in writing:
        folded = rel.replace("\\", "/").casefold().rstrip("/")
        holds = folded in ("", ".") or any(path.startswith(folded + "/") for path in frozen)
        if folded in frozen or holds or frozen_by_name(folded):
            return rel
    return ""


def _section_moved(ctx: GitContext, record: dict[str, Any], writing: list[str], tool_name: str,
                   tool_input: dict) -> str:
    """The first section file of `writing` whose runner section this call would change."""
    sections = record.get("sections") or {}
    for rel in writing:
        if PurePosixPath(rel).name not in _SECTIONS:
            continue
        after = _after(ctx.worktree_root / rel, tool_name, tool_input)
        if after is None or section_hash(rel, after) != (sections.get(rel) or _blank(rel)):
            return rel
    return ""


def _after(path: Path, tool_name: str, tool_input: dict) -> str | None:
    """The file's text once this call has run, or None where that cannot be told before it: a
    shell line, whose effect on the file only running it shows."""
    if tool_name == "Write":
        return str(tool_input.get("content") or "")
    text = _read(path) if tool_name in ("Edit", "MultiEdit") else None
    if text is None:
        return None
    for edit in tool_input.get("edits") or [tool_input]:
        text = _edited(text, edit)
    return text


def _edited(text: str, edit: Any) -> str:
    if not isinstance(edit, dict):
        return text
    old, new = str(edit.get("old_string") or ""), str(edit.get("new_string") or "")
    return text.replace(old, new) if edit.get("replace_all") else text.replace(old, new, 1)


def _refused(record: dict[str, Any], rel: str) -> str:
    return (
        f"claude-bestpractice: {rel} is frozen for card {record.get('card')} in this tree: the "
        "acceptance tests, what lies in the test directories (conftest, helpers, fixtures, "
        "snapshots) and the runners' configuration, frozen before the code so that the code is "
        "what makes them pass. Product code is not frozen: write that instead.\n"
        "  A test that seems wrong is not yours to fix. Say which criterion it contradicts, and "
        "stop on it. New tests in new files are yours to add.\n"
        "  Only the founder lifts this, with `+refreeze` in their own message; then "
        "`claude-bp freeze --lift`, or `claude-bp freeze <card> <tests>` again to replace it. "
        "A frozen file changed by another route: `claude-bp freeze --restore`."
    )


# ---------------------------------------------------------------------------------------------
# The evidence path: the Stop gate and `claude-bp verify`.


def moved(ctx: GitContext) -> list[str]:
    """Every frozen path whose bytes or runner section no longer match, and every runner file
    added since, in this tree. Empty where nothing is frozen here."""
    record = live(ctx)
    if record is None:
        return []
    paths = record.get("paths") or {}
    now = blob_hashes(ctx, list(paths))
    found = {rel for rel, sha in paths.items() if now.get(rel) != sha}
    listing = _listed(ctx)
    found |= {rel for rel in listing if frozen_by_name(rel) and rel not in paths}
    return sorted(found | _sections_moved_now(ctx, record, listing))


def _sections_moved_now(ctx: GitContext, record: dict[str, Any], listing: list[str]) -> set[str]:
    sections = record.get("sections") or {}
    held = set(sections) | {rel for rel in listing if PurePosixPath(rel).name in _SECTIONS}
    found: set[str] = set()
    for rel in held:
        text = _read(ctx.worktree_root / rel)
        current = _blank(rel) if text is None else section_hash(rel, text)
        if current != (sections.get(rel) or _blank(rel)):
            found.add(rel)
    return found


def not_evidence(ctx: GitContext, paths: list[str]) -> str:
    """Why a run over a moved freeze is not evidence, and the ways back."""
    record = live(ctx) or {}
    return (
        f"the tests frozen for card {record.get('card')} have changed since they were frozen: "
        f"{', '.join(paths[:8])}. A run over tests edited to pass is not evidence that the code "
        "works.\n  Put them back with `claude-bp freeze --restore` and make the code pass them; "
        "a runner file or section added or changed is undone by hand. Only the founder's "
        "`+refreeze` changes what is frozen."
    )


# ---------------------------------------------------------------------------------------------
# The command: `claude-bp freeze`.


def show(ctx: GitContext) -> tuple[int, list[str]]:
    record = live(ctx)
    if record is None:
        return 0, ["nothing is frozen in this tree"]
    lines = [f"frozen for card {record.get('card')} since "
             f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(float(record.get('at') or 0)))}",
             f"  acceptance: {', '.join(record.get('acceptance') or [])}",
             f"  {len(record.get('paths') or {})} file(s) by hash; runner sections of "
             f"{', '.join(sorted(record.get('sections') or {})) or 'none'}"]
    shifted = moved(ctx)
    if shifted:
        lines.append(f"  CHANGED since: {', '.join(shifted)}")
    return 0, lines


def _standing(record: dict[str, Any]) -> str:
    return (f"card {record.get('card')}'s tests are frozen in this tree, and only the founder "
            "lifts or replaces a freeze: `+refreeze`, typed in their own message. Ask them, "
            "showing what would change in the tests and why; then run this again.")


def lift(ctx: GitContext) -> tuple[int, list[str]]:
    """Take this tree's freeze away, on the founder's `+refreeze`. Spends the word."""
    record = live(ctx)
    if record is None:
        return 0, ["nothing is frozen in this tree"]
    if not config.awaited(ctx, config.APPROVE_REFREEZE):
        return 1, [_standing(record)]
    record_path(ctx).unlink()
    config.clear_switch(ctx, config.APPROVE_REFREEZE)
    return 0, [f"lifted the freeze of card {record.get('card')}, on the founder's word"]


def restore(ctx: GitContext) -> tuple[int, list[str]]:
    """Put each frozen file whose bytes moved back as it was frozen, from the blob the freeze
    stored. A section or a new runner file is not restored: it is named."""
    record = live(ctx)
    if record is None:
        return 0, ["nothing is frozen in this tree"]
    paths = record.get("paths") or {}
    now = blob_hashes(ctx, list(paths))
    back = [rel for rel, sha in sorted(paths.items()) if now.get(rel) != sha and _put_back(ctx, rel, sha)]
    left = moved(ctx)
    lines = [f"restored {rel}" for rel in back] or ["no frozen file had moved"]
    if left:
        lines.append(f"still changed, to undo by hand: {', '.join(left)}")
    return (1 if left else 0), lines


def _put_back(ctx: GitContext, rel: str, sha: str) -> bool:
    blob = subprocess.run(["git", "cat-file", "blob", sha], cwd=str(ctx.worktree_root),
                          capture_output=True, timeout=60, env=quiet_env())
    if blob.returncode != 0:
        return False
    target = ctx.worktree_root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(blob.stdout)
    return True


def freeze(ctx: GitContext, card: str, named: list[str], refactor: bool,
           session_id: str) -> tuple[int, list[str]]:
    """Freeze `named` (or the tests changed since the baseline) and the rest of the frozen set,
    for `card`, once they fail now — or, with `refactor`, pass on the untouched baseline code.
    Replacing a standing freeze spends the founder's `+refreeze`; nothing is written on refusal."""
    standing = live(ctx)
    refused = _refused_outright(ctx, standing, card)
    if refused:
        return 1, [refused]
    baseline = _baseline(ctx, session_id)
    acceptance, why = _acceptance(ctx, named, baseline)
    if not why and refactor:
        why = _beyond_the_tests(ctx, baseline, acceptance)
    outcome = {} if why else _judge(ctx, acceptance, refactor)
    why = why or "\n".join(outcome.get("problems") or [])
    if why:
        return 1, [f"nothing frozen: {why}"]
    record = _record(ctx, card, baseline, acceptance, refactor, outcome)
    store.write_json(record_path(ctx), record)
    if standing is not None:
        config.clear_switch(ctx, config.APPROVE_REFREEZE)
    return 0, _frozen_lines(record)


def _refused_outright(ctx: GitContext, standing: dict[str, Any] | None, card: str) -> str:
    """Why no freeze is made here at all, before any test runs, or ""."""
    if standing is not None and not config.awaited(ctx, config.APPROVE_REFREEZE):
        return _standing(standing)
    if plan.find(ctx, card) is None:
        return (f"no card {card} is on the board. A freeze belongs to the card whose tests it "
                "holds: `claude-bp-plan list` names them.")
    return ""


def _baseline(ctx: GitContext, session_id: str) -> str:
    from . import sessions

    rec = sessions.get(ctx, session_id) if session_id else None
    return (rec.baseline_commit if rec is not None else "") or sessions.branch_point(ctx)


def _acceptance(ctx: GitContext, named: list[str], baseline: str) -> tuple[list[str], str]:
    """The acceptance tests, relative to this tree, and "" — or nothing, and why."""
    root = ctx.worktree_root
    if not named:
        changed = sorted(rel for rel in changed_files(ctx, baseline)
                         if _a_test_file(rel) and (root / rel).is_file())
        return changed, "" if changed else (
            f"no test was named and none changed since the baseline {baseline[:12]}. Name the "
            "acceptance tests: `claude-bp freeze <card> <test file>…`")
    rels = [_relative(root, raw) for raw in named]
    missing = [raw for raw, rel in zip(named, rels) if not rel or not (root / rel).is_file()]
    return rels, f"no such test file in this tree: {', '.join(missing)}" if missing else ""


def _relative(root: Path, raw: str) -> str:
    try:
        return (Path.cwd() / raw).resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return ""


def _beyond_the_tests(ctx: GitContext, baseline: str, acceptance: list[str]) -> str:
    """For a refactor: the product files already changed since the baseline, as a refusal."""
    beyond = sorted(rel for rel in changed_files(ctx, baseline)
                    if rel not in acceptance and not _bookkeeping(rel) and not _test_side(rel))
    return (f"a refactor's tests are frozen over the baseline's own code, and {', '.join(beyond)} "
            f"changed since {baseline[:12]}. Freeze before changing product code.") if beyond else ""


def _test_side(rel: str) -> bool:
    return (_in_test_dir(rel) or _a_test_file(rel) or frozen_by_name(rel)
            or PurePosixPath(rel).name in _SECTIONS)


def _record(ctx: GitContext, card: str, baseline: str, acceptance: list[str], refactor: bool,
            outcome: dict[str, Any]) -> dict[str, Any]:
    listing = _listed(ctx)
    whole = sorted(set(acceptance) | {rel for rel in listing
                                      if _in_test_dir(rel) or frozen_by_name(rel)})
    sections = {rel: section_hash(rel, text) for rel in listing
                if PurePosixPath(rel).name in _SECTIONS
                for text in [_read(ctx.worktree_root / rel)] if text is not None}
    return {"card": card, "worktree": ctx.worktree_root.as_posix(), "tree": _tree_id(ctx),
            "branch": ctx.branch, "baseline": baseline, "at": time.time(), "refactor": refactor,
            "acceptance": acceptance, "paths": blob_hashes(ctx, whole, write=True),
            "sections": sections, "ids": outcome.get("ids") or [],
            "outcome": {"verdict": outcome.get("verdict") or "", "unrun": outcome.get("unrun") or []}}


def _frozen_lines(record: dict[str, Any]) -> list[str]:
    outcome = record["outcome"]
    lines = [f"frozen for card {record['card']}: {len(record['paths'])} file(s) by hash, and the "
             f"runner sections of {', '.join(sorted(record['sections'])) or 'no shared file'}",
             f"  acceptance: {', '.join(record['acceptance'])}",
             f"  {outcome['verdict']}: {', '.join(record['ids']) or 'nothing run'}"]
    if outcome["unrun"]:
        lines.append("  " + _NOT_RUN.format(", ".join(outcome["unrun"])))
    lines.append("  Until the founder's `+refreeze`, no write in this tree reaches them.")
    return lines


# ---------------------------------------------------------------------------------------------
# Running the acceptance tests at the freeze.


def _judge(ctx: GitContext, acceptance: list[str], refactor: bool) -> dict[str, Any]:
    """Run the acceptance tests as the freeze requires: the problems that refuse it, the test
    ids that ran, the files no runner here runs, and the verdict to record."""
    python = [rel for rel in acceptance if rel.endswith(".py")]
    go = [rel for rel in acceptance if rel.endswith(".go")]
    problems: list[str] = []
    ids: list[str] = []
    for files, run in ((python, _pytest), (go, _go)):
        if files:
            problem, ran = run(ctx, files, refactor)
            problems += [problem] if problem else []
            ids += ran
    return {"problems": problems, "ids": ids,
            "unrun": [rel for rel in acceptance if rel not in python and rel not in go],
            "verdict": "passed on the baseline code" if refactor else "failed before the code"}


def _ran(argv: list[str], root: Path) -> tuple[int, str]:
    """Exit status and everything said, of a runner the freeze starts. 127 where it is absent."""
    try:
        proc = subprocess.run(argv, cwd=str(root), capture_output=True, encoding="utf-8",
                              errors="replace", timeout=_RUN_SECONDS,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    except FileNotFoundError:
        return 127, f"{argv[0]} is not on PATH"
    except subprocess.TimeoutExpired:
        return 124, f"`{' '.join(argv)}` ran past {_RUN_SECONDS} seconds"
    return proc.returncode, proc.stdout + proc.stderr


def _pytest(ctx: GitContext, files: list[str], refactor: bool) -> tuple[str, list[str]]:
    root = ctx.worktree_root
    with tempfile.TemporaryDirectory(prefix="claude-bestpractice-freeze-") as scratch:
        report = Path(scratch) / "report.xml"
        # `addopts` blanked, as the gate's own run blanks it: a deselect there is not a pass.
        argv = witness.python_for(root, root) + [
            "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
            f"--junitxml={report}", *files]
        code, said = _ran(argv, root)
        cases = _cases(report)
    judged = _not_passing(cases, code, said) if refactor else _not_failing(ctx, cases, code, said)
    return judged, [ident for ident, _, _ in cases]


def _cases(report: Path) -> list[tuple[str, str, str]]:
    """(test id, pass/failure/error/skipped, what it said) of each case a junit report holds."""
    try:
        root = ET.parse(str(report)).getroot()
    except (OSError, ET.ParseError):
        return []
    out = []
    for case in root.iter("testcase"):
        ident = "::".join(part for part in (case.get("classname"), case.get("name")) if part)
        broke = next((child for child in case if child.tag in ("failure", "error", "skipped")), None)
        said = "" if broke is None else f"{broke.get('message') or ''}\n{broke.text or ''}"
        out.append((ident, "pass" if broke is None else broke.tag, said))
    return out


def _not_failing(ctx: GitContext, cases: list[tuple[str, str, str]], code: int, said: str) -> str:
    """Why these pytest results are not every test failing before the code, or ""."""
    if not cases:
        return f"pytest ran none of them (exit {code}): {_gist(said)}"
    passing = [ident for ident, state, _ in cases if state in ("pass", "skipped")]
    if passing:
        return ("these pass or skip before any code is written, so they test nothing the card "
                f"adds: {', '.join(passing)}. A test of behaviour that must stay is a refactor's: "
                "`--refactor`.")
    wrong = [f"{ident} — {_gist(text)}" for ident, state, text in cases
             if state == "error" and not _a_symbol_not_yet_written(ctx.worktree_root, text)]
    if wrong:
        return ("these fail for a reason the code will not fix, not on an assertion or on a "
                f"symbol the card adds: {'; '.join(wrong)}")
    return ""


def _not_passing(cases: list[tuple[str, str, str]], code: int, said: str) -> str:
    """Why these pytest results are not every test passing on the baseline code, or ""."""
    failing = [ident for ident, state, _ in cases if state != "pass"]
    if code == 0 and cases and not failing:
        return ""
    return ("a refactor's tests pass on the baseline code before it changes, and these do not: "
            f"{', '.join(failing) or _gist(said)}")


def _a_symbol_not_yet_written(root: Path, text: str) -> bool:
    """Whether an error is an import of something the project itself does not have yet."""
    for match in _MISSING.finditer(text):
        module = match.group("module") or match.group("missing") or match.group("owner")
        top = module.split(".")[0]
        if any((base / top).is_dir() or (base / f"{top}.py").is_file()
               for base in (root, root / "src")):
            return True
    return False


def _gist(text: str) -> str:
    """The line of a runner's output that names the error, else its first."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    named = [line for line in lines if "Error" in line or "error:" in line]
    return (named[-1] if named else lines[0] if lines else "no output")[:240]


def _go(ctx: GitContext, files: list[str], refactor: bool) -> tuple[str, list[str]]:
    root = ctx.worktree_root
    names = sorted({name for rel in files for name in _GO_TEST.findall(_read(root / rel) or "")})
    if not names:
        return f"no `func TestX(t *testing.T)` in {', '.join(files)}", []
    packages = sorted({"./" + PurePosixPath(rel).parent.as_posix() for rel in files})
    code, said = _ran(["go", "test", "-json", "-count=1", "-run", f"^({'|'.join(names)})$",
                       *packages], root)
    if refactor:
        failed = code != 0 or _go_events(said, "fail")
        return (f"a refactor's go tests pass on the baseline code, and these do not: "
                f"{', '.join(_go_events(said, 'fail')) or _gist(said)}" if failed else ""), names
    return go_not_failing(said, code, names), names


def _go_events(said: str, action: str) -> list[str]:
    """The tests `go test -json` reported with `action`."""
    found = []
    for line in said.splitlines():
        try:
            event = json.loads(line) if line.startswith("{") else None
        except ValueError:
            event = None
        if isinstance(event, dict) and event.get("Action") == action and event.get("Test"):
            found.append(str(event["Test"]))
    return found


def go_not_failing(said: str, code: int, names: list[str]) -> str:
    """Why this `go test -json` output is not every named test failing before the code, or ""."""
    passed = sorted(set(_go_events(said, "pass")) & set(names))
    if passed or code == 0:
        return ("these pass before any code is written, so they test nothing the card adds: "
                f"{', '.join(passed or names)}")
    if _go_events(said, "fail") or _GO_UNDEFINED.search(said):
        return ""
    return f"go test failed for a reason the code will not fix: {_gist(said)}"
