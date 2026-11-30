"""Acceptance tests frozen before the code, in their own worktree, until the founder says otherwise.

The failure this closes: an implementer "makes the tests pass" by editing the tests, a conftest,
a fixture or the runner's configuration. So, before any product code, `claude-bp freeze` records
in Tier B, for this worktree and one card, every file that decides what the tests check — the
acceptance tests, the helpers and fixtures in a test directory (`TEST_DIRS`) changed since the
baseline, every runner file (`frozen_by_name`) — by git blob hash, and the runner sections of shared config files
(`_SECTIONS`) by the hash of what the section says, read by its file's own grammar (`section_hash`).
Product code is never frozen.

A freeze is only recorded over tests that fail now (`_not_failing`): a test that passes before the
code tests nothing the card adds. Failing on an import of a symbol the project does not have yet
counts; failing on anything the code will not fix does not. A refactor's freeze asks the opposite:
green on the baseline code, with no product file changed since the baseline.

Binding three ways: `pre-tool` refuses a write to a frozen path (`refusal`, one small Tier B read,
hashing only a section file that is itself being written); the Stop gate's verdict over a moved
freeze is not a pass (`moved`); and only the founder's `+refreeze`, said to the chat holding it,
lifts or replaces it — until the card is done or withdrawn, which ends it (`ended`, `applying`).
One window before that: while no product file has changed since the freeze (`amendable`), the
planner amends the card's tests after a review and freezes them again, still only over failing
tests (#435).
What the trunk carried in since the freeze is the trunk's, not an edit (`_reconciled`). Only
pytest and go tests are run here; other runners' tests are frozen by hash and answered for by the
repository's own `make ci` (decision 0121).
"""

from __future__ import annotations

import configparser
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

try:
    import tomllib
except ImportError:  # Python 3.9 and 3.10 have no TOML reader: `section_hash` hashes the file whole.
    tomllib = None  # type: ignore[assignment]

from . import config, plan, projectfiles, store, testcount, witness
from .gitctx import GitContext, changed_files, quiet_env, trunk

DIRNAME = "freezes"

# Directories whose files are the tests' own: helpers, fixtures, snapshots, data. Frozen where
# changed since the baseline; another open card's tests in the same tree are not this one's (#435).
TEST_DIRS = frozenset({"tests", "test", "__tests__", "__snapshots__", "testdata", "fixtures",
                       "e2e"})

# Files that configure a runner by existing: frozen where they are, refused where they would be
# new. A `conftest.py` written beside the tests can patch the bug away before every test runs.
_RUNNER_FILES = frozenset({"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml",
                           ".pytest.toml"})
_RUNNER_CONFIG = re.compile(
    r"^(?:(?:jest|vitest|vite|playwright|cypress)\.config|vitest\.workspace)\.[cm]?[jt]s(?:on)?$"
    r"|^\.mocharc(?:\.\w+)?$|^karma\.conf\.[cm]?[jt]s$")

# Shared config files, frozen by the runner's part of them only: a version bump in
# `pyproject.toml` is product work, `addopts = --deselect …` is rigging. `package.json` by its
# `jest` key, `pyproject.toml` by its `tool.pytest` table, however TOML spells it; the INI files
# by their pytest section, each named as pytest reads it.
_SECTIONS = {"pyproject.toml": "tool.pytest", "setup.cfg": "tool:pytest", "tox.ini": "pytest",
             "package.json": "jest"}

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
    record = _kept(ctx)
    return None if record is None or record.get("lifted") else record


def _kept(ctx: GitContext) -> dict[str, Any] | None:
    """This tree's record, standing or lifted on the founder's word, or None."""
    record = store.read_json(record_path(ctx), default=None)
    if not isinstance(record, dict) or record.get("tree") != _tree_id(ctx):
        return None
    return record


