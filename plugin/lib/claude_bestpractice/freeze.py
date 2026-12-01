"""Acceptance tests frozen before the code, in their own worktree, until the founder says otherwise.

The failure this closes: an implementer "makes the tests pass" by editing the tests, a conftest,
a fixture or the runner's configuration. So, before any product code, `claude-bp freeze` records
in Tier B, for this worktree and one card, every file that decides what the tests check — the
acceptance tests, the helpers and fixtures in a test directory (`TEST_DIRS`) they reach by import
or by name (`reached`), every runner file (`frozen_by_name`) — by git blob hash, and the runner
sections of shared config files (`_SECTIONS`) by the hash of what the section says, read by its
file's own grammar (`section_hash`). Product code is never frozen, and neither is a helper no
frozen test reaches: another planner's, beside them in the same directory (#455).

A freeze is only recorded over tests that fail now (`_not_failing`): a test that passes before the
code tests nothing the card adds. Failing on an import of a symbol the project does not have yet
counts; failing on anything the code will not fix does not. A refactor's freeze asks the opposite:
green on the baseline code, with no product file changed since the baseline.

One freeze per tree AND card (`record_path`, the only place a freeze file is named, beside the
one file per tree of the code before 2.25.1 that is still read, `_tree_file`): parallel
planners freeze their cards side by side, and no card's freeze reads or replaces another's
(#438, #445). An acceptance test is one card's; the support and runner files are shared, and a
freeze re-stamps them in each other card's freeze still amendable (`_restamp_beside`).

Binding three ways: `pre-tool` refuses a write to a path any card's freeze holds (`refusal`, a
small Tier B read per card frozen here, hashing only a section file that is itself being
written); the Stop gate's verdict over a moved freeze is not a pass (`moved`); and only the
founder's `+refreeze`, said to the chat holding it, lifts or replaces a card's freeze — until the
card is done or withdrawn, which ends it (`ended`, `applying`). The word lifts only the cards
holding what is written, and is spent once. One window before that: while every product file
changed since the freeze is only other open cards' (`amendable`), the planner amends the card's
tests after a review and freezes them again without the word, still only over failing tests
(#435, #444, card 0062).

What the word guards is a test weakened, not a test added (card 0062, decision 0158): an Edit,
MultiEdit or Write to a frozen Python test that keeps every frozen statement as it was frozen and
only adds tests, helpers and imports under new names (`weakening`, read against the frozen blob)
goes through without it, lifts nothing and spends nothing, and is not read as moved at the Stop
nor put back by `--restore`. Any other write is refused as before, naming in one line what it
would weaken. A shell line, a file that is not Python and a new runner file still take the word.
After review (card 0068): an added `from X import` takes only the standard library or product
code, a decorator only marks or a patch, both texts are read as bytes in UTF-8, and only another
card's own Write or Edit (`note_written`) leaves a window open. Card 0070: no fixture is added to
a frozen file, and nothing added runs at collection (`_runs_refused`): a new class holds only defs
and a docstring, a default or annotation is inert, a plain import is judged as a `from` one is.
What the trunk carried in since the freeze is the trunk's, not an edit (`_reconciled`). Only
pytest and go tests are run here; other runners' tests are frozen by hash and answered for by the
repository's own `make ci` (decision 0121).
"""

from __future__ import annotations

import ast
import configparser
import hashlib
import importlib.util
import io
import itertools
import json
import os
import posixpath
import re
import subprocess
import sys
import sysconfig
import tempfile
import time
import tokenize
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterator

try:
    import tomllib
except ImportError:  # Python 3.9 and 3.10 have no TOML reader: `section_hash` hashes the file whole.
    tomllib = None  # type: ignore[assignment]

from . import config, hostos, plan, projectfiles, store, testcount, witness
from .gitctx import GitContext, changed_files, quiet_env, trunk

DIRNAME = "freezes"

# Directories whose files are the tests' own: helpers, fixtures, snapshots, data. Never product code
# (`_test_side`). A file in one is frozen only where a frozen test reaches it (`reached`): imports
# or names it, owns it by convention (a snapshot, a golden file, Go's testdata), lists its
# directory, or loads it by a name it spells out (`FIX / name`); never by being here (#455).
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


def _tag(ctx: GitContext) -> str:
    """This worktree's part of a freeze file's name: its path, hashed."""
    return hashlib.sha1(hostos.realpath(ctx.worktree_root).encode("utf-8")).hexdigest()[:12]


def file_name(tag: str, card: str) -> str:
    """The name under `freezes/` of the freeze of `card` in the tree `tag` names. One file per
    tree AND card, each written only by its own card's freeze: one per tree let a second card's
    freeze replace the first's, whose tests were then held by nothing (#438, #445)."""
    return f"{tag}-{re.sub(r'[^0-9A-Za-z_.]', '_', card)}.json"


def record_path(ctx: GitContext, card: str) -> Path:
    """Where this worktree's freeze of `card` is kept, in Tier B. The only place a card's freeze
    file is named: a test sweeps the plugin for any other."""
    return store.tier_b(ctx, DIRNAME, file_name(_tag(ctx), card))


def kept_files(ctx: GitContext) -> list[Path]:
    """Every freeze file of this clone, of every tree and card, lifted or not, a tree's one file
    of the code before 2.25.1 too (`_tree_file`): for `ended` and the repairs, which read them
    all."""
    folder = store.tier_b(ctx, DIRNAME)
    return sorted(folder.glob("*.json")) if hostos.is_dir(folder) else []


def _tree_file(ctx: GitContext) -> Path:
    """`freezes/<tree>.json`: where the code before 2.25.1 kept a tree's one freeze. Repair 0067
    moves it to its card's file, but a session still on that code freezes into it afterwards. So
    it is read as the freeze of the card it names (`_newest`) until this code writes or ends that
    card's freeze (`_write`, `_drop`), which removes it."""
    return store.tier_b(ctx, DIRNAME, f"{_tag(ctx)}.json")


def _newest(ctx: GitContext, card: str) -> dict[str, Any] | None:
    """This tree's freeze record of `card`, standing or lifted, or None: the card's own file, or
    the tree's old one where it names `card` and was written later."""
    record = _kept(ctx, record_path(ctx, card))
    old = _kept(ctx, _tree_file(ctx))
    if old is not None and str(old["card"]) == card and _when(old) > _when(record):
        return old
    return record


def _when(record: dict[str, Any] | None) -> float:
    """When a freeze record was made or lifted; -1 for none."""
    if record is None:
        return -1.0
    try:
        return float(record.get("lifted") or record.get("at") or 0)
    except (TypeError, ValueError):
        return 0.0


def _write(ctx: GitContext, record: dict[str, Any]) -> None:
    """Write `record` as its card's freeze in this tree; the old file naming that card goes."""
    card = str(record["card"])
    store.write_json(record_path(ctx, card), record)
    _drop_the_tree_file(ctx, card)


def _drop(ctx: GitContext, card: str) -> None:
    """End this tree's freeze of `card`, in whichever file holds it."""
    hostos.unlink(record_path(ctx, card))
    _drop_the_tree_file(ctx, card)


def _drop_the_tree_file(ctx: GitContext, card: str) -> None:
    old = _kept(ctx, _tree_file(ctx))
    if old is not None and str(old["card"]) == card:
        hostos.unlink(_tree_file(ctx))


def _lock(ctx: GitContext):
    """Held over every write of this tree's freeze files that is not a card's own fresh record:
    a lift, a re-stamp, and a freeze with the re-stamps of the cards beside it."""
    return store.file_lock(store.tier_b(ctx, DIRNAME, f"{_tag(ctx)}.lock"))


def _tree_id(ctx: GitContext) -> str:
    """This checkout's own `.git`, by inode: a tree removed and made again at the same path is a
    new tree, and inherits no freeze from the one before it."""
    try:
        return str(os.stat(ctx.worktree_root / ".git").st_ino)
    except OSError:
        return ""


def live(ctx: GitContext, card: str) -> dict[str, Any] | None:
    """The freeze of `card` standing in this tree, or None. One small read."""
    record = _newest(ctx, card)
    return None if record is None or record.get("lifted") else record


def records(ctx: GitContext) -> list[dict[str, Any]]:
    """Every freeze standing in this tree, one per card, by card. A small read each: this is on
    the write path."""
    folder = store.tier_b(ctx, DIRNAME)
    found = (_kept(ctx, path) for path in (sorted(folder.glob(f"{_tag(ctx)}-*.json"))
                                           if hostos.is_dir(folder) else []))
    by_card = {str(record["card"]): record for record in found if record is not None}
    old = _kept(ctx, _tree_file(ctx))
    if old is not None and _when(old) > _when(by_card.get(str(old["card"]))):
        by_card[str(old["card"])] = old
    return [record for record in by_card.values() if not record.get("lifted")]


def _kept(ctx: GitContext, path: Path) -> dict[str, Any] | None:
    """The record at `path` where it is this tree's, standing or lifted on the founder's word."""
    record = store.read_json(path, default=None)
    if not isinstance(record, dict) or record.get("tree") != _tree_id(ctx) \
            or not record.get("card"):
        return None
    return record


def _lift(ctx: GitContext, record: dict[str, Any]) -> None:
    """Lift the freeze of `record`'s card on the founder's `+refreeze`; the caller spends the
    word. What is kept says the word was given for this card, so that the freeze after it takes
    the amended tests (YooKassa audit #9: lifted by hand, the next freeze refused them as passing,
    and nothing was frozen)."""
    with _lock(ctx):
        _write(ctx, {"card": record.get("card"), "tree": record.get("tree"),
                     "worktree": record.get("worktree"), "lifted": time.time()})


def _lifted_for(ctx: GitContext, card: str) -> bool:
    """Whether this tree's freeze of `card` was lifted on the founder's word, and not yet made
    again."""
    record = _newest(ctx, card)
    return record is not None and bool(record.get("lifted"))


