"""Acceptance tests that fail before the code, kept by their blobs until the branch merges.

`claude-bp freeze <card> <tests>` runs a card's acceptance tests before any product code and keeps
them only where every one fails now (`_not_failing`): a test that passes before the code tests
nothing the card adds. Failing on an import of a symbol the project does not have yet counts;
failing on anything the code will not fix does not. A refactor's freeze asks the opposite: green
on the baseline code, with no product file changed since the baseline. A test this card's
freeze holds, changed since only in layout, comments or import order (`_asserts`), is frozen
again at its new blob without a run, after the code too (`_frozen_again`, decision 0186).

The record, in Tier B, one per tree AND card (`record_path`, the only place a freeze file is
named), holds each acceptance test's git blob, written into the object store, and the branch it
was made on. Nothing refuses a write to a frozen test, and the Stop does not read the freeze
(decision 0165): the merge does. A pull request whose diff changes or deletes a test the
merge-base had, holds a frozen test away from its blob or not at all, touches a runner's file
(`frozen_by_name`) or moves a runner's section (`_SECTIONS`, by `section_hash`) waits for an
`independent-reviewer`'s verdict on it at any size (`changed_tests`, `mergecheck._route`), and
the reviewer's brief hands it the command that shows those changes (`changes_command`).

A freeze lives until its branch, or a branch that took it, merges (`merged`), or its card is
withdrawn (`ended`). A session reads its own tree's freezes and, from any tree, those of the cards
it holds (`applying`): a planner freezes in a tree of its own, and the implementer works in another. Only pytest
and go tests are run here; other runners' tests are kept by blob and answered for by the
repository's own `make ci`.
"""

from __future__ import annotations

import ast
import configparser
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import time
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any

try:
    import tomllib
except ImportError:  # Python 3.10 has no TOML reader: `section_hash` hashes the file whole.
    tomllib = None  # type: ignore[assignment]

from . import hostos, plan, projectfiles, store, testcount, witness
from .gitctx import GitContext, changed_files, quiet_env, trunk

DIRNAME = "freezes"

# Directories whose files are the tests' own: helpers, fixtures, snapshots, data. Never product code
# (`_test_side`).
TEST_DIRS = frozenset({"tests", "test", "__tests__", "__snapshots__", "testdata", "fixtures",
                       "e2e"})

# Files that configure a runner by existing: a `conftest.py` written beside the tests can patch the
# bug away before every test runs. The Stop runs the whole suite over one changed.
_RUNNER_FILES = frozenset({"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml",
                           ".pytest.toml"})
_RUNNER_CONFIG = re.compile(
    r"^(?:(?:jest|vitest|vite|playwright|cypress)\.config|vitest\.workspace)\.[cm]?[jt]s(?:on)?$"
    r"|^\.mocharc(?:\.\w+)?$|^karma\.conf\.[cm]?[jt]s$")

# Shared config files, read for the runner's part of them only: a version bump in
# `pyproject.toml` is product work, `addopts = --deselect …` is rigging. `package.json` by its
# `jest` key, `pyproject.toml` by its `tool.pytest` table, however TOML spells it; the INI files
# by their pytest section, each named as pytest reads it.
_SECTIONS = {"pyproject.toml": "tool.pytest", "setup.cfg": "tool:pytest", "tox.ini": "pytest",
             "package.json": "jest"}
# What else of `package.json` runs the tests: mocha's key, and the scripts `npm test` and its kin
# run, where `--exclude` is the same rigging as pytest's `--deselect`.
_PACKAGE_RUNNERS = ("jest", "mocha")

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
    """Every freeze file of this clone, of every tree and card: for `ended`, `merged`, `of_branch`
    and the repairs, which read them all."""
    folder = store.tier_b(ctx, DIRNAME)
    return sorted(folder.glob("*.json")) if hostos.is_dir(folder) else []


def _tree_id(ctx: GitContext) -> str:
    """This checkout's own `.git`, by inode: a tree removed and made again at the same path is a
    new tree, and inherits no freeze from the one before it."""
    try:
        return str(os.stat(ctx.worktree_root / ".git").st_ino)
    except OSError:
        return ""