def _lift(ctx: GitContext, record: dict[str, Any], word: str) -> None:
    """Lift this tree's freeze on the founder's `+refreeze`, and spend it. What is kept says the
    word was given for this card, so that the freeze after it takes the amended tests (YooKassa
    audit #9: lifted by hand, the next freeze refused them as passing, and nothing was frozen)."""
    store.write_json(record_path(ctx), {"card": record.get("card"), "tree": record.get("tree"),
                                        "worktree": record.get("worktree"), "lifted": time.time()})
    config.spend_word(ctx, config.APPROVE_REFREEZE, word)


def _lifted_for(ctx: GitContext, card: str) -> bool:
    """Whether this tree's freeze of `card` was lifted on the founder's word, and not yet made
    again."""
    record = _kept(ctx)
    return record is not None and bool(record.get("lifted")) and str(record.get("card")) == card


# Where a tree was told once that it writes a risky path with no tests frozen (#428).
ADVISED_DIR = "risky-writes"


def unplanned_risk(ctx: GitContext, writing: list[str]) -> str:
    """What a write of `writing` (this tree's paths) to a risky place, as `mergecheck.risky_places`
    names one, is told where no freeze stands in the tree and the tree was not told before; ""
    otherwise. Advisory: the founder's defaults put `bestpractice:planner` first there, and
    nothing refuses a session that writes the code itself (#428)."""
    from . import mergecheck

    places = mergecheck.risky_places(dict.fromkeys(writing, 0), ctx)
    if not places or _advised(ctx) or live(ctx) is not None:
        return ""
    kind, paths = next(iter(places.items()))
    return (f"{paths[0]} is a risky path ({kind}), and no acceptance tests are frozen in this "
            "tree. On a risky path the founder's defaults put `bestpractice:planner` before the "
            "code: the spec from their words, the criteria and failing acceptance tests, frozen "
            "with `claude-bp freeze <card>`. Said once for this tree; nothing is refused, and the "
            "merge still asks an `independent-reviewer` of this diff.")


def _advised_path(ctx: GitContext) -> Path:
    return store.tier_b(ctx, ADVISED_DIR, record_path(ctx).name)


def _advised(ctx: GitContext) -> bool:
    """Was this tree, as its `.git` is now, told `unplanned_risk` already?"""
    found = store.read_json(_advised_path(ctx), default=None)
    return isinstance(found, dict) and found.get("tree") == _tree_id(ctx)


def advised(ctx: GitContext) -> None:
    """Keep that this tree was told, so that it is told once. A write that fails tells it again."""
    try:
        store.write_json(_advised_path(ctx), {"tree": _tree_id(ctx), "at": time.time()})
    except OSError:
        return


def frozen_by_name(rel: str) -> bool:
    """Whether `rel` is a runner's file by its name alone, wherever it is and whether or not it
    exists yet."""
    name = PurePosixPath(rel).name
    return name in _RUNNER_FILES or bool(_RUNNER_CONFIG.match(name))


def _in_test_dir(rel: str) -> bool:
    return any(part in TEST_DIRS for part in PurePosixPath(rel).parts[:-1])


def _a_test_file(ctx: GitContext, rel: str) -> bool:
    """A file a runner of this tree collects as tests (`testcount.a_test_path`), not its support."""
    return testcount.a_test_path(rel, ctx, support=False)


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
    """Git's blob hash of each file of `rels` that is there; a missing or unreadable one is left
    out, so it reads as moved. `write` also stores the blobs, which is what `restore` puts back.

    One git call for all of them; where its answers do not pair up with the names (a file it
    could not read, a newline in a name), each is hashed alone, so one bad file does not make
    every frozen path read as moved."""
    present = [rel for rel in rels if (ctx.worktree_root / rel).is_file()]
    if not present:
        return {}
    flag = ["-w"] if write else []
    code, said = _git(ctx, ["hash-object", *flag, "--stdin-paths"], "\n".join(present) + "\n")
    hashes = said.split()
    if code == 0 and len(hashes) == len(present):
        return dict(zip(present, hashes))
    alone = {rel: _git(ctx, ["hash-object", *flag, "--", rel]) for rel in present}
    return {rel: said.strip() for rel, (code, said) in alone.items() if code == 0 and said.strip()}