def _rewritten(ctx: GitContext, record: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    """`record` with `fields`, written back under the tree's lock, unless its card's file was
    frozen again or lifted meanwhile: then the file stands as it is. A re-stamp only, never a
    freeze: a card's own freeze writes its whole record."""
    with _lock(ctx):
        now = _newest(ctx, str(record["card"]))
        if now is None or now.get("lifted") or now.get("at") != record.get("at"):
            return record
        fresh = {**now, **fields}
        _write(ctx, fresh)
    return fresh


# Where a tree was told once that it writes a risky path with no tests frozen (#428).
ADVISED_DIR = "risky-writes"


def unplanned_risk(ctx: GitContext, writing: list[str]) -> str:
    """What a write of `writing` (this tree's paths) to a risky place, as `mergecheck.risky_places`
    names one, is told where no freeze stands in the tree and the tree was not told before; ""
    otherwise. Advisory: the founder's defaults put `bestpractice:planner` first there, and
    nothing refuses a session that writes the code itself (#428)."""
    from . import mergecheck

    places = mergecheck.risky_places(dict.fromkeys(writing, 0), ctx)
    if not places or _advised(ctx) or records(ctx):
        return ""
    kind, paths = next(iter(places.items()))
    return (f"{paths[0]} is a risky path ({kind}), and no acceptance tests are frozen in this "
            "tree. On a risky path the founder's defaults put `bestpractice:planner` before the "
            "code: the spec from their words, the criteria and failing acceptance tests, frozen "
            "with `claude-bp freeze <card>`. Said once for this tree; nothing is refused, and the "
            "merge still asks an `independent-reviewer` of this diff.")


def _advised_path(ctx: GitContext) -> Path:
    return store.tier_b(ctx, ADVISED_DIR, f"{_tag(ctx)}.json")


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
    """Whether `rel` lies in a test directory. Asked by `_test_side` and `_support` only: a frozen
    set built from it directly is the directory sweep of #455 (a test pins the callers)."""
    return any(part in TEST_DIRS for part in PurePosixPath(rel).parts[:-1])


def _support(ctx: GitContext, rel: str, tests_too: bool = False) -> bool:
    """Whether `rel` is what a test leans on without being one: a helper, fixture or snapshot in a
    test directory. What `reached` may freeze and follow. `tests_too`: a test file there counts
    too, as one a frozen test imports does."""
    return _in_test_dir(rel) and (tests_too or not _a_test_file(ctx, rel)) and not _byproduct(rel)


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
    present = [rel for rel in rels if hostos.is_file(ctx.worktree_root / rel)]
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


def refusal(ctx: GitContext, writing: list[str], tool_name: str, tool_input: dict,
            session_id: str = "", transcript_path: str = "") -> tuple[str, str]:
    """(why this call may not write `writing` (paths relative to this tree), "" when it may;
    what to tell the session of the freezes it lifted on the founder's word, "" for none).

    A write is refused where any card's freeze holding a path of it refuses it. Reads this tree's
    small freeze files. Hashes nothing but a section file that is itself among `writing`. The
    word is read as every gate reads it (`_awaited_word`), the chat's transcript included."""
    held = _held_against(ctx, writing, tool_name, tool_input) if writing else []
    # A write that only adds to a frozen Python test passes every card holding it: no lift, no
    # word spent, the record as it was (card 0062).
    held, why = _not_additions(ctx, held, tool_name, tool_input)
    if not held:
        return "", ""
    # The founder's `+refreeze` opens the tests: the first write to them lifts the freeze of
    # every card holding them, and no other, and spends the word. Refused, then denied
    # `claude-bp freeze --lift` by Claude Code's own classifier, a session had no way to put the
    # amended tests in (YooKassa audit #9).
    words = []
    for record, rel in held:
        # One at a time: a freeze with no word refuses the write, and the rest need no wait.
        word = _awaited_word(ctx, record, session_id, transcript_path)
        if not word:
            return _refused([record for record, _ in held], rel, why), ""
        words.append(word)
    for record, _ in held:
        _lift(ctx, record)
    for word in dict.fromkeys(words):
        config.spend_word(ctx, config.APPROVE_REFREEZE, word)
    cards = ", ".join(str(record.get("card")) for record, _ in held)
    return "", (f"claude-bestpractice: the founder's `+refreeze` lifted the freeze of card {cards}, "
                f"which held {held[0][1]}; any other card's freeze in this tree stands. Once the "
                "tests are amended, `claude-bp freeze <card> <tests>` freezes them again.")


def _held_against(ctx: GitContext, writing: list[str], tool_name: str,
                  tool_input: dict) -> list[tuple[dict[str, Any], str]]:
    """(record, the path of `writing` it holds) of each card's freeze standing here that this
    write reaches and whose tests are no longer amendable."""
    hits = []
    for record in records(ctx):
        hit = _touched(record, writing) or _section_moved(ctx, record, writing, tool_name,
                                                          tool_input)
        if hit:
            hits.append((record, hit))
    # Asked only on a hit, so the write path stays small: the planner amending its own tests
    # before any code is the review loop working, not rigging (#435).
    now: dict[str, dict[str, str]] = {}
    return [(record, hit) for record, hit in hits if not amendable(ctx, record, now)]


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


def _refused(holders: list[dict[str, Any]], rel: str, why: str = "") -> str:
    cards = ", ".join(str(record.get("card")) for record in holders)
    return (
        f"claude-bestpractice: {rel} is frozen for card {cards} in this tree: the "
        "acceptance tests, the conftests pytest loads for them, the helpers, fixtures, snapshots "
        "and data they import, name or own by convention (`claude-bp freeze` lists each), and the "
        "runners' configuration, frozen before the code so that the code is "
        "what makes them pass. Product code is not frozen: write that instead.\n"
        + (f"  This write is more than an addition: it {why}.\n" if why else "")
        + "  A test that seems wrong is not yours to fix. Say which criterion it contradicts, and "
        "stop on it. New tests are yours to add: in new files, or by an Edit, MultiEdit or Write "
        "that only adds tests, helpers and imports under new names to a frozen Python test, which "
        "goes through without the word.\n"
        "  Product code of this card's, or of no open card's, has changed since the freeze, so the "
        "tests are no longer the planner's to amend. "
        "It ends with the card, done or withdrawn. Before that only the founder lifts it, with "
        f"`+refreeze` {_HOW_THE_WORD_IS_TAKEN}: the next write to the tests then goes "
        "through and lifts the freeze of each card holding them, and no other, and "
        "`claude-bp freeze <card> <tests>` freezes the amended tests again, passing or not. A "
        "frozen file changed by another route: "
        "`claude-bp freeze --restore`."
    )


# ---------------------------------------------------------------------------------------------
# What only adds to a frozen Python test (card 0062, decision 0158): read against the text as it
# was frozen, never the file as it is now, so a weakening split over two writes is still seen.

_SHELL_WRITE = ("a shell command: only an Edit, MultiEdit or Write that adds to a Python test "
                "passes without the word")
_NOT_PYTHON = "not Python: only additions to Python tests pass without the word"
_NO_PARSE = "does not parse: only additions to Python tests pass without the word"
_UNREAD = "cannot be read against the text frozen"
# What unittest or pytest calls by its name alone: added, it runs around or instead of the tests.
_CALLED_BY_NAME = re.compile(r"(?:setUp|tearDown|setUpClass|tearDownClass|setUpModule|"
                             r"tearDownModule|load_tests|setup|teardown|setup_\w*|teardown_\w*|"
                             r"pytest_\w*|__\w*__)")
_STATEMENTS = {"Assign": "an assignment", "AugAssign": "an assignment",
               "AnnAssign": "an assignment", "Expr": "an expression", "If": "an if",
               "Try": "a try", "TryStar": "a try", "For": "a loop", "AsyncFor": "a loop",
               "While": "a loop", "With": "a with", "AsyncWith": "a with", "Delete": "a del",
               "ImportFrom": "an import", "Import": "an import", "Global": "a global",
               "Nonlocal": "a nonlocal", "Match": "a match"}
_DEFINED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
# The fields a node spells an identifier in: a name read or bound, a parameter, an attribute, the
# name of a function or class, an import's bound name, an exception's.
_SPELLING = ("id", "arg", "attr", "name", "asname")
# What an added `from X import name` never takes names from, the standard library's `unittest`
# included: what defines tests, fixtures and hooks (card 0068).
_RUNNER_MODULES = frozenset({"pytest", "_pytest", "unittest", "pluggy"})
_PATCHES = frozenset({"unittest.mock.patch", "mock.patch", "patch"})
# The names a decorator is read by, and what an addition may bind each of them to.
_DECORATOR_ROOTS = {"pytest": {"pytest"}, "unittest": {"unittest"},
                    "mock": {"unittest.mock", "mock"}, "patch": _PATCHES - {"patch"}}
_UTF8 = ("utf-8", "utf-8-sig")
Importable = Callable[[ast.ImportFrom], bool]


def _not_additions(ctx: GitContext, held: list[tuple[dict[str, Any], str]], tool_name: str,
                   tool_input: dict) -> tuple[list[tuple[dict[str, Any], str]], str]:
    """(`held` but the holders this write only adds to, why the first left is more than that)."""
    kept, why = [], ""
    for record, rel in held:
        weakens = _weakens(ctx, record, rel, tool_name, tool_input)
        if weakens:
            kept.append((record, rel))
            why = why or weakens
    return kept, why


def _weakens(ctx: GitContext, record: dict[str, Any], rel: str, tool_name: str,
             tool_input: dict) -> str:
    """Why this write to `rel` is more than an addition to the test `record` froze; "" where
    it only adds. Reads the frozen blob only for a path being written that a freeze holds."""
    if tool_name not in ("Write", "Edit", "MultiEdit"):
        return _SHELL_WRITE
    sha = (record.get("paths") or {}).get(rel)
    if not rel.endswith(".py") or not sha:
        return _NOT_PYTHON
    after = after_the_call(ctx.worktree_root / rel, tool_name, tool_input)
    frozen = _frozen_text(ctx, str(sha))
    if after is None or frozen is None:
        return _UNREAD
    return weakening(frozen, after, frozen_by_name(rel), _importable_in(ctx, rel))


def _only_grew(ctx: GitContext, rel: str, sha: str) -> bool:
    """Whether the Python test `rel`, frozen as `sha`, has since only been added to."""
    if not rel.endswith(".py"):
        return False
    text, frozen = _read(ctx.worktree_root / rel), _frozen_text(ctx, sha)
    return text is not None and frozen is not None \
        and not weakening(frozen, text, frozen_by_name(rel), _importable_in(ctx, rel))


def _frozen_text(ctx: GitContext, sha: str) -> str | None:
    code, text = _git(ctx, ["cat-file", "blob", sha])
    return text if code == 0 else None


def weakening(frozen_text: str | bytes, text: str | bytes, runner: bool,
              importable: Importable | None = None) -> str:
    """What `text` does to the Python test frozen as `frozen_text` that more than adds to it, in
    one line; "" where it only adds. `runner`: a runner's file (`frozen_by_name`, a conftest).
    `importable`: whether an added `from X import name` may take its names from X (`_importable_in`);
    without it, only from the standard library.

    Both are read as the bytes Python reads, by the coding they declare: only UTF-8, and no byte
    order mark added or taken off (a `utf-7` line makes a comment run while the str AST stays).
    Every frozen statement stays, in order, its AST unchanged (a class: same header, its body
    judged the same way); what is new is a def, class or import at module level, or a `test*`
    method in a frozen class, binding no name the frozen text spells, none the runner calls by
    its name, under no decorator but `pytest.mark.*` and `patch` on a test, none at all in a
    runner file, and running nothing at collection (`_runs_refused`). Comments and formatting are
    not in the AST."""
    sources = [_bytes(frozen_text), _bytes(text)]
    if None in sources:
        return _UNREAD
    why = _coding_refused(*sources)  # type: ignore[arg-type]
    if why:
        return why
    frozen, grown = _parsed(sources[0]), _parsed(sources[1])  # type: ignore[arg-type]
    if not isinstance(frozen, ast.Module) or not isinstance(grown, ast.Module):
        return _NO_PARSE
    added: list[tuple[str, ast.stmt]] = []
    # Scope by scope, the module first, then each frozen class kept: a queue, not a recursion.
    scopes = [(frozen.body, grown.body, "")]
    while scopes:
        why = _scope_kept(*scopes.pop(0), added, scopes)
        if why:
            return why
    return _shadow_refused(frozen, added) or _additions_refused(
        added, _identifiers(frozen), runner, importable or _importable_in(None, ""))


def _additions_refused(added: list[tuple[str, ast.stmt]], spelled: set[str], runner: bool,
                       importable: Importable) -> str:
    """The first addition refused for itself, "" where none is."""
    return next((said for said in (_addition_refused(scope, node, spelled, runner, importable)
                                   for scope, node in added) if said), "")


# Bases a frozen class may have and still take an added `test*` method: they bring no test names.
_TEST_BASES = {"TestCase", "IsolatedAsyncioTestCase", "object", "unittest.TestCase",
               "unittest.IsolatedAsyncioTestCase"}


def _shadow_refused(frozen: ast.Module, added: list[tuple[str, ast.stmt]]) -> str:
    """An addition whose name may be one the frozen file has from another file, which no
    identifier of it spells: beside a star import at module level, or in a frozen class with a
    base from elsewhere (an inherited `test_roundtrip` replaced by `pass`; card 0084)."""
    star = any(isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names)
               for node in frozen.body)
    local = {node.name: node for node in frozen.body if isinstance(node, ast.ClassDef)}
    for scope, node in added:
        if not scope and star:
            return (f"adds {getattr(node, 'name', 'a statement')} beside a star import, whose "
                    "names it may replace")
        outside = _outside_base(scope.split(".")[0], local) if scope else ""
        if outside:
            return (f"adds {_qualified(scope, getattr(node, 'name', ''))} to a class that "
                    f"inherits from {outside}, whose tests it may replace")
    return ""


def _outside_base(name: str, local: dict[str, ast.ClassDef]) -> str:
    """The first base of frozen class `name`, followed through the file's own classes, that is
    neither a plain test case nor a class of this file; "" for none."""
    seen, pending = set(), [name]
    while pending:
        cls = local.get(pending.pop())
        if cls is None or cls.name in seen:
            continue
        seen.add(cls.name)
        for base in cls.bases:
            spelled = ast.unparse(base)
            if spelled in local:
                pending.append(spelled)
            elif spelled not in _TEST_BASES:
                return spelled
    return ""


def _bytes(text: str | bytes) -> bytes | None:
    """The bytes `text` stands for: a file or blob read with `surrogateescape` goes back exact."""
    try:
        return text if isinstance(text, bytes) else text.encode("utf-8", "surrogateescape")
    except UnicodeEncodeError:
        return None


def _coding_refused(frozen: bytes, source: bytes) -> str:
    """A coding Python reads `source` by other than UTF-8, or a byte order mark added or taken
    off since `frozen`: what runs is then not the text the AST was read from (card 0068)."""
    codings = []
    for text in (frozen, source):
        try:
            codings.append(tokenize.detect_encoding(io.BytesIO(text).readline)[0])
        except SyntaxError:
            codings.append("")
    if codings[1] not in _UTF8:
        return (f"declares the coding {codings[1] or 'Python cannot read'}: only UTF-8 is read "
                "as it was frozen")
    if (codings[0] == "utf-8-sig") != (codings[1] == "utf-8-sig"):
        return "adds or takes off a byte order mark"
    return ""


def _scope_kept(frozen: list[ast.stmt], body: list[ast.stmt], scope: str,
                added: list[tuple[str, ast.stmt]], scopes: list[Any]) -> str:
    """Why `body` does not keep the statements of `frozen` in order, "" where it does; what it
    adds is put on `added` with the frozen class it is in (`scope`, "" for the module), and
    each frozen class it keeps on `scopes`, to be judged the same way."""
    at = 0
    for node in body:
        if at < len(frozen) and _same_header(frozen[at], node):
            if isinstance(node, ast.ClassDef):
                scopes.append((getattr(frozen[at], "body", []), node.body,
                               _qualified(scope, node.name)))
            at += 1
        else:
            added.append((scope, node))
    return "" if at == len(frozen) else _missing(frozen[at], body, scope)


def _same_header(frozen: ast.stmt, node: ast.stmt) -> bool:
    """A frozen class against a class of its name and header; anything else by its whole AST."""
    if isinstance(frozen, ast.ClassDef) and isinstance(node, ast.ClassDef):
        return frozen.name == node.name and _header(frozen) == _header(node)
    return not isinstance(node, ast.ClassDef) and ast.dump(frozen) == ast.dump(node)


def _header(node: ast.ClassDef) -> tuple[list[str], list[str], list[str]]:
    return ([ast.dump(base) for base in node.bases], [ast.dump(k) for k in node.keywords],
            [ast.dump(d) for d in node.decorator_list])


def _missing(frozen: ast.stmt, body: list[ast.stmt], scope: str) -> str:
    """The line for the frozen statement `body` lost or changed."""
    name = getattr(frozen, "name", None) if isinstance(frozen, _DEFINED) else None
    if name is None:
        return f"changes or moves a statement {_where(scope)}"
    there = any(isinstance(node, _DEFINED) and node.name == name for node in body)
    return f"{'changes' if there else 'removes'} {_qualified(scope, name)}"


def _qualified(scope: str, name: str) -> str:
    return f"{scope}.{name}" if scope else name


def _where(scope: str) -> str:
    return f"in class {scope}" if scope else "at module level"