def live(ctx: GitContext, card: str) -> dict[str, Any] | None:
    """The freeze of `card` in this tree, or None. One small read."""
    return _kept(ctx, record_path(ctx, card))


def records(ctx: GitContext) -> list[dict[str, Any]]:
    """Every freeze of this tree, one per card, by card. A small read each: this is on the write
    path."""
    folder = store.tier_b(ctx, DIRNAME)
    found = (_kept(ctx, path) for path in (sorted(folder.glob(f"{_tag(ctx)}-*.json"))
                                           if hostos.is_dir(folder) else []))
    return [record for record in found if record is not None]


def _kept(ctx: GitContext, path: Path) -> dict[str, Any] | None:
    """The record at `path` where it is this tree's."""
    record = store.read_json(path, default=None)
    if not isinstance(record, dict) or record.get("tree") != _tree_id(ctx) \
            or not record.get("card") or record.get("lifted"):
        return None
    return record


def applying(ctx: GitContext, session_id: str = "") -> list[dict[str, Any]]:
    """`records`, and the newest freeze of each card `session_id` holds made in another tree, those
    whose card is still open: next, doing or paused. A planner freezes in its own tree and the
    implementer works in another, so a card's freeze is found by its card (card 0129). Reads the
    ledger, so it is asked at the Stop and by the command, never on the write path."""
    found = records(ctx)
    if session_id:
        held = {task.id for task in plan.held_by(ctx, session_id)}
        here = {str(record["card"]) for record in found}
        for record in sorted(_all_live(ctx), key=lambda kept: float(kept.get("at") or 0),
                             reverse=True):
            if str(record["card"]) in held - here:
                found.append(record)
                here.add(str(record["card"]))
    standing = []
    for record in found:
        card = plan.find(ctx, str(record["card"]))
        if card is not None and card.state != plan.DONE:
            standing.append(record)
    return standing


def of_branch(ctx: GitContext, branch: str) -> list[dict[str, Any]]:
    """Every freeze of this clone made on `branch`, in whichever tree, as
    `pullrequest.local_branch` names the branch."""
    return [record for record in _all_live(ctx) if branch and record.get("branch") == branch]


def _all_live(ctx: GitContext) -> list[dict[str, Any]]:
    """Every freeze of this clone not lifted, of every tree, branch and card."""
    found = (store.read_json(path, default=None) for path in kept_files(ctx))
    return [record for record in found if isinstance(record, dict) and record.get("card")
            and not record.get("lifted")]


def ended(ctx: GitContext, card_id: str) -> list[str]:
    """Remove every tree's freeze of `card_id`, which has just been withdrawn: no pull request
    carries its work. The trees whose freeze went, by the worktree each was made in. A card done
    keeps its freeze until its branch merges (`merged`)."""
    return _removed(ctx, lambda record: str(record.get("card") or "") == card_id)


def merged(ctx: GitContext, branch: str) -> list[str]:
    """Remove every freeze made on `branch`, whose pull request has merged, or on a branch `branch`
    took, where `branch` holds its tests: they are the trunk's now, and a change to them is
    measured from the merge-base. A planner's branch never has a pull request: the session merges
    it into its own and pushes that (card 0129). One whose tests went on with another branch of its
    tree stays until that one merges, and so does one whose branch is gone (`--delete-branch`)
    before a branch that took it merged: it lives until its card is withdrawn."""
    return _removed(ctx, lambda record: bool(branch) and _taken_by(
        ctx, str(record.get("branch") or ""), branch) and len(
        _blobs_at(ctx, branch, list(record.get("paths") or {}))) == len(record.get("paths") or {}))


def _taken_by(ctx: GitContext, made_on: str, branch: str) -> bool:
    """Whether `branch` is the branch a freeze was `made_on`, or holds that branch's tip. Never the
    trunk's: every branch holds it."""
    if made_on == branch:
        return True
    return bool(made_on) and made_on != trunk(ctx).name and _git(
        ctx, ["merge-base", "--is-ancestor", f"refs/heads/{made_on}", branch])[0] == 0