def _git(ctx: GitContext, args: list[str], given: str | None = None) -> tuple[int, str]:
    """Exit status and output of one git command in this tree."""
    proc = subprocess.run(["git", "--literal-pathspecs", *args], cwd=str(ctx.worktree_root),
                          input=given, capture_output=True, encoding="utf-8",
                          errors="surrogateescape", timeout=120, env=quiet_env())
    return proc.returncode, proc.stdout


def section_hash(rel: str, text: str) -> str:
    """The hash of the runner's part of a shared config file (`_SECTIONS`), from its text.

    Of what the part says, as its file's grammar reads it: a comment, a key moved, or the same
    setting spelled as a dotted key or an inline table hashes the same, and any setting changed
    does not. What the grammar cannot read is hashed whole, and so is `pyproject.toml` below
    Python 3.11, which has no `tomllib`: stricter, never looser."""
    name = PurePosixPath(rel).name
    try:
        body = json.dumps(runner_section(name, text, _SECTIONS[name]), sort_keys=True, default=str)
    except (ValueError, configparser.Error):
        body = text
    return hashlib.sha1(body.encode("utf-8", "surrogateescape")).hexdigest()


class Unreadable(ValueError):
    """No reader of this file's grammar is at hand."""


def runner_section(name: str, text: str, section: str) -> Any:
    """The `section` of the config file `name` as data, None where it has none, read by the
    file's own grammar: JSON, TOML (`section` a dotted path, "" the whole document), or INI as
    pytest's own reader takes it: no interpolation, keys as written, comments only on their own
    line; a `[DEFAULT]` section, which pytest does not read, is counted in: stricter. Also how
    `testcount` reads what a project configures its runners to collect."""
    if name.endswith(".json"):
        return _dotted(json.loads(text), section)
    if name.endswith(".toml"):
        if tomllib is None:
            raise Unreadable(name)
        return _dotted(tomllib.loads(text), section)
    parser = configparser.RawConfigParser()
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string(text)
    return dict(parser.items(section)) if parser.has_section(section) else None


def _dotted(data: Any, section: str) -> Any:
    for key in filter(None, section.split(".")):
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _blank(rel: str) -> str:
    """The section hash of a file that carries no runner section: what a new file is held to."""
    return section_hash(rel, "{}" if rel.endswith(".json") else "")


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
    # Only on a hit, so the write path stays one read: the planner amending its own tests before
    # any code is the review loop working, not rigging (#435).
    if not hit or amendable(ctx, record):
        return ""
    # The founder's `+refreeze` opens the tests: the first write to them lifts the freeze and
    # spends it. Refused, then denied `claude-bp freeze --lift` by Claude Code's own classifier, a
    # session had no way to put the amended tests in (YooKassa audit #9).
    word = _word_for(ctx, record)
    if word:
        _lift(ctx, record, word)
        return ""
    return _refused(record, hit)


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
        after = after_the_call(ctx.worktree_root / rel, tool_name, tool_input)
        if after is None or section_hash(rel, after) != (sections.get(rel) or _blank(rel)):
            return rel
    return ""


def after_the_call(path: Path, tool_name: str, tool_input: dict) -> str | None:
    """The file's text once this call has run, or None where that cannot be told before it: a
    shell line, whose effect on the file only running it shows. Read by the migration gate in
    `pre-tool` too, which judges what a write adds to a file against what it held."""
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
        "  Product code has changed since the freeze, so the tests are no longer the planner's "
        "to amend. "
        "It ends with the card, done or withdrawn. Before that only the founder lifts it, with "
        "`+refreeze` in their own message to this chat: the next write to the tests then goes "
        "through and lifts it, and `claude-bp freeze <card> <tests>` freezes the amended tests "
        "again, passing or not. A frozen file changed by another route: "
        "`claude-bp freeze --restore`."
    )


# ---------------------------------------------------------------------------------------------
# The evidence path: the Stop gate and `claude-bp verify`.