def _identifiers(tree: ast.AST) -> set[str]:
    """Every identifier `tree` spells: read or bound, a parameter, an attribute, a definition, an
    import's bound name. A builtin the tests read is among them."""
    names: set[str] = set()
    for node in ast.walk(tree):
        names.update(value.split(".")[0] for value in (getattr(node, field, None)
                                                       for field in _SPELLING)
                     if isinstance(value, str))
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
    return names


def _addition_refused(scope: str, node: ast.stmt, spelled: set[str], runner: bool,
                      importable: Importable) -> str:
    """Why the statement added in `scope` may bend a frozen test, "" where it cannot; an added
    `from X import` asked of `importable`."""
    why = _kind_refused(scope, node)
    if why:
        return why
    return _name_refused(scope, _binds(node), spelled) or _import_refused(node, importable) \
        or _runs_refused(_qualified(scope, getattr(node, "name", "")), node, runner)


def _name_refused(scope: str, binds: list[tuple[str, str]], spelled: set[str]) -> str:
    """A name bound that the frozen text spells, that the runner calls by itself, or that a
    decorator is read by (`pytest`, `mock`, `patch`, `unittest`) bound to anything else."""
    clash = next((name for name, _ in binds if name in spelled), "")
    if clash:
        return f"redefines {clash}"
    called = next((name for name, _ in binds if _CALLED_BY_NAME.fullmatch(name)), "")
    if called:
        return f"adds {_qualified(scope, called)}, which the runner calls by its name"
    return next((f"binds {name} to {what or 'a definition'}" for name, what in binds
                 if name in _DECORATOR_ROOTS and what not in _DECORATOR_ROOTS[name]), "")


def _binds(node: ast.stmt) -> list[tuple[str, str]]:
    """(each name the statement binds, the module or name it binds it to; "" for a definition)."""
    if isinstance(node, ast.Import):
        return [(alias.asname or alias.name.split(".")[0],
                 alias.name if alias.asname else alias.name.split(".")[0]) for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        return [(alias.asname or alias.name, f"{'.' * node.level}{node.module or ''}.{alias.name}")
                for alias in node.names]
    return [(getattr(node, "name", ""), "")]


def _import_refused(node: ast.stmt, importable: Importable) -> str:
    """An added `from X import names` whose X is not the standard library or this tree's product
    code: a test-side module's names may be fixtures, hooks or `setup_module` (card 0068). A plain
    `import X` the same way, its module run at collection (card 0070); the runner's own module
    (`import pytest`) binds a module, never a name the runner collects."""
    if isinstance(node, ast.Import):
        odd = [alias.name for alias in node.names
               if alias.name.split(".")[0] not in _RUNNER_MODULES
               and not importable(ast.ImportFrom(module=alias.name, names=[], level=0))]
        return (f"adds import {', '.join(odd)}: modules are imported only from the standard "
                "library and this tree's product code") if odd else ""
    if not isinstance(node, ast.ImportFrom) or importable(node):
        return ""
    names = ", ".join(alias.name for alias in node.names)
    return (f"adds from {'.' * node.level}{node.module or ''} import {names}: names are taken "
            "only from the standard library and this tree's product code")


def _importable_in(ctx: GitContext | None, rel: str) -> Importable:
    """Whether an added `from X import …` in the file `rel` takes its names from where no fixture,
    hook or setup can come: never pytest's, pluggy's or unittest's; else every file of this tree
    the import would run is product code (no test, support file or conftest), and with none, X
    is the standard library. Lists the tree once, and only when asked."""
    listing: list[set[str]] = []

    def importable(node: ast.ImportFrom) -> bool:
        if node.level == 0 and (node.module or "").split(".")[0] in _RUNNER_MODULES:
            return False
        if ctx is not None and not listing:
            listing.append(set(_listed(ctx)))
        return _imported_from_product(ctx, rel, node, listing[0] if listing else set())
    return importable


def _imported_from_product(ctx: GitContext | None, rel: str, node: ast.ImportFrom,
                           files: set[str]) -> bool:
    found = _imported_files(rel, node, files)
    if found:
        return all(not testcount.a_test_path(name, ctx, support=True)
                   and PurePosixPath(name).name != "conftest.py" for name in found)
    return node.level == 0 and _standard_library(node.module or "")


def _imported_files(rel: str, node: ast.ImportFrom, files: set[str]) -> set[str]:
    """The files of `files` the import `node` in `rel` may run, a relative one from its directory,
    an absolute one under whichever directory of the tree holds its module (as a test's
    `sys.path` may)."""
    if node.level:
        return _relative_import(_dir_of(rel), node, files)
    module = node.module or ""
    found: set[str] = set()
    for name in [module, *(f"{module}.{alias.name}" for alias in node.names)]:
        path = name.replace(".", "/")
        bases = {hit[:-len(end)].rstrip("/") for end in (f"{path}.py", f"{path}/__init__.py")
                 for hit in files if hit == end or hit.endswith("/" + end)}
        found |= _module_files(name, sorted(bases), files)
    return found


def _standard_library(module: str) -> bool:
    """Whether `module` is the standard library's: `sys.stdlib_module_names`, else (below 3.10)
    a module Python finds built in or under its own library outside `site-packages`."""
    top = module.split(".")[0]
    names = getattr(sys, "stdlib_module_names", None)
    if names is not None:
        return top in names
    try:
        origin = str(getattr(importlib.util.find_spec(top), "origin", "") or "")
    except (ImportError, ValueError):
        return False
    return origin in ("built-in", "frozen") or (
        origin.startswith(sysconfig.get_paths()["stdlib"]) and "site-packages" not in origin)


def _kind_refused(scope: str, node: ast.stmt) -> str:
    """A module takes a def, class or import (no `*`); a frozen class a `test*` method."""
    kind = _STATEMENTS.get(type(node).__name__, f"a {type(node).__name__.lower()} statement")
    if not scope:
        star = isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names)
        kind = "a star import" if star else kind
        plain = isinstance(node, (*_DEFINED, ast.Import, ast.ImportFrom)) and not star
        return "" if plain else f"adds {kind} at module level"
    if isinstance(node, _FUNCTIONS) and node.name.startswith("test"):
        return ""
    if isinstance(node, _DEFINED):
        return f"adds {scope}.{node.name}, not a test method, in a frozen class"
    return f"adds {kind} {_where(scope)}"


def _runs_refused(qualified: str, node: ast.stmt, runner: bool) -> str:
    """What the definition `node` added runs while pytest collects it, or a fixture it adds: its
    decorators, defaults and annotations, a new class's bases and body, each of its methods judged
    the same way (card 0070)."""
    methods = node.body if isinstance(node, ast.ClassDef) else []
    judged = [(qualified, node), *((f"{qualified}.{item.name}", item) for item in methods
                                   if isinstance(item, _FUNCTIONS))]
    for name, item in judged:
        why = _definition_refused(name, item, runner) or _signature_refused(name, item) \
            or (_class_refused(name, item) if isinstance(item, ast.ClassDef) else "")
        if why:
            return why
    return ""


def _signature_refused(qualified: str, node: ast.stmt) -> str:
    """A default or annotation of the function `node` that is not inert (`_inert`): Python runs
    it when the def runs, at import, so at collection."""
    if not isinstance(node, _FUNCTIONS):
        return ""
    arguments = node.args
    every = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs,
             *(argument for argument in (arguments.vararg, arguments.kwarg) if argument)]
    values = [*arguments.defaults, *(value for value in arguments.kw_defaults if value),
              *(argument.annotation for argument in every if argument.annotation),
              *([node.returns] if node.returns else [])]
    odd = next((value for value in values if not _inert(value)), None)
    return "" if odd is None else (
        f"adds {qualified} with {ast.unparse(odd)[:120]} for a default or annotation, which runs "
        "at collection: only constants, names, attributes, and subscripts or tuples of those")


def _class_refused(qualified: str, node: ast.ClassDef) -> str:
    """A new class's base that is not inert, any class keyword, a dunder method, or a statement in
    its body other than a def or its docstring: the body runs at import, so at collection, and a
    metaclass's `__new__`, a base's `__init_subclass__` or `__class_getitem__` runs the code the
    addition wrote while every expression around it is inert (card 0073)."""
    hook = _class_hook_refused(qualified, node)
    if hook:
        return hook
    odd = next((value for value in node.bases if not _inert(value)), None)
    if odd is not None:
        return (f"adds {qualified} on {ast.unparse(odd)[:120]}, which runs at collection: a base "
                "or keyword is only constants, names, attributes, and subscripts or tuples of those")
    body = node.body[1:] if _a_docstring(node.body[0]) else node.body
    stray = next((item for item in body if not isinstance(item, _FUNCTIONS)), None)
    if stray is None:
        return ""
    kind = _STATEMENTS.get(type(stray).__name__, f"a {type(stray).__name__.lower()} statement")
    return f"adds {qualified} holding {kind}: a new class holds only defs and a docstring"


def _class_hook_refused(qualified: str, node: ast.ClassDef) -> str:
    """A class keyword (a metaclass) or a dunder method: what Python calls by itself as the class
    is made or used, at collection."""
    if node.keywords:
        return (f"adds {qualified} with {node.keywords[0].arg or '**'}=: a new class takes no "
                "keyword, since a metaclass runs at collection")
    dunder = next((item.name for item in node.body if isinstance(item, _FUNCTIONS)
                   and item.name.startswith("__") and item.name.endswith("__")), "")
    if dunder:
        return (f"adds {qualified}.{dunder}, which Python calls by itself at collection: a new "
                "class defines no dunder method")
    return ""


def _a_docstring(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
        and isinstance(node.value.value, str)


def _inert(node: ast.expr) -> bool:
    """A literal, a name, an attribute of an inert value, or a subscript or tuple of inert ones:
    what is read, never called. Its nesting is the parser's, which brackets bound."""
    pending = [node]
    while pending:
        item = pending.pop()
        if isinstance(item, ast.Attribute):
            pending.append(item.value)
        elif isinstance(item, ast.Subscript):
            pending += [item.value, item.slice]
        elif isinstance(item, ast.Tuple):
            pending += item.elts
        elif not isinstance(item, (ast.Name, ast.Constant)) and not _a_literal(item):
            return False
    return True


def _definition_refused(qualified: str, node: ast.stmt, runner: bool) -> str:
    """A `pytest.fixture` in any form (card 0070: one named as a fixture the frozen tests reach by
    a string or through another fixture takes its place); a decorator other than `pytest.mark.*`
    or `patch(...)` on a `test*` function; any decorator in a runner file."""
    decorators = getattr(node, "decorator_list", [])
    fixture = next((decorator for decorator in decorators if _decorator_name(decorator)
                    == "pytest.fixture"), None)
    if fixture is not None:
        return (f"adds {qualified} under @{ast.unparse(fixture)[:120]}, which adds a fixture: "
                "new fixtures go in a new file")
    odd = next((decorator for decorator in decorators if not _known_decorator(decorator, node)),
               None)
    if odd is not None:
        return (f"adds {qualified} under @{ast.unparse(odd)[:120]}: an addition takes only "
                "pytest.mark and patch on a test")
    if runner and decorators:
        return f"adds {qualified} under a decorator in a runner file"
    return ""


def _known_decorator(decorator: ast.expr, node: ast.stmt) -> bool:
    name = _decorator_name(decorator)
    if name.startswith("pytest.mark."):
        return True
    return name in _PATCHES and isinstance(decorator, ast.Call) and _a_test_function(node)


def _decorator_name(decorator: ast.expr) -> str:
    """`a.b` for `@a.b` and `@a.b(...)`."""
    return _dotted_name(decorator.func if isinstance(decorator, ast.Call) else decorator)


def _a_test_function(node: ast.stmt) -> bool:
    return isinstance(node, _FUNCTIONS) and node.name.startswith("test")


def _dotted_name(node: ast.expr) -> str:
    """`a.b.c` for a chain of attributes on a name, "" for anything else."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else ""


def _a_literal(node: ast.expr) -> bool:
    """Whether `node` is a literal. Its nesting is the parser's, which brackets bound."""
    try:
        ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError):
        return False
    return True


# ---------------------------------------------------------------------------------------------
# The evidence path: the Stop gate and `claude-bp verify`.


def moved(ctx: GitContext) -> list[str]:
    """Every path a card's freeze in this tree holds whose bytes or runner section no longer
    match, and every runner file added since. Empty where nothing is frozen here, or the cards
    are finished."""
    return sorted({rel for record in applying(ctx) for rel in _reconciled(ctx, record)[1]})


def applying(ctx: GitContext) -> list[dict[str, Any]]:
    """`records`, those whose card is still open: next, doing or paused. A freeze whose card is
    done, withdrawn or gone guards nothing, and is lifted here. Reads the ledger, so it is asked
    at the Stop and by the command, never on the write path."""
    standing = []
    for record in records(ctx):
        card = plan.find(ctx, str(record["card"]))
        if card is not None and card.state != plan.DONE:
            standing.append(record)
        else:
            _drop(ctx, str(record["card"]))
    return standing


def ended(ctx: GitContext, card_id: str) -> list[str]:
    """Lift every tree's freeze of `card_id`, which has just gone to done or been withdrawn: the
    work it guarded is finished, and no word of the founder's is owed for that. The trees whose
    freeze went, by the worktree each was made in."""
    lifted: list[str] = []
    for path in kept_files(ctx):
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
    # A Python test that only grew since its stamp has not moved (card 0062): nothing it held
    # was weakened, and `restore` leaves what was added to it.
    paths = record.get("paths") or {}
    left = {rel for rel in found - set(files)
            if not (rel in paths and _only_grew(ctx, rel, paths[rel]))}
    return record, sorted(left | (sections - set(parts)))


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
    return _rewritten(ctx, record, {"paths": paths,
                                    "sections": {**(record.get("sections") or {}), **parts}})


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