def _removed(ctx: GitContext, which) -> list[str]:
    gone: list[str] = []
    for path in kept_files(ctx):
        record = store.read_json(path, default=None)
        if isinstance(record, dict) and which(record):
            hostos.unlink(path)
            gone.append(str(record.get("worktree") or path.stem))
    return gone


ADVISED_DIR = "risky-writes"


def unplanned_risk(ctx: GitContext, writing: list[str]) -> str:
    """What a write of `writing` (this tree's paths) to a risky place, as `mergecheck.risky_places`
    names one, is told where no freeze stands in the tree and the tree was not told before; ""
    otherwise. Advisory: the founder's defaults put `bestpractice:planner` first there, and
    nothing refuses a session that writes the code itself (#428). Under lite, which keeps no cards
    and no freeze, it names the planner alone (card 0236)."""
    from . import config, mergecheck

    places = mergecheck.risky_places(dict.fromkeys(writing, 0), ctx)
    if not places or _advised(ctx) or records(ctx):
        return ""
    kind, paths = next(iter(places.items()))
    if config.profile(ctx) == config.LITE:
        return (f"{paths[0]} is a risky path ({kind}). On a risky path the founder's defaults put "
                "`bestpractice:planner` before the code: the spec from their words, the criteria and "
                "failing acceptance tests. Said once for this tree; nothing is refused.")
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
    """Whether `rel` lies in a test directory."""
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


def blob_hashes(ctx: GitContext, rels: list[str], write: bool = False) -> dict[str, str]:
    """Git's blob hash of each file of `rels` that is there; a missing or unreadable one is left
    out. `write` also stores the blobs, which the reviewer's command diffs against.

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
        body = json.dumps(_runners_part(name, text), sort_keys=True, default=str)
    except (ValueError, configparser.Error):
        body = text
    return hashlib.sha1(body.encode("utf-8", "surrogateescape")).hexdigest()


class Unreadable(ValueError):
    """No reader of this file's grammar is at hand."""


def _runners_part(name: str, text: str) -> Any:
    """What of the shared config file `name` configures a runner: its `_SECTIONS` entry; of
    `package.json`, jest's and mocha's keys and the `test*` scripts."""
    if name != "package.json":
        return runner_section(name, text, _SECTIONS[name])
    data = json.loads(text)
    scripts = _dotted(data, "scripts")
    return {**{key: _dotted(data, key) for key in _PACKAGE_RUNNERS},
            "scripts": {key: value for key, value in scripts.items() if key.startswith("test")}
            if isinstance(scripts, dict) else None}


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
# What a write leaves in a file: the migration gate in `pre-tool` judges what it adds.


def after_the_call(path: Path, tool_name: str, tool_input: dict) -> str | None:
    """The file's text once this call has run, or None where that cannot be told before it: a
    shell line, whose effect on the file only running it shows. Read by the migration gate in
    `pre-tool`, which judges what a write adds to a file against what it held."""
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


# ---------------------------------------------------------------------------------------------
# The merge: what of a pull request's diff only a reviewer judges.


def changed_tests(ctx: GitContext, branch: str, left: str, head: str,
                  changed: list[str]) -> dict[str, tuple[str, bool]]:
    """Each test change of a pull request's diff that an `independent-reviewer` must read whatever
    its size, by path, with what it is read against: a test file the merge-base `left` had,
    changed or deleted, a runner's file (`frozen_by_name`) and a section file whose runner's
    section moved, against `left`; a test frozen on `branch` that `head` holds other than its
    blob, or not at all (deleted, renamed), against that blob. Each with whether `head` holds it.
    `changed` is the diff's files; {} where none is such a change."""
    tests = [rel for rel in changed if testcount.a_test_path(rel, ctx)]
    found = dict.fromkeys(_blobs_at(ctx, left, tests) if tests else {}, (left, True))
    found.update({rel: (left, True) for rel in changed if frozen_by_name(rel)})
    found.update({rel: (left, True) for rel in changed if PurePosixPath(rel).name in _SECTIONS
                  and _section_at(ctx, left, rel) != _section_at(ctx, head, rel)})
    # And each path a commit of the diff deleted, which a rename leaves out of the diff's own files.
    taken = _git(ctx, ["-c", "core.quotePath=false", "log", "--no-renames", "--diff-filter=D",
                       "--name-only", "--format=",
                       f"{left}..{head}"])[1].splitlines()
    found.update({rel: off for rel, off in _off_their_blobs(ctx, branch, head, [*changed, *taken]).items()
                  if rel not in found})
    return dict(sorted(found.items()))