def moved(ctx: GitContext) -> list[str]:
    """Every frozen path whose bytes or runner section no longer match, and every runner file
    added since, in this tree. Empty where nothing is frozen here, or the card is finished."""
    record = applying(ctx)
    return _reconciled(ctx, record)[1] if record is not None else []


def applying(ctx: GitContext) -> dict[str, Any] | None:
    """`live`, and only while its card is still open: next, doing or paused. A freeze whose card
    is done, withdrawn or gone guards nothing, and is lifted here. Reads the ledger, so it is
    asked at the Stop and by the command, never on the write path."""
    record = live(ctx)
    if record is None:
        return None
    card = plan.find(ctx, str(record.get("card") or ""))
    if card is not None and card.state != plan.DONE:
        return record
    record_path(ctx).unlink(missing_ok=True)
    return None


def ended(ctx: GitContext, card_id: str) -> list[str]:
    """Lift every tree's freeze of `card_id`, which has just gone to done or been withdrawn: the
    work it guarded is finished, and no word of the founder's is owed for that. The trees whose
    freeze went, by the worktree each was made in."""
    lifted: list[str] = []
    folder = store.tier_b(ctx, DIRNAME)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = store.read_json(path, default=None)
        if isinstance(record, dict) and str(record.get("card") or "") == card_id:
            path.unlink(missing_ok=True)
            lifted.append(str(record.get("worktree") or path.stem))
    return lifted