def _holds(record: dict[str, Any], rel: str) -> bool:
    """Whether `record` holds `rel`: by hash, by its runner section, or as a runner's file."""
    return rel in (record.get("paths") or {}) or rel in (record.get("sections") or {}) \
        or frozen_by_name(rel)


def not_evidence(ctx: GitContext, paths: list[str]) -> str:
    """Why a run over a moved freeze is not evidence, and the ways back."""
    standing = records(ctx)
    cards = ", ".join(str(record["card"]) for record in standing
                      if any(_holds(record, rel) for rel in paths)) \
        or ", ".join(str(record["card"]) for record in standing)
    return (
        f"the tests frozen for card {cards} have changed since they were frozen: "
        f"{', '.join(paths[:8])}. A run over tests edited to pass is not evidence that the code "
        "works.\n  Put them back with `claude-bp freeze --restore` and make the code pass them; "
        "a runner file or section added or changed is undone by hand. Only the founder's "
        "`+refreeze` changes what is frozen."
    )


# ---------------------------------------------------------------------------------------------
# The command: `claude-bp freeze`.


def show(ctx: GitContext) -> tuple[int, list[str]]:
    """Every card's freeze standing in this tree, each with every file it holds."""
    standing = applying(ctx)
    if not standing:
        return 0, ["nothing is frozen in this tree"]
    lines: list[str] = []
    for record in standing:
        record, shifted = _reconciled(ctx, record)
        lines.append(f"frozen for card {record.get('card')} since "
                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(float(record.get('at') or 0)))}")
        lines += _held_lines(record)
        if shifted:
            lines.append(f"  CHANGED since: {', '.join(shifted)}")
    return 0, lines


def _standing(record: dict[str, Any]) -> str:
    return (f"card {record.get('card')}'s tests are frozen in this tree, and product code has "
            "changed since, so only the founder lifts or replaces this card's freeze: "
            f"`+refreeze` {_HOW_THE_WORD_IS_TAKEN}. Ask them, showing what would change in the "
            "tests and why; then run this again. Another card's freeze needs no word.")


# How the word reaches a freeze, said wherever one refuses: the founder sent `+refreeze` while the
# session worked and was refused as if they had said nothing (#453), so a session told them to send
# it again rather than run the command once more.
_HOW_THE_WORD_IS_TAKEN = (
    "in their own message to this chat, a turn of its own or one sent while you work: either is "
    "read, the second from this chat's transcript as Claude Code names it to this plugin's hook "
    "on your next write or `claude-bp freeze` call. If their last message already says it, run "
    "this once more rather than asking again")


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


def _awaited_word(ctx: GitContext, record: dict[str, Any], session_id: str,
                  transcript_path: str = "") -> str:
    """`_word_for`, read as every gate reads the founder's word (`founder.awaited_word`): one
    sent mid-turn reached no hook, and is read back from the chat's transcript (#453). The
    transcript is the write gate's event's; `claude-bp freeze` has none and reads the record,
    which `pre-tool` caught up before the command ran (`founder.before_a_command`)."""
    from . import founder

    return str(founder.awaited_word(ctx, session_id, transcript_path,
                                    lambda: _word_for(ctx, record)) or "")


def lift(ctx: GitContext, card: str = "", session_id: str = "") -> tuple[int, list[str]]:
    """Take the freeze of `card` in this tree away, on the founder's `+refreeze`, and spend the
    word. With no card named, the one card whose freeze stands; where several stand, none."""
    standing = applying(ctx)
    if not standing:
        return 0, ["nothing is frozen in this tree"]
    cards = [str(record["card"]) for record in standing]
    if not card and len(standing) > 1:
        return 1, [f"cards {', '.join(cards)} each have a freeze in this tree: name the one to "
                   "lift, `claude-bp freeze --lift <card>`"]
    wanted = _card_id(ctx, card) if card else cards[0]
    record = next((record for record in standing if str(record["card"]) == wanted), None)
    if record is None:
        return 1, [f"no freeze of card {card} stands in this tree; cards frozen here: "
                   f"{', '.join(cards)}"]
    word = _awaited_word(ctx, record, session_id)
    if not word:
        return 1, [_standing(record)]
    _lift(ctx, record)
    config.spend_word(ctx, config.APPROVE_REFREEZE, word)
    return 0, [f"lifted the freeze of card {record.get('card')}, on the founder's word; "
               f"`claude-bp freeze {record.get('card')} <tests>` freezes the amended tests again"]


def restore(ctx: GitContext) -> tuple[int, list[str]]:
    """Put each file a card's freeze holds whose bytes moved back as it was frozen, from the blob
    the freeze stored. A file the trunk carried in is the trunk's, and stays. A section or a new
    runner file is not restored: it is named."""
    standing = applying(ctx)
    if not standing:
        return 0, ["nothing is frozen in this tree"]
    back: list[str] = []
    for record in standing:
        record, shifted = _reconciled(ctx, record)
        back += _put_back_moved(ctx, record, shifted, back)
    left = moved(ctx)
    lines = [f"restored {rel}" for rel in back] or ["no frozen file had moved"]
    if left:
        lines.append(f"still changed, to undo by hand: {', '.join(left)}")
    return (1 if left else 0), lines


def _put_back_moved(ctx: GitContext, record: dict[str, Any], shifted: list[str],
                    done: list[str]) -> list[str]:
    """Each file of `record` that moved (`shifted`, as `_reconciled` names it), put back as it
    was frozen, but those in `done`: a file several cards' freezes share is put back once. A
    Python test that only grew has not moved, and keeps what was added to it."""
    paths = record.get("paths") or {}
    return [rel for rel in shifted
            if rel in paths and rel not in done and _put_back(ctx, rel, paths[rel])]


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
    """Freeze `named` (or the tests changed since the baseline that no other card holds) and the
    rest of the frozen set, for `card`, once they fail now — or, with `refactor`, pass on the
    untouched baseline code. Writes this card's file only, and re-stamps the shared files in the
    other cards' freezes still amendable; another card's freeze is never replaced. Replacing this
    card's own once the code has begun spends the founder's `+refreeze`; nothing is written on
    refusal."""
    task, standing, others = _beside(ctx, card)
    if task is None:
        return 1, [f"no open card {card} is on the board. A freeze belongs to the card whose "
                   "tests it holds, and ends with it: `claude-bp-plan list` names them."]
    word, refused = _refused_outright(ctx, standing, session_id)
    if refused:
        return 1, [refused, *_no_spec(task)]
    baseline = _baseline(ctx, session_id)
    acceptance, why = _acceptance(ctx, named, baseline, others)
    if not why and refactor:
        why = _beyond_the_tests(ctx, baseline, acceptance)
    mode = "refactor" if refactor else _mode(ctx, task.id, standing, word, baseline)
    outcome = {} if why else _judge(ctx, acceptance, mode)
    why = why or "\n".join(outcome.get("problems") or [])
    if why:
        return 1, [f"nothing frozen: {why}", *_no_spec(task)]
    record = _record(ctx, task.id, baseline, acceptance, mode, outcome)
    return 0, _made(ctx, record, others, word) + _no_spec(task)


def _beside(ctx: GitContext, card: str) -> tuple[plan.Task | None, dict[str, Any] | None,
                                                 list[dict[str, Any]]]:
    """(the open card `card` names, its own freeze standing here, the other cards' freezes
    standing here); (None, None, []) where no open card is `card`."""
    task = plan.find(ctx, card)
    if task is None or task.state == plan.DONE:
        return None, None, []
    standing = applying(ctx)
    own = next((record for record in standing if str(record["card"]) == task.id), None)
    return task, own, [record for record in standing if record is not own]


def _made(ctx: GitContext, record: dict[str, Any], others: list[dict[str, Any]],
          word: str) -> list[str]:
    """Write the card's own freeze file, re-stamp the cards beside it, spend the word it took:
    what the freeze says."""
    with _lock(ctx):
        _write(ctx, record)
    restamped = _restamp_beside(ctx, record, others)
    if word:
        config.spend_word(ctx, config.APPROVE_REFREEZE, word)
    lines = _frozen_lines(record)
    if restamped:
        lines.append(f"  re-stamped the shared files and sections in the freeze of card "
                     f"{', '.join(restamped)}, whose tests are still amendable")
    return lines


def _no_spec(task: plan.Task) -> list[str]:
    """A line for a card with nothing on it yet but `plan.NO_DETAIL`: the spec goes on the card,
    where the implementer and the reviewer read it, and nowhere else (#447). Advisory."""
    if (task.body or "").strip() not in ("", plan.NO_DETAIL):
        return []
    return [f"  card {task.id} has no spec on it yet: the spec goes on the card, "
            f"`claude-bp-plan update {task.id} --note <spec>`, not in a file of the repository"]


def _restamp_beside(ctx: GitContext, made: dict[str, Any],
                    others: list[dict[str, Any]]) -> list[str]:
    """Re-stamp, in each of `others` whose tests are still amendable, the files and sections it
    shares with the freeze just `made`, as they are now: no product code exists yet, so the
    planner beside it changed them, not an implementer. The cards re-stamped. A card whose code
    has begun keeps its stamps: no write reached them."""
    restamped: list[str] = []
    now: dict[str, dict[str, str]] = {}
    for other in others:
        fields = _shared_now(ctx, other, made) if amendable(ctx, other, now) else {}
        if fields:
            _rewritten(ctx, other, fields)
            restamped.append(str(other["card"]))
    return restamped


def _shared_now(ctx: GitContext, other: dict[str, Any], made: dict[str, Any]) -> dict[str, Any]:
    """`other`'s paths and sections with what it shares with `made` stamped as `made` holds it,
    and a shared file since removed let go; {} where nothing differs. Never another card's
    acceptance test."""
    held = other.get("paths") or {}
    paths = _shared_paths(ctx, set(other.get("acceptance") or []), held, made["paths"])
    sections = {**(other.get("sections") or {}), **made["sections"]}
    same = paths == held and sections == other.get("sections")
    return {} if same else {"paths": paths, "sections": sections}


def _shared_paths(ctx: GitContext, own: set[str], held: dict[str, str],
                  made: dict[str, str]) -> dict[str, str]:
    kept = {rel: sha for rel, sha in held.items()
            if rel in own or rel in made or hostos.is_file(ctx.worktree_root / rel)}
    shared = {rel: sha for rel, sha in made.items()
              if rel not in own and (rel in held or frozen_by_name(rel))}
    return {**kept, **shared}


def _refused_outright(ctx: GitContext, standing: dict[str, Any] | None,
                      session_id: str) -> tuple[str, str]:
    """(the `+refreeze` replacing `standing`, this card's own freeze, spends; why no freeze is
    made here at all before any test runs). Each "" where there is none. Another card's freeze
    is not this one's to replace, and asks nothing of it."""
    if standing is None or amendable(ctx, standing):
        return "", ""
    word = _awaited_word(ctx, standing, session_id)
    return word, ("" if word else _standing(standing))


def _mode(ctx: GitContext, card: str, standing: dict[str, Any] | None, word: str,
          baseline: str) -> str:
    """"amended" where this freeze takes the card's tests passing or not: the founder's
    `+refreeze` was given for this card's freeze, and the code has begun. A test the code already
    passes is then the one the founder asked for, not one that tests nothing (YooKassa audit #9).
    "new" otherwise: they must fail."""
    given = (bool(word) and standing is not None and str(standing.get("card")) == card) \
        or _lifted_for(ctx, card)
    return "amended" if given and _product_now(ctx, baseline) else "new"


def _card_id(ctx: GitContext, card: str) -> str:
    """`card` as the board spells it (`7` is `0007`), or as given where no card is."""
    task = plan.find(ctx, card)
    return task.id if task is not None else card


def _baseline(ctx: GitContext, session_id: str) -> str:
    from . import sessions

    rec = sessions.get(ctx, session_id) if session_id else None
    return (rec.baseline_commit if rec is not None else "") or sessions.branch_point(ctx)


def _acceptance(ctx: GitContext, named: list[str], baseline: str,
                others: list[dict[str, Any]]) -> tuple[list[str], str]:
    """The acceptance tests, relative to this tree, and "" — or nothing, and why. An acceptance
    test is one card's: another open card's here (`others`) is refused when named, and left out
    of the tests changed since the baseline that stand in when none is."""
    theirs = {rel: str(record["card"]) for record in others
              for rel in record.get("acceptance") or []}
    return _named_tests(ctx, named, theirs) if named else _changed_tests(ctx, baseline, theirs)


def _changed_tests(ctx: GitContext, baseline: str, theirs: dict[str, str]) -> tuple[list[str], str]:
    changed = sorted(rel for rel in changed_files(ctx, baseline)
                     if _a_test_file(ctx, rel) and hostos.is_file(ctx.worktree_root / rel)
                     and rel not in theirs)
    return changed, "" if changed else (
        f"no test was named and none changed since the baseline {baseline[:12]} that another "
        "card's freeze does not hold. Name the acceptance tests: "
        "`claude-bp freeze <card> <test file>…`")


def _named_tests(ctx: GitContext, named: list[str], theirs: dict[str, str]) -> tuple[list[str], str]:
    root = ctx.worktree_root
    rels = [_relative(root, raw) for raw in named]
    missing = [raw for raw, rel in zip(named, rels) if not rel or not hostos.is_file(root / rel)]
    if missing:
        return rels, f"no such test file in this tree: {', '.join(missing)}"
    taken = [f"{rel} (card {theirs[rel]})" for rel in rels if rel in theirs]
    return rels, (f"another card's acceptance test, frozen for it in this tree: {', '.join(taken)}. "
                  "An acceptance test is one card's; write this card's own in a file of its own."
                  if taken else "")


def _relative(root: Path, raw: str) -> str:
    try:
        return hostos.resolve(Path.cwd() / raw).relative_to(hostos.resolve(root)).as_posix()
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