def _off_their_blobs(ctx: GitContext, branch: str, head: str,
                     changed: list[str]) -> dict[str, tuple[str, bool]]:
    """Each frozen test `head` holds other than every blob a freeze keeps for it, or not at all,
    with one of those blobs and whether `head` holds it: one frozen on `branch`, and one of any
    branch `changed` names, since a tree changes branch after a freeze (frozen on
    `feat/live-ready`, edited and merged on `feat/12-intake`). A test this diff leaves alone asks
    nothing of it."""
    held: dict[str, set[str]] = {}
    for record in _all_live(ctx):
        for rel, sha in (record.get("paths") or {}).items():
            if record.get("branch") == branch or rel in changed:
                held.setdefault(rel, set()).add(str(sha))
    now = _blobs_at(ctx, head, list(held)) if held else {}
    return {rel: (min(shas), rel in now) for rel, shas in held.items() if now.get(rel) not in shas}


def changes_command(changes: dict[str, tuple[str, bool]], left: str) -> str:
    """The command that shows each change of `changes` (`changed_tests`) at the tree's HEAD: one
    `git diff` from the merge-base `left` over the paths read against it; for each frozen test,
    a `git diff` from its blob, or `git show` of the blob where HEAD no longer holds the file.
    "" for none."""
    since = [rel for rel, (base, _) in changes.items() if base == left]
    lines = [f"git diff {left[:12]} HEAD -- {' '.join(shlex.quote(rel) for rel in since)}"] \
        if since else []
    lines += [f"git diff {base[:12]} {shlex.quote('HEAD:' + rel)}" if here
              else f"git show {base[:12]}" for rel, (base, here) in changes.items() if base != left]
    return "; ".join(lines)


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


def _section_at(ctx: GitContext, commit: str, rel: str) -> str:
    code, text = _git(ctx, ["show", f"{commit}:{rel}"])
    return section_hash(rel, text) if code == 0 else _blank(rel)


# ---------------------------------------------------------------------------------------------
# The command: `claude-bp freeze`.


def show(ctx: GitContext, session_id: str = "") -> tuple[int, list[str]]:
    """Every card's freeze in this tree, and in any tree of a card `session_id` holds, whose card
    is open, each with the tests it holds."""
    standing = applying(ctx, session_id)
    if not standing:
        return 0, ["nothing is frozen in this tree, nor for a card this session holds"]
    lines: list[str] = []
    for record in standing:
        lines.append(f"frozen for card {record.get('card')} since "
                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(float(record.get('at') or 0)))}")
        lines += _held_lines(record)
    return 0, lines


LITE_FREEZES_NOTHING = ("nothing frozen: lite keeps no frozen tests, since the merge gate that reads "
                        "them is off")


def freeze(ctx: GitContext, card: str, named: list[str], refactor: bool,
           session_id: str) -> tuple[int, list[str]]:
    """Freeze `named` (or the tests changed since the baseline that no other card holds) for
    `card`, once they fail now — or, with `refactor`, pass on the untouched baseline code. Where
    a standing freeze of `card`, in any tree, holds every one of them and each keeps what its
    frozen version asserts, they are frozen again at their new blobs, unrun. Writes this card's
    file only; another card's freeze is never replaced. Nothing is written on refusal, nor under
    lite, whose merge gate, the one reader of a freeze, is off (card 0236)."""
    from . import config

    if config.profile(ctx) == config.LITE:
        return 0, [LITE_FREEZES_NOTHING]
    task, others = _beside(ctx, card)
    if task is None:
        return 1, [f"no open card {card} is on the board. A freeze belongs to the card whose "
                   "tests it holds: `claude-bp-plan list` names them."]
    if _no_branch(ctx):
        return 1, [f"nothing frozen: {_no_branch(ctx)}. A freeze is read at the merge of the "
                   "branch it was made on: switch to the card's branch and freeze there."]
    baseline = _baseline(ctx, session_id)
    acceptance, why = _acceptance(ctx, named, baseline, others)
    standing = [] if why else _standing(ctx, task.id)
    again = _frozen_again(ctx, acceptance, standing)
    if again is not None:
        store.write_json(record_path(ctx, task.id), again[0])
        return 0, _again_lines(*again) + _no_spec(task)
    mode = "refactor" if refactor else "new"
    outcome: dict[str, Any] = {}
    if not why:
        why, outcome = _checked(ctx, task.id, baseline, acceptance, mode, standing)
    if why:
        return 1, [f"nothing frozen: {why}", *_no_spec(task)]
    record = _record(ctx, task.id, baseline, acceptance, mode, outcome)
    store.write_json(record_path(ctx, task.id), record)
    return 0, _frozen_lines(record) + _no_spec(task)