def _reconciled(ctx: GitContext, record: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """(the record, every path moved) once what the trunk carried in is stamped as frozen.

    A worktree takes the trunk in after every merge, and another session's merged card may
    have edited a test this one froze. That edit was made and reviewed on its own card; it is
    not this session's. So a path whose bytes (or section) are now the trunk's own, where the
    trunk changed it since the freeze, is re-stamped to them rather than named."""
    found, sections = _moved_now(ctx, record)
    files, parts = _taken_in(ctx, record, found, sections)
    if files or parts:
        record = _restamped(ctx, record, files, parts)
    return record, sorted((found - set(files)) | (sections - set(parts)))


def _moved_now(ctx: GitContext, record: dict[str, Any]) -> tuple[set[str], set[str]]:
    """(frozen files whose bytes moved and runner files added, section files whose runner
    section moved), against the record as it stands."""
    paths = record.get("paths") or {}
    now = blob_hashes(ctx, list(paths))
    listing = _listed(ctx)
    found = {rel for rel, sha in paths.items() if now.get(rel) != sha}
    found |= {rel for rel in listing if frozen_by_name(rel) and rel not in paths}
    return found, _sections_moved_now(ctx, record, listing)


def _taken_in(ctx: GitContext, record: dict[str, Any], found: set[str],
              sections: set[str]) -> tuple[dict[str, str | None], dict[str, str]]:
    """What of `found` and `sections` the trunk carried in since the freeze (`_files_taken_in`,
    `_sections_taken_in`). Nothing where no trunk resolves: then every change is this tree's."""
    if not (found or sections):
        return {}, {}
    # A freeze recorded before the trunk was stamped on it is measured from its baseline.
    trunk, then = _trunk(ctx), str(record.get("trunk") or record.get("baseline") or "")
    # Unreadable, the freeze's trunk would make every path the trunk holds read as changed by it.
    if not trunk or _git(ctx, ["cat-file", "-e", f"{then}^{{commit}}"])[0] != 0:
        return {}, {}
    return (_files_taken_in(ctx, trunk, then, sorted(found)),
            _sections_taken_in(ctx, trunk, then, sorted(sections)))


def _trunk(ctx: GitContext) -> str:
    """The trunk as this clone last fetched it, or the local default branch where there is no
    remote and this tree is not on it; "" where neither is. Not this tree's own branch: its
    commits would be read as the trunk's."""
    found = trunk(ctx)
    return found.ref if found.remote or found.name != ctx.branch else ""


def _blobs_at(ctx: GitContext, commit: str, rels: list[str]) -> dict[str, str]:
    """The blob of each of `rels` at `commit`; one it does not have is left out."""
    code, said = _git(ctx, ["ls-tree", "-r", "-z", commit, "--", *rels])
    found: dict[str, str] = {}
    for entry in said.split("\0") if code == 0 else []:
        meta, _, rel = entry.partition("\t")
        kind = meta.split()
        if rel and len(kind) == 3 and kind[1] == "blob":
            found[rel] = kind[2]
    return found


def _files_taken_in(ctx: GitContext, trunk: str, then: str,
                    rels: list[str]) -> dict[str, str | None]:
    """Of `rels`, each whose bytes here are the trunk's where the trunk changed it since `then`:
    its hash now, or None where the trunk removed it and so did this tree."""
    if not rels:
        return {}
    here, theirs, was = (blob_hashes(ctx, rels), _blobs_at(ctx, trunk, rels),
                         _blobs_at(ctx, then, rels))
    return {rel: here.get(rel) for rel in rels
            if here.get(rel) == theirs.get(rel) and theirs.get(rel) != was.get(rel)}


def _sections_taken_in(ctx: GitContext, trunk: str, then: str, rels: list[str]) -> dict[str, str]:
    """Of the section files `rels`, each whose runner section here is the trunk's where the
    trunk changed it since `then`: its section hash now."""
    taken: dict[str, str] = {}
    for rel in rels:
        text = _read(ctx.worktree_root / rel)
        current = _blank(rel) if text is None else section_hash(rel, text)
        if current == _section_at(ctx, trunk, rel) != _section_at(ctx, then, rel):
            taken[rel] = current
    return taken


def _section_at(ctx: GitContext, commit: str, rel: str) -> str:
    code, text = _git(ctx, ["show", f"{commit}:{rel}"])
    return section_hash(rel, text) if code == 0 else _blank(rel)


def _restamped(ctx: GitContext, record: dict[str, Any], files: dict[str, str | None],
               parts: dict[str, str]) -> dict[str, Any]:
    """The record with what the trunk carried in stamped as frozen, written back."""
    paths = {rel: sha for rel, sha in (record.get("paths") or {}).items() if rel not in files}
    paths.update({rel: sha for rel, sha in files.items() if sha})
    record = {**record, "paths": paths, "sections": {**(record.get("sections") or {}), **parts}}
    store.write_json(record_path(ctx), record)
    return record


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
    record = applying(ctx)
    if record is None:
        return 0, ["nothing is frozen in this tree"]
    record, shifted = _reconciled(ctx, record)
    lines = [f"frozen for card {record.get('card')} since "
             f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(float(record.get('at') or 0)))}",
             f"  acceptance: {', '.join(record.get('acceptance') or [])}",
             f"  {len(record.get('paths') or {})} file(s) by hash; runner sections of "
             f"{', '.join(sorted(record.get('sections') or {})) or 'none'}"]
    if shifted:
        lines.append(f"  CHANGED since: {', '.join(shifted)}")
    return 0, lines


def _standing(record: dict[str, Any]) -> str:
    return (f"card {record.get('card')}'s tests are frozen in this tree, and only the founder "
            "lifts it, or replaces it once product code has changed since it was made or for "
            "another card: `+refreeze`, typed in their own message. Ask them, showing what would "
            "change in the tests and why; then run this again.")


def _chat() -> str:
    """The harness id of the chat this command runs in, or "" outside one."""
    return os.environ.get("CLAUDE_CODE_SESSION_ID", "")


def _word_for(ctx: GitContext, record: dict[str, Any]) -> str:
    """The `+refreeze` this freeze may spend, by the chat it was said to, or "" for none.

    The word said to the chat holding the freeze — for a freeze made outside any chat, the chat
    asking — or one said where no chat was known. Another chat's word is about the freeze in
    front of that chat, and is left for it."""
    said = (config.asked_for(ctx, config.APPROVE_REFREEZE) or "").split()
    holder = str(record.get("chat") or "") or _chat()
    if not holder:
        return said[0] if said else ""
    return holder if holder in said else (config.ANY_CHAT if config.ANY_CHAT in said else "")