def amendable(ctx: GitContext, record: dict[str, Any],
              now: dict[str, dict[str, str]] | None = None) -> bool:
    """Whether the card's tests are still its planner's to amend and freeze again without the
    founder's word: every product file changed since the freeze, committed or not, is only other
    open cards' (#435, card 0062). The loop planner -> independent reviewer -> planner runs before
    the code; once the implementer has written this card's, an edit to the tests is what the
    freeze is for. Another card's code beside it says nothing of this card's tests: it closed
    every card's window until card 0062, and one ask for the word held a branch 5.5 hours. A
    record from before the snapshot was kept cannot tell, and stays the founder's. `now` keeps
    `_product_now` by baseline across the cards of one tree, which share it."""
    then = record.get("product")
    if not isinstance(then, dict):
        return False
    baseline = str(record.get("baseline") or "")
    now = {} if now is None else now
    if baseline not in now:
        now[baseline] = _product_now(ctx, baseline)
    changed = {rel for rel in {*then, *now[baseline]} if then.get(rel) != now[baseline].get(rel)}
    return not changed or _only_other_cards(ctx, str(record.get("card") or ""), changed)


def _only_other_cards(ctx: GitContext, card: str, changed: set[str]) -> bool:
    """Whether each of `changed` was written by an open card other than `card` through an Edit,
    MultiEdit or Write (`note_written`, or the ledger's `also_wrote`), and is none of `card`'s:
    not written under it, not among its files. A card's files no longer make a file another
    card's: a card naming `.` named every file, and a shell line's write was then any card's
    that named it (card 0068). Reads the ledger, so it is asked only once product code has
    changed since a freeze."""
    open_cards = [task for task in plan.load_all(ctx)
                  if task.state in (plan.NEXT, plan.DOING, plan.PAUSED)]
    written = _written_by(ctx)
    mine = [path for task in open_cards if task.id == card for path in task.paths]
    for rel in changed:
        writers = _writers(rel, open_cards, written)
        if card in writers or not writers or any(plan.covers(path, rel) for path in mine):
            return False
    return True


def _writers(rel: str, open_cards: list[plan.Task], written: dict[str, list[str]]) -> set[str]:
    """The open cards that wrote `rel` through an Edit, MultiEdit or Write."""
    ids = {task.id for task in open_cards}
    return {task.id for task in open_cards if rel in task.also_wrote} \
        | {wrote for wrote in written.get(rel) or [] if wrote in ids}


def _written_path(ctx: GitContext) -> Path:
    """Which cards wrote each file of this tree through an Edit, MultiEdit or Write since a freeze
    stood here: beside the freezes, under the state the gates keep a session from writing, and
    named so that no `*.json` reader of the freezes takes it for one."""
    return store.tier_b(ctx, DIRNAME, f"{_tag(ctx)}.written")


def _written_by(ctx: GitContext) -> dict[str, list[str]]:
    return _written_in(ctx, store.read_json(_written_path(ctx), default=None))


def _written_in(ctx: GitContext, record: Any) -> dict[str, list[str]]:
    """The cards by file of a `_written_path` record that is this tree's, {} for any other."""
    if not isinstance(record, dict) or record.get("tree") != _tree_id(ctx):
        return {}
    by = record.get("by")
    return dict(by) if isinstance(by, dict) else {}


def note_written(ctx: GitContext, session_id: str, written: list[str]) -> None:
    """Put each of `written` (relative to this tree), which an Edit, MultiEdit or Write of
    `session_id` is writing, down as written by every card that session holds: what
    `_only_other_cards` reads as another card's. Only while a freeze stands in this tree; a
    shell line's writes never, so they leave no card's window open. `pre-tool` calls it."""
    if not written or not records(ctx):
        return
    cards = [task.id for task in plan.held_by(ctx, session_id)]
    if not cards:
        return
    with store.guarded_json(_written_path(ctx), default={}) as box:
        by = _written_in(ctx, box[0])
        for rel in written:
            by[rel] = sorted({*(by.get(rel) or []), *cards})
        box[0] = {"tree": _tree_id(ctx), "by": by}


def _product_now(ctx: GitContext, baseline: str) -> dict[str, str]:
    """Each product file changed since `baseline` by its blob hash, "" where it is gone: what the
    freeze is measured against to tell whether the code has begun."""
    rels = sorted(rel for rel in changed_files(ctx, baseline or None)
                  if not (_bookkeeping(rel) or _byproduct(rel) or _test_side(ctx, rel)))
    hashes = blob_hashes(ctx, rels)
    return {rel: hashes.get(rel, "") for rel in rels}


def _frozen_set(ctx: GitContext, acceptance: list[str], listing: list[str]) -> list[str]:
    """What a freeze holds by hash: the acceptance tests, the helpers and fixtures they reach
    (`reached`), and every runner file, wherever it is: a conftest runs before every test.

    Not every helper in a test directory changed since the baseline: that froze another
    planner's helper being written beside them for card B, and a closed card's, and refused
    writes to both as "frozen for card A" (#455). Not only the files changed since the baseline
    either: an unchanged helper a test imports bends it as well as a new one."""
    return sorted(set(acceptance) | reached(ctx, acceptance, listing)
                  | {rel for rel in listing if frozen_by_name(rel)})


# What a relative import of a JavaScript or TypeScript module may leave off: `./a` is `./a.ts` or
# `./a/index.js`.
_MODULE_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".json")
# A file of these is code: read for its imports, the directories and globs it names and the paths it
# builds at run time. Any other reached file (a fixture, a snapshot) only for the paths it names.
_CODE_SUFFIXES = frozenset({".py", ".go", ".rb", ".rs", ".java", ".kt", ".php", ".cs", ".swift",
                            *(suffix for suffix in _MODULE_SUFFIXES if suffix != ".json")})
# A quoted string in a file no Python parser reads: where a test names a fixture or a module.
_QUOTED = re.compile(r"""(["'`])((?:\\.|(?!\1)[^\\\n])*)\1""")
_DOTTED = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")
# A module specifier: `from 'x'`, `import 'x'`, `import('x')`, `require('x')`, `jest.mock('x')`.
_IMPORTED = re.compile(r"""(?:\bfrom\s+|\bimport\s+|\bimport\s*\(\s*|\brequire\s*\(\s*"""
                       r"""|\b(?:jest|vi)\.(?:mock|requireActual|importActual)\s*\(\s*)"""
                       r"""(["'])([^"'\n]+)\1""")
# An import through a name the project maps: `@/a`, `~/a`, `#a`, `$lib/a`. A scoped package
# (`@scope/a`) is not one.
_ALIASED = re.compile(r"^(?:[@~]/|[#$~])")
# A path a JavaScript file builds from its own directory: `path.join(__dirname, …)`, a template.
_JS_JOINED = re.compile(r"\bpath\.(?:join|resolve)\(([^()]*)\)")
_JS_HERE = ("__dirname", "import.meta.dirname")
_JS_HERE_TEMPLATES = ("${__dirname}/", "${import.meta.dirname}/")
# The calls that hand back their path's own path, and what each listing call lists of a directory.
_SAME_PATH = frozenset({"Path", "PurePath", "PosixPath", "PurePosixPath", "resolve", "absolute",
                        "abspath", "realpath", "normpath", "expanduser", "fspath", "str"})
_LISTERS = {"listdir": "*", "scandir": "*", "walk": "**/*"}
# What a test may name as a path, a directory or a glob; a glob has one of `*?`.
_PATH_LIKE = re.compile(r"^(?=.*\w)[\w.@+~\-/*?]{1,240}$")
_GLOB = re.compile(r"[*?]")
# Where a bare file name is looked for beside the test that names it.
_DATA_BESIDE = ("fixtures", "testdata")
# The calls that import a module named by a string.
_IMPORTERS = ("import_module", "__import__")
# Past this a file is data nobody imports from; one with a NUL in its head is not text.
_SCANNED_BYTES = 512 * 1024


def reached(ctx: GitContext, acceptance: list[str], listing: list[str]) -> set[str]:
    """The support files (`_support`) of `listing` the `acceptance` tests reach, the test files they
    import, and what those reach in turn: what the tests need, and so what an edit could bend
    them by. Static, from the text alone, each reference resolved where the code holding it would
    open it (`_references`). The conftests pytest loads for the tests are read too: a helper they
    import runs before every test. What a test owns by convention is held with it (`_owned`), and
    what a loader opens by a name the reached files spell out (`_Walk.loaded`). A helper nothing
    reached names is not frozen, wherever it is and whoever writes it (#455)."""
    walk = _Walk(ctx, acceptance, listing)
    todo = [rel for rel in acceptance if rel in walk.files or hostos.is_file(walk.root / rel)]
    todo += [rel for rel in _conftests_over(acceptance, walk.files) if rel not in todo]
    seen, found = set(todo), set()
    while todo:
        named: set[str] = set()
        imported: set[str] = set()
        for rel in todo:
            more_named, more_imported = _candidates(walk, rel)
            named |= more_named
            imported |= more_imported
        named |= walk.loaded()
        todo = sorted(target for target in (named | imported) - seen
                      if _held_as(walk, target, target in imported))
        seen.update(todo)
        found.update(todo)
        walk.tests.update(rel for rel in todo if rel in imported and _a_test_file(ctx, rel))
    return found


def _candidates(walk: _Walk, rel: str) -> tuple[set[str], set[str]]:
    """(what `rel` names or owns, what it imports); what it loads by name, and the strings it
    spells out, are kept on `walk` for `_Walk.loaded`."""
    named, imported, loaders, strings = _references(walk, rel)
    walk.loaders |= loaders
    walk.literals.update(strings)
    return named | (_owned(walk, rel) if rel in walk.tests else set()), imported


def _held_as(walk: _Walk, target: str, imported: bool) -> bool:
    """Whether a reached `target` is held. A support file (`_support`) is. A test file a reached
    file imports is where it lies in a test directory or beside a frozen test: a base class kept in
    `test_base.py` bends every test built on it. Product code never is, whatever its name:
    `testcount.py` and `src/test.py` have a test's shape."""
    if imported and _a_test_file(walk.ctx, target):
        return _support(walk.ctx, target, tests_too=True) or _dir_of(target) in walk.test_dirs
    return _support(walk.ctx, target)