def _checked(ctx: GitContext, card: str, baseline: str, acceptance: list[str], mode: str,
             standing: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """(Why the freeze of `acceptance` in `mode` is refused, or "", the run's outcome). A file
    the card's freeze holds, changed since in what it asserts, is refused as read at the merge
    (`_at_the_merge`), not with advice the next freeze refuses."""
    moved = _moved(ctx, acceptance, standing)
    beyond = _beyond_the_tests(ctx, baseline, acceptance) if mode == "refactor" else ""
    if beyond:
        return (_at_the_merge(card, moved) if moved else beyond), {}
    outcome = _judge(ctx, acceptance, mode)
    problems = outcome["problems"]
    if problems and moved:
        problems = [_at_the_merge(card, moved),
                    *(problem for problem in problems if not problem.startswith(_PASSING))]
    return "\n".join(problems), outcome


def _again_lines(record: dict[str, Any], moved: list[str]) -> list[str]:
    """What a freeze made again (`_frozen_again`) says."""
    lines = _frozen_lines(record)
    lines.insert(1, f"  frozen again, unrun: {', '.join(moved)}, changed since the freeze only in "
                    "layout, comments or import order" if moved
                 else "  unchanged since the freeze, kept as it was")
    return lines


def _standing(ctx: GitContext, card: str) -> list[dict[str, Any]]:
    """Every standing freeze of `card`, an open card, in any tree of this clone: this tree's
    first, then the newest first. A planner started afresh freezes in a tree of its own, after the
    code merged in (decision 0178)."""
    here = (_tree_id(ctx), ctx.worktree_root.as_posix())
    return sorted((record for record in _all_live(ctx) if str(record["card"]) == card),
                  key=lambda record: ((record.get("tree"), record.get("worktree")) == here,
                                      float(record.get("at") or 0)), reverse=True)


def _frozen_again(ctx: GitContext, acceptance: list[str], standing: list[dict[str, Any]]
                  ) -> tuple[dict[str, Any], list[str]] | None:
    """(This tree's record of the card `standing` holds, with `acceptance` at their new blobs, the
    files of them that changed), where one standing freeze holds every file of `acceptance` and
    each keeps what a version a standing freeze holds asserts; None otherwise. The record carries
    the standing one's mode, baseline, verdict, test ids and every other file at its blob: the
    tests ran when first frozen, and are not run again."""
    base = next((record for record in standing if acceptance
                 and all(rel in (record.get("paths") or {}) for rel in acceptance)), None)
    if base is None:
        return None
    now = blob_hashes(ctx, acceptance)
    if len(now) != len(acceptance) or _moved(ctx, acceptance, standing, now):
        return None
    moved = [rel for rel in acceptance if now[rel] != base["paths"][rel]]
    record = {**base, "worktree": ctx.worktree_root.as_posix(), "tree": _tree_id(ctx),
              "branch": ctx.branch, "at": time.time(),
              "paths": {**base["paths"], **blob_hashes(ctx, acceptance, write=True)}}
    return record, moved


def _moved(ctx: GitContext, acceptance: list[str], standing: list[dict[str, Any]],
           now: dict[str, str] | None = None) -> list[str]:
    """The files of `acceptance` a standing freeze holds that changed since in what they assert:
    each that keeps no version the freeze holds (`_asserts`)."""
    if now is None:
        now = blob_hashes(ctx, acceptance)
    moved = []
    for rel in acceptance:
        held = {str(record["paths"][rel]) for record in standing
                if rel in (record.get("paths") or {})}
        if held and not _keeps(ctx, rel, now.get(rel, ""), held):
            moved.append(rel)
    return moved


def _keeps(ctx: GitContext, rel: str, blob: str, held: set[str]) -> bool:
    """Whether `rel`, at `blob`, keeps what one of the `held` versions asserts: it is one of
    them, or, for a Python file, parses to the same `_asserts`. Another runner's file keeps it
    only unchanged."""
    if blob in held:
        return True
    if not blob or not rel.endswith(".py"):
        return False
    shape = _asserts(_read(ctx.worktree_root / rel))
    if shape is None:
        return False
    for sha in sorted(held):
        code, text = _git(ctx, ["cat-file", "-p", sha])
        if code == 0 and _asserts(text) == shape:
            return True
    return False


_IMPORTS = (ast.Import, ast.ImportFrom)


def _asserts(text: str | None) -> str | None:
    """What a Python file says, as a string two versions compare by: its syntax tree, which holds
    no layout, comment or quote style, with each run of consecutive imports, in any statement list,
    read as the set of names it imports, so that their order and grouping are set aside, unless the
    run binds one name to two things (`_binds_one_name_twice`): then which binds last decides what
    the test calls, and the run keeps its order. A docstring, an expression or an import added or
    removed is in it. None where it does not parse."""
    if text is None:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
        for node in list(ast.walk(tree)):
            for field, value in ast.iter_fields(node):
                if isinstance(value, list) and any(isinstance(item, _IMPORTS) for item in value):
                    setattr(node, field, _imports_as_sets(value))
        return ast.dump(tree)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _binds_one_name_twice(run: list[Any]) -> bool:
    """Whether imports `run` bind one name to two different things, so that their order decides
    which the name holds: `from app.old import total` beside `from app.new import total`. `import a.b`
    beside `import a` binds `a` to one module either way; a star import may bind any name."""
    bound: dict[str, tuple[Any, ...]] = {}
    for each in run:
        for alias in each.names:
            if isinstance(each, ast.Import):
                name = alias.asname or alias.name.split(".")[0]
                value: tuple[Any, ...] = ("module", alias.name if alias.asname else name)
            else:
                name = alias.asname or alias.name
                value = ("from", each.level, each.module, alias.name)
            if bound.setdefault(name, value) != value:
                return True
    return "*" in bound and len(bound) > 1


def _imports_as_sets(statements: list[Any]) -> list[Any]:
    """`statements` with each run of consecutive imports made one import of the sorted set of
    (kind, module, name, alias, level) the run imports: no name an import can carry looks like it.
    A run that binds one name twice (`_binds_one_name_twice`) is kept as it is."""
    out: list[Any] = []
    run: list[Any] = []
    for statement in [*statements, None]:
        if isinstance(statement, _IMPORTS):
            run.append(statement)
            continue
        if run and _binds_one_name_twice(run):
            out.extend(run)
            run = []
        if run:
            names = sorted({json.dumps([type(each).__name__, getattr(each, "module", None),
                                        alias.name, alias.asname, getattr(each, "level", 0)])
                            for each in run for alias in each.names})
            out.append(ast.Import(names=[ast.alias(name=name) for name in names]))
            run = []
        if statement is not None:
            out.append(statement)
    return out


def _at_the_merge(card: str, moved: list[str]) -> str:
    """The refusal of a freeze of tests `card`'s freeze holds, changed since in what they assert."""
    return (f"{', '.join(moved)}: frozen for card {card}, and changed since in what it asserts, "
            "not only in layout, comments or import order. Such a change is not frozen again once "
            "the code exists: the merge's `independent-reviewer` reads it against the frozen "
            "version, whatever the pull request's size.")


def _no_branch(ctx: GitContext) -> str:
    """Why this tree has no branch a pull request could merge a freeze from; "" where it has. The
    trunk counts only where the founder keeps it for merges (`protect_trunk`)."""
    from . import config, gitpolicy

    if ctx.branch in ("", "HEAD"):
        return "this tree is on a detached HEAD"
    return f"this tree is on the trunk, {ctx.branch}" \
        if config.load(ctx).protect_trunk and gitpolicy.on_trunk(ctx) else ""


def _beside(ctx: GitContext, card: str) -> tuple[plan.Task | None, list[dict[str, Any]]]:
    """(the open card `card` names, the other cards' freezes standing here); (None, []) where no
    open card is `card`."""
    task = plan.find(ctx, card)
    if task is None or task.state == plan.DONE:
        return None, []
    return task, [record for record in applying(ctx) if str(record["card"]) != task.id]


def _no_spec(task: plan.Task) -> list[str]:
    """A line for a card with nothing on it yet but `plan.NO_DETAIL`: the spec goes on the card,
    where the implementer and the reviewer read it, and nowhere else (#447). Advisory."""
    if (task.body or "").strip() not in ("", plan.NO_DETAIL):
        return []
    return [f"  card {task.id} has no spec on it yet: the spec goes on the card, "
            f"`claude-bp-plan update {task.id} --note <spec>`, not in a file of the repository"]


def _baseline(ctx: GitContext, session_id: str) -> str:
    """The session's baseline in this tree, measured from no further back than the commit the
    tree was made at (`sessions.in_this_tree`, card 0184)."""
    from . import sessions

    rec = sessions.get(ctx, session_id) if session_id else None
    return sessions.in_this_tree(
        ctx, (rec.baseline_commit if rec is not None else "") or sessions.branch_point(ctx))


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


def _record(ctx: GitContext, card: str, baseline: str, acceptance: list[str], mode: str,
            outcome: dict[str, Any]) -> dict[str, Any]:
    return {"card": card, "worktree": ctx.worktree_root.as_posix(), "tree": _tree_id(ctx),
            "branch": ctx.branch, "baseline": baseline, "at": time.time(),
            "refactor": mode == "refactor", "acceptance": acceptance,
            "paths": blob_hashes(ctx, acceptance, write=True),
            "ids": outcome.get("ids") or [],
            "outcome": {"verdict": outcome.get("verdict") or "", "unrun": outcome.get("unrun") or []}}


def _frozen_lines(record: dict[str, Any]) -> list[str]:
    outcome = record["outcome"]
    lines = [f"frozen for card {record['card']}: {len(record['paths'])} file(s) by blob",
             *_held_lines(record),
             f"  {outcome['verdict']}: {', '.join(record['ids']) or 'nothing run'}"]
    if outcome["unrun"]:
        lines.append("  " + _NOT_RUN.format(", ".join(outcome["unrun"])))
    lines.append("  Until the branch merges, a change to them waits at the merge for an "
                 "`independent-reviewer`'s verdict on it, whatever the pull request's size.")
    return lines


def _held_lines(record: dict[str, Any]) -> list[str]:
    """The tests a freeze holds: what `claude-bp freeze` and its listing both say."""
    return [f"  acceptance: {', '.join(record.get('acceptance') or []) or 'none'}"]


# ---------------------------------------------------------------------------------------------
# Running the acceptance tests at the freeze.


# How a plain freeze's refusal of tests that pass now begins, in pytest's and go's words: what a
# held test changed after the code is refused with instead (`_at_the_merge`).
_PASSING = "these pass"

_VERDICTS = {"refactor": "passed on the baseline code", "new": "failed before the code"}


def _judge(ctx: GitContext, acceptance: list[str], mode: str) -> dict[str, Any]:
    """Run the acceptance tests as the freeze requires (`mode`: "new" or "refactor"):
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
    if mode == "refactor":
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
        return (f"{_PASSING} or skip before any code is written, so they test nothing the card "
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
        return (f"{_PASSING} before any code is written, so they test nothing the card adds: "
                f"{', '.join(passed or names)}")
    if _go_events(said, "fail") or _GO_UNDEFINED.search(said):
        return ""
    return f"go test failed for a reason the code will not fix: {_gist(said)}"