def _awaited_word(ctx: GitContext, record: dict[str, Any]) -> str:
    """`_word_for`, allowing the founder's word the grace a gate gives it to be recorded."""
    return str(config.within_grace(lambda: _word_for(ctx, record)) or "")


def lift(ctx: GitContext) -> tuple[int, list[str]]:
    """Take this tree's freeze away, on the founder's `+refreeze`. Spends the word."""
    record = applying(ctx)
    if record is None:
        return 0, ["nothing is frozen in this tree"]
    word = _awaited_word(ctx, record)
    if not word:
        return 1, [_standing(record)]
    _lift(ctx, record, word)
    return 0, [f"lifted the freeze of card {record.get('card')}, on the founder's word; "
               f"`claude-bp freeze {record.get('card')} <tests>` freezes the amended tests again"]


def restore(ctx: GitContext) -> tuple[int, list[str]]:
    """Put each frozen file whose bytes moved back as it was frozen, from the blob the freeze
    stored. A file the trunk carried in is the trunk's, and stays. A section or a new runner
    file is not restored: it is named."""
    record = applying(ctx)
    if record is None:
        return 0, ["nothing is frozen in this tree"]
    record = _reconciled(ctx, record)[0]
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
    standing = applying(ctx)
    word, refused = _refused_outright(ctx, standing, card)
    if refused:
        return 1, [refused]
    baseline = _baseline(ctx, session_id)
    acceptance, why = _acceptance(ctx, named, baseline)
    if not why and refactor:
        why = _beyond_the_tests(ctx, baseline, acceptance)
    mode = "refactor" if refactor else _mode(ctx, card, standing, word, baseline)
    outcome = {} if why else _judge(ctx, acceptance, mode)
    why = why or "\n".join(outcome.get("problems") or [])
    if why:
        return 1, [f"nothing frozen: {why}"]
    record = _record(ctx, card, baseline, acceptance, mode, outcome)
    store.write_json(record_path(ctx), record)
    if word:
        config.spend_word(ctx, config.APPROVE_REFREEZE, word)
    return 0, _frozen_lines(record)


def _refused_outright(ctx: GitContext, standing: dict[str, Any] | None,
                      card: str) -> tuple[str, str]:
    """(the `+refreeze` replacing `standing` spends, why no freeze is made here at all before
    any test runs). Each "" where there is none."""
    if standing is None or (str(standing.get("card") or "") == card
                            and amendable(ctx, standing)):
        return "", _not_on_the_board(ctx, card)
    word = _awaited_word(ctx, standing)
    return word, (_not_on_the_board(ctx, card) if word else _standing(standing))


def _mode(ctx: GitContext, card: str, standing: dict[str, Any] | None, word: str,
          baseline: str) -> str:
    """"amended" where this freeze takes the card's tests passing or not: the founder's
    `+refreeze` was given for this card's freeze, and the code has begun. A test the code already
    passes is then the one the founder asked for, not one that tests nothing (YooKassa audit #9).
    "new" otherwise: they must fail."""
    given = (bool(word) and standing is not None and str(standing.get("card")) == card) \
        or _lifted_for(ctx, card)
    return "amended" if given and _product_now(ctx, baseline) else "new"


def _not_on_the_board(ctx: GitContext, card: str) -> str:
    """Why no freeze is made for `card` before any test runs, or ""."""
    task = plan.find(ctx, card)
    if task is None or task.state == plan.DONE:
        return (f"no open card {card} is on the board. A freeze belongs to the card whose tests "
                "it holds, and ends with it: `claude-bp-plan list` names them.")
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
                         if _a_test_file(ctx, rel) and (root / rel).is_file())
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
                    if rel not in acceptance and not _bookkeeping(rel) and not _test_side(ctx, rel))
    return (f"a refactor's tests are frozen over the baseline's own code, and {', '.join(beyond)} "
            f"changed since {baseline[:12]}. Freeze before changing product code.") if beyond else ""