class _Walk:
    """What one `reached` reads once and gathers as it goes: the listing and its directories, the
    project directories, the config files that map an import (parsed on first ask), the test
    files held, the directories a loader opens and every string the reached files spell out."""

    def __init__(self, ctx: GitContext, acceptance: list[str], listing: list[str]) -> None:
        self.ctx = ctx
        self.root = ctx.worktree_root
        self.files = set(listing)
        self.tests = set(acceptance)
        self.test_dirs = {_dir_of(rel) for rel in acceptance}
        self.dirs = {parent.as_posix() for rel in self.files
                     for parent in PurePosixPath(rel).parents} - {"."}
        self.projects = sorted({_rel_dir(self.root, base)
                                for base in projectfiles.project_dirs(self.root)} - {None})
        self.loaders: set[str] = set()
        self.literals: set[str] = set()
        self._parsed: dict[str, Any] = {}
        self._envs: dict[str, dict[str, set[str]]] = {}
        self._under: dict[str, list[str]] = {}

    def bases(self, here: str) -> list[str]:
        """Where a path or module named in a file of `here` is looked for: its directory, each
        one above it up to the root, then the project directories."""
        return [*_above(here), *self.projects]

    def under(self, folder: str) -> list[str]:
        """The files below `folder`, sorted; each folder is listed once per walk."""
        if folder not in self._under:
            prefix = f"{folder}/" if folder else ""
            self._under[folder] = sorted(rel for rel in self.files if rel.startswith(prefix))
        return self._under[folder]

    def loaded(self) -> set[str]:
        """The files of a directory a loader joins a run-time name onto (`FIX / name`) that a
        reached file spells out: by their path below it, or, in it, by name or stem (`load('a')`
        for `a.json`). Never the directory whole: card B's fixture beside card A's is B's."""
        return {rel for folder in self.loaders for rel in self.under(folder)
                if _spelled(rel[len(folder) + 1:] if folder else rel, self.literals)}

    def path_names(self, rel: str, tree: ast.AST | None = None) -> dict[str, set[str]]:
        """The static paths (`_static_paths`) each name of the Python file `rel` may be bound to,
        those imported from another Python file of the tree included: `from x import NAME`,
        `from x import *`, `import x` (as `x.NAME`). Every file its imports reach is bound with it
        (`_bind`)."""
        if rel not in self._envs:
            self._bind(rel, tree)
        return self._envs.get(rel) or {"__file__": {rel}}

    def _bind(self, rel: str, tree: ast.AST | None) -> None:
        """Bind `rel` and every Python file its imports reach, transitively, together. Each pass
        reads every file afresh, in sorted order, against what the previous pass bound alone
        (`_one_pass`), until a pass changes nothing: the answer is the same whatever order the
        tests are read in, however deep or circular the imports. One that has not settled after a
        pass per file and two more takes the union of its last two passes. Each file's answer is
        kept for the next asker."""
        trees = self._import_closure(rel, tree)
        names = sorted(trees)
        envs: dict[str, dict[str, set[str]]] = {name: {} for name in names}
        last = envs
        for _ in range(len(names) + 2):
            passed = {name: _capped(self._one_pass(name, trees[name], envs)) for name in names}
            if passed == envs:
                break
            last, envs = envs, passed
        else:
            envs = {name: _capped(_union(last[name], envs[name])) for name in names}
        self._envs.update(envs)

    def _import_closure(self, rel: str, tree: ast.AST | None) -> dict[str, ast.AST]:
        """The parsed Python files `rel` imports, and what those import, not bound yet."""
        trees: dict[str, ast.AST] = {}
        todo: list[tuple[str, ast.AST | None]] = [(rel, tree)]
        while todo:
            name, module = todo.pop()
            if name in trees or name in self._envs:
                continue
            module = module if module is not None else _parsed(_scanned(self.root / name) or "")
            if module is not None:
                trees[name] = module
                todo += [(source, None) for source in self._sources(name, module)]
        return trees

    def _sources(self, rel: str, tree: ast.AST) -> list[str]:
        here = _dir_of(rel)
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                found.append(self._source(here, node.module or "", node.level))
            elif isinstance(node, ast.Import):
                found += [self._source(here, alias.name, 0) for alias in node.names]
        return [source for source in found if source is not None]

    def _source(self, here: str, module: str, level: int) -> str | None:
        return _module_source(here, module, level, self.bases(here), self.files)

    def _one_pass(self, rel: str, tree: ast.AST,
                  envs: dict[str, dict[str, set[str]]]) -> dict[str, set[str]]:
        """What `rel` binds, read once in statement order against `envs`: an import of a name, or an
        assignment of static paths to it, replaces what it had where the statement runs
        unconditionally at module level and adds to it where it runs under an `if`, `try` or loop;
        any other assignment (`None`, a call) takes nothing away, since an earlier path may still
        flow past it through an `if` or `except`."""
        env: dict[str, set[str]] = {"__file__": {rel}}
        for statement, unconditional in _in_order(getattr(tree, "body", []), True):
            if isinstance(statement, (ast.Import, ast.ImportFrom)):
                for name, paths in self._imported(statement, _dir_of(rel), envs).items():
                    env[name] = paths if unconditional else env.get(name, set()) | paths
            elif _binds_one_name(statement):
                _bind_static(env, statement, unconditional)
        return _nested_names(tree, env)

    def _imported(self, node: ast.Import | ast.ImportFrom, here: str,
                  envs: dict[str, dict[str, set[str]]]) -> dict[str, set[str]]:
        """The static paths an import statement in `here` brings in, by the name each is bound
        to: `from x import NAME as N` by `N`, `import x` by `x.NAME`."""
        if isinstance(node, ast.ImportFrom):
            return _taken(self._env_of(self._source(here, node.module or "", node.level), envs),
                          node)
        found: dict[str, set[str]] = {}
        for alias in node.names:
            env = self._env_of(self._source(here, alias.name, 0), envs)
            found.update({f"{alias.asname or alias.name}.{name}": paths
                          for name, paths in env.items() if name != "__file__" and "." not in name})
        return found

    def _env_of(self, rel: str | None,
                envs: dict[str, dict[str, set[str]]]) -> dict[str, set[str]]:
        if rel is None:
            return {}
        return envs[rel] if rel in envs else self._envs.get(rel, {})

    def matching(self, patterns: list[str] | list[str | None]) -> set[str]:
        """The files a glob of `patterns` (paths from the root, None for none) matches, as
        `pathlib` globs."""
        return {rel for pattern in patterns if pattern is not None
                for rel in self.under(_fixed_head(pattern)) if _glob_matches(pattern, rel)}

    def json_of(self, rel: str, commented: bool) -> Any:
        """The data of the JSON file `rel`, None where it is not JSON; `commented`: read as
        `tsconfig.json` is, with comments and trailing commas."""
        if rel not in self._parsed:
            text = _read(self.root / rel) or ""
            try:
                self._parsed[rel] = json.loads(_jsonc(text) if commented else text)
            except (ValueError, RecursionError):
                self._parsed[rel] = None
        return self._parsed[rel]

    def aliased(self, here: str, spec: str) -> list[str]:
        """Where the project's own config maps the import `spec` of a file in `here`: the
        nearest `tsconfig.json` or `jsconfig.json` above it (`compilerOptions.paths` and `baseUrl`;
        an `extends` is not followed), and jest's `moduleNameMapper` in a `package.json` above it,
        read only where that is plain JSON. A config in JavaScript is not run, so not read."""
        mapped: list[str | None] = []
        for folder in _above(here):
            configs = [_joined(folder, name) for name in ("tsconfig.json", "jsconfig.json")
                       if _joined(folder, name) in self.files]
            for rel in configs:
                data = self.json_of(rel, commented=True)
                options = data.get("compilerOptions") if isinstance(data, dict) else None
                mapped += _ts_mapped(spec, folder, options) if isinstance(options, dict) else []
            if configs:
                break
        for folder in _above(here):
            package = _joined(folder, "package.json")
            if package in self.files:
                mapped += _jest_mapped(spec, folder, self.json_of(package, commented=False))
        return [path for path in mapped if path is not None]




def _taken(env: dict[str, set[str]], node: ast.ImportFrom) -> dict[str, set[str]]:
    """The paths of a module's `env` that `from module import …` binds, by the name it binds."""
    if any(alias.name == "*" for alias in node.names):
        return {name: path for name, path in env.items() if name != "__file__"}
    return {alias.asname or alias.name: env[alias.name] for alias in node.names
            if alias.name in env and alias.name != "__file__"}


def _module_source(here: str, module: str, level: int, bases: list[str],
                   files: set[str]) -> str | None:
    """The file of `files` an import of `module` from `here` runs: `module.py` or its package's
    `__init__.py`, from `bases`, or from the package `level` dots name."""
    parts = here.split("/") if here else []
    if level:
        bases = ["/".join(parts[:len(parts) - (level - 1)])] if level - 1 <= len(parts) else []
    path = module.replace(".", "/")
    for base in bases:
        for name in (f"{_joined(base, path)}.py", f"{_joined(base, path)}/__init__.py"):
            if path and name in files:
                return name
    return None


def _spelled(below: str, literals: set[str]) -> bool:
    """Whether `below`, a file's path under a loader's directory, is among `literals`: whole, or,
    for a file directly in it, by name or stem."""
    return below in literals or ("/" not in below and PurePosixPath(below).stem in literals)


def _rel_dir(root: Path, base: Path) -> str | None:
    try:
        rel = base.relative_to(root).as_posix()
    except ValueError:
        return None
    return "" if rel == "." else rel


def _conftests_over(acceptance: list[str], files: set[str]) -> list[str]:
    """The `conftest.py` files pytest loads for the Python tests of `acceptance`: in each test's
    directory and every directory above it."""
    found = []
    for rel in acceptance:
        if not rel.endswith(".py"):
            continue
        parents = PurePosixPath(rel).parents
        for folder in reversed(list(parents)):
            conftest = "conftest.py" if str(folder) == "." else f"{folder.as_posix()}/conftest.py"
            if conftest in files and conftest not in found:
                found.append(conftest)
    return found


def _references(walk: _Walk, rel: str) -> tuple[set[str], set[str], set[str], list[str]]:
    """(the files of the listing `rel` names, those it imports, the directories it joins a
    run-time name onto, the strings it spells out).

    Python by its own grammar (`ast`): every module imported, resolved as an import would find it
    from the file's directory, any directory above it or a project directory, the packages'
    `__init__.py` on the way, bare names in `pytest_plugins` and `import_module('x')` included; and
    every path it builds from its own location (`_python_paths`). JavaScript and TypeScript by
    their import specifiers: relative, through the project's aliases (`_Walk.aliased`), else as a
    path from the file's directory or one above it. Every quoted string as a path (`_named_by`) or
    a glob (`_named_globs`). What no reading resolves (a module named at run time, an alias
    nothing maps, a name computed at run time) reaches nothing: no directory is ever held whole."""
    text = _scanned(walk.root / rel)
    if text is None:
        return set(), set(), set(), []
    here = _dir_of(rel)
    code = PurePosixPath(rel).suffix in _CODE_SUFFIXES
    modules, strings, imported, named, loaders = _what_it_names(walk, rel, text, code)
    bases = walk.bases(here)
    for string in strings:
        named |= _named_by(here, string, walk.files, walk.projects)
        named |= _module_files(string, bases, walk.files) if _DOTTED.match(string) else set()
    for module in modules:
        imported |= _module_files(module, bases, walk.files)
    if code:
        named |= _named_globs(walk, here, strings, loose=not rel.endswith(".py"))
    return named, imported, loaders, strings


def _what_it_names(walk: _Walk, rel: str, text: str, code: bool
                   ) -> tuple[list[str], list[str], set[str], set[str], set[str]]:
    """(the modules `rel` imports by name, its strings, the files it imports by path, the files
    it opens by a path it builds, the directories it joins a run-time name onto). A file that is
    not code: its strings alone."""
    here = _dir_of(rel)
    tree = _parsed(text) if rel.endswith(".py") else None
    if tree is not None:
        modules, strings, imported = _python_names(tree, here, walk.files)
        opened, loaders = _python_paths(tree, rel, walk)
        return modules, [string.strip() for string in strings], imported, opened, loaders
    strings = [body.strip() for _, body in _quoted_strings(text)]
    if not code:
        return [], strings, set(), set(), set()
    return [], strings, _script_imports(walk, here, text), set(), _script_loaders(here, text)


def _dir_of(rel: str) -> str:
    here = PurePosixPath(rel).parent.as_posix()
    return "" if here == "." else here


def _parsed(text: str | bytes) -> ast.AST | None:
    """The module `text` parses to, bytes by the coding they declare; None for one that does
    not, or nests past what `ast.parse` itself can recurse through (a `/ 'a'` chain fifty
    thousand long)."""
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _python_names(tree: ast.AST, here: str,
                  files: set[str]) -> tuple[list[str], list[str], set[str]]:
    """(the modules a Python file imports by absolute name, its strings, the files its relative
    imports name), the file lying in the directory `here`."""
    modules: list[str] = []
    strings: list[str] = []
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names, by_path = _imports_of(node, here, files)
            modules += names
            found |= by_path
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            strings.append(node.value)
        else:
            modules += _named_modules(node)
    return modules, strings, found


def _imports_of(node: ast.Import | ast.ImportFrom, here: str,
                files: set[str]) -> tuple[list[str], set[str]]:
    """(the modules an import statement names, the files a relative one names)."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names], set()
    if node.level:
        return [], _relative_import(here, node, files)
    return _imported_from(node), set()


def _named_modules(node: ast.AST) -> list[str]:
    """The modules `node` imports by a string, as Python would (bare names too): `pytest_plugins =
    ['fx_db']`, `importlib.import_module('stand')`, `__import__('x')`. A module named by a value
    computed at run time is none."""
    if isinstance(node, ast.Call) and _callee(node) in _IMPORTERS:
        names = (_literal(node.args[0]) if node.args else None) or []
        return [name for name in names if not name.startswith(".")]
    if _assigns(node, "pytest_plugins"):
        return _literal(getattr(node, "value", None)) or []
    return []


def _callee(node: ast.Call) -> str:
    func = node.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) \
        else ""


def _literal(node: ast.AST | None) -> list[str] | None:
    """The strings `node` spells out (one, or a list, tuple or set of them), None for any other."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)) and all(
            isinstance(item, ast.Constant) and isinstance(item.value, str) for item in node.elts):
        return [item.value for item in node.elts]  # type: ignore[attr-defined]
    return None


def _assigns(node: ast.AST, name: str) -> bool:
    """Whether `node` binds the module-level name `name` (`=`, `+=`, or annotated with a value)."""
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)) and node.value is not None:
        targets = [node.target]
    else:
        return False
    return any(isinstance(target, ast.Name) and target.id == name for target in targets)


def _python_paths(tree: ast.AST, rel: str, walk: _Walk) -> tuple[set[str], set[str]]:
    """(the files a Python file opens or lists by a path it builds from its own location, the
    directories it joins a run-time name onto).

    A path is static where it is `__file__`, a name bound to a static path, or one made of them by
    `.parent`, `.parents[n]`, `Path()`, `.resolve()`, `os.path.dirname/abspath`, `/ 'const'`,
    `os.path.join(x, 'const')` or `.joinpath('const')`: `ROOT / 'plugin'` is a named path. A name
    may be bound to several (`_Walk.path_names`), its imports' among them: `from helpers import
    REPO_ROOT`, `helpers.REPO_ROOT`. A listing of a static directory holds what it lists
    (`.iterdir()`, `os.listdir`, `os.walk`, `.glob('*.json')`, `glob.glob(str(D / '*.json'))`). A
    static directory with a run-time name joined on (`FIX / name`, `HERE / 'cases' /
    f'{name}.json'`) is a loader's (`_Walk.loaded`)."""
    env = walk.path_names(rel, tree)
    opened: set[str] = set()
    loaders: set[str] = set()
    globs: set[str] = set()
    for node in ast.walk(tree):
        opened |= _static_paths(node, env) & walk.files
        loaders |= _loader_dirs(node, env)
        globs |= _listing(node, env)
    return opened | walk.matching(sorted(globs)), loaders


# The most static paths one name may hold. Two modules that each extend a name they import from the
# other double it on every pass: unbounded, 26 helpers made it two million paths and 26 s.
MOST_PATHS_A_NAME = 32


def _capped(env: dict[str, set[str]]) -> dict[str, set[str]]:
    """`env` with each name's paths cut to the `MOST_PATHS_A_NAME` that sort first, so a pass
    stays small and the cut is the same whatever order the files were read in."""
    return {name: paths if len(paths) <= MOST_PATHS_A_NAME else set(sorted(paths)[:MOST_PATHS_A_NAME])
            for name, paths in env.items()}


def _union(first: dict[str, set[str]], second: dict[str, set[str]]) -> dict[str, set[str]]:
    return {name: first.get(name, set()) | second.get(name, set())
            for name in sorted(first.keys() | second.keys())}