def _test_side(ctx: GitContext, rel: str) -> bool:
    return (_in_test_dir(rel) or _a_test_file(ctx, rel) or frozen_by_name(rel)
            or PurePosixPath(rel).name in _SECTIONS)


def amendable(ctx: GitContext, record: dict[str, Any]) -> bool:
    """Whether the card's tests are still its planner's to amend and freeze again without the
    founder's word: no product file has changed since the freeze, committed or not (#435). The
    loop planner -> independent reviewer -> planner runs before the code; once the implementer
    has written any, an edit to the tests is what the freeze is for. A record from before the
    snapshot was kept cannot tell, and stays the founder's."""
    then = record.get("product")
    return isinstance(then, dict) and _product_now(ctx, str(record.get("baseline") or "")) == then


def _product_now(ctx: GitContext, baseline: str) -> dict[str, str]:
    """Each product file changed since `baseline` by its blob hash, "" where it is gone: what the
    freeze is measured against to tell whether the code has begun."""
    rels = sorted(rel for rel in changed_files(ctx, baseline or None)
                  if not (_bookkeeping(rel) or _byproduct(rel) or _test_side(ctx, rel)))
    hashes = blob_hashes(ctx, rels)
    return {rel: hashes.get(rel, "") for rel in rels}


def _frozen_set(ctx: GitContext, baseline: str, acceptance: list[str],
                listing: list[str]) -> list[str]:
    """What a freeze holds by hash: the acceptance tests, the helpers and fixtures in the test
    directories changed since the baseline — what this card's planner wrote, not another open
    card's tests in the same tree (#435) — and every runner file, wherever it is."""
    written = {rel for rel in changed_files(ctx, baseline or None)
               if _in_test_dir(rel) and not _a_test_file(ctx, rel) and not _byproduct(rel)
               and (ctx.worktree_root / rel).is_file()}
    return sorted(set(acceptance) | written | {rel for rel in listing if frozen_by_name(rel)})


def _record(ctx: GitContext, card: str, baseline: str, acceptance: list[str], mode: str,
            outcome: dict[str, Any]) -> dict[str, Any]:
    listing = _listed(ctx)
    whole = _frozen_set(ctx, baseline, acceptance, listing)
    sections = {rel: section_hash(rel, text) for rel in listing
                if PurePosixPath(rel).name in _SECTIONS
                for text in [_read(ctx.worktree_root / rel)] if text is not None}
    trunk = _trunk(ctx)
    # The trunk as it stood, so that what it changes afterwards is told from this tree's edits;
    # and the chat holding the freeze, whose `+refreeze` alone lifts it.
    stood = _git(ctx, ["rev-parse", "--verify", "--quiet", f"{trunk}^{{commit}}"])[1].strip() \
        if trunk else ""
    return {"card": card, "worktree": ctx.worktree_root.as_posix(), "tree": _tree_id(ctx),
            "branch": ctx.branch, "baseline": baseline, "trunk": stood, "chat": _chat(),
            "at": time.time(), "refactor": mode == "refactor",
            "acceptance": acceptance, "paths": blob_hashes(ctx, whole, write=True),
            "sections": sections,
            # Made after the code on the word, no window to amend them reopens (decision 0126).
            "product": None if mode == "amended" else _product_now(ctx, baseline),
            "ids": outcome.get("ids") or [],
            "outcome": {"verdict": outcome.get("verdict") or "", "unrun": outcome.get("unrun") or []}}


def _frozen_lines(record: dict[str, Any]) -> list[str]:
    outcome = record["outcome"]
    lines = [f"frozen for card {record['card']}: {len(record['paths'])} file(s) by hash, and the "
             f"runner sections of {', '.join(sorted(record['sections'])) or 'no shared file'}",
             f"  acceptance: {', '.join(record['acceptance'])}",
             f"  {outcome['verdict']}: {', '.join(record['ids']) or 'nothing run'}"]
    if outcome["unrun"]:
        lines.append("  " + _NOT_RUN.format(", ".join(outcome["unrun"])))
    lines.append("  Until the card is done or withdrawn, or the founder's `+refreeze`, no write in "
                 "this tree reaches them.")
    return lines