def _nested_names(tree: ast.AST, env: dict[str, set[str]]) -> dict[str, set[str]]:
    """`env`, what the file binds at module level, and every name it binds elsewhere (in a
    function) to static paths (`_static_paths`) and not at module level."""
    env = dict(env)
    bindings = [(node.targets[0] if isinstance(node, ast.Assign) else node.target, node.value)
                for node in ast.walk(tree) if _binds_one_name(node)]
    grown = True
    while grown:
        bound = {target.id: paths for target, value in bindings  # type: ignore[union-attr]
                 if target.id not in env  # type: ignore[union-attr]
                 for paths in [_static_paths(value, env)] if paths}
        env.update(bound)
        grown = bool(bound)
    return env


def _in_order(body: list[ast.stmt], unconditional: bool,
              depth: int = 0) -> Iterator[tuple[ast.stmt, bool]]:
    """(each module-level statement of `body`, whether it runs unconditionally) in the order they
    run, those inside an `if`, `try`, `with` or loop included and conditional; a function's or a
    class's own are not module-level. Blocks deeper than `_DEEPEST_PATH` are not read."""
    if depth > _DEEPEST_PATH:
        return
    for statement in body:
        yield statement, unconditional
        if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            blocks = [getattr(statement, field, None) for field in ("body", "orelse", "finalbody")]
            blocks += [handler.body for handler in getattr(statement, "handlers", [])]
            for block in blocks:
                yield from _in_order(block, False, depth + 1) if isinstance(block, list) else ()


def _bind_static(env: dict[str, set[str]], node: ast.Assign | ast.AnnAssign,
                 unconditional: bool) -> None:
    """Bind the name `node` assigns in `env` to the static paths its value may be: in place of what
    it had where `unconditional`, beside it otherwise; a value that is no static path leaves it."""
    target = node.targets[0] if isinstance(node, ast.Assign) else node.target
    paths = _static_paths(node.value, env) if node.value is not None else set()
    name = target.id  # type: ignore[union-attr]
    if paths:
        bound = paths if unconditional else env.get(name, set()) | paths
        env[name] = bound if len(bound) <= MOST_PATHS_A_NAME \
            else set(sorted(bound)[:MOST_PATHS_A_NAME])


def _binds_one_name(node: ast.AST) -> bool:
    if isinstance(node, ast.Assign):
        return len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
    return isinstance(node, ast.AnnAssign) and node.value is not None \
        and isinstance(node.target, ast.Name)


# How deep an expression or a block is read for a static path: a chain of `/ 'a'` thousands long
# parses, and read to its end it would exhaust the stack.
_DEEPEST_PATH = 64


def _static_paths(node: ast.AST, env: dict[str, set[str]], depth: int = 0) -> set[str]:
    """The paths from the root `node` may be, where it is static (`_python_paths`), else none;
    none past `_DEEPEST_PATH` levels of expression."""
    if depth > _DEEPEST_PATH:
        return set()
    if isinstance(node, ast.Name):
        return env.get(node.id, set())
    if isinstance(node, ast.Attribute):
        return _attribute_paths(node, env, depth + 1)
    if isinstance(node, ast.Subscript):
        return _nth_parents(node, env, depth + 1)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and _a_string(node.right):
        return _onto(_static_paths(node.left, env, depth + 1), _string_values([node.right]))
    return _called_paths(node, env, depth + 1) if isinstance(node, ast.Call) else set()


def _attribute_paths(node: ast.Attribute, env: dict[str, set[str]], depth: int) -> set[str]:
    """`x.parent`, or `module.NAME` where `import module` brought static paths in."""
    if node.attr == "parent":
        return _parents_of(_static_paths(node.value, env, depth))
    return env.get(f"{node.value.id}.{node.attr}", set()) if isinstance(node.value, ast.Name) \
        else set()


def _nth_parents(node: ast.Subscript, env: dict[str, set[str]], depth: int) -> set[str]:
    """`x.parents[n]`."""
    owner, index = node.value, node.slice
    if not (isinstance(owner, ast.Attribute) and owner.attr == "parents"
            and isinstance(index, ast.Constant) and isinstance(index.value, int)):
        return set()
    paths = _static_paths(owner.value, env, depth)
    for _ in range(min(index.value + 1, _DEEPEST_PATH)):
        if not paths:
            break
        paths = _parents_of(paths)
    return paths


def _called_paths(call: ast.Call, env: dict[str, set[str]], depth: int) -> set[str]:
    name = _callee(call)
    if name in _SAME_PATH:
        inner = _wrapped(call)
        return set() if inner is None else _static_paths(inner, env, depth)
    if name == "dirname" and call.args:
        return _parents_of(_static_paths(call.args[0], env, depth))
    base, parts = _join_parts(call)
    if base is None or not all(_a_string(part) for part in parts):
        return set()
    return _onto(_static_paths(base, env, depth), _string_values(parts))


def _wrapped(call: ast.Call) -> ast.AST | None:
    """The path a call that hands back its own path is given: `Path(x)`, `x.resolve()`."""
    if call.args:
        return call.args[0]
    return call.func.value if isinstance(call.func, ast.Attribute) else None


def _join_parts(call: ast.Call) -> tuple[ast.AST | None, list[ast.expr]]:
    """(what a `join` or `joinpath` call joins onto, what it joins), (None, []) for any other."""
    name = _callee(call)
    if name == "join" and call.args:
        return call.args[0], list(call.args[1:])
    if name == "joinpath" and isinstance(call.func, ast.Attribute):
        return call.func.value, list(call.args)
    return None, []


def _loader_dirs(node: ast.AST, env: dict[str, set[str]]) -> set[str]:
    """The static directories `node` joins a run-time name onto: `FIX / name`,
    `HERE / f'cases/{name}.json'` (`tests/cases`), `os.path.join(HERE, 'cases', name)`."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and not _a_string(node.right):
        return _onto(_static_paths(node.left, env), _head_dir(node.right))
    base, parts = _join_parts(node) if isinstance(node, ast.Call) else (None, [])
    if base is None or all(_a_string(part) for part in parts):
        return set()
    heads = list(itertools.takewhile(_a_string, parts))
    return _onto(_static_paths(base, env), _string_values(heads))


def _head_dir(node: ast.AST) -> list[str]:
    """The directory an f-string's literal head names: `f'cases/{name}.json'`, `cases`."""
    head = node.values[0] if isinstance(node, ast.JoinedStr) and node.values else None
    text = head.value if isinstance(head, ast.Constant) and isinstance(head.value, str) else ""
    return [posixpath.dirname(text)] if "/" in text else []


def _listing(node: ast.AST, env: dict[str, set[str]]) -> set[str]:
    """The globs, from the root, of what a call lists of a static directory."""
    if not isinstance(node, ast.Call):
        return set()
    receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
    if receiver is None or (isinstance(receiver, ast.Name) and receiver.id in ("os", "glob")):
        return _listed_by_function(node, env)
    return _listed_by_method(node, receiver, env)


def _listed_by_function(call: ast.Call, env: dict[str, set[str]]) -> set[str]:
    """`os.listdir(D)`, `os.scandir(D)`, `os.walk(D)`, `glob.glob(str(D / '*.json'))`."""
    name = _callee(call)
    targets = _static_paths(call.args[0], env) if call.args else set()
    if name in ("glob", "iglob"):
        return targets
    return _onto(targets, [_LISTERS[name]]) if name in _LISTERS else set()


def _listed_by_method(call: ast.Call, receiver: ast.AST, env: dict[str, set[str]]) -> set[str]:
    """`D.iterdir()`, `D.glob('*.json')`, `D.rglob('*.json')`."""
    name = _callee(call)
    pattern = "".join(_string_values(call.args[:1]))
    if name == "iterdir":
        return _onto(_static_paths(receiver, env), ["*"])
    if name in ("glob", "rglob") and pattern:
        return _onto(_static_paths(receiver, env), [("**/" if name == "rglob" else "") + pattern])
    return set()


def _string_values(nodes: list[ast.expr]) -> list[str]:
    return [node.value for node in nodes
            if isinstance(node, ast.Constant) and isinstance(node.value, str)]


def _parents_of(paths: set[str]) -> set[str]:
    """The directories holding `paths`; none above the root."""
    return {posixpath.dirname(path) for path in paths if path}


def _onto(paths: set[str], parts: list[str]) -> set[str]:
    joined = (_normal(posixpath.join(path, *parts)) for path in paths)
    return {path for path in joined if path is not None}


def _a_string(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _imported_from(node: ast.ImportFrom) -> list[str]:
    """`from a.b import c`: `a.b`, and `a.b.c` where `c` is a module."""
    module = node.module or ""
    return [module, *(f"{module}.{alias.name}" for alias in node.names)] if module else []


def _script_imports(walk: _Walk, here: str, text: str) -> set[str]:
    """The files the import specifiers of a JavaScript or TypeScript file in `here` name. A
    specifier not relative is looked up through the project's aliases, then as a path from `here`
    or a directory above it (`tests/kit`), then with its alias segment taken off (`@/tests/kit`); a
    bare package name (`react`), or an alias nothing maps, names no file of the tree."""
    found: set[str] = set()
    for match in _IMPORTED.finditer(text):
        spec = match.group(2).strip()
        if spec.startswith("."):
            found |= _relative_path(here, spec, walk.files)
            continue
        hits = _existing(walk.aliased(here, spec), walk.files)
        hits = hits or _existing([_joined(base, spec) for base in walk.bases(here)], walk.files)
        if not hits and _ALIASED.match(spec) and "/" in spec:
            rest = spec.split("/", 1)[1]
            hits = _existing([_joined(base, rest) for base in walk.bases(here)], walk.files)
        found |= hits
    return found


def _script_loaders(here: str, text: str) -> set[str]:
    """The directories a JavaScript or TypeScript file in `here` joins a run-time name onto: a
    template literal `./cases/${name}.json` or `${__dirname}/cases/${name}` (`here/cases`), or
    `path.join(__dirname, 'cases', name)`."""
    found = {_template_dir(here, body) for quote, body in _quoted_strings(text) if quote == "`"}
    found |= {_joined_dir(here, match.group(1)) for match in _JS_JOINED.finditer(text)}
    return found - {None}  # type: ignore[return-value]


def _template_dir(here: str, body: str) -> str | None:
    """The static directory a template literal from its file's directory joins a value onto."""
    for start in _JS_HERE_TEMPLATES:
        if body.startswith(start):
            body = "./" + body[len(start):]
    head, value, _ = body.partition("${")
    if not value or not head.startswith(("./", "../")):
        return None
    return _normal(_joined(here, posixpath.dirname(head)))


def _joined_dir(here: str, arguments: str) -> str | None:
    """The directory a `path.join(__dirname, 'a', name)` joins a value onto: `here/a`."""
    args = [arg.strip() for arg in arguments.split(",")]
    if len(args) < 2 or args[0] not in _JS_HERE:
        return None
    heads = list(itertools.takewhile(lambda arg: bool(_QUOTED.fullmatch(arg)), args[1:]))
    if len(heads) == len(args) - 1:
        return None
    return _normal(_joined(here, "/".join(head[1:-1] for head in heads)))


def _ts_mapped(spec: str, folder: str, options: dict[str, Any]) -> list[str | None]:
    """Where `compilerOptions` of a config in `folder` map `spec`: each `paths` entry it matches,
    from `baseUrl` (or the config's directory), and `spec` from `baseUrl` itself."""
    base_url = options.get("baseUrl")
    base = _normal(_joined(folder, base_url)) if isinstance(base_url, str) else None
    anchor = folder if base is None else base
    mapped: list[str | None] = []
    paths = options.get("paths")
    for pattern, targets in (paths.items() if isinstance(paths, dict) else []):
        star = _star(str(pattern), spec)
        if star is None or not isinstance(targets, list):
            continue
        mapped += [_normal(_joined(anchor, target.replace("*", star, 1)))
                   for target in targets if isinstance(target, str)]
    if base is not None:
        mapped.append(_normal(_joined(base, spec)))
    return mapped


def _star(pattern: str, spec: str) -> str | None:
    """What the `*` of a `paths` key stands for in `spec`, "" for a key without one; None where
    the key does not match."""
    if "*" not in pattern:
        return "" if pattern == spec else None
    head, tail = pattern.split("*", 1)
    if len(spec) >= len(head) + len(tail) and spec.startswith(head) and spec.endswith(tail):
        return spec[len(head):len(spec) - len(tail)]
    return None


def _jest_mapped(spec: str, folder: str, data: Any) -> list[str | None]:
    """Where jest's `moduleNameMapper`, in the `package.json` of `folder`, maps `spec`."""
    jest = data.get("jest") if isinstance(data, dict) else None
    mapper = jest.get("moduleNameMapper") if isinstance(jest, dict) else None
    if not isinstance(mapper, dict):
        return []
    root_dir = jest.get("rootDir")
    root = _normal(_joined(folder, root_dir)) if isinstance(root_dir, str) else folder
    if root is None:
        return []
    return [path for pattern, targets in mapper.items()
            for path in _mapped_by(str(pattern), targets, spec, root)]


def _mapped_by(pattern: str, targets: Any, spec: str, root: str) -> list[str | None]:
    """Where one `moduleNameMapper` entry maps `spec`: its targets with `$1` and `<rootDir>` put in,
    from `root`; [] where its pattern does not match."""
    try:
        match = re.search(pattern, spec)
    except re.error:
        return []
    if match is None:
        return []
    mapped: list[str | None] = []
    for target in targets if isinstance(targets, list) else [targets]:
        if isinstance(target, str):
            path = re.sub(r"\$(\d)", lambda group: _group(match, int(group.group(1))), target)
            path = path[len("<rootDir>"):].lstrip("/") if path.startswith("<rootDir>") else path
            mapped.append(_normal(_joined(root, path)))
    return mapped


def _group(match: re.Match[str], number: int) -> str:
    return (match.group(number) or "") if number <= (match.re.groups or 0) else ""


def _jsonc(text: str) -> str:
    """JSON with comments and trailing commas, as `tsconfig.json` allows them, made plain JSON.
    Read character by character, so neither is taken from inside a string."""
    plain: list[str] = []
    at, quoted = 0, False
    while at < len(text):
        char = text[at]
        past = -1 if quoted else _past_comment(text, at)
        if past >= 0:
            plain.append(" ")
            at = past
        elif quoted:
            step = 2 if char == "\\" else 1
            plain.append(text[at:at + step])
            quoted = step == 2 or char != '"'
            at += step
        elif char == "," and _closes_next(text, at + 1):
            at += 1
        else:
            quoted = char == '"'
            plain.append(char)
            at += 1
    return "".join(plain)


def _past_comment(text: str, at: int) -> int:
    """Where the comment starting at `at` ends, -1 where none starts there."""
    if text.startswith("//", at):
        stop = text.find("\n", at)
        return len(text) if stop < 0 else stop
    if text.startswith("/*", at):
        stop = text.find("*/", at + 2)
        return len(text) if stop < 0 else stop + 2
    return -1


def _closes_next(text: str, at: int) -> bool:
    """Whether the next thing after `at`, past blanks and comments, closes an object or array."""
    while at < len(text):
        past = _past_comment(text, at)
        if past >= 0:
            at = past
        elif text[at].isspace():
            at += 1
        else:
            return text[at] in "}]"
    return False


def _scanned(path: Path) -> str | None:
    """The text of a file small enough to be read for references, or None."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(_SCANNED_BYTES + 1)
    except OSError:
        return None
    if len(head) > _SCANNED_BYTES or b"\0" in head[:8192]:
        return None
    return head.decode("utf-8", errors="surrogateescape")


def _above(here: str) -> list[str]:
    """`here` and every directory above it up to the tree's root, "", nearest first."""
    parts = here.split("/") if here else []
    return ["/".join(parts[:end]) for end in range(len(parts), -1, -1)]


def _joined(base: str, rel: str) -> str:
    return f"{base}/{rel}" if base else rel


def _normal(path: str) -> str | None:
    """`path` made plain, "" for the root; None where it leaves the tree."""
    plain = posixpath.normpath(path) if path else "."
    if plain == "..":
        return None
    if plain.startswith(("../", "/")):
        return None
    return "" if plain == "." else plain


def _module_files(module: str, bases: list[str], files: set[str]) -> set[str]:
    """The files of `files` an import of `module` would run, from any of `bases`: the module and
    the `__init__.py` of every package on its way."""
    parts = module.split(".")
    found = set()
    for base in bases:
        for end in range(1, len(parts) + 1):
            path = _joined(base, "/".join(parts[:end]))
            found |= {name for name in (f"{path}.py", f"{path}/__init__.py") if name in files}
    return found


def _relative_import(here: str, node: ast.ImportFrom, files: set[str]) -> set[str]:
    """What `from .x import y` (`node`, in a file of the directory `here`) names in `files`."""
    parts = here.split("/") if here else []
    if node.level - 1 > len(parts):
        return set()
    package = "/".join(parts[:len(parts) - (node.level - 1)])
    module = node.module or ""
    names = [module] if module else []
    names += [f"{module}.{alias.name}" if module else alias.name for alias in node.names]
    return set().union(*(_module_files(name, [package], files) for name in names))


def _named_by(here: str, string: str, files: set[str], projects: list[str] | tuple[str, ...] = ()
              ) -> set[str]:
    """The files of `files` a string in a file of the directory `here` names, where the code would
    open it: a path relative to it (`./a`, `../fixtures/rows.json`, a module's suffix left off as an
    import leaves it); a path from it, from a directory above it up to the root, or from a project
    directory (`fixtures/in.txt`: `tests/a/fixtures/in.txt`, `tests/fixtures/in.txt`,
    `fixtures/in.txt`); a file's bare name (`rows.json`) in `here` or a fixtures or testdata
    directory beside it. Never a file that only ends the same way: that was another card's
    (#455)."""
    if not _nameable(string):
        return set()
    if string.startswith(("./", "../")):
        return _relative_path(here, string, files)
    if "/" in string:
        return _existing([_joined(base, string.lstrip("/")) for base in [*_above(here), *projects]],
                         files)
    return _bare_name(here, string, files)


def _nameable(string: str) -> bool:
    """Whether `string` could be one path: not empty, not a glob, no newline or backslash."""
    return 0 < len(string) <= 240 and "\n" not in string and "\\" not in string \
        and not _GLOB.search(string)


def _bare_name(here: str, string: str, files: set[str]) -> set[str]:
    """The file the bare name `string` is in `here` or a fixtures or testdata directory there."""
    if "." not in string.strip("."):
        return set()
    folders = [here, *(_joined(here, folder) for folder in _DATA_BESIDE)]
    return {path for path in (_joined(folder, string) for folder in folders) if path in files}


def _relative_path(here: str, string: str, files: set[str]) -> set[str]:
    """What `./a` or `../a`, written in a file of the directory `here`, names in `files`."""
    return _existing([_joined(here, string)], files)


def _existing(paths: list[str | None], files: set[str]) -> set[str]:
    """The files of `files` each of `paths` is, as written or as a module with its suffix or its
    `index` left off."""
    found = set()
    for raw in paths:
        path = None if raw is None else _normal(raw)
        if not path:
            continue
        candidates = [path, *(path + suffix for suffix in _MODULE_SUFFIXES),
                      *(f"{path}/index{suffix}" for suffix in _MODULE_SUFFIXES)]
        found |= {name for name in candidates if name in files}
    return found


def _named_globs(walk: _Walk, here: str, strings: list[str], loose: bool) -> set[str]:
    """What a code file in `here` reaches by the globs it spells out. One with a directory of its
    own (`'fixtures/*.json'`) from `here` and every directory above it, as a path is. With `loose`
    (a file no `ast` reads), one with none (`'*.json'`) in each directory inside `here` the file
    names (`_folders_named`); a Python file's listings are read off its grammar instead."""
    shaped = [string for string in strings if _PATH_LIKE.match(string)]
    bare, rooted = _globs(here, shaped, walk.bases(here))
    held = walk.matching(rooted)
    if not (loose and bare):
        return held
    folders = _folders_named(walk, here, [string for string in shaped if not _GLOB.search(string)])
    return held | walk.matching([_joined(folder, glob) for folder in folders for glob in bare])


def _globs(here: str, shaped: list[str], bases: list[str]) -> tuple[list[str], list[str | None]]:
    """(the globs of `shaped` with no directory of their own, the paths each other glob may be)."""
    globs = [string for string in shaped if _GLOB.search(string)]
    loose = [glob for glob in globs if "/" not in _GLOB.split(glob, 1)[0]]
    return loose, [path for glob in globs if glob not in loose
                   for path in _paths_from(here, glob, bases)]


def _folders_named(walk: _Walk, here: str, strings: list[str]) -> list[str]:
    """The directories of the tree inside `here` that `strings` name as paths."""
    bases = walk.bases(here)
    return sorted({path for string in strings for path in _paths_from(here, string, bases)
                   if path and path in walk.dirs and _inside(path, here)})




def _paths_from(here: str, string: str, bases: list[str]) -> list[str | None]:
    """Each path `string`, written in a file of `here`, may name."""
    if string.startswith(("./", "../")):
        return [_normal(_joined(here, string))]
    return [_normal(_joined(base, string.lstrip("/"))) for base in bases]


def _inside(path: str, folder: str) -> bool:
    return path != folder and (not folder or path.startswith(folder + "/"))


def _fixed_head(pattern: str) -> str:
    """The directory a glob's matches all lie below: its parts before the first with a wildcard,
    its last part apart. Matching looks only there, not at the whole tree once per glob."""
    parts = pattern.split("/")[:-1]
    head = list(itertools.takewhile(lambda part: not any(char in part for char in "*?["), parts))
    return "/".join(head)


def _glob_matches(pattern: str, rel: str) -> bool:
    """Whether the path `rel` matches `pattern`, a `pathlib` glob: `*` and `?` within one
    directory, a `**` part across any number. Read part by part and each part by one pointer per
    side, never by a regular expression: `*a*a*a…b` backtracked past a minute (#455 review)."""
    parts, names = pattern.split("/"), rel.split("/")
    reached = {0}
    for part in parts:
        if part == "**":
            reached = set(range(min(reached), len(names) + 1)) if reached else set()
        else:
            reached = {at + 1 for at in reached
                       if at < len(names) and _part_matches(part.replace("**", "*"), names[at])}
        if not reached:
            return False
    return len(names) in reached


def _part_matches(pattern: str, name: str) -> bool:
    """Whether one directory's `name` matches `pattern` of `*` and `?`: the last `*` is
    retried one character further each time, so the work is at most the two lengths multiplied."""
    at = seen = 0
    star = taken = -1
    while seen < len(name):
        if at < len(pattern) and pattern[at] in ("?", name[seen]):
            at, seen = at + 1, seen + 1
        elif at < len(pattern) and pattern[at] == "*":
            star, taken, at = at, seen, at + 1
        elif star >= 0:
            taken += 1
            at, seen = star + 1, taken
        else:
            return False
    return all(char == "*" for char in pattern[at:])


_A_QUOTE = re.compile("[\"'`]")


def _quoted_strings(text: str) -> Iterator[tuple[str, str]]:
    """(the quote, the body) of each string in `text` quoted by `"`, `'` or a backtick on one
    line, a backslash escaping the next character. One pass: a quote left open ends its line's
    reading for its kind alone, where a regular expression retried from every later quote,
    quadratic on a line of `\\"` (#455 review)."""
    at = 0
    dead: dict[str, int] = {}
    while True:
        found = _A_QUOTE.search(text, at)
        if found is None:
            return
        opened = found.start()
        quote, scan = text[opened], opened + 1
        if opened < dead.get(quote, -1):
            at = opened + 1
            continue
        scan = _closing(text, scan, quote)
        if scan < len(text) and text[scan] == quote:
            yield quote, text[opened + 1:scan]
            at = scan + 1
        else:
            # Open to its line's end: no later quote of its kind on the line closes anything, so
            # that kind is passed over there, and the others are still read (`// don't "a.json"`).
            line_end = text.find("\n", opened)
            dead[quote] = len(text) if line_end < 0 else line_end
            at = opened + 1


def _closing(text: str, scan: int, quote: str) -> int:
    """Where the string opened before `scan` by `quote` closes, or the line ends, or the text does:
    a backslash escapes the next character, a newline excepted."""
    while scan < len(text) and text[scan] not in (quote, "\n"):
        scan += 2 if text[scan] == "\\" and text[scan + 1:scan + 2] != "\n" else 1
    return scan


def _owned(walk: _Walk, rel: str) -> set[str]:
    """What the test file `rel` owns by its runner's convention, named or not: its jest snapshot
    (`__snapshots__/a.test.js.snap`), its syrupy snapshots (`__snapshots__/test_a.ambr`,
    `__snapshots__/test_a/`), the `testdata/` beside a Go test, and the `.golden` files under its
    directory named for it (`test_render.py`: `render_ok.golden`). Another test's are not."""
    path = PurePosixPath(rel)
    here = _dir_of(rel)
    snapshots = _joined(here, "__snapshots__")
    owned = set()
    for other in walk.under(snapshots):
        first = other[len(snapshots) + 1:].split("/")[0]
        if first == f"{path.name}.snap" or (path.suffix == ".py" and (
                first == path.stem or first.startswith(f"{path.stem}."))):
            owned.add(other)
    if path.name.endswith("_test.go"):
        owned |= set(walk.under(_joined(here, "testdata")))
    stems = tuple({path.stem, *_bare_stem(path.stem)})
    owned |= {other for other in walk.under(here)
              if other.endswith(".golden") and PurePosixPath(other).name.startswith(stems)}
    return owned


def _bare_stem(stem: str) -> list[str]:
    """A test module's name without its runner's marking (`test_render`, `render_test`,
    `render.test`: `render`), where three characters or more are left."""
    bare = re.sub(r"^test_|(?:_test|\.test|\.spec)$", "", stem)
    return [bare] if bare != stem and len(bare) >= 3 else []


def _record(ctx: GitContext, card: str, baseline: str, acceptance: list[str], mode: str,
            outcome: dict[str, Any]) -> dict[str, Any]:
    listing = _listed(ctx)
    whole = _frozen_set(ctx, acceptance, listing)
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
    lines = [f"frozen for card {record['card']}: {len(record['paths'])} file(s) by hash",
             *_held_lines(record),
             f"  {outcome['verdict']}: {', '.join(record['ids']) or 'nothing run'}"]
    if outcome["unrun"]:
        lines.append("  " + _NOT_RUN.format(", ".join(outcome["unrun"])))
    lines.append("  Until the card is done or withdrawn, or the founder's `+refreeze`, no write in "
                 "this tree reaches them once product code has changed.")
    return lines


def _held_lines(record: dict[str, Any]) -> list[str]:
    """Every file a freeze holds, by kind: what `claude-bp freeze` and its listing both say. A
    count alone left the session guessing which files beside its tests were frozen (#445)."""
    acceptance = list(record.get("acceptance") or [])
    beside: list[str] = []
    runners: list[str] = []
    for rel in sorted(set(record.get("paths") or {}) - set(acceptance)):
        (runners if frozen_by_name(rel) else beside).append(rel)
    return [f"  acceptance: {_listed_or_none(acceptance)}",
            f"  helpers and fixtures they reach: {_listed_or_none(beside)}",
            f"  runner files: {_listed_or_none(runners)}",
            f"  runner sections of: {_listed_or_none(sorted(record.get('sections') or {}))}"]


def _listed_or_none(rels: list[str]) -> str:
    return ", ".join(rels) or "none"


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
        if any(hostos.is_dir(base / top) or hostos.is_file(base / f"{top}.py") for base in bases):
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