# ---------------------------------------------------------------------------------------------
# Running the acceptance tests at the freeze.


_VERDICTS = {"refactor": "passed on the baseline code", "new": "failed before the code",
             "amended": "amended after the code, on the founder's `+refreeze`"}


def _judge(ctx: GitContext, acceptance: list[str], mode: str) -> dict[str, Any]:
    """Run the acceptance tests as the freeze requires (`mode`: "new", "refactor" or "amended"):
    the problems that refuse it, the test ids that ran, the files no runner here runs, and the
    verdict to record."""
    python = [rel for rel in acceptance if rel.endswith(".py")]
    go = [rel for rel in acceptance if rel.endswith(".go")]
    problems: list[str] = []
    ids: list[str] = []
    for files, run in ((python, _pytest), (go, _go)):
        if files:
            problem, ran = run(ctx, files, mode)
            problems += [problem] if problem else []
            ids += ran
    return {"problems": problems, "ids": ids,
            "unrun": [rel for rel in acceptance if rel not in python and rel not in go],
            "verdict": _VERDICTS[mode]}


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


def _pytest(ctx: GitContext, files: list[str], mode: str) -> tuple[str, list[str]]:
    root = ctx.worktree_root
    with tempfile.TemporaryDirectory(prefix="claude-bestpractice-freeze-") as scratch:
        report = Path(scratch) / "report.xml"
        # `addopts` blanked, as the gate's own run blanks it: a deselect there is not a pass.
        argv = witness.python_for(root, root) + [
            "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
            f"--junitxml={report}", *files]
        code, said = _ran(argv, root)
        cases = _cases(report)
    if mode == "amended":
        judged = "" if cases else f"pytest ran none of them (exit {code}): {_gist(said)}"
    elif mode == "refactor":
        judged = _not_passing(cases, code, said)
    else:
        judged = _not_failing(ctx, cases, code, said)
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
    """Whether an error is an import of something the project itself does not have yet. The
    package is looked for where `projectfiles.project_dirs` finds a project's own files, two levels down included:
    fuddy's is `backend/src/fuddy`, and read from the root alone its new symbol was a third party's."""
    bases = projectfiles.project_dirs(root)
    for match in _MISSING.finditer(text):
        module = match.group("module") or match.group("missing") or match.group("owner")
        top = module.split(".")[0]
        if any((base / top).is_dir() or (base / f"{top}.py").is_file() for base in bases):
            return True
    return False


def _gist(text: str) -> str:
    """The line of a runner's output that names the error, else its first."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    named = [line for line in lines if "Error" in line or "error:" in line]
    return (named[-1] if named else lines[0] if lines else "no output")[:240]


def _go(ctx: GitContext, files: list[str], mode: str) -> tuple[str, list[str]]:
    root = ctx.worktree_root
    names = sorted({name for rel in files for name in _GO_TEST.findall(_read(root / rel) or "")})
    if not names:
        return f"no `func TestX(t *testing.T)` in {', '.join(files)}", []
    packages = sorted({"./" + PurePosixPath(rel).parent.as_posix() for rel in files})
    code, said = _ran(["go", "test", "-json", "-count=1", "-run", f"^({'|'.join(names)})$",
                       *packages], root)
    return _go_judged(said, code, names, mode), names


def _go_judged(said: str, code: int, names: list[str], mode: str) -> str:
    """Why this `go test -json` run refuses a freeze in `mode`, or ""."""
    if mode == "amended":
        return ""
    if mode == "refactor":
        failed = code != 0 or _go_events(said, "fail")
        return (f"a refactor's go tests pass on the baseline code, and these do not: "
                f"{', '.join(_go_events(said, 'fail')) or _gist(said)}" if failed else "")
    return go_not_failing(said, code, names)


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
